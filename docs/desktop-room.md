# W8 系统桌面与生活壁纸

设计修订 6，2026-12-04。接入服务和角色运行器承载一个角色、一个连续生活世界。核心与两种桌面插件通过同一个包发布，首次只启用桌宠。两个插件可独立开关、卸载和重装。Windows 首版随活动更新系统壁纸，保留后续连续动画接口。 [项目基线修订 9](../schemas/project-baseline.v1.json) · [核心实施状态](core-readiness.md)

已确认 W8-D01 A、W8-D02 A、W8-D03 A。B、C 的升级条件及共用接口见 [W8 调研、决策与开工验收](desktop-room-review.md)。

## 同一条生活，两种呈现

| 表面 | 用户会看到什么 | 交互 |
| --- | --- | --- |
| 桌宠 | 透明角色直接在真实桌面活动。正面待机、走路、看书、用餐等使用角色动画和必要的小道具。系统桌面即桌宠的空间。 | 点击角色打开互动面板，拖动移动桌宠，透明区域把点击交给底下程序。气泡不抢输入焦点。 |
| 生活壁纸 | 沿用原先的场景和生活轨迹样式，在图标后根据实际提交的活动、睡眠与世界时间呈现。 | 壁纸无焦点播放。托盘管理开关、动效和退出恢复。 |

角色正在煮面时，桌宠用简洁动画表达，壁纸按原轨迹样式呈现厨房角落。切换显示器或重连时按最新有效快照归位。两个插件共享核心的一次决策与一次提交。 [插件开关与轨迹接口](presentation-plugins.md)

## 从 TooDesktop 借鉴什么

