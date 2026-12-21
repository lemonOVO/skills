# 可复制的 smali 补丁片段

约定：`body` 是插在 `.method ...` 之后、`.end method` 之前的内容。替换前先确认 `.locals` 够用，寄存器只用到 `pN`（参数）时 `.locals 0` 也可以。

## 1. 会员判定（UserInfo）

```smali
# isVip()Z
    .locals 1
    const/4 v0, 0x1
    return v0

# getVip()Ljava/lang/Boolean;   （Kotlin 里 Boolean? 常见）
    .locals 1
    sget-object v0, Ljava/lang/Boolean;->TRUE:Ljava/lang/Boolean;
    return-object v0

# vip()I      —— 注意：续费弹窗、等级判断读的是这个 int，不是 getVip()
    .locals 1
    const/4 v0, 0x1
    return v0

# getExpire()Ljava/lang/String;
    .locals 1
    const-string v0, "2100-01-01"
    return-object v0

# getCollectionMax()I  —— 收藏上限等
    .locals 1
    const v0, 0xf423f        # 999999
    return v0
```

要点：字段（`vip:I` / `isVip:Z`）通常没有外部 `iget`，改 getter 即可；但**同一个语义可能有 2~3 个不同签名的 getter**，用 `grep -rn "UserInfo;->vip()I"` 之类的形式逐个确认调用量。

## 2. 广告加载 → 立即走「无广告」回调

广告 loader 被改成空方法会让宿主永远等回调（加载动画卡死、剧情不推进）。正确做法是把「无填充」分支提前：

```smali
# 形如 static void m(Context, String, Object listener, Runnable) —— f 是第 4 个参数 p3
    .locals 2
    if-eqz p3, :cond_0
    invoke-interface {p3}, Lcom/xxx/util/m2$f;->h()Z     # h() = 无广告回调
    :cond_0
    return-void

# 形如 static void o(Context, String, listener) —— listener 是 p2，不是 p3
    .locals 2
    if-eqz p2, :cond_0
    invoke-interface {p2}, Lcom/xxx/util/m2$f;->h()Z
    :cond_0
    return-void
```

**必须按签名数参数**：静态方法 `f(A,B,C)` 的 C 是 `p2`；`f(A,B,C,D)` 的 D 是 `p3`。数错就会引用不存在的寄存器，汇编期或运行期报错。

接口方法用 `invoke-interface`，抽象类方法用 `invoke-virtual`，private 方法用 `invoke-direct`。

## 3. 激励视频：不发广告但照发奖励

```smali
# 回调是 Function1<Boolean, Unit>：直接给 TRUE = 视为看完
    .locals 2
    if-eqz p3, :cond_0
    const/4 v0, 0x1
    invoke-static {v0}, Ljava/lang/Boolean;->valueOf(Z)Ljava/lang/Boolean;
    move-result-object v0
    invoke-interface {p3, v0}, Lkotlin/jvm/functions/Function1;->invoke(Ljava/lang/Object;)Ljava/lang/Object;
    :cond_0
    return-void

# 奖励动作是 Runnable：直接跑
    .locals 0
    if-eqz p2, :cond_0
    invoke-interface {p2}, Ljava/lang/Runnable;->run()V
    :cond_0
    return-void
```

顺序问题：插屏类方法常带 `onShow` 和 `onClose` 两个回调。**两个都要调**（先 show 后 close），否则宿主停在「展示中」状态。

## 4. 开屏广告直接进主页

```smali
# 目标方法体：立即置倒计时、置状态、跳主页
    .locals 2
    const-wide/16 v0, 0x64
    invoke-virtual {p0, v0, v1}, Lcom/xxx/SplashActivity;->X2(J)V    # 倒计时/时长
    const/4 v0, 0x1
    invoke-virtual {p0, v0}, Lcom/xxx/SplashActivity;->S2(Z)V        # 状态位
    invoke-direct {p0}, Lcom/xxx/SplashActivity;->N2()V              # 跳主页（private!）
    return-void
```

被调方法若是 `private`，只能 `invoke-direct`。这条错误会导致**整个类验证失败**，进而任何继承它的类（如 `SplashActivity1`）都 `VerifyError`，表现是启动立刻闪退。

## 5. 杀掉打扰弹窗

