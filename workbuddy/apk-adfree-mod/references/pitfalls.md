# 坑位清单（都是真机踩过的）

## 1. VerifyError: invoke-super/virtual can't be used on private method

```
java.lang.VerifyError: Verifier rejected class ... SplashActivity:
  void SplashActivity.I2() failed to verify:
  [0x9] invoke-super/virtual can't be used on private method void SplashActivity.N2()
Caused by: Rejecting class SplashActivity1 that attempts to sub-type erroneous class SplashActivity
```

- 现象：装得上，点图标立刻闪退，栈里没有业务代码。
- 原因：`invoke-virtual` 调用了 `private` 方法（反之 `invoke-direct` 调 public 方法也可能被拒）。
- 检查：`grep -n "^\.method" X.smali` 看被调方法的 access flags。
- 修复：private → `invoke-direct`；接口 → `invoke-interface`；其余 → `invoke-virtual`。
- 连带效应：一个方法验证失败会让**整个类**标记 erroneous，所有子类一起挂。定位时看 `Rejecting class A that attempts to sub-type erroneous class B`，真正的问题是 B。

## 2. 拆壳后 baseUrl / 字符串全空

```
java.lang.IllegalStateException: baseUrl can not be null
  at t9.f.j(...)  at s9.a.b(...)  at MainActivity.z2(...)
```

- 原因：加固壳在启动时通过 native 注入了一张字符串表（`ShieldStrings.get(int)` → `ShieldRuntime.stringValue(i)`），商业 App 的 API 域名、路径、部分文案都从这张表取。把壳的 dex 去掉，表就是空的，`Api.domainList[0] == ""`。
- 诊断：`grep -rl "ShieldStrings;->get(I)"` —— 如果几十个类在用，壳**不能拆**。
- 正确做法：**保留原 APK 全部内容**，把补丁 dex 作为 `classes2..N` 附加；同名类以先加载的（APK 内的）为准，补丁生效，壳照常注入。
- 反例：把壳 dex 换成脱壳后的 app dex + 改 manifest 的 application 类 —— 启动看起来正常，一进主页就崩。

## 3. dex 顺序 / 数量

- 附加 dex 必须以 `classes2.dex` 开始递增，且**顺序与原始 App 的 dex 顺序一致**。
- 顺序错的表现：补丁完全不生效（原 dex 的类先被解析），或 `ClassNotFoundException`。
- 校验：`dexdump -f classes6.dex | grep -c "Class descriptor"`，确认目标类落在预期 dex。

## 4. dexdump 输出格式（写断言必看）

```
8a1648: 1210   |0000: const/4 v0, #int 1 // #1
8a1638:        |[8a1638] l8.b0.o:()Z
```

- 调用指令里的引用是 `Lkotlin/jvm/functions/Function0;.invoke:()Ljava/lang/Object;`（分号后是**点**，不是 `->`）。
- 写校验脚本时断言 `Function0;.invoke`；写成 `Function0;->invoke` 永远匹配不到。
- 方法头是 `] <全限定类名>.<方法名>:<签名>`，用 `] <marker>` 切块最稳。

## 5. 国产 ROM 安装拦截

`adb install` 返回 `INSTALL_FAILED_ABORTED: User rejected permissions`，但用户说自己没点拒绝。真实原因：

- 手机处于**锁屏**状态，vivo/OPPO 的 `PackageInterceptActivity` 弹不出来，超时即判拒绝。
- 解决：`adb shell input keyevent KEYCODE_WAKEUP` + 让用户解锁 + `adb shell svc power stayon true`，然后再装。
- 若仍被拦：`settings put global adb_install_need_confirm 0`；必要时 `adb push` 到 `/data/local/tmp/` 再 `pm install`（Git Bash 下必须 `MSYS_NO_PATHCONV=1`，否则 `/data/...` 会被转成 `D:/...`）。

## 6. 换签名

- 签名不同无法覆盖安装：`INSTALL_FAILED_UPDATE_INCOMPATIBLE` → 必须先 `adb uninstall`。
- 卸载会清掉登录态与本地数据，冒烟时要预期「首次启动 + 需要重新登录」。
- 有些 App 会做签名校验（对比 `PackageInfo.signatures` / 服务端校验）。客户端有本地校验时，补丁应作用于校验方法本身（返回原签名哈希或用 `pm` 拿到的值），而不是绕服务端。

## 7. 反复侦察（时间黑洞）

单轮任务里最容易浪费的不是构建，而是**每轮都重新 grep 同一批 smali**。开工即写 `work/STATE.md`：加固方式、收敛点全名、补丁台账、回装路线、冒烟结论。后续只读它。

## 8. jadx 静默失败

