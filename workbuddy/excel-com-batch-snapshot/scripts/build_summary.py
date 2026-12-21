"""从批量快照中提取指定区域，生成一张汇总表。

用法:
  python -X utf8 build_summary.py config.json

config.json 示例:
{
  "outdir": "C:/Users/hd/Desktop/work",
  "first": 4,
  "last": 30,
  "sheet": "执行标选择页",
  "output": "执行标选择页汇总.xlsx",
  "title": "执行标选择页汇总（4.xlsx–30.xlsx）",
  "header_row": 36,
  "header_cols": [8, 22],
  "header_label": "筛孔尺寸(mm)",
  "range_rows": {"下限": 37, "波浪": 38, "上限": 39},
  "range_label": "标准级配范围(%)",
  "data_row": 40,
  "data_label": "实际通过百分率(%)",
  "extra_fields": [
    {"label": "符合粒级", "cell": "H41"},
    {"label": "公称最大粒级(mm)", "cell": "S41"}
  ],
  "use_range_as_separate_row": true
}
"""
import sys, json, os

import pythoncom
import win32com.client as win32


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def main():
    cfg = json.load(open(sys.argv[1], encoding="utf-8"))
    outdir, first, last = cfg["outdir"], int(cfg["first"]), int(cfg["last"])
    sheet = cfg["sheet"]
    c1, c2 = cfg["header_cols"]
    rows = cfg["range_rows"]
    extra = cfg.get("extra_fields", [])

    pythoncom.CoInitialize()
    app = win32.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    app.AskToUpdateLinks = False
    app.EnableEvents = False
    records = []
    try:
        for n in range(first, last + 1):
            p = os.path.join(outdir, "%d.xlsx" % n)
            wb = app.Workbooks.Open(p, UpdateLinks=0, ReadOnly=True)
            ws = wb.Worksheets(sheet)
            rv = lambda r: [ws.Cells(r, c).Value for c in range(c1, c2 + 1)]
            sizes = rv(cfg["header_row"])
            lo, mid, hi = rv(rows["下限"]), rv(rows["波浪"]), rv(rows["上限"])
            actual = rv(cfg["data_row"])
            extras = [ws.Range(f["cell"]).Value for f in extra]
            wb.Close(SaveChanges=False)
            ranges = []
            for a, b, c in zip(lo, mid, hi):
                a, b, c = fmt(a), fmt(b), fmt(c)
                ranges.append(a + "～" + c if a and c else (a or b or c))
            records.append((n, sizes, ranges, actual, extras))

        wb = app.Workbooks.Add()
        ws = wb.Worksheets(1)
        ws.Name = "汇总"
        # 标题
        ws.Range("A1").Value = cfg.get("title", "汇总")
        ws.Range("A1").Font.Bold = True
        ws.Range("A1").Font.Size = 13
        # 表头
        hdr = 2
        ws.Cells(hdr, 1).Value = "文件名"
        ws.Cells(hdr, 2).Value = cfg.get("header_label", "")
        for i, s in enumerate(records[0][1]):
            ws.Cells(hdr, 3 + i).Value = fmt(s)
        for k, f in enumerate(extra):
            ws.Cells(hdr, 3 + len(records[0][1]) + k).Value = f["label"]
        # 固定信息行（标准级配范围）
        if cfg.get("use_range_as_separate_row", True):
            rr = hdr + 1
            ws.Cells(rr, 1).Value = cfg.get("range_label", "")
            for i, r in enumerate(records[0][2]):
                ws.Cells(rr, 3 + i).Value = r
            data_start = rr + 1
        else:
            data_start = hdr + 1
        # 数据行
        for k, (n, sizes, ranges, actual, extras) in enumerate(records):
            r = data_start + k
            ws.Cells(r, 1).Value = "%d.xlsx" % n
            for i, v in enumerate(actual):
                ws.Cells(r, 3 + i).Value = v
            for j, v in enumerate(extras):
                ws.Cells(r, 3 + len(actual) + j).Value = v

        # 格式
        last_col = 3 + len(records[0][1]) + len(extra) - 1
        last_row = data_start + len(records) - 1
        col_letter = ws.Columns(last_col).Address.split(":")[0].replace("$", "")
        ws.Range("A2:%s%d" % (col_letter, data_start)).Font.Bold = True
        ws.Columns("A").ColumnWidth = 12
        ws.Columns(3).ColumnWidth = 9
        ws.Range("B%d:B%d" % (data_start, last_row)).NumberFormat = "0.0"
        try:
            ws.Range("A2:%s%d" % (col_letter, last_row)).AutoFilter()
        except Exception:
            pass
        out = os.path.join(outdir, cfg["output"])
        if os.path.exists(out):
            os.remove(out)
        wb.SaveAs(out, FileFormat=51)
        wb.Close(SaveChanges=False)
        print("saved:", out, os.path.getsize(out), flush=True)
    finally:
        app.Quit()
        pythoncom.CoUninitialize()


if __name__ == "__main__":
    main()
