# 数字生命 · Digital Life

数字生命是一个可持久化、可观察的虚拟角色。接入服务负责收件、事件、控制和递送，独立运行器负责角色状态和活动。角色休眠或停止时，接入服务仍可记录来信。

## 图解手册

下载单文件 HTML 并用浏览器打开。点胶囊查看安装、资料迁移、角色活动、聊天配置与维护步骤。手册内含实际界面截图，每个专题均附仓库原文入口。 [下载图解手册 HTML](https://raw.githubusercontent.com/shiina-makotsu/digital-life/main/guide/index.html) · [仓库文件](guide/index.html)

## 下载

Windows 可下载便携 EXE，双击即可准备本机运行环境并打开 Makotsu。Linux、macOS 与自备数据库的 Windows 部署可下载对应 ZIP。核心、桌宠和生活壁纸随包发行，首次启动默认显示桌宠。 [最新发布与更新说明](https://github.com/shiina-makotsu/digital-life/releases/latest) · [安装与升级](packaging/RELEASE.md) · [应用更新](docs/application-updates.md)

## 当前功能

| 模块 | 可运行能力 |
| --- | --- |
| 运行与生活 | 独立启停，租约与运行代次，管理员唤醒与闹钟，单房间活动、草稿检查点、库存和两天虚拟时钟轨迹 |
| 认知与记忆 | 本地候选与情绪规则、模拟模型、会话隔离的项目召回、短期原文与可溯源摘要、纠正和删除失效 |
| 接入与观测 | 双聊天适配、Telegram 输入态、连接操作证据、SSE、发件回执和只读生活轨迹 |
| 游戏与消耗 | 种子驱动的虚拟小游戏、结构化观察、手部看门狗、四种模式和 PostgreSQL 预算预留 |
| 运维 | PostgreSQL 16 迁移、离线备份和隔离恢复，Windows、Linux 和 macOS 构建及启动验收 |

默认使用合成角色、账户和场景。可选模型是本地测试替身，计量费用为零。真实 OneBot 和 Telegram 验收、正式人设与真实聊天数据的保留期限需要对应部署配置。

[场景导入](docs/scenes.md) · [Web 控制台与服务器部署](docs/web-console.md) · [项目基线](schemas/project-baseline.v1.json) · [公开契约](schemas/openapi.v1.json) · [聊天适配](docs/channel-connectors.md) · [模型、白名单和存档](docs/connection-settings.md) · [对话召回](docs/dialogue-recall.md) · [对话与行为记忆](docs/memory-learning.md) · [自主发言](docs/social-agenda.md) · [备份与恢复](docs/operations.md) · [博客草稿](docs/blog.md) · [实验包参考审阅](docs/experimental-reference.md) · [发布包](https://github.com/shiina-makotsu/digital-life/releases)

## 核心优先与桌面插件

核心在桌宠与壁纸都关闭时能运行。两种展示读取同一生活投影。房间活动、设备操作和游戏状态可追溯到独立回执。 [核心实施状态](docs/core-readiness.md) · [房间活动和场景人设](docs/room-behavior.md)

「项目」可查看角色工作区的写入回执并下载 Markdown。合包默认将工作区放在角色资料所辖的目录内，可从「插件」关闭。 [角色工作区](docs/web-console.md#角色工作区)

首轮真实渠道联调从 Telegram 和 OneBot 开始。Windows 系统壁纸可从托盘单独启用。 [双渠道联调清单](docs/telegram-onebot-acceptance.md) · [Windows 壁纸与恢复](docs/windows-wallpaper.md)

桌宠直接在系统桌面上活动，点击角色打开互动面板。生活壁纸默认关闭，手动开启后按核心已提交的活动展示。两项使用各自的只读权限。 [设计](docs/desktop-room.md) · [插件接口与启用方式](docs/presentation-plugins.md)

## 本地启动

需要 Python 3.12、PostgreSQL 16 和 uv。先创建独立的数据库，复制配置样例并填入连接字符串、三个不同的合成 Bearer 值和 Fernet 密钥。保留同一把 Fernet 密钥可在重启后续读已有游标。

```bash
uv sync --locked
cp config/.env.example .env
uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(32))'
uv run --locked python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

使用当前环境自带的 shell 导入 .env。以下是 Bash 命令，Windows 也可使用发布包自带的启动脚本。

```bash
set -a
source .env
set +a
uv run --locked alembic upgrade head
uv run --locked digital-life-seed
uv run --locked digital-life-api
```

打开 [本地 Web 控制台](http://127.0.0.1:8765/console)，用所有者令牌登录即可查看角色画面、活动和身体指标。初始角色处于手动休眠，在「服务器管理」中点「唤醒 / 启动」可让接入服务启动独立运行器。也可以在另一终端加载相同配置并运行 `uv run --locked digital-life-worker`。

从 W1 的已初始化测试数据库升级后，可以通过 `digital-life-seed --upgrade-fixture-channel` 显式授予原合成频道发件权限。真实账号使用单独配置和凭证。日常模拟主动聊天可通过 `DL_SIMULATED_SOCIAL=1` 启用，范围限于已有来信及明确授权的合成会话。

运行种子固定的虚拟游戏验收：

```bash
uv run --locked digital-life-game-replay --seed 42 --ticks 60
```

## 验收

```bash
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pytest -q
```

设置 DL_TEST_DATABASE_URL 指向独立的 PostgreSQL 16 管理库，可运行真实 HTTP、两天轨迹、记忆撤回、分渠道递送与备份恢复集成测试。测试使用随机临时数据库。备份工具验收还需要 PATH 中的 PostgreSQL 16 客户端工具。

代码与文档采用 [MIT License](LICENSE)。随桌面客户端分发的 Makotsu 图集有独立的[素材说明](clients/desktop/room/assets/makotsu/README.md)。