`jadx` 在 classpath 不完整时可能退出码 0 但没有任何输出。跑完必须 `ls work/java`；为空就补依赖（jadx-core、jadx-dex-input、dexlib2、guava、logback-core/classic）。

## 9. 全量重打包 vs 单 dex 汇编

- 全量 `apktool b` 会重新编译所有资源 + 7 个 dex，磁盘慢时 10 分钟起。
- 只改了一个 smali 目录时：`java -cp apktool.jar com.android.tools.smali.smali.Main assemble <dir> -o x.dex`，秒级。
- `apktool.jar` 是 fat jar，自带 smali；单独下的 `smali-3.0.9.jar` 缺 `smali-util`，会报 `NoClassDefFoundError: com/android/tools/smali/util/jcommander/Command`。

## 10. 保留「无广告回调」而不是置空

置空 loader → 调用方等待回调永远不触发 → 加载圈不消失、剧情不推进、任务不结算。永远走「立即回调无广告分支」。

## 11. RN / Expo 包专用坑（详见 `references/react-native.md`）

1. **白屏无出口**：把路由页 `render` 置 `null`，而那一屏的 `onClose` 里才做跳转 → 按钮和跳转一起消失。
   必须「不渲染 + 等 `api_host`/`Setting.isLoading` 就绪后自动前进」，太早 `navigate` 会被目标页打回上一屏（表现为「点完又弹回去」）。
2. **只置空 render 会漏掉副作用**：有的屏幕靠 `componentDidMount` 里的定时器 `setState({showClose:true})`，render 一没，连 `_isMounted` 都没人管。
3. **参数被 MSYS 改写**：Git Bash 里 `--inspect '/ad_templa'` 会被转成 `C:/Program Files/Git/ad_templa`，命中 0 次却不报错。
   跑这类脚本前 `export MSYS_NO_PATHCONV=1`；`adb` 需要的路径反而要用 `cygpath -m` 转成 `C:/...`。
4. **别按接口名猜广告**：`/promote` 像广告其实是推荐内容，拦了直接白屏；密文里随机出现 `Adv` 也会骗过关键字扫描。
   只信「代码里谁在读这个响应、读哪个字段」。
5. **广告删不掉的真凶常是本地缓存**：AsyncStorage 里存了广告 + 用 `ad_version === g["ad_cache_version"]` 判断是否刷新。
   对策是把 `g["ad_cache_version"]` 改成随机值强制刷新，而不是去改 UI。
6. **服务端限流**：连续刷详情会返回 `500 Get 發生錯誤`，重试一次通常正常，别误判成补丁打坏。
7. **坐标会飘**：广告占位变化会让布局整体上移/下移；每次点击前重新 `uiautomator dump` 取 bounds，
   否则会点在广告图上，误判「点了没反应」。

## 12. 版本升级后旧补丁点会「整体搬家」（别照搬 patch.py）

同一 App 2.7.2 → 2.7.3，旧收敛点 `com.qimiao.ciyuan.util.m2`（1090 字节，只有 `a()`）被彻底弃用，新广告管理器变成 `com.qimiao.ciyuan.util.n2`（630 行，`m/n/o/p` 四个入口 + 接口 `n2$f`）；`DiBaseActivity` 的广告方法也从 9 个膨胀到 15+ 个。照旧 `patch.py` 跑只会满屏 `COUNT 0`。

定位新收敛点的顺序（别从旧类名开始 grep）：
1. 在 jadx 源码里枚举 SDK 对象构造点：`new RewardVideoAD|new SplashAD|new UnifiedInterstitialAD|new UnifiedBannerView|TTAdSdk.getAdManager()|createAdNative|loadSplashAd|loadFullScreenVideoAd|loadRewardVideoAd|loadFeedAd|loadDrawFeedAd`
2. 这些点会落到 1 个 GDT 封装类 + 1 个 base activity（穿山甲）→ 这两个就是新收敛点
3. 旧版补丁只用来核对「同类逻辑原来是怎么兜底的」，方法名/回调接口都不保证不变

## 13. 带运行时注解的方法不能整段替换

`@Subscriber(tag="LOGIN")`（EventBus）、`@JavascriptInterface`、`@OnClick` 这类注解是运行时靠反射读的。用「整段替换 `.method ... .end method`」的补丁器会把方法上的 annotation 一起删掉 → 方法能编译、不闪退，但**永远不会被回调**（登录后不刷新、按钮没反应），极难排查。

做法：这类方法只在方法体内做字符串级插入（保留 `.method` 头与 annotation），例如：

```python
s = s.replace('    iput-object p1, p0, ...->K:...UserInfo;\n',
              '    invoke-static {}, Lcom/.../AutoSign;->run()V\n\n    iput-object p1, p0, ...->K:...UserInfo;\n', 1)
```

