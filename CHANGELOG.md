# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

### Changed

- `index_document()` and `index_documents()` accept any `Mapping[str, object]` as `metadata`, not only a `dict[str, object]`. A type checker no longer rejects a `dict[str, str]` such as `{"title": "T", "versification": "eng"}`, because `dict` is invariant in its value type.

### Fixed

- A reference query that cannot be parsed is reported in one line, saying whether its book name was not recognized or where in the query parsing stopped. The message used to reproduce the parser's whole grammar, a regular expression of every book name in the style, which could run to hundreds of kilobytes.

## 0.13.0 - 2026-12-06

### Changed

- Added support for Python 3.15 (tested).
- Dropped support for Python 3.10, which is EOL since 2026-10-01.
- Requires versiref 0.16.0.
- New databases carry schema version 3.1 and record the versification's key revision and the versiref release that built them. When a later versiref changes how a versification numbers verses, every command refuses a database built before the change, naming the versiref release that built it, instead of quietly missing or mismatching references. Re-index it, or run that release of versiref instead. Existing 3.0 databases are still read, and need no re-indexing.

### Fixed

- A database the installed version cannot read (an unmarked or outdated one, or one whose verse keys a newer versiref reads differently) is reported as an error, not as an "Unexpected error".

### Security

- Requires mistune 3.3.4, which fixes CVE-2026-97698.

## 0.12.0 - 2026-11-19

### Changed

- Requires versiref 0.14.0, which reads the NABRE's lettered chapters of Esther as part of Esther, so that "Est 4:1–C:30" and "Est B:1; 3:14" are indexed and searched as written.
- New databases carry schema version 3.0, and databases from earlier versions must be re-indexed. versiref 0.14.0 numbers verses differently for the NABRE, and for Addition A to Esther in the LXX and CEI, so an older database would quietly miss or mismatch references; it is refused with a message to re-index instead.

### Fixed

- Indexing no longer warns that `<!-- margin: ... -->`, `<!-- mark: ... -->`, `<!-- data: ... -->`, and `<!-- update: ... -->` comments look like misspelled milestones. These are ordinary words that an author may use on purpose, as a corpus that keeps its marginal notes in `margin` comments does.

## 0.11.0 - 2026-11-16

### Added

- `search --phrase` (`-p`) searches for text exactly as written. `--string` reads its argument as an FTS5 search expression, so ordinary text containing punctuation, such as "God-bearer" or "Isa 7:14", was refused with an obscure error; `--phrase` finds those words in sequence. `search_database` takes a matching `phrase_query` argument.
- Date milestones. A document is dated by `date:` in its YAML frontmatter, or by a `<!-- date: 1896-09-20 -->` marker for dated items within one file. Search results report the date of each hit (`[Block 42, date 1896-09-20]`, `date="…"` in XML), which identifies the document a hit came from in a collection, and `show --date` retrieves a dated document. Dates are expected in ISO 8601 form; others are recorded as written, with a warning. Re-index to pick up dates from frontmatter.
- `<!-- page: end -->`, `<!-- marg: end -->`, and `<!-- date: end -->` end the run of a page, marginal number, or date, for material the number does not apply to, such as text added in an electronic edition or an appendix after the last numbered excerpt. Results there report no page, and `show --page` stops at the marker.

### Changed

- Requires versiref 0.13.0, whose references hold their verse ranges directly and may span books. A range such as "Matt–John" or "1 Sam 31:1–2 Sam 1:27" is indexed and searched as a single range, and a reference to a verse the versification omits, such as the NABRE's Matthew 17:21, is valid again.
- Indexing is several times faster on large documents.
- A failed `index` run leaves the existing database untouched. The old database used to be deleted first, so an error partway through, or in the second of several files, left a partial database or none. `index_documents` in the Python API builds one database from several files with the same guarantee.
- New databases carry schema version 2.1. Versions before this one can still open them, but do not know about document boundaries or end markers and show `end` as if it were a page.
- `info`, and the summary `index` prints, count milestones by type (`page milestones: 312`, `marg milestones: 48`) instead of giving one total, so it is clear which types a database records. `get_index_stats` reports the same breakdown as `milestone_counts`.
- A `--string` argument that is not a valid search expression is reported as such, with a pointer to `--phrase`, instead of as an unexpected error.
- `analyze` scores each candidate versification by verse range instead of by each book of a reference. One verse that a versification lacks no longer counts against the other ranges cited with it, so candidates that had tied are told apart, and the totals reported are larger.