```smali
# 形如 MainActivity$onResume$3.a(UserInfo)V 的 Lambda：整段置空
    .locals 0
    return-void
```

这类 Lambda 常同时承担「会话失效处理」，置空会连带失去登录超时跳转；如果还需要那个行为，就改成只 `return-void` 前保留 `EventBus.post` 分支之外的逻辑，或只把弹窗构造替换成空。

## 6. 全局开关

```smali
# 形如 b0.o()Z / b0.p()Z（VIP、暂停插屏）
    .locals 1
    const/4 v0, 0x1
    return v0

# 形如 h(String)Z（广告频控：返回 false 表示「不需要展示」）
    .locals 1
    const/4 v0, 0x0
    return v0
```

语义不能猜：返回 true 未必等于「解锁」，读一遍调用方（`if-nez v0, :cond_x`）确认方向。

## 7. 补丁器（整段替换）

```python
import re
def patch(path, sig, body):
    s = open(path, encoding='utf8').read()
    pat = re.compile(r'(\.method[^\n]*' + re.escape(sig) + r'\s*\n)(.*?)(\.end method)', re.S)
    m = pat.search(s)
    assert m, 'signature not found: ' + sig
    open(path, 'w', encoding='utf8').write(s[:m.start()] + m.group(1) + body + m.group(3) + s[m.end():])
```

更稳的版本：要求**唯一匹配**（`len(finditer)==1`），否则记错误不动手；整段替换用 `.locals N` 即可（不必对齐原 `.registers`），模板保留 `p0..pN`：

```python
def replace_method(path, sig, full_method_text):
    s = open(path, encoding='utf8').read()
    pat = re.compile(r'^\.method [^\n]*' + re.escape(sig) + r'\s*\n.*?^\.end method', re.M | re.S)
    ms = list(pat.finditer(s))
    if len(ms) != 1:
        raise SystemExit('方法匹配数=%d: %s %s' % (len(ms), path, sig))
    open(path, 'w', encoding='utf8', newline='\n').write(
        s[:ms[0].start()] + full_method_text.strip('\n') + s[ms[0].end():])
```

注意：**有运行时注解（`@Subscriber` 等）的方法不能走整段替换**，见 `pitfalls.md` 第 13 条，只能 `str.replace` 插指令。

## 8. GDT 广告封装类（n2 型）：四个 public static 入口

2.7.3 实测形态：`com.qimiao.ciyuan.util.n2`，回调接口 `n2$f`（`h()Z`=无广告继续、`y()`/`z(Z)`=激励发奖、`s()`=插屏就绪/结束、`onShow/onClose` 等）。所有广告位最终都走这 4 个方法，改它们即可全哑：

```smali
# m(AppCompatActivity, String, j3 loadingView, n2$f f, Runnable onFail) —— 激励视频
# 不同实现分别只在 y() 或 z(true) 里发奖，所以两个都调
    .locals 1
    if-eqz p2, :cond_0
    invoke-virtual {p2}, Lcom/qimiao/ciyuan/ui/view/j3;->hide()V
    :cond_0
    if-eqz p3, :cond_1
    invoke-interface {p3}, Lcom/qimiao/ciyuan/util/n2$f;->y()V
    const/4 v0, 0x1
    invoke-interface {p3, v0}, Lcom/qimiao/ciyuan/util/n2$f;->z(Z)V
    :cond_1
    return-void
.end method

# n(AppCompatActivity, TextView, ViewGroup, n2$f f(p3), Runnable(p4)) —— 开屏
# 走「无填充」回调 h()（SplashActivity.h.h() 内部就是 S2(true)+N2() 直进主页）
    .locals 1
    if-eqz p3, :cond_0
    invoke-interface {p3}, Lcom/qimiao/ciyuan/util/n2$f;->h()Z
    move-result v0
    return-void
    :cond_0
    if-eqz p4, :cond_1
    invoke-interface {p4}, Ljava/lang/Runnable;->run()V
    :cond_1
    return-void
.end method

# o(AppCompatActivity, String, n2$f f(p2)) —— 插屏（频控版）
    .locals 1
    if-eqz p2, :cond_0
    invoke-interface {p2}, Lcom/qimiao/ciyuan/util/n2$f;->h()Z
    move-result v0
    :cond_0
    return-void
.end method

# p(Activity, String, n2$f f(p2)) —— 插屏（就绪回调版）
    .locals 0
    if-eqz p2, :cond_0
    invoke-interface {p2}, Lcom/qimiao/ciyuan/util/n2$f;->s()V
    :cond_0
    return-void
.end method
```

