# Lessons learned — batch report generation

Detailed notes distilled from a real 1–30 batch run. Read this before delegating edits.

## Tool chain actually used

| Step | Tool / skill | Why |
|---|---|---|
| Decide local sheet path | `Skill: workbuddy-office-routing` | Mandatory gate for local Office content work; routes sheet files to `workbuddy-sheetagent` |
| Own the sheet task | `Skill: workbuddy-sheetagent` | Selects the execution path; forbids direct openpyxl/pandas reading |
| Read / survey / edit / verify | `Agent(subagent_type="sheet-agent")` | Only executor allowed to read/write workbook content via the sheet MCP tools |
| Make save-as copies | `Bash` with `cp` | Filesystem copy preserves all sheets, charts, dropdowns, formatting |
| Confirm ambiguous rules | `AskUserQuestion` | Report-number policy and out-of-range IDs were genuinely ambiguous |
| Present result | `present_files` with all output paths | Deliverable is a set of local workbooks |

`sheet-agent` subagents have access to the `mcp__sheetagent__*` tools (`resolve_workbook`, `get_cell_ranges`, `set_cell_range`, `search_data`, `run_command`, `calculate_formula`, `fill_formula`). The main agent must not call those tools directly.

## Pitfalls, in the order they appeared

### 1. The user's file-to-value mapping can be wrong
The user said the screenshot values came from `7.xlsx`. They actually came from `9.xlsx`, and all 30 files had different values. Always survey every reference file first and report a per-file table. Do not apply one quoted set to all outputs.

### 2. Sheet names get mistyped
User said `执行标准选择页`; the real name was `执行标选择页`. Locate sheets by their label cell (`实际通过百分率(%)`), not by a remembered name.

### 3. Literal paths only in subagent prompts
A prompt containing `C:\...\work\N.xlsx` as a "pattern" caused the subagent to look for a file literally named `N.xlsx`. Write every absolute path and every ID string explicitly, one line per pair.

### 4. Placeholders are part of the data row
The row begins with `～, ～, 100`. These are not values to copy or overwrite — they stay in the target. Only the 12 numeric cells change.

### 5. Text vs number type
Source values are text strings. Writing them as numbers loses trailing zeros (`50.0` → `50`, `10.0` → `10`) and changes the cell type. Instruct the editor to match the source type and preserve number formats.

### 6. Linked formulas must not be overwritten
The report-number cell drives VLOOKUPs for 委托编号, 样品编号, 检验依据, 检测结论. Set only the number cell; leave formulas intact and let them recalculate. If the ID is absent from the ledger, those cells show `#N/A` — expected, not a defect. Report it and offer an alternative valid ID.

### 7. Out-of-range IDs need a user decision
The 2024 ledger covered only 01–28. Before processing 29/30, ask whether to use `HD02262400029/30` (will yield `#N/A`) or 2025-batch IDs, or to defer. Do not decide silently.

### 8. Independent verification is not optional
An editor reported `54.8` written to a cell; reading the actual file showed `53.4` — the report was wrong, the file was fine. In another file a real error (`38.4` instead of `31.8`) was caught only by a fresh checker comparing every target cell to its reference. Always delegate the final check to a different subagent and read the real cells.

### 9. Smaller output files are normal
Outputs came out ~17% smaller than the master after re-save. This is ZIP recompression and cached-value cleanup. Verify by sheet count, sheet order, used ranges, and spot-checked cells — not by byte size.

### 10. Paralleling edits works
Splitting 28 files into four batches of seven `sheet-agent` calls in parallel completed cleanly. Keep batches explicit and self-contained; each subagent should not depend on another's state.

### 11. Fix only the bad cell
When the checker finds one wrong cell, delegate a single-cell correction, then re-run the full cross-check. Do not regenerate the whole batch.

## Verification checklist

For each output N:

- [ ] Target numeric cells equal reference cells in exact order (cell-by-cell).
- [ ] Report-number cell equals the expected ID.
- [ ] Placeholder cells unchanged.
- [ ] Key formulas still formulas and reference the report-number cell.
- [ ] Sheet count and order match the master.
- [ ] File opens without error.
- [ ] Master workbook unchanged (size and timestamp).
- [ ] Output count matches the number of processed files.

## Delegation prompt template

Replace bracketed parts with explicit values; write every pair literally.

```text
Edit [N] existing workbook copies. Do NOT create new files. Do NOT use openpyxl/pandas.

Pairs (reference → target; report-number cell value):
1. [absolute ref path] → [absolute target path]; [N5] = [ID]
2. ...

For each pair:
- Read reference sheet [sheet], cells [source range].
- Write those values in order to target sheet [sheet], cells [target range].
- Leave [placeholder cells] untouched.
- Set [report-number cell] to the listed ID. Do NOT overwrite linked VLOOKUP formulas.
- Write values as text strings matching original cell type. Preserve formatting and other sheets.
- Re-read after writing and confirm exact match.

Report a compact table with values written, ID confirmation, and read-back result. Flag errors.
```