### Fixed

- Numbered list items keep the numbers they were written with. A paragraph opening `42.` reads as a one-item list in Markdown and was stored as `1.`, losing the number the text is cited by. Databases built from sources with numbered paragraphs should be re-indexed.
- A metadata file with a `format`, `schema_version`, or `versification_scheme` key no longer produces a database that cannot be read. These keys belong to the index itself; they are now reported with a warning and not stored.
- `analyze` no longer exits with "Unknown book ID" when the text cites a book that the style recognizes only through `also_recognize`.
- The search documentation said that combining `-r` and `-s` returns only blocks matching both; it returns blocks matching either, as it always has.
- The unrecognized-abbreviation check made when indexing now sees abbreviations written with a trailing period (`Foo. 3:4`) and references with Roman-numeral chapters, as `analyze` already did. Both went unreported before, so expect new warnings when re-indexing a source that has them.
- In a database built from several files, each file is now a document of its own: a file with no page numbers, marginal numbers, or headings no longer reports those of the file indexed before it, and a page or section retrieved with `show` stops at the end of its file. Databases built from several files should be re-indexed; existing ones are read as before.
- `show --page` and `show --marg` no longer silently return the first match when the value is recorded more than once, as when each document of a collection restarts its page numbers. They list the places with their block IDs and file names, and `--start` chooses one.
- A milestone comment with a misspelled type, such as `<!-- pgae: 204 -->`, is now reported when indexing. It was indexed as ordinary text with no warning, so the page break silently went unrecorded and later results reported the page before it. The comment is still left in the text; unrelated comments such as `<!-- TODO: … -->` draw no warning.
- Milestone types are recognized in any letter case. `<!-- Page: 204 -->` was silently treated as an ordinary comment.
- A table keeps its rows on separate lines. It was stored as a single line, with header, delimiter, and rows run together.

## 0.10.1 - 2026-08-16

### Fixed

- The heading context shown with a result no longer keeps deeper headings that an intervening shallower heading has closed. A hit in a chapter with no subsections of its own was headed with the last subsection heading of an earlier chapter, attributing the passage to a section it is not in; the trail now lists only the headings that genuinely enclose the block, whether or not the document skips heading levels. Existing databases need no re-indexing — the trail is computed at search time.

## 0.10.0 - 2026-08-13

### Added

- A `title` declared in a source document's YAML frontmatter is now indexed as a heading opening the document, so that hits before its first real heading are shown under the document's title instead of under nothing. Documents that already head themselves — carrying a heading at that level or opening with the same title — are left alone, so a collection whose documents each begin with their own title heading gains no duplicates. The new `frontmatter_title_level` config key sets the level, or turns the heading off for collections that reserve the top levels for headings of their own.

### Fixed

- YAML frontmatter is no longer indexed. Markdown has no notion of frontmatter, so the block's closing `---` read as a heading underline and the whole of it — dates, descriptions, source URLs — was indexed as a heading. It was searchable text, and worse, being a heading it became the heading context for every following block up to the next real heading, so results were headed with a wall of YAML. Documents whose frontmatter carried book-like abbreviations could also draw spurious unrecognized-abbreviation warnings. Databases built from sources with frontmatter should be re-indexed.

## 0.9.1 - 2026-08-05

### Changed

- A block that a page break or marginal number falls inside now reports a range — `[Block 42, pages 204-205]`, `page="204" page_end="205"` in XML — instead of only the value it starts with, and the block text shows the `<!-- page: 205 -->` marker at the point where the value changes. Previously nothing distinguished a quotation from the tail of such a block from one on the page the block opens on, so a page number cited from a search result could be off by one. Marker positions are recorded to the character, so they survive the `<mark>` highlighting of a string search, and `show` output carries them too.

### Fixed

- List items written without blank lines between them ("tight" lists) are now indexed. Previously they were dropped in silence, taking with them their text, the Bible references they cited, and any page, marg, or scope milestone they contained; only the block and reference counts hinted that anything was missing. This bit documents converted from PDF, where numbered excerpts and hanging-indent bibliography entries routinely come out as list items. Databases built with an earlier version should be re-indexed to pick up the missing material.
- Markdown that the parser does not recognize now contributes its text to the index instead of being discarded — formatting fidelity may suffer, but content is never lost — and anything still skipped is reported as a warning at index time rather than passing unnoticed.

## 0.9.0 - 2026-07-29

### Added

