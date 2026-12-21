# React Native / Expo 包：改 JS bundle（不是改 smali）

> 适用：`aapt2 dump badging` 看到 `com.facebook.react` / Expo，`assets/index.android.bundle` 有 2~8MB，
> dex 里全是 RN 宿主代码、找不到业务逻辑和广告 SDK 调用。

## 判读

```bash
python scripts/rn_recon.py app.apk
```

- `index.android.bundle` 开头字节 `c6 1f bc 03` → **Hermes 字节码**（本文件流程不适用，需 hbctool/disassemble）
- 开头是 `var __BUNDLE_START_TIME__` / 含 `__d(function(` → Metro 打包的 **明文 JS**，可读可改
- 含 `_0x[0-9a-f]{6}\(0x` → **javascript-obfuscator** 混淆（字符串表 + 数组轮转 + 控制流平坦化）

## 一、先认清一件事

RN 包里没有「AdUtil」这类收敛点，而是：

| 逻辑 | 位置 |
|---|---|
| 网络层 | 一个模块把 `fetchGet/fetchPost/fetchSkipEc` 挂在一个对象 `U` 上，最后 `e["default"]=C` |
| 广告 | 通常是 `/advertise` 这类接口 + `Setting.info.float_ad` 之类字段 + AsyncStorage 本地缓存 |
| 会员/付费门禁 | 客户端只有 `if(album.is_aids && !album.purchased)` 这类一行判断，真正扣款在服务端 |
| 广告 UI | 独立组件，render 里 `createElement` 一个 Image/Video + 一个写着 `'AD'` 的 Text |

**收敛点就是那个网络模块**。在它尾部注入一个装饰器，比改十几处 UI 稳得多。

## 二、反混淆（决定后面能不能干活）

```bash
node scripts/rn_deob_bundle.js assets/index.android.bundle out/
# 产出 out/bundle_final.js（字符串已内联）、out/deltas.json、out/posmap.json
```

它做三件事（源码可读，改坏了先看这段）：

1. 按 `__d(function(` 切模块边界
2. 每个解码器 `function _0xXXX(a,b){var arr=_0xGGG();...}`：
   - 提取数组、取 getter、找紧跟其后的轮转 IIFE，拼成一段可 `vm.runInContext` 的代码直接把数组转正
   - 用真实函数枚举索引，得到 `idx → string`
3. 跑不起来的解码器（依赖外部变量）→ 用**词表 + 对象键一致性打分暴力枚举 delta**：
   ```
   score = Σ[ arr[(idx-d) % len] ∈ 已解出的全局词表 ? 5 : (对象里出现该 key ? 3 : 常用词 ? 1 : 0) ]
   ```
   取分数最高的 `d`。词表来自第一轮成功解出的字符串 —— 同一 App 里 key 是互相关联的，这一招几乎必中。

**验证**：`bundle_final.js` 里 `_0x[0-9a-f]+\(0x` 残留应为 0；能 grep 到 `/setting`、`API_XXX`、中文文案。

## 三、改 bundle 的两个硬前提

### 1. 位置映射（必须，否则补丁插错就白屏/闪退）

反混淆会改变长度，改完要能算回原包偏移：

```bash
# posmap.json 是 [[deobStart, newLen, origStart, origLen], ...]
node scripts/rn_patch_bundle.js --orig ... --deob ... --map ... --out ...
```

`deobToOrig(D)`：累加前面所有替换的长度差，命中段内直接取原起点。**符号别写反**（`D+shift` 而不是 `D-shift`）。
校验：从 `bundle_final.js` 取几处偏移，映射回去，原包对应位置应是同一段代码。

### 2. 语法闸门

```bash
node --check bundle_patched.js   # 必须过
```

插 `return null;` / 拼接字符串最容易漏分号或破坏 `},id,[deps]);` 结尾。

## 四、最有效的三种补丁

### A. 网络层装饰器（去广告 + 自动签到，一个点全包）

注入点：网络模块尾部、`e["default"]=C;` 之后。模板见 `references/rn-hook-template.js`。

```js
if(s.indexOf('/advertise')>=0){
  var fake={ok:true,status:200,json:function(){return Promise.resolve({code:200,data:{adv:[],ad_data:[]}})}};
  if(ok)ok({code:200,data:{adv:[],ad_data:[]}});   // 双保险：回调 + 返回假 Response
  return Promise.resolve(fake);
}
```

要点：
- **回调 + 返回值都要给**。有的调用方走 callback，有的 `await resp.json()`。
- **不要返回 `new Response('',{status:200})` 去拦内容接口**，空 body 会让解密/解析炸掉 → 白屏。
- 打日志别用 `console.log`（release 下不输出），见「六」。

### B. 清污响应数据（比拉黑接口耐操）

递归扫响应：数组里带 `adv_type / is_ad / ad_link / ad_url` 的条目删掉；
键名命中 `adv / adv_list / ad_data / float_ad / splash_top / pop1_list` 的一律置空。
**就地改数组**（`o.length=0; push(...)`），保持引用，redux 里的对象也会一起变干净。

