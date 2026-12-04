# Web 控制台

桌面启动包会在启动服务后打开控制台。本机入口是 [http://127.0.0.1:8765/console](http://127.0.0.1:8765/console)。服务器使用同一页面，可以用 `start --headless` 运行接入服务和角色运行器。页面使用独立的 `/login`，输入 `.env` 的 `DL_FIXTURE_OWNER_TOKEN` 和角色 ID，发布包内置的角色 ID 为 `test-roommate`。

## 页面与状态

| 页面 | 用途 |
| --- | --- |
| `/console` | 当前活动、并行活动、心情、身体指标、世界时间及最近动态。房间使用壁纸同一个投影与绘制器。 |
| `/console/settings` | 自定义供应商、预设、模型发现、批量选择、角色部位绑定，以及图片、音频、视频能力测试。沿用现有模型设置和权限。 |
| `/console/accounts` | Telegram 与 OneBot 配置、连接诊断、会话白名单、存档与供应商返回的思考字段。 |
| `/console/scenes` | 导入地点、识别或手动确认物品，设置角色位置和优先活动地点。 |
| `/console/plugins` | 管理桌宠、壁纸、场景、服务器管理、账号连接和 Skill 库。桌宠及壁纸支持卸载与重装。 |
| `/console/skills` | 创建、编辑及启停 Markdown Skill，可以从本机读取 SKILL.md。 |
| `/console/server` | 角色运行状态、接入服务运行时长、模型用量、运行模式、启动、休眠、停止和每轮模型调用上限。 |
| `/console/updates` | 打包版本的检查更新与自动更新配置。 |
| `/login` | 角色所有者登录。Cookie 有效期为八小时，退出或轮换所有者令牌均使旧会话失效。 |

生活画面、时间、事件与身体状态取自同一次数据库读取，网页和壁纸使用同一份活动、游戏帧、动作选择及前后朝向。桌宠开启时，场景自动关闭，电脑是唯一活动地点。场景开启时，活动地点按物品适配，可扩展房间、走廊、咖啡馆等地点。两种模式都可在服务器的网页总览查看。网络断开时，总览以「上次记录」标记最后一次成功读取的状态。 [场景导入](scenes.md)

### 实际运行截图

截图使用隔离数据库和合成测试角色，经浏览器操作控制台后取得。房间和桌面截图来自同一个游戏状态。

| 房间视图 | 桌面视图 |
| --- | --- |
| [房间画面](images/console-room.png) | [桌面活动投影](images/console-desktop.png) |

[独立登录页](images/console-login.png) · [服务器管理及步数限制](images/console-server.png)

## 插件和模型预算

场景、服务器管理、账号连接和 Skill 库都是随包安装且默认开启的插件。可随时在插件页关闭。服务器管理界面的设计参考了 [PicoClaw Web 启动器](https://github.com/sipeed/picoclaw/blob/main/docs/guides/configuration.zh.md#web-启动器控制台) 和 [PicoClaw 工具迭代上限](https://github.com/sipeed/picoclaw/blob/main/pkg/config/config.go)。Digital Life 的设置以单轮模型预算为单位，保存后由执行前的模型预算预留检查。

- 每轮最大模型调用次数可设置为 1–32，默认 5。后台受运行模式的步数限制，以两者中的较小值执行。已取消且未执行的预留释放名额，重复请求沿用原有记录。
- 关闭服务器管理时，页面和该插件的写入接口暂停服务，角色与已配置的预算继续运行。
- Skill 由所有者编辑。已启用技能按来信中命中的触发词选取，最多加入两项，计入现有人设上下文字节限额。它用于补充对话指令，适合文风、常用话题与生活约定。
- 总览、插件、登录和服务器状态读取均使用本地服务数据。发起模型能力测试或已启用的生成能力时，供应商按原配置计费。

## 账号连接

打包启动器在未指定外部连接器配置时启用网页管理。源码部署可设置 `DL_MANAGED_CHANNEL_DIR` 指向持久数据目录。现有使用 `--channel-config` 的部署继续通过 TOML 管理连接器，网页负责白名单和存档。首版支持一个 Telegram Bot 与一个 OneBot QQ 账号，可同时连接。

1. Telegram 在账号页填写 Bot Token 后立即校验 Bot 身份及 Webhook 状态。轮询成功后登记，Bot 收到过的会话可进入发现列表，也可手工添入会话。已有 Webhook 时，先在原部署解除绑定。
2. OneBot 填入当前网关所登录的 QQ 号和自定访问令牌。向网关复制账号页给出的反向 WebSocket 地址，使用通用连接和同一访问令牌。连接器会验证 QQ 身份并同步会话目录。
3. 新账号初始关闭全部会话，随后可开启选中会话或启用全部。主动发言仍使用独立开关。在历史记录内可切换全部发言或只看 Bot 发言。
4. 凭据由服务端加密保存，状态接口仅返回账号标识、连通情况和修订版本。停用账号会停止相关连接。已同步过会话的账号保持平台绑定，避免把旧会话和新账号合并。

## 服务器部署

在 `.env` 写入 `DL_CONSOLE_ORIGIN=https://life.example.com`，把域名替换为自己的 HTTPS 站点。接入服务在本机的 `127.0.0.1:8765` 监听，反代需把根路径及 `/bridge` 转发到同一端口。以下使用 [Caddy 的 reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) 转发网页、API 和 OneBot WebSocket。

```caddyfile
life.example.com {
    reverse_proxy 127.0.0.1:8765
}
```

发布包的后台启动命令为 Linux 与 macOS 的 `./run.sh start --headless`，Windows 为 `run.cmd start --headless`。保留 PostgreSQL 数据、`.env`、游标密钥和连接器状态目录可延续账号与轮询进度。数据库恢复会清理登录会话并暂停网页管理的渠道连接。恢复后经检查可重新启用渠道。 [备份和恢复](operations.md)

## 浏览器接口

页面和 `/console/api` 仅供同源浏览器控制台使用。现有机器人、原生插件和外部适配器继续使用[已版本化的公开 API](../schemas/openapi.v1.json)。有状态的读写在登录后使用 HttpOnly Cookie，写入附浏览器 Origin。已有修订号的配置需传 `if_revision`。

| 浏览器端点 | 方法 | 请求或响应要点 |
| --- | --- | --- |
| `/console/api/session` | GET、POST、DELETE | 当前角色和版本，或以 `character_id` / `token` 登录，以及退出 |
| `/console/api/snapshot` | GET | `life`、`display`、`mode`、`wellbeing` |
| `/console/api/plugins` | GET | 内置插件状态 |
| `/console/api/plugins/{plugin_id}` | PUT | `enabled`、`if_revision` |
| `/console/api/server` | GET | 状态、模式、运行时长及调用上限 |
| `/console/api/server/limits` | PUT | `max_calls_per_round`、`if_revision` |
| `/console/api/server/commands` | POST | `type`、`args` 及 `Idempotency-Key`，返回现有命令的查询地址 |
| `/console/api/skills` | GET | Skill 列表与版本 |
| `/console/api/skills/{skill_id}` | PUT | `name`、`description`、`triggers`、`instructions`、`enabled`、`if_revision` |
| `/console/api/accounts` | GET | 账号连接状态和反向地址 |
| `/console/api/accounts/{platform}` | PUT | `account_id`、`display_name`、`credential`、`enabled`、`if_revision` |

## 参考资料

1. Sipeed. [PicoClaw 配置指南](https://github.com/sipeed/picoclaw/blob/main/docs/guides/configuration.zh.md#web-启动器控制台).
2. Sipeed. [PicoClaw 配置源代码](https://github.com/sipeed/picoclaw/blob/main/pkg/config/config.go).
3. Caddy. [reverse_proxy 文档](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).
