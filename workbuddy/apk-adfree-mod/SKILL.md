---
name: apk-adfree-mod
description: This skill should be used when the user asks to remove ads from an Android APK, unlock VIP/member features, patch app behavior, unpack a hardened/packed APK, edit smali then repack and re-sign, or smoke-test a modded APK on a real device. Trigger words - 去广告, 解锁会员, 破解, 改包, 脱壳, 反编译 smali, 重签名, 加固, 真机冒烟, APK mod.
agent_created: true
---

# APK 去广告 / 会员解锁 / 改包

## 用途

把「给一个 APK，去掉广告 + 解锁会员」跑成可复现的流水线：侦察 → 解包 → 定位收敛点 → 打 smali 补丁 → 回装 → 签名 → 真机冒烟。

核心方法论只有一句：**不要逐个广告位去改，先找收敛点**。商业 App 的广告几乎都收敛在 1~3 个类里（自建 AdUtil、BaseActivity 的 ad loader、SDK 封装类）；会员判定几乎都收敛在 1~2 个 getter 上。改收敛点，广告位自然全哑。RN/Expo 包的等价收敛点是**那个网络模块**（`fetchGet/fetchPost/fetchSkipEc`），在那儿挂一个装饰器就能同时做去广告、清污、自动签到。

## 何时使用

- 用户给出 `.apk`，要求「去广告」「解锁会员/VIP」「破解内购」「去掉弹窗或推广」
- 额外诉求「登录自动领积分/签到/奖励」——本质是网络层挂钩子，见 RN 模板；原生 smali 包见 `references/patch-recipes.md` 第 11 节（新增 Observer 类 + 登录回调插桩）
- 额外诉求「积分锁定/积分/VIP 解锁全部内容」「去掉更新检测」——见 `references/patch-recipes.md` 第 9、10 节
- 需要反编译 smali、改完重打包并签名安装
- 遇到加固/加壳 APK 需要先脱壳
- 打包是 React Native / Expo（逻辑在 `assets/index.android.bundle`）——走 `references/react-native.md`
- 改完包要装到真机验证有没有闪退、广告是否仍在

## 铁律（先读，能省几小时）

1. **`invoke-virtual` 不能调 private 方法**，必须 `invoke-direct`。违者装机必报 `VerifyError: invoke-super/virtual can't be used on private method`，表现为「打开就闪退」。改任何调用前先确认被调方法的 access flags。
2. **加固壳通常不可拆**。壳除了脱 dex，往往还注入字符串表（`ShieldStrings.get(int)` 这类）、资源、Application 代理。拆掉壳后可能启动成功但网络层全空（典型报错 `baseUrl can not be null`）。优先「保留壳 + 附加补丁 dex」，见 `references/pitfalls.md`。
3. **改一个 dex 就不要全量重打包**。`apktool b` 整包 3~10 分钟；只汇编改动的那一个 smali 目录是秒级，见 `scripts/assemble_dex.sh`。
4. **每轮只改一件事，改完立刻装机冒烟**。多改一起打包，闪退时无法定位。
5. **状态落盘**。开工即写 `work/STATE.md`：包名、加固方式、广告收敛点、会员判定点、补丁台账、回装路线。避免反复 grep 同一批文件（这是最常见的浪费）。
6. **校验断言照抄工具真实输出**。dexdump 打的是 `Lkotlin/jvm/functions/Function0;.invoke`，不是 `Function0;->invoke`。断言写错会白跑一轮。
7. **路由页不能只置空 render**。很多 RN 包的屏幕把「关闭广告」和「进入下一屏」写在同一个 `onClose` 里（`onClose = () => navigation.navigate("Splash")`），render 一空就白屏且无出口。正确做法：不渲染 + 等条件就绪后自动前进，见 `references/react-native.md` 第五节。
8. **release 的 RN 包没有 `console.log`**。`logcat -s ReactNativeJS` 只能看到 `Running "x" with {...}`。要看运行时状态就用 `ToastAndroid` / 原生 `Alert` 当管道（同一份参考文档第六节给了可直接抄的代码）。
9. **同 App 新版本先复用上一版脱壳**（历史 workspace 的 `work/emu.py` / `run1.py` 改个 APK 路径即可，30 秒），**但旧 `patch.py` 的收敛点不能照搬**：版本升级经常整体重构广告封装类（`m2` 改名 `n2`、方法签名全变），必须重新按 SDK 构造/加载点找收敛点。
10. **带运行时注解的方法（`@Subscriber`/EventBus、`@JavascriptInterface` 等）不要整段替换**，只往方法体里插指令——整段替换会丢掉注解，功能静默失效。
11. **置空入口前先看调用方有没有传非空回调**：带「完成回调」的任务型插屏/激励入口要直接把成功回调调掉，否则页面卡在「加载中」；详见 `references/pitfalls.md` 第 14 条。
12. **用完必须回写（自进化）**：每次任务结束（成功、失败、中止都算）都要把新踩的坑、新学到的知识、新调用的工具写回本 skill，见下节。不写 = 下次重踩。