配套的调入口也要一起改（它们各自有独立的 SDK 调用）：
- `SplashActivity: CSJ 开屏分支 L2()` → 改成 `invoke-direct {p0}, ->I2()V`（走 GDT 的 `a8.a.b → n2.n`，n2.n 已被改成 `h()` 直进主页）
- `DiBaseActivity.j1(...)` 插屏：调掉 `p2`、`p3` 两个 `Function0`（见 `pitfalls.md` 第 14 条）
- `DiBaseActivity.o1(...)` 激励：直接 `Function1(true)`（p3）；`q1` 兜底同样给 TRUE
- `DiBaseActivity.g1/ l1(信息流) / D1,y1(Draw 预加载) / N1` 全部 no-op 或 false；`I0()` 返回 false
- `DiBaseActivity.J1(...)` 激励解锁弹窗：直接 `p2.run()`（原逻辑是开弹窗让用户看广告）

## 9. 积分锁定为 N 分

```smali
# UserInfo.getScore()I  （N=11111=0x2b67）
    .locals 1
    const v0, 11111
    return v0

# UserInfo.setScore(I)V  —— 置空，任何 -/+ 都改不动
    .locals 0
    return-void

# 关联的「积分是否足够」实体，例如 f0.isEnough()Z
    .locals 1
    const/4 v0, 0x1
    return v0
```

然后 `grep -rn "getScore()" com/qimiao/ciyuan` 核对所有阈值（实测有 `>=100`、`>=1000`、`买头像 isEnough()`），N 取大于最大门槛的值即可全过。服务端真实余额/扣费无法靠改客户端伪造，兑换接口能否成功取决于服务端。

## 10. 去掉更新检测（自动 + 手动）

```smali
# AppConfig.getUpdateInfo()L.../AppConfig$c;   开屏 d.onNext 与主页 UPDATE 弹窗、设置页 t2 都靠它
    .locals 1
    const/4 v0, 0x0
    return-object v0

# mvp.model.entity.k.getVersion()L.../AppConfig$c;   基础配置里的强制更新
    .locals 1
    const/4 v0, 0x0
    return-object v0

# SettingActivity.t2()V   手动检查更新 → 只提示
    .locals 1
    const-string v0, "已是最新版本!"
    invoke-static {v0}, Lcom/qimiao/ciyuan/util/k2;->h(Ljava/lang/String;)V
    return-void
```

另外把 `SettingActivity.z2` 里 `fl_check_update` 分支的 `sget-object p1, Lg7/c;->b` + `invoke-static {p1, v0}, p2;->b(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/Boolean;` 删掉（否则点一下仍会打开浏览器下载页）。

## 11. 登录自动领积分（新增 Observer 类 + 三处挂钩）

实测接口：`l7.b0.c("WX_SIGN_IN")`（`@GET("/wx/addScore")`）就是 z.java 打卡按钮调的接口；`l7.b0.d()`（`/sign`）只是查状态。

新增 `com/qimiao/ciyuan/util/AutoSign.smali`（放在 classes6 那一片，接口 `l7/b0`、`l8/b0` 同在 classes6）：