### C. 让本地广告缓存失效（广告「删不掉」的常见真凶）

App 常把广告写进 AsyncStorage，下次直接用缓存不联网：

```js
// 伪代码：读缓存时比较 ad_version === g["ad_cache_version"]
```

对策：拿到 `/setting` 响应后把 `g["ad_cache_version"]` 改成随机值（并延迟再改一次，防止被 reducer 覆盖）。
缓存版本永不匹配 → 强制联网刷新 → 被 A 拦成空。

## 五、白屏陷阱（本次最大教训）

**症状**：进第二屏全白、无按钮、怎么点都不动。
**根因**：把某个路由页的 `render` 置成 `null`，而那一屏的**关闭按钮里才做跳转**
（`onClose = () => navigation.navigate("Splash")`）。render 一没，按钮没了、跳转也没了。

规则：
1. 对**路由页**（`props.route` / `navigation` / 在 `deps` 里被 navigator 引用）只能「不渲染 + 自动前进」，
   绝不能只置空 render。
2. 自动前进要**等条件就绪**（`g["api_host"]` 有值、`Setting.isLoading === false`），
   太早 `navigate` 会被目标页判定「没选线路」打回来 —— 现象是「点完又弹回上一屏」。
3. 兜底：`onClose()` 调完 700ms 还在（`this["_isMounted"] !== false`）就自己 `navigate(route)`。
4. 真正安全的置空对象是**纯浮层组件**：render 里只有广告图 + `'AD'` 角标、没有 `props.children`。

反过来，**白屏也是最好的诊断信号**：它几乎总是「某个请求被我搞坏了 / 某屏被我置空了」。

## 六、release 包怎么看运行时状态

`console.log` 在 release RN 里**不输出**，`logcat -s ReactNativeJS` 只能看到 `Running "xxx" with {...}`。

用原生 UI 当管道：

```js
var RN=null; try{RN=r(2);}catch(e){}            // 2 = react-native index（按包里的 id，见下）
var TO=RN && RN["ToastAndroid"];                 // 也可 r(398)["default"] 拿原生 Toast 模块
function T(m){try{TO.show(String(m).substring(0,70),0);}catch(e){}}

var LOGS=[];
function L(m){if(LOGS.length<64)LOGS.push(m);}
setTimeout(function(){ RN["Alert"]["alert"]('MODLOG',LOGS.join('\n'),[{text:'OK'}]); },8000);
```

- 模块 id 怎么找：`grep -o 'get Alert(){' bundle_final.js` 往前找 `__d(function(` 边界，尾行 `},2,[...]);` → id=2
- Alert 能贴几十行、可停留在屏幕上慢慢截图；Toast 只适合「确认装上了」。
- **调试完一定把 Alert 去掉再出包**，否则每 20 秒弹一次，用户没法用。
- 定位技巧：**在关键响应到达后 2 秒弹日志**（`if(path.indexOf('/chapter')>=0) setTimeout(dump,2500)`），
  比定时弹更准，能在你正想看的时刻把现场抓下来。

## 七、猜接口别靠名字（血的教训）

| 看着像 | 实际 |
|---|---|
| `/promote?page=0`（74KB） | **推荐内容页**，拦了直接白屏 |
| `/latest` `/forum` `/album` | 内容接口 |

不要用「响应的 base64 里出现 adv 字样」判断是不是广告接口 —— 密文里随机出现 `Adv` 是常态（我误判过两次）。
判断只能靠：**代码里谁在读这个响应、读的哪个字段**。

## 八、重打包 / 签名 / 装

```bash
bash scripts/rn_repack_sign.sh base.apk bundle_patched.js out.apk [workdir]
```

- 只换 `assets/index.android.bundle`，其余条目原样拷贝（`ZipInfo` 保留 `compress_type` / `date_time` / `external_attr`）
- 删掉 `META-INF/*.SF|*.RSA|*.MF` 再签名
- `zipalign -p -f 4` → `apksigner sign --v1 --v2`
- **不改签名不可能覆盖安装**；换签名必须卸载原版

## 九、装机/冒烟的现实问题

- 国产 ROM（小米/POCO/OPPO）弹「继续安装」确认框，`adb install` 会静默失败（只打一行空错误）：
  用 `scripts/autoinstall.sh`，它会一边装一边轮询 uiautomator 点掉确认框。
- 屏幕尺寸/布局会因广告占位变化，**每次点之前重新 `uiautomator dump` 取 bounds**，
  写死坐标会点在广告图上，然后误判成「点了没反应」。
- 多屏截图缩小后再看：`PIL` `thumbnail((400,900))`，原图 1260×2800 直接看会被压缩掉细节。
- 服务端会限流：反复刷详情/章节会返回 `500 Get 發生錯誤`，**重试一次**通常就好，别当成补丁打坏了。
