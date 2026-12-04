# 数字生命发布包

| 文件名结尾 | 支持的系统 |
| --- | --- |
| `windows-x86_64.zip` | 64 位 Windows，Intel 或 AMD |
| `linux-x86_64.zip` | 64 位 Linux，Intel 或 AMD |
| `macos-arm64.zip` | Apple Silicon Mac |
| `macos-x86_64.zip` | Intel Mac |

每个包带应用 wheel、固定版本和哈希的依赖清单、数据库迁移、模板和启动脚本。安装时从配置的 Python 包源下载依赖。运行前安装 **Python 3.12（含 venv 和 pip）**，并准备一个 **PostgreSQL 16** 数据库。初次试运行建议使用空数据库。包内 `LICENSE` 是项目的 MIT 许可证。

## Windows

在解压后的应用目录打开 PowerShell，逐条执行：

```powershell
.\run.cmd install
.\run.cmd init
# 打开 .env，修改 DL_DATABASE_URL
.\run.cmd migrate
.\run.cmd seed
.\run.cmd api
```

随后在第二个 PowerShell 窗口运行 `.\run.cmd worker`。启动脚本默认通过 Windows Python Launcher 选择 3.12。也可以把 `DIGITAL_LIFE_PYTHON` 设为 Python 3.12 可执行文件的完整路径。

## Linux 与 macOS

在解压后的应用目录打开终端，逐条执行：

```sh
sh ./run.sh install
sh ./run.sh init
# 打开 .env，修改 DL_DATABASE_URL
sh ./run.sh migrate
sh ./run.sh seed
sh ./run.sh api
```

随后在第二个终端运行 `sh ./run.sh worker`。默认使用 `python3.12`，也可以用环境变量 `DIGITAL_LIFE_PYTHON` 指定 Python 3.12 的路径。

## 配置与检查

- `DL_DATABASE_URL` 示例为 `postgresql+psycopg://db_user:db_password@127.0.0.1:5432/digital_life`。数据库用户名或密码包含保留字符时，用 URL 百分号编码。
- `init` 生成本地试用令牌与游标密钥，已有 `.env` 时提示继续使用现有文件。保留该密钥可继续使用重启前的事件游标。
- 接入服务默认监听 `127.0.0.1:8765`。使用 `.env` 中的 `DL_FIXTURE_OWNER_TOKEN` 作为 `Authorization: Bearer <值>`，访问 `GET /v1/characters/test-roommate/state`。
- 在浏览器打开 `http://127.0.0.1:8765/monitor`，输入同一个令牌即可查看活动、运行状态和有来源的事件。
- 可分别用 Ctrl+C 停止两个进程。角色休眠、唤醒和停机准备通过经认证的控制接口进行，群聊正文没有控制权限。
- 发布包为本地合成角色提供验收入口。设 `DL_SIMULATED_SOCIAL=1` 可启用合成会话的主动社交与项目续接。真实聊天账号接入和模型调用使用对应的部署配置。

[Telegram 与 OneBot 联调](docs/telegram-onebot-acceptance.md) · [聊天适配](docs/channel-connectors.md) · [对话召回](docs/dialogue-recall.md) · [博客草稿](docs/blog.md) · [备份与恢复](docs/operations.md) · [展示插件接口](docs/presentation-plugins.md) · [公开接口](schemas/openapi.v1.json)

## 验证下载

把 `.zip.sha256` 中的 SHA-256 与下载文件对比。Windows 可用 PowerShell 的 `Get-FileHash <文件名> -Algorithm SHA256`，Linux 可用 `sha256sum -c <文件名>.sha256`，macOS 可用 `shasum -a 256 -c <文件名>.sha256`。

## 从源码构建

使用 CPython 3.12 和 uv。在源码根目录运行 `python packaging/build_release.py`。输出在 `dist/releases/`，文件名由实际构建系统和架构决定。GitHub Actions 的 Release packages 工作流分别在对应平台构建并验证归档，成功后附上下载文件与校验值。

发布 CI 使用 PostgreSQL 16 验证每个平台。Intel Mac 的加密依赖 wheel 由发布 CI 从锁定源码构建，打包时记录其哈希。用户安装时直接使用包内 wheel。
