# 数字生命桌面客户端

W8.1 试用版，连接本机 Digital Life 服务。桌宠和普通房间窗口共享一份只读状态。默认桌宠为 Makotsu。窗口关闭、隐藏和退出独立于角色作息。

## 启动

先按 [项目启动说明](../../README.md) 启动本机接入服务。角色活动由独立运行器推进。客户端需要 Node.js 24 和 npm。以下命令在 `clients/desktop` 目录执行。

```sh
npm ci
DL_DESKTOP_TOKEN='本机只读令牌' npm start
```

Windows PowerShell 等效命令如下。

```powershell
npm ci
$env:DL_DESKTOP_TOKEN = '本机只读令牌'
npm start
```

客户端也识别当前进程已有的 `DL_FIXTURE_READER_TOKEN`。默认连接 `http://127.0.0.1:8765` 上的 `test-roommate`，可以设置 `DL_DESKTOP_URL` 和 `DL_DESKTOP_CHARACTER_ID`。试用入口只允许本机环回地址，令牌留在主进程。退出旧实例后才会加载新的环境配置。

## Makotsu 素材

Makotsu 西服版随客户端分发，首次启动即正面朝向。没有活动时播放正面待机动作，接入服务未配置或未连接时显示同一动作的首帧。走路使用原有的侧向 v4 图集。看书、写字、用电脑、泡茶、做饭、用餐、玩手机、收拾和休息使用各自的日常动作。每种活动只切本地画面，不触发模型调用。断线、窗口隐藏或系统开启减少动效时暂停播放。素材不可读时显示桌宠临时占位。 [图集来源](room/assets/makotsu/README.md)

在桌宠点击「打开房间」。桌宠可从背景区域拖动，托盘可以隐藏、恢复或启用整个桌宠窗口的点击穿透。房间显示睡眠、活动、运行状态和世界时间。断开时保留最后同步的状态，服务恢复后取当前快照并续读事件。桌面显示不产生模型请求。

## 聊天演练

在隔离的本机测试配置中，将 `DL_FIXTURE_DESKTOP_TOKEN` 设为另一条至少 32 个字符的合成令牌，并设 `DL_SIMULATED_SOCIAL=1`。重新运行 `digital-life-seed`，再用相同的配置启动 API 和运行器。角色醒着时可以参与演练。启动桌面端的进程同时继承原来的只读令牌和 `DL_FIXTURE_DESKTOP_TOKEN`。在房间或托盘点击「聊天演练」才会打开独立窗口。

消息走现有收件 API，作用域限定为 `test-roommate` 的 `sim-desktop-account` / `sim-desktop-private`。角色可根据作息、活动、情绪和社交节律选择回复、稍后回复或保持安静。后端沿用规则和模拟模型。窗口可见时读取待递送消息，显示回复后提交递送回执。由桌面打开的演练不会经过 Telegram 或 OneBot。

| 情况 | 窗口行为 |
| --- | --- |
| 断线或提交结果不明 | 保留草稿。用户再次发送同一草稿时复用请求 ID 和原时间，服务器受理过的消息幂等返回。 |
| 最小化或关闭窗口 | 不继续领取回复。再次打开同一进程的窗口可继续写草稿。 |
| 授权失效 | 停用聊天并清空当前显示的记录。 |
| 退出桌面进程 | 窗口草稿与至多 50 条会话气泡随进程清理。后端入站与回执按现有存储策略处理。 |

## 验证及范围

```sh
npm test
```

测试覆盖状态裁剪、事件流、重连、演练权限、重复提交及递送确认。W8.1 交付只读桌宠、普通房间窗和独立演练窗口。真实桌面聊天、动态壁纸和本机工作区各走后续阶段验收。Windows、macOS、Linux 上的焦点、屏幕和桌面整合行为按各自环境验证。 [W8 设计与开工验收](../../docs/desktop-room-review.md)

桌面 CI 会启动真实的 Electron 窗口。先验收接入服务尚无响应时的 Makotsu 待机画面，再通过 SSE 从看书切换到泡茶，两次状态都核对桌宠和房间窗的实际动画。演练使用固定的 HTTP 输入截取聊天窗，PostgreSQL 集成测试另行验证真实收件、角色决策与递送回执。每个平台工作流附件包含窗口截图与记录提交、运行编号和状态修订的 `acceptance.json`。可在 `clients/desktop` 运行 `node smoke.js` 复跑，或在 [桌面验收工作流](https://github.com/shiina-makotsu/digital-life/actions/workflows/desktop-check.yml) 下载 CI 结果。

Linux 验收环境安装了 Noto CJK 字体，以便直接核对中文状态。本机界面出现方框时，请安装发行版提供的中文字体。
