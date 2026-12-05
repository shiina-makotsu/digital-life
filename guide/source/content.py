GROUPS = [
    ("start", "快速上手", "选对安装包，找到控制台，保存你的角色资料。"),
    ("character", "角色与桌面", "从人设和动作，到桌宠、场景和系统壁纸。"),
    ("conversation", "模型与聊天", "按需配置模型、开放会话，查看回执与记忆来源。"),
    ("engineering", "运行与维护", "理解角色为什么这样行动，查看回放、接口和恢复步骤。"),
    ("versions", "版本记录", "沿版本查看功能变化，按需打开当时的发布说明。"),
]

REFS = {
    "gh-assets": (
        "GitHub. Release assets",
        "https://docs.github.com/en/rest/releases/assets#get-a-release-asset",
    ),
    "electron-suid": (
        "Electron. Linux SUID 沙箱与路径",
        "https://github.com/electron/electron/issues/44414",
    ),
    "caddy": (
        "Caddy. reverse_proxy",
        "https://caddyserver.com/docs/caddyfile/directives/reverse_proxy",
    ),
    "pico": (
        "Sipeed. PicoClaw Web 控制台及配置",
        "https://github.com/sipeed/picoclaw/blob/main/docs/guides/configuration.zh.md#web-启动器控制台",
    ),
    "pillow": (
        "Pillow. WebP 图像格式",
        "https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#webp",
    ),
    "electron-render": (
        "Electron. Offscreen Rendering",
        "https://www.electronjs.org/docs/latest/tutorial/offscreen-rendering",
    ),
    "electron-window": (
        "Electron. BrowserWindow",
        "https://www.electronjs.org/docs/latest/api/browser-window/",
    ),
    "desktop-contract": (
        "TooDesktop. 桌面宿主契约",
        "https://github.com/tootxxg-crypto/TooDesktop/blob/dffba6b0cc2dab03d331871de48d8e7b049f0bea/docs/contracts/desktop-host-v1.md",
    ),
    "tauri": ("Tauri. Capabilities", "https://v2.tauri.app/security/capabilities/"),
    "win-wallpaper": (
        "Microsoft. IDesktopWallpaper",
        "https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nn-shobjidl_core-idesktopwallpaper",
    ),
    "win-input": (
        "Microsoft. SendInput",
        "https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput",
    ),
    "mac-input": (
        "Apple. CGEventPost",
        "https://developer.apple.com/documentation/coregraphics/cgeventpost",
    ),
    "x11-input": ("X.Org. XTEST Extension Library", "https://www.x.org/docs/Xext/xtestlib.pdf"),
    "shell": ("Electron. shell", "https://www.electronjs.org/docs/latest/api/shell"),
    "openai-models": (
        "OpenAI. Models API",
        "https://platform.openai.com/docs/api-reference/models/list",
    ),
    "gemini-models": ("Google. Gemini Models API", "https://ai.google.dev/api/models"),
    "anthropic-models": (
        "Anthropic. List Models",
        "https://platform.claude.com/docs/en/api/models/list",
    ),
    "deepseek": ("DeepSeek. Thinking Mode", "https://api-docs.deepseek.com/guides/thinking_mode/"),
    "grok": (
        "xAI. Grok Reasoning",
        "https://docs.grok.com/developers/model-capabilities/text/reasoning",
    ),
    "chatgpt-auth": (
        "OpenAI. Sign in with ChatGPT",
        "https://developers.openai.com/siwc/token-sharing-open-source/sign-in",
    ),
    "chatgpt-sessions": (
        "OpenAI. Accounts and sessions",
        "https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions",
    ),
    "chatgpt-terms": (
        "OpenAI. Sign in with ChatGPT Terms",
        "https://openai.com/policies/sign-in-with-chatgpt-terms/",
    ),
    "telegram": ("Telegram. Bot API", "https://core.telegram.org/bots/api"),
    "telegram-typing": (
        "Telegram. Bot API · sendChatAction",
        "https://core.telegram.org/bots/api#sendchataction",
    ),
    "telegram-groups": (
        "Telegram. 群聊消息接收规则",
        "https://core.telegram.org/bots/faq#what-messages-will-my-bot-get",
    ),
    "onebot": (
        "BotUniverse. OneBot v11 公共 API",
        "https://github.com/botuniverse/onebot-11/blob/master/api/public.md",
    ),
    "onebot-ws": (
        "BotUniverse. OneBot v11 反向 WebSocket",
        "https://github.com/botuniverse/onebot-11/blob/master/communication/ws-reverse.md",
    ),
    "discord": ("Discord. Gateway", "https://docs.discord.com/developers/events/gateway"),
    "postgres-backup": (
        "PostgreSQL 16. pg_dump",
        "https://www.postgresql.org/docs/16/app-pgdump.html",
    ),
    "postgres-restore": (
        "PostgreSQL 16. pg_restore",
        "https://www.postgresql.org/docs/16/app-pgrestore.html",
    ),
    "valaxy-drafts": ("Valaxy. 文章与草稿", "https://valaxy.site/guide/post"),
    "valaxy-deploy": ("Valaxy. 部署指南", "https://valaxy.site/guide/deploy"),
}

