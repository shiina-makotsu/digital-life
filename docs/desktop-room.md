# W8 电脑作为房间

设计修订 2，2026-12-04。W8 三项推荐决策已确认，W8.1 进入桌面客户端试用。适配基线为 Digital Life v0.2.0，保留一个角色、一个连续房间，以及接入服务与角色运行器两个核心入口。桌宠和动态壁纸是同一房间的两个显示表面。

已确认 W8-D01 A、W8-D02 A、W8-D03 A。B、C 的升级条件及共用接口见 [W8 调研、决策与开工验收](desktop-room-review.md)。

## 同一个房间，两种呈现

| 表面 | 用户会看到什么 | 交互 |
| --- | --- | --- |
| 桌宠 | 角色待在屏幕工作区的一角。看书、忙项目、吃饭和睡觉时，用当前活动对应的动作或小道具表现。 | 主动点角色才打开聊天面板。支持拖动、暂时隐藏和输入穿透。主动招呼先用不会抢焦点的气泡。 |
| 动态壁纸 | 同一个房间呈现在桌面图标后面。角色在电脑桌、床、厨房角落之间移动，房间光线随世界时间变化。 | 壁纸本身走无焦点播放。托盘或桌宠入口用于打开房间详情、调节动态效果和退出壁纸。 |
| 普通房间窗口 | 在桌面嵌入不可用时，我们仍能打开同一个房间、聊天、查看活动证据。 | 使用普通系统窗口，展示当前桌面能力与后台状态。 |

角色正在煮面时，桌宠可以缩成小图标，壁纸显示厨房角落的准备过程。关掉桌宠、切换显示器或重连时，两个表面都按快照回到当前进度。两种呈现可以独立开关。同时显示时共享同一活动版本，两边不会各自开始新的一锅泡面。

## 从 TooDesktop 借鉴什么

审阅 [TooDesktop 开源版](https://github.com/tootxxg-crypto/TooDesktop/tree/dffba6b0cc2dab03d331871de48d8e7b049f0bea)，对应提交 `dffba6b`。仓库显示这是 Windows 应用，主程序使用 Electron，原生部件处理桌面集成。实际评审基于公开源码和契约，桌面实机可行性由 W8 原型验证。

| 参考点 | 借鉴方式 |
| --- | --- |
| [桌面宿主进程](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/docs/contracts/desktop-host-v1.md) | 将桌面嵌入、媒体和 Explorer 的故障域隔离在本机宿主。宿主异常后可单独停用、重连和恢复，核心运行器继续处理作息及收件。 |
| [互动入口](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/docs/contracts/desktop-interaction-v1.md) | 桌面角色可充当入口，引导用户打开普通聊天面板。输入焦点交给聊天窗口。 |
| [壁纸与事件契约](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/docs/contracts/wallpaper-v1.md) | 切换时先准备素材和画面，得到本机确认后再记录成功。保留原有壁纸状态和恢复动作。壁纸层挂载失败时，回到普通房间窗口。 |
| [项目素材说明](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/README.md) 与 [MIT 许可](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/LICENSE) | 桌宠、房间、声音使用我们自己的素材或独立授权素材。若后续复用它的 MIT 代码，发版时保留原版权及许可声明，逐项核对第三方组件。图零零角色素材由上游单独保留权利。 |

| 方案 | 取舍 |
| --- | --- |
| A．独立桌面客户端与平台宿主，推荐 | 先用可复用的 Web 房间视图跑通，再用 Electron 对透明、无边框、穿透和输入焦点做小型实机原型。Windows 壁纸另接宿主。现有角色运行器、账号与持久化接口可直接沿用。 |
| B．将 TooDesktop 作为外部播放宿主 | 可加速 Windows 媒体原型，先验证版本化桥接、退出恢复和自身素材。第三方安装与更新增加维护成本，桌面壁纸仍需按平台适配。 |
| C．以 TooDesktop 为项目底座 | 能获得更多现成 Windows 体验，也会一并承担它的助手、记忆、打包链和平台绑定。对当前已有独立核心与三平台发布目标，改造和验收成本高。 |

## 核心、客户端与电脑能力

桌面客户端从原有状态快照和 SSE 读取 `character_id`、`state_revision`、世界时间、活动和当前事件游标。展示所用的 `room_id` 由客户端的单房间映射提供。动作、姿势和音效走本地规则。动作资产缺失时用通用姿势，并保留原来的活动名称及证据。运行器离线时显示最后同步时间和离线状态。重连从游标继续，游标失效时先重新取快照，然后再订阅。

桌面宿主走版本化本机接口，渲染层只拿展示所需状态和已授权用户操作。核心确认角色的活动，宿主确认桌面确实显示或执行了什么。计划中的观察和回执至少包含 `host_id`、`surface_id`、`host_generation`、`state_revision` 和关联请求 ID。已确认的旧运行代次只作诊断，当前画面对齐最新代次。第一阶段沿用已有 HTTP、SSE 能力。需要新增的本机聊天、壁纸和工作区操作另行定义接口，验收前保持待实现状态。

把电脑作为房间分成两个级别。

- **房间呈现**使用默认窗体与托盘交互。全屏场景、锁屏和电池策略只需要本机布尔状态，本机处理即可。角色在壁纸里「玩手机」等活动使用虚拟房间的回执。
- **本机工作区**由用户为角色选定独立目录和明确授权的应用。后续可先支持保存一份项目笔记或确认已启动内置小游戏。工具执行结果才算真实电脑活动。屏幕、资料和应用操作各有独立权限与开关，默认关闭。授权失效、设备锁屏或宿主旧代次时停止提交新的本机动作。

## W8 开发顺序

| 阶段 | 实现目标 | 交付边界 |
| --- | --- | --- |
| W8.1 同一房间的 Windows 桌宠 | Windows 11 x64，先做单屏、设定的本地角色、透明窗体、静音托盘、拖动、隐显、气泡与用户点击后打开的聊天面板。 | 桌宠挂载原有房间与在线状态。没有新来信时也能看到角色按现有作息换活动。其他系统先沿用普通房间窗口。 |
| W8.2 Windows 动态壁纸 | Windows 探针验证桌面图标层、Explorer 重启、多屏 DPI 与回退。用独立宿主投放同一房间视图，支持减少动效和显式退出。 | 只有实机验证可恢复的嵌入方案可进入稳定发布。失败时显示可用的普通房间窗口。原桌面设置按本次实际修改恢复。 |
| W8.3 电脑工作区与其他系统 | 先打通授权目录和一个可核对的本机动作。同时以 macOS Apple Silicon、macOS Intel 和 Linux 的经验证桌面环境为目标扩展桌宠。 | macOS 桌面窗口能力按 [AppKit 官方说明](https://developer.apple.com/documentation/appkit/nswindow/collectionbehavior-swift.struct/canjoinallspaces)验证 Spaces 和焦点。Linux 单列 X11 与 Wayland，按 [Electron 窗体能力文档](https://www.electronjs.org/docs/latest/api/browser-window/)和实际桌面环境验证。macOS 和 Linux 壁纸单独评估，未通过相应原生验收时交付普通房间窗口。 |

Windows 的 [IDesktopWallpaper 接口](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-idesktopwallpaper-setwallpaper)用于设置壁纸图片。动态绘制另行评估宿主或本地播放适配。桌宠的无边框、输入穿透和进程隔离原型参考 [Electron 窗体交互文档](https://www.electronjs.org/docs/latest/tutorial/custom-window-interactions)和 [Electron 沙箱文档](https://www.electronjs.org/docs/latest/tutorial/sandbox)。上述库和宿主尚未引入当前项目的依赖。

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
