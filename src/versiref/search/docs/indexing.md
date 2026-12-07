# Building Databases

This document covers creating versiref-search databases from Markdown source documents.
If you only need to search existing databases, see [searching.md](searching.md).

> Reference styles, versification schemes, and book-name sets all come from the underlying `versiref` package.
> It ships its own documentation — run `versiref docs` to print the path to it — and offers `versiref list versifications` and `versiref list book-names` to see what is available by name.

## Quick Start

Index a Markdown file into a searchable database:

```sh
versiref-search index chapter1.md -o mybook.db -m metadata.yaml
```

Index multiple files into one database:

```sh
versiref-search index ch1.md ch2.md ch3.md -o mybook.db -m metadata.yaml
```

Each file is a separate document within the database.
Page numbers, marginal numbers, and headings apply only within the file that records them, so a file with none of its own does not inherit them from the file indexed before it.

Use a config file for more control:

```sh
versiref-search index ch1.md ch2.md -o mybook.db -c config.yaml
```

If indexing completes with zero references found, versiref-search will emit a warning.
This usually means the selected style does not match the source text.

## Analyzing a Document Before Indexing

Before committing to a `--style` and a `versification`, run `versiref-search analyze` on the source to see which abbreviations the style covers and which named versification best fits the references in the text.

```sh
versiref-search analyze chapter1.md
```

The command performs two analyses, in order.

**Abbreviation coverage.**
It scans the text with a regex built from the style's chapter/verse separator, then drops anything the style's `recognized_names` already covers.
For whatever is left, it greedy-picks the smallest list of bundled standard-name sets (e.g., `en-sbl_abbreviations`, `en-douay-rheims_names`) that cover the unrecognized names, and reports any leftovers that no bundled set covers.
Candidate sets are scoped to the language prefix of the configured style (e.g., `en-*`); a style whose identifier has no `xx-` or `xxx-` prefix falls back to all bundled sets.
Before the second step, the recommended sets are merged into the style via `also_recognize` so the parser can pick up the previously-unrecognized references.

**Versification ranking.**
With the enriched style in hand, it scans the references and ranks every named versification by the percentage of references that are valid in it (book in the canon, chapter and verse in range).
A higher score suggests the text was authored against that scheme.
Differences typically show up in Psalm numbering and in the inclusion of deuterocanonical books.

Example output:

```text
Analyzed 1 file(s).

Additional book-name sets needed (en-*):
  en-douay-rheims_names
  en-sbl_abbreviations

Names not covered by any set: PL

Reference pool: 137 reference(s).

  Versification     Valid  Total  Score
* lxx                 132    137  96.4%
  vulgata             129    137  94.2%
...

* configured versification (lxx)
```

The leading marker column flags the versification declared in your config (or its metadata file) so you can see at a glance whether your configured choice is also the best fit.
The marker only appears when a config file is supplied.

To act on the report:

- Add the recommended sets to your inline `style:` config block via `also_recognize`, or pick a `--style` whose recognized names already include them.
- Set the top-ranked versification as the `versification` value in your config file (or, if you index without one, in the metadata file).
- Add genuinely-non-Bible abbreviations (e.g., `PL` for *Patrologia Latina*) to `abbreviations_whitelist` so the indexer's abbreviation check stops flagging them.

You can pass the same config file you use for indexing with `-c`/`--config`.
`analyze` reads the `style`, `parser_sensitivity`, and `abbreviations_whitelist` keys, applies the whitelist to suppress non-Bible abbreviations from the report, and flags the configured `versification` in the ranking.
This lets you iterate on a config and confirm it still covers the source — including custom abbreviations defined in an inline `style:` block — before re-running `index`.

If the configured style already recognizes everything, the command prints `All abbreviations are recognized by the configured style.` and proceeds straight to the versification ranking.
If the reference pool is empty (no recognized references at all), the versification ranking is skipped and the command exits with a non-zero status.

### CLI options

```text
versiref-search analyze [OPTIONS] INPUT_FILES...
```

| Option | Description |
|--------|-------------|
| `-c`, `--config` | YAML config file (same format as `index`); supplies `style`, `parser_sensitivity`, `abbreviations_whitelist`, and the marked `versification` |
| `--style` | Named reference style (overrides config; default: `en-cmos_short`) |
| `--sensitivity` | Reference scanner sensitivity: `verse`, `chapter`, or `book` (overrides config; default: `verse`) |

## Metadata File

Every database requires metadata.
The metadata file describes the *work* — title, author, and the like — not how it is indexed.
Keeping indexing parameters out of it means the same metadata file can feed other outputs built from the same source (for example, a Verbum Personal Book).
The file is YAML, optionally wrapped in front-matter delimiters (`---`):