PICTURES = {
    "console": (
        "docs/images/console-desktop.png",
        "网页总览中的桌面活动投影",
        "实际控制台 · 合成测试角色",
    ),
    "storage": (
        "guide/source/windows-portable-storage-v0.12.2.png",
        "设置中的资料位置与迁移结果",
        "v0.12.2 Windows EXE 验收",
    ),
    "scene": (
        "docs/images/scene-coffee-activity.jpg",
        "角色在导入的咖啡馆完成活动",
        "场景插件运行画面",
    ),
    "bedroom-day": (
        "docs/images/bedroom-day-view.jpg",
        "白天的卧室全景",
        "实际控制台 · 08:00",
    ),
    "bedroom-work": (
        "docs/images/bedroom-computer-view.jpg",
        "角色坐在电脑桌前，双屏点亮",
        "实际控制台 · 12:00",
    ),
    "bedroom-dusk": (
        "docs/images/bedroom-dusk-view.jpg",
        "黄昏时角色在桌边用餐",
        "实际控制台 · 17:00",
    ),
    "bedroom-phone": (
        "docs/images/bedroom-phone-view.jpg",
        "月光、小夜灯与床上的手机姿态",
        "实际控制台 · 20:00",
    ),
    "bedroom-night": (
        "docs/images/bedroom-night-view.jpg",
        "睡着时主画面聚焦床区，角落显示全景",
        "实际控制台 · 23:30",
    ),
    "pet": ("docs/images/desktop-pet.png", "Makotsu 正面待机的桌宠窗口", "实际桌宠画面"),
    "wallpaper": (
        "docs/images/windows-wallpaper-sleep.jpg",
        "生活壁纸渲染的夜间休眠画面",
        "Windows 壁纸渲染器输出",
    ),
    "game": (
        "docs/images/room-game.png",
        "观测台显示提交后的小游戏棋盘",
        "本地运行器 · 内置模拟游戏",
    ),
    "models": ("docs/images/settings-models.png", "模型目录与角色配置", "实际设置页 · 模拟供应商"),
    "archive": ("docs/images/settings-archive.png", "会话白名单和存档", "实际存档界面 · 模拟平台"),
    "plan": (
        "docs/images/settings-chatgpt-plan.png",
        "OpenAI 授权入口与试聊",
        "实际控制台 · 模拟授权响应",
    ),
    "memory": ("docs/images/memory-review.png", "按会话查阅记忆与证据", "实际控制台 · 合成对话"),
    "social": ("docs/images/social-agenda.png", "存档中的自主发言计划", "实际控制台 · 合成回放"),
    "files": (
        "docs/images/desktop-file-authorization.png",
        "桌宠文件操作与一次性授权",
        "实际桌面操作验收",
    ),
    "update": ("docs/images/application-updates.png", "应用更新的两个独立开关", "本机控制台截图"),
    "replay": (
        "docs/images/core-replay-eco.png",
        "节能模式回放结束后角色已清醒并完成用餐",
        "48 小时合成回放 · 网页观测台",
    ),
    "workspace": (
        "docs/images/workspace-export.png",
        "角色项目页显示已写入的 Markdown 和回执",
        "实际控制台 · 本地工作区回放",
    ),
}

TOPICS = []


def topic(key, group, source, title, summary, steps, related, **details):
    TOPICS.append(
        {
            "id": key,
            "group": group,
            "source": source,
            "title": title,
            "summary": summary,
            "steps": steps,
            "related": related,
            **details,
        }
    )


topic(
    "project",
    "start",
    "README.md",
    "数字生命是什么",
    "Makotsu 的时间、活动和记忆会持续保存。打开网页或桌宠，可以看到她此刻正在做什么。",
    [
        ("接入服务", "收取消息并记录事件。角色睡眠或停止时，接入服务仍可继续收件。"),
        ("角色运行器", "独立推进作息、身体、房间活动和决策。", "room-life"),
        ("生活投影", "总览、桌宠和壁纸读取已提交的角色状态。", "plugins"),
        ("查看回执", "通过活动记录与平台回执核对事情是否真的发生。", "core"),
    ],
    ["install", "console", "core"],
    picture="console",
)

topic(
    "install",
    "start",
    "packaging/RELEASE.md",
    "下载与首次启动",
    "Windows 64 位用便携 EXE 双击启动。Linux、macOS 和连接自备数据库的 Windows 部署使用对应 ZIP。",
    [
        ("选择系统", "按操作系统与处理器选择发行包。Mac 要区分 Apple 芯片与 Intel。"),
        (
            "启动应用",
            "Windows EXE 自带运行环境和 PostgreSQL。ZIP 按命令准备 Python 3.12 与 PostgreSQL 16。",
        ),
        (
            "打开控制台",
            "首次可用内置 Makotsu 和本地规则。模型 API、平台账号接入后再启用。",
            "console",
        ),
    ],
    ["console", "storage", "updates"],
    widget="platforms",
    notes=["Linux 使用 SUID 沙箱时，安装路径应避开空格。{ref:electron-suid}"],
)

topic(
    "console",
    "start",
    "docs/web-console.md",
    "控制台地图",
    "侧栏按用途组织页面。先看「生活总览」，再到「人设」「设置」「账号与会话」或「插件」完成相应配置。",
    [
        ("生活总览", "查看时间、活动、心情、身体指标和最近动态。断线时会标出上次读取的状态。"),
        ("调整角色", "在人设页保存资料与立绘，在项目页授权检查导入的文件。", "persona"),
        (
            "接入与配置",
            "设置页配置模型和本机资料位置，账号与会话管理连接与白名单。",
            "model-settings",
        ),
        (
            "服务器管理",
            "唤醒、休眠或停止角色。每轮模型调用步数上限由执行前的预算检查使用。{ref:pico}",
            "core",
        ),
    ],
    ["storage", "persona", "projects", "channels"],
    picture="console",
    notes=[
        "便携 EXE 使用一次性本机凭据进入控制台。ZIP 或服务器部署通过 /login 输入所有者令牌与角色 ID。",
        "服务器可用 start --headless。需要 HTTPS 访问时，配置 DL_CONSOLE_ORIGIN，并将控制台与 /bridge 转发给同一服务。{ref:caddy}",
    ],
)

topic(
    "storage",
    "start",
    "docs/web-console.md",
    "迁移角色资料",
    "Windows 便携版 v0.12.2 在「设置 → 资料位置」里更换角色资料目录。",
    [
        ("进入资料位置", "打开控制台侧栏 → 设置 → 资料位置。确认当前保存位置。"),
        ("选择空文件夹", "选择本机空目录，或输入新文件夹的完整路径。"),
        ("迁移并重启", "程序停止本机数据库，复制并校验人设、立绘、记忆、聊天、项目和设置。"),
        (
            "查看迁移结果",
            "校验成功后重开该页签，今后沿用新路径。原位置保留备份，失败时用原位置重开。",
        ),
    ],
    ["install", "console", "operations"],
    picture="storage",
    notes=[
        "默认资料目录为 %LOCALAPPDATA%\\DigitalLife\\data。移动 EXE 文件本身与迁移角色资料是两项不同操作。"
    ],
)

