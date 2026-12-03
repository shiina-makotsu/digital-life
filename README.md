# 数字生命 · Digital Life

数字生命是一个可持久化、可观察的虚拟角色。接入服务负责收件、事件、控制和递送，独立运行器负责角色状态和活动。角色休眠或停止时，接入服务仍可记录来信。

## 0.2 预览版

| 模块 | 可运行能力 |
| --- | --- |
| 运行与生活 | 独立启停，租约与运行代次，管理员唤醒与闹钟，单房间活动、草稿检查点、库存和两天虚拟时钟轨迹 |
| 认知与记忆 | 本地候选与情绪规则、模拟模型、会话隔离的项目召回、短期原文与可溯源摘要、纠正和删除失效 |
| 接入与观测 | 17 项 HTTP 操作、SSE 和本地监控页，两条聊天适配器、明确的发件许可和实际回执状态 |
| 游戏与消耗 | 种子驱动的虚拟小游戏、结构化观察、手部看门狗、四种模式和 PostgreSQL 预算预留 |
| 运维 | PostgreSQL 16 迁移、离线备份和隔离恢复，Windows、Linux 和 macOS 构建及启动验收 |

默认使用合成角色、账户和场景。可选模型是本地测试替身，计量费用为零。真实 OneBot 和 Telegram 验收、正式人设与真实聊天数据的保留期限需要对应部署配置。

[项目基线](schemas/project-baseline.v1.json) · [公开契约](schemas/openapi.v1.json) · [聊天适配](docs/channel-connectors.md) · [备份与恢复](docs/operations.md) · [博客草稿](docs/blog.md) · [实验包参考审阅](docs/experimental-reference.md) · [发布包](https://github.com/shiina-makotsu/digital-life/releases)

## 后续开发目标

**W8 电脑作为房间**已列入开发计划。桌宠和动态壁纸呈现同一角色的房间、作息和活动。先做 Windows 桌宠，再验证 Windows 壁纸宿主和可授权的桌面工作区。其他平台按实际能力交付桌面客户端。 [设计、选型与验收](docs/desktop-room.md)

W8 已选定 Electron 薄客户端、先用 Lively 验证 Windows 壁纸、首版只授权角色专用工作区和内置小游戏。开发中的桌面客户端可连接本机接入服务，展示同一房间的状态。 [已确认决策与升级边界](docs/desktop-room-review.md) · [桌面客户端试用](clients/desktop/README.md)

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

打开 [本地监控页](http://127.0.0.1:8765/monitor)，在页面里填入所有者测试值。初始角色是手动休眠。通过监控页的唤醒命令可让接入服务启动独立运行器；也可在另一终端加载相同配置并运行 `uv run --locked digital-life-worker`。直接启动运行器仍保留初始手动休眠。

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