```yaml
---
title: Commentary on Romans
author: J. Smith
lang: en-US
description: Verse-by-verse commentary on Romans; passages are numbered and cross-referenced by the doctrinal index.
---
```

All key-value pairs are stored in the database, except `format`, `schema_version`, `versification_scheme`, `versification_key_revision`, and `versiref_version`.
The index uses those keys for itself, so it reports them with a warning and does not store their values.

`versification_key_revision` and `versiref_version` record how the versification numbered verses when the index was built, and which release of versiref built it.
If a later versiref numbers the versification's verses differently, every command refuses the database rather than give wrong results.
The message names the versiref release that built it: re-index the source documents, or run that release instead (e.g., `uvx --with versiref==0.16.0 versiref-search ...`).
List values are joined with " and " (e.g., multiple authors).

### Required Keys

| Key | Description |
|-----|-------------|
| `title` | Title of the work |

A `versification` is also required, but it is an indexing parameter rather than bibliographic metadata.
When you index with a config file, set it there (see [Config File](#config-file)) and leave it out of the metadata file, so the metadata stays reusable.
Put `versification` in the metadata file only when you index without a config file.
Do not set it in both places.

### Common Optional Keys

These are not enforced but are conventional:

| Key | Description |
|-----|-------------|
| `author` | Author(s) of the work |
| `translator` | Translator(s) |
| `date` | Publication date |
| `lang` | Language code (e.g., `en-US`) |
| `description` | Free-text summary of what the database contains and when to search it |

A `description` is worth adding whenever the `title` alone does not tell a reader — human or LLM — what the database holds or when to reach for it.
Use it to summarize the work's subject and scope, to signal the kinds of questions the database can answer, and to flag anything special that a searcher needs to know about the contents.
For example, note that the text uses numbered passages referenced by a doctrinal index, or that coverage is limited to certain books.
An agent choosing among several databases can read these descriptions to decide which one to search.

## Config File

A config file centralizes indexing options in YAML.
Pass it with `-c`/`--config`.
Here is a full example with all supported keys:

```yaml
# Path to metadata file (resolved relative to config file location)
metadata: metadata.yaml

# Versification scheme for indexing (its preferred home; see Metadata File)
versification: eng

# Reference style: a named style or an inline definition
style: en-cmos_short

# Parser sensitivity for reference scanning
parser_sensitivity: verse

# How to handle invalid references (out-of-range chapter/verse)
invalid_references: warn

# Abbreviations to ignore when checking for unrecognized book names
abbreviations_whitelist:
  - PL
  - SC

# Disable the unrecognized abbreviation check entirely
skip_abbreviations_check: false

# Derive commentary scopes from headings that contain Bible references
commentary_headings: false

# Heading level for a title taken from YAML frontmatter (false to index none)
frontmatter_title_level: 1
```

### Config Key Reference

#### `metadata`

Path to the YAML metadata file.
Resolved relative to the config file's directory.
Can be overridden by the CLI `--metadata` option.

#### `versification`

Versification scheme name (e.g., `eng`, `lxx`, `Vulgata`).
This is the preferred place to set the versification, since it is an indexing parameter rather than bibliographic metadata.
If it is also present in the metadata file, the config value wins.
Run `versiref list versifications` to see the available schemes.

#### `style`

Reference style for parsing Bible references in the source text.
Can be either:

- A **named style** string (e.g., `en-cmos_short`, `en-sbl`).
  The default is `en-cmos_short`.
- An **inline style definition** as a YAML mapping with `names`, `chapter_verse_separator`, and optionally `also_recognize`.
  This is useful for texts that use non-standard abbreviations.

Run `versiref list book-names` to see the bundled book-name sets you can draw on for `names` and `also_recognize`.

Inline style example:

```yaml
style:
  names:
    GEN: Gen
    PSA: Ps
    MAT: Mt
    # ... (all book IDs you need)
  chapter_verse_separator: ":"
  also_recognize:
    - Acts: ACT
      Rv: REV
```

The CLI `--style` option overrides this (named styles only).

#### `parser_sensitivity`

Controls which references the parser reports.
Default: `verse`.

| Value | Behavior |
|-------|----------|
| `verse` | Only references that specify verse numbers |
| `chapter` | Also includes whole-chapter references (e.g., "Romans 3") |
| `book` | Also includes bare book names (e.g., "Romans") |

Higher sensitivity produces more matches but also more false positives.

#### `invalid_references`

How to handle references with out-of-range chapter or verse numbers (e.g., Psalm 151 in a Protestant versification).
Default: `warn`.

| Value | Behavior |
|-------|----------|
| `warn` | Log a warning and include the reference in the database |
| `exclude` | Log a warning and skip the reference |
| `ignore` | Include silently without warning |

References to books that are not part of the database's versification are always excluded regardless of this setting, because they cannot be represented in the reference index.

#### `abbreviations_whitelist`

A list of abbreviation strings to ignore when checking for unrecognized book names.
Useful when the source text contains abbreviations that look like Bible references but aren't (e.g., `PL` for Patrologia Latina).

#### `skip_abbreviations_check`

Set to `true` to disable the unrecognized abbreviation check entirely.
Default: `false`.
The CLI `--skip-abbreviations-check` flag also disables it.

#### `commentary_headings`

Set to `true` to derive commentary scopes from headings.
Default: `false`.
When enabled, every heading that contains a recognized Bible reference records that passage as the *subject* of the section the heading opens — the section is treated as commentary *on* the passage, not merely as citing it.
The section runs from the heading through the block before the next heading at the same or a shallower level, so per-verse subsections nest naturally inside a pericope-level section.
Enable this only for works that are actually commentaries; in other works a reference in a heading is usually just a citation.
See [Milestones](#milestones) for scope markers you can place in the text when suitable headings do not exist, and [searching.md](searching.md) for how to query scopes.

#### `frontmatter_title_level`

Heading level (1–6) at which a `title` declared in a source document's YAML frontmatter is indexed as a heading.
Default: `1`.
Set to `false` to index no such heading.
See [YAML Frontmatter](#yaml-frontmatter).

## YAML Frontmatter

A source document may open with a YAML frontmatter block:

```markdown
---
date: 1898-09-05
title: Diuturni Temporis
---

*To Our Venerable Brethren...*
```

The block is recognized only at the very start of the file, and it is **not indexed**: its keys are neither searchable text nor document metadata.
Two keys are put to use, `title` and `date`.
(Document metadata comes from the metadata file; see [Metadata File](#metadata-file).)
A leading `---` that is not followed by a YAML mapping keeps its ordinary Markdown meaning as a thematic break, and a warning says so.

When the frontmatter declares a `title`, that title is indexed as a heading opening the document, so that blocks before the document's first real heading still have heading context in search results.
Two cases leave the document as it is, since it already heads itself:

- the document contains a heading at `frontmatter_title_level` or shallower — it would otherwise end up with two competing top-level headings;
- the document's first heading repeats the title — the title would otherwise be indexed twice.

The level is set with [`frontmatter_title_level`](#frontmatter_title_level).
A collection that reserves level 1 for a heading of its own — an overview document heading the whole corpus, say — will want its documents at level 2, or no title heading at all.

When the frontmatter declares a `date`, the document is dated from its first block, exactly as if it opened with a `<!-- date: ... -->` marker (see [Date Milestones](#date-milestones)).
A date marker written at the very top of the document takes precedence over the frontmatter.

## Milestones

Milestones are markers embedded in the source Markdown as HTML comments.
They are **stripped from the stored text** at indexing time and recorded in a separate index, so they never interfere with phrase matching or reference scanning.
Page, marg, and date markers are put back into the text of results and `show` output, at the character position they were stripped from, so a break falling mid-block stays visible (see [searching.md](searching.md)).
Four milestone types are recognized; any other HTML comment is left in the text untouched.
The type may be written in any letter case (`<!-- Page: 204 -->`).

A comment whose type is a near miss for one of the four, such as `<!-- pgae: 204 -->` or `<!-- pages: 204 -->`, is still left in the text, but indexing warns about it, because a misspelled marker records nothing and every result after it would report the wrong page.
The warning quotes the comment so you can find it in the source; a type repeated through a document is reported once, with a count.
Unrelated comments such as `<!-- TODO: check this -->` draw no warning.
Neither do `margin`, `mark`, `data`, and `update`, which resemble a milestone type but are words in their own right: `<!-- margin: ... -->` is a reasonable way to keep a marginal note.

### Page Milestones

A page milestone records where a page of the printed edition begins:

```markdown
Text ending page 203. <!-- page: 204 --> Text starting page 204.

<!-- page: 205 -->

A paragraph that starts page 205.
```

The value is free text, so Roman-numeral front matter (`<!-- page: xvii -->`) works too.
Markers may fall mid-paragraph (the break position is recorded to the character) or stand alone between blocks.

With page milestones present, search results automatically report the page of each hit, and `show --page` retrieves the blocks of a given page (see [searching.md](searching.md)).
A hit on a block a page break falls inside reports both pages, and shows the marker where the break falls.
Page numbers may be sparse — you can record only some page breaks — in which case a hit reports the most recent *recorded* page before it.

### Marginal-Number Milestones

A marg milestone records where a passage identified by a marginal number in an anthology begins — for example, the numbers Rouet's Enchiridion Patristicum assigns to its excerpts:

```markdown
<!-- marg: 652 -->

Text of excerpt 652.

<!-- marg: 653 -->

Text of excerpt 653.
```

Marginal numbers may be sparse, and are looked up and reported the same way page numbers are (`show --marg`, and automatically in search results — see [searching.md](searching.md)).

Some editions insert extra passages between two marginal numbers by appending a letter, as Jurgens's translation does between Rouet's 652 and 653 (`652a`, `652b`).
That works as a plain value — index it with `<!-- marg: 652a -->` — and it also sorts correctly (`652` < `652a` < `652b` < `653`) for the "nearby recorded values" hint when a lookup misses.
When a run of letters is long enough to exhaust the alphabet, Jurgens continues by doubling the letter rather than restarting at `aa`, `ab`, `ac`, …: the longest such run, between Rouet's 651 and 652, goes `651a` … `651z`, `651aa`, `651bb`, `651cc`, `651dd`.
That sorts correctly too — a repeated-letter suffix of length *n* on the *k*-th letter is ordered as sub-ordinal `(n - 1) * 26 + k`.

### Date Milestones

A date milestone records the date of the text that follows — the date an encyclical was issued, an audience given, or a letter written:

```markdown
<!-- date: 1896-09-20 -->

# Fidentem Piumque Animum

The text of the encyclical.
```

Most often the date comes from the document's frontmatter instead (`date: 1896-09-20`), which dates the whole file with no marker needed.
Markers are for dating items within one file, such as a collection of letters: each marker dates everything up to the next one.

With date milestones present, search results report the date of each hit (`[Block 42, date 1896-09-20]`), which tells you which document of a collection the hit came from, and `show --date` retrieves a dated document or item (see [searching.md](searching.md)).
In a database built from several files, a file with no date reports none; it does not take the date of the file before it.

Write dates in ISO 8601 form, to whatever precision is known: `1896-09-20`, `1896-09`, or `1896`.
Any other form, such as `September 20, 1896`, is recorded as written but draws a warning, since it will not sort with the others or be found by its ISO form.

### Ending a Page, Marginal-Number, or Date Run

A page, marginal number, or date stays in effect until the next one, or the end of its file.
Where material follows that the number does not apply to — text added in an electronic edition that is on no printed page, or an appendix after the last numbered excerpt — end the run with the value `end`:

```markdown
The last paragraph of page 311.

<!-- page: end -->

A note added in the electronic edition.

<!-- page: 312 -->

Text of page 312.
```

Results in the note report no page, and `show --page 311` stops where the run ends.
`<!-- marg: end -->` and `<!-- date: end -->` work the same way.
The value `end` (in any letter case) is therefore reserved and cannot name a page, marginal number, or date.

### Scope Milestones

A scope milestone marks a span of text as commentary on a passage, independent of headings:

```markdown
<!-- scope: John 7:53-8:11 -->

Commentary on the pericope adulterae, placed here in an appendix.

More commentary.

<!-- scope: end -->
```

The scope runs from the marker to a `<!-- scope: end -->` marker, the next scope marker, or the end of the document, whichever comes first.
The reference is parsed with the same style and versification as the rest of the document.
Explicit scope markers do not nest; for nested scopes (a pericope section containing per-verse subsections), use headings with `commentary_headings: true` instead.
Because scopes are recorded as explicit block ranges, they work even when a work comments passages out of canonical order.

## CLI Options Reference

```text
versiref-search index [OPTIONS] INPUT_FILES...
```

| Option | Description |
|--------|-------------|
| `-o`, `--output` | Output SQLite database file (required) |
| `-m`, `--metadata` | YAML metadata file (overrides config) |
| `-c`, `--config` | YAML config file |
| `--style` | Named reference style (overrides config) |
| `--skip-abbreviations-check` | Disable abbreviation checking |
| `--whitelist` | Comma-separated abbreviations to ignore (overrides config) |

CLI options take precedence over config file values where both apply.

## Python API

The `versiref.search` package exports the following functions and types for programmatic use:

- `index_documents`, `index_document`, and `get_index_stats` — build and inspect databases. `index_documents` builds one database from several files, as the `index` command does.
- `analyze_documents` — rank named versifications against a set of source files; returns `list[VersificationScore]`.
- `analyze_abbreviations` — find unrecognized book abbreviations and recommend bundled standard-name sets to cover them; returns an `AbbreviationAnalysis`.

See their docstrings for full parameter documentation.