topic(
    "updates",
    "start",
    "docs/application-updates.md",
    "检查更新与升级",
    "在「应用更新」分别设置自动检查与自动更新。校验通过的新版本会在下次正常启动时准备加载。",
    [
        ("发现版本", "自动检查在启动和运行中执行，也可以手动点「检查更新」。"),
        (
            "准备更新",
            "对应平台和安装类型的附件通过大小和 SHA-256 校验后，才登记为可启动版本。{ref:gh-assets}",
        ),
        ("下次启动", "从原来的入口重新打开，延续数据库、配置和角色资料。"),
        (
            "核对失败原因",
            "下载或校验失败时可继续用当前版本。代码回退前要核对数据库迁移和匹配备份。",
            "operations",
        ),
    ],
    ["install", "operations", "versions"],
    picture="update",
    widget="updates",
)

topic(
    "persona",
    "character",
    "docs/web-console.md",
    "人设、立绘与动作",
    "进入「人设」编辑角色资料。全身立绘在左，可切换的角色预设在右，保存后一起生效。",
    [
        ("选择角色资料", "右侧下拉切换人设预设，填写身份、性格、口吻、经历和活动偏好。"),
        (
            "导入角色卡",
            "最多可粘贴 12,000 字。智能识别优先用本地规则，可选一次计入预算的主模型补充。",
        ),
        ("绑定全身立绘", "选择其他立绘可进入分页缩略图。批量选择可以跨页，多图确认后保存人设。"),
        (
            "编辑动作",
            "在动作页用 GIF 或静态帧导入，按帧替换、拖动排序、设置时长，再保存循环预览。",
            "sprites",
        ),
    ],
    ["sprites", "room-life", "model-settings"],
    facts=[("全身立绘", "PNG / JPEG / WebP"), ("立绘单张上限", "2 MiB"), ("同时启用", "一套人设")],
)

topic(
    "scenes",
    "character",
    "docs/scenes.md",
    "场景导入与物品",
    "上传自己的房间、咖啡馆或其他地点。角色根据场景里有哪些物品，选择能做的模拟活动。",
    [
        ("开启场景", "在插件页开启场景。已开启的桌宠会自动关闭，旧地点与物品会保留。"),
        ("导入背景", "上传静态 PNG、JPEG 或 WebP，调整角色常驻点、桌边、操作台或休息处。"),
        (
            "确认物品",
            "可按识图结果勾选或手动设置。图像以 WebP 保存，对同一角色的同一图片复用识别结果。{ref:pillow}",
            "model-settings",
        ),
        (
            "按物品行动",
            "有床可以睡觉，有咖啡机可以磨豆、冲煮和喝咖啡，有电脑可以使用电脑或玩内置游戏。",
            "room-life",
        ),
    ],
    ["bedroom", "desktop-design", "plugins", "room-life"],
    picture="scene",
    widget="environment",
    facts=[("上传大小", "≤ 8 MiB"), ("图像宽高", "各 32–4096 像素")],
)

topic(
    "bedroom",
    "character",
    "docs/scenes.md",
    "默认卧室与跟随视角",
    "在「插件」开启场景后，打开「生活总览」。卧室随当地时间改变光线，主画面跟着角色的活动切换。",
    [
        ("角色开始活动", "到床上睡觉或看手机，到电脑桌前工作、吃饭或喝水。"),
        ("走到对应位置", "实时画面先显示走动，再进入床区或电脑桌近景。"),
        ("展开全景", "近景角落显示同一时刻的房间。点「全景」展开，点「跟随角色」回到近景。"),
        ("随作息开关灯", "白天用日光、黄昏用暖光，夜间清醒时开小夜灯。入睡熄灭灯与电脑。"),
    ],
    ["scenes", "room-life", "wallpaper", "sprites"],
    widget="bedroom",
    notes=["床上动作按 Makotsu 的赤足长袍立绘重绘。睡觉和看手机时，每一帧均可见一条分节骨尾。"],
)

topic(
    "pet",
    "character",
    "clients/desktop/README.md",
    "Makotsu 桌宠",
    "桌宠直接在电脑桌面活动。合包首装启用它，生活壁纸按需开启。",
    [
        ("查看桌宠", "正面待机或播放当前活动动作。拖动角色可以调整位置。"),
        ("点击交流", "点击角色可打开可用的互动或试聊窗口。透明区域的点击交给下方程序。"),
        (
            "打开托盘",
            "在托盘显示或隐藏桌宠、切换穿透、管理插件，也可打开桌面操作。",
            "desktop-files",
        ),
        (
            "继续同步",
            "临时断线保留上次画面。重连后按最新状态继续，授权撤回则关闭对应窗口。",
            "plugins",
        ),
    ],
    ["desktop-design", "scenes", "sprites", "wallpaper"],
    picture="pet",
    command=("独立从源码运行桌面端", "npm ci\nnpm start"),
    notes=[
        "源码启动在 clients/desktop 中执行，需要 Node.js 24、已运行的核心与对应展示凭证。合包由启动器管理。"
    ],
)

topic(
    "sprites",
    "character",
    "clients/desktop/room/assets/makotsu/README.md",
    "Makotsu 动作图集",
    "默认角色沿用随包发布的西服立绘和透明 PNG 帧。待机是正面，行走有独立的侧向图集。",
    [
        ("待机与行走", "正面待机 8 帧，走路 12 帧。脚底锚点使位置在切帧时保持稳定。"),
        ("日常动作", "图集包含看书、写字、吃饭、用手机、打扫、蹲坐、椅坐、趴着和侧躺。"),
        ("选择演出", "播放器按角色活动选择动作，环顾、整理衣服和伸懒腰用于日常变化。", "room-life"),
    ],
    ["pet", "persona"],
    picture="pet",
    notes=["代码与文档使用 MIT 许可。角色美术的独立转载和再授权由权利人另行决定。"],
)