审阅 [TooDesktop 开源版](https://github.com/tootxxg-crypto/TooDesktop/tree/dffba6b0cc2dab03d331871de48d8e7b049f0bea)，对应提交 `dffba6b`。仓库显示这是 Windows 应用，主程序使用 Electron，原生部件处理桌面集成。实际评审基于公开源码和契约，桌面实机可行性由 W8 原型验证。

| 参考点 | 借鉴方式 |
| --- | --- |
| [桌面宿主进程](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/docs/contracts/desktop-host-v1.md) | 将桌面嵌入、媒体和 Explorer 的故障域隔离在本机宿主。宿主异常后可单独停用、重连和恢复，核心运行器继续处理作息及收件。 |
| [互动入口](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/docs/contracts/desktop-interaction-v1.md) | 桌面角色可充当入口，引导用户打开普通聊天面板。输入焦点交给聊天窗口。 |
| [壁纸与事件契约](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/docs/contracts/wallpaper-v1.md) | 切换时先准备素材和画面，得到本机确认后记录成功。挂载失败时恢复用户原有系统壁纸，托盘显示原因。 |
| [项目素材说明](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/README.md) 与 [MIT 许可](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/LICENSE) | 桌宠、房间、声音使用我们自己的素材或独立授权素材。若后续复用它的 MIT 代码，发版时保留原版权及许可声明，逐项核对第三方组件。图零零角色素材由上游单独保留权利。 |

| 方案 | 取舍 |
| --- | --- |
| A．独立桌面插件与平台宿主，已选 | 桌宠透明窗与壁纸场景分别适配，沿用已确认的角色投影和账号隔离。Electron 的无边框、穿透和焦点行为另做平台验证。 |
| B．将 TooDesktop 作为外部播放宿主 | 可加速 Windows 媒体原型，先验证版本化桥接、退出恢复和自身素材。第三方安装与更新增加维护成本，桌面壁纸仍需按平台适配。 |
| C．以 TooDesktop 为项目底座 | 能获得更多现成 Windows 体验，也会一并承担它的助手、记忆、打包链和平台绑定。对当前已有独立核心与三平台发布目标，改造和验收成本高。 |

## 核心、客户端与电脑能力

两种插件使用 `/v1/characters/{character_id}/life`，在同一读快照取得 `character_id`、`state_revision`、世界时间、活动和轨迹游标。动作素材缺失时可用通用姿势，已提交活动名称和证据仍来自核心。离线显示最后同步状态。重连从游标继续，失效时重新取快照。若插件授权撤回，桌面客户端会关闭该显示面并清掉旧画面。 [生活投影语义](presentation-plugins.md)

两种展示共享随包的 Electron 程序和场景素材，启用后各自启动宿主。关闭任一个插件时，另一个宿主无需重启。桌面总开关保存到角色配置，关闭后核心和聊天继续运行。桌面管理既可以从托盘打开，也可以直接进入本机设置页。 [合包和桌面开关](../packaging/RELEASE.md)

核心确认角色活动，宿主确认画面是否实际挂载。计划中的本机回执至少包含 `host_id`、`surface_id`、`host_generation`、`state_revision` 和关联请求 ID。当前画面对齐最新代次。互动面板使用聊天自己的权限与会话，桌宠和壁纸各持一条只读连接。

把电脑作为房间分成两个级别。

- **房间呈现**使用默认窗体与托盘交互。全屏场景、锁屏和电池策略只需要本机布尔状态，本机处理即可。角色在壁纸里「玩手机」等活动使用虚拟房间的回执。
- **本机工作区**由用户为角色选定独立目录和明确授权的应用。后续可先支持保存一份项目笔记或确认已启动内置小游戏。工具执行结果才算真实电脑活动。屏幕、资料和应用操作各有独立权限与开关，默认关闭。授权失效、设备锁屏或宿主旧代次时停止提交新的本机动作。

## W8 开发顺序

| 阶段 | 实现目标 | 交付边界 |
| --- | --- | --- |
| 核心先行 | 完成 W1–W7 的合成验收及插件开关、轨迹和恢复能力。 | 核心可在两个展示插件都关闭时跑完整轨迹。 |
| W8.1 系统桌面桌宠 | 核心验收以后，Windows 先验证透明桌面叠层、点击互动、拖动、隐显和输入穿透。 | 桌宠显示最新生活状态，独立互动面板只在显式点击后打开。 |
| W8.2 生活壁纸 | Windows 先按已提交的活动和昼夜更新系统图片，继续按平台验证显示器切换与恢复。 | 托盘单独启用，按显示器恢复。可进一步增加图标后的连续动画。 [Windows 操作与验收](windows-wallpaper.md) |
| W8.3 电脑工作区与其他系统 | 在前两项通过后验证授予目录及一个能核实的本机动作，覆盖 macOS 两种架构和已验证的 Linux 桌面环境。 | 能力按各平台验收开放。聚焦和多空间行为参考 [AppKit](https://developer.apple.com/documentation/appkit/nswindow/collectionbehavior-swift.struct/canjoinallspaces) 和 [Electron 窗体接口](https://www.electronjs.org/docs/latest/api/browser-window/)。 |

Windows 的 [IDesktopWallpaper 接口](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-idesktopwallpaper-setwallpaper)用于设置壁纸图片。动态绘制另行评估宿主或本地播放适配。桌宠使用 Electron 透明窗口及素材像素命中，用光标位置切换穿透，角色表情与动作独立于后台运行。Electron 已加入桌面客户端，隔离并限制渲染器的文件与进程权限。 [Electron 窗体交互](https://www.electronjs.org/docs/latest/tutorial/custom-window-interactions) · [Electron 沙箱](https://www.electronjs.org/docs/latest/tutorial/sandbox)

## 当前效果

壁纸预览显示同一条生活投影。下图由预览渲染器读取本地运行器提交的游戏状态生成，角色与障碍对应观测台的同一帧。Windows 系统壁纸在托盘独立启动，默认保持用户原背景。 [同帧观测台](room-behavior.md) · [安装与演练](../clients/desktop/README.md)

![生活壁纸预览的本地实际画面](images/wallpaper-preview.png)

![默认 Makotsu 正面待机，透明桌宠渲染](images/desktop-pet.png)

## 验收与资源消耗

| 用例 | 可检查的通过条件 |
| --- | --- |
| W8-T01 两种表面同一个人 | 重放两天生活夹具，桌宠和壁纸在匹配的 `state_revision` 上显示相同活动。切换 20 次，核心活动和决策计数与没有桌面客户端时一致。中途断线重连，游标过期也能恢复到当前房间状态。 |
| W8-T02 桌宠可避让 | 在真实 Windows 上验证拖动、多 DPI 显示与全屏回避。点击透明区域事件交给下方应用。主动气泡不会抢走输入焦点，显式打开的聊天面板可输入。显示器移除后入口仍可找回。 |
| W8-T03 壁纸能退出 | 覆盖正常退出、宿主进程崩溃、Explorer 重启、显示器断开和运行中用户手动换壁纸。应用恢复自己改变的空间和显示设置，保留用户后来更改的壁纸，核心继续运行。 |
| W8-T04 操作有证据 | 开始一个授权目录内的笔记任务或小游戏，已完成操作带回执。授权撤回和旧代次下的操作被拒。模拟姿势、计划、已显示场景、实际本机执行在日志中分开。 |
| W8-T05 性能与平台 | 同一台设备重放 30 分钟空闲、活动与全屏场景。显示、插帧、重连、播放和隐藏各路径新增的模型请求为 0。隐藏或锁屏后连续 60 秒无主动动画帧。统计每平台 CPU、GPU、内存与状态到首帧的 P95，再冻结稳定发布预算。 |

## 参考资料

1. TooDesktop contributors. (2026). [TooDesktop 开源版](https://github.com/tootxxg-crypto/TooDesktop/tree/dffba6b0cc2dab03d331871de48d8e7b049f0bea)。源代码，提交 `dffba6b`。相关契约和许可在引用处链接。
2. Microsoft. (2024). [IDesktopWallpaper::SetWallpaper](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-idesktopwallpaper-setwallpaper)。Win32 API 文档。
3. Electron. [BrowserWindow](https://www.electronjs.org/docs/latest/api/browser-window/)、[Custom Window Interactions](https://www.electronjs.org/docs/latest/tutorial/custom-window-interactions) 与 [Process Sandboxing](https://www.electronjs.org/docs/latest/tutorial/sandbox)。官方开发文档。
4. Apple. [NSWindow.CollectionBehavior.canJoinAllSpaces](https://developer.apple.com/documentation/appkit/nswindow/collectionbehavior-swift.struct/canjoinallspaces)。AppKit 文档。
