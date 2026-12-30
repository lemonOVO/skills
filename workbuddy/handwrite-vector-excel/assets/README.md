# 随附软件与字体

| 文件 | 说明 |
|---|---|
| `HandyWriteExcel.exe` | 主程序（v1.7-v4-black-merged，33,510,391 B，md5 `90d5d785fa73e1a69b54cdf31f579ba1`）。表格内框选数值格后双击运行，点「开始注入」。 |
| `software/handwriter.exe` | 原版 HandyWrite Pro v10.0（75,756,544 B），「模式二：矢量图片重绘」同源参考程序，非 Excel 分支所必需。 |
| `fonts/C9-Regular.ttf` ~ `C16-Regular.ttf` | 默认标定字体库（8 款本人手写体，`setup_env.py --fonts all` 默认选中）。 |
| `fonts/MyHand-Regular-v2.ttf` | 备用单字体（`--fonts myhand` 时使用）。 |
| `app.ico` | GUI 图标。 |
| `handwriting_source/` | 生成个人手写体的原始扫描件与去表格线掩码。 |

新环境部署：把 `fonts/*.ttf` 复制到字体目录（默认 `D:/front/new`，或由 `%APPDATA%\TPS_Pro_v10\config.ini` 的 `font_dirs` 指定），再运行 `python scripts/setup_env.py` 写配置；把 `HandyWriteExcel.exe` 复制到 `D:/front/HandyWriteExcel.exe`（或直接使用本目录副本）。