topic(
    "desktop-files",
    "character",
    "docs/desktop-files.md",
    "桌面文件与鼠标",
    "右键 Makotsu 或打开托盘，进入「桌面文件」或「鼠标操作」。已授权的系统动作会在电脑上实际执行。",
    [
        (
            "选择文件",
            "可以打开文件或目录、运行选定程序、拖进目录，或把文件送进系统回收站。{ref:shell}",
        ),
        (
            "授权一次",
            "自主整理、回收或运行按具体对象授权。回收与运行可设置执行前确认或允许自主。授权可撤销，执行后核销。",
        ),
        ("选择鼠标动作", "面板中选点击、滚动或拖拽后取点。F8 也可取点，Esc 或手动挪鼠标可以中断。"),
        (
            "核对结果",
            "文件记录核对实际系统结果。鼠标记录确认送出输入，界面是否有响应由目标程序当前画面确认。",
        ),
    ],
    ["pet", "plugins", "desktop-design"],
    picture="files",
    notes=[
        "Windows 支持普通桌面输入。macOS 要授予鼠标控制权限。Linux 鼠标宿主支持 X11，Wayland 受限。{ref:win-input}{ref:mac-input}{ref:x11-input}"
    ],
)

topic(
    "plugins",
    "character",
    "docs/presentation-plugins.md",
    "插件开关与生活轨迹",
    "桌面总开关、桌宠与生活壁纸可以分别管理。核心使用独立进程推进生活和聊天。",
    [
        ("启用显示", "桌宠随合包默认开启，生活壁纸默认关闭。场景和桌宠二选一。", "scenes"),
        ("连接生活投影", "两项展示使用独立只读授权，连接到同一角色、同一状态版本。"),
        ("暂停或卸载", "关闭对应插件会停止它的窗口，卸载会移除安装副本。重装后可按需启用。"),
        ("续读与撤权", "正常重连从游标续读，旧游标失效则刷新。授权撤销时关闭对应显示。"),
    ],
    ["desktop-design", "wallpaper", "core"],
    facts=[("生活投影", "GET /life"), ("桌宠首装", "已开启"), ("壁纸首装", "可手动开启")],
)

topic(
    "wallpaper",
    "character",
    "docs/windows-wallpaper.md",
    "Windows 生活壁纸",
    "先打开生活壁纸预览，再从托盘启用 Windows 系统壁纸。角色活动、休眠和昼夜决定生成的画面。",
    [
        (
            "启用壁纸插件",
            "设置内开启生活壁纸，预览和网页使用同一生活投影。Linux 与 macOS 也可打开预览。",
        ),
        ("留存原图", "托盘开启系统壁纸前，逐屏记录可恢复的原图片路径。{ref:win-wallpaper}"),
        (
            "按活动换图",
            "读取已提交活动并离屏渲染。游戏预览连续播放，系统背景按活动变化更新。{ref:electron-render}",
        ),
        (
            "退出时恢复",
            "恢复仍由本程序占用的屏幕。用户自己换的新图会保留，暂离显示器记录后续恢复。",
        ),
    ],
    ["plugins", "scenes", "desktop-design"],
    picture="wallpaper",
)

topic(
    "desktop-design",
    "character",
    "docs/desktop-room.md",
    "同一生活的多种画面",
    "W8 的桌宠和壁纸共用角色生活轨迹，桌面宿主分别确认窗口、图片与本机交互。",
    [
        ("角色提交状态", "核心提交时间、活动、证据和状态修订。", "core"),
        ("表面读取投影", "桌宠在真实桌面用小道具呈现，壁纸用场景布景绘制。两端读同一版本。"),
        (
            "宿主确认展示",
            "透明窗、点击穿透和焦点由 Electron 处理。本机宿主的故障可独立隔离。{ref:electron-window}{ref:desktop-contract}",
        ),
        (
            "验证表现",
            "验证同帧、权限撤销后的清屏、旧壁纸恢复及关掉所有展示后继续生活。",
            "desktop-review",
        ),
    ],
    ["plugins", "pet", "wallpaper"],
    picture="pet",
)

topic(
    "desktop-review",
    "character",
    "docs/desktop-room-review.md",
    "桌面方案与升级条件",
    "W8 已确认三项 A 方案。调研留存 B、C 路线的替换接口与验收条件，便于以后升级。",
    [
        (
            "W8-D01",
            "桌面端选择 Electron 薄客户端。Tauri 或原生宿主需复验窗口合成、穿透与授权。{ref:electron-window}{ref:tauri}",
        ),
        ("W8-D02", "Windows 壁纸先验证原型，再以可恢复为门槛发布内置宿主。"),
        ("W8-D03", "优先呈现角色生活，逐步增加明确授权、可核实的本机动作。"),
        (
            "复验后切换",
            "核对状态版本、设备代次、退出恢复、资源开销和多平台回归。",
            "desktop-design",
        ),
    ],
    ["desktop-design", "wallpaper", "desktop-files"],
    label="设计与沿革",
)

topic(
    "model-settings",
    "conversation",
    "docs/connection-settings.md",
    "供应商、模型与能力测试",
    "进入「设置 → 模型 API」。添加供应商，拉取模型，选出要用的模型，再为角色部位绑定。",
    [
        ("添加供应商", "选预设或自定义，检查 API URL，填写 API Key。显示名称可用域名。"),
        (
            "添加模型",
            "从目录搜索、全选或清空，再添加勾选项。同名模型用供应商名称区分。{ref:openai-models}{ref:gemini-models}{ref:anthropic-models}",
        ),
        ("绑定角色部位", "选择主模型、视觉或手等角色。其余未绑定的角色沿用主模型。"),
        ("验证能力", "用内置样本测试识图、音频或视频，按实际回包查看结果。真实供应商可能计费。"),
    ],
    ["chatgpt", "channels", "archive", "core-replay"],
    picture="models",
)

