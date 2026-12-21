# Field map — 粗集料报告 batch (reference implementation)

This is the concrete layout from the task that produced this skill. Treat it as an example: on a new task, survey the actual files rather than assuming these addresses.

## Master workbook

File used: `C:\Users\hd\Desktop\26编号未筛分碎石24年1-28、25年1-302.xlsx`
19 sheets, in order:

1. `粗集料物理试验台帐`
2. `粗集料化学试验台帐`
3. `粗集料报告` (sheet id `000007`) — the report sheet to edit
4. `粗集料筛分（水）`
5. `JL05针片状`
6. `压碎值`
7. `JL09密度(15-20网蓝) (2)`
8. `含水率`
9. `JL02粗集料含泥量及泥块含量`
10. `记录1`
11. `记录2`
12. `记录3`
13. `实测记录2`
14. `实测记录1`
15. `实测记录3`
16. `实测物理性能`
17. `Sheet1`
18. `Sheet2`
19. `Sheet3`

### Report sheet `粗集料报告` key cells

| Cell | Content | Treatment |
|---|---|---|
| `K5` | label `报告编号` | unchanged |
| `N5` | report number, e.g. `HD02262400007` | set to the matching ID |
| `N6` | `=VLOOKUP($N$5,粗集料物理试验台帐!$A$3:$AF$9982,2,FALSE)` → 委托编号 | formula preserved; recalculates |
| `N7` | same with column 3 → 样品编号 | formula preserved; recalculates |
| `B34` | label `实际通过百分率%` | unchanged |
| `E34`, `F34` | `～`, `～` placeholders | unchanged |
| `G34` | `100` placeholder | unchanged |
| `H34:S34` | 12 numeric percentage values | **replace** with reference `K40:V40` |
| `A36`, `K36` | VLOOKUP formulas keyed on `$N$5` (检验依据 / 检测结论) | preserved; may show `#N/A` for IDs absent from ledger |

Note: the 12 values are stored as **text strings** (e.g. `"93.4"`), not numbers, with number format `0.0_ `. Write them as text to keep trailing zeros.

### Numbering

- `粗集料物理试验台帐!A3:A30` = `HD02262400001` … `HD02262400028` (2024 batch).
- `A31:A60` = `HD02262500001` … `HD02262500030` (2025 batch).
- No `HD02262400029` or `HD02262400030` exists in the 2024 ledger.
- Output filename pattern: `HD022624000NN.xlsx` where NN is the zero-padded 2-digit file number.

## Reference workbooks

