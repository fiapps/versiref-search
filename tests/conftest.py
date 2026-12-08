"""Shared fixtures for versiref-search tests."""

from pathlib import Path

import pytest

from versiref import RefStyle
from versiref.search import index_document

SAMPLE_MD = Path(__file__).parent / "data" / "irenaeus-ah-3.21.md"

MINIMAL_MD_CONTENT = """\
# Chapter One

Opening paragraph referencing Lk 1:28.

## Section A

Second paragraph citing Ps 45:10.

Third paragraph with no references.
"""


@pytest.fixture(scope="session")
def ref_style() -> RefStyle:
    """Return the standard reference style used across tests."""
    return RefStyle.named("en-cmos_short")


@pytest.fixture
def minimal_md(tmp_path: Path) -> Path:
    """Create a small Markdown file with two Bible references in separate paragraphs."""
    path = tmp_path / "test.md"
    path.write_text(MINIMAL_MD_CONTENT, encoding="utf-8")
    return path


@pytest.fixture
def indexed_db(tmp_path: Path, minimal_md: Path, ref_style: RefStyle) -> Path:
    """SQLite database indexed from minimal_md."""
    db_path = tmp_path / "test.db"
    index_document(
        input_path=minimal_md,
        output_path=db_path,
        metadata={
            "title": "Test Document",
            "versification": "eng",
            "lang": "en",
            "author": "Test Author",
        },
        ref_style=ref_style,
    )
    return db_path
