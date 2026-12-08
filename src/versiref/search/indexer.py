"""Indexing module for versiref-search."""

import importlib.metadata
import logging
import os
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from versiref import RefParser, RefStyle, Sensitivity, Versification

from .analyzer import _scan_unrecognized
from .database import (
    DOCUMENT_MILESTONE,
    MILESTONE_END,
    PRODUCT_NAME,
    SCHEMA_VERSION,
    VALUE_MILESTONE_TYPES,
    Database,
)
from .markdown_parser import parse_markdown, split_frontmatter

logger = logging.getLogger(__name__)

InvalidRefAction = Literal["warn", "exclude", "ignore"]

# A date milestone is expected in ISO 8601 form, to whatever precision is
# known: a year, a year and month, or a full date.
_ISO_DATE_RE = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")

# A book number and the abbreviation it qualifies, as in "1 PL".
_NUMBERED_BOOK_RE = re.compile(r"(?:[1-4]|[IV]+)\s+(.+)")

# Metadata keys the index writes for itself. A document's own metadata must not
# overwrite them: "format" and "schema_version" are what identify the file as a
# readable versiref-search database, and the versification keys are what
# decide whether its verse keys can still be read.
RESERVED_METADATA_KEYS = frozenset(
    {
        "format",
        "schema_version",
        "versification_scheme",
        "versification_key_revision",
        "versiref_version",
    }
)


def find_unrecognized_abbreviations(
    text: str,
    ref_style: RefStyle,
    whitelist: list[str] | None = None,
) -> dict[str, str]:
    """Find potential Bible abbreviations not recognized by the ref_style.

    Scans text for patterns that look like Bible references (e.g., "Lk 1:28",
    "1 Sam 3:4", or "Gen. IX, 1" in a style with Roman chapter numbers) and
    reports any whose book abbreviation is not in ref_style.recognized_names.
    The scan is the one the ``analyze`` command uses, so the two agree on
    what counts as an abbreviation.

    Args:
        text: The text to scan.
        ref_style: RefStyle whose recognized_names are checked.
        whitelist: Optional list of abbreviations to ignore. An entry also
            covers the same abbreviation written with a trailing period or
            after a book number, so "PL" covers "PL." and "1 PL".

    Returns:
        Dict mapping each unrecognized abbreviation to an example of its usage.

    """
    whitelist_set = {entry.rstrip(".") for entry in whitelist} if whitelist else set()
    unrecognized: dict[str, str] = {}
    for abbrev, example in _scan_unrecognized(text, ref_style).items():
        bare = abbrev.rstrip(".")
        if bare in whitelist_set:
            continue
        numbered = _NUMBERED_BOOK_RE.match(bare)
        if numbered and numbered.group(1) in whitelist_set:
            continue
        unrecognized[abbrev] = example
    for abbrev, example in unrecognized.items():
        logger.warning('Unrecognized abbreviation "%s" in "%s".', abbrev, example)
    return unrecognized


def _insert_scopes(
    db: Database,
    block_start: int,
    block_end: int,
    ranges: list[tuple[int, int]],
) -> None:
    """Insert one commentary_scope row per verse range for a block span."""
    for verse_start, verse_end in ranges:
        db.insert_scope(block_start, block_end, verse_start, verse_end)


def _scope_ranges(
    parser: RefParser,
    vers: Versification,
    versification: str,
    value: str,
) -> list[tuple[int, int]]:
    """Resolve an explicit scope marker's reference into verse range keys.

    Applies the same filters as the main reference scan: books must be in
    the database's versification, and references tagged with a foreign
    versification are mapped into it. Warns and returns an empty list when
    the reference cannot be used.
    """
    try:
        ref = parser.parse(value, silent=True)
    except Exception:
        ref = None
    if ref is None:
        logger.warning('Scope reference "%s" could not be parsed; ignoring.', value)
        return []
    if not all(vers.includes(book) for book in ref.books()):
        logger.warning(
            'Scope reference "%s" refers to a book not in the '
            '"%s" versification; ignoring.',
            value,
            versification,
        )
        return []
    if ref.versification is not None and ref.versification is not vers:
        mapped = ref.map_to(vers)
        if mapped is None:
            logger.warning(
                'Scope reference "%s" in versification "%s" could not be '
                'mapped to "%s"; ignoring.',
                value,
                ref.versification.identifier,
                versification,
            )
            return []
        ref = mapped
    return list(ref.range_keys())


