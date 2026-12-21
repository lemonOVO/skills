"""批量生成含易失公式模板的"干净数值快照"。

用法:
  python -X utf8 generate_snapshots.py config.json

config.json 示例:
{
  "source": "C:/Users/hd/Desktop/template.xlsx",
  "outdir": "C:/Users/hd/Desktop/work",
  "first": 4,
  "last": 30,
  "freeze_sheets": ["水洗", "执行标选择页"],
  "check_negatives_on": "水洗",
  "extra_retries": 4
}

关键点：先冻结为数值，再清空错误格；顺序不可颠倒。
每份文件保存后重新打开复核；全部快照 MD5 必须唯一。
"""
import sys, json, os, time, hashlib

import pythoncom
import win32com.client as win32

XL_PASTE_VALUES = -4163
XL_FORMULAS = -4123


def is_err(x):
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


def fcount(ws):
    try:
        return ws.UsedRange.SpecialCells(XL_FORMULAS).Count
    except Exception:
        return 0


def freeze(ws, app):
    """把 UsedRange 复制->粘贴为纯数值；失败回退 Value 自赋值。"""
    ur = ws.UsedRange
    try:
        ur.Copy()
        ur.PasteSpecial(Paste=XL_PASTE_VALUES)
        app.CutCopyMode = False
    except Exception:
        ur.Value = ur.Value


def clear_cells(ws, coords):
    ur = ws.UsedRange
    n = 0
    for (r, c) in coords:
        cell = ur.Cells(r, c)
        try:
            cell.Value = ""
            n += 1
        except Exception:
            try:
                cell.ClearContents()
                n += 1
            except Exception:
                pass
    return n


def digest(ws):
    v = ws.UsedRange.Value
    g = [[("" if x is None else str(x)) for x in row] for row in v]
    return hashlib.md5("\x1f".join("\x1e".join(row) for row in g).encode("utf-8")).hexdigest()


def refresh2(app, wb):
    """用户口述的'刷新两次'：RefreshAll + 全量重建，做两遍。"""
    for _ in range(2):
        wb.RefreshAll()
        app.CalculateFullRebuild()


def main():
    cfg = json.load(open(sys.argv[1], encoding="utf-8"))
    source = cfg["source"]
    outdir = cfg["outdir"]
    os.makedirs(outdir, exist_ok=True)
    freeze_sheets = cfg["freeze_sheets"]
    neg_sheet = cfg.get("check_negatives_on", freeze_sheets[0])
    max_retries = cfg.get("extra_retries", 4)
    max_cycles = cfg.get("max_refresh_cycles", 100)

    pythoncom.CoInitialize()
    app = win32.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    app.AskToUpdateLinks = False
    app.EnableEvents = False
    app.ScreenUpdating = False
    seen, results = {}, []
    t0 = time.time()
    try:
        app.Calculation = -4105
        for n in range(int(cfg["first"]), int(cfg["last"]) + 1):
            out = os.path.join(outdir, "%d.xlsx" % n)
            final = None
            for attempt in range(1, max_retries + 1):
                cycles = 0
                wb = None
                try:
                    wb = app.Workbooks.Open(source, UpdateLinks=0)
                    ws_neg = wb.Worksheets(neg_sheet)
                    # 刷新到无负值
                    while cycles < max_cycles:
                        refresh2(app, wb)
                        cycles += 1
                        if not scan(ws_neg)[1]:
                            break
                    if scan(ws_neg)[1]:
                        raise RuntimeError("negatives persist after %d cycles" % cycles)
                    # 先冻结所有目标 sheet
                    for name in freeze_sheets:
                        freeze(wb.Worksheets(name), app)
                    # 再清除各 sheet 的错误格（此时已无公式，不会触发重算）
                    cleared = {}
                    for name in freeze_sheets:
                        s = wb.Worksheets(name)
                        e, _ = scan(s)
                        cleared[name] = clear_cells(s, e)
                        e2, nb = scan(s)
                        if e2 or nb or fcount(s):
                            raise RuntimeError("post-clear issues on %s: err=%d neg=%d f=%d" %
                                               (name, len(e2), len(nb), fcount(s)))
                    h = digest(wb.Worksheets(freeze_sheets[0]))
                    if os.path.exists(out):
                        os.remove(out)
                    wb.SaveAs(out, FileFormat=51)
                    wb.Close(SaveChanges=False)
                    wb = None
                    # 保存后重新打开复核
                    vb = app.Workbooks.Open(out, UpdateLinks=0, ReadOnly=True)
                    problems = []
                    for name in freeze_sheets:
                        s = vb.Worksheets(name)
                        e, nb = scan(s)
                        if e or nb or fcount(s):
                            problems.append((name, len(e), len(nb), fcount(s)))
                    vb.Close(SaveChanges=False)
                    if problems:
                        raise RuntimeError("saved-file check failed: %s" % problems)
                    seen.setdefault(h, []).append(n)
                    final = (n, cycles, cleared, h[:10], "ok", time.time() - t0)
                    break
                except Exception as e:
                    if wb is not None:
                        try:
                            wb.Close(SaveChanges=False)
                        except Exception:
                            pass
                    if os.path.exists(out):
                        try:
                            os.remove(out)
                        except Exception:
                            pass
                    if attempt == max_retries:
                        final = (n, cycles, {}, "", "FAIL:" + str(e)[:100], time.time() - t0)
                    else:
                        print("  retry %d: %s" % (attempt, str(e)[:70]), flush=True)
            results.append(final)
            print("[%02d] %d.xlsx cycles=%s cleared=%s hash=%s %s" %
                  (n - int(cfg["first"]) + 1, final[0], final[1], final[2], final[3], final[4]), flush=True)
    finally:
        app.Quit()
        pythoncom.CoUninitialize()

    ok = [r for r in results if r[4] == "ok"]
    print("\nSUMMARY generated=%d failed=%d unique=%d elapsed=%.1fs" %
          (len(ok), len(results) - len(ok), len(seen), time.time() - t0), flush=True)
    print("duplicates:", [v for v in seen.values() if len(v) > 1], flush=True)
    for r in results:
        if r[4] != "ok":
            print("FAILED:", r, flush=True)


if __name__ == "__main__":
    main()
