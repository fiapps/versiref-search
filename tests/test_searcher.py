"""Tests for the searcher module."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from versiref import RefStyle
from versiref.search import (
    AmbiguousSectionError,
    IncompatibleDatabaseError,
    SectionTooLargeError,
    get_context,
    get_marg_context,
    get_page_context,
    get_section_by_block,
    get_section_by_heading,
    get_toc,
    index_document,
    search_commentary,
    search_database,
)
from versiref.search.database import Database
from versiref.search.searcher import _milestone_sort_key, _nearby_milestone_hint


@pytest.fixture
def multi_section_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Build a database with two sibling level-2 sections under two level-1 chapters.

    Block layout:
      1  # Chapter One        (h1)
      2  Intro paragraph.
      3  ## Reading           (h2)
      4  First reading paragraph.
      5  ## Reading           (h2)
      6  Second reading paragraph.
      7  # Chapter Two         (h1)
      8  Chapter two paragraph.
    """
    content = (
        "# Chapter One\n\n"
        "Intro paragraph.\n\n"
        "## Reading\n\n"
        "First reading paragraph.\n\n"
        "## Reading\n\n"
        "Second reading paragraph.\n\n"
        "# Chapter Two\n\n"
        "Chapter two paragraph.\n"
    )
    md = tmp_path / "multi.md"
    md.write_text(content, encoding="utf-8")
    db = tmp_path / "multi.db"
    index_document(
        input_path=md,
        output_path=db,
        metadata={"title": "Multi", "versification": "eng", "lang": "en"},
        ref_style=ref_style,
    )
    return db


# --- Error cases ---


def test_no_query_raises(indexed_db: Path, ref_style: RefStyle) -> None:
    with pytest.raises(ValueError, match="At least one"):
        search_database(indexed_db, ref_style)


def test_missing_db_raises(tmp_path: Path, ref_style: RefStyle) -> None:
    with pytest.raises(FileNotFoundError):
        search_database(tmp_path / "nonexistent.db", ref_style, string_query="text")


def test_invalid_reference_raises(indexed_db: Path, ref_style: RefStyle) -> None:
    with pytest.raises(ValueError, match="reference query 'NotABook 99:99'"):
        search_database(indexed_db, ref_style, reference_query="NotABook 99:99")


@pytest.fixture
def unmarked_db(tmp_path: Path) -> Path:
    """Build a schema-correct database with no 'format' marker (legacy-style)."""
    path = tmp_path / "unmarked.db"
    with Database(path) as db:
        db.create_schema()
        db.set_metadata("schema_version", "1.0")
        db.set_metadata("versification_scheme", "eng")
    return path


def test_search_rejects_unmarked_db(unmarked_db: Path, ref_style: RefStyle) -> None:
    with pytest.raises(IncompatibleDatabaseError, match="format"):
        search_database(unmarked_db, ref_style, string_query="text")


