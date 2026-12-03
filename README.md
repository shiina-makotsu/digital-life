# 数字生命 · Digital Life

数字生命是一个持续生活的虚拟角色运行项目。设计将接入服务与角色运行器分开，使角色休眠或停止时，接入服务仍能持久化收件。当前代码处于 W1，提供独立的新工程、PostgreSQL 事务存储以及可用真实 HTTP 验证的合成切片。

## W1 范围

已挂载能力查询、角色快照、事件历史、日用量、命令排队、操作查询和合成收件。收件登记与事件发布同事务提交。公开事件游标绑定身份、角色、授权修订和保留边界，支持空页续读。当前只有 set_mode 可排队，由 W2 的角色运行器执行。QQ OneBot v11 和 Telegram Bot API 计划在 W5 联调。

[项目基线](schemas/project-baseline.v1.json) · [公开契约](schemas/openapi.v1.json) · [W1 验收](tests/integration/test_w1.py)

## 本地启动

需要 Python 3.12、PostgreSQL 16 和 uv。先为项目创建独立的本地数据库，复制配置样例并填写连接字符串。生成三个不同的合成 Bearer 值和一个 Fernet 密钥。保留同一个 Fernet 密钥可以在重启后继续读取已有游标。

```bash
uv sync --locked
cp config/.env.example .env
uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(32))'
uv run --locked python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

将生成的值填入本地 .env，三个 Bearer 值需要分别生成。接着执行：

```bash
set -a
source .env
set +a
uv run --locked alembic upgrade head
uv run --locked digital-life-seed
uv run --locked digital-life-api
```

服务监听 127.0.0.1，默认端口 8765。可用所有者测试值查询状态：

```bash
curl -H "Authorization: Bearer ${DL_FIXTURE_OWNER_TOKEN}" \
  http://127.0.0.1:8765/v1/characters/test-roommate/state
```

## 验收

```bash
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pytest -q
```

设置 DL_TEST_DATABASE_URL 指向专供测试的 PostgreSQL 16 管理数据库后，pytest 也会运行真实 HTTP 集成测试。测试每次创建与清理随机命名的临时数据库，覆盖空库初始化、并发重复收件、写入回滚、事件排序、权限失效、命令恢复和数据库断开。管理连接需要创建临时数据库以及停止其会话；仓库 CI 使用独立的 PostgreSQL 服务。

本仓库采用 [MIT License](LICENSE)。
