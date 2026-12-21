---
name: batch-excel-report-generator
description: "Batch-generate numbered Excel test reports from one master template plus a set of per-number reference workbooks. Use when a user asks to fill a report sheet (e.g. 粗集料报告) with values from matching files 1.xlsx–30.xlsx, save one output per report number, and set each output's report-number cell. Covers save-as-then-edit, reference-data surveying, placeholder/formula preservation, and mandatory cross-verification."
agent_created: true
---

# Batch Excel Report Generator

## Overview

Generate a batch of numbered report workbooks from a single master workbook. Each output copies the master (all sheets, formulas, dropdowns, formatting intact), then pulls one row of values from a reference workbook whose number matches the report number, and updates the report-number cell so linked VLOOKUP fields resolve.

This skill is **not** a general Excel editor. For generic read/create/edit tasks, use the spreadsheet routing skill (`workbuddy-office-routing` → `workbuddy-sheetagent`) or the installed `excel-generation-editing-tool` skill. Invoke this skill only for the "one master + N numbered references → N numbered outputs" pattern.

## When to use

- User supplies a master workbook with a report sheet and a folder of numbered reference workbooks (`1.xlsx`, `2.xlsx`, ...).
- User says to fill a specific row of the report sheet with values from the correspondingly numbered reference file, then save each result under a report-number filename.
- Typical phrasing: "按对应编号的 xlsx 里的数据填写，处理 1.xlsx–30.xlsx" / "把 X 号报告补上".

## Non-negotiable constraints

1. **Route spreadsheet content work through the spreadsheet skill.** Load `workbuddy-office-routing` first, then `workbuddy-sheetagent`, and delegate edits to `sheet-agent` subagents. Do **not** use openpyxl/pandas/Bash to read or write workbook content — those lose formulas, dropdowns, charts, and cached values.
2. **Use `cp` / `Copy-Item` to make copies**, never a library save-as. The master workbook must remain byte-identical and unmodified.
3. **Preserve placeholders and formulas.** Only the designated numeric cells and the report-number cell may change. Labels like `～` and `100`, all VLOOKUP formulas, other sheets, merged cells, and number formats stay untouched.
4. **Write values as text strings** when the source cells are text (common in these templates) so trailing zeros such as `50.0`, `10.0`, `0.0` are preserved exactly.
5. **Verify with an independent check.** Never report success based on an editing agent's self-report alone. Re-read actual cells in every output and compare against the reference.

## Workflow

### Step 1 — Load routing skills

Call `Skill` for `workbuddy-office-routing`, then `Skill` for `workbuddy-sheetagent`. Follow their channel rules (local file → `sheet-agent` subagent).

### Step 2 — Survey the reference data before editing

Do not assume the user's description of file/sheet/cell locations is correct. Delegate a **read-only** survey to a `sheet-agent`:

- For every numbered reference file, locate the exact sheet (search for the label, not a remembered name) and the exact row/cells holding the target values.
- Report the actual values per file and flag any file whose data differs from what the user quoted or screenshotted.
- Check for an existing summary workbook that may already aggregate the reference data.
- In the master workbook, locate the report-number cell and the numbering pattern in its ledger sheet; report which numbers actually exist.

**Lesson from practice:** a screenshot the user attributed to `7.xlsx` actually came from `9.xlsx`; every numbered file had different values. Surveying first prevented writing one wrong value to all outputs. Sheet names may be mis-typed by the user (e.g. `执行标选择页` not `执行标准选择页`) — always search by label.

### Step 3 — Confirm ambiguous rules with the user

Use `AskUserQuestion` when any of these are unclear:

- Should each output's report-number cell be changed to its own matching ID, or kept as the master's value?
- What ID should out-of-range numbers use (e.g. files 29/30 when the ledger only reaches 28)?
- Should all numbered files be processed, or a subset?

Do not guess. Record the confirmed rule before making copies.

### Step 4 — Make the copies

Use `scripts/copy_templates.sh <source> <target_dir> <id_prefix> <start> <end>` (from this skill) to copy the master into one output per number. Verify the count and that the source file timestamp/size is unchanged.

### Step 5 — Delegate edits in parallel batches

Split the files into batches of roughly 7 and delegate each to a `sheet-agent` subagent.

**Critical:** write out every path literally. A placeholder like `N.xlsx` in the prompt was interpreted as a literal filename by the subagent and wasted a round trip. Always give explicit absolute paths and explicit ID strings.

Each batch prompt must specify:
- Reference path → target path pairs, plus the exact N5 value for each.
- Source cells (e.g. `执行标选择页!K40:V40`) and target cells (e.g. `粗集料报告!H34:S34`) in matching order.
- Which placeholder cells to leave alone.
- "Do not overwrite linked VLOOKUP formulas; let them recalculate."
- "Write as text strings matching original cell type."
- "Re-read after writing and confirm exact match."

See `references/field-map.md` for the concrete mapping used in the original task and `references/lessons.md` for the full list of pitfalls.

### Step 6 — Mandatory independent cross-verification

Delegate a **fresh** `sheet-agent` (not one of the editors) to compare every target's numeric cells against its reference, cell by cell, and check:

- All N numeric values match in order.
- Report-number cell matches the expected ID.
- Placeholders, key formulas, and the sheet list are intact.
- All outputs open without error.

If a mismatch is found, fix only that cell and re-run the full check. **Trust the file, not the agent's report:** in practice one editor's summary claimed a wrong value was written, but reading the actual file showed it was correct — while a separate real error (one cell holding `38.4` instead of `31.8`) was only caught by this independent pass.

### Step 7 — Deliver and record

Call `present_files` with every generated path. Append a concise note to the workspace daily log (`<workspace>/.workbuddy/memory/YYYY-MM-DD.md`) recording the rule, the range processed, the source/target paths, and any corrections made.

## Notes on observed behavior

- Saved output files are often ~15–20% smaller than the master after a re-save. This is normal ZIP recompression / cached-value cleanup, not data loss. Confirm integrity by comparing sheet count, sheet order, used ranges, and key cells — not by byte size.
- Changing the report-number cell can make downstream VLOOKUP fields show `#N/A` when the ID has no ledger row. The formulas are intact; this is expected. Report it to the user and offer an alternative valid ID rather than silently changing the number.
- When the host marks one output as the active local document, prefer it when the user says "this file" without naming another.

## Resources

- `scripts/copy_templates.sh` — filesystem-only copy loop for the master → numbered outputs step.
- `references/field-map.md` — concrete sheet/cell layout from the original task (master and reference workbooks).
- `references/lessons.md` — detailed pitfalls, tool chain, and verification protocol.