topic(
    "chatgpt",
    "conversation",
    "docs/connection-settings.md",
    "本机 ChatGPT 授权",
    "OpenAI 供应商可在本机控制台选择 ChatGPT 授权登录，供角色所有者主动发起的受支持操作使用。",
    [
        ("选择接入方式", "在 OpenAI 供应商处选择 ChatGPT 授权登录。{ref:chatgpt-auth}"),
        ("授权和试聊", "选择本机账号和可用模型，使用试聊核对授权与额度。"),
        (
            "查看范围",
            "平台来信与无人值守任务使用普通供应商或本地规则。授权记录本机加密保存。{ref:chatgpt-sessions}{ref:chatgpt-terms}",
        ),
    ],
    ["model-settings", "channels", "core-replay"],
    picture="plan",
)

topic(
    "archive",
    "conversation",
    "docs/connection-settings.md",
    "会话白名单与存档",
    "从「账号与会话」选平台账号，先确认会话开放范围，再查看该会话的消息和可读思考内容。",
    [
        (
            "发现会话",
            "OneBot 可拉好友和群目录。Telegram 根据更新发现会话。Discord 根据权限和来信发现频道或私聊。{ref:onebot}{ref:telegram}{ref:discord}",
        ),
        ("保存开放范围", "新账号默认全部关闭。可选择开放全部，或只放行手动白名单。"),
        (
            "查看存档",
            "默认查看全部发言，可切到只看 Bot，并访问相应的长期记忆和自主发言计划。",
            "memory",
        ),
        (
            "查看可读思考",
            "展示供应商提供的可读字段或摘要。已撤回、改写或过期来信的相关思考按留存规则清理。{ref:deepseek}{ref:grok}",
        ),
    ],
    ["channels", "memory", "social"],
    picture="archive",
    widget="whitelist",
)

topic(
    "channels",
    "conversation",
    "docs/channel-connectors.md",
    "Telegram、OneBot 与 Discord",
    "连接器把各平台的收件与递送接到同一核心。真实联调先从已授权的 Telegram 与 OneBot 测试会话开始。",
    [
        (
            "登记账号",
            "Telegram 使用 Bot token；OneBot 使用已登录 QQ 的网关并配置反向连接。Discord 按 Gateway 和频道权限配置。{ref:telegram}{ref:onebot-ws}{ref:discord}",
        ),
        ("选择会话", "打开需要的会话白名单。普通回复与主动发言分别授权。", "archive"),
        ("领取并发送", "递送前核对会话和权限，按原会话发出。已撤回的原消息引用会失效。"),
        (
            "写入回执",
            "平台受理、确认送达和结果未知分别记录。结果未知在原渠道核对，回执失败可重试回执。",
            "channel-test",
        ),
    ],
    ["archive", "channel-test", "reply-evidence", "social"],
    command=(
        "独立连接器启动示例",
        "python -m digital_life.entrypoints.channel --config ./channel.local.toml",
    ),
    notes=[
        "第三方插件提供声明、调用和回执，部署者管理其进程。核心核验授权、运行代次、能力与快照。"
    ],
)

topic(
    "reply-evidence",
    "conversation",
    "docs/channel-connectors.md",
    "回复输入态与连接证据",
    "慢回复显示输入提示。查询 QQ 状态时，Makotsu 可以说出最近检查或重连的时间和编号。",
    [
        ("开启私聊查询", "在手动白名单选中同意接收诊断的私聊，再打开查询开关。", "archive"),
        (
            "核对真实操作",
            "同一故障可被多次检查。网关握手与身份校验分别记账，成功检查才结束故障段。{ref:onebot}",
        ),
        (
            "结束旧轮提示",
            "Telegram 按话题显示输入中。回复成功、超时和撤权均停止新心跳。真实客户端的提示结束时间另做联调。{ref:telegram-typing}",
            "channel-test",
        ),
        ("查看故障时间线", "用下方示例体会重复失败、重连失败和确认恢复后的区别。"),
    ],
    ["channels", "archive", "channel-test"],
    widget="evidence",
)

topic(
    "channel-test",
    "conversation",
    "docs/telegram-onebot-acceptance.md",
    "双渠道验收与排查",
    "准备一只专用测试 Bot 和已登录测试 QQ 的 OneBot 网关，各选一个授权测试群和私聊。",
    [
        (
            "核对连接",
            "用 --check 看本机诊断。OneBot 检查账号和 socket 角色，Telegram 检查轮询与 webhook 是否冲突。{ref:onebot-ws}{ref:telegram}",
        ),
        (
            "先试普通回复",
            "保持主动发言关闭。各发一条带时间的文字，核对原会话、存档和平台回执。{ref:telegram-groups}",
        ),
        (
            "验收撤权与重连",
            "关闭其中一个测试会话检查隔离，再重连网关。故障段开始时间只在证据支持时更新。",
        ),
        (
            "单验主动发言",
            "授权参与测试的会话，以明确约定发起计划，核对延期、冷却和递送结果。",
            "social",
        ),
    ],
    ["channels", "archive", "operations"],
    command=("连接器状态检查", "./run.sh channel --config channel.local.toml --check"),
    notes=["仓库截图和自动测试使用模拟平台回包。部署后要用自己的授权测试账号核对平台端效果。"],
)

topic(
    "memory",
    "conversation",
    "docs/memory-learning.md",
    "长期记忆与行为偏好",
    "D-09 修订 1 采用 A+C。记忆保留出处、适用会话和版本，用户可以检查、纠正或撤回。",
    [
        ("捕捉明确表态", "明确约定、项目下一步和偏好可入库。假设、转述或主体不明的文本留作候选。"),
        (
            "累计授权行为",
            "从近 30 天取至多八个有证据的自然日，单日用最后有效选择。至少三天且占样本 75% 才形成观察偏好。",
        ),
        (
            "按范围召回",
            "按角色、账号、会话和发送者隔离。用户明确说过的偏好优先，原文按留存策略保留。",
            "recall",
        ),
        (
            "审阅与撤回",
            "在会话存档查看长期记忆、候选和来源。撤回来源会使关联记录和未获发送许可的草稿失效。",
        ),
    ],
    ["recall", "archive", "projects", "requirements"],
    picture="memory",
    facts=[("当前聊天原文留存", "7 天"), ("行为观察窗口", "最近 30 天")],
)