- Marg milestones: mark the marginal numbers an anthology uses to cite its excerpts (e.g. Rouet's Enchiridion Patristicum numbering) with `<!-- marg: 652 -->` comments, indexed the same way page milestones are. Search results report the marginal number of each hit (`[Block 42, marg 652]`, `marg="652"` in XML), and `show --marg 652` retrieves the blocks of a numbered passage. Marginal numbers may be sparse, and editions that insert extra passages by appending a letter (e.g. Jurgens's "652a", "652b" between Rouet's "652" and "653", continuing past "z" by doubling the letter rather than restarting the alphabet — Rouet's 651–652 holds "651a" … "651z", "651aa", "651bb", "651cc", "651dd") can be indexed as-is: the letter suffix sorts as a sub-ordinal, so lookups and "nearby recorded values" hints on a miss order it correctly between the base number and the next one. This sub-ordinal ordering also applies to page values.

## 0.8.0 - 2026-07-20

### Changed

- Updated `versiref` to 0.10.0, which widens Bible-reference verse keys to carry a subverse ordinal. This lets inserted verses — such as the Greek additions to Esther (ESG 4:17a-z, which follow but are not part of ESG 4:17) — be matched and ordered distinctly from their base verse, while a subverse cited on an ordinary verse still matches that verse.
- Database schema version is now 2.0. Because the change alters how existing verse keys are interpreted, databases built by earlier versions are no longer compatible and must be re-indexed; searching one now fails with a clear "re-index the source document" message instead of silently returning wrong results.

## 0.7.0 - 2026-07-15

### Added

- Page milestones: mark page breaks in the source with `<!-- page: 204 -->` comments (inline or between paragraphs). The markers are stripped from the stored text and indexed separately, so they never disturb search or display. Search results then report the page of each hit (`[Block 42, page 204]`, `page="204"` in XML), and `show --page 204` retrieves the blocks of a printed page. Page numbers may be recorded sparsely; hits then report the most recent recorded page, and looking up an unrecorded page names the recorded pages around it (multi-part values like `2:84` compare part by part, and Roman-numeral front matter sorts before Arabic-numbered pages).
- Commentary scopes: databases can now record which passage a section comments on, as distinct from the passages it cites. `search --commentary -r "John 8:7"` finds the sections commenting on a passage and reports each section's block range for retrieval with `show`. When sections nest, the most specific one is returned, with the enclosing sections visible as heading context. Scopes come from headings that contain a reference (enable with `commentary_headings: true` in the indexing config — for works that are actually commentaries) or from explicit `<!-- scope: John 7:53-8:11 -->` … `<!-- scope: end -->` markers, which also cover works that comment passages out of canonical order.
- `info` and the `index` summary report milestone and commentary-scope counts when present.

### Changed

- Database schema version is now 1.1 (new `milestone` and `commentary_scope` tables). Existing 1.0 databases remain fully searchable — they simply have no pages or scopes until re-indexed.

## 0.6.3 - 2026-07-15

### Changed

- The indexing documentation now describes the optional `description` metadata key and encourages setting it.
- Updated `versiref` to 0.8.0, which adds support for Roman-numeral chapter numbers (common in Latin texts) via the `chapter_number_style` reference-style setting and the new bundled `la-vetus` style.
- The `analyze` command's abbreviation scan now follows the style's chapter-number convention: with a Roman-numeral style it looks for Roman-numeral chapters (accepting both subtractive and additive forms, e.g. `XIV` and `XIIII`, and skipping letter sequences that are not well-formed numerals), and it recognizes abbreviations written with a trailing period (e.g. `Isa.`).

## 0.6.2 - 2026-07-05

### Fixed

- Indexing to an output path that already holds a database now rebuilds it from scratch instead of adding a second copy of every block. Repeatedly re-indexing the same source (for example, while checking a fix) no longer inflates the block and reference counts or produces duplicate search hits. Indexing several input files in one `index` command still combines them into a single database as before.

### Changed

- The indexing documentation now recommends putting `versification` in the config file rather than the metadata file, since it is an indexing parameter and not bibliographic metadata reusable by other outputs, and points to `versiref`'s own bundled docs and its `versiref list versifications` / `versiref list book-names` commands for discovering the available schemes and book-name sets.

## 0.6.1 - 2026-06-30

### Fixed

- References that carry a versification identifier (e.g. "Ps 50:1 Vulg." in a document otherwise cited in English versification) are now indexed at their correct location in the database's versification. Previously such a reference was stored under the raw verse numbering of its own versification, so searching for the equivalent verse in the database's scheme (Ps 51:1) would not find it.