def _normalize_metadata_value(value: object) -> str:
    """Normalize a metadata value to a string.

    Lists are joined with " and " (similar to BibTeX name fields).
    """
    if isinstance(value, list):
        return " and ".join(str(v) for v in value)
    return str(value)


def index_document(
    input_path: str | Path,
    output_path: str | Path,
    metadata: Mapping[str, object],
    ref_style: RefStyle,
    *,
    parser_sensitivity: Sensitivity = Sensitivity.VERSE,
    invalid_references: InvalidRefAction = "warn",
    check_abbreviations: bool = True,
    abbreviation_whitelist: list[str] | None = None,
    append: bool = False,
    commentary_headings: bool = False,
    frontmatter_title_level: int | None = 1,
) -> None:
    """Index a Markdown document into a SQLite database.

    Args:
        input_path: Path to input Markdown file
        output_path: Path to output SQLite database file
        metadata: Document metadata dict. Must contain "title" and
            "versification" keys. Values may be strings or lists
            (lists are joined with " and ").
        ref_style: RefStyle to use for parsing Bible references
        parser_sensitivity: Sensitivity level for reference scanning
        invalid_references: How to handle invalid references (out-of-range
            chapter/verse): "warn" to log and include, "exclude" to log and
            skip, "ignore" to include silently. References to books not in
            the versification are always excluded.
        check_abbreviations: If True, warn about unrecognized abbreviations
        abbreviation_whitelist: Abbreviations to exclude from the check
        append: If False (default), any existing database at output_path is
            replaced so the result reflects only this document. If True, the
            document's blocks and references are added to the existing
            database (used to combine several documents into one index).
            Either way the database is left as it was if indexing fails.
        commentary_headings: If True, headings containing Bible references
            open commentary scopes: the referenced passage is recorded as the
            subject of the section the heading opens (through the next
            heading at the same or a shallower level).
        frontmatter_title_level: Heading level at which a ``title`` declared
            in the document's YAML frontmatter is indexed as a heading, or
            None to index no such heading. Frontmatter itself is never
            indexed either way. Documents that already head themselves keep
            the heading they have.

    Raises:
        FileNotFoundError: If input file doesn't exist
        ValueError: If versification is invalid or required keys missing

    """
    if not append:
        # A rebuild goes through index_documents, which builds the database
        # aside and swaps it in only once it is complete.
        index_documents(
            [input_path],
            output_path,
            metadata,
            ref_style,
            parser_sensitivity=parser_sensitivity,
            invalid_references=invalid_references,
            check_abbreviations=check_abbreviations,
            abbreviation_whitelist=abbreviation_whitelist,
            commentary_headings=commentary_headings,
            frontmatter_title_level=frontmatter_title_level,
        )
        return

    input_path = Path(input_path)
    output_path = Path(output_path)

    # Validate required metadata keys
    for key in ("title", "versification"):
        if key not in metadata:
            raise ValueError(f"Metadata must contain '{key}'")

    versification = str(metadata["versification"])

    # Validate input file exists
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    # Read Markdown content
    markdown_text = input_path.read_text(encoding="utf-8")

    # Split frontmatter off once and work from the body, so that its URLs and
    # dates cannot be mistaken for citations and a malformed block is reported
    # once rather than once per pass over the document.
    frontmatter, body = split_frontmatter(markdown_text)

    # Check for unrecognized abbreviations
    if check_abbreviations:
        find_unrecognized_abbreviations(body, ref_style, abbreviation_whitelist)

    # Setup versiref parser
    try:
        vers = Versification.named(versification)
    except (FileNotFoundError, ValueError) as e:
        raise ValueError(f"Invalid versification '{versification}': {e}") from e

    parser = RefParser(ref_style, vers)

    # Parse Markdown into blocks
    blocks = parse_markdown(
        body,
        frontmatter=frontmatter,
        frontmatter_title_level=frontmatter_title_level,
    )

    # Create database and populate it
    with Database(output_path) as db:
        # Create schema
        db.create_schema()

        # Set metadata
        db.set_metadata("format", PRODUCT_NAME)
        db.set_metadata("schema_version", SCHEMA_VERSION)
        db.set_metadata("versification_scheme", versification)
        db.set_metadata("versification_key_revision", str(vers.key_revision))
        db.set_metadata("versiref_version", importlib.metadata.version("versiref"))
        for key, value in metadata.items():
            if key == "versification":
                continue  # already stored as versification_scheme
            if key in RESERVED_METADATA_KEYS:
                logger.warning(
                    'Metadata key "%s" is reserved for the index itself; '
                    "not storing its value.",
                    key,
                )
                continue
            db.set_metadata(key, _normalize_metadata_value(value))

        # Index each block
        reference_count = 0
        # Commentary-scope state. Heading-derived scopes nest via heading
        # levels; explicit <!-- scope: ... --> markers form one non-nesting
        # scope at a time. Entries are (level, block_start, ranges) and
        # (block_start, ranges) respectively.
        open_heading_scopes: list[tuple[int, int, list[tuple[int, int]]]] = []
        open_explicit: tuple[int, list[tuple[int, int]]] | None = None
        last_content_id: int | None = None

        for block in blocks:
            # Insert content block
            content_id = db.insert_content(block.text, block.heading_level)
            if last_content_id is None:
                # First block of this document: record the boundary, so that
                # milestones and headings of an earlier document in the same
                # database are not taken to apply to this one.
                db.insert_milestone(DOCUMENT_MILESTONE, input_path.name, content_id, 0)
            last_content_id = content_id

            # A heading closes every open heading scope at its own level or
            # deeper; those sections end at the previous block.
            if block.heading_level is not None and open_heading_scopes:
                still_open = []
                for level, scope_start, ranges in open_heading_scopes:
                    if level >= block.heading_level:
                        _insert_scopes(db, scope_start, content_id - 1, ranges)
                    else:
                        still_open.append((level, scope_start, ranges))
                open_heading_scopes = still_open

            # Verse ranges found in this block (used for heading scopes)
            block_ranges: list[tuple[int, int]] = []

            # Scan for Bible references in the block text
            for ref, start_pos, end_pos in parser.scan_string(
                block.text, sensitivity=parser_sensitivity
            ):
                # Check if all books in the ref are in the versification
                if not all(vers.includes(book) for book in ref.books()):
                    ref_text = block.text[start_pos:end_pos]
                    logger.warning(
                        'Reference "%s" refers to a book not in the '
                        '"%s" versification; excluding.',
                        ref_text,
                        versification,
                    )
                    continue

                # Check validity (out-of-range chapter/verse)
                if not ref.is_valid():
                    ref_text = block.text[start_pos:end_pos]
                    if invalid_references == "exclude":
                        logger.warning(
                            'Invalid reference "%s"; excluding.',
                            ref_text,
                        )
                        continue
                    elif invalid_references == "warn":
                        logger.warning(
                            'Invalid reference "%s"; including anyway.',
                            ref_text,
                        )

                # The scanner may tag a reference with a foreign versification
                # (e.g. "Ps 50:1 Vulg."). Map it into the database's scheme so
                # range keys are derived in the database's versification.
                if ref.versification is not None and ref.versification is not vers:
                    mapped = ref.map_to(vers)
                    if mapped is None:
                        ref_text = block.text[start_pos:end_pos]
                        logger.warning(
                            'Reference "%s" in versification "%s" could not be '
                            'mapped to "%s"; excluding.',
                            ref_text,
                            ref.versification.identifier,
                            versification,
                        )
                        continue
                    ref = mapped

                # Convert reference to integer range keys
                for verse_start, verse_end in ref.range_keys():
                    # Insert reference index entry
                    db.insert_reference(
                        content_id=content_id,
                        verse_start=verse_start,
                        verse_end=verse_end,
                        char_start=start_pos,
                        char_end=end_pos,
                    )
                    reference_count += 1
                    block_ranges.append((verse_start, verse_end))

            # A heading with references opens a commentary scope for the
            # section it introduces.
            if commentary_headings and block.heading_level is not None and block_ranges:
                open_heading_scopes.append(
                    (block.heading_level, content_id, block_ranges)
                )

            # Milestones extracted from this block's source text
            for milestone in block.milestones:
                if milestone.type in VALUE_MILESTONE_TYPES:
                    # "end" in any letter case ends the run of the last value.
                    value = milestone.value
                    if value.strip().lower() == MILESTONE_END:
                        value = MILESTONE_END
                    elif milestone.type == "date" and not _ISO_DATE_RE.fullmatch(value):
                        logger.warning(
                            'Date "%s" is not in ISO 8601 form (e.g. 1896-09-20); '
                            "it is recorded as written, but will not sort or "
                            "be found by its ISO form.",
                            value,
                        )
                    db.insert_milestone(
                        milestone.type, value, content_id, milestone.offset
                    )
                elif milestone.type == "scope":
                    if open_explicit is not None:
                        # A new scope marker (or "end") closes the open one.
                        # A marker at offset 0 stood before this block, so the
                        # closing scope excludes it; an inline marker shares
                        # the block.
                        scope_start, ranges = open_explicit
                        scope_end = (
                            content_id if milestone.offset > 0 else content_id - 1
                        )
                        _insert_scopes(
                            db, scope_start, max(scope_end, scope_start), ranges
                        )
                        open_explicit = None
                    if milestone.value.strip().lower() != "end":
                        ranges = _scope_ranges(
                            parser, vers, versification, milestone.value
                        )
                        if ranges:
                            open_explicit = (content_id, ranges)

        # Close scopes still open at the end of the document.
        if last_content_id is not None:
            for _, scope_start, ranges in open_heading_scopes:
                _insert_scopes(db, scope_start, last_content_id, ranges)
            if open_explicit is not None:
                scope_start, ranges = open_explicit
                _insert_scopes(db, scope_start, last_content_id, ranges)

        if reference_count == 0:
            logger.warning(
                "No references were indexed from %s. "
                "If no unrecognized abbreviation warnings appeared, "
                "the configured style may not match the document's citation format.",
                input_path.name,
            )


