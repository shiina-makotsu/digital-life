# 数字生命发布包

| 文件名结尾 | 支持的系统 |
| --- | --- |
| `windows-x86_64-portable.exe` | 64 位 Windows，直接双击 |
| `windows-x86_64.zip` | 64 位 Windows，Intel 或 AMD |
| `linux-x86_64.zip` | 64 位 Linux，Intel 或 AMD |
| `macos-arm64.zip` | Apple Silicon Mac |
| `macos-x86_64.zip` | Intel Mac |

Windows 用户可选便携 EXE，ZIP 适合需要连接已有 PostgreSQL 或分别运行服务的部署。Linux 和 macOS 使用各自的 ZIP。 [最新版本与更新说明](https://github.com/shiina-makotsu/digital-life/releases/latest)

## Windows 便携 EXE

把 `digital-life-版本-windows-x86_64-portable.exe` 放到可写的文件夹，直接双击。启动时先打开控制台的生活总览，可以立即使用侧栏切换页面。运行组件和本机数据库在后台准备，接通后当前页面会显示实际数据。桌宠和场景素材随后接入。桌宠或控制台托盘可以重新打开窗口。控制台菜单也可在浏览器打开同一个页面，或创建桌面和开始菜单快捷方式。

角色资料、聊天存档及数据库默认保存在 EXE 旁的 `data/`。进入「设置 → 资料位置」可查看实际程序目录和资料目录。需要单独移动资料时，选择本机上的空文件夹或输入完整路径，再点击「迁移并重启」。程序暂时退出，将人设、立绘、记忆、聊天记录与本机设置一起迁移。验证通过后自动使用新位置并打开「设置」中的「资料位置」，旧目录保留备份。迁移失败会继续沿用原目录。自定义磁盘断开时，接回磁盘再打开应用即可继续使用角色。

程序文件保存在 EXE 旁的 `app/<版本>/`。首次启动、升级和修复缺失文件时，应用先准备界面必需的文件，再在后台处理其余组件。升级时把新 EXE 放在原应用目录或已解包的 `app/<旧版本>/`，启动器会沿用原资料位置，并复用校验一致的旧文件。重复打开同一目录的 EXE 会唤出当前控制台。随应用搬移资料时，先退出，再移动包含 EXE、`data/` 和配置文件的整个目录。新建的便携目录独立初始化。

在桌宠托盘或控制台侧栏点击「退出数字生命」会关闭本地服务并保存数据。启动诊断记录位于当前资料目录的 `startup.log`、`postgres-commands.log` 和 `postgres.log`。资料迁移记录保存在便携应用目录下的 `storage-move.log`。

## Windows ZIP

ZIP 需要 Python 3.12 和 PostgreSQL 16。运行安装命令时脚本会按依赖锁定文件准备 Python 环境。
在解压后的应用目录打开 PowerShell，逐条执行：

```powershell
.\run.cmd install
.\run.cmd init
# 打开 .env，修改 DL_DATABASE_URL
.\run.cmd
```

启动脚本默认通过 Windows Python Launcher 选择 3.12。也可以把 `DIGITAL_LIFE_PYTHON` 设为 Python 3.12 可执行文件的完整路径。

## Linux 与 macOS

运行前准备 Python 3.12 和一个 PostgreSQL 16 数据库。
Linux 用 `unzip`，macOS 用系统归档实用工具或 `ditto -x -k` 解压，保留二进制权限与符号链接。在解压目录执行以下命令。

```sh
sh ./run.sh install
sh ./run.sh init
# 打开 .env，修改 DL_DATABASE_URL
sh ./run.sh
```

默认使用 `python3.12`。也可以用环境变量 `DIGITAL_LIFE_PYTHON` 指定 Python 3.12 的路径。桌面需要系统的图形会话和 Electron 运行所需的系统库。macOS 桌面程序使用临时签名。

Linux 采用系统的 Chromium 沙箱。使用 SUID 沙箱宿主时，选择没有空格的安装路径。更新后，软件会继续使用原安装中由管理员配置且内容一致的沙箱宿主。 [Electron 的 Linux 路径限制](https://github.com/electron/electron/issues/44414)

## 桌面插件与启动选项

启动器自动迁移数据库、初始化缺失的本地测试配置，并同时运行接入服务和角色运行器。首次只启动桌宠。启动器打开 `http://127.0.0.1:8765/console`，用 `.env` 中的所有者令牌登录，在「插件」管理桌宠和壁纸。

| 操作 | 结果 |
| --- | --- |
| 关闭桌面总开关 | 停止桌宠和壁纸。已有启用偏好随总开关恢复，核心和聊天连接器继续运行。 |
| 关闭单项插件 | 停止对应的桌面窗口，已安装文件可继续使用。 |
| 卸载单项插件 | 停止对应窗口并删除解压目录下 `desktop/installed/` 中的插件安装副本。包内的压缩安装来源可供再次安装。 |
| 重新安装 | 从同一个包安装，默认保持关闭，按需启用。 |
| `start --headless` | 本次只运行服务。其他启动继续使用保存的开关。 |
| `start --channel-config config/channel.local.toml` | 同时运行已配置的 Telegram 和 OneBot 连接器。可和 `--headless` 一起使用。 |

Windows 的「生活壁纸」打开预览。在「插件」开启「场景」后即可导入背景和识别物品，桌宠会自动关闭。系统壁纸由托盘菜单单独开启，退出或卸载时会尝试复原。显示器暂时不可用时保留本机恢复记录。 [场景导入](docs/scenes.md) · [壁纸恢复](docs/windows-wallpaper.md)

## 应用更新

控制台中的「应用更新」包含独立的自动检查和自动更新开关，两项默认开启。应用会在后台校验并准备对应平台的版本，下次正常启动时使用新版本。关闭自动检查后仍可手动检查。 [更新与恢复](docs/application-updates.md)

## 升级已有安装

先停止旧版核心与桌面，解压到新目录，再执行 `install`。复制原有 `.env`、自定义人设与渠道配置，沿用原数据库。旧包缺少展示凭证时，新版会补齐。数据库里的开关和卸载状态会延续。升级前可以按运维手册备份数据库。 [备份和恢复](docs/operations.md)

## 配置与检查

- `DL_DATABASE_URL` 示例为 `postgresql+psycopg://db_user:db_password@127.0.0.1:5432/digital_life`。数据库用户名或密码包含保留字符时，用 URL 百分号编码。
- `init` 生成本地试用令牌与游标密钥，已有 `.env` 时提示继续使用现有文件。保留该密钥可继续使用重启前的事件游标。
- 接入服务默认监听 `127.0.0.1:8765`。使用 `.env` 中的 `DL_FIXTURE_OWNER_TOKEN` 作为 `Authorization: Bearer <值>`，访问 `GET /v1/characters/test-roommate/state`。
- 桌面包与服务器共用网页控制台。使用 `start --headless` 在服务器运行 core，随后配置 HTTPS 反代。 [网页部署及插件管理](docs/web-console.md)
- 用 Ctrl+C 停止整个本地运行。部署时也可以分别调用 `api`、`worker` 和 `channel`。角色休眠、唤醒和停机准备通过经认证的控制接口进行。
- 发布包为本地合成角色提供验收入口。设 `DL_SIMULATED_SOCIAL=1` 可启用合成会话的主动社交与项目续接。真实聊天账号接入和模型调用使用对应的部署配置。

[聊天适配](docs/channel-connectors.md) · [对话召回](docs/dialogue-recall.md) · [博客草稿](docs/blog.md) · [备份与恢复](docs/operations.md) · [展示插件接口](docs/presentation-plugins.md) · [公开接口](schemas/openapi.v1.json)

## 验证下载

下载旁边的 `.sha256` 可验证 EXE 或 ZIP。Windows 可用 PowerShell 的 `Get-FileHash <文件名> -Algorithm SHA256`，Linux 可用 `sha256sum -c <文件名>.sha256`，macOS 可用 `shasum -a 256 -c <文件名>.sha256`。双击启动时无需此步骤。

## 从源码构建

使用 CPython 3.12、uv 和 Node.js 24。先执行 `npm ci --prefix clients/desktop`，再运行 `python packaging/build_release.py`。Windows 构建需要 .NET 8 SDK，生成便携 EXE 时额外指定 `--portable-postgres` 和 `--makensis`。输出在 `dist/releases/`。每个新版本在 `packaging/release-notes/v<版本>.md` 附上说明。各平台通过包内验收后发布 Windows EXE、四种 ZIP 以及相应 SHA-256。更新器根据当前平台和安装类型选包。

Windows 构建机从 Visual Studio 的 x64 Redistributable 目录提取 PostgreSQL 需要的 C++ 运行库，和数据库程序放在同一个目录。 [Microsoft Visual C++ 再分发文件说明](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files)

发布 CI 使用 PostgreSQL 16 验证每个平台。Intel Mac 的加密依赖 wheel 由发布 CI 从锁定源码构建，打包时记录其哈希。用户安装时直接使用包内 wheel。

## 参考资料

1. Electron. [Failed to execvp when chrome-sandbox has SUID bit and space in the install path](https://github.com/electron/electron/issues/44414). Issue #44414.