topic(
    "recall",
    "conversation",
    "docs/dialogue-recall.md",
    "对话怎样接上旧事",
    "说「那就先查脚注」时，角色用当前会话里已确认的项目、版本和下一步判断能否接续。",
    [
        ("接收新来信", "稳定事件键用于归档和去重，同一条来信不会产生多份相同意图。"),
        ("找有效候选", "在同一会话检索项目和版本。唯一匹配则接上，有多个候选则简短确认。"),
        ("绑定证据", "草稿记录引用来信、项目记忆和修订号。实际执行另看操作回执。", "projects"),
        (
            "发送前复核",
            "领取和开始发送时复核权限与来源，已撤回或改口的安排不能继续发送。",
            "channels",
        ),
    ],
    ["memory", "projects", "social"],
    example=[
        ("用户", "阅读表第二版，下一步核对脚注。"),
        ("稍后", "那就先查脚注。"),
        ("核对", "阅读表 · 第二版 · 脚注"),
    ],
)

topic(
    "social",
    "conversation",
    "docs/social-agenda.md",
    "自主发言与续聊",
    "自主开口来自已约定的续聊、确实完成的活动，或与该会话已有多日往来。",
    [
        ("生成计划", "按来源和有效期建立单会话计划。目标须开启主动发言且有真实来信。"),
        (
            "等待合适时机",
            "睡着、忙碌、有人来信、疲惫或压力偏高会暂缓。角色时区 23:00–07:00 为安静时段。",
        ),
        ("复核并递送", "按冷却、当日限额、权限和来源核验。可在取得发送许可前延后或取消。"),
        (
            "检查回执",
            "计划与实际递送独立保存。未知结果在原会话核对，保留真实平台回执。",
            "channels",
        ),
    ],
    ["archive", "memory", "channel-test"],
    picture="social",
    facts=[
        ("角色主动间隔", "2 小时"),
        ("同会话主动间隔", "12 小时"),
        ("滚动 24 小时", "最多 3 条主动意图"),
    ],
)

topic(
    "core",
    "engineering",
    "docs/core-readiness.md",
    "核心架构与验收状态",
    "接入服务负责收件和递送，角色运行器负责生活。两者通过持久化状态与事件协调。",
    [
        ("接入服务", "提供消息、控制、SSE 和递送接口。角色停止时仍可收件。", "channels"),
        (
            "角色运行器",
            "按租约推进作息、动作、社交与记忆。管理员可唤醒，或设置停机后生效的闹钟。",
            "room-life",
        ),
        ("数据库与回执", "保存活动修订、真实操作结果、消息授权和账本。", "memory"),
        (
            "跨平台验收",
            "先做合成回放和隔离恢复，再从授权真实账号与计费模型验证各自效果。",
            "core-replay",
        ),
    ],
    ["core-replay", "plugins", "operations", "requirements"],
    outputs=[
        ("项目基线 JSON", "schemas/project-baseline.v1.json"),
        ("OpenAPI 接口", "schemas/openapi.v1.json"),
    ],
    notes=["跑完两天模拟生活、查看真实平台收件、测量正式模型费用，是三个各自可验证的结果。"],
)

topic(
    "room-life",
    "engineering",
    "docs/room-behavior.md",
    "房间生活与操作回执",
    "角色按身体需求、时段、情绪和场景能力做事。从回执可以判断她是已经完成、正在做，还是暂缓。",
    [
        (
            "看当时状态",
            "体力、饥饿、疲劳与时段共同决定可选活动。场景告诉角色附近有哪些物件。",
            "scenes",
        ),
        ("作出选择", "候选包括用餐、洗漱、读书、拼胶、写项目、游戏和可选的虚拟养猫。"),
        (
            "执行并检查",
            "手部快路径执行内置方向输入。跨日项目保留草稿检查点，虚拟设备记录打开与实际完成。",
        ),
        ("提交回执", "活动结果和身体变化随状态修订提交。当前游戏画面与口头说明都有对应记录。"),
    ],
    ["scenes", "core-replay", "persona"],
    picture="game",
    notes=[
        "`environment: virtual_room` 表示虚拟房间操作。把授权的真实桌面文件操作作为单独的功能。"
    ],
)

topic(
    "core-replay",
    "engineering",
    "docs/core-replay.md",
    "48 小时回放与模型消耗",
    "同一批合成来信和生活输入在四个运行模式中重放，比较睡眠、检查点与本地模拟用量。",
    [
        ("固定输入", "从角色时区的 09:00 开始，按十分钟步长回放两天，桌宠和壁纸保持关闭。"),
        ("对照生活结果", "每种模式都有两次完整夜间睡眠、五个项目检查点和十二条合成来信。"),
        (
            "对照消耗",
            "只在候选会产生不同的社交结果时才请求模型。下方用量与 Markdown 使用同一份经过回放核对的基线。",
        ),
        (
            "复测正式用量",
            "测试账单来自本地替身，实际计费、缓存命中和平台延迟依部署测量。",
            "model-settings",
        ),
    ],
    ["room-life", "core", "requirements"],
    picture="replay",
    widget="replay",
    command=(
        "运行固定回放",
        "uv run --locked pytest -q -s tests/integration/test_core_life_replay.py tests/integration/test_world_w3.py",
    ),
)

topic(
    "projects",
    "engineering",
    "docs/web-console.md",
    "用旧对话接着做项目",
    "从「项目」导入已经确认的 Markdown 版本，再用桌宠对话约定下一步，等需要时接着做。",
    [
        ("导入版本", "输入项目名和版本，导入一份 UTF-8 Markdown，然后授权检查。"),
        ("约定下一步", "在同一个本机会话说明具体动作，例如读取第二版并核对脚注。", "recall"),
        ("执行已授权检查", "续聊时复核版本和出处。可实际检查标题层级或脚注的统计及问题。"),
        ("核对结果或撤回", "项目面板与回复共享同一次结果。改口或撤回授权会停止尚未执行的旧安排。"),
    ],
    ["recall", "memory", "workspace", "blog"],
    example=[
        ("项目", "阅读表 · 第二版"),
        ("下一步", "核对脚注"),
        ("结果", "统计、缺定义与重复定义"),
    ],
)

