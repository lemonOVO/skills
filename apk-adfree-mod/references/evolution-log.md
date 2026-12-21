# 进化流水（append-only）

> 每次使用本 skill 后在这里追加一条；格式与规则见 `references/evolution.md`。
> 回写前先看这里最近的几条，避免重复踩坑。

## 2026-12-16 | 机制建立 | 结果：—
- 目标：建立自进化回写机制（pitfalls / 参考文档 / 工具台账 / 流水）
- 路线：—
- 收敛点：—
- 新坑：无
- 新知识：`references/evolution.md`（三桶规则 + 检查单 + 工具台账）
- 新工具：无
- 下次先看：收尾前跑 `evolution.md` 的收尾检查单，先 grep 去重再写入

## 2026-12-16 | com.ciyuan.tv 1.0.5 vc283 (tv105.apk) | 结果：成功（静态校验；无 adb 设备未真机冒烟）
- 目标：去广告、VIP/积分全部解锁、去更新检测、登录自动领积分、积分锁 11111
- 路线：smali（仅改 smali_classes3，单 dex 汇编后替换原包 classes3.dex）
- 收敛点：无广告 SDK（AppConfig.getAds/getAdConfig、HomeData.getBanners 兜底）；UserCache.e/f/h + UserInfo getters；AppConfig.getUpdateInfo/BaseConfig.getVersion/TvMainActivity.update；新增 SignService(/wx/addScore?type=WX_SIGN_IN)+AutoSign，挂 3 个登录回调+onResume
- 新坑：pitfalls #17（通用指令串做幂等检测误 skip）、#18（Git Bash 无 java，用绝对路径）
- 新知识：patch-recipes.md ##12（次元TV 结构、新增 Retrofit 接口须带 Signature 泛型、回装/校验法）
- 新工具：无（复用 apktool/jadx/dexdump/zipalign/apksigner；baksmali 回读校验新增接口注解）
- 下次先看：次元系 TV 包（com.ciyuan.tv）先确认有没有广告 SDK，别照搬手机版广告收敛点；更新检测只认 getUpdateInfo/getVersion 两处 postSticky
