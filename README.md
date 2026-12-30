# skills

自研的 Agent Skills 集合（Windows / WorkBuddy 环境）。

## 列表

| Skill | 说明 |
|-------|------|
| [`apk-adfree-mod`](workbuddy/apk-adfree-mod/) | Android APK 去广告 / 会员解锁 / 改包 / 脱壳 / 重签名 / 真机冒烟。核心方法论：先找收敛点，再打 smali 补丁。 |
| [`batch-excel-report-generator`](workbuddy/batch-excel-report-generator/) | 一份主模板 + N 份编号参考工作簿 → 批量生成编号 Excel 检测报告，保留公式/下拉/格式并交叉校验。 |
| [`excel-com-batch-snapshot`](workbuddy/excel-com-batch-snapshot/) | 用 COM 驱动本机 WPS/Excel 重算易失公式（RAND 等），把模板冻结为纯数值并批量另存为多份编号文件。 |
| [`handwrite-vector-excel`](workbuddy/handwrite-vector-excel/) | 把 WPS/Excel 选区单元格矢量重绘成个人手写体透明 PNG（纯黑、单行不出格、多字体混用）；含打包 GUI 程序 `HandyWriteExcel.exe`、原版 HandyWrite Pro `handwriter.exe`、全套个人字体库与 v4 最终标定配置快照。 |

所有 skill 位于 [`workbuddy/`](workbuddy/) 目录下，每个 skill 遵循标准结构：`SKILL.md` + `references/` + `scripts/`。

## 用法

将需要的 skill 目录复制到 `~/.workbuddy/skills/` 下即可。