topic(
    "workspace",
    "engineering",
    "docs/web-console.md",
    "角色工作区与 Markdown 回执",
    "角色完成草稿检查点后，控制服务可以把对应版本保存到角色自己的资料目录。",
    [
        ("查看插件", "合包启用角色工作区，可以在插件页随时关闭。", "plugins"),
        (
            "完成检查点",
            "角色按自己的作息续写。完成事件触发保存具有独立编号的 Markdown。",
            "room-life",
        ),
        ("核对并下载", "在项目页查看最新回执。文件内容的摘要仍匹配时可下载。", "projects"),
        ("处理冲突", "同名文件发生改动时，保留原文件并显示结果。停用期间完成的旧检查点不会补写。"),
    ],
    ["projects", "room-life", "operations"],
    picture="workspace",
)

topic(
    "operations",
    "engineering",
    "docs/operations.md",
    "备份、恢复和故障排查",
    "备份时一起保存数据库归档与清单。出现异常时，先在隔离的新库确认数据和权限。",
    [
        (
            "备份并校验",
            "生成 .dump 与同名 .json 清单。清单记录 SHA-256、表行数和迁移版本。{ref:postgres-backup}",
        ),
        (
            "恢复到隔离库",
            "目标是空的 PostgreSQL 16 数据库，名字以 dl_restore_ 开头。明确确认目标并验证归档。{ref:postgres-restore}",
        ),
        (
            "核对恢复",
            "角色恢复为手动休眠，旧租约与游标失效。真实渠道先保持关闭，逐项核对待发件和回执。",
        ),
        (
            "按现象排查",
            "角色停住查租约和休眠原因，消息没发查授权和回执，费用异常查当天账本和运行模式。",
        ),
    ],
    ["core", "channel-test", "updates", "storage"],
    command=(
        "运维命令示例",
        "digital-life-maintenance backup backups/digital-life.dump\ndigital-life-maintenance inspect backups/digital-life.dump\ndigital-life-maintenance restore backups/digital-life.dump --target-name dl_restore_exercise",
    ),
    notes=["备份工具需要 PostgreSQL 16 客户端。归档可能含有效会话内容，按部署访问控制保存。"],
)

topic(
    "blog",
    "engineering",
    "docs/blog.md",
    "Valaxy 博客草稿与发布",
    "为 Valaxy 生成 Markdown 草稿。审核同一篇修订后写入部署者选择的文章目录。",
    [
        (
            "生成草稿",
            "写入带标题、时区、标签和分类的 Markdown。暂存文件使用 draft: true。{ref:valaxy-drafts}",
        ),
        ("审核修订", "预览正文并核对 revision，按同一版本提交。若已有不同的同名文件，保留原文件。"),
        (
            "交给站点构建",
            "source_ready 表示源码已写入。站点按自己的规则构建和发布。{ref:valaxy-deploy}",
        ),
        ("确认线上版本", "只有部署回执能对应同一修订与 HTTPS 文章地址，才登记为 published。"),
    ],
    ["projects", "operations", "experiment"],
)

topic(
    "requirements",
    "engineering",
    "docs/next-core-requirements.md",
    "确认的核心需求与通过条件",
    "开发记录把来信学习、带源召回、改口撤回、权限隔离和预算列入同一轮验证。",
    [
        ("明确记录", "关注明确的项目下一步、约定和偏好。为记忆记录出处、角色、会话、主体和修订。"),
        ("同范围接续", "用同名项目、隔天重启和半句话的回放核对是否能接上。", "recall"),
        ("复查撤回", "检查临时改口、过期、跨会话和旧发送许可的变化。", "memory"),
        (
            "量化验证",
            "用相同输入核对计量、接口、回放和截图。同一确认决策由各个视图共用。",
            "core-replay",
        ),
    ],
    ["core", "memory", "desktop-review"],
    label="设计与沿革",
    notes=["已确认 D-09 修订 1 采用 A+C。上线状态以当前功能说明和对应版本验收为准。"],
)

topic(
    "experiment",
    "engineering",
    "docs/experimental-reference.md",
    "先前实验包的经验",
    "早期整合包提供了可核对的思路，现项目用自己的公开契约、权限和回执实现。",
    [
        (
            "按场景装入人设",
            "把相关设定和少量证据放入当前场景，压缩后台上下文，保持缓存前缀稳定。",
            "core-replay",
        ),
        (
            "依证据汇报",
            "持续故障、实际恢复、状态变化和操作结果各有证据。搜索游戏与运行游戏使用不同记录。",
            "room-life",
        ),
        (
            "校验会话",
            "同一会话、账号与回合有各自范围。通过回放比较续接、输入提示与回执。",
            "recall",
        ),
        ("确认博客发布", "草稿、写入源码和线上可见分别记录。实际公开结果由部署回执确认。", "blog"),
    ],
    ["core-replay", "room-life", "blog"],
    label="设计与沿革",
)


