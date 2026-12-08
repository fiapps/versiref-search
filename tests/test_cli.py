"""Tests for the CLI commands."""

from pathlib import Path

import pytest
from click.testing import CliRunner

from versiref import RefStyle, Versification
from versiref.search import index_document
from versiref.search.cli import main
from versiref.search.database import Database

MINIMAL_MD_A = """\
# Document A

Opening paragraph referencing Lk 1:28.

## Section A

Second paragraph citing Ps 45:10.
"""

MINIMAL_MD_B = """\
# Document B

A paragraph referencing Jn 3:16.

Another paragraph about Rom 8:28.
"""


def _make_db(tmp_path: Path, name: str, content: str, title: str) -> Path:
    md_path = tmp_path / f"{name}.md"
    md_path.write_text(content, encoding="utf-8")
    db_path = tmp_path / f"{name}.db"
    index_document(
        input_path=md_path,
        output_path=db_path,
        metadata={
            "title": title,
            "versification": "eng",
            "lang": "en",
        },
        ref_style=RefStyle.named("en-cmos_short"),
    )
    return db_path


def test_search_single_database(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Lk 1:28"])
    assert result.exit_code == 0
    assert "Lk 1:28" in result.output
    assert "1 result" in result.output
    # Single database should not show a header
    assert "---" not in result.output


def test_search_multiple_databases(tmp_path: Path) -> None:
    db_a = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    db_b = _make_db(tmp_path, "doc_b", MINIMAL_MD_B, "Document B")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db_a), str(db_b), "-r", "Lk 1:28"])
    assert result.exit_code == 0
    # Results from db_a
    assert "Lk 1:28" in result.output
    # Database headers shown
    assert "--- doc_a ---" in result.output
    assert "--- doc_b ---" in result.output


def test_search_multiple_databases_both_have_results(tmp_path: Path) -> None:
    db_a = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    db_b = _make_db(tmp_path, "doc_b", MINIMAL_MD_B, "Document B")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db_a), str(db_b), "-s", "paragraph"])
    assert result.exit_code == 0
    assert "--- doc_a ---" in result.output
    assert "--- doc_b ---" in result.output
    # Both databases have paragraphs with "paragraph"
    assert "<mark>" in result.output


def test_search_multiple_databases_no_results(tmp_path: Path) -> None:
    db_a = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    db_b = _make_db(tmp_path, "doc_b", MINIMAL_MD_B, "Document B")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db_a), str(db_b), "-s", "xyznotfound"])
    assert result.exit_code == 0
    assert "No results found in any database." in result.output


def test_search_no_query(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db)])
    assert result.exit_code != 0


def test_search_plain_annotates_heading_block_ids(tmp_path: Path) -> None:
    # MINIMAL_MD_A block 3 = "## Section A"; the Ps 45:10 paragraph lives under it.
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Ps 45:10"])
    assert result.exit_code == 0
    assert "# Document A {block=1}" in result.output
    assert "## Section A {block=3}" in result.output


