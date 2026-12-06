# Verify Paper

Run a full citation, numbers and narrative audit of a whole document: the whitepaper or one technical report. One subagent reads each cited source in full, two cross-check agents test the numbers and the logic, and the orchestrator adds a document-wide audit. Findings are appended to `sources/corrections.md`. Corrections are then applied in the chosen mode, re-verified, and the document is rebuilt.

The per-source procedure (brief, packets, independence, long sources, books, page numbers, verdicts, privacy) is the one defined in `/verify-section` Step 2; this command applies it to every source of the document at once.

## Usage

```
/verify-paper [target] [--draft] [--expand]
```

- `target`: `whitepaper` (default) or a report folder such as `reports/nutrition`.
- `--draft`: correction mode for draft text (as in `/verify-section` Phase 2): clear errors, wrong locators, misattributions and missing caveats are applied directly after self-verification; only genuine decisions go to the user. Without it, no edits are made until the user works through the items (default).
- `--expand`: also scan for expansion opportunities (gaps, cross-section relevance, temporal staleness), logged as `E` items for `/expand-section`.

State the target and mode to the user before starting.

Example: `/verify-paper reports/nutrition --draft`

---

## Orchestrator workflow

### Step 0 — Identify the document

- **Whitepaper**: the compiled chapters are the non-commented `\input` lines of `whitepaper/main.tex`; chapter files live at `whitepaper/chapters/<dir>/<file>.tex`.
- **Report**: `reports/<topic>/main.tex` compiles `reports/<topic>/<topic>.tex`; its analysis code, if any, is in `reports/<topic>/analysis/`.

Read the whole document. Extract every `\section`, `\subsection` and `\subsubsection` heading with its line range, and write a **document outline**: one line per section summarising its argument. Choose a pass ID (e.g. the next free `SN<n>` for the nutrition report, `WP<n>` for the whitepaper) and create the folder `sources/<pass-id>_verify_<date>/` with `packets/` and `reports/` inside.

### Step 1 — OCR text and citation map

1. Ensure every source has an OCR text file in `sources/ocr/` (`.venv/bin/python tools/extract_text.py --file sources/<file>.pdf`).
2. Extract every citation key used in the document.
3. Load `sources/citation_map.md` if present and update it incrementally: new keys, new files, previously unresolved keys.
   - **Pass 1, filename matching**: compare author surname and year against filenames.
   - **Pass 2, metadata**: for files with uninformative names, read the first page to extract title, authors and year. **Privacy**: strip download stamps, addresses, institution names, e-mails and usernames before printing anything; if one is exposed, do not repeat it and tell the user.
4. Keys still unresolved are "Not available locally": they are flagged, never verified from memory. Data-set citations (e.g. FAOSTAT, USDA, PVGIS) are checked by the numbers agent, not by a source agent.

### Step 2 — Brief and packets

1. Write the brief to `sources/<pass-id>_verify_<date>/BRIEF.md`, containing everything `/verify-section` Step 2b requires of a source agent: read the whole source (OCR text plus PDF images), the checks (factual, temporal, attribution, scope, denominators, caveats, disconfirming evidence, wording), printed versus PDF pages, recomputation of derived figures, bibliography check, funding and conflicts of interest, privacy, the report format with `EVIDENCE FOR GREP` and `SECTIONS READ`, and the final message format. Add the document outline, so agents can judge cross-section relevance.
2. Write one packet per source to `packets/`: file paths, OCR line count, bibliography entry, and every line of the document that cites the source, with line numbers. A source cited in several sections gets **one** packet covering all its citing lines.
3. **Long sources** (more than about 90,000 words) get several packets by OCR line range, each marked with its assigned part. **Books** are read chapter-only only with the user's approval for that specific book; the approved chapters go in the packet and in the bib entry's `annotation`.

### Step 3 — Dispatch

Launch, in parallel (all Agent calls in one message where possible):

- **One source agent per packet.** Do not group several sources into one agent. The only exception is pairing very short sources (a few pages each), and only with the user's approval for that run.
- **Numbers agent** (if the document has analysis code or computed figures): re-runs the scripts and their independent check scripts; compares every number labelled "our calculation" or "our arithmetic", every number in the document's tables and every computed result in the text against the result files, reporting every mismatch including rounding; checks that any methods text describes what the code does.
- **Logic agent**: internal contradictions, statements made stale by later edits, conclusions stronger than the numbers, unsupported specific claims, unstated assumptions the results depend on, wrong cross-references.
- **With `--expand`**: each source agent also reports, in a separate section of its report, findings beyond what is cited that would strengthen any section of the outline, and time-sensitive findings in sources older than ten years.

