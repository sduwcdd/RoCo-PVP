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
Windows 1.1.23 源码提交为 `38f6080`。
安卓 0.18.1-internal 源码提交为 `732a2ec`。
安装版读取打包版本号。
开发版版本字段在发布记录提交中同步。
CNB用于国内安装包与更新清单。
CNB地址：<https://cnb.cool/sduwcgg/roco-pvp>。
CNB不是完整源码镜像。

## 12月21日 安卓连续对局修复

已发布 0.18.1-internal，版本号 27。
构建编号为 `mobile-20261221-0181-pvp`。
[安卓安装包](../mobile/build/roco-mobile-android-internal-0.18.1.apk)
沿用原签名，含12月14日的共享技能修复。
CNB 和 GitHub 均已发布安卓内测版。
[国内下载](https://cnb.cool/sduwcgg/roco-pvp/-/releases/download/android-v0.18.1-internal/roco-mobile-android-internal-0.18.1.apk) · [GitHub 下载](https://github.com/sduwcdd/RoCo-PVP/releases/download/android-v0.18.1-internal/roco-mobile-android-internal-0.18.1.apk)
两站安装包大小及哈希均与本地一致。
公开更新清单与下载开头1024字节已核对。
两份清单换行符不同，字段内容一致。
[发布验证记录](../artifacts/publication-20261221/publication-verification.json)
未安装，未改动 Windows 发布。

模拟结算含未知字段时，旧版拒收次局。
现将完整消息的解析异常隔离到本局。
清掉失效面板和待显示的旧出招。
收到下一局有效开场后自动恢复。
旧连接的迟到结算和关闭不再清空新局。
失去数据边界、解密失败或队列溢出仍暂停。
未取得用户当次报错的具体分类。

后端36项和界面75项定向检查通过。
用安装包内模块回放三局合成事件。
已核查面板接口、页面和安装包签名。
真实对局与安卓手机仍待验证。
构建临时输入留在 `.tmp/private-android-0181/`。
旧版构建缓存位于 `.tmp/generated-before-0181/`。
两者均不提交，也不随安装包分发。

## 12月14日 Windows 正式发布

Windows 1.1.23 已发布至 GitHub 和 CNB。
未在本机安装本次更新。
构建编号为 `20261214-panel`。
[国内安装包](https://cnb.cool/sduwcgg/roco-pvp/-/releases/download/v1.1.23/RocoPVP-Setup-1.1.23.exe) · [GitHub 安装包](https://github.com/sduwcdd/RoCo-PVP/releases/download/v1.1.23/RocoPVP-Setup-1.1.23.exe)
沿用原构建方式，未签名。
面板调整了标题栏、六维、技能和回合记录。
默认按 Ctrl+Shift 加 F8、F9、F10。
依次切换穿透、恢复位置、关闭面板。
打开面板时逐项注册，冲突时提示并试备用键。
以控制台列出的实际按键为准。

助手启动的中继由系统分配端口。
先核对进程、实例与健康响应。
后台只读取已确认的本机中继。
中继断开时仍可停止自有采集。
外部中继须支持新版身份标识。
旧版无标识的中继不会被自动复用。

86 项前端及 76 项后端定向检查通过。
实测默认键可注册，占用 F8 组合后切换至 F5 组合。
其他软件占用 8765 时，助手拒绝误连。
包内服务接收了独立中继的模拟事件。
控制台及三个悬浮窗口启动检查通过。
未验证新包的提权采集或真实对局。
安卓未重新构建。共享面板需后续实机核验。

## 12月13日已发布版本

Windows版本为`1.1.22`。
该次仅发布，未在发布流程中安装。
安卓版本为`0.18.0-internal`。
安卓内部版本号为`26`。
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

Windows 已移除对战工作台。
主界面直接打开悬浮面板。
发布版不提供图鉴页面和整库接口。
仅源码开发环境保留 /dex 图鉴。
安卓底部为连接、对战、附近。

同乘对应 PetData.speciality_id 的 402。
历史抓包有 83 条报文解出了 402。
精灵资料和登录回包均包含实证。
本地对局库 194 局的开场包均无此字段。
禁止用资料库、结算或种族回填敌方特长。
早期双方同乘截图是写入 402 的构造数据。

61 项后端定向检查通过。
188 项前端检查通过。
独立 Java 转发检查通过。
打包桌面应用窗口和两端包内接口通过。
安卓沿用原签名，版本号为 26。
未安装新版，安卓实机和真实对局待验证。

## 构建产物与身份

Windows构建身份：`20261214-panel`。
安卓构建身份：`mobile-20261221-0181-pvp`。

|产物|相对项目根目录的路径|
|---|---|
|Windows安装包|`dist/RocoPVP-20261214-panel-installer/RocoPVP-Setup-1.1.23.exe`|
|安卓APK|`mobile/build/roco-mobile-android-internal-0.18.1.apk`|
|Windows构建记录|`artifacts/release_builds/20261214-panel/build-report.json`|
|Windows 发布验证|`artifacts/publication-20261214/`|
|12月13日两端验证|`artifacts/publication-20261213/`|
|更新记录|`docs/verification/hud-20261213.md`|

安装包SHA256：

```text
Windows: 24f42d5ab6e3e055ce63ffbaaf86111ada49cbf6219cd480cd0e0b6b06b9b34a
Android: b90ff3c84dc5cbfbd8995207c513e0207706d28b721aa3e93d2c84449e33a2dc
```

安卓包名为`cn.roco.mobile`。
覆盖安装必须沿用原签名。
签名证书SHA256：

```text
b6a6896a62a5d84a377b064e745f4d492d551e89272db10b26894aa2289b19f2
```

## 发布与续作入口

Windows 发布记录见 `artifacts/publication-20261214/`。
安卓发布记录见 `artifacts/publication-20261221/`。
两个平台已发布到GitHub和CNB。
公开更新清单与下载链接均验证通过。
最终记录为各目录的`publication-verification.json`。
下载检查读取了公开附件的开头部分。
本轮未完整重下两个站点的安装包。
完整哈希已与两站附件元数据核对。
旧记录中的`published:false`描述发布前状态。
应以本次远程核对记录为准。

GitHub下载：

- Windows：<https://github.com/sduwcdd/RoCo-PVP/releases/tag/v1.1.23>。
- 安卓：<https://github.com/sduwcdd/RoCo-PVP/releases/tag/android-v0.18.1-internal>。

CNB国内下载：

- Windows：<https://cnb.cool/sduwcgg/roco-pvp/-/releases/download/v1.1.23/RocoPVP-Setup-1.1.23.exe>。
- 安卓：<https://cnb.cool/sduwcgg/roco-pvp/-/releases/download/android-v0.18.1-internal/roco-mobile-android-internal-0.18.1.apk>。

两端优先读取CNB公开更新清单。
GitHub提供备用更新源。
Windows标签为`v1.1.23`。
安卓标签为`android-v0.18.1-internal`。
安卓仍按内部测试版发布。

发布脚本已存在，勿重复另写框架。
以下为已执行的命令，勿重复发布。

```powershell
$env:PYTHONUTF8='1'
$env:ANDROID_HOME='F:/Android/Sdk'
$env:JAVA_HOME='F:/Android/jdk-21'
.venv-release/Scripts/python.exe scripts/publish_app_update.py --build-id 20261214-panel --notes-file artifacts/publication-20261214/windows-notes.md
.venv-release/Scripts/python.exe scripts/publish_mobile_update.py --apk mobile/build/roco-mobile-android-internal-0.18.1.apk --notes-file artifacts/publication-20261221/android-notes.md
.venv-release/Scripts/python.exe scripts/publish_cnb_updates.py --desktop-build-id 20261214-panel
.venv-release/Scripts/python.exe scripts/publish_cnb_updates.py --apk mobile/build/roco-mobile-android-internal-0.18.1.apk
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
- `web/lab.html`：开发环境图鉴与禁配说明。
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