```smali
.class public final Lcom/qimiao/ciyuan/util/AutoSign;
.super Ljava/lang/Object;
.implements Lio/reactivex/rxjava3/core/Observer;
.field private static done:Z

.method public constructor <init>()V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public onSubscribe(Lio/reactivex/rxjava3/disposables/Disposable;)V
    .locals 0
    return-void
.end method

.method public onNext(Ljava/lang/Object;)V
    .locals 1
    invoke-static {}, Ll8/b0;->E()Lcom/qimiao/ciyuan/mvp/model/entity/UserInfo;
    move-result-object v0
    if-eqz v0, :cond_0
    invoke-static {v0}, Ll8/b0;->C(Lcom/qimiao/ciyuan/mvp/model/entity/UserInfo;)V
    :cond_0
    return-void
.end method

.method public onError(Ljava/lang/Throwable;)V
    .locals 0
    return-void
.end method

.method public onComplete()V
    .locals 0
    return-void
.end method

.method public static run()V
    .locals 3
    sget-boolean v0, Lcom/qimiao/ciyuan/util/AutoSign;->done:Z
    if-eqz v0, :cond_0
    return-void
    :cond_0
    const/4 v0, 0x1
    sput-boolean v0, Lcom/qimiao/ciyuan/util/AutoSign;->done:Z
    const-class v0, Ll7/b0;
    invoke-static {v0}, Ls9/a;->b(Ljava/lang/Class;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Ll7/b0;
    const-string v1, "WX_SIGN_IN"
    invoke-interface {v0, v1}, Ll7/b0;->c(Ljava/lang/String;)Lio/reactivex/rxjava3/core/Observable;
    move-result-object v0
    invoke-static {}, Lio/reactivex/rxjava3/schedulers/Schedulers;->io()Lio/reactivex/rxjava3/core/Scheduler;
    move-result-object v1
    invoke-virtual {v0, v1}, Lio/reactivex/rxjava3/core/Observable;->subscribeOn(Lio/reactivex/rxjava3/core/Scheduler;)Lio/reactivex/rxjava3/core/Observable;
    move-result-object v0
    invoke-static {}, Lio/reactivex/rxjava3/android/schedulers/AndroidSchedulers;->mainThread()Lio/reactivex/rxjava3/core/Scheduler;
    move-result-object v1
    invoke-virtual {v0, v1}, Lio/reactivex/rxjava3/core/Observable;->observeOn(Lio/reactivex/rxjava3/core/Scheduler;)Lio/reactivex/rxjava3/core/Observable;
    move-result-object v0
    new-instance v1, Lcom/qimiao/ciyuan/util/AutoSign;
    invoke-direct {v1}, Lcom/qimiao/ciyuan/util/AutoSign;-><init>()V
    invoke-virtual {v0, v1}, Lio/reactivex/rxjava3/core/Observable;->subscribe(Lio/reactivex/rxjava3/core/Observer;)V
    return-void
.end method
```

三个挂钩点（全部用 `str.replace` 插指令，别整段替换）：
- `LoginActivity$a.o(UserInfo)V`：`finish()` 前插 `invoke-static {}, Lcom/qimiao/ciyuan/util/AutoSign;->run()V`（登录成功回调）
- `MainActivity.login(UserInfo)V`（`@Subscriber(tag="LOGIN")`）：`iput-object p1 → K` 前插同一句；注意该 iput 在 MainActivity.smali 出现 4 次，必须在 login 方法块内替换
- `MainActivity$onResume$3.a(UserInfo)V`：null 判断后的 `:cond_5` 处插同一句（覆盖冷启动时已登录的场景）
- 用静态 `done` 保证一个进程只请求一次；`AutoSign.run()` 里 `s9.a.b(Class)` 取 Retrofit 接口是项目自带的依赖注入方式。


## 12. 次元TV（com.ciyuan.tv 1.0.5 / vc283，无广告 SDK 的 TV 变体）

`tv105.apk` 实测：4 个明文 dex（classes3 为 `com.ciyuan.tool.*` 业务代码，classes.dex 含 `com/ciyuan/tool/http/api/service/*` 旧接口与默认包类）；**没有任何广告 SDK、没有广告 loader**，TV UI（`com.ciyuan.tool.tv_ui.*`）也不读 `AppConfig.ads`/`HomeData.banners`，`AppConfig.AdConfig`/`AdRewardDialog*`/`AdSetting`/`ADFilterTool` 均无调用方（死代码）。广告侧只做兜底：`AppConfig.getAds()` 返回 `Collections.emptyList()`、`getAdConfig()` 返回 null、`HomeData.getBanners()` 返回 `emptyList()`。

