# 分阶段工作流与判读

## 决策树

```
拿到 apk
├─ 侦察: dex 数量/体积 + 加固特征 + 广告 SDK 命中
│   ├─ 单 dex 且 <30KB 或存在 libjiagu/libciyuansec/...  ──► 先脱壳 (references/unpack.md)
│   └─ 多 dex 正常 ──► 直接静态分析
├─ 解包: apktool d (资源) + jadx (Java)
├─ 定位收敛点: 广告 loader / VIP getter / 提示弹窗
├─ 打补丁: 按方法签名整段替换
├─ 回装: 未改资源 ──► 路线B（原包+附加dex，快、保壳）
│        改了资源/manifest ──► 路线A（apktool b，3~10 分钟）
├─ 签名 + 安装（换签名必须卸载原版）
└─ 真机冒烟: pid / FATAL / 广告 load 计数 / 截图
     ├─ VerifyError ──► invoke-direct 改错，见 pitfalls
     ├─ baseUrl/字符串空 ──► 壳被拆，改走路线B
     └─ ClassNotFound ──► dex 顺序错或缺 dex
```

## 工具获取（离线/受限网络环境）

机器上常常没有 apktool/jadx。走 Maven 镜像即可，避免 GitHub 下载失败：

```bash
# apktool
curl -sL -o tools/apktool.jar \
  https://maven.aliyun.com/repository/public/org/apktool/apktool-cli/2.11.1/apktool-cli-2.11.1.jar
# jadx: 手动解析 jadx-cli 的 pom 依赖（jadx-core / dexlib2 / guava / logback ...）
#        逐个从 https://maven.aliyun.com/repository/public/ 拉 jar，拼 classpath 后:
java -Xmx8g -cp "$CP" jadx.cli.JadxCLI -d work/java --no-res work/base_unpacked.apk
```

jadx 会静默失败（退出码 0 但无输出），必须检查输出目录是否存在。

## 时间预算（真实经验）

| 阶段 | 耗时 | 备注 |
|---|---|---|
| 侦察 | 1~2 分钟 | 别省，能避免后面盲改 |
| 脱壳 | 30 分钟~数小时 | 取决于壳；静态推密钥常常徒劳，直接上模拟执行 |
| 定位收敛点 | 10~20 分钟 | 用 jadx 读，比 smali 快 5 倍 |
| 打补丁 | 5 分钟/轮 | 每轮只改一件事 |
| 全量 apktool b | 3~10 分钟 | 磁盘慢的机器 10 分钟起 |
| 单 dex 汇编 | **数秒** | 只改一个 smali 目录时首选 |
| 装机 + 冒烟 | 1~2 分钟 | 含用户手动点安装确认 |

## 收敛点命名规律（降低搜索成本）

- 自建封装：`AdUtil` / `AdManager` / `AdHelper` / `m2` / `a8` / `k1`（混淆后常见短包名）
- 基类：`BaseActivity` / `DiBaseActivity` 里通常有 `loadFeedAd` `loadFullScreenVideoAd` `loadRewardVideoAd` `loadInterstitial`
- 会员：`UserInfo`（`isVip` `getVip` `vip` `getExpire` `getVipLevel` `getCollectionMax`）、`VipManager`、`b0`/`l8` 这类静态工具类
- 提示文案是定位利器：直接 grep 「会员已到期」「看广告解锁」「开通会员」的 unicode 转义串，能一步跳到判断逻辑

## 判定「广告真的没了」

看 4 个数，不看截图感觉：

```bash
adb logcat -d | grep -acE "TTAdSdk|GDTAdSdk|loadSplashAd|loadRewardVideoAd|loadUnifiedInterstitialAD"
adb logcat -d | grep -acE "FATAL EXCEPTION"
adb shell pidof <pkg>          # 十分钟后仍是同一个 pid
adb shell dumpsys activity activities | grep -aiE "AdActivity|SplashAd"
```

`adLoad = 0` 意味着代码根本没走到 SDK 加载；比「界面上看不见广告」更可信（后者可能只是没填充）。

### 本机 Git Bash 工具注意（2026-12-16 实测）

- `java` 不一定在 PATH（即使 `toolchain.sh` 导出了 `JAVA_HOME`）；统一用 `/c/Users/<user>/dev/jdk-*/bin/java.exe` 绝对路径。
- apktool 解包 19MB/4 dex 的 TV 包约 4.5 分钟；jadx 约 4~5 分钟。
- 只改 `smali_classes3` 时用 `smali.Main assemble` 秒级出 dex，zip 替换原包对应 `classesN.dex`（脚本见 `work/repack_replace.py` 思路：逐条复制原 entry、仅替换目标 dex、丢弃 META-INF 签名），再 zipalign + apksigner。