def test_string_search_rejects_other_key_revision(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    # String searches use no verse keys but refuse the database all the same.
    with Database(indexed_db) as db:
        db.set_metadata("versification_key_revision", "0")
    with pytest.raises(IncompatibleDatabaseError, match="revision 0"):
        search_database(indexed_db, ref_style, string_query="text")


def test_toc_rejects_unmarked_db(unmarked_db: Path) -> None:
    with pytest.raises(IncompatibleDatabaseError, match="format"):
        get_toc(unmarked_db)


def test_context_rejects_unmarked_db(unmarked_db: Path) -> None:
    with pytest.raises(IncompatibleDatabaseError, match="format"):
        get_context(unmarked_db, 1, 1)


# --- Reference search ---


def test_reference_search_finds_correct_block(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    results = search_database(indexed_db, ref_style, reference_query="Lk 1:28")
    assert len(results) == 1
    assert "Lk 1:28" in results[0].block_text


def test_reference_search_second_reference(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    results = search_database(indexed_db, ref_style, reference_query="Ps 45:10")
    assert len(results) == 1
    assert "Ps 45:10" in results[0].block_text


def test_reference_search_no_match(indexed_db: Path, ref_style: RefStyle) -> None:
    results = search_database(indexed_db, ref_style, reference_query="Jn 3:16")
    assert results == []


def test_reference_search_range_overlap(indexed_db: Path, ref_style: RefStyle) -> None:
    """A verse-range query matches a point reference that falls within it."""
    results = search_database(indexed_db, ref_style, reference_query="Lk 1:1-50")
    assert any("Lk 1:28" in r.block_text for r in results)


def test_reference_search_highlights_match(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    """Reference-only hits wrap the cited reference in <mark> tags."""
    results = search_database(indexed_db, ref_style, reference_query="Lk 1:28")
    assert len(results) == 1
    assert "<mark>Lk 1:28</mark>" in results[0].block_text


# --- String search ---


def test_string_search_found(indexed_db: Path, ref_style: RefStyle) -> None:
    # "paragraph" appears in all three body paragraphs of minimal_md
    results = search_database(indexed_db, ref_style, string_query="paragraph")
    assert len(results) == 3


def test_string_search_case_insensitive(indexed_db: Path, ref_style: RefStyle) -> None:
    lower = search_database(indexed_db, ref_style, string_query="paragraph")
    upper = search_database(indexed_db, ref_style, string_query="PARAGRAPH")
    assert len(lower) == len(upper)


def test_string_search_no_match(indexed_db: Path, ref_style: RefStyle) -> None:
    results = search_database(indexed_db, ref_style, string_query="xyznotfound")
    assert results == []


def test_string_search_highlights(indexed_db: Path, ref_style: RefStyle) -> None:
    """String search results contain <mark> tags around matches."""
    results = search_database(indexed_db, ref_style, string_query="paragraph")
    assert len(results) > 0
    for result in results:
        assert "<mark>paragraph</mark>" in result.block_text.lower()


# --- Combined search ---


def test_combined_search_union(indexed_db: Path, ref_style: RefStyle) -> None:
    # reference finds Lk 1:28 block; string finds Ps 45:10 block — distinct blocks
    results = search_database(
        indexed_db, ref_style, reference_query="Lk 1:28", string_query="Ps"
    )
    assert len(results) == 2


def test_combined_search_prefers_highlighted(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    """When both queries match the same block, the highlighted version is used."""
    results = search_database(
        indexed_db, ref_style, reference_query="Lk 1:28", string_query="Opening"
    )
    assert len(results) == 1
    assert "<mark>" in results[0].block_text


# --- Heading context ---


def test_include_headings_true(indexed_db: Path, ref_style: RefStyle) -> None:
    # Ps 45:10 block is under "# Chapter One" and "## Section A"
    results = search_database(
        indexed_db, ref_style, reference_query="Ps 45:10", include_headings=True
    )
    assert len(results) == 1
    ctx = results[0].heading_context
    assert 1 in ctx  # Chapter One
    assert 2 in ctx  # Section A


def test_include_headings_false(indexed_db: Path, ref_style: RefStyle) -> None:
    results = search_database(
        indexed_db, ref_style, reference_query="Ps 45:10", include_headings=False
    )
    assert len(results) == 1
    assert results[0].heading_context == {}


def test_results_in_document_order(indexed_db: Path, ref_style: RefStyle) -> None:
    results = search_database(indexed_db, ref_style, string_query="paragraph")
    ids = [r.block_id for r in results]
    assert ids == sorted(ids)


# --- Block-range limits (start_id / end_id) ---


def test_start_id_excludes_earlier_matches(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    """A start_id past the matching block yields no results."""
    # Lk 1:28 is in block 2
    results = search_database(
        indexed_db, ref_style, reference_query="Lk 1:28", start_id=3
    )
    assert results == []


def test_end_id_excludes_later_matches(indexed_db: Path, ref_style: RefStyle) -> None:
    """An end_id before the matching block yields no results."""
    # Ps 45:10 is in block 4
    results = search_database(
        indexed_db, ref_style, reference_query="Ps 45:10", end_id=3
    )
    assert results == []


def test_start_and_end_include_match(indexed_db: Path, ref_style: RefStyle) -> None:
    """A range that brackets the matching block returns it."""
    results = search_database(
        indexed_db, ref_style, reference_query="Ps 45:10", start_id=3, end_id=5
    )
    assert len(results) == 1
    assert results[0].block_id == 4


def test_string_search_limited_by_range(indexed_db: Path, ref_style: RefStyle) -> None:
    """String search honors start_id/end_id — only blocks in range are returned."""
    # "paragraph" appears in blocks 2, 4, and 5. Restricting to 4-5 yields 2.
    results = search_database(
        indexed_db, ref_style, string_query="paragraph", start_id=4, end_id=5
    )
    assert len(results) == 2
    assert [r.block_id for r in results] == [4, 5]


def test_start_id_alone(indexed_db: Path, ref_style: RefStyle) -> None:
    """Only start_id given — no upper bound."""
    results = search_database(
        indexed_db, ref_style, string_query="paragraph", start_id=4
    )
    assert [r.block_id for r in results] == [4, 5]


def test_end_id_alone(indexed_db: Path, ref_style: RefStyle) -> None:
    """Only end_id given — no lower bound."""
    results = search_database(indexed_db, ref_style, string_query="paragraph", end_id=2)
    assert [r.block_id for r in results] == [2]


def test_start_id_greater_than_end_id_raises(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    with pytest.raises(ValueError, match="start_id"):
        search_database(
            indexed_db, ref_style, string_query="paragraph", start_id=5, end_id=2
        )


# --- get_context ---


def test_get_context_full_range(indexed_db: Path) -> None:
    blocks = get_context(indexed_db, start_id=1, end_id=5, include_headings=False)
    assert len(blocks) == 5


def test_get_context_partial_range(indexed_db: Path) -> None:
    blocks = get_context(indexed_db, start_id=2, end_id=4, include_headings=False)
    assert len(blocks) == 3
    assert all(2 <= b.id <= 4 for b in blocks)


def test_get_context_with_headings(indexed_db: Path) -> None:
    # Block 4 is the Ps 45:10 paragraph; it has h1 and h2 headings preceding it
    blocks = get_context(indexed_db, start_id=4, end_id=4, include_headings=True)
    heading_blocks = [b for b in blocks if b.heading_level is not None]
    assert len(heading_blocks) == 2


def test_get_context_without_headings(indexed_db: Path) -> None:
    blocks = get_context(indexed_db, start_id=4, end_id=4, include_headings=False)
    assert all(b.heading_level is None for b in blocks)


def test_get_context_empty_range(indexed_db: Path) -> None:
    blocks = get_context(indexed_db, start_id=100, end_id=200, include_headings=False)
    assert blocks == []


def test_get_context_missing_db(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        get_context(tmp_path / "nonexistent.db", start_id=1, end_id=5)


# --- get_section_by_block ---
# indexed_db layout: 1 "# Chapter One", 2 para (Lk 1:28), 3 "## Section A",
# 4 para (Ps 45:10), 5 para.


def test_section_by_block_returns_whole_section(indexed_db: Path) -> None:
    blocks = get_section_by_block(indexed_db, block_id=4, level=2)
    assert [b.id for b in blocks] == [3, 4, 5]
    assert blocks[0].heading_level == 2


def test_section_by_block_level_one_spans_document(indexed_db: Path) -> None:
    blocks = get_section_by_block(indexed_db, block_id=2, level=1)
    assert [b.id for b in blocks] == [1, 2, 3, 4, 5]


def test_section_by_block_not_under_requested_level(indexed_db: Path) -> None:
    # Block 2 sits under the h1 only; there is no enclosing h2.
    with pytest.raises(ValueError, match="not within a level-2 section"):
        get_section_by_block(indexed_db, block_id=2, level=2)


def test_section_by_block_include_headings_prepends_ancestors(indexed_db: Path) -> None:
    blocks = get_section_by_block(
        indexed_db, block_id=4, level=2, include_headings=True
    )
    # h1 (block 1) is prepended; the section itself opens with h2 (block 3).
    assert [b.id for b in blocks] == [1, 3, 4, 5]
    assert blocks[0].heading_level == 1


def test_section_by_block_too_large_raises(indexed_db: Path) -> None:
    with pytest.raises(SectionTooLargeError) as exc:
        get_section_by_block(indexed_db, block_id=2, level=1, max_blocks=2)
    assert exc.value.block_count == 5
    assert exc.value.max_blocks == 2


def test_section_by_block_invalid_level(indexed_db: Path) -> None:
    with pytest.raises(ValueError, match="level must be between 1 and 6"):
        get_section_by_block(indexed_db, block_id=4, level=0)


def test_section_by_block_end_before_start(indexed_db: Path) -> None:
    with pytest.raises(ValueError, match="must not be less than"):
        get_section_by_block(indexed_db, block_id=4, level=2, end_id=2)


def test_section_by_block_missing_db(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        get_section_by_block(tmp_path / "nope.db", block_id=1, level=1)


# --- get_section_by_block boundary behaviour (multi_section_db) ---


def test_section_stops_at_sibling_heading(multi_section_db: Path) -> None:
    # Block 4 is under the first "## Reading" (block 3); the section ends
    # before the next h2 at block 5.
    blocks = get_section_by_block(multi_section_db, block_id=4, level=2)
    assert [b.id for b in blocks] == [3, 4]


def test_section_stops_at_shallower_heading(multi_section_db: Path) -> None:
    # Block 6 is under the second "## Reading" (block 5); a level-1 heading
    # (block 7) closes it even though it is shallower than the section level.
    blocks = get_section_by_block(multi_section_db, block_id=6, level=2)
    assert [b.id for b in blocks] == [5, 6]


def test_section_by_block_span_multiple(multi_section_db: Path) -> None:
    # Spanning blocks 4..6 pulls both "## Reading" sections, stopping at the
    # level-1 heading (block 7).
    blocks = get_section_by_block(multi_section_db, block_id=4, level=2, end_id=6)
    assert [b.id for b in blocks] == [3, 4, 5, 6]


# --- get_section_by_heading ---


def test_section_by_heading_returns_section(indexed_db: Path) -> None:
    blocks = get_section_by_heading(indexed_db, "Section A", level=2)
    assert [b.id for b in blocks] == [3, 4, 5]


def test_section_by_heading_case_insensitive(indexed_db: Path) -> None:
    blocks = get_section_by_heading(indexed_db, "section a", level=2)
    assert [b.id for b in blocks] == [3, 4, 5]


def test_section_by_heading_no_match(indexed_db: Path) -> None:
    with pytest.raises(ValueError, match="No level-2 heading matches"):
        get_section_by_heading(indexed_db, "Nonexistent", level=2)


def test_section_by_heading_ambiguous(multi_section_db: Path) -> None:
    with pytest.raises(AmbiguousSectionError) as exc:
        get_section_by_heading(multi_section_db, "Reading", level=2)
    assert [c.id for c in exc.value.candidates] == [3, 5]


def test_section_by_heading_invalid_level(indexed_db: Path) -> None:
    with pytest.raises(ValueError, match="level must be between 1 and 6"):
        get_section_by_heading(indexed_db, "Section A", level=7)


# --- get_toc ---


def test_get_toc_default_depth(indexed_db: Path) -> None:
    """Default depth=2 returns both h1 and h2 headings from minimal_md."""
    toc = get_toc(indexed_db)
    assert [(b.id, b.heading_level, b.text) for b in toc] == [
        (1, 1, "# Chapter One"),
        (3, 2, "## Section A"),
    ]


def test_get_toc_depth_one(indexed_db: Path) -> None:
    """Depth=1 only includes h1 headings."""
    toc = get_toc(indexed_db, depth=1)
    assert [b.id for b in toc] == [1]


def test_get_toc_respects_range(indexed_db: Path) -> None:
    """start_id / end_id narrow the toc to the given block range."""
    toc = get_toc(indexed_db, start_id=2)
    assert [b.id for b in toc] == [3]
    toc = get_toc(indexed_db, end_id=2)
    assert [b.id for b in toc] == [1]


def test_get_toc_invalid_depth(indexed_db: Path) -> None:
    with pytest.raises(ValueError, match="depth"):
        get_toc(indexed_db, depth=0)
    with pytest.raises(ValueError, match="depth"):
        get_toc(indexed_db, depth=7)


def test_get_toc_start_gt_end(indexed_db: Path) -> None:
    with pytest.raises(ValueError, match="start_id"):
        get_toc(indexed_db, start_id=5, end_id=2)


def test_get_toc_missing_db(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        get_toc(tmp_path / "nonexistent.db")


# --- Versification mapping ---


def test_query_versification_none_uses_db_scheme(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    """Default query_versification=None uses the database's own scheme."""
    results = search_database(
        indexed_db, ref_style, reference_query="Lk 1:28", query_versification=None
    )
    assert len(results) == 1
    assert "Lk 1:28" in results[0].block_text


def test_query_versification_same_as_db(indexed_db: Path, ref_style: RefStyle) -> None:
    """When query_versification matches the db scheme, no mapping is needed."""
    results = search_database(
        indexed_db, ref_style, reference_query="Lk 1:28", query_versification="eng"
    )
    assert len(results) == 1
    assert "Lk 1:28" in results[0].block_text


def test_query_versification_different_from_db(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    """When query_versification differs, the reference is mapped to the db scheme."""
    from versiref import RefParser, Versification
    from versiref.search import index_document

    # Index a document using lxx versification.
    # In LXX, Ps 22:1 corresponds to eng Ps 23:1.
    md_path = tmp_path / "lxx_test.md"
    md_path.write_text("# Test\n\nA paragraph citing Ps 22:1.\n", encoding="utf-8")
    db_path = tmp_path / "lxx_test.db"

    # Build a parser for lxx to verify the reference parses there
    v_lxx = Versification.named("lxx")
    p = RefParser(ref_style, v_lxx)
    ref = p.parse("Ps 22:1")
    assert ref is not None

    index_document(
        input_path=md_path,
        output_path=db_path,
        metadata={"title": "LXX Test", "versification": "lxx", "lang": "en"},
        ref_style=ref_style,
    )

    # Search using eng versification for Ps 23:1 — should map to lxx Ps 22:1
    results = search_database(
        db_path, ref_style, reference_query="Ps 23:1", query_versification="eng"
    )
    assert len(results) == 1
    assert "Ps 22:1" in results[0].block_text


def test_query_versification_map_to_returns_none(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    """When map_to() returns None, a ValueError is raised."""
    with patch("versiref.search.searcher.RefParser") as mock_parser_cls:
        mock_ref = MagicMock()
        mock_ref.map_to.return_value = None
        mock_parser = MagicMock()
        mock_parser.parse.return_value = mock_ref
        mock_parser_cls.return_value = mock_parser

        with pytest.raises(ValueError, match="Could not map reference"):
            search_database(
                indexed_db,
                ref_style,
                reference_query="Ps 23:1",
                query_versification="lxx",
            )


# --- Page milestones ---


@pytest.fixture
def paged_search_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Database with page milestones around two reference-bearing paragraphs."""
    content = (
        "# Chapter One\n\n"
        "Paragraph citing Lk 1:28 before any page marker.\n\n"
        "<!-- page: 53 -->\n\n"
        "Paragraph citing Ps 45:10 on page fifty-three.\n\n"
        "<!-- page: 82 -->\n\n"
        "Closing paragraph.\n"
    )
    md = tmp_path / "paged.md"
    md.write_text(content, encoding="utf-8")
    db = tmp_path / "paged.db"
    index_document(
        input_path=md,
        output_path=db,
        metadata={"title": "Paged", "versification": "eng"},
        ref_style=ref_style,
    )
    return db


def test_search_results_carry_page(paged_search_db: Path, ref_style: RefStyle) -> None:
    results = search_database(paged_search_db, ref_style, reference_query="Ps 45:10")
    assert len(results) == 1
    assert results[0].page == "53"


@pytest.fixture
def mid_block_page_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Database whose page changes partway through a paragraph."""
    content = (
        "# Chapter One\n\n"
        "<!-- page: 53 -->\n\n"
        "Opening words citing Ps 45:10 and <!-- page: 54 --> closing words.\n"
    )
    md = tmp_path / "midpage.md"
    md.write_text(content, encoding="utf-8")
    db = tmp_path / "midpage.db"
    index_document(
        input_path=md,
        output_path=db,
        metadata={"title": "Mid-page", "versification": "eng"},
        ref_style=ref_style,
    )
    return db


def test_search_result_reports_page_range_and_marker(
    mid_block_page_db: Path, ref_style: RefStyle
) -> None:
    results = search_database(mid_block_page_db, ref_style, reference_query="Ps 45:10")
    assert len(results) == 1
    assert (results[0].page, results[0].page_end) == ("53", "54")
    assert "and <!-- page: 54 --> closing words." in results[0].block_text
    assert "[Block 2, pages 53-54]" in results[0].format_for_display()


def test_search_result_marker_survives_string_highlighting(
    mid_block_page_db: Path, ref_style: RefStyle
) -> None:
    results = search_database(
        mid_block_page_db, ref_style, string_query='"and closing words"'
    )
    assert len(results) == 1
    assert "<mark>and <!-- page: 54 --> closing words</mark>" in results[0].block_text


def test_show_blocks_carry_milestone_markers(mid_block_page_db: Path) -> None:
    blocks = get_page_context(mid_block_page_db, "53", include_headings=False)
    body = next(b for b in blocks if "Opening words" in b.text)
    assert "<!-- page: 54 -->" in body.text
    assert [(m.type, m.value) for m in body.milestones] == [
        ("page", "53"),
        ("page", "54"),
    ]


def test_search_results_page_none_before_first_milestone(
    paged_search_db: Path, ref_style: RefStyle
) -> None:
    results = search_database(paged_search_db, ref_style, reference_query="Lk 1:28")
    assert len(results) == 1
    assert results[0].page is None


def test_search_results_page_none_without_milestones(
    indexed_db: Path, ref_style: RefStyle
) -> None:
    results = search_database(indexed_db, ref_style, reference_query="Lk 1:28")
    assert results
    assert all(r.page is None for r in results)


def test_get_page_context_returns_page_blocks(paged_search_db: Path) -> None:
    blocks = get_page_context(paged_search_db, "53", include_headings=False)
    # Page 53 runs from its first block through the block where page 82 starts.
    texts = [b.text for b in blocks]
    assert any("fifty-three" in t for t in texts)
    assert any("Closing" in t for t in texts)
    assert not any("before any page marker" in t for t in texts)


def test_get_page_context_missing_page_hints_neighbors(paged_search_db: Path) -> None:
    with pytest.raises(ValueError, match="between recorded pages '53' and '82'"):
        get_page_context(paged_search_db, "60")


def test_get_page_context_no_milestones(indexed_db: Path) -> None:
    with pytest.raises(ValueError, match="no page milestones"):
        get_page_context(indexed_db, "53")


def test_get_page_context_respects_max_blocks(paged_search_db: Path) -> None:
    with pytest.raises(SectionTooLargeError):
        get_page_context(paged_search_db, "53", max_blocks=1)


# --- Marg milestones ---


@pytest.fixture
def marg_search_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Database with marg milestones (including a sub-ordinal) around two reference-bearing paragraphs."""
    content = (
        "# Chapter One\n\n"
        "Paragraph citing Lk 1:28 before any marg marker.\n\n"
        "<!-- marg: 652 -->\n\n"
        "Paragraph citing Ps 45:10 in excerpt 652.\n\n"
        "<!-- marg: 652a -->\n\n"
        "Inserted excerpt.\n\n"
        "<!-- marg: 653 -->\n\n"
        "Closing excerpt.\n"
    )
    md = tmp_path / "marg.md"
    md.write_text(content, encoding="utf-8")
    db = tmp_path / "marg.db"
    index_document(
        input_path=md,
        output_path=db,
        metadata={"title": "Marg", "versification": "eng"},
        ref_style=ref_style,
    )
    return db


def test_search_results_carry_marg(marg_search_db: Path, ref_style: RefStyle) -> None:
    results = search_database(marg_search_db, ref_style, reference_query="Ps 45:10")
    assert len(results) == 1
    assert results[0].marg == "652"


def test_search_results_marg_none_before_first_milestone(
    marg_search_db: Path, ref_style: RefStyle
) -> None:
    results = search_database(marg_search_db, ref_style, reference_query="Lk 1:28")
    assert len(results) == 1
    assert results[0].marg is None


def test_get_marg_context_returns_marg_blocks(marg_search_db: Path) -> None:
    blocks = get_marg_context(marg_search_db, "652", include_headings=False)
    texts = [b.text for b in blocks]
    assert any("in excerpt 652" in t for t in texts)
    assert any("Inserted excerpt" in t for t in texts)
    assert not any("before any marg marker" in t for t in texts)
    assert not any("Closing excerpt" in t for t in texts)


def test_get_marg_context_sub_ordinal_value(marg_search_db: Path) -> None:
    blocks = get_marg_context(marg_search_db, "652a", include_headings=False)
    texts = [b.text for b in blocks]
    assert any("Inserted excerpt" in t for t in texts)
    assert any("Closing excerpt" in t for t in texts)


def test_get_marg_context_missing_value_hints_neighbors(marg_search_db: Path) -> None:
    with pytest.raises(
        ValueError, match="between recorded marg values '652a' and '653'"
    ):
        get_marg_context(marg_search_db, "652b")


def test_get_marg_context_no_milestones(indexed_db: Path) -> None:
    with pytest.raises(ValueError, match="no marg value milestones"):
        get_marg_context(indexed_db, "652")


def test_get_marg_context_respects_max_blocks(marg_search_db: Path) -> None:
    with pytest.raises(SectionTooLargeError):
        get_marg_context(marg_search_db, "652", max_blocks=1)


# --- Commentary scope search ---


@pytest.fixture
def commentary_search_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    content = (
        "# Commentary\n\n"
        "Introduction without references.\n\n"
        "## The Pericope Adulterae (Jn 7:53-8:11)\n\n"
        "Introductory comments on the pericope.\n\n"
        "### On Jn 8:7\n\n"
        "Comment about casting the first stone.\n\n"
        "### On Jn 8:11\n\n"
        "Comment about condemnation.\n\n"
        "## The Light of the World (Jn 8:12)\n\n"
        "Comment on the light of the world.\n"
    )
    md = tmp_path / "commentary.md"
    md.write_text(content, encoding="utf-8")
    db = tmp_path / "commentary.db"
    index_document(
        input_path=md,
        output_path=db,
        metadata={"title": "Commentary", "versification": "eng"},
        ref_style=ref_style,
        commentary_headings=True,
    )
    return db


def test_search_commentary_returns_narrowest_scope(
    commentary_search_db: Path, ref_style: RefStyle
) -> None:
    results = search_commentary(commentary_search_db, ref_style, "Jn 8:7")
    # The per-verse section wins; the enclosing pericope scope is dropped.
    assert len(results) == 1
    assert results[0].block_text == "### On Jn 8:7"
    assert (results[0].block_start, results[0].block_end) == (5, 6)


def test_search_commentary_wide_scope_when_no_narrow_match(
    commentary_search_db: Path, ref_style: RefStyle
) -> None:
    # Jn 8:2 falls in the pericope but no per-verse section covers it.
    results = search_commentary(commentary_search_db, ref_style, "Jn 8:2")
    assert len(results) == 1
    assert "Pericope Adulterae" in results[0].block_text


def test_search_commentary_range_query_returns_disjoint_scopes(
    commentary_search_db: Path, ref_style: RefStyle
) -> None:
    results = search_commentary(commentary_search_db, ref_style, "Jn 8:7-12")
    texts = [r.block_text for r in results]
    assert "### On Jn 8:7" in texts
    assert "### On Jn 8:11" in texts
    assert any("Light of the World" in t for t in texts)
    # The pericope scope contains the per-verse matches and is dropped.
    assert not any("Pericope Adulterae" in t for t in texts)


def test_search_commentary_includes_heading_context(
    commentary_search_db: Path, ref_style: RefStyle
) -> None:
    results = search_commentary(commentary_search_db, ref_style, "Jn 8:7")
    context_texts = [b.text for b in results[0].heading_context.values()]
    assert any("Pericope Adulterae" in t for t in context_texts)


def test_search_commentary_reports_page_range_over_span(
    tmp_path: Path, ref_style: RefStyle
) -> None:
    content = (
        "# Commentary\n\n"
        "<!-- page: 12 -->\n\n"
        "## On Jn 8:7\n\n"
        "Comment about casting the first stone.\n\n"
        "<!-- page: 13 -->\n\n"
        "The comment continues.\n"
    )
    md = tmp_path / "paged-commentary.md"
    md.write_text(content, encoding="utf-8")
    db = tmp_path / "paged-commentary.db"
    index_document(
        input_path=md,
        output_path=db,
        metadata={"title": "Paged commentary", "versification": "eng"},
        ref_style=ref_style,
        commentary_headings=True,
    )

    results = search_commentary(db, ref_style, "Jn 8:7")
    assert len(results) == 1
    assert (results[0].page, results[0].page_end) == ("12", "13")


def test_search_commentary_no_scopes(indexed_db: Path, ref_style: RefStyle) -> None:
    assert search_commentary(indexed_db, ref_style, "Lk 1:28") == []


def test_search_commentary_invalid_query_raises(
    commentary_search_db: Path, ref_style: RefStyle
) -> None:
    with pytest.raises(ValueError, match="reference query"):
        search_commentary(commentary_search_db, ref_style, "Not A Reference 12:99x")


# --- Page-hint comparison ---


def test_nearby_milestone_hint_numeric() -> None:
    hint = _nearby_milestone_hint("60", ["53", "82"], "page")
    assert "between recorded pages '53' and '82'" in hint


def test_nearby_milestone_hint_volume_page() -> None:
    hint = _nearby_milestone_hint("2:84", ["2:77", "2:112"], "page")
    assert "between recorded pages '2:77' and '2:112'" in hint


def test_nearby_milestone_hint_across_volumes() -> None:
    hint = _nearby_milestone_hint("2:84", ["1:200", "3:5"], "page")
    assert "between recorded pages '1:200' and '3:5'" in hint


def test_nearby_milestone_hint_roman_before_integers() -> None:
    # Front matter (Roman) sorts before the body (Arabic), whatever the values.
    hint = _nearby_milestone_hint("xx", ["xvii", "5"], "page")
    assert "between recorded pages 'xvii' and '5'" in hint
    hint = _nearby_milestone_hint("ii", ["xvii", "5"], "page")
    assert "first recorded page is 'xvii'" in hint


def test_nearby_milestone_hint_equal_value_different_spelling() -> None:
    hint = _nearby_milestone_hint("IV", ["iv", "1"], "page")
    assert "did you mean 'iv'?" in hint


def test_nearby_milestone_hint_skips_incomparable_values() -> None:
    hint = _nearby_milestone_hint("5", ["A-3", "10"], "page")
    assert "first recorded page is '10'" in hint


def test_nearby_milestone_hint_incomparable_query_falls_back() -> None:
    hint = _nearby_milestone_hint("A-3", ["53", "82"], "page")
    assert "recorded pages run from '53' to '82'" in hint


def test_nearby_milestone_hint_uses_noun_for_marg() -> None:
    hint = _nearby_milestone_hint("654", ["652", "652a", "653"], "marg value")
    assert hint == "the last recorded marg value is '653'"


def test_nearby_milestone_hint_between_sub_ordinal_and_next() -> None:
    hint = _nearby_milestone_hint("652a", ["652", "653"], "marg value")
    assert "between recorded marg values '652' and '653'" in hint


def _sort_key(value: str) -> tuple[tuple[int, int], ...]:
    """Return the sort key of a milestone value that has one."""
    key = _milestone_sort_key(value)
    assert key is not None
    return key


def test_milestone_sort_key_shapes() -> None:
    assert _milestone_sort_key("84") == ((1, 84),)
    assert _milestone_sort_key("2:84") == ((1, 2), (1, 84))
    assert _milestone_sort_key("xvii") == ((0, 17),)
    assert _milestone_sort_key("MCMXCIV") == ((0, 1994),)
    assert _milestone_sort_key("A-3") is None
    # Roman numerals sort below any integer.
    assert _sort_key("mmm") < _sort_key("1")


def test_milestone_sort_key_sub_ordinal_letters() -> None:
    # Inserted-passage numbering (e.g. Jurgens's 652a/652b between Rouet's
    # 652 and 653) sorts between the base number and the next one.
    assert _sort_key("652") < _sort_key("652a") < _sort_key("652b") < _sort_key("653")


def test_milestone_sort_key_sub_ordinal_doubles_letters_past_z() -> None:
    # The longest Jurgens insertion runs 651a...651z, then continues by
    # doubling the letter rather than restarting at "aa", "ab", "ac", ...:
    # 651aa, 651bb, 651cc, 651dd, before Rouet's 652.
    keys = [
        _sort_key(v)
        for v in (
            "651",
            "651a",
            "651y",
            "651z",
            "651aa",
            "651bb",
            "651cc",
            "651dd",
            "652",
        )
    ]
    assert keys == sorted(keys)
    assert len(set(keys)) == len(keys)  # all distinct


def test_milestone_sort_key_sub_ordinal_with_volume_prefix() -> None:
    assert _sort_key("2:84") < _sort_key("2:84a") < _sort_key("2:85")


# --- Phrase search ---


@pytest.fixture
def punctuated_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Database whose text holds punctuation that FTS5 reads as query syntax."""
    md_path = tmp_path / "punct.md"
    md_path.write_text(
        "She is the God-bearer. Don't stop.\n\n"
        'The mother NOT virgin phrase, said "so" plainly.\n\n'
        "A mother alone.\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "punct.db"
    index_document(
        input_path=md_path,
        output_path=db_path,
        metadata={"title": "T", "versification": "eng"},
        ref_style=ref_style,
        check_abbreviations=False,
    )
    return db_path


@pytest.mark.parametrize("phrase", ["God-bearer", "Don't", "Don't stop."])
def test_phrase_search_matches_punctuated_text(
    punctuated_db: Path, ref_style: RefStyle, phrase: str
) -> None:
    results = search_database(punctuated_db, ref_style, phrase_query=phrase)
    assert [r.block_id for r in results] == [1]
    assert "<mark>" in results[0].block_text


def test_phrase_search_reads_operators_as_words(
    punctuated_db: Path, ref_style: RefStyle
) -> None:
    as_phrase = search_database(
        punctuated_db, ref_style, phrase_query="mother NOT virgin"
    )
    assert [r.block_id for r in as_phrase] == [2]
    as_expression = search_database(
        punctuated_db, ref_style, string_query="mother NOT virgin"
    )
    assert [r.block_id for r in as_expression] == [3]


def test_phrase_search_with_double_quotes(
    punctuated_db: Path, ref_style: RefStyle
) -> None:
    results = search_database(punctuated_db, ref_style, phrase_query='said "so"')
    assert [r.block_id for r in results] == [2]


def test_phrase_search_without_words_finds_nothing(
    punctuated_db: Path, ref_style: RefStyle
) -> None:
    assert search_database(punctuated_db, ref_style, phrase_query="--") == []


def test_phrase_and_string_cannot_be_combined(
    punctuated_db: Path, ref_style: RefStyle
) -> None:
    with pytest.raises(ValueError, match="cannot be combined"):
        search_database(
            punctuated_db, ref_style, string_query="mother", phrase_query="mother"
        )


def test_invalid_string_expression_points_to_phrase(
    punctuated_db: Path, ref_style: RefStyle
) -> None:
    with pytest.raises(ValueError, match="phrase"):
        search_database(punctuated_db, ref_style, string_query="God-bearer")


# --- End markers and document boundaries ---


@pytest.fixture
def end_marker_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Database where a page run and a marg run are each ended explicitly."""
    md_path = tmp_path / "ended.md"
    md_path.write_text(
        "<!-- page: 10 -->\n<!-- marg: 3 -->\n"
        "On page ten, Lk 1:28.\n\n"
        "Still ten <!-- page: End --> then unpaginated, Rom 3:23.\n\n"
        "<!-- marg: end -->\n"
        "An appendix citing Jn 3:16.\n\n"
        "<!-- page: 11 -->\n"
        "Page eleven cites Ps 45:10.\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "ended.db"
    index_document(
        input_path=md_path,
        output_path=db_path,
        metadata={"title": "T", "versification": "eng"},
        ref_style=ref_style,
    )
    return db_path


def test_end_marker_clears_the_value(end_marker_db: Path, ref_style: RefStyle) -> None:
    (hit,) = search_database(end_marker_db, ref_style, reference_query="Jn 3:16")
    assert hit.page is None
    assert hit.marg is None


def test_block_holding_an_end_marker_reports_no_range(
    end_marker_db: Path, ref_style: RefStyle
) -> None:
    (hit,) = search_database(end_marker_db, ref_style, reference_query="Rom 3:23")
    assert (hit.page, hit.page_end) == ("10", None)
    assert hit.marg == "3"
    assert "<!-- page: end -->" in hit.block_text


def test_value_resumes_after_an_end_marker(
    end_marker_db: Path, ref_style: RefStyle
) -> None:
    (hit,) = search_database(end_marker_db, ref_style, reference_query="Ps 45:10")
    assert hit.page == "11"
    assert hit.marg is None


def test_page_span_stops_at_its_end_marker(end_marker_db: Path) -> None:
    blocks = get_page_context(end_marker_db, "10")
    assert [b.id for b in blocks] == [1, 2]


def test_end_is_not_a_retrievable_value(end_marker_db: Path) -> None:
    with pytest.raises(ValueError, match="No page milestone 'end'"):
        get_page_context(end_marker_db, "end")


@pytest.fixture
def two_document_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Database built from two documents that restart their page numbers."""
    sources = {
        "a.md": "# Doc A\n\n## Part\n\n<!-- page: 5 -->\nA five, Lk 1:28.\n\n"
        "<!-- page: 6 -->\nA six.\n",
        "b.md": "B opens, Rom 3:23.\n\n<!-- page: 5 -->\nB five.\n\n"
        "## Part\n\nB part text.\n",
    }
    db_path = tmp_path / "two.db"
    for position, (name, text) in enumerate(sources.items()):
        md_path = tmp_path / name
        md_path.write_text(text, encoding="utf-8")
        index_document(
            input_path=md_path,
            output_path=db_path,
            metadata={"title": "T", "versification": "eng"},
            ref_style=ref_style,
            append=position > 0,
        )
    return db_path


def test_later_document_does_not_inherit_page_or_headings(
    two_document_db: Path, ref_style: RefStyle
) -> None:
    (hit,) = search_database(two_document_db, ref_style, reference_query="Rom 3:23")
    assert hit.block_id == 5
    assert hit.page is None
    assert hit.heading_context == {}


def test_page_recorded_in_two_documents_is_ambiguous(two_document_db: Path) -> None:
    from versiref.search import AmbiguousMilestoneError

    with pytest.raises(AmbiguousMilestoneError) as excinfo:
        get_page_context(two_document_db, "5")
    assert excinfo.value.candidates == [(3, "a.md"), (6, "b.md")]


def test_start_id_chooses_among_ambiguous_pages(two_document_db: Path) -> None:
    blocks = get_page_context(two_document_db, "5", start_id=6, include_headings=False)
    assert blocks[0].id == 6
    with pytest.raises(ValueError, match="at or after block 7"):
        get_page_context(two_document_db, "5", start_id=7)


def test_page_span_stops_at_the_document_boundary(two_document_db: Path) -> None:
    blocks = get_page_context(two_document_db, "6", include_headings=False)
    assert [b.id for b in blocks] == [4]


def test_section_stops_at_the_document_boundary(two_document_db: Path) -> None:
    blocks = get_section_by_block(two_document_db, block_id=3, level=2)
    assert [b.id for b in blocks] == [2, 3, 4]


def test_section_lookup_does_not_reach_into_earlier_document(
    two_document_db: Path,
) -> None:
    with pytest.raises(ValueError, match="No heading at level 2 or above"):
        get_section_by_block(two_document_db, block_id=5, level=2)


def test_database_without_boundaries_reads_as_before(
    two_document_db: Path, ref_style: RefStyle
) -> None:
    """A 2.0 database records no boundaries, so values carry across as they did."""
    with Database(two_document_db) as db:
        assert db.conn is not None
        db.conn.execute("DELETE FROM milestone WHERE type = 'document'")
        db.conn.commit()
    (hit,) = search_database(two_document_db, ref_style, reference_query="Rom 3:23")
    assert hit.page == "6"
    assert 1 in hit.heading_context


# --- Date milestones ---


@pytest.fixture
def dated_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Database of three documents: two dated by frontmatter, one undated."""
    sources = {
        "a.md": "---\ndate: 1896-09-20\ntitle: Fidentem\n---\n\nA cites Lk 1:28.\n\n"
        "A second paragraph.\n",
        "b.md": "---\ndate: 1954-10-11\ntitle: Ad Caeli\n---\n\nB cites Rom 3:23.\n",
        "c.md": "C is undated, citing Jn 3:16.\n",
    }
    paths = []
    for name, text in sources.items():
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    db_path = tmp_path / "dated.db"
    from versiref.search import index_documents

    index_documents(paths, db_path, {"title": "T", "versification": "eng"}, ref_style)
    return db_path


def test_search_result_carries_its_documents_date(
    dated_db: Path, ref_style: RefStyle
) -> None:
    (hit,) = search_database(dated_db, ref_style, reference_query="Rom 3:23")
    assert hit.date == "1954-10-11"
    assert f"[Block {hit.block_id}, date 1954-10-11]" in hit.format_for_display()
    assert 'date="1954-10-11"' in hit.format_xml()


def test_undated_document_does_not_inherit_a_date(
    dated_db: Path, ref_style: RefStyle
) -> None:
    (hit,) = search_database(dated_db, ref_style, reference_query="Jn 3:16")
    assert hit.date is None
    assert f"[Block {hit.block_id}]" in hit.format_for_display()


def test_get_date_context_returns_the_whole_document(dated_db: Path) -> None:
    from versiref.search import get_date_context

    blocks = get_date_context(dated_db, "1896-09-20")
    assert [b.text for b in blocks] == [
        "<!-- date: 1896-09-20 --> # Fidentem",
        "A cites Lk 1:28.",
        "A second paragraph.",
    ]


def test_get_date_context_missing_date_hints_neighbors(dated_db: Path) -> None:
    from versiref.search import get_date_context

    with pytest.raises(ValueError, match="between recorded dates"):
        get_date_context(dated_db, "1900-01-01")


# --- NABRE lettered chapters of Esther ---


@pytest.fixture
def nabre_esther_db(tmp_path: Path, ref_style: RefStyle) -> Path:
    """Index NABRE citations of Esther's lettered and numbered chapters.

    Block layout:
      1  # Esther            (h1)
      2  cites Esth C:1-11   (Mordecai's prayer)
      3  cites Esth 3:13
      4  cites Esth C:12-30  (Esther's prayer)
      5  cites Esth 1:1
      6  cites Job 1:1
    """
    md = tmp_path / "esther.md"
    md.write_text(
        "# Esther\n\n"
        "Mordecai prays in Esth C:1-11.\n\n"
        "The edict of Esth 3:13.\n\n"
        "Esther's prayer, Esth C:12-30.\n\n"
        "The first chapter, Esth 1:1.\n\n"
        "Then Job 1:1.\n",
        encoding="utf-8",
    )
    db = tmp_path / "esther.db"
    index_document(
        input_path=md,
        output_path=db,
        metadata={"title": "Esther", "versification": "nabre", "lang": "en"},
        ref_style=ref_style,
    )
    return db


def _hit_ids(db: Path, ref_style: RefStyle, query: str) -> list[int]:
    return [r.block_id for r in search_database(db, ref_style, reference_query=query)]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        # A verse of a lettered chapter finds the range that holds it.
        ("Esth C:5", [2]),
        ("Esth C:20", [4]),
        # A whole lettered chapter finds every range within it.
        ("Esth C", [2, 4]),
        # A range may pass from a numbered chapter into a lettered one.
        ("Esth 4:17-C:3", [2]),
        # Chapter 4 ends at 4:17 and leaves out C, which follows it.
        ("Esth 4", []),
        # The whole book takes in the lettered chapters.
        ("Esth", [2, 3, 4, 5]),
        # A lettered chapter is not confused with a numbered one.
        ("Esth 1", [5]),
        ("Esth 3", [3]),
        # Books after Esther keep their own keys.
        ("Job 1", [6]),
    ],
)
def test_nabre_lettered_chapters(
    nabre_esther_db: Path, ref_style: RefStyle, query: str, expected: list[int]
) -> None:
    assert _hit_ids(nabre_esther_db, ref_style, query) == expected


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Lc 1:28", "it does not begin with a book name"),
        ("1:28", "it does not begin with a book name"),
        ("Luke 1:28 xyz", "cannot read 'xyz' at character 11"),
        ("Luke 1:", "cannot read ':' at character 7"),
    ],
)
def test_invalid_reference_query_names_the_failure(
    indexed_db: Path, ref_style: RefStyle, query: str, expected: str
) -> None:
    with pytest.raises(ValueError, match="Invalid reference query") as excinfo:
        search_database(indexed_db, ref_style, reference_query=query)
    message = str(excinfo.value)
    assert expected in message
    # The parser's grammar (a regular expression of every book name) is left out.
    assert len(message) < 200