## 自进化回写（每次使用后必做，属于任务的一部分）

每次使用本 skill，在给出最终回复之前，按 `references/evolution.md` 的协议把本次收获落盘：

1. **踩到的坑** → 追加或加强 `references/pitfalls.md`：先 `grep -ni "关键词" references/pitfalls.md` 去重，已有就补证据/根因/修复，新坑才在末尾开 `## N.`（N = 现有最大编号 + 1）。能压成通用原则的，才在「铁律」加一行（保持精简，相近的合并）。
2. **新学到的东西** → 写进对应参考文档：smali 套路 → `patch-recipes.md`，RN/Expo → `react-native.md`，加固脱壳 → `unpack.md`，流程/判读/工具获取 → `workflow.md`。细节一律下沉到 references，`SKILL.md` 最多加一行索引。
3. **新调用的工具** → 在 `references/evolution.md`「工具台账」加一行（工具 / 用途 / 获取调用方式 / 有效或未验证 / 日期）；获取命令补进 `workflow.md`「工具获取」，本机探测补进 `toolchain.sh`，验证可复用的脚本落到 `scripts/` 并在「附带资源」登记。

最后在 `references/evolution-log.md` 末尾追加一条本次流水（日期 | 包名 版本 | 结果 | 新坑 # | 新知识 | 新工具 | 下次先看），并在最终回复里用一行写明「本次回写：…」（没有新增就写「无新增」）。**只写有证据（报错原文/命令/文件路径）、可复用的内容；不写账号、token、密钥、隐私。**

## 先分流：这包该改 dex 还是改 JS（30 秒决定后面几小时）

| 现象 | 走哪条路 |
|---|---|
| dex 里能搜到业务类（`AdUtil`/`isVip`/`loadSplashAd`） | 本文的 smali 流程 |
| dex 只有 RN/Expo/Flutter 宿主，`assets/index.android.bundle` 有 2~8MB | **改 JS**，见 `references/react-native.md` |
| `assets` 里一堆 `.data`，`lib/` 有 `libjiagu.so` 之类 | 加固包，先 `references/unpack.md` |

判据：`aapt2 dump badging` 出现 `com.facebook.react`，或 assets 里有 `index.android.bundle`。
这类包的广告、会员判断、积分逻辑**全在 JS bundle**，改 dex 是白费力气。

## 流程

### 0. 工具链

```bash
bash scripts/toolchain.sh
```

需要 JDK(17+)、Android build-tools（`zipalign`/`apksigner`/`dexdump`/`aapt2`）、`apktool.jar`、`jadx`（可选）、`adb`。优先复用机器已有环境；缺 apktool 时从 Maven 镜像拉 `apktool-cli`（见 `references/workflow.md`）。

### 1. 侦察（5 分钟，别跳过）