RELEASES = [
    (
        "0.12.3",
        "聊天收尾、证据和角色工作区",
        "回复按轮次收尾，持续故障有证据，项目可下载实际写出的草稿。",
        [
            ("聊天和诊断", "选择授权私聊，查看轮次提示和连续故障回放。", "reply-evidence"),
            ("工作区回执", "按检查点保存 Markdown，并校验下载内容。", "workspace"),
            ("比较四模式", "对照固定回放记录，并查看避免无效推理后的消耗。", "core-replay"),
        ],
        "workspace",
    ),
    (
        "0.12.2",
        "资料位置进入设置",
        "迁移重启后直接打开设置里的资料位置，显示新目录和迁移结果。",
        [
            ("打开设置", "从侧栏打开设置，选择资料位置。", "storage"),
            ("迁移并重启", "验证新目录后程序重新打开。"),
            ("查看结果", "在当前页签核对位置和备份。"),
        ],
        "storage",
    ),
    (
        "0.12.1",
        "可迁移角色资料",
        "Windows 便携版首次支持把角色资料自动搬到新的本机目录。",
        [
            ("选择新目录", "这一历史版本从侧栏的资料位置开始。"),
            ("复制与校验", "迁移角色、记忆、聊天与设置。"),
            ("保留旧资料", "旧目录保留备份。现行入口见 v0.12.2。", "release-v0-12-2"),
        ],
        "storage",
    ),
    (
        "0.12.0",
        "Windows 可直接双击",
        "便携 EXE 包含本机运行环境、数据库、默认角色与桌宠。",
        [
            ("双击进入", "准备环境后自动打开浏览器控制台。", "install"),
            ("保留生活记录", "活动和情绪根据可核对的回执更新。", "room-life"),
            ("接着做项目", "引入按版本授权后的脚注与目录检查。", "projects"),
        ],
        "install",
    ),
    (
        "0.11.1",
        "完整立绘与覆盖侧栏",
        "人设和动作页保留全身画面，侧栏打开时覆盖左侧。",
        [
            ("查看全身立绘", "缩略图、大图都保留原图比例。"),
            ("打开侧栏", "页面位置和宽度保持稳定。"),
            ("窄屏使用", "立绘与资料改为纵向排列。", "persona"),
        ],
        "persona",
    ),
    (
        "0.11.0",
        "立绘动作编辑",
        "按立绘查看 GIF 或动作帧。导入、调整、替换和保存自己的动作。",
        [
            ("选择立绘", "按已绑定的立绘列出动作。"),
            ("编辑动作帧", "替换、拖动排序和调整时长。"),
            ("保存预览", "重新合成循环画面，可撤销刚才的删除。", "persona"),
        ],
        "persona",
    ),
    (
        "0.10.0",
        "独立人设管理",
        "独立入口支持智能识别、全身立绘缩略图和多个预设。",
        [
            ("选择人设", "右侧切换角色资料。"),
            ("识别和选图", "粘贴文本并选择单张或多张立绘。"),
            ("保存绑定", "保存后与当前人设一起启用。", "persona"),
        ],
        "persona",
    ),
    (
        "0.9.0",
        "系统鼠标操作",
        "桌宠可以操作真实系统鼠标，动作由本机面板逐次触发。",
        [
            ("选择一种动作", "支持点击、横向或纵向滚动、长按和拖放。"),
            ("在屏幕取点", "可鼠标选取，也可停在目标处按 F8。"),
            ("按需中断", "Esc 或用户移动鼠标会停止并释放按键。", "desktop-files"),
        ],
        "desktop-files",
    ),
    (
        "0.8.0",
        "桌面文件互动",
        "角色可走向文件图标并打开、移动或回收经用户选择的对象。",
        [
            ("选择文件", "从桌面文件面板取目标。"),
            ("确认或授权", "自主操作许可绑定对象和动作。"),
            ("核对系统结果", "删除进入回收站，授权可以撤销。", "desktop-files"),
        ],
        "desktop-files",
    ),
    (
        "0.7.0",
        "场景识别与互斥切换",
        "桌宠和场景互斥，角色可以根据物品选择合适地点。",
        [
            ("开启场景", "切回后继续使用已保存的地点。"),
            ("识别物品", "可用视觉模型识别，也可手动选择。"),
            ("在合适地点生活", "咖啡机、床和电脑各自提供活动条件。", "scenes"),
        ],
        "scenes",
    ),
    (
        "0.6.0",
        "自定义场景导入",
        "可替换房间和走廊背景，也可以新增自己的地点。",
        [
            ("上传图像", "导入 PNG、JPEG 或 WebP。"),
            ("调整布局", "设置角色位置、桌边、操作台和休息处。"),
            ("查看画面", "网页总览与生活壁纸同步使用已保存布景。", "scenes"),
        ],
        "scenes",
    ),
    (
        "0.5.0",
        "统一 Web 控制台",
        "引入生活总览、模型、账号、插件、Skill 与服务器管理界面。",
        [
            ("生活总览", "查看活动、情绪、身体状态和时间线。"),
            ("配置接入", "在网页添加 Telegram 与 OneBot，核对会话开放范围。"),
            ("运行控制", "服务器管理展示模型用量与单轮步数上限。", "console"),
        ],
        "console",
    ),
    (
        "0.4.0",
        "核心与桌面合包",
        "API、角色运行器、桌宠和壁纸由一个平台包交付。",
        [
            ("一起启动", "合包提供安装与启动脚本。", "install"),
            ("管理展示", "独立关闭、卸载或重装桌宠和生活壁纸。", "plugins"),
            ("准备更新", "后台下载并校验，下次启动应用。", "updates"),
        ],
        "updates",
    ),
]

for version, title, summary, steps, related in RELEASES:
    topic(
        "release-v" + version.replace(".", "-"),
        "versions",
        f"packaging/release-notes/v{version}.md",
        title,
        summary,
        steps,
        [related],
        version=version,
        picture="storage" if version == "0.12.2" else None,
    )


GRAPH = {
    "nodes": [
        ["install", "下载与启动", 11, 51],
        ["console", "打开控制台", 35, 51],
        ["storage", "资料迁移", 35, 86],
        ["pet", "桌宠与场景", 61, 18],
        ["model-settings", "模型与聊天", 61, 51],
        ["memory", "长期记忆", 61, 86],
        ["core", "核心运行", 87, 18],
        ["operations", "运维与恢复", 87, 66],
    ],
    "edges": [
        ["install", "console", "就绪后", "main"],
        ["console", "storage", "", "data"],
        ["console", "pet", "查看生活", "main"],
        ["console", "model-settings", "按需配置", "main"],
        ["model-settings", "memory", "", "data"],
        ["pet", "core", "读取状态", "data"],
        ["core", "operations", "", "data"],
        ["memory", "operations", "留存与恢复", "data"],
    ],
}
