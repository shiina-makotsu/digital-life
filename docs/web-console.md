# Web 控制台

Windows 便携 EXE 打开独立的软件窗口，并以一次性本机凭据登录同一套控制台。其他本机包默认打开 `http://127.0.0.1:8765/console`。服务器使用同一页面，可以用 `start --headless` 运行接入服务和角色运行器。通过独立的 `/login` 输入 `.env` 的 `DL_FIXTURE_OWNER_TOKEN` 和角色 ID，发布包内置的角色 ID 为 `test-roommate`。

## 页面与状态

| 页面 | 用途 |
| --- | --- |
| `/console` | 当前活动、并行活动、心情、身体指标、世界时间及最近动态。房间使用壁纸同一个投影与绘制器。 |
| `/console/persona` | 左半屏展示全身立绘，右侧切换和编辑人设预设，并在右下角一起保存。 |
| `/console/settings` | 模型 API 设置及 Windows 便携版的资料位置。模型设置包括供应商、模型发现、批量选择、角色部位绑定和多模态测试。 |
| `/console/accounts` | Telegram 与 OneBot 配置、连接诊断、会话白名单、存档与供应商返回的思考字段。 |
| `/console/scenes` | 导入地点、识别或手动确认物品，设置角色位置和优先活动地点。 |
| `/console/projects` | 导入并授权检查指定版本的 Markdown，查看检查结果与回执，撤回文档授权。 |
| `/console/plugins` | 管理桌宠、壁纸、场景、服务器管理、账号连接和 Skill 库。桌宠及壁纸支持卸载与重装。 |
| `/console/skills` | 创建、编辑及启停 Markdown Skill，可以从本机读取 SKILL.md。 |
| `/console/server` | 角色运行状态、接入服务运行时长、模型用量、运行模式、启动、休眠、停止和每轮模型调用上限。 |
| `/console/updates` | 打包版本的检查更新与自动更新配置。 |
| `/login` | 角色所有者登录。Cookie 有效期为八小时，退出或轮换所有者令牌均使旧会话失效。 |