**Independence.** No agent reads `sources/corrections.md`, earlier verification reports or tallies. Each agent writes only its own report.

### Step 4 — Collect, confirm, check completeness

1. A report from an agent that stopped before finishing, or whose `SECTIONS READ` is incomplete, is **partial**: re-dispatch that packet, and never use a partial report's verdicts.
2. **Grep-confirm every non-OK finding** against the OCR text, including those that will only be logged. If the grep contradicts the agent, re-read the passage and resolve it.
3. Resolve cross-source issues no single agent could see (e.g. figures from two sources combined with incompatible denominators).

### Step 5 — Document-wide audit

Read the whole document and evaluate:

- **5a Argumentative arc**: does each section build on the earlier ones? Flag sections that need information from later sections.
- **5b Redundancy**: statistics or arguments that appear in more than one section; choose the natural home and flag the others for `\ref{}`.
- **5c Terminology**: terms used inconsistently, defined twice, or not defined at first use.
- **5d Thesis connectivity**: one sentence per section on how it serves the document's purpose (for the whitepaper, the central thesis; for a report, its stated purpose); flag weak links.
- **5e Scope discipline**: tangents, solution content in context chapters, discussion the argument does not need.
- **5f Citation consistency**: the same source cited with inconsistent framing in different sections.
- **5g Statistic consistency across documents**: grep the document's key percentages, counts and named quantities across the whole whitepaper and all reports (`whitepaper/chapters/`, `reports/*/*.tex`), in both directions: where other documents quote this one, and where this one quotes them. Flag different values, denominators or framings.

### Step 6 — Append findings to the corrections log

**Never overwrite `sources/corrections.md`.** Append a section for this pass:

```markdown
## <PASS-ID>: <document> verification (<date>)

Scope, agents run, sources read (and any partial or unread parts), script outcomes, mode.

| # | Category | Type | Severity | Status | Summary |
|---|----------|------|----------|--------|---------|
| <PASS-ID>-C1 | Citation | Verify | Major | Pending | [one-line summary] |

### <PASS-ID>-C1. [short title]
**Status:** Pending | Applied
**Category:** Citation | Bibliography | Narrative | Numbers
**Type:** Verify | Expand
**Severity:** Major | Minor
**Lines:** [file, line numbers]
**Current text:**
> [exact quoted text]
**Issue:** [full description, including what the source actually says]
**Source locator:** [page/section/table in the source; OCR line of the evidence]
**Applied change:** [draft mode only: what was changed]
```

Use `C` for citation and bibliography items, `N` for narrative and numbers items, `E` for expansion items (with `--expand`), `PW` for document-wide audit items. **Every secondary citation flagged by an agent gets an entry.** Every finding gets a full entry, not just a table row. Update the summary counts at the top of the log.

### Step 7 — Corrections

- **Default mode**: make no edits. Present the summary to the user and work through the items with `/verify-section` (one at a time, with approval) and `/expand-section`.
- **Draft mode**: apply clear errors, wrong locators, misattributions and missing caveats directly, each with a pinpoint locator and self-verified against the source exactly as in `/verify-section` Phase 2 (no "plausibly true" content; confirm the edit landed; re-read the paragraph afterwards). Mark them Applied with the change described. Bring only genuine decisions to the user (base-case or modelling choices, scope, conflicting sources). Do not polish prose or apply length cuts; list them for the user.

### Step 8 — Re-verify and finish

1. **Re-verify the changed passages** with fresh agents under the same brief (only the changed lines and their sources), plus the numbers agent if any computed result changed.
2. **Build** the document (`pdflatex main; biber main.bcf; pdflatex main; pdflatex main` in its folder) and check the log for undefined references or citations and overfull boxes.
3. **Re-run** the analysis check scripts if inputs or results changed.
4. **Report to the user**: counts by category and severity, corrections applied, open decisions, items needing sources not held, partial reads, and the commit commands (named paths only, never `sources/`).

---

## Hard constraints

- One agent per source (or per part of a long source); no grouping without the user's approval for the run.
- Every source read in full; books chapter-only only with per-book approval.
- Agents never edit files other than their own report; agents never read earlier findings.
- Every number and quotation checked against the OCR text; PDF images for figures, tables and damaged text.
- Citations not available locally are flagged, never verified from memory. Web results are leads only, never content.
- Every non-OK finding grep-confirmed by the orchestrator before it is applied or logged.
- `sources/corrections.md` is appended to, never overwritten; it is the single log of outstanding work.
- No personal data from sources is reproduced anywhere.
- Never commit or push; give the user explicit commands staging named paths.