### Changed

- Requires versiref >= 0.6.0, which recognizes trailing versification identifiers when scanning.

## 0.6.0 - 2026-06-29

### Added

- The user documentation (`README`, `indexing`, and `searching`) now ships inside the installed package, so a version-matched copy is available wherever versiref-search is installed, without downloading anything separately.
- `docs` subcommand: prints the filesystem path to the bundled documentation directory, so you can open or `cd` to it from the shell. Pass a file name (e.g. `versiref-search docs searching.md`) to print the path to a single doc instead.

## 0.5.0 - 2026-06-14

### Added

- `show` can now retrieve a whole section at once. Add `--section LEVEL` to pull everything under a heading of that level — a sermon, a chapter of a patristic work, and the like. Point at it with a block it contains (`--start 42 --section 2`) or by its heading text (`--heading "NATIVITY OF THE LORD" --section 2`); add `--end` to span several sections. A section stops at the next heading of the same or a shallower level, so it never spills into the following chapter. To prevent accidentally pulling a whole work, `show` refuses sections larger than `--max-blocks` (default 200) and tells you to raise the limit or pick a deeper level.
- Every command that reads a database (`search`, `show`, `info`, and the table-of-contents reader) now verifies that the file is a versiref-search index before using it. A database from another versiref tool (e.g. versiref-bible), or one built before this check existed, is rejected up front with a clear message telling you to re-index, instead of failing partway through. New indexes carry a `format` marker so they pass the check.

### Changed

- The `context` command is now named `show`. Its existing block-range behaviour (`--start`/`--end`) is unchanged.

## 0.4.1

### Added

- `analyze` subcommand accepts `-c`/`--config FILE`, reusing the same YAML format as `index`. The `style` (named or inline), `parser_sensitivity`, and `abbreviations_whitelist` keys take effect; whitelisted abbreviations no longer surface as "unrecognized" in the report.
- The analyze ranking flags the configured versification (from the config or its linked metadata file) with a leading `*`, so you can see at a glance whether your configured choice is also the best fit.

### Changed

- `analyze` deduplicates references by canonical form before ranking. Spelling variants of the same citation ("Lk 1:28" and "Luke 1:28") and repeated citations of the same verse now contribute one entry to the reference pool rather than several, so ranking percentages reflect the diversity of references in the source rather than how often each one is cited.
- `analyze` is much faster due to the elimination of some unnecessary processing.

## 0.4.0

### Added

- `analyze` subcommand: a preflight tool that scans one or more Markdown files, recommends bundled book-name sets to cover any abbreviations the configured `--style` does not already recognize, and ranks named versifications by how well they fit the references in the text. Documented in `docs/indexing.md`.
- Public Python API: `analyze_documents`, `analyze_abbreviations`, `VersificationScore`, `AbbreviationAnalysis`.

## 0.3.0

### Added

- `toc` subcommand: prints a table of contents of a database's headings. Supports `--depth` (default 2), `--start`/`--end` for block-ID ranges, and `--xml` for machine-readable output.
- `--start` and `--end` options on the `search` command to restrict a search to a range of block IDs.

### Changed

- Search output annotates heading-context lines with their block IDs, matching the form used by `toc`. In plain text, each heading line ends with `{block=N}`; in XML, each heading is wrapped in `<block n="N">...</block>` just like the matched block.

## 0.2.2

### Added

- Reference-search hits are now wrapped in `<mark>` tags in returned block text, using the character spans recorded at indexing time. When a block is matched by both a string and a reference query, string highlighting still wins.

### Changed

- `index` command warns when a source document yields no references.
- Refined the regex used by `find_unrecognized_abbreviations` to reduce false positives.

## 0.2.1

### Added

- `--xml` flag on `search` command for XML-delimited output.
- `parser_sensitivity` config option for controlling versiref parser sensitivity.
- `invalid_references` config option for handling out-of-range references during indexing.
- `--native` flag on `search` command to use the source document's native versification.
- User-facing documentation in `docs/`.

### Changed

- Default search versification is now `eng`.
- Reduced sensitivity of `find_unrecognized_abbreviations` to avoid false positives.

## 0.1.1

### Fixed

- `--version` flag now reports versiref-search version instead of versiref's.

### Changed

- `index` command accepts multiple input files.

## 0.1.0

Initial release.