收敛点（全在 `smali_classes3/com/ciyuan/tool/`）：
- VIP：`util/cache/UserCache.e()Z` / `f()Z` / `h(String)Z` 恒 true；`mvp/model/entity/UserInfo.vip()I`→1、`isVip()Z`→true、`getVip()Ljava/lang/Boolean;`→TRUE、`getExpire()`→`"2100-01-01"`（>2099 会显示「永久会员已激活」）、`getCollectionMax()I`→999999
- 积分锁 11111：`UserInfo.getScore()I`→`const v0, 11111`；`setScore(I)V`→`return-void`
- 更新检测：`AppConfig.getUpdateInfo()` 与 `BaseConfig.getVersion()` 返回 null（`TvSplashActivity$config$4` / `$requestConfig$2` 是唯一两处 postSticky `"UPDATE"` 的地方）；`TvMainActivity.update(UpdateInfo)V` 带 `@Subscriber(tag="UPDATE")`，**只在首条指令前插 `return-void`，保留注解**
- 登录自动领积分：TV 端没有签到 UI，但同一后端可用旧版接口 `/wx/addScore?type=WX_SIGN_IN`。新增接口 `com/ciyuan/tool/http/api/service/SignService`：
  ```smali
  .method public abstract a(Ljava/lang/String;)Lio/reactivex/rxjava3/core/Observable;
      .param p1    # Ljava/lang/String;
          .annotation runtime Lretrofit2/http/Query;
              value = "type"
          .end annotation
      .end param
      .annotation system Ldalvik/annotation/Signature;
          value = { "(", "Ljava/lang/String;", ")", "Lio/reactivex/rxjava3/core/Observable<", "Ljava/lang/Object;", ">;" }
      .end annotation
      .annotation runtime Lretrofit2/http/GET;
          value = "/wx/addScore"
      .end annotation
  .end method
  ```
  **Signature 泛型必须写**（Retrofit 的 RxJava3 adapter 会把返回值强转 `ParameterizedType`；raw Observable 会在 `create()` 抛异常）。调用 `UseCase.b(SignService.class)`（`com/zzjian/core/http/cases/base/UseCase`，与旧 `s9.a.b` 等价，会话头由 `BaseNetProvider` 用 `UserCache.m()` 自动加）。自行实现 `io.reactivex.rxjava3.core.Observer` 的 `AutoSign`，静态 `done` 保证一进程一次、整段 try/catch Throwable 兜底。
  挂钩点（4 处，`invoke-static {}, Lcom/ciyuan/tool/util/AutoSign;->run()V`）：
  - `tv_ui/TvLoginActivity$ContentComposable$3$1$2.n(UserInfo)V`（密码登录）、`$4$1$2.n`（注册）、`$5$1$2.n`（授权码登录）——都插在 `Intrinsics.g(...)` 之后
  - `tv_ui/TvMainActivity.onResume()` 里 `ApiUtils.c(...)` 之后（覆盖冷启动/旧登录态；AutoSign 内先 `UserCache.m()` 判空且 uid>0，`done` 才置位）
- 回装：只改 `smali_classes3` → `smali.Main assemble work/apk_out/smali_classes3 -o work/out/classes3.dex` → 用 zip 替换原包 `classes3.dex` + 去 META-INF 签名 → zipalign/apksigner。新类放 `smali_classes3` 即可，包名可跨 dex。
- 校验：dexdump 类数应从 9861→9863（+SignService +AutoSign）；对单类可拼 mini dex 再 baksmali 回读确认注解完整。

### ##12 补充（2026-12-17 复核）
- 次元TV 1.0.5 的本地会员判定收敛点只有 `UserCache.e()/f()/h()` + `UserInfo` getters；`UserInfo.isVip()` 全工程仅 `TvPlayerActivity` 1 处调用（传 `TvPlayerScreen` 的 z8→局部 z42，只决定倍速列表 `f28481h` 0.5/1.0/1.5 vs `f28482i` 0.5~3.0）。
- 播放页「线路N」= `animeDetail.getEpisodes()` 的第 N 组，`RightActionPanel` 里只显示 `"线路"+(idx+1)`，无会员判断；`AnimeDetail.getLines()` 没被任何地方读取。
- `TvPlayerActivity.b2(String)`（4K `quality_urls` 解析）：原逻辑 `optBoolean("isvip")!=false` 或 `optBoolean("locked")!=false` 直接跳过该条目（不管用户身份），再按 bitrate 选最高。要放行 VIP 清晰度：`:cond_3` 直接 `goto :cond_4`（替换 isvip/locked 两段判断）。注意本方法里 `goto` 目标 `:cond_4` 紧邻其后（10t 偏移够用）。
- 全包无任何客户端限速/带宽限制代码；播放卡顿只能来自服务端按真实账号下发的线路/地址。`session` 头 = Base64(uid)，会员态由服务端按账号判定。
