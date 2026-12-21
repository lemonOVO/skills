"""诊断 Excel/WPS 模板：sheet 列表、公式数、易失函数、错误/负值、标红单元格。

用法:
  python -X utf8 probe_template.py <template.xlsx> [--refresh-rounds 6]
输出 JSON 摘要，帮助决定需要用哪些 sheet、是否存在系统性错误。
"""
import sys, json, argparse, collections

import pythoncom
import win32com.client as win32

XL_FORMULAS = -4123
VOLATILE = ("RAND(", "RANDBETWEEN(", "NOW(", "TODAY(", "OFFSET(", "INDIRECT(")
RED_BGR = 255  # DisplayFormat.Interior.Color == 255 -> 纯红填充


def is_err(x):
    """COM 把单元格错误读成 -2146826xxx 的整数。"""
    return isinstance(x, int) and x < -2_000_000_000


def scan(ws, want_neg=True):
    v = ws.UsedRange.Value
    errs, negs = [], []
    for i, row in enumerate(v):
        for j, x in enumerate(row):
            if is_err(x):
                errs.append((i + 1, j + 1))
            elif want_neg and isinstance(x, (int, float)) and x < 0:
                negs.append((i + 1, j + 1, x))
    return errs, negs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("template")
    ap.add_argument("--refresh-rounds", type=int, default=6)
    ap.add_argument("--target-sheet", default=None, help="需要重点检查标红的 sheet")
    args = ap.parse_args()

    pythoncom.CoInitialize()
    app = win32.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    app.AskToUpdateLinks = False
    app.EnableEvents = False
    try:
        print("Excel engine:", app.Name, app.Path, "v" + str(app.Version), flush=True)
        wb = app.Workbooks.Open(args.template, UpdateLinks=0)
        app.Calculation = -4105
        sheets = [wb.Worksheets(i).Name for i in range(1, wb.Worksheets.Count + 1)]
        print("Sheets:", json.dumps(sheets, ensure_ascii=False), flush=True)

        for name in sheets:
            ws = wb.Worksheets(name)
            ur = ws.UsedRange
            try:
                fs = ur.SpecialCells(XL_FORMULAS)
                n = fs.Count
                funcs = collections.Counter()
                # 只在公式数量可控时逐格采样；过多时抽样
                cells = list(fs) if n <= 5000 else list(fs)[:5000]
                for c in cells:
                    f = str(c.Formula).upper()
                    for fn in VOLATILE:
                        if fn in f:
                            funcs[fn] += 1
                print("SHEET %r used=%s formulas=%d volatile=%s" %
                      (name, ur.Address, n, dict(funcs)), flush=True)
            except Exception:
                print("SHEET %r used=%s formulas=0" % (name, ur.Address), flush=True)

        target = args.target_sheet or sheets[0]
        ws = wb.Worksheets(target)
        print("\n--- refresh stability on %r ---" % target, flush=True)
        for k in range(1, args.refresh_rounds + 1):
            wb.RefreshAll()
            app.CalculateFullRebuild()
            wb.RefreshAll()
            app.CalculateFullRebuild()
            e, n = scan(ws)
            print("round %d: errors=%d %s | negatives=%d %s" %
                  (k, len(e), e[:8], len(n), n[:6]), flush=True)

        if args.target_sheet:
            ur = ws.UsedRange
            reds = []
            for r in range(1, min(ur.Rows.Count, 80) + 1):
                for c in range(1, min(ur.Columns.Count, 30) + 1):
                    cell = ur.Cells(r, c)
                    try:
                        if int(cell.DisplayFormat.Interior.Color) == RED_BGR:
                            reds.append((cell.Address, str(cell.Text)[:20]))
                    except Exception:
                        pass
            print("red cells:", json.dumps(reds[:30], ensure_ascii=False), flush=True)
        wb.Close(SaveChanges=False)
    finally:
        app.Quit()
        pythoncom.CoUninitialize()


if __name__ == "__main__":
    main()