def index_documents(
    input_paths: Sequence[str | Path],
    output_path: str | Path,
    metadata: Mapping[str, object],
    ref_style: RefStyle,
    *,
    parser_sensitivity: Sensitivity = Sensitivity.VERSE,
    invalid_references: InvalidRefAction = "warn",
    check_abbreviations: bool = True,
    abbreviation_whitelist: list[str] | None = None,
    commentary_headings: bool = False,
    frontmatter_title_level: int | None = 1,
    on_document: Callable[[Path], None] | None = None,
) -> None:
    """Index one or more Markdown documents into a new SQLite database.

    The documents are indexed in order into one database, each as a document
    of its own. Any existing database at ``output_path`` is replaced, but only
    once the new one is complete: if indexing fails partway, the existing
    database is left untouched and no partial one is left behind.

    Args:
        input_paths: Paths to the input Markdown files, in order
        output_path: Path to output SQLite database file
        metadata: Document metadata dict (see :func:`index_document`)
        ref_style: RefStyle to use for parsing Bible references
        parser_sensitivity: Sensitivity level for reference scanning
        invalid_references: How to handle invalid references
        check_abbreviations: If True, warn about unrecognized abbreviations
        abbreviation_whitelist: Abbreviations to exclude from the check
        commentary_headings: If True, headings containing Bible references
            open commentary scopes
        frontmatter_title_level: Heading level for a frontmatter ``title``,
            or None to index no such heading
        on_document: Called with each input path just before it is indexed,
            e.g. to report progress

    Raises:
        FileNotFoundError: If an input file doesn't exist
        ValueError: If no input is given, the versification is invalid, or
            required metadata keys are missing

    """
    if not input_paths:
        raise ValueError("At least one input file is required")

    output_path = Path(output_path)
    # Built beside the destination so the final rename stays on one filesystem.
    building = output_path.with_name(f".{output_path.name}.{os.getpid()}.tmp")
    building.unlink(missing_ok=True)
    try:
        for raw_path in input_paths:
            input_path = Path(raw_path)
            if on_document is not None:
                on_document(input_path)
            index_document(
                input_path,
                building,
                metadata,
                ref_style,
                parser_sensitivity=parser_sensitivity,
                invalid_references=invalid_references,
                check_abbreviations=check_abbreviations,
                abbreviation_whitelist=abbreviation_whitelist,
                append=True,
                commentary_headings=commentary_headings,
                frontmatter_title_level=frontmatter_title_level,
            )
        os.replace(building, output_path)
    finally:
        building.unlink(missing_ok=True)


def get_index_stats(db_path: str | Path) -> dict[str, Any]:
    """Get statistics about an indexed database.

    Args:
        db_path: Path to SQLite database file

    Returns:
        Dictionary with statistics (block_count, reference_count,
        milestone_count, milestone_counts, scope_count, metadata).
        ``milestone_counts`` maps each milestone type the database uses to
        the number of values recorded for it.

    Raises:
        FileNotFoundError: If database doesn't exist
        IncompatibleDatabaseError: If the database is not a compatible
            versiref-search index

    """
    db_path = Path(db_path)
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    with Database(db_path) as db:
        db.validate_schema()
        return {
            "block_count": db.count_content_blocks(),
            "reference_count": db.count_references(),
            "milestone_count": db.count_milestones(),
            "milestone_counts": db.count_milestones_by_type(),
            "scope_count": db.count_scopes(),
            "metadata": db.get_all_metadata(),
        }
