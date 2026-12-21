"""独立复核批量生成的快照文件。

用法:
  python -X utf8 verify_snapshots.py config.json

检查：错误值 0、负值 0、残留公式 0、指定红区红色单元格 0、快照 MD5 唯一。
"""
import sys, json, os, hashlib

import pythoncom
import win32com.client as win32

XL_FORMULAS = -4123
RED_BGR = 255


def is_err(x):
    return isinstance(x, int) and x < -2_000_000_000


def scan(ws, want_neg=True):
    v = ws.UsedRange.Value
    err, negs = 0, 0
    for row in v:
        for x in row:
            if is_err(x):
                err += 1
            elif want_neg and isinstance(x, (int, float)) and x < 0:
                negs += 1
    return err, negs


def fcount(ws):
    try:
        return ws.UsedRange.SpecialCells(XL_FORMULAS).Count
    except Exception:
        return 0


def digest(ws):
    v = ws.UsedRange.Value
    g = [[("" if x is None else str(x)) for x in row] for row in v]
    return hashlib.md5("\x1f".join("\x1e".join(row) for row in g).encode("utf-8")).hexdigest()


def main():
    cfg = json.load(open(sys.argv[1], encoding="utf-8"))
    outdir = cfg["outdir"]
    sheets = cfg["freeze_sheets"]
    first, last = int(cfg["first"]), int(cfg["last"])
    red_check = cfg.get("red_check", {})  # {"sheet": "...", "row_start": 15, "row_end": 35, "col_start": 1, "col_end": 12}
    hashes, problems = {}, []

    pythoncom.CoInitialize()
    app = win32.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    app.AskToUpdateLinks = False
    app.EnableEvents = False
    try:
        for n in range(first, last + 1):
            p = os.path.join(outdir, "%d.xlsx" % n)
            if not os.path.exists(p):
                problems.append((n, "MISSING"))
                continue
            wb = app.Workbooks.Open(p, UpdateLinks=0, ReadOnly=True)
            line = ["%d.xlsx" % n]
            for name in sheets:
                ws = wb.Worksheets(name)
                e, nb = scan(ws)
                f = fcount(ws)
                line.append("%s:err=%d,neg=%d,f=%d" % (name, e, nb, f))
                if e or nb or f:
                    problems.append((n, name, e, nb, f))
            h = digest(wb.Worksheets(sheets[0]))
            hashes.setdefault(h, []).append(n)
            line.append("hash=" + h[:10])
            if red_check:
                ws = wb.Worksheets(red_check["sheet"])
                ur = ws.UsedRange
                reds = []
                for r in range(red_check["row_start"], min(red_check["row_end"], ur.Rows.Count) + 1):
                    for c in range(red_check["col_start"], min(red_check["col_end"], ur.Columns.Count) + 1):
                        cell = ur.Cells(r, c)
                        try:
                            if int(cell.DisplayFormat.Interior.Color) == RED_BGR:
                                reds.append(cell.Address)
                        except Exception:
                            pass
                line.append("red=%d" % len(reds))
                if reds:
                    problems.append((n, "red", reds[:10]))
            wb.Close(SaveChanges=False)
            print(" ".join(line), flush=True)
    finally:
        app.Quit()
        pythoncom.CoUninitialize()

    print("\nSUMMARY checked=%d unique=%d problems=%d" %
          (last - first + 1, len(hashes), len(problems)), flush=True)
    print("duplicates:", [v for v in hashes.values() if len(v) > 1], flush=True)
    for p in problems:
        print("PROBLEM:", p, flush=True)


if __name__ == "__main__":
    main()