## 14. 入口置空前先看调用方有没有传非空回调

`TaskActivity.playInterstitialAd` 调 `j1(adId, onShow=Runnable式回调, onClose/完成回调, true)`，页面先显示「广告拉取中…」并置 `N=true`。如果只把 `j1` 置空：加载框不消失、`N` 永远为 true，再点就提示「广告正在加载中，请稍候~」。

规则：**入口方法按调用方传参决定行为**——传了回调就按「成功看完」路径依次调掉（`j1` 把 p2、p3 两个 `Function0` 都 `invoke`）；只有全为 null 的内部调用才等价于置空。可用 `grep -rn "DiBaseActivity;->j1(" build/smali_classes6` 列出全部外部调用方逐个核对。

## 15. 只把 `getUpdateInfo()` 置 null 杀不干净「检查更新」

启动自动检测走 `AppConfig.getUpdateInfo()` + 基础配置 `entity.k.getVersion()`，两者返回 null 后开屏/主页不再弹更新框。但设置页手动点「检查更新」的 `switch(id)` 分支（`SettingActivity.z2` 的 `fl_check_update`）在调用 `t2()` 弹窗之前**先执行了 `p2.b(下载页URL, "")` 打开浏览器**。只改 `t2()` 会变成「点一下照样跳浏览器下载页」。

做法：在 `SettingActivity.smali` 的 `z2` 里把该 case 的 `sget-object p1, Lg7/c;->b` + `p2.b(...)` 两行删掉，只保留 `invoke-direct {p0}, ...->t2()V`，再把 `t2()` 改成只 toast「已是最新版本!」。`p2.b(String,String)` 是全局复制/跳转工具，别全局改它。

## 16. RxJava3 细节与锁分套路

- `Observable.subscribe(Observer)` 在 RxJava3 里返回 **void**（不是 Disposable），正确描述符是 `subscribe(Lio/reactivex/rxjava3/core/Observer;)V`，写成返回 Disposable 会汇编期报错。
- 自己往补丁 dex 里加新类完全可行（例如 `com/qimiao/ciyuan/util/AutoSign.smali` 实现 `io.reactivex.rxjava3.core.Observer`），但必须放在**对应那一片 smali 目录**（本类引用的 `l7/b0`、`l8/b0` 等都在 classes6）。
- 「积分锁定 N 分」= `getScore()` 恒返回 N（`const v0, 11111`）+ `setScore()` 置空；别忘了搜 `getScore()` 的所有客户端阈值（`>=100`、`>=1000`、`isEnough()`），N 要大于最大门槛；服务端实际扣分/兑换无法靠客户端伪造。


## 17. 插入型补丁的「是否已打」判断别用通用指令串

- 现象：`patch.py` 给 `TvMainActivity.update` 插 `return-void` 时，用 `if '    return-void' in s: skip` 做幂等判断，结果直接 `skip already patched`，实际没插；方法体里的 `@Subscriber(tag="UPDATE")` 仍在，更新弹窗逻辑原样保留。
- 原因：`return-void`/`const v0, 0x0`/`invoke-static` 这类指令在任意 smali 文件里大量存在，用它们做「已补丁」检测必然误判为真。
- 检查/修复：幂等判断改用「插入点上下文 needle」或「插入后的完整上下文片段」；或像 `replace_method` 一样直接整段替换/计数 needle 唯一性（`s.count(needle)==1`），失败就记 errors 不静默 skip。带运行时注解的方法（`@Subscriber`）不要整段替换，插入后立刻用 `grep -n -A2 "AutoSign\|return-void"` 目测首条指令。

## 18. Git Bash 下 JAVA_HOME 未必能直接跑 `java`

- 现象：`source scripts/toolchain.sh` 打印 `JAVA_HOME = C:/Users/hd/dev/jdk-21.0.13.1+2`，随后 `java -jar apktool.jar ...` 仍报 `bash: java: command not found`；`export PATH="$JAVA_HOME/bin:$PATH"` 在本机 Git Bash 里也不生效。
- 修复：全程用绝对路径 `JAVA="/c/Users/hd/dev/jdk-21.0.13.1+2/bin/java.exe"`，调用 `"$JAVA" -jar ...` / `"$JDK/keytool.exe"`；jadx 同理 `/c/Users/hd/dev/jdk-21.0.13.1+2/bin/java.exe -Xmx6g -cp "$CP" jadx.cli.JadxCLI ...`。
- 附带：`apktool.jar` 位于历史 workspace `2026-12-08-08-14-30/tools/`，`toolchain.sh` 只在当前目录或上级找 `../tools/apktool.jar`，跨 workspace 时手动指定 `APKTOOL_JAR` 绝对路径。