Windows 便携版从侧栏打开「设置」，进入「资料位置」查看程序和资料目录。点击「选择文件夹」或输入一个完整路径，再点击「迁移并重启」。程序关停本机数据库后复制角色资料和配置，验证新目录后重新启动。控制台会打开设置中的「资料位置」并显示结果，原目录保留备份。远程控制台使用部署时配置的目录和数据库。 [保存和迁移位置](../packaging/RELEASE.md#windows-便携-exe)

生活画面、时间、事件与身体状态取自同一次数据库读取，网页和壁纸使用同一份活动、游戏帧、动作选择及前后朝向。桌宠开启时，场景自动关闭，电脑是唯一活动地点。场景开启时，活动地点按物品适配，可扩展房间、走廊、咖啡馆等地点。两种模式都可在服务器的网页总览查看。网络断开时，总览以「上次记录」标记最后一次成功读取的状态。 [场景导入](scenes.md)

「生活总览」展示当前人设立绘、活动已持续时间、今日轨迹、长期记忆数量和情绪与身体指标。右侧画面跟随当前场景或桌面。可以手动刷新，休眠时可使用已启用的服务器管理功能唤醒角色。

### 实际运行截图

截图使用隔离数据库和合成测试角色，经浏览器操作控制台后取得。房间和桌面截图来自同一个游戏状态。

| 房间视图 | 桌面视图 |
| --- | --- |
| [房间画面](images/console-room.png) | [桌面活动投影](images/console-desktop.png) |

[独立登录页](images/console-login.png) · [服务器管理及步数限制](images/console-server.png)

## 接着做项目

1. 在「项目」导入 UTF-8 Markdown，填项目名称和版本，再点「导入并授权检查」。
2. 打开桌宠对话，说明已确认的下一步，例如「阅读表第二版，下一步核对脚注」。
3. 之后再说「那就先查脚注」。她在同一个本机会话里续接已确认的项目，从上传的第二版正文统计脚注，检查缺定义和重复定义。检查目录时会统计 Markdown 标题及其层级跳跃。项目面板和回复使用同一次实际检查结果。

一次检查绑定文档授权修订、对话来源和下一步修订。执行前改成其他步骤、删除来源或撤回授权，会取消旧安排。项目不明确时会问一句。导入内容保存在本机数据库，执行器仅检查导入的正文。虚拟房间与已连通的聊天账号可继续各自的生活和对话。 [记忆规则](memory-learning.md) · [可执行回放](../tests/integration/test_project_review.py)

## 角色工作区

在「插件」启用「角色工作区」后，已经完成的草稿检查点会写入角色资料下的专用目录。合包按角色自动分目录。源码或服务器可通过 `DL_WORKSPACE_DIR` 指定单独的本地工作区。由运行控制服务的设备负责写入。

每个检查点生成独立编号的 Markdown。第 2 版包含前两个检查点。相同内容的重试会复用文件，同名但被手工修改的文件保留。关闭插件、停止角色或超过十分钟的旧检查点不会开始写入。权限、检查点版本和文件摘要随回执保留。打开「项目」可查看最近结果，并在文件摘要仍匹配时下载。 [文件与撤权回归](../tests/integration/test_project_review.py)

![控制台展示工作区写入回执和 Markdown 下载入口](images/workspace-export.png)

## 人设管理

通过左上角按钮打开侧栏，侧栏覆盖屏幕左侧，页面保持原有宽度。进入「人设」后，每个角色可保存多套预设，同一时间启用一套。预设按角色名显示。新角色可使用内置 Makotsu 档案。右侧用下拉框切换资料，可编辑身份、外观、性格、情绪、边界、口吻、代表台词、关系、经历、目标、生活习惯和场景偏好。

桌面窗口的左半屏显示全身立绘，窄屏时立绘排在资料上方。点「选择其他立绘」进入全身缩略图，常规宽度每行显示三张，随窗口大小调整列数和行数，可按页码翻页。点一张缩略图立即切回对应大图。大图左上角的箭头可取消刚选的图片，回到缩略图。打开缩略图或切换右侧资料时保留原先选择的立绘。点右下角「保存人设」后，左侧已选立绘和右侧资料绑定为一套预设并启用。

缩略图右上角可以切换「批量选择」。勾选可跨页保留，点右下角「确定」后只展示已选的缩略图。然后保存人设，同一套资料就关联这些立绘。若仍包含原先的默认图，继续使用它，否则取第一张选中的图作为默认立绘。

可粘贴最多 12,000 字的 Markdown 角色卡、字段列表或描述。点「智能识别」把已识别项目填到对应输入框。没有归类的原文仍可展开查看。默认使用本地规则。勾选「用主模型补充识别」后，最多发出一次计入预算的请求，处理本地规则未归类的片段。识别结果保留在表单中，点保存后才写入角色档案。

立绘支持 2 MiB 以内的静态 PNG、JPEG 或 WebP。保存将图片和资料绑定在同一个角色修订中。多个窗口同时修改时，旧版本的保存会提示刷新。 [人设与模型预算](room-behavior.md#人设与模型预算)

### 立绘动作

「动作」分页左侧用于切换立绘，右侧可查看这张立绘的循环 GIF。右上角可切换为动作帧。内置立绘的动作沿用 Makotsu 的桌宠帧。角色为同一张立绘保存的动作可在该角色的多个预设中查看。

可导入一个 GIF 或一组 PNG、JPEG、WebP 动作帧。点某项「详情」后，上方循环播放，下方可点一帧更换图片、插入或删除帧、拖动交换位置。可调整整段秒数。关闭按钮固定在右上角，保存后重新合成循环 GIF。列表中的「删除」可直接隐藏动作，当前页面可撤销刚才的删除。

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

人设使用 `/v1/characters/{character_id}/persona`。所有者可用 GET 读取档案和预设列表，也可指定 `preset_id` 预览。PUT 用 `if_revision` 保存字段，指定 `preset_id` 修改已有预设，传 `null` 新建。可用 `portrait` 上传单图、用 `portrait_from` 引用已存图片，或用 `portraits` 保存完整图片列表，第一项为默认图。`POST /recognize` 返回草稿。`GET /portrait` 可按当前修订，或按指定 `preset_id` 和该预设修订读取图像。用 `portrait_id` 选取同一预设内的备选图片，传 `thumbnail=true` 读取缩略图。过期版本返回 `409 persona_changed`。

| 浏览器端点 | 方法 | 请求或响应要点 |
| --- | --- | --- |
| `/console/api/session` | GET、POST、DELETE | 当前角色和版本，或以 `character_id` / `token` 登录，以及退出 |
| `/console/api/snapshot` | GET | `life`、`display`、`mode`、`wellbeing` |
| `/console/api/projects` | GET、POST | 已授权文档与检查回执，导入 `title`、`version` 和 `markdown` |
| `/console/api/projects/{project_key}/revoke` | POST | 按 `version`、`revision` 撤回该版检查授权 |
| `/console/api/projects/workspace` | GET | 角色工作区开关、最近一次写入结果及回执 |
| `/console/api/projects/workspace/draft` | GET | 核对摘要指纹后下载最新 Markdown |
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