```bash
python scripts/apk_recon.py app.apk
```

输出：dex 清单与体积、加固特征（`libjiagu`/`libciyuansec`/`libDexHelper`/assets 里的 `.data` 载荷）、广告 SDK 命中数（穿山甲 `openadsdk`、优量汇 `com/qq/e`、快手 `kwad`、Mintegral、Sigmob、Vungle、AppLovin…）、含 `Ad` 的 Activity/Fragment。

判读：
- 只有一个 9~20KB 的 `classes.dex` + 一堆 `.data` 资源 → 加固包，先走 `references/unpack.md`
- 广告 SDK ≥2 家 → 找自建封装类做收敛点
- 出现 `BaseActivity`/`AdUtil`/`AdManager` 命名 → 收敛点就在那里

### 2. 解包

```bash
java -jar apktool.jar d -f -o work/apk_out app.apk
jadx -d work/java --no-res work/base_unpacked.apk   # 或对 apk 直接解
```

加固包先脱壳拿明文 dex，再 `dexdump -f` 确认每个 dex 的 magic 与类数正常。

### 3. 定位收敛点

| 目标 | 去哪里找 |
|---|---|
| VIP 判定 | `UserInfo.isVip()/getVip()/vip()/getExpire()/getCollectionMax()`；`b0.o()/p()` 这类全局开关 |
| 广告加载 | 自建 `AdUtil` 里所有 `loadAD/loadXxxAd`；`BaseActivity` 的 `loadFeedAd/loadFullScreenVideoAd/loadRewardVideoAd` |
| 开屏 | `SplashActivity` 的 `loadSplashAd` 及其调用链 |
| 插屏 | `m2.o/p` 这类「加载并 show」的封装 |
| 激励 | 加载失败分支 / `onReward` 回调 |
| 弹窗 | 「会员已到期/续费」「看广告解锁」的 Lambda |

**广告加载函数不要改成空方法，要改成「立即调用无广告回调」**。空方法会让宿主永远等回调（加载动画卡死、剧情不推进）。可复制片段见 `references/patch-recipes.md`。

### 4. 打补丁

在 `work/build/smali*/` 上按「方法签名整段替换」，不要手写偏移：

```python
import re
def patch(path, sig, body):
    s = open(path, encoding='utf8').read()
    pat = re.compile(r'(\.method[^\n]*' + re.escape(sig) + r'\s*\n)(.*?)(\.end method)', re.S)
    m = pat.search(s)
    assert m, 'signature not found: ' + sig
    open(path, 'w', encoding='utf8').write(s[:m.start()] + m.group(1) + body + m.group(3) + s[m.end():])
```

### 5. 回装（两条路线，优先 B）

- **A 全量重打包**：`apktool b`，适合改了资源/manifest，慢（3~10 分钟）
- **B 原包 + 附加 dex**：原 APK 不动，补丁 dex 作为 `classes2..N` 附加，同名类以 APK 内先加载的为准。壳/资源/完整性逻辑全部保留，且不用等 apktool

```bash
python scripts/repack_append_dex.py app.apk out.apk work/dex_out/classes.dex work/dex_out/classes2.dex ...
bash scripts/assemble_dex.sh work/build/smali_classes6 work/out/classes6.dex   # 单目录秒级
```

dex 顺序必须与原始一致（`classes.dex` 是第一个）。顺序错 = 补丁不生效或 `VerifyError`。

### 6. 签名 + 安装

```bash
bash scripts/sign_install.sh out.apk [package]
```

首次自动生成 `work/ms.keystore`（密码 `123456`）。换签名后**必须卸载原版**，否则 `INSTALL_FAILED_UPDATE_INCOMPATIBLE`。国产 ROM 的安装拦截见 `references/pitfalls.md`。

### 7. 真机冒烟

```bash
bash scripts/smoke.sh com.package.name
```

