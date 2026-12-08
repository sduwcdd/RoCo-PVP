# RoCo_PVP开发接力

## 当前目标与边界

维护Windows与安卓辅助工具。
项目不再开发AI训练。
复用现有统一HUD计算规则。
不得恢复保护版或另建计算规则。
保持技能槽位与隐藏信息隔离。
排位禁配不影响非排位或PVE。
实际观测技能不能因禁配而删除。
保留来源、规则身份与旧版本证据。
只对新错误执行必要的定向检查。
勿因接力而重复全量验收。

## 工作目录与源码

主目录：`F:\codex_workspace\roco_pvp`。
新材料、环境和缓存保存在F盘。
不要在日期目录另建项目副本。
GitHub源码：<https://github.com/sduwcdd/RoCo-PVP>。
主分支：`main`。
本轮应用源码提交：`5bdc98f`。
后续接力文档提交不改变应用代码。
CNB用于国内安装包与更新清单。
CNB地址：<https://cnb.cool/sduwcgg/roco-pvp>。
CNB不是完整源码镜像。

## 最新完成状态

Windows版本为`1.1.21`。
本机已经安装该版本。
安卓版本为`0.17.1-internal`。
安卓内部版本号为`25`。
两端共用快照`20261207T231521+0800`。
BWIKI声明版本为`s5-2026-12-03`。
数据含674个形态与608个技能。
阿布与超能阿布的速度种族值为90。
已同步鲨鱼家族的部分数值。
已加入9个陪伴阿布的形态及头像。
接入10个形态的11个排位禁配组合。
敌方技能查询默认启用排位筛选。
取消筛选可查询非排位完整技能池。
本轮未改变伤害公式或技能效果。

具体禁配：

- 阿布：火焰切割、花火。
- 水蓝蓝、波波拉、水灵：润泽。
- 上述三只的陪伴阿布形态：润泽。
- 烈钻鸟、长尾火鸟、火羽：幽灵爆发。

40项后端定向检查通过。
49项HUD界面检查通过。
Windows窗口及编译后端验证通过。
安卓APK构建及签名核对通过。
两端包内API均返回最新数据。
实际验证使用包内编译模块。
手机未连接，未做安卓实机验证。
新版规则尚未进行真实对局校准。

## 构建产物与身份

Windows构建身份：`20261207-bwiki-balance`。
安卓构建身份：`mobile-20261207-0171-bwiki`。

|产物|相对项目根目录的路径|
|---|---|
|Windows安装包|`dist/RocoPVP-20261207-bwiki-balance-installer/RocoPVP-Setup-1.1.21.exe`|
|安卓APK|`mobile/build/roco-mobile-android-internal-0.17.1.apk`|
|Windows构建记录|`artifacts/release_builds/20261207-bwiki-balance/build-report.json`|
|包内与安装验证|`artifacts/bwiki-balance-20261207/`|
|更新记录|`docs/verification/bwiki-balance-20261207.md`|

安装包SHA256：

```text
Windows: b99c545f7595b9cbc20f2c6effa89cb8f3199ff6907a4eb307ea16830ac47f5f
Android: 0cf57cecb1fa7ba5e502eaa91dab9084879f99a9f13b23fb8a0634f04c07c3cd
```

安卓包名为`cn.roco.mobile`。
覆盖安装必须沿用原签名。
签名证书SHA256：

```text
b6a6896a62a5d84a377b064e745f4d492d551e89272db10b26894aa2289b19f2
```

## 发布与续作入口

当前发布任务见`artifacts/publication-20261208/`。
两个平台已发布到GitHub和CNB。
公开更新清单与下载链接均验证通过。
最终记录为该目录的`publication-verification.json`。
下载检查读取了公开附件的开头部分。
未再次完整下载四个大文件。
完整哈希已与两站附件元数据核对。
旧记录中的`published:false`描述发布前状态。
应以本次远程核对记录为准。

GitHub下载：

- Windows：<https://github.com/sduwcdd/RoCo-PVP/releases/tag/v1.1.21>。
- 安卓：<https://github.com/sduwcdd/RoCo-PVP/releases/tag/android-v0.17.1-internal>。

CNB国内下载：

- Windows：<https://cnb.cool/sduwcgg/roco-pvp/-/releases/download/v1.1.21/RocoPVP-Setup-1.1.21.exe>。
- 安卓：<https://cnb.cool/sduwcgg/roco-pvp/-/releases/download/android-v0.17.1-internal/roco-mobile-android-internal-0.17.1.apk>。

两端优先读取CNB公开更新清单。
GitHub提供备用更新源。
Windows标签为`v1.1.21`。
安卓标签为`android-v0.17.1-internal`。
安卓仍按内部测试版发布。

发布脚本已存在，勿重复另写框架。
从项目根目录运行：

```powershell
$env:PYTHONUTF8='1'
$env:ANDROID_HOME='F:/Android/Sdk'
$env:JAVA_HOME='F:/Android/jdk-21'
.venv-release/Scripts/python.exe scripts/publish_app_update.py --build-id 20261207-bwiki-balance --notes-file artifacts/publication-20261208/windows-notes.md
.venv-release/Scripts/python.exe scripts/publish_mobile_update.py --apk mobile/build/roco-mobile-android-internal-0.17.1.apk --notes-file artifacts/publication-20261208/android-notes.md
.venv-release/Scripts/python.exe scripts/publish_cnb_updates.py --desktop-build-id 20261207-bwiki-balance --apk mobile/build/roco-mobile-android-internal-0.17.1.apk
```

先查远程记录，勿重复上传同一版本。
同名附件若哈希不同，应停止排查。
不得覆盖附件伪造版本兼容。

## 新设备与凭据

GitHub凭据由本机Git凭据管理器读取。
CNB令牌由脚本读取本机`cnb.txt`。
脚本也支持被忽略的`.env.cnb`。
安卓密钥位于`archive/android-signing/debug.keystore`。
签名初始化脚本位于同一目录。
文件名为`signing.init.gradle`。
这些私密文件未上传GitHub。
新设备必须私密迁移，不能仅靠clone。
不得输出令牌、密码或密钥内容。

## 关键代码与检查

- `scripts/snapshot_bwiki.py`：增量快照与禁配规范化。
- `lab/server.py`：完整学习池与禁配标注。
- `lab/live_damage.py`：假设技能的排位限制。
- `web/hud_duel.html`：排位筛选与试算。
- `web/lab.html`：图鉴禁配说明。
- `web/assets/roco/manifest.json`：图片来源。
- `tests/test_ranked_skill_bans.py`：组合限制与状态隔离。
- `tests/test_hud_duel.js`：筛选、搜索及PVE保留。
- `source-manifest.json`：源码与资源清单。

不要修改自动生成数据来绕过校验。
不要将内部模拟结果当作真实抓包。
不要把构建成功写成实机验证成功。

## 紧接着做什么

先读取本次最终发布核对记录。
确认四个远程版本与更新清单一致。
若发布均完成，无需重复发布。
后续首要工作是安卓实机验证。
再结合真实新版对局核对预测。
手机未连接时，明确保留待核实项。
