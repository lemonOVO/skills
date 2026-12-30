# 随附软件与字体

| 文件 | 说明 |
|---|---|
| `HandyWriteExcel.exe` | 主程序（v1.7-v4-black-merged，33,510,391 B，md5 `90d5d785fa73e1a69b54cdf31f579ba1`）。表格内框选数值格后双击运行，点「开始注入」。 |
| `software/handwriter.exe` | 原版 HandyWrite Pro v10.0（75,756,544 B），「模式二：矢量图片重绘」同源参考程序，非 Excel 分支所必需。 |
| `fonts/C9-Regular.ttf` ~ `C16-Regular.ttf` | 默认标定字体库（8 款本人手写体，`setup_env.py --fonts all` 默认选中）。 |
| `fonts/MyHand-Regular-v2.ttf` | 备用单字体（`--fonts myhand` 时使用）。 |
| `fonts/MyHand-Regular-v3.ttf`、`MyHand-Regular-v3-no17.ttf` | 个人手写体 v3 备用版本（默认不参与混用；v3 的 1/7 偏细）。 |
| `fonts/legacy/MyHand-Regular.ttf.old` | 早期细体备份（由 `--fonts myhand --move-old-fonts` 移出）。 |
| `fonts/downloaded/*.ttf` | HandyWrite Pro 自带下载的 3 款也字工厂字体（约 21MB，非默认字体库）。 |
| `app.ico` | GUI 图标。 |
| `handwriting_source/` | 生成个人手写体的原始扫描件与去表格线掩码。 |

## 个人设置快照（`../config/`）

来自本机 `%APPDATA%\TPS_Pro_v10\` 的原始配置快照：

| 文件 | 说明 |
|---|---|
| `config/handywrite_excel.json` | 本 skill v4 最终标定参数 + C9~C16 八款字体勾选（`settings_v: 4`）。 |
| `config/default.tps` | HandyWrite Pro v10.0 当前配置（含 `base_v/space_v/size_v/scale_v/dark_v` 等原版参数与 C9~C16 字体列表）。 |
| `config/config.ini` | Qt `font_dirs` 配置，指向 `D:/front/new`。 |
| `config/default.tps.bak_before_myhand`、`default.tps.bak_before_skill` | 历史备份。 |

新环境部署：把 `fonts/*.ttf`（及需要的 `downloaded/`）复制到字体目录（默认 `D:/front/new`，或由 `%APPDATA%\TPS_Pro_v10\config.ini` 的 `font_dirs` 指定），`config/` 下文件复制到 `%APPDATA%\TPS_Pro_v10\`（或运行 `python ../scripts/setup_env.py` 重新生成 v4 配置）；把 `HandyWriteExcel.exe` 复制到 `D:/front/HandyWriteExcel.exe`（或直接使用本目录副本）。
