"""Tests for the indexer module."""

import importlib.metadata
import logging
from pathlib import Path
from typing import NoReturn

import pytest

from versiref import RefStyle, Versification, standard_names
from versiref.search import (
    IncompatibleDatabaseError,
    find_unrecognized_abbreviations,
    get_index_stats,
    index_document,
    index_documents,
)
from versiref.search.database import SCHEMA_VERSION, Database
from versiref.search.models import RawMilestone

SAMPLE_MD = Path(__file__).parent / "data" / "irenaeus-ah-3.21.md"


def test_missing_input_raises(tmp_path: Path, ref_style: RefStyle) -> None:
    with pytest.raises(FileNotFoundError):
        index_document(
            input_path=tmp_path / "nonexistent.md",
            output_path=tmp_path / "out.db",
            metadata={"title": "Test", "versification": "eng"},
            ref_style=ref_style,
        )


def test_invalid_versification_raises(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    with pytest.raises(ValueError, match="versification"):
        index_document(
            input_path=minimal_md,
            output_path=tmp_path / "out.db",
            metadata={"title": "Test", "versification": "not_a_real_scheme"},
            ref_style=ref_style,
        )


def test_creates_database_file(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    assert not db_path.exists()
    index_document(
        input_path=minimal_md,
        output_path=db_path,
        metadata={"title": "Test", "versification": "eng"},
        ref_style=ref_style,
    )
    assert db_path.exists()


def test_reindex_replaces_by_default(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    meta = {"title": "Test", "versification": "eng"}
    index_document(minimal_md, db_path, meta, ref_style)
    first = get_index_stats(db_path)
    # Re-indexing the same source must not accumulate duplicate blocks.
    index_document(minimal_md, db_path, meta, ref_style)
    second = get_index_stats(db_path)
    assert second["block_count"] == first["block_count"]
    assert second["reference_count"] == first["reference_count"]


def test_append_accumulates(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    meta = {"title": "Test", "versification": "eng"}
    index_document(minimal_md, db_path, meta, ref_style)
    first = get_index_stats(db_path)
    index_document(minimal_md, db_path, meta, ref_style, append=True)
    second = get_index_stats(db_path)
    assert second["block_count"] == 2 * first["block_count"]
    assert second["reference_count"] == 2 * first["reference_count"]


def test_failed_reindex_leaves_existing_db_intact(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    meta = {"title": "Test", "versification": "eng"}
    index_document(minimal_md, db_path, meta, ref_style)
    before = get_index_stats(db_path)
    # A call that fails validation must not delete the good database.
    with pytest.raises(ValueError, match="Invalid versification"):
        index_document(
            minimal_md, db_path, {"title": "Bad", "versification": "nope"}, ref_style
        )
    after = get_index_stats(db_path)
    assert after["block_count"] == before["block_count"]


def test_block_count(indexed_db: Path) -> None:
    stats = get_index_stats(indexed_db)
    # minimal_md: h1, paragraph(Lk 1:28), h2, paragraph(Ps 45:10), paragraph = 5
    assert stats["block_count"] == 5


def test_reference_count(indexed_db: Path) -> None:
    stats = get_index_stats(indexed_db)
    # minimal_md has Lk 1:28 and Ps 45:10 — one entry each
    assert stats["reference_count"] == 2


def test_metadata_stored(indexed_db: Path) -> None:
    meta = get_index_stats(indexed_db)["metadata"]
    assert meta["title"] == "Test Document"
    assert meta["versification_scheme"] == "eng"
    assert meta["lang"] == "en"
    assert meta["author"] == "Test Author"
    assert meta["schema_version"] == SCHEMA_VERSION
    assert meta["format"] == "versiref-search"
    assert meta["versification_key_revision"] == str(
        Versification.named("eng").key_revision
    )
    assert meta["versiref_version"] == importlib.metadata.version("versiref")


def test_stats_rejects_unmarked_db(tmp_path: Path) -> None:
    path = tmp_path / "unmarked.db"
    with Database(path) as db:
        db.create_schema()
        db.set_metadata("schema_version", "1.0")
    with pytest.raises(IncompatibleDatabaseError, match="format"):
        get_index_stats(path)


def test_author_omitted_when_not_provided(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    index_document(
        input_path=minimal_md,
        output_path=db_path,
        metadata={"title": "No Author", "versification": "eng"},
        ref_style=ref_style,
    )
    meta = get_index_stats(db_path)["metadata"]
    assert "author" not in meta


def test_get_index_stats_missing_db(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        get_index_stats(tmp_path / "nonexistent.db")


def test_list_metadata_joined(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    index_document(
        input_path=minimal_md,
        output_path=db_path,
        metadata={
            "title": "Test",
            "versification": "eng",
            "author": ["Alice", "Bob"],
        },
        ref_style=ref_style,
    )
    meta = get_index_stats(db_path)["metadata"]
    assert meta["author"] == "Alice and Bob"


def test_extra_metadata_stored(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    index_document(
        input_path=minimal_md,
        output_path=db_path,
        metadata={
            "title": "Test",
            "versification": "eng",
            "translator": ["Paul Spilsbury"],
            "date": 2006,
        },
        ref_style=ref_style,
    )
    meta = get_index_stats(db_path)["metadata"]
    assert meta["translator"] == "Paul Spilsbury"
    assert meta["date"] == "2006"


def test_missing_required_metadata_raises(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    with pytest.raises(ValueError, match="title"):
        index_document(
            input_path=minimal_md,
            output_path=tmp_path / "out.db",
            metadata={"versification": "eng"},
            ref_style=ref_style,
        )


def test_sample_file_block_and_reference_counts(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    """Integration test: index the actual sample file and verify known counts."""
    db_path = tmp_path / "irenaeus.db"
    index_document(
        input_path=SAMPLE_MD,
        output_path=db_path,
        metadata={"title": "Irenaeus AH 3.21", "versification": "eng"},
        ref_style=ref_style,
    )
    stats = get_index_stats(db_path)
    assert stats["block_count"] == 13
    assert stats["reference_count"] == 5


# --- Tests for find_unrecognized_abbreviations ---


class TestFindUnrecognizedAbbreviations:
    def test_unrecognized_abbreviation_warns(
        self, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        text = "See PL 39:243 for details."
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            result = find_unrecognized_abbreviations(text, ref_style)
        assert "PL" in result
        assert 'Unrecognized abbreviation "PL"' in caplog.text

    def test_whitelist_suppresses_warning(
        self, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        text = "See PL 39:243 for details."
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            result = find_unrecognized_abbreviations(text, ref_style, whitelist=["PL"])
        assert result == {}
        assert "PL" not in caplog.text

    def test_recognized_abbreviation_no_warning(
        self, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        text = "See Gn 1:1 for the beginning."
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            result = find_unrecognized_abbreviations(text, ref_style)
        assert result == {}
        assert caplog.text == ""

    def test_numbered_book_abbreviation(
        self, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An unrecognized numbered book like '1 Foo' should report '1 Foo', not 'Foo'."""
        text = "See 1 Foo 3:4 for details."
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            result = find_unrecognized_abbreviations(text, ref_style)
        assert "1 Foo" in result
        assert "Foo" not in result

    def test_recognized_numbered_book_no_warning(
        self, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A recognized numbered book like '1 Sm' should not warn."""
        text = "See 1 Sm 1:1 for details."
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            result = find_unrecognized_abbreviations(text, ref_style)
        assert result == {}

    def test_dotted_abbreviation_is_checked(self, ref_style: RefStyle) -> None:
        result = find_unrecognized_abbreviations("See Foo. 3:4.", ref_style)
        assert "Foo." in result

    def test_roman_chapter_style_is_checked(self) -> None:
        style = RefStyle.from_dict(
            {
                "names": "la-vetus_abbreviationes",
                "chapter_verse_separator": ", ",
                "chapter_number_style": "roman",
            }
        )
        result = find_unrecognized_abbreviations("Vide Foo. III, 2.", style)
        assert "Foo." in result

    def test_whitelist_covers_dotted_and_numbered_forms(
        self, ref_style: RefStyle
    ) -> None:
        text = "See PL. 39:243, 1 PL 2:3, and PG 4:5."
        result = find_unrecognized_abbreviations(text, ref_style, whitelist=["PL"])
        assert list(result) == ["PG"]

    def test_non_default_separator(self, caplog: pytest.LogCaptureFixture) -> None:
        """With a '.' separator, 'PL 39.243' should be detected."""
        dot_style = RefStyle(
            names=standard_names("en-cmos_short"), chapter_verse_separator="."
        )
        text = "See PL 39.243 for details."
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            result = find_unrecognized_abbreviations(text, dot_style)
        assert "PL" in result

    def test_digit_only_abbreviation_not_reported(
        self, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A pattern like '1 39:243' where the book part is purely digits should not be reported."""
        text = "Column 1 39:243 is not a Bible reference."
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            result = find_unrecognized_abbreviations(text, ref_style)
        assert result == {}

    def test_whitelist_entry_suppresses_numbered_variant(
        self, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Whitelisting 'PL' should also suppress '1 PL', '3 PL', etc."""
        text = "1 PL 39:243\n\n3 PL 12:5 for details."
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            result = find_unrecognized_abbreviations(text, ref_style, whitelist=["PL"])
        assert result == {}


class TestCrossVersificationMapping:
    """Foreign-versification references must be mapped before keying.

    A reference tagged with a foreign versification identifier must be
    mapped to the database's versification before its range keys are derived.
    """

    @staticmethod
    def _vulg_style() -> RefStyle:
        style = RefStyle.named("en-cmos_short")
        style.also_recognize_versifications({"Vulg.": "vulgata"})
        return style

    def test_foreign_reference_stored_under_mapped_key(self, tmp_path: Path) -> None:
        """A Vulgate reference is stored under its mapped eng key.

        'Ps 50:3 Vulg.' in an eng database must be stored under the eng key
        for Ps 51:1 (1905100100), not the raw vulgata key (1905000300).
        """
        md = tmp_path / "test.md"
        md.write_text("Compare Ps 50:3 Vulg. with the psalm.", encoding="utf-8")
        db_path = tmp_path / "out.db"
        index_document(
            input_path=md,
            output_path=db_path,
            metadata={"title": "Test", "versification": "eng"},
            ref_style=self._vulg_style(),
        )
        with Database(db_path) as db:
            assert db.conn is not None
            rows = db.conn.execute(
                "SELECT verse_start, verse_end FROM reference_index"
            ).fetchall()
        keys = [(r["verse_start"], r["verse_end"]) for r in rows]
        assert keys == [(1905100100, 1905100100)]

    def test_native_reference_still_stored_natively(self, tmp_path: Path) -> None:
        """A reference without a foreign identifier keeps the db versification's keys."""
        md = tmp_path / "test.md"
        md.write_text("See Jn 3:16 here.", encoding="utf-8")
        db_path = tmp_path / "out.db"
        index_document(
            input_path=md,
            output_path=db_path,
            metadata={"title": "Test", "versification": "eng"},
            ref_style=self._vulg_style(),
        )
        with Database(db_path) as db:
            assert db.conn is not None
            rows = db.conn.execute(
                "SELECT verse_start, verse_end FROM reference_index"
            ).fetchall()
        keys = [(r["verse_start"], r["verse_end"]) for r in rows]
        assert keys == [(4300301600, 4300301600)]


class TestIndexDocumentAbbreviationCheck:
    def test_check_abbreviations_false_suppresses(
        self, tmp_path: Path, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        md = tmp_path / "test.md"
        md.write_text("See PL 39:243 for details.", encoding="utf-8")
        db_path = tmp_path / "out.db"
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            index_document(
                input_path=md,
                output_path=db_path,
                metadata={"title": "Test", "versification": "eng"},
                ref_style=ref_style,
                check_abbreviations=False,
            )
        assert "PL" not in caplog.text

    def test_check_abbreviations_default_warns(
        self, tmp_path: Path, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
    ) -> None:
        md = tmp_path / "test.md"
        md.write_text("See PL 39:243 for details.", encoding="utf-8")
        db_path = tmp_path / "out.db"
        with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
            index_document(
                input_path=md,
                output_path=db_path,
                metadata={"title": "Test", "versification": "eng"},
                ref_style=ref_style,
            )
        assert 'Unrecognized abbreviation "PL"' in caplog.text


# --- Milestones and commentary scopes ---

PAGED_MD = """\
# Chapter One

First paragraph citing Lk 1:28. <!-- page: 12 --> Text on page twelve.

<!-- page: 13 -->

Paragraph on page thirteen citing Ps 45:10.
"""

COMMENTARY_MD = """\
# Commentary

Introduction without references.

## The Pericope Adulterae (Jn 7:53-8:11)

Introductory comments on the pericope.

### On Jn 8:7

Comment about the sinless one casting the first stone.

### On Jn 8:11

Comment about neither do I condemn you.

## The Light of the World (Jn 8:12)

Comment on the light of the world.
"""


@pytest.fixture
def paged_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    md = tmp_path / "paged.md"
    md.write_text(PAGED_MD, encoding="utf-8")
    db_path = tmp_path / "paged.db"
    index_document(
        input_path=md,
        output_path=db_path,
        metadata={"title": "Paged", "versification": "eng"},
        ref_style=ref_style,
    )
    return db_path


@pytest.fixture
def commentary_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    md = tmp_path / "commentary.md"
    md.write_text(COMMENTARY_MD, encoding="utf-8")
    db_path = tmp_path / "commentary.db"
    index_document(
        input_path=md,
        output_path=db_path,
        metadata={"title": "Commentary", "versification": "eng"},
        ref_style=ref_style,
        commentary_headings=True,
    )
    return db_path


def test_page_milestones_indexed(paged_db: Path) -> None:
    stats = get_index_stats(paged_db)
    assert stats["milestone_count"] == 2
    with Database(paged_db) as db:
        # Block 2 holds the inline page-12 break; block 3 starts page 13.
        assert db.get_milestone_for_block(1, "page") is None
        assert db.get_milestone_for_block(3, "page") == "13"
        assert db.get_milestone_range("page", "12") == (2, 3)


def test_page_markers_stripped_from_content(paged_db: Path) -> None:
    with Database(paged_db) as db:
        row = db.get_content_by_id(2)
        assert row is not None
        _, text, _ = row
        assert "<!--" not in text
        assert "page" not in text.lower() or "page twelve" in text


MARG_MD = """\
# Chapter One

First excerpt citing Lk 1:28. <!-- marg: 667 --> Text of excerpt 667.

<!-- marg: 667a -->

Inserted excerpt citing Ps 45:10.
"""


@pytest.fixture
def marg_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    md = tmp_path / "marg.md"
    md.write_text(MARG_MD, encoding="utf-8")
    db_path = tmp_path / "marg.db"
    index_document(
        input_path=md,
        output_path=db_path,
        metadata={"title": "Marg", "versification": "eng"},
        ref_style=ref_style,
    )
    return db_path


def test_marg_milestones_indexed(marg_db: Path) -> None:
    stats = get_index_stats(marg_db)
    assert stats["milestone_count"] == 2
    with Database(marg_db) as db:
        # Block 2 holds the inline marg-667 marker; block 3 starts marg 667a.
        assert db.get_milestone_for_block(1, "marg") is None
        assert db.get_milestone_for_block(3, "marg") == "667a"
        assert db.get_milestone_range("marg", "667") == (2, 3)


def test_marg_markers_stripped_from_content(marg_db: Path) -> None:
    with Database(marg_db) as db:
        row = db.get_content_by_id(2)
        assert row is not None
        _, text, _ = row
        assert "<!--" not in text
        assert "marg" not in text.lower()


def test_heading_scopes_derived(commentary_db: Path) -> None:
    stats = get_index_stats(commentary_db)
    assert stats["scope_count"] == 4
    with Database(commentary_db) as db:
        # Blocks: 1 h1, 2 intro, 3 h2 pericope, 4 para, 5 h3 (8:7), 6 para,
        # 7 h3 (8:11), 8 para, 9 h2 (8:12), 10 para.
        scopes = {
            (bs, be, vs, ve) for _, bs, be, vs, ve in db.search_scopes(0, 9999999999)
        }
        assert (3, 8, 4300705300, 4300801100) in scopes  # pericope section
        assert (5, 6, 4300800700, 4300800700) in scopes  # per-verse section
        assert (7, 8, 4300801100, 4300801100) in scopes  # per-verse section
        assert (9, 10, 4300801200, 4300801200) in scopes  # sibling section to end


def test_heading_scopes_off_by_default(tmp_path: Path, ref_style: RefStyle) -> None:
    md = tmp_path / "commentary.md"
    md.write_text(COMMENTARY_MD, encoding="utf-8")
    db_path = tmp_path / "plain.db"
    index_document(
        input_path=md,
        output_path=db_path,
        metadata={"title": "Commentary", "versification": "eng"},
        ref_style=ref_style,
    )
    assert get_index_stats(db_path)["scope_count"] == 0


EXPLICIT_SCOPE_MD = """\
# Appendix

<!-- scope: Jn 7:53-8:11 -->

Out-of-order commentary on the pericope, first paragraph.

Second paragraph.

<!-- scope: end -->

Unrelated closing paragraph.
"""


def test_explicit_scope_markers(tmp_path: Path, ref_style: RefStyle) -> None:
    md = tmp_path / "appendix.md"
    md.write_text(EXPLICIT_SCOPE_MD, encoding="utf-8")
    db_path = tmp_path / "appendix.db"
    index_document(
        input_path=md,
        output_path=db_path,
        metadata={"title": "Appendix", "versification": "eng"},
        ref_style=ref_style,
    )
    with Database(db_path) as db:
        scopes = [
            (bs, be, vs, ve) for _, bs, be, vs, ve in db.search_scopes(0, 9999999999)
        ]
        # Blocks: 1 h1, 2-3 commentary paragraphs, 4 closing paragraph.
        assert scopes == [(2, 3, 4300705300, 4300801100)]


def test_explicit_scope_open_at_document_end(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    md = tmp_path / "openend.md"
    md.write_text(
        "First paragraph.\n\n<!-- scope: Jn 8:7 -->\n\nCommentary paragraph.\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "openend.db"
    index_document(
        input_path=md,
        output_path=db_path,
        metadata={"title": "Open", "versification": "eng"},
        ref_style=ref_style,
    )
    with Database(db_path) as db:
        scopes = [(bs, be) for _, bs, be, _, _ in db.search_scopes(0, 9999999999)]
        assert scopes == [(2, 2)]


def test_invalid_scope_reference_warns_and_skips(
    tmp_path: Path, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
) -> None:
    md = tmp_path / "bad.md"
    md.write_text(
        "<!-- scope: Not A Ref 99 -->\n\nA paragraph with Lk 1:28.\n", encoding="utf-8"
    )
    db_path = tmp_path / "bad.db"
    with caplog.at_level(logging.WARNING):
        index_document(
            input_path=md,
            output_path=db_path,
            metadata={"title": "Bad", "versification": "eng"},
            ref_style=ref_style,
        )
    assert any("could not be parsed" in r.message for r in caplog.records)
    assert get_index_stats(db_path)["scope_count"] == 0


# --- YAML frontmatter ---

FRONTMATTER_MD = """\
---
date: 1898-09-05
description: Encyclical of Pope Leo XIII on the Rosary
source: "https://www.vatican.va/x.html"
title: Diuturni Temporis
---

Opening paragraph referencing Lk 1:28.

## Section A

Second paragraph citing Ps 45:10.
"""


@pytest.fixture
def frontmatter_md(tmp_path: Path) -> Path:
    path = tmp_path / "frontmatter.md"
    path.write_text(FRONTMATTER_MD, encoding="utf-8")
    return path


def _blocks(db_path: Path) -> list[tuple[str, int | None]]:
    """Return (block_text, heading_level) for every block in document order."""
    with Database(db_path) as db:
        count = db.count_content_blocks()
        return [(text, level) for _, text, level in db.get_content_range(1, count)]


def test_frontmatter_not_indexed_as_content(
    tmp_path: Path, frontmatter_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    index_document(
        input_path=frontmatter_md,
        output_path=db_path,
        metadata={"title": "Test", "versification": "eng"},
        ref_style=ref_style,
    )
    texts = [text for text, _ in _blocks(db_path)]
    assert not any("vatican.va" in text for text in texts)
    assert not any("description:" in text for text in texts)


def test_frontmatter_title_indexed_as_heading(
    tmp_path: Path, frontmatter_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    index_document(
        input_path=frontmatter_md,
        output_path=db_path,
        metadata={"title": "Test", "versification": "eng"},
        ref_style=ref_style,
    )
    assert _blocks(db_path)[0] == ("# Diuturni Temporis", 1)


def test_frontmatter_title_level_none(
    tmp_path: Path, frontmatter_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "out.db"
    index_document(
        input_path=frontmatter_md,
        output_path=db_path,
        metadata={"title": "Test", "versification": "eng"},
        ref_style=ref_style,
        frontmatter_title_level=None,
    )
    first_text, first_level = _blocks(db_path)[0]
    assert first_level is None
    assert first_text.startswith("Opening paragraph")


def test_frontmatter_references_still_indexed(
    tmp_path: Path, frontmatter_md: Path, ref_style: RefStyle
) -> None:
    """Stripping frontmatter must not disturb the reference count."""
    db_path = tmp_path / "out.db"
    index_document(
        input_path=frontmatter_md,
        output_path=db_path,
        metadata={"title": "Test", "versification": "eng"},
        ref_style=ref_style,
    )
    assert get_index_stats(db_path)["reference_count"] == 2


def test_frontmatter_excluded_from_abbreviation_check(
    tmp_path: Path, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
) -> None:
    """A URL or date in frontmatter must not be read as a citation."""
    path = tmp_path / "doc.md"
    path.write_text(
        "---\nsource: https://example.org/hf_l-xiii_enc_05091898.html\n"
        "title: Doc\n---\n\nPlain body text.\n",
        encoding="utf-8",
    )
    with caplog.at_level(logging.WARNING):
        index_document(
            input_path=path,
            output_path=tmp_path / "out.db",
            metadata={"title": "Test", "versification": "eng"},
            ref_style=ref_style,
        )
    assert "Unrecognized abbreviation" not in caplog.text


def test_malformed_frontmatter_warns_once(
    tmp_path: Path, ref_style: RefStyle, caplog: pytest.LogCaptureFixture
) -> None:
    """The document is split once, not once per pass over it."""
    path = tmp_path / "doc.md"
    path.write_text(
        "---\nsource: *Audiences of Pope John Paul II* (LEV, 2014)\n---\n\nBody.\n",
        encoding="utf-8",
    )
    with caplog.at_level(logging.WARNING):
        index_document(
            input_path=path,
            output_path=tmp_path / "out.db",
            metadata={"title": "Test", "versification": "eng"},
            ref_style=ref_style,
        )
    assert caplog.text.count("not valid YAML") == 1


# --- Frontmatter and milestones together ---

# A document carrying both frontmatter and a page marker in its opening block.
# No real corpus is likely to be both a compilation (which is what gives
# documents frontmatter) and a page-marked edition of a single work, but the
# combination is what would expose a milestone offset shifted by the strip.
MARKED_BODY = """\
TO THE VENERABLE BRETHREN, PATRIARCHS, PRIMATES, <!-- page: 41 --> ARCHBISHOPS \
AND OTHER LOCAL ORDINARIES, citing Lk 1:28.

<!-- page: 42 -->

A paragraph opening the second page.

## A Section

Text citing Ps 45:10 with a break <!-- page: 43 --> partway through it.
"""

FRONTMATTER_VARIANT = (
    "---\n"
    "date: 1954-10-11\n"
    "description: |\n"
    "  An encyclical, described over\n"
    "  more than one line.\n"
    'source: "https://example.org/ad-caeli-reginam.html"\n'
    "title: Ad Caeli Reginam\n"
    "---\n\n" + MARKED_BODY
)

# The same document with the frontmatter resolved by hand into the date marker
# and heading that indexing would synthesize from it.
RESOLVED_VARIANT = "<!-- date: 1954-10-11 -->\n\n# Ad Caeli Reginam\n\n" + MARKED_BODY


def _index_contents(
    tmp_path: Path, name: str, text: str, ref_style: RefStyle
) -> tuple[list[tuple[int, str, int | None]], dict[int, list[RawMilestone]]]:
    """Index Markdown text and return its blocks and milestones."""
    source = tmp_path / f"{name}.md"
    source.write_text(text, encoding="utf-8")
    db_path = tmp_path / f"{name}.db"
    index_document(
        input_path=source,
        output_path=db_path,
        metadata={"title": "Test", "versification": "eng"},
        ref_style=ref_style,
    )
    with Database(db_path) as db:
        count = db.count_content_blocks()
        blocks = db.get_content_range(1, count)
        milestones = db.get_milestones_in_range(1, count)
    return blocks, milestones


def test_frontmatter_strip_leaves_milestones_undisturbed(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    """Stripping frontmatter must not shift milestone offsets.

    Compares the same document twice: once with frontmatter for indexing to
    strip and replace with a title heading, once with that heading written
    out by hand. Asserting the two agree tests the invariant itself, rather
    than particular offsets that would change with the fixture text.
    """
    with_fm, with_fm_milestones = _index_contents(
        tmp_path, "frontmatter", FRONTMATTER_VARIANT, ref_style
    )
    resolved, resolved_milestones = _index_contents(
        tmp_path, "resolved", RESOLVED_VARIANT, ref_style
    )
    assert with_fm == resolved
    assert with_fm_milestones == resolved_milestones


def test_milestone_in_block_after_stripped_frontmatter(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    """The marker is stripped from the text, its offset recorded in it."""
    blocks, milestones = _index_contents(
        tmp_path, "frontmatter", FRONTMATTER_VARIANT, ref_style
    )
    # Block 1 is the synthesized title; block 2 opens the document.
    assert blocks[0][1] == "# Ad Caeli Reginam"
    marker = milestones[2][0]
    assert marker.value == "41"
    text = blocks[1][1]
    assert "<!-- page: 41 -->" not in text
    assert text[: marker.offset].endswith("PRIMATES, ")
    assert text[marker.offset :].startswith("ARCHBISHOPS")


def test_reserved_metadata_keys_are_not_stored(
    tmp_path: Path,
    minimal_md: Path,
    ref_style: RefStyle,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A document's metadata cannot overwrite the keys that identify the index."""
    db_path = tmp_path / "reserved.db"
    with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
        index_document(
            input_path=minimal_md,
            output_path=db_path,
            metadata={
                "title": "T",
                "versification": "eng",
                "format": "book",
                "schema_version": "9.9",
                "versification_scheme": "lxx",
                "versification_key_revision": "99",
                "versiref_version": "9.9.9",
            },
            ref_style=ref_style,
        )
    assert 'Metadata key "format" is reserved' in caplog.text
    metadata = get_index_stats(db_path)["metadata"]  # raises if unreadable
    assert metadata["format"] == "versiref-search"
    assert metadata["schema_version"] == SCHEMA_VERSION
    assert metadata["versification_scheme"] == "eng"
    assert metadata["versification_key_revision"] != "99"
    assert metadata["versiref_version"] != "9.9.9"


# --- Failed indexing leaves the database as it was ---


def _block_count(db_path: Path) -> int:
    count = get_index_stats(db_path)["block_count"]
    assert isinstance(count, int)
    return count


def test_failed_rebuild_keeps_the_existing_database(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "kept.db"
    metadata = {"title": "T", "versification": "eng"}
    index_document(minimal_md, db_path, metadata, ref_style)
    before = _block_count(db_path)

    with pytest.raises(ValueError, match="Invalid versification"):
        index_document(
            minimal_md, db_path, {"title": "T", "versification": "nonesuch"}, ref_style
        )
    assert _block_count(db_path) == before
    assert [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"] == []


def test_failed_multi_file_rebuild_leaves_no_partial_database(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "multi.db"
    metadata = {"title": "T", "versification": "eng"}
    with pytest.raises(FileNotFoundError):
        index_documents(
            [minimal_md, tmp_path / "missing.md"], db_path, metadata, ref_style
        )
    assert not db_path.exists()
    assert [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"] == []


def test_index_documents_reports_each_document(
    tmp_path: Path, minimal_md: Path, ref_style: RefStyle
) -> None:
    db_path = tmp_path / "two.db"
    seen: list[Path] = []
    index_documents(
        [minimal_md, minimal_md],
        db_path,
        {"title": "T", "versification": "eng"},
        ref_style,
        on_document=seen.append,
    )
    assert seen == [minimal_md, minimal_md]
    single = tmp_path / "one.db"
    index_document(
        minimal_md, single, {"title": "T", "versification": "eng"}, ref_style
    )
    assert _block_count(db_path) == 2 * _block_count(single)


def test_failed_append_rolls_back(
    tmp_path: Path,
    minimal_md: Path,
    ref_style: RefStyle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "appended.db"
    metadata = {"title": "T", "versification": "eng"}
    index_document(minimal_md, db_path, metadata, ref_style)
    before = _block_count(db_path)

    def fail(*args: object, **kwargs: object) -> NoReturn:
        raise RuntimeError("boom")

    monkeypatch.setattr(Database, "insert_reference", fail)
    with pytest.raises(RuntimeError):
        index_document(minimal_md, db_path, metadata, ref_style, append=True)
    monkeypatch.undo()
    assert _block_count(db_path) == before


# --- Date milestones ---


def _date_milestones(db_path: Path) -> list[tuple[int, str]]:
    with Database(db_path) as db:
        count = db.count_content_blocks()
        found = db.get_milestones_in_range(1, count, types=("date",))
    return [(block, m.value) for block, ms in found.items() for m in ms]


def _index_text(
    tmp_path: Path, ref_style: RefStyle, text: str, name: str = "dated"
) -> Path:
    source = tmp_path / f"{name}.md"
    source.write_text(text, encoding="utf-8")
    db_path = tmp_path / f"{name}.db"
    index_document(source, db_path, {"title": "T", "versification": "eng"}, ref_style)
    return db_path


def test_frontmatter_date_dates_the_document_from_its_first_block(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    db_path = _index_text(
        tmp_path, ref_style, "---\ndate: 1896-09-20\ntitle: Fidentem\n---\n\nText.\n"
    )
    assert _date_milestones(db_path) == [(1, "1896-09-20")]
    assert get_index_stats(db_path)["milestone_counts"] == {"date": 1}


def test_frontmatter_date_without_title_heading(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    db_path = _index_text(tmp_path, ref_style, "---\ndate: 1896-09\n---\n\nText.\n")
    assert _date_milestones(db_path) == [(1, "1896-09")]


def test_opening_date_marker_overrides_frontmatter(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    db_path = _index_text(
        tmp_path,
        ref_style,
        "---\ndate: 1896-09-20\n---\n\n<!-- date: 1900-01-01 -->\n\nText.\n",
    )
    assert _date_milestones(db_path) == [(1, "1900-01-01")]


def test_date_markers_within_a_document(tmp_path: Path, ref_style: RefStyle) -> None:
    db_path = _index_text(
        tmp_path,
        ref_style,
        "<!-- date: 1890-01-01 -->\n\nFirst letter.\n\n"
        "<!-- date: 1891-02-02 -->\n\nSecond letter.\n",
    )
    assert _date_milestones(db_path) == [(1, "1890-01-01"), (2, "1891-02-02")]


@pytest.mark.parametrize("value", ["January 28, 1987", "6 December 1995", "1987-1-28"])
def test_non_iso_date_is_kept_and_reported(
    tmp_path: Path, ref_style: RefStyle, caplog: pytest.LogCaptureFixture, value: str
) -> None:
    with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
        db_path = _index_text(
            tmp_path, ref_style, f'---\ndate: "{value}"\n---\n\nText.\n'
        )
    assert _date_milestones(db_path) == [(1, value)]
    assert f'Date "{value}" is not in ISO 8601 form' in caplog.text


@pytest.mark.parametrize("value", ["1896", "1896-09", "1896-09-20"])
def test_iso_date_of_any_precision_draws_no_warning(
    tmp_path: Path, ref_style: RefStyle, caplog: pytest.LogCaptureFixture, value: str
) -> None:
    with caplog.at_level(logging.WARNING, logger="versiref.search.indexer"):
        _index_text(tmp_path, ref_style, f"<!-- date: {value} -->\n\nText.\n")
    assert "ISO 8601" not in caplog.text