四项全绿才算过：
1. `pidof` 有值且 10 秒后仍在
2. `logcat` 中 `FATAL EXCEPTION` = 0
3. 广告 SDK `load*` 调用 = 0（`TTAdSdk|GDTAdSdk|loadSplashAd|loadRewardVideoAd|loadUnifiedInterstitialAD`）
4. 关键页截图：开屏直进主页、首页无 banner、详情无插屏、播放无贴片、会员显示已激活

排错顺序：`VerifyError`（铁律 1）→ `baseUrl can not be null` / 字符串空（壳被拆）→ `ClassNotFoundException`（dex 顺序/缺失）。

RN 包的冒烟换一套判据（没有 SDK `load*` 可数）：

1. 冷启动 → 选线路 → 各种前置确认页 → 主页，逐屏截图，**任何一屏全白且无按钮 = 补丁把某条跳转链打断了**
2. 主页、详情、阅读器、个人中心各截一张，看有没有 `AD` 角标/浮层
3. 必须在「清空数据（`pm clear`）」后测一遍：广告常来自本地缓存，带着旧数据测会误判
4. 装完先 `node --check` 过补丁后的 bundle；装完再 `pidof` + `logcat | grep FATAL` 确认没崩

### 8. 收尾回写（强制）

按「自进化回写」一节的三个桶回写本次的坑 / 知识 / 工具，并追加 `references/evolution-log.md`。回写完再交付。

## 附带资源

### smali 路线

- `scripts/toolchain.sh` — 定位 JDK/build-tools/apktool/adb，导出环境变量
- `scripts/apk_recon.py` — dex 清单、加固特征、广告 SDK 命中、Ad 组件
- `scripts/assemble_dex.sh` — 单目录 smali 秒级汇编（借 apktool 内置 smali）
- `scripts/repack_append_dex.py` — 原包 + 补丁 dex 附加封装（清旧签名块）
- `scripts/sign_install.sh` — zipalign + apksigner + adb 安装（含 MSYS 路径转换处理）
- `scripts/smoke.sh` — 启动/存活/崩溃/广告 SDK 计数/截图
- `references/workflow.md` — 分阶段决策树与判读标准
- `references/patch-recipes.md` — VIP / 广告 / 开屏 / 激励 / 弹窗的可复制 smali 片段
- `references/unpack.md` — 加固包脱壳思路（动态 dump / unicorn 模拟 native loader）

### RN / Expo 路线（JS bundle）

- `scripts/rn_recon.py` — 判是不是 RN 包、bundle 是明文 Metro 还是 Hermes、混淆密度、广告关键词、API 常量/域名
- `scripts/rn_deob_bundle.js` — 字符串表反混淆（vm 还原数组轮转 + 词表/对象键打分暴力枚举 delta），顺带产出 `posmap.json`
- `scripts/rn_patch_bundle.js` — 语义定位 → 映射回原包偏移 → 插补丁（`--inspect` / `--skip-route` / `--null-overlay` / `--hook` / `--gate-regex` / `--dry-run`）
- `scripts/rn_repack_sign.sh` — 只换 `assets/index.android.bundle` 重打包 + zipalign + 签名（几秒，不用 apktool）
- `scripts/autoinstall.sh` — 一边装一边点掉国产 ROM 的「继续安装」确认框（纯 `adb install` 会静默失败）
- `references/react-native.md` — RN 包完整打法：反混淆、三种补丁、白屏陷阱、release 期运行时日志、别按名字猜接口
- `references/rn-hook-template.js` — 网络层装饰器模板（拦广告 + 登录后自动领每日奖励 + 清污响应 + 让广告缓存失效）

### 通用

- `references/pitfalls.md` — VerifyError、壳字符串表、ROM 安装拦截、dex 顺序、断言写法
- `references/evolution.md` — 自进化回写协议：三桶归档规则、去重与质量门槛、收尾检查单、工具台账
- `references/evolution-log.md` — 每次使用后的进化流水（append-only，回写前先扫最近几条）
