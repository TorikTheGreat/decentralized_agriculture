# How this repository is organised

This repository holds the project's written work: the whitepaper that states the shared vision, and the technical reports that hold the detailed analysis behind it. Firmware, hardware designs, the operating-system layer and the data commons are expected to live in their own repositories later; this document will point to them when they exist.

## Layout

| Path | Contents |
|---|---|
| `whitepaper/` | The vision paper (LaTeX). `main.tex` lists the chapters it compiles; chapters live in `whitepaper/chapters/<topic>/`. |
| `reports/<topic>/` | One folder per technical report. Each holds its LaTeX source and an `analysis/` folder with the code and data provenance needed to reproduce every number it reports. First report: `reports/nutrition/`. |
| `bibliography/references.bib` | The single bibliography shared by the whitepaper and all reports. Add entries here, never to a per-document copy. |
| `BACKLOG.md` | Agreed work not yet done, in planned order. |
| `tools/` | Tooling for research and verification (e.g. PDF text extraction). |
| `.claude/commands/` | Written procedures for verifying and expanding sections, used with Claude Code. |
| `deprecated/` | Superseded material kept for reference. Nothing here is maintained. |
| `sources/` | **Local only, never committed** (see below). |

## Documents

- The whitepaper is the shared vision: the problem, why it matters, and the proposed direction. It quotes few numbers and cites the technical reports for detail.
- Each technical report must be self-contained: a reader with only its PDF can see every input, its source, every formula and the dataset versions, and reproduce the numbers (methods appendix). Documents do not refer the reader to this repository.
- Every factual claim cites a source with a precise locator (page, section, table or figure). Numbers we compute ourselves are labelled "our calculation" (from the analysis code) or "our arithmetic" (simple ratios).

## Sources

- Every source cited must be held in full and read in full before any of its content is used. Abstracts, search results and summaries are not sources.
- Source files (PDFs, extracted text, downloaded data) go in `sources/`, which is gitignored. They are copyrighted or licensed for private use, and must never be committed, uploaded or shared. Anyone can obtain them from the bibliography (authors, title, DOI); notes on which version is cited (for example an accepted manuscript with different page numbers) go in the entry's `annotation` field.
- Respect each source's terms of use. Do not reproduce figures or tables from sources in our documents; report the numbers with citations instead.
- Raw third-party datasets (FAOSTAT, USDA, CBS, PVGIS) are not committed either; each analysis folder records where to fetch them and how they were processed (`data/PROVENANCE.md`).

## Code

- Analysis scripts read their inputs from paths found relative to the repository root (see `reports/nutrition/analysis/snut_analysis/repo_paths.py`), never by counting folder levels.
- Every script that produces a number used in a document is listed in that analysis folder's README, and an independent check script re-computes the key results.
- Python dependencies: `requirements.txt` at the root and in each analysis folder; use one virtual environment at the root (`.venv`, not committed).

## Commits

- Commits and pushes are made by the maintainer, who reviews what is staged. Stage files by name; never stage `sources/`.
- Build artefacts (LaTeX `.aux`, `.log`, `.fls`, `.out` and similar) are not committed. The compiled whitepaper PDF is committed so that readers can download it without building. PDF metadata (dates, tool versions, paths) is stripped in `main.tex`.

## Licences

The project is meant as a gift to anyone. The engineering work uses share-alike (copyleft) licences, with the intent that work built on it and distributed stays open. The licence texts themselves are the only binding terms; nothing in this document interprets them.

| What | Licence | File |
|---|---|---|
| Whitepaper, technical reports, documentation | Creative Commons Attribution 4.0 (CC-BY 4.0) | `LICENSE` |
| Code in this repository (analysis scripts, tools) and all future project software and firmware | GNU Affero General Public License v3.0 (AGPL-3.0) | `LICENSE-CODE` |
| Hardware designs (future repositories) | CERN Open Hardware Licence v2, strongly reciprocal (CERN-OHL-S) | to be added with the designs |
| Shared data (future data commons) | Open Database License (ODbL) | to be added with the data |
| Trained models | not yet decided | |

- Material quoted or cited from sources remains under its owners' terms and is not covered by these licences.
- Externally licensed data (e.g. FAOSTAT, with non-commercial terms) is kept separate from the project's own data, so that it does not restrict the project's licences.
- Contributions are accepted under the licence of the folder they go into. A contributor agreement or a Developer Certificate of Origin will be set up before the project opens to outside contributions.
