# 数字生命桌面客户端

W8.1 试用切片，适用于本机运行的 Digital Life v0.2.0 服务。桌宠和普通房间窗口共享一份只读状态。试用角色使用原创通用占位形象。窗口关闭、隐藏和退出独立于角色作息。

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

在桌宠点击「打开房间」。桌宠可从背景区域拖动，托盘可以隐藏、恢复或启用整个桌宠窗口的点击穿透。房间显示睡眠、活动、运行状态和世界时间。断开时保留最后同步的状态，服务恢复后取当前快照并续读事件。桌面显示不产生模型请求。

## 验证及范围

```sh
npm test
```

测试覆盖状态裁剪、事件流、重连和撤销访问后的清理。W8.1 试用切片先交付只读桌宠与普通窗口。桌面聊天写入、动态壁纸和本机工作区各走后续阶段验收。Windows、macOS、Linux 上的焦点、屏幕和桌面整合行为按各自环境验证。 [W8 设计与开工验收](../../docs/desktop-room-review.md)

桌面 CI 会在 Windows 和 Linux 上启动真实的 Electron 窗口。合成角色通过 SSE 从看书切换到泡茶，两次状态都核对桌宠和房间窗，再分别截图。每个平台工作流附件有四张 PNG 和一份 `acceptance.json`，记录提交、运行编号和状态修订。可在 [桌面验收工作流](https://github.com/shiina-makotsu/digital-life/actions/workflows/desktop-check.yml) 下载。

Linux 验收环境安装了 Noto CJK 字体，以便直接核对中文状态。本机界面出现方框时，请安装发行版提供的中文字体。
