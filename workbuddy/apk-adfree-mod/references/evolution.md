# 自进化协议（每次使用后必做）

> 技能不写就丢：同一个坑下次重踩，同一个工具下次重新找。**回写是任务的一部分，不是可选项。**

## 触发时机

每次使用本 skill 的任务结束时——**成功交付、中途失败、用户中止都算**——在给出最终回复之前跑一遍下面的「收尾检查单」。没有新增内容也要在流水里记一行（写「无新增」）。

## 三个回写桶（按内容分流，别全堆主文件）

### 桶 1：踩到的坑 → `references/pitfalls.md`

1. 先看现有条目，别重复：
   ```bash
   grep -n "^## " references/pitfalls.md
   grep -ni "关键词" references/pitfalls.md
   ```
2. 已有同类条目 → **在原条目上加强**（补真实报错、补根因、补修复），不新开编号。
3. 确实新坑 → 文件末尾追加 `## N. 短标题`，**N = 当前最大编号 + 1**（用上面的 grep 确认，不许猜）。
4. 条目格式：
   - `现象`：真实报错原文 / logcat 行 / 屏幕表现
   - `原因`：一句话讲清机制
   - `检查`：定位命令或看哪个文件/方法
   - `修复`：可执行动作（命令 / smali 写法）
   - 可选 `来源`：包名 版本 日期
5. 只有能压成一句通用原则的，才在 `SKILL.md`「铁律」加一条；铁律超 12 条时把相近的合并改写，保持精简。

### 桶 2：新学到的东西 → 对应参考文档

| 内容类型 | 写到哪里 |
|---|---|
| smali 补丁套路、收敛点、新版类结构 | `references/patch-recipes.md`（`## N.` 顺延编号） |
| RN / Expo / Hermes / JS bundle | `references/react-native.md` |
| 加固、脱壳、native loader | `references/unpack.md` |
| 流程、判读标准、时间预算、工具获取 | `references/workflow.md` |
| 新 App 的收敛点命名/广告 SDK 封装规律 | `references/workflow.md`「收敛点命名规律」 |

- 代码片段要能直接抄（带上下文行，别只给伪代码）。
- 细节全部下沉到 references；`SKILL.md` 最多加一行索引或一句铁律。
- 只写**已验证**的结论；未验证的必须显式标「未验证」。

### 桶 3：新调用的工具 → 工具台账 + 可选脚本

- 本次**新用到**的任何外部工具（frida、objection、unidbg、Blutter、ghidra、il2cppdumper、mitmproxy、r2、xxd…），在本文下方「工具台账」加一行：
  `工具 | 用途 | 获取/调用方式 | 本次结论（有效/无效/未验证） | 日期`
- 获取方式可复用的 → 补进 `references/workflow.md`「工具获取」；机器已有的探测逻辑 → 补进 `scripts/toolchain.sh`。
- 验证确实好用、能反复用的 → 沉淀成 `scripts/` 下的脚本，并在 `SKILL.md`「附带资源」登记一行。
- 只在某个 App 上有效的工具技巧，写进对应 reference 正文，不占台账。

### 流水账 → `references/evolution-log.md`（append-only）

在文件末尾追加一小节（模板）：

```markdown
## YYYY-MM-DD | 包名 版本 | 结果：成功 / 部分 / 失败
- 目标：
- 路线：smali / RN / 脱壳
- 收敛点：
- 新坑：pitfalls #N（或 无）
- 新知识：文件 + 小节（或 无）
- 新工具：工具名（或 无）
- 下次先看：一句话
```

只记有跨次复用价值的信息；**不写账号、token、密钥、用户隐私、真实域名/IP 清单**。

## 质量门槛（写之前自问）

1. 下个人不知道这件事，会不会再花 >10 分钟？不会就不写。
2. 有证据吗？——报错原文、命令输出、文件路径，三样至少一样。
3. 现有条目能覆盖吗？能就合并加强，不新增。
4. 是不是该写进 references 而不是 SKILL.md？——SKILL.md 只放「下次不读就会走错」的一行结论。

## 收尾检查单（给最终回复前的自己）

- [ ] 本次踩的坑已并入 `pitfalls.md`（新增或加强；无则跳过）
- [ ] 新知识已写入对应 reference（无则跳过）
- [ ] 新工具已登记台账 + workflow 获取方式（无则跳过）
- [ ] `evolution-log.md` 追加了本次记录
- [ ] `SKILL.md` 没有膨胀（只在必要时加一行）
- [ ] 最终回复里用一行写明「本次回写：pitfalls #N / xxx.md / 工具 xxx」

## 工具台账（随用随记）

| 工具 | 用途 | 获取 / 调用方式 | 结论 | 首次记录 |
|---|---|---|---|---|
| apktool | 解包 / 汇编 smali / 全量重打包 | `java -jar apktool.jar d\|b`；Maven 阿里云镜像拉 `apktool-cli` | 有效 | 基线 |
| jadx | dex → Java 反编译，读业务逻辑最快 | 手动拼 jadx-cli 依赖 classpath，见 `workflow.md`；会静默失败，必须检查输出目录 | 有效 | 基线 |
| Android build-tools | `zipalign` / `apksigner` / `dexdump` / `aapt2` | 本机 SDK 或 `toolchain.sh` 定位 | 有效 | 基线 |
| adb | 安装、清数据、pidof、logcat、截图 | `adb install` / `adb shell` | 有效 | 基线 |
| unicorn + pycryptodome | 模拟执行 native loader 脱壳 | `pip install unicorn pycryptodome`，见 `unpack.md` | 有效（PCVS 系壳） | 基线 |
| node | RN bundle 混淆还原 / 打补丁 | `node scripts/rn_*.js` | 有效 | 基线 |
| python | 侦察、补丁器、附加 dex 封装 | `python scripts/…` | 有效 | 基线 |
| frida / BlackDex / dumpDex | 脱壳兜底 | `frida -U -f <pkg> -l dump.js` | 未验证（兜底方案） | 基线 |
