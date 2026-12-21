# 加固包脱壳（PCVS / 自定义 native loader 系列）

## 判断加固

- `classes.dex` 只有 9~20KB，类名像 `com/xxx/tools/ToolsHostEntry`、`attachBaseContext` 是 `native`
- `lib/<abi>/lib<vendor>.so` 体积 300KB~1MB，且 `assets/` 下有成组的 `.data` / `.czl` 载荷
- 载荷文件头 4 字节是自定义 magic（如 `PCVS`），整体高熵（zlib/AES 加密）

## 结论优先

**先别急着拆。** 见 `pitfalls.md` 第 2 条：大多数壳除了脱 dex，还注入字符串表/资源代理。拆壳后 App 可能「能启动但不可用」。

只有当「不脱壳就没法改」时（例如壳把整个 app dex 加密，静态工具看不到业务代码）才走下面流程；脱壳后**回到原包附加 dex 的路线**，而不是替换壳。

## 同 App 新版本：直接复用上一版脱壳脚本（实测 30 秒出 7 个 dex）

同壳（PCVS / 自由盾）同 App 升级版本时，载荷文件名（`assets/<随机名>/idx*.data`）每次构建都会变，但 native loader 与算法不变，**上一版的 `emu.py` + `elf.py` + `run1.py` 换个 APK 路径就能跑**：

1. 在历史 workspace 里找 `work/emu.py`、`work/elf.py`、`work/run1.py`，拷到新 workspace 的 `work/`
2. 把新 APK 的 `lib/arm64-v8a/libciyuansec.so` 解到 `work/apk_out/lib/arm64-v8a/`（`run1.py` 里的 `Guest(...)` 路径）
3. `run1.py` 里只有 `g.load_assets(r'C:/.../base.apk')` 需要改成新 APK 路径；cwd 必须是 workspace 根（脚本里写死 `work/dec_*.bin`、`work/emu.log`）
4. `python work/run1.py`，约 20~60 秒，`work/dec_<len>.bin` 就是解密后的 zlib 流（开头 `78da`）
5. 切 dex：`zlib.decompress(dec)` → 扫 `b'dex\n0'` 的偏移（明文容器头部有 0x16 字节前缀，别从 0 切）→ 每个偏移处读 `+0x20` 的 `file_size` 切出 dex，写 `work/dex/classesN.dex`
6. 验证：magic 数 = dex 数，`dexdump -f` 每个都能解析

依赖：`pip install unicorn pycryptodome`（换机器/新 python 时 prior 环境不一定还在；`emu.py` 不依赖设备，不需要 adb/真机）。

## 静态推断密钥（通常失败，但值得 10 分钟）

1. `llvm-objdump -d lib<vendor>.so`，找 `RegisterNatives` 的方法表，定位 `attachBaseContext`/`onCreate` 的 native 实现
2. 顺着调用找 `AES/GCM/NoPadding`、`Cipher.getInstance`、`SecretKeySpec`、`MessageDigest.getInstance("SHA-256")` 的字符串引用（注意壳常做 XOR 混淆：`c ^ (i*13-45)` 这类逐字节变形，解一遍就能读）
3. 常见派生：`key = SHA256(内置32字节 + 载荷头16字节)`，`iv = key[:12]`，跑一遍全量候选（所有位移的 16/24/32 字节窗口 + md5/sha1/sha256 组合）验证 `plaintext[:4] in (dex\n, PK, 0x78 0x9c)`

命中率不高：密钥常常来自运行时状态（设备指纹、文件长度、native 计算的 hash）。

## 动态执行（推荐）：模拟跑 native loader

思路：不逆向算法，直接把 `.so` 当 ARM64 程序跑起来，让它自己算，我们只记录它调用了什么。

用 `unicorn` + 手写 JNI 桩：

1. `mem_map` 各 PT_LOAD 段，写 `p_vaddr` 偏移；栈 / 堆 / JNI 函数表各开一块
2. 伪造 `JNIEnv*`（一张函数指针表，每一项指向「记录参数后返回」的 stub），实现 `FindClass` `GetMethodID` `CallXxxMethod(V)` `NewByteArray` `SetByteArrayRegion` `AAssetManager_open/read` 等
3. 调 `JNI_OnLoad` → `RegisterNatives` → 调 `attachBaseContext`
4. 桩里把 `Cipher.init(mode, key, spec)` 的 **key 字节、IV、算法** 打印出来；把 `doFinal` 的入参/出参完整 dump
5. 拿到 key/IV 后，用 pycryptodome 在 Python 里脱密：`AES-GCM`（末尾 16 字节是 tag）→ 明文常是 `zlib` 流 → `zlib.decompress`

踩过的细节：
- ARM64 调用约定：`invoke-XMethodV` 的第 4 参是 `va_list` 指针，结构是 `{stack, gr_top, vr_top, gr_offs}`，按 `gr_offs` 从 `gr_top` 取参数
- 返回后要手动 `x0 = ret`、`pc = lr`，否则会掉进 stub 的 `ret` 里死循环
- `AAssetManager_open` 要按 assets 名返回内存里的字节，`AAsset_read` 要维护偏移
- 载荷容器可能是「多个 dex 顺序拼接」也可能是「长度前缀表」，先扫 `dex\n035` 的 magic 再读偏移 `0x20` 的 `file_size` 切分最稳

## 兜底方案

- **Frida**：`frida -U -f <pkg> -l dump.js`，hook `DexFile.loadDex` / `OpenMemory` / `ClassLoader`，直接把明文 dex 写到 `/sdcard`
- **BlackDex / dumpDex 类工具**：一键脱常见壳，兼容性看壳版本
- 拿到明文 dex 后：`dexdump -f` 验证 magic 与类数，再 `apktool d -r` 出 smali 做静态修改

## 脱壳之后

不要替换壳 dex、不要改 manifest 的 application。回到：

```bash
python scripts/repack_append_dex.py base.apk out.apk <补丁dex...>
```

原包保持原样，补丁 dex 附加即可；壳继续负责它该负责的注入，App 才完整可用。
