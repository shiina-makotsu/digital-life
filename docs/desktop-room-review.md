# W8 桌面房间调研、决策与开工验收

设计修订 6，2026-12-04。W8-D01 A、W8-D02 A、W8-D03 A 作为平台适配路线，预留 B、C 升级边界。核心和桌面同包发布，首次只启用桌宠。生活壁纸按原场景投影，Windows 系统更换需另行开启。 [现行设计与验收状态](desktop-room.md) · [Windows 壁纸与恢复](windows-wallpaper.md) · [项目基线](../schemas/project-baseline.v1.json)

## 一、GitHub 调研与采用边界

核对了仓库默认分支、许可证、README 和与本方案直接相关的技术契约。表中「借鉴」指设计或原型对照。项目能力来自公开资料，适配效果以独立原型和实机验收为准。

| 项目 | 已核对的实现 | 对本项目的决定 |
| --- | --- | --- |
| [TooDesktop](https://github.com/tootxxg-crypto/TooDesktop/tree/dffba6b0cc2dab03d331871de48d8e7b049f0bea) · MIT | Windows 桌面宿主与主程序隔离，聊天使用独立普通窗口，壁纸播放有确认与恢复边界。 | 采用进程隔离、显式输入焦点和可恢复切换的设计。保留自己的生活引擎与素材。 [桌面宿主契约](https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/docs/contracts/desktop-host-v1.md) |
| [Project AIRI](https://github.com/moeru-ai/airi/tree/200e19aa68880bcc2683ba0431333bda98f05cc0) · MIT | Electron 的 Stage Tamagotchi 和 Web 端共享角色展示。桌面工具有会话级策略，IPC 可核验窗口来源。 | 借鉴同一角色场景跨窗口复用、受控本机服务和独立聊天面板。我们为首版本机操作设置明确授权入口。音视频、模型下载与 Agent 工具链留作独立模块参考。 [Stage Tamagotchi 文档](https://github.com/moeru-ai/airi/blob/200e19aa68880bcc2683ba0431333bda98f05cc0/apps/stage-tamagotchi/README.md) |
| [VPet](https://github.com/LorisYounger/VPet/tree/53b8c818f954b5a37c706af66b29d92d79ace009) · Apache-2.0 | Windows WPF 桌宠的生命周期、显示动画和可扩展素材分层，支持不同情绪与动画段。动画单列授权。 | 采用状态驱动的进入、循环、退出和通用回退。首版使用原创或授权二维素材。WPF 仅用于 Windows 技术对照。 [实现与动画授权](https://github.com/LorisYounger/VPet/blob/53b8c818f954b5a37c706af66b29d92d79ace009/README.md) |
| [Lively Wallpaper](https://github.com/lively-community/lively/tree/bbffe033a85e5b4b6f65e127bd01efef72ffa703) · GPL-3.0 | Windows 壁纸和多屏处理提供公共 CLI。支持按电池或全屏等条件限制播放，文档单列部分应用壁纸的暂停局限。 | 推荐作外部原型适配与行为对照。对数字房间使用本地受控页面，外部命令成功只记已受理。要确认画面已绑定到目标显示器，还需独立回执。 [CLI](https://github.com/lively-community/lively/wiki/Command-Line-Controls) · [播放策略](https://github.com/lively-community/lively/wiki/Performance/bc62f46c8db52de82c91c2c9912afa5ce3b1737b) |
| [Mural](https://github.com/NoahLaforet/Mural/tree/7df7aef02574063c34cbb7141c5c10a47dd58644) · MIT | macOS AppKit 每屏独立窗体，使用桌面层、点击穿透与本地播放。上游标注在 Apple Silicon 上构建和验证。 | 参考每屏生命周期、显示器热插拔和低功耗机制。Intel Mac 和各 Spaces 单独验收。锁屏壁纸走独立系统机制，W8 的锁屏策略为暂停。 [架构文档](https://github.com/NoahLaforet/Mural/blob/7df7aef02574063c34cbb7141c5c10a47dd58644/docs/ARCHITECTURE.md) |
| [gtk4-layer-shell](https://github.com/wmww/gtk4-layer-shell/tree/c1267a085994ff69d81779b2935082b5b9897d27) · MIT | 允许在支持相应协议的 Wayland 合成器上构建桌面层组件。仓库区分 KDE 和 wlroots 等环境与 GNOME Wayland、X11。 | 可作为 Linux 独立宿主候选。启动时探测协议并报告能力。 [支持的桌面环境](https://github.com/wmww/gtk4-layer-shell/blob/c1267a085994ff69d81779b2935082b5b9897d27/README.md#supported-desktops) |
| [mpvpaper](https://github.com/GhostNaN/mpvpaper/tree/fc5ed285d657c31fbd063b854884ea00e72d2d51) · GPL-3.0 与 [Hanabi](https://github.com/jeffshee/gnome-ext-hanabi/tree/5cf194f6601167af20d9ad69564d76d52f24d734) · GPL-3.0 | 前者面向支持相关协议的 Wayland 视频壁纸，后者通过 GNOME Shell 扩展适配不同版本。 | 分别用作低资源视频播放和 GNOME 环境验证的对照。视频可作静谧模式素材。实时房间仍需可报告当前活动版本的视图。 |
| [Shijima-Qt](https://github.com/pixelomer/Shijima-Qt/tree/57723f1d7a4ea4a32e5fbb90deb7febc0dd49f63) · GPL-3.0，已归档 | 跨平台桌宠和普通窗口模式，部分桌面为获取前台窗体需要扩展或系统授权。上游明确记录 Wayland 分支维护困难。 | 作为焦点、穿透、缩放、桌面扩展兼容的反例和用例来源。暂不选为底座。 |
| [MCP Filesystem 参考实现](https://github.com/modelcontextprotocol/servers/blob/b502fd9fc711de7285977396db3b8a732d1c9f64/src/filesystem/README.md) | 区分可访问根、只读根、操作系统行为和路径核验约束。 | 借鉴权限及测试矩阵。W8 的文件操作由本机端口执行小范围结构化意图。组件引入前按具体子包核对许可。 |

额外筛选结果见 [ScreenPlay](https://github.com/kelteseth/ScreenPlay/tree/bd4e6f3ef5ae8bf10fc076010eaaf113ec67fe58)、[Sucrose](https://github.com/Taiizor/Sucrose/tree/daaa61921210bdfdb9da3cbade171c749d2b24c9) 与 [Plash 当前仓库说明](https://github.com/sindresorhus/Plash/blob/79728c9717d69e165b4eea587af2897278732d42/readme.md)。ScreenPlay 和 Sucrose 适合比较壁纸交互，实际平台、功能版本和许可证要分别核验。Plash 当前仓库说明应用源代码已不开放，参考范围限于公开的产品形态。

发布资产逐项记录源码和媒体来源、修改记录、许可文本与素材授权。第三方程序可作为用户自行安装的后端候选。需要把 GPL 或 AGPL 组件随本项目分发时，按实际集成和分发方式审阅义务。 [GNU GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation)

## 二、三项已确认的决定

| 决定 | A · 已采用 | B · 升级选项 | C · 升级选项 |
| --- | --- | --- | --- |
| W8-D01 桌面端技术路线 | **Electron 薄客户端。** 透明桌宠与系统壁纸各自渲染相同的核心投影。互动面板单独处理输入焦点。代价是 Chromium 体积和资源占用。 | **Tauri 薄客户端。** 优先控包体，Windows、macOS、Linux 的系统 WebView 分别验证透明、合成、视频和穿透。主进程命令按窗口独立授权。 | **各平台原生。** 使用 Win32、AppKit 和 Linux 桌面适配，系统行为控制最细，需维护多套宿主及桥接。 |
| W8-D02 Windows 壁纸 | **外部 Lively 做原型，内置宿主通过恢复门槛后再发布。** 原型先解决「房间能否正确投到图标后面」。内置阶段验证干净退出、多屏和 Explorer 恢复。 | **首个里程碑直接做内置宿主。** 安装更简单。需先投入原生桌面故障验证。 | **正式版本提供可选外部适配。** 用户安装受支持后端后启用，发布更快。需要维护兼容版本表和降级路径。 |
| W8-D03 首版电脑活动 | **先展现生活，再开放她自己的目录和内置小游戏。** 可自主写笔记、续写草稿、游玩，有真实结果。用户其它数据与应用保持独立。 | **同时支持用户选择的真实应用。** 每个应用先做一项可证实动作、权限与退出条件。对应用更新和跨平台差异承担更多验证。 | **首版仅打开体验所需的展示与聊天。** 先评审连续生活和陪伴感。本机活动在以后发布。 |

D01 对照 [Electron 窗体接口](https://www.electronjs.org/docs/latest/api/browser-window/)和 [Tauri 能力](https://v2.tauri.app/security/capabilities/)。房间视图消费版本化数据，所以原型可以用同一渲染内核比较 A、B。第一轮实机结果需验证窗口合成和资源占用，框架默认宣传数据不进入验收。

### 可切换的接口与验收

| 决定 | 版本化边界 | 如何升级到 B/C | 必须复测 |
| --- | --- | --- | --- |
| W8-D01 客户端 | 默认插件独立启停，公共 `/life` 返回版本化投影与续读游标。进程内窗口桥由平台实现。 | Tauri 或原生客户端实现同一投影、连接开关和恢复语义。 | 两个表面相同修订，旧客户端与未知版本可降级，焦点与穿透按平台复测。 |
| W8-D02 壁纸 | 计划中的 `surface.apply` 和 `surface.report` 使用表面、屏幕、宿主代次、归属和状态修订。宿主选择属于部署配置。 | 自有宿主和独立外部适配可分别报告能力。注册新宿主前核对图层确认、归属、恢复和发布许可。 | 后端切换前释放自有对象，已受理没有实际画面时保留待核实。 |
| W8-D03 电脑活动 | 计划中的 `workspace.intent` 与 `workspace.receipt` 按能力 ID、设备、工作区和授权世代记录。 | B 按应用新增具名能力及回执。C 以显示与聊天配置关闭工作区能力。权限变更时已有记录可读，待执行任务重验授权。 | 单设备资格、撤销并发、授权范围、实际动作证据与旧版本回包。 |

先前的 W8.1 原型保留默认 Makotsu、动效、窗口切换与合成聊天演练，用于比对平台行为。新入口按 [展示插件契约](presentation-plugins.md) 继续，恢复开发取决于 [核心验收](core-readiness.md)。

## 三、查漏补缺与其他选项

以下是次要设计选择。A 列为当前建议，均可在冻结前单独改选。每项对照可重复的场景与验收编号。

| 缺口或冲突 | A · 推荐 | B · 可选 | 验收 |
| --- | --- | --- | --- |
| 两个画面同时显示，角色是否会做两遍 | 单角色单活动状态，桌宠和壁纸各画同一状态。默认一处出声。 | 同一时刻只显示一个表面，由用户切换。 | T01、T06 |
| 多台电脑同时在线，谁执行本机动作 | 多设备可查看。一个指定设备与当前用户会话持有操作租约，切换设备时未提交动作取消。 | 每个动作由用户选择设备。适合多台设备轮换，交互更频繁。 | T06、T11 |
| 关闭窗体、退出客户端、电脑关机含义不同 | 隐藏只关呈现。退出关闭表面和本机权限。服务器核心按既有作息继续运行。 | 部署者可配置客户端退出时请求核心休眠，仍通过原有授权控制。 | T07 |
| 断线期间给角色写消息 | 保留本机未发送草稿。恢复后由用户确认提交，超时结果用同一请求键核对。 | 使用用户明确开启的本机待发队列，配置保存期限和取消操作。 | T07、T09 |
| 桌宠移动、窗口焦点与正在打字的用户冲突 | 有界定的位置和拖动范围，显式点击才打开独立聊天窗口，气泡静默。 | 托盘提供独立互动入口，无悬浮桌宠时仍可聊天。 | T02、T10 |
| 多屏 DPI、显示器热插拔和远程桌面 | 持久化目标屏和工作区相对锚点，目标消失回主屏，支持用户重选。远程会话默认普通窗口。 | 每屏独立摆放，提供全屏幕配置并恢复各自偏好。 | T02、T03、T10 |
| 动态壁纸和原桌面设置争用 | 逐屏登记本次更改、稳定标识与原状态。恢复只动本次持有、当前仍匹配的项目。 | 采用无持久设置修改的短时预览型宿主，退出只销毁自有窗口。 | T03、T08 |
| 活动演出缺素材或场景素材过大 | 原创静态房间与二维精灵。按活动配置进入、循环、退出动作，共用回退图。媒体按可见性加载。 | 用 [Rive Web runtime](https://github.com/rive-app/rive-wasm/tree/66435cb3ee57c9584723430e7a167af43a8057d8) 或自有骨骼方案扩充表情。先核对编辑工具、资产流程和运行时成本。 | T01、T05 |
| 工作区停权时正在写文件 | 发前和提交前核对权限世代，在专用目录内原子提交。已提交的文件按真实结果记录。 | 将写入先暂存在可信区域，逐个展示用户确认后导入工作区。 | T04、T11 |
| 显示器电量、全屏、锁屏、隐私与自发招呼 | 无关遥测只留在本机。锁屏与共享时暂停、隐藏私人内容。后台打扰通过手动静音和可见气泡控制。 | 每会话启用分享模式，由用户决定气泡和媒体是否展示。 | T05、T10 |
| 桌面客户端、原有发布包和签名 | 桌面客户端独立发布，连接 v0.2 系列受支持服务。Win x64、两种 Mac 和 Linux x64 各自验收。 | 一体安装界面管理接入服务和运行器，适合本机完整部署，新增服务安装和升级测试。 | T12 |

## 四、设计边界与接口草案

### 4.1 谁提供、观察和执行

| 组件 | 职责和持久化 |
| --- | --- |
| 接入服务 | 接收角色数据读取、授权请求与入站聊天，保留投递和相关事件。沿用现行角色状态和游标 API。 |
| 角色运行器 | 唯一推进作息、活动、记忆、社交和预算的组件。桌面投影的连接、隐藏和帧事件保持在显示层。 |
| 桌面客户端主进程 | 验证本地 UI 发出的有限动作，持有凭证，转换为可展示角色投影。管理托盘、授权、连接、当前设备和配置。 |
| 渲染层 | 根据角色状态选择动画。只读展示窗口只拿可脱敏状态。聊天窗口只拿当前已授权会话的内容。 |
| 平台宿主 | 执行自有窗口或壁纸操作，返回真实窗口层、显示器和关闭回执。故障可降级到普通窗口。 |
| 工作区执行端 | 仅持有用户授予的工作区或内置动作。真实结果以可校验回执写入，桌面姿态在展示层单独表达。 |

客户端复用现行 `GET /v1/characters/{character_id}/state` 与 `GET /v1/characters/{character_id}/event-stream`。当前状态有 `character_id`、`state_revision`、`event_cursor`、世界时间、睡眠和活动。`room_id` 来自单房间展示映射。现有 SSE 使用鉴权与游标访问范围，读权限变化时按 `410` 或断流后重新鉴权处理。`POST /observations` 在集成配置中只接收受授权的结构化观察，桌面客户端首版无需上传操作系统遥测。现行合成社交是已有验收配置，桌面真实会话需要单独的授权和回复路由，不能用普通窗口是否可打字代替聊天联调。 [v0.2.0 公开契约](https://github.com/shiina-makotsu/digital-life/blob/v0.2.0/schemas/openapi.v1.json) · [事件流实现](https://github.com/shiina-makotsu/digital-life/blob/v0.2.0/src/digital_life/api/event_stream.py) · [观察入口](https://github.com/shiina-makotsu/digital-life/blob/v0.2.0/src/digital_life/api/observations.py) · [合成社交入口](https://github.com/shiina-makotsu/digital-life/blob/v0.2.0/src/digital_life/runtime/life.py)

### 4.2 版本化信封

下表为后续本机接口设计。已实现的展示读取与连接开关见 [公开契约](presentation-plugins.md)。本机事务标识由请求方生成，同一幂等键配不同内容返回冲突。未知操作、版本不兼容和权限变化在托盘中提供状态入口。

| 消息 | 计划字段 | 生效与返回 |
| --- | --- | --- |
| `desktop.hello` | `protocol_version`、`host_id`、`host_generation`、`session_id`、`platform`、`capabilities` | 本机进程握手，能力包括窗口、输入穿透、壁纸、本地工作区与版本。主进程从可信系统会话确认身份。 |
| `room.snapshot` / `room.changed` | `character_id`、`room_id`、`activity_id`、`state_revision`、`world_time`、`render_state`、`source_event_id` | 客户端只提交新修订。快照附续读游标。网络断开标记显示为最后同步状态，重新连接后恢复到当前角色状态。 |
| `surface.apply` / `surface.report` | `request_id`、`surface_id`、`display_id`、`host_generation`、`expected_state_revision`、`rendered_state_revision`、`result`、`reason_code` | `accepted` 代表宿主收到，`presented` 代表目标表面确认成功显示。过期或旧代次回执只进入诊断。 |
| `chat.submit` / `chat.delivery` | `client_message_id`、`conversation_id`、`character_id`、`origin`、`body`、`reply_to`、`delivery_id`、`status` | 拟新增桌面渠道。入站离线状态在界面显示，进入接入服务的消息只记一份。机器人回复可延迟、静默或送达。由回合终止、取消和挂起关闭相应输入态。 |
| `workspace.intent` / `workspace.receipt` | `action_id`、`capability_id`、`workspace_id`、`device_id`、`grant_revision`、`expected_input_version`、`expires_at`、`result`、`evidence_ref` | 权限核对后才允许执行。存在歧义或系统结果不明时进入待核实。确认文件提交版本或小游戏会话后，才生成可叙述为真实活动的回执。 |

主进程用带超时和连接身份核验的本机通信通道。凭证保存在系统凭据库或由操作者提供，仅主进程持有。展示视图加载项目本地的受信资产。消息文本、帖子、导入素材和外部网页按非可信内容处理。凭证、命令参数和文件作用范围由主进程和实际执行层复查。远端核心属于独立部署项，启用时要求经认证的 HTTPS 与独立设备授权。 [Electron IPC 安全建议](https://www.electronjs.org/docs/latest/tutorial/security/) · [Tauri 运行时授权](https://v2.tauri.app/security/runtime-authority/)

### 4.3 状态、暂停、恢复与账单

- **生活与媒体分开计时。** 角色活动以世界时间和经确认的活动检查点为准。媒体播放使用本机单调时钟。在壁纸暂停、锁屏和退出后，重新打开按最新活动选择姿势。恢复时不追播错过的演出、文件写入或主动招呼。
- **单一工作区执行资格。** 绑定到设备、系统用户会话、角色和授权世代。操作过期、设备失去资格、锁屏或被撤权时取消待提交动作。授权目录以内的操作也需确认所使用的资源与授予对象相符，使用系统支持的受控文件访问方式。当前尚无该能力的平台保持只读或关闭。 [MCP Filesystem 路径与平台约束](https://github.com/modelcontextprotocol/servers/blob/b502fd9fc711de7285977396db3b8a732d1c9f64/src/filesystem/README.md)
- **每屏壁纸作事务归属。** 策略为 `prepared → applying → presented → restoring → released`，无法确认时用 `needs_review`。记录本次实际改变的对象，崩溃后根据现状核对归属。用户在运行中手动换壁纸时优先保留用户的新选择。宿主反复退出后自动转普通窗口，保留重试入口和错因。
- **隐私和数据回收。** 锁屏、截图供给、麦克风、读写用户目录及执行其它应用分别有能力声明和开关。首版验收不上传屏幕、窗口标题、键盘、目录列表等内容。日志默认记录 ID、时间、版本、结果和脱敏错误。用户能查看、删除本机缓存，发现跨会话显示旧私人内容即判失败。
- **成本隔离。** 动画、插帧、桌面切换、断线、托盘、空闲复查和聚焦状态没有额外模型请求。保留已有四种模型模式，由核心调度。可见桌宠初始目标 30 FPS，节能显示目标 10 FPS 或静止，遮挡、锁屏或隐藏后主动停帧。每屏单独计量解码和绘制，避免重复音频。技术原型用同一测试素材记录 CPU、GPU、内存和 P95，发布预算以数据复核。

本机原型先采用以下建议量级。宿主每 2 秒心跳，失联 8 秒后转降级。60 秒内最多自动重启 2 次。交互前景以客户端收到已确认状态到下一次正确呈现的 P95 不超过 500 毫秒为目标。CPU、GPU 和内存按空壳、单桌宠、桌宠加壁纸三组测同一机器，先提交基线，再按平台设发布门槛。渲染性能、SSE 传输延迟和模型响应单独记录。

### 4.4 平台探针与发布条件

| 平台 | 桌宠探针 | 壁纸平台验证 | 首次回退 |
| --- | --- | --- | --- |
| Windows 11 x64 | 透明、输入穿透、托盘、DPI、普通/无边框全屏、Explorer 和会话切换。 | 按 D02 验证图标后合成、无焦点、外部壁纸共存和恢复。 | 恢复系统壁纸，保持托盘互动入口。 |
| macOS Apple Silicon 与 Intel | Spaces、Mission Control、Stage Manager 和应用全屏，分别验证两种架构。 | 每屏独立 AppKit 方案，验证 Finder 图标、焦点、屏幕热插拔和节能。发布前验签与公证。 | 恢复系统壁纸或使用用户选定的静态图。 [Apple 公证文档](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) |
| Linux X11 | 选有代表性的窗口管理器实测透明、穿透、窗口位置、托盘可用性和多屏。 | 逐桌面环境核对层级和显式退出。通过才开放壁纸。 | 恢复系统壁纸，保持托盘互动入口。 |
| Linux Wayland | 以 Plasma 与 wlroots 代表环境做层协议探测。 | 支持 Layer Shell 的环境验证动态视图，GNOME 单独比较有版本约束的扩展与静态图。 | 恢复系统壁纸或使用用户选定的静态图。 [gtk4-layer-shell 支持表](https://github.com/wmww/gtk4-layer-shell/blob/c1267a085994ff69d81779b2935082b5b9897d27/README.md#supported-desktops) · [Hanabi 的 GNOME 版本表](https://github.com/jeffshee/gnome-ext-hanabi/blob/5cf194f6601167af20d9ad69564d76d52f24d734/README.md#gnome-shell-support) |

## 五、可执行验收与开工门槛

T01–T05 延续 [W8 原验收定义](desktop-room.md#验收与资源消耗)。以下增加可重放输入及通过条件。平台特性只能由对应系统的真实会话确认。发布包安装冒烟、纯逻辑回放和实机桌面结果分别记录。

桌面验收同时附运行截图与日志，记录实际平台、提交和对应场景。W8.1 拍摄系统桌面上的桌宠、显式点击后的互动窗以及穿透与拖动的证据。W8.2 壁纸图层与退出恢复应有系统桌面截图，留有图标层、壁纸实际生效和复原的画面。W8.3 的可见交互与实际执行回执配对。截图范围和验收环境一并标注。

| 用例 | 固定输入或故障注入 | 通过条件 |
| --- | --- | --- |
| W8-T01 同环境投影一致 | 固定「电脑」作为唯一场景，连续两天对照两份同配置回放。一份交替读取桌宠、壁纸并切换壁纸开关 20 次，另一份无客户端。 | 活动、睡眠、检查点与模型流水一致。开关或重连只改变投影访问。切换桌宠和「场景」会改变可用物品，另按场景互斥验收。 [自动回放](../tests/integration/test_presentation.py) |
| W8-T02 焦点与几何 | 100%/150% 缩放、双屏负坐标、拔掉目标屏、拖动、正在打字时主动气泡。 | 桌宠入口可找回，透明区域点击交给下方应用，气泡不抢焦点，显式聊天窗口可输入。 |
| W8-T03 桌面恢复 | 成功运行后杀宿主、重启 Explorer、拔屏、任务进行中手动换壁纸，比对每屏原状态。 | 只清理自己仍拥有的效果，用户后来的改动保留。平台无法安全恢复时可见失败并降级。 |
| W8-T04 实施证据 | 在临时角色资料目录写入并下载 Markdown，验证摘要指纹。另跑撤权、同名和磁盘失败，再核对游戏实际帧。 | 已完成检查点与实际文件结果分别可追溯。撤权、冲突和失败保留原文件并且不报写入成功。 [项目回归](../tests/integration/test_project_review.py) |
| W8-T05 显示与模型消耗 | 同一设备 30 分钟空闲，交替全屏、遮挡、低电量和隐藏。 | 显示链路新增模型请求为 0。锁屏或隐藏后连续 60 秒无主动动画帧。报告 CPU、GPU、内存、活跃表面与延迟 P95。 |
| W8-T06 多表面、多设备和代次 | 两台客户端、四个窗体、乱序事件、重复 `request_id`、旧宿主迟到回执。 | 只允许一个本机执行主设备。重复请求只提交一次。当前画面和音源仍由有效版本决定。 |
| W8-T07 断线与现实时间 | 断核心、停运行器、重启客户端，旧游标过期后再连接。 | 断开提示和最后同步时间明确。游标刷新后接上当前进度。错过的本机副作用不补执行。 |
| W8-T08 中途崩溃与降级 | 在准备、挂载、确认、恢复四个阶段分别异常退出。 | 每个阶段可诊断、清理可重复运行，超过重试预算时停用该表面。原有核心与聊天可用。 |
| W8-T09 聊天与隐私边界 | 两个账号、撤权重连、发前断网、已受理后响应丢失、取消或收尾迟到。 | 相同客户端消息最多入站一次，资格变化后停止旧会话显示，最后一条回复后输入态无新增心跳。 |
| W8-T10 系统会话与可访问性 | 锁屏、全屏、远程会话、屏幕分享模式、减少动态效果与键盘操作。 | 隐藏私人内容，减少动效可用，提供键盘可达的恢复与退出入口。缺能力环境正确降级。 |
| W8-T11 授权和工作区隔离 | 撤权与提交并发、切设备、超时、目录边界不符、重复执行。 | 失败关闭并留可查结果。已实际执行只能据回执确认，版本冲突不覆盖用户变更。 |
| W8-T12 安装、兼容和回滚 | 新装、升级、保留旧配置、旧客户端连接、新核心不可达与卸载。 | 保留角色数据和用户设置，显示支持矩阵，卸载释放自有桌面对象。归档检查许可和依赖版本。 |

实施切片及进入下一阶段的条件如下。

1. **开工准备** — 先通过核心合成验收。W8-D01、D02、D03 采用 A。Windows 11 x64 为首个桌面实机验收目标，使用合成角色和当前已接受的只读授权。平台决定和扩展条件遵循设计修订 3。
2. **W8.1 系统桌面桌宠** — 适配只读投影连接、托盘、点击和透明区域穿透。用现有合成模型验收独立互动窗口。真实聊天接入使用单独的会话权限与递送契约。
3. **W8.2 动态壁纸** — 按 D02 做 Windows 实机探针，单独验证布局、失败回退、外部壁纸与宿主清理。没有真实呈现回执的适配按技术验证记录。
4. **W8.3 工作区与三平台接入** — 按 D03 接一个最小工作区动作，另行评估真实应用。围绕 Windows、macOS 两架构和 Linux 的具体桌面环境发布支持表。验收用同一组输入和统一状态语义。

## 参考资料

1. TooDesktop contributors. (2026). [TooDesktop](https://github.com/tootxxg-crypto/TooDesktop/tree/dffba6b0cc2dab03d331871de48d8e7b049f0bea)。提交 `dffba6b`，MIT。相关契约链接见正文。
2. Project AIRI contributors. (2026). [Stage Tamagotchi](https://github.com/moeru-ai/airi/blob/200e19aa68880bcc2683ba0431333bda98f05cc0/apps/stage-tamagotchi/README.md)。提交 `200e19a`，MIT。
3. VPet contributors. (2026). [VPet README 与动画授权](https://github.com/LorisYounger/VPet/blob/53b8c818f954b5a37c706af66b29d92d79ace009/README.md)。提交 `53b8c81`，代码 Apache-2.0。
4. Lively contributors. (2026). [Lively Wallpaper](https://github.com/lively-community/lively/tree/bbffe033a85e5b4b6f65e127bd01efef72ffa703)、[CLI](https://github.com/lively-community/lively/wiki/Command-Line-Controls) 和 [播放策略](https://github.com/lively-community/lively/wiki/Performance/bc62f46c8db52de82c91c2c9912afa5ce3b1737b)。提交 `bbffe03`，GPL-3.0。
5. Mural contributors. (2026). [Mural 架构文档](https://github.com/NoahLaforet/Mural/blob/7df7aef02574063c34cbb7141c5c10a47dd58644/docs/ARCHITECTURE.md)。提交 `7df7aef`，MIT。
6. gtk4-layer-shell contributors. (2026). [gtk4-layer-shell](https://github.com/wmww/gtk4-layer-shell/tree/c1267a085994ff69d81779b2935082b5b9897d27)。提交 `c1267a0`，MIT。
7. mpvpaper contributors. (2026). [mpvpaper](https://github.com/GhostNaN/mpvpaper/tree/fc5ed285d657c31fbd063b854884ea00e72d2d51)。提交 `fc5ed28`，GPL-3.0。
8. Hanabi contributors. (2026). [GNOME Shell Extension Hanabi](https://github.com/jeffshee/gnome-ext-hanabi/tree/5cf194f6601167af20d9ad69564d76d52f24d734)。提交 `5cf194f`，GPL-3.0。
9. Shijima-Qt contributors. (2026). [Shijima-Qt 源码及归档说明](https://github.com/pixelomer/Shijima-Qt/tree/57723f1d7a4ea4a32e5fbb90deb7febc0dd49f63)。提交 `57723f1`，GPL-3.0。
10. MCP contributors. (2026). [Filesystem Reference Server](https://github.com/modelcontextprotocol/servers/blob/b502fd9fc711de7285977396db3b8a732d1c9f64/src/filesystem/README.md)。提交 `b502fd9`，接口与路径策略。
11. Electron. [BrowserWindow](https://www.electronjs.org/docs/latest/api/browser-window/) 与 [Security](https://www.electronjs.org/docs/latest/tutorial/security/)。官方文档。
12. Tauri. [Capabilities](https://v2.tauri.app/security/capabilities/) 与 [Runtime Authority](https://v2.tauri.app/security/runtime-authority/)。官方文档。
13. Apple. [Notarizing macOS software before distribution](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)。官方分发文档。
14. Free Software Foundation. [GNU Licenses FAQ](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation)。分发与组合边界。
15. ScreenPlay contributors. (2026). [ScreenPlay](https://github.com/kelteseth/ScreenPlay/tree/bd4e6f3ef5ae8bf10fc076010eaaf113ec67fe58)。提交 `bd4e6f3`，AGPL-3.0。
16. Sucrose contributors. (2026). [Sucrose Wallpaper Engine](https://github.com/Taiizor/Sucrose/tree/daaa61921210bdfdb9da3cbade171c749d2b24c9)。提交 `daaa619`，GPL-3.0。
17. Sindre Sorhus. (2025). [Plash 当前仓库说明](https://github.com/sindresorhus/Plash/blob/79728c9717d69e165b4eea587af2897278732d42/readme.md)。提交 `79728c9`，当前源代码开放状态说明。
18. Rive contributors. (2026). [Rive Web runtime](https://github.com/rive-app/rive-wasm/tree/66435cb3ee57c9584723430e7a167af43a8057d8)。提交 `66435cb`，运行时 MIT。
19. Digital Life contributors. (2026). [Digital Life v0.2.0](https://github.com/shiina-makotsu/digital-life/tree/v0.2.0)。项目现行代码与接口参考。