def test_search_xml_wraps_headings_with_block_tags(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Ps 45:10", "--xml"])
    assert result.exit_code == 0
    # Heading blocks and the matched block share the <block n="..."> form.
    assert '<block n="1">' in result.output
    assert "# Document A" in result.output
    assert '<block n="3">' in result.output
    assert "## Section A" in result.output
    assert '<block n="4">' in result.output


def test_search_start_end_limits_range(tmp_path: Path) -> None:
    # MINIMAL_MD_A blocks: 1=h1, 2=Lk 1:28 paragraph, 3=h2, 4=Ps 45:10 paragraph
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()

    # Restrict to block 4 — Lk 1:28 in block 2 is out of range.
    result = runner.invoke(main, ["search", str(db), "-r", "Lk 1:28", "--start", "4"])
    assert result.exit_code == 0
    assert "No results found" in result.output

    # Open range that includes block 2 finds Lk 1:28.
    result = runner.invoke(
        main, ["search", str(db), "-r", "Lk 1:28", "--start", "1", "--end", "3"]
    )
    assert result.exit_code == 0
    assert "Lk 1:28" in result.output


def test_search_start_greater_than_end_errors(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(
        main, ["search", str(db), "-s", "paragraph", "--start", "5", "--end", "2"]
    )
    assert result.exit_code != 0
    assert "--start" in result.output


# --- toc command ---


def test_toc_default_depth(tmp_path: Path) -> None:
    # MINIMAL_MD_A: block 1 = "# Document A", block 3 = "## Section A"
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["toc", str(db)])
    assert result.exit_code == 0
    assert "# Document A {block=1}" in result.output
    assert "## Section A {block=3}" in result.output


def test_toc_depth_one_excludes_h2(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["toc", str(db), "--depth", "1"])
    assert result.exit_code == 0
    assert "# Document A {block=1}" in result.output
    assert "Section A" not in result.output


def test_toc_range_filter(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["toc", str(db), "--start", "2"])
    assert result.exit_code == 0
    assert "Document A" not in result.output
    assert "## Section A {block=3}" in result.output


def test_toc_xml(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["toc", str(db), "--xml"])
    assert result.exit_code == 0
    assert "<toc>" in result.output
    assert '<block n="1">' in result.output
    assert "# Document A" in result.output
    assert "</block>" in result.output
    assert "</toc>" in result.output


def test_toc_no_headings_in_range(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["toc", str(db), "--start", "100"])
    assert result.exit_code == 0
    assert "No headings found." in result.output


def test_toc_start_greater_than_end_errors(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["toc", str(db), "--start", "5", "--end", "2"])
    assert result.exit_code != 0
    assert "--start" in result.output


# --- show command ---
# MINIMAL_MD_A: 1 "# Document A", 2 para (Lk 1:28), 3 "## Section A",
# 4 para (Ps 45:10).


def test_show_explicit_range(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--start", "2", "--end", "2"])
    assert result.exit_code == 0
    assert "[Block 2]" in result.output
    assert "Lk 1:28" in result.output


def test_show_range_requires_start_and_end(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--start", "2"])
    assert result.exit_code != 0
    assert "--start and --end are required" in result.output


def test_show_section_by_block(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--start", "4", "--section", "2"])
    assert result.exit_code == 0
    assert "## Section A" in result.output
    assert "Ps 45:10" in result.output
    # The h1 above the section is not included without --include-headings.
    assert "Document A" not in result.output


def test_show_section_include_headings(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(
        main, ["show", str(db), "--start", "4", "--section", "2", "--include-headings"]
    )
    assert result.exit_code == 0
    assert "# Document A" in result.output
    assert "## Section A" in result.output


def test_show_section_by_heading(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(
        main, ["show", str(db), "--heading", "Section A", "--section", "2"]
    )
    assert result.exit_code == 0
    assert "## Section A" in result.output
    assert "Ps 45:10" in result.output


def test_show_section_too_large(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(
        main, ["show", str(db), "--start", "2", "--section", "1", "--max-blocks", "1"]
    )
    assert result.exit_code != 0
    assert "max 1" in result.output
    assert "--max-blocks" in result.output


def test_show_heading_requires_section(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--heading", "Section A"])
    assert result.exit_code != 0
    assert "--heading requires --section" in result.output


# --- info command ---


def test_info_single_database(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["info", str(db)])
    assert result.exit_code == 0
    assert "title: Document A" in result.output
    assert "versification_scheme: eng" in result.output
    assert "blocks:" in result.output
    assert "references:" in result.output
    # Single database should not show a header
    assert "---" not in result.output


def test_info_multiple_databases(tmp_path: Path) -> None:
    db_a = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    db_b = _make_db(tmp_path, "doc_b", MINIMAL_MD_B, "Document B")
    runner = CliRunner()
    result = runner.invoke(main, ["info", str(db_a), str(db_b)])
    assert result.exit_code == 0
    assert "--- doc_a ---" in result.output
    assert "--- doc_b ---" in result.output
    assert "title: Document A" in result.output
    assert "title: Document B" in result.output


# --- analyze command ---


def test_analyze_lists_every_candidate(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites Lk 1:28 and Mt 5:3.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", str(md)])
    assert result.exit_code == 0
    assert "Analyzed 1 file(s)" in result.output
    for name in Versification.available_names():
        assert name in result.output


def test_analyze_multiple_files_combined(tmp_path: Path) -> None:
    a = tmp_path / "a.md"
    a.write_text("He cites Lk 1:28.\n", encoding="utf-8")
    b = tmp_path / "b.md"
    b.write_text("He cites Mt 5:3.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", str(a), str(b)])
    assert result.exit_code == 0
    assert "Analyzed 2 file(s)" in result.output
    assert "Reference pool: 2 reference(s)" in result.output


def test_analyze_empty_input_exits_nonzero(tmp_path: Path) -> None:
    md = tmp_path / "empty.md"
    md.write_text("Nothing here.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", str(md)])
    assert result.exit_code != 0
    assert "Reference pool: 0 reference(s)" in result.output


def test_analyze_reports_all_abbreviations_recognized(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites Lk 1:28 and Mt 5:3.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", str(md)])
    assert result.exit_code == 0
    assert "All abbreviations are recognized" in result.output


def test_analyze_recommends_set_for_unrecognized_abbreviation(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites 1Sa 3:4.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", str(md)])
    assert result.exit_code == 0
    assert "Additional book-name sets needed (en-*)" in result.output
    assert "en-bibleworks" in result.output


def test_analyze_lists_uncovered_abbreviation(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites Foobar 1:1.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", str(md)])
    assert "Names not covered by any set:" in result.output
    assert "Foobar" in result.output


def test_analyze_pool_includes_refs_after_set_enrichment(tmp_path: Path) -> None:
    # "1 Sam 3:4" is unrecognized by en-cmos_short alone, so without the
    # also_recognize step the parser would skip it and the reference pool
    # would be empty. After enrichment with en-sbl_abbreviations, the ref
    # is parsed and ends up in the pool.
    md = tmp_path / "doc.md"
    md.write_text("He cites 1 Sam 3:4.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", str(md)])
    assert result.exit_code == 0
    assert "Reference pool: 1 reference(s)" in result.output


def test_analyze_psalm_fixture_ranks_lxx_first(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text(
        "Compare Ps 9:25 with Ps 151:1, alongside Mt 5:3.\n", encoding="utf-8"
    )
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", str(md)])
    assert result.exit_code == 0
    # First data row after the header should be lxx.
    lines = result.output.splitlines()
    header_index = next(i for i, ln in enumerate(lines) if "Versification" in ln)
    first_row = lines[header_index + 1]
    # Strip the leading marker column (single char + space) before parsing
    # the row, since unmarked rows lead with two spaces.
    assert first_row[2:].split()[0] == "lxx"


def test_analyze_config_whitelist_suppresses_abbreviation(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites Foobar 1:1 and Lk 1:28.\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(
        "abbreviations_whitelist:\n  - Foobar\n",
        encoding="utf-8",
    )
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", "-c", str(config), str(md)])
    assert result.exit_code == 0
    assert "Foobar" not in result.output
    assert "All abbreviations are recognized" in result.output


def test_analyze_config_marks_configured_versification(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites Lk 1:28 and Mt 5:3.\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text("versification: lxx\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", "-c", str(config), str(md)])
    assert result.exit_code == 0
    # The lxx row carries the leading asterisk.
    lxx_rows = [ln for ln in result.output.splitlines() if " lxx " in ln + " "]
    assert any(ln.startswith("* lxx") for ln in lxx_rows)
    assert "configured versification (lxx)" in result.output


def test_analyze_config_versification_match_is_case_insensitive(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites Lk 1:28 and Mt 5:3.\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text("versification: Vulgata\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", "-c", str(config), str(md)])
    assert result.exit_code == 0
    # Marker lands on the canonical "vulgata" row, and the legend uses the
    # canonical name too.
    assert any(ln.startswith("* vulgata") for ln in result.output.splitlines())
    assert "configured versification (vulgata)" in result.output


def test_analyze_config_pulls_versification_from_metadata(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites Lk 1:28.\n", encoding="utf-8")
    metadata = tmp_path / "metadata.yaml"
    metadata.write_text("title: Sample\nversification: eng\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text("metadata: metadata.yaml\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", "-c", str(config), str(md)])
    assert result.exit_code == 0
    assert "configured versification (eng)" in result.output


def test_analyze_config_unknown_versification_warns(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites Lk 1:28.\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text("versification: nonesuch\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", "-c", str(config), str(md)])
    assert result.exit_code == 0
    assert "'nonesuch' is not a known scheme" in result.output


def test_analyze_config_inline_style_recognizes_custom_abbreviation(
    tmp_path: Path,
) -> None:
    # "ZZ" is not a normal Bible abbreviation; an inline style mapping it to
    # MAT (Matthew) lets the parser pick up "ZZ 1:1" without warning.
    md = tmp_path / "doc.md"
    md.write_text("He cites ZZ 1:1.\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(
        "style:\n  base: en-cmos_short\n  also_recognize:\n    - ZZ: MAT\n",
        encoding="utf-8",
    )
    runner = CliRunner()
    result = runner.invoke(main, ["analyze", "-c", str(config), str(md)])
    assert result.exit_code == 0
    assert "All abbreviations are recognized" in result.output


def test_analyze_cli_style_overrides_config(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    md.write_text("He cites 1 Sam 3:4.\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    # Config sets a style that would also fail to recognize "1 Sam", but
    # the CLI flag should take precedence anyway. We're really just
    # verifying that no error arises from the override interaction.
    config.write_text("style: en-cmos_short\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        main, ["analyze", "-c", str(config), "--style", "en-sbl", str(md)]
    )
    assert result.exit_code == 0
    # en-sbl already recognizes "1 Sam", so nothing should be flagged.
    assert "All abbreviations are recognized" in result.output


# --- Milestones and commentary scopes ---

PAGED_MD = """\
# Chapter One

Paragraph citing Lk 1:28 before any page marker.

<!-- page: 53 -->

Paragraph citing Ps 45:10 on page fifty-three.
"""

MARG_MD = """\
# Chapter One

Paragraph citing Lk 1:28 before any marg marker.

<!-- marg: 667 -->

Paragraph citing Ps 45:10 in excerpt 667.

<!-- marg: 667a -->

Inserted excerpt.
"""

COMMENTARY_MD = """\
# Commentary

## The Pericope Adulterae (Jn 7:53-8:11)

Introductory comments on the pericope.

### On Jn 8:7

Comment about casting the first stone.
"""


def _make_commentary_db(tmp_path: Path) -> Path:
    md_path = tmp_path / "commentary.md"
    md_path.write_text(COMMENTARY_MD, encoding="utf-8")
    db_path = tmp_path / "commentary.db"
    index_document(
        input_path=md_path,
        output_path=db_path,
        metadata={"title": "Commentary", "versification": "eng"},
        ref_style=RefStyle.named("en-cmos_short"),
        commentary_headings=True,
    )
    return db_path


def test_index_config_commentary_headings(tmp_path: Path) -> None:
    md = tmp_path / "commentary.md"
    md.write_text(COMMENTARY_MD, encoding="utf-8")
    metadata = tmp_path / "metadata.yaml"
    metadata.write_text("title: Commentary\nversification: eng\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(
        "metadata: metadata.yaml\ncommentary_headings: true\n", encoding="utf-8"
    )
    runner = CliRunner()
    result = runner.invoke(
        main,
        ["index", str(md), "-o", str(tmp_path / "out.db"), "-c", str(config)],
    )
    assert result.exit_code == 0
    assert "Commentary scopes: 2" in result.output


def test_search_page_shown_in_results(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "paged", PAGED_MD, "Paged")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Ps 45:10"])
    assert result.exit_code == 0
    assert "page 53]" in result.output


def test_search_page_in_xml_output(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "paged", PAGED_MD, "Paged")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Ps 45:10", "--xml"])
    assert result.exit_code == 0
    assert 'page="53"' in result.output


def test_search_commentary_flag(tmp_path: Path) -> None:
    db = _make_commentary_db(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Jn 8:7", "--commentary"])
    assert result.exit_code == 0
    assert "On Jn 8:7" in result.output
    assert "[Blocks" in result.output


def test_search_commentary_requires_reference(tmp_path: Path) -> None:
    db = _make_commentary_db(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-s", "stone", "--commentary"])
    assert result.exit_code == 1
    assert "requires --reference" in result.output


def test_search_commentary_rejects_string(tmp_path: Path) -> None:
    db = _make_commentary_db(tmp_path)
    runner = CliRunner()
    result = runner.invoke(
        main, ["search", str(db), "-r", "Jn 8:7", "-s", "stone", "--commentary"]
    )
    assert result.exit_code == 1
    assert "cannot be combined with --string" in result.output


def test_show_page(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "paged", PAGED_MD, "Paged")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--page", "53"])
    assert result.exit_code == 0
    assert "fifty-three" in result.output
    assert "before any page marker" not in result.output


def test_show_page_not_found(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "paged", PAGED_MD, "Paged")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--page", "99"])
    assert result.exit_code == 1
    assert "No page milestone '99'" in result.output


def test_show_page_rejects_other_modes(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "paged", PAGED_MD, "Paged")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--page", "53", "--end", "1"])
    assert result.exit_code != 0
    assert "cannot be combined" in result.output


def test_search_marg_shown_in_results(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "marg", MARG_MD, "Marg")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Ps 45:10"])
    assert result.exit_code == 0
    assert "marg 667]" in result.output


def test_search_marg_in_xml_output(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "marg", MARG_MD, "Marg")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Ps 45:10", "--xml"])
    assert result.exit_code == 0
    assert 'marg="667"' in result.output


def test_show_marg(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "marg", MARG_MD, "Marg")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--marg", "667"])
    assert result.exit_code == 0
    assert "in excerpt 667" in result.output
    assert "before any marg marker" not in result.output


def test_show_marg_sub_ordinal_value(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "marg", MARG_MD, "Marg")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--marg", "667a"])
    assert result.exit_code == 0
    assert "Inserted excerpt" in result.output


def test_show_marg_not_found(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "marg", MARG_MD, "Marg")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--marg", "999"])
    assert result.exit_code == 1
    assert "No marg value milestone '999'" in result.output


def test_show_marg_rejects_other_modes(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "marg", MARG_MD, "Marg")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--marg", "667", "--end", "1"])
    assert result.exit_code != 0
    assert "cannot be combined" in result.output


def test_show_marg_rejects_page(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "marg", MARG_MD, "Marg")
    runner = CliRunner()
    result = runner.invoke(main, ["show", str(db), "--marg", "667", "--page", "53"])
    assert result.exit_code != 0
    assert "cannot be combined with --marg" in result.output


def test_info_shows_milestone_and_scope_counts(tmp_path: Path) -> None:
    db = _make_commentary_db(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["info", str(db)])
    assert result.exit_code == 0
    assert "commentary scopes: 2" in result.output


def test_info_omits_zero_counts(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    runner = CliRunner()
    result = runner.invoke(main, ["info", str(db)])
    assert result.exit_code == 0
    assert "milestones" not in result.output
    assert "commentary scopes" not in result.output


def test_search_phrase_matches_punctuated_text(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_p", "She is the God-bearer.\n", "Document P")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-p", "God-bearer"])
    assert result.exit_code == 0
    assert "1 result" in result.output


def test_search_invalid_string_expression_suggests_phrase(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_p", "She is the God-bearer.\n", "Document P")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-s", "God-bearer"])
    assert result.exit_code != 0
    assert "--phrase" in result.output
    assert "Unexpected error" not in result.output


def test_search_string_and_phrase_cannot_be_combined(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_p", "She is the God-bearer.\n", "Document P")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-s", "God", "-p", "bearer"])
    assert result.exit_code != 0
    assert "cannot be combined" in result.output


# --- Document boundaries in a multi-file database ---

DOC_A_MD = """\
# Doc A

<!-- page: 5 -->
Doc A page five cites Lk 1:28.

<!-- page: 6 -->
Doc A page six.
"""

DOC_B_MD = """\
Doc B has no heading, citing Rom 3:23.

<!-- page: 5 -->
Doc B page five.
"""


def _make_two_document_db(tmp_path: Path) -> Path:
    paths = []
    for name, content in (("a", DOC_A_MD), ("b", DOC_B_MD)):
        path = tmp_path / f"{name}.md"
        path.write_text(content, encoding="utf-8")
        paths.append(str(path))
    meta = tmp_path / "meta.yaml"
    meta.write_text("title: Two\nversification: eng\n", encoding="utf-8")
    db = tmp_path / "two.db"
    result = CliRunner().invoke(main, ["index", *paths, "-o", str(db), "-m", str(meta)])
    assert result.exit_code == 0, result.output
    return db


def test_search_result_does_not_inherit_from_earlier_document(tmp_path: Path) -> None:
    db = _make_two_document_db(tmp_path)
    result = CliRunner().invoke(main, ["search", str(db), "-r", "Rom 3:23"])
    assert result.exit_code == 0
    assert "[Block 4]" in result.output
    assert "Doc A" not in result.output
    assert "page" not in result.output


def test_show_page_recorded_twice_lists_candidates(tmp_path: Path) -> None:
    db = _make_two_document_db(tmp_path)
    result = CliRunner().invoke(main, ["show", str(db), "--page", "5"])
    assert result.exit_code != 0
    assert "more than one place" in result.output
    assert "block 2 (a.md)" in result.output
    assert "block 5 (b.md)" in result.output


def test_show_page_with_start_picks_a_candidate(tmp_path: Path) -> None:
    db = _make_two_document_db(tmp_path)
    result = CliRunner().invoke(main, ["show", str(db), "--page", "5", "--start", "5"])
    assert result.exit_code == 0
    assert "Doc B page five" in result.output
    assert "Doc A" not in result.output


def test_show_page_stops_at_document_end(tmp_path: Path) -> None:
    db = _make_two_document_db(tmp_path)
    result = CliRunner().invoke(main, ["show", str(db), "--page", "6"])
    assert result.exit_code == 0
    assert "Doc A page six" in result.output
    assert "Doc B" not in result.output


def test_info_lists_milestones_by_type(tmp_path: Path) -> None:
    content = (
        "<!-- page: 1 -->\n<!-- marg: 7 -->\nOne.\n\n"
        "<!-- page: 2 -->\nTwo.\n\n<!-- page: end -->\nNote.\n"
    )
    db = _make_db(tmp_path, "typed", content, "Typed")
    result = CliRunner().invoke(main, ["info", str(db)])
    assert result.exit_code == 0
    assert "page milestones: 2" in result.output
    assert "marg milestones: 1" in result.output


def test_info_names_the_only_milestone_type(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "paged", PAGED_MD, "Paged")
    result = CliRunner().invoke(main, ["info", str(db)])
    assert "page milestones:" in result.output
    assert "marg" not in result.output


# --- Date milestones ---


def test_show_date_and_search_report_dates(tmp_path: Path) -> None:
    content = "---\ndate: 1896-09-20\ntitle: Fidentem\n---\n\nCites Lk 1:28.\n"
    db = _make_db(tmp_path, "dated", content, "Dated")
    runner = CliRunner()
    result = runner.invoke(main, ["search", str(db), "-r", "Lk 1:28"])
    assert "date 1896-09-20]" in result.output
    result = runner.invoke(main, ["show", str(db), "--date", "1896-09-20"])
    assert result.exit_code == 0
    assert "Cites Lk 1:28." in result.output
    result = runner.invoke(
        main, ["show", str(db), "--date", "1896-09-20", "--page", "1"]
    )
    assert result.exit_code != 0
    assert "--page cannot be combined with --date" in result.output


@pytest.mark.parametrize(
    "args",
    [
        ["search", "-s", "paragraph"],
        ["show", "--start", "1", "--end", "1"],
        ["toc"],
        ["info"],
    ],
)
def test_refused_database_is_a_plain_error(tmp_path: Path, args: list[str]) -> None:
    # A database built under another key revision is an expected refusal
    # after upgrading versiref, not an unexpected error.
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    with Database(db) as conn:
        conn.set_metadata("versification_key_revision", "0")
    result = CliRunner().invoke(main, [args[0], str(db), *args[1:]])
    assert result.exit_code == 1
    assert "Error:" in result.output
    assert "revision 0" in result.output
    assert "Unexpected error" not in result.output


def test_search_invalid_reference_query_is_brief(tmp_path: Path) -> None:
    db = _make_db(tmp_path, "doc_a", MINIMAL_MD_A, "Document A")
    result = CliRunner().invoke(main, ["search", str(db), "-r", "Lc 1:28"])
    assert result.exit_code == 1
    assert result.output.startswith("Error: Invalid reference query 'Lc 1:28'")
    assert len(result.output) < 200