Folder: `C:\Users\hd\Desktop\work\` — files `1.xlsx` … `30.xlsx` plus `执行标选择页汇总.xlsx`.

Each numbered workbook:

- Sheet name: **`执行标选择页`** (no 准) — the user called it `执行标准选择页`; locate by label instead.
- `D40` = label `实际通过百分率(%)`.
- `H40` = `～`, `I40` = `～`, `J40` = `100` — placeholders.
- `K40:V40` = the 12 values to copy, mapped in order:

| Reference | Target |
|---|---|
| K40 | H34 |
| L40 | I34 |
| M40 | J34 |
| N40 | K34 |
| O40 | L34 |
| P40 | M34 |
| Q40 | N34 |
| R40 | O34 |
| S40 | P34 |
| T40 | Q34 |
| U40 | R34 |
| V40 | S34 |

- A second, empty occurrence of the label exists at `AR48` with `AR49:AS49` = `～,～` — ignore it.

`执行标选择页汇总.xlsx`:

- One sheet `汇总`, title `执行标选择页汇总（4.xlsx–30.xlsx）`.
- Row 2 sieve sizes, row 3 standard ranges, rows 4–30 one file per row.
- `9.xlsx` data at `汇总!B9:P9` = `～, ～, 100, 96.2, 78.6, 66.1, 61.8, 50, 30.3, 26.5, 14.2, 10.8, 9.2, 5.2, 2.8` — the set the user screenshotted and attributed to `7.xlsx`.

## Observed per-file values (K40:V40)

| N | K40 | L40 | M40 | N40 | O40 | P40 | Q40 | R40 | S40 | T40 | U40 | V40 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 94.8 | 80.2 | 72.2 | 67.4 | 47.4 | 28.0 | 24.3 | 16.6 | 10.6 | 7.4 | 6.6 | 4.8 |
| 2 | 97.4 | 76.3 | 69.1 | 59.8 | 49.1 | 34.4 | 24.2 | 14.9 | 10.2 | 10.0 | 7.1 | 4.8 |
| 3 | 93.2 | 73.8 | 67.4 | 58.8 | 50.8 | 37.6 | 22.8 | 14.8 | 10.7 | 8.6 | 6.8 | 4.2 |
| 4 | 94.2 | 77.8 | 71.6 | 67.8 | 55.2 | 39.4 | 20.9 | 15.8 | 10.6 | 8.4 | 6.2 | 3.8 |
| 5 | 92.4 | 79.8 | 69.6 | 67.6 | 51.2 | 40.0 | 19.6 | 15.4 | 10.7 | 9.7 | 7.4 | 3.6 |
| 6 | 97.0 | 75.9 | 68.2 | 66.2 | 46.6 | 32.2 | 24.8 | 15.1 | 9.4 | 7.8 | 5.7 | 3.0 |
| 7 | 93.4 | 82.8 | 72.2 | 64.7 | 54.8 | 29.9 | 22.9 | 18.0 | 12.8 | 7.6 | 5.4 | 3.4 |
| 8 | 93.8 | 77.7 | 75.2 | 60.3 | 52.4 | 35.1 | 26.8 | 13.1 | 11.8 | 7.6 | 6.3 | 3.2 |
| 9 | 96.2 | 78.6 | 66.1 | 61.8 | 50.0 | 30.3 | 26.5 | 14.2 | 10.8 | 9.2 | 5.2 | 2.8 |
| 10 | 94.2 | 78.4 | 70.9 | 64.0 | 51.2 | 36.8 | 23.2 | 13.8 | 11.5 | 9.0 | 6.2 | 4.5 |
| 11 | 95.8 | 75.1 | 72.0 | 62.8 | 48.6 | 36.1 | 21.4 | 16.6 | 11.6 | 8.7 | 6.2 | 4.3 |
| 12 | 93.3 | 73.7 | 70.4 | 59.1 | 51.6 | 40.0 | 24.6 | 15.4 | 11.4 | 10.8 | 5.2 | 3.8 |
| 13 | 94.2 | 76.8 | 75.6 | 61.2 | 48.2 | 33.0 | 22.4 | 16.5 | 10.4 | 7.2 | 6.7 | 4.3 |
| 14 | 93.8 | 76.6 | 71.4 | 61.0 | 54.9 | 37.0 | 24.4 | 16.7 | 11.1 | 8.0 | 6.4 | 3.1 |
| 15 | 94.4 | 77.1 | 70.3 | 68.3 | 51.6 | 41.2 | 21.8 | 18.0 | 11.8 | 9.0 | 5.8 | 3.8 |
| 16 | 94.4 | 76.4 | 67.9 | 58.4 | 53.1 | 35.8 | 26.4 | 15.2 | 11.6 | 7.4 | 6.2 | 3.6 |
| 17 | 94.4 | 81.1 | 70.2 | 65.4 | 55.1 | 38.4 | 20.6 | 18.4 | 10.8 | 8.1 | 5.1 | 3.8 |
| 18 | 95.8 | 78.4 | 71.1 | 64.0 | 52.9 | 39.3 | 20.4 | 17.2 | 11.1 | 9.0 | 6.4 | 2.7 |
| 19 | 93.8 | 76.1 | 71.9 | 67.6 | 50.8 | 28.6 | 25.3 | 16.4 | 11.3 | 8.4 | 5.7 | 3.4 |
| 20 | 92.8 | 78.0 | 71.8 | 61.7 | 54.2 | 40.8 | 21.5 | 14.9 | 10.2 | 9.7 | 7.6 | 2.8 |
| 21 | 93.3 | 79.8 | 74.6 | 57.1 | 53.4 | 31.8 | 21.8 | 19.4 | 12.2 | 10.2 | 6.2 | 4.0 |
| 22 | 94.1 | 82.0 | 70.9 | 64.5 | 45.2 | 37.0 | 23.3 | 15.6 | 10.4 | 8.1 | 5.8 | 3.2 |
| 23 | 94.4 | 77.4 | 71.8 | 62.6 | 51.6 | 34.1 | 21.0 | 16.3 | 11.5 | 9.1 | 6.6 | 3.4 |
| 24 | 96.0 | 78.2 | 72.8 | 61.5 | 52.7 | 29.2 | 22.3 | 18.8 | 11.4 | 8.8 | 5.4 | 2.2 |
| 25 | 95.6 | 77.6 | 70.8 | 62.4 | 52.0 | 39.8 | 23.9 | 16.5 | 11.1 | 9.5 | 7.8 | 3.9 |
| 26 | 97.8 | 74.8 | 68.8 | 61.0 | 57.6 | 35.2 | 21.1 | 17.2 | 10.4 | 8.0 | 5.8 | 3.4 |
| 27 | 93.9 | 76.9 | 68.8 | 62.9 | 53.2 | 39.1 | 22.4 | 18.6 | 11.5 | 8.0 | 6.6 | 2.5 |
| 28 | 93.0 | 80.5 | 67.8 | 67.1 | 53.7 | 34.2 | 26.7 | 16.6 | 10.4 | 8.4 | 8.1 | 2.2 |
| 29 | 96.8 | 78.3 | 70.3 | 61.2 | 52.4 | 38.9 | 25.1 | 18.0 | 12.8 | 9.3 | 7.5 | 3.4 |
| 30 | 97.5 | 77.8 | 66.2 | 58.8 | 53.4 | 36.1 | 22.0 | 17.4 | 10.0 | 7.8 | 5.4 | 3.6 |

These values are provided for cross-checking this specific dataset only. On any other task, read the reference files rather than relying on this table.
