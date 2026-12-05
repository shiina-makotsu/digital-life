# 聊天连接器与外部插件

独立连接器按角色和平台账号登记会话。示例账号和新发现的会话默认关闭，进入[会话存档](connection-settings.md#会话开放和存档)选择白名单后开始处理。复制 [配置样例](../config/channel.example.toml)，填写你的测试账号，把凭证放进配置所引用的环境变量。启动核心服务并为两条渠道分别配置有相应会话授权的核心凭证，再运行连接器：

```console
python -m digital_life.entrypoints.channel --config ./channel.local.toml
```

发布包可以用 `run.cmd channel --config channel.local.toml` 或 `./run.sh channel --config channel.local.toml`。附加 `--check` 只读取本机诊断。首轮使用 Telegram 和 OneBot，两条渠道各选自己的测试会话。 [配置、排障和逐项验收](telegram-onebot-acceptance.md)

如果核心使用默认端口 8765，连接器默认监听回环地址的 8090。外部事件由部署方配置的 HTTPS 反向代理转发。OneBot 反向 WebSocket 需要发布包中的 WebSocket 依赖，并使用 `Universal` 或分别配置 `API` 和 `Event` 角色。HTTP 模式另外用原始请求体和上报密钥验证 `X-Signature`。Telegram 每个账号选 webhook 或长轮询。Webhook 需提前在 Bot API 配置匹配的回调地址与 secret token。

| 渠道 | 入站路径 | 账号绑定 |
| --- | --- | --- |
| OneBot 反向 WebSocket | `/channels/onebot/{channel_id}/reverse` | access token、`X-Self-ID` 和连接角色 |
| OneBot HTTP 上报 | `/channels/onebot/{channel_id}/events` | HTTP 签名和事件里的 `self_id` |
| Telegram webhook | `/channels/telegram/{channel_id}/webhook` | 当前账号专用 webhook secret |
| Telegram 轮询 | 连接器调用 `getUpdates` | Bot token；每个更新处理后推进已持久化的 offset |
| Discord | Gateway 收件，频道 REST 接口递送 | Bot token、账号 ID、服务器频道权限及 Message Content intent |

消息提交核心并受理后才返回 webhook 成功响应。轮询请求失败时沿用已保存的 offset。自己发送的回声不进入普通收件箱。临时 QQ 私聊和匿名群消息在首阶段自动忽略。Telegram 的子话题与父群使用不同会话映射。核心已有的消息或活动判断可以选择继续原安排，也可以送出明确的递送意图。

- 自动目录模式由所有者通过界面开启会话及主动发言。旧静态路由模式可通过配置明确启用，并为每个目标分别设置 `allow_outbound` 和 `allow_proactive`。私聊须先收到该会话的来信，或由部署者在静态路由中确认已建立私聊。
- 发送前从核心领取任务并取得一次开始许可。只可回复同一会话内已接收并记录的消息，已撤回的引用失效。连接器仅保存有界的引用标识和已确认私聊标识，正文归核心保留规则管理。
- 平台返回消息 ID 只表明受理。网络超时的结果进入未知状态并保留在原渠道核对。回执先写本地 SQLite，再提交核心；发布失败只重试回执。停用渠道会停止新领取和发送，已完成操作的回执仍可写入核心。
- 默认发送纯文本。Telegram 的单图发送可由带作用域的媒体引用解析器启用。未配置媒体服务时，连接器保留有正文的入站事件，附件需要额外的登记器。
- 自主发言来自有效约定、已完成活动或有多日往来的会话。所有者可在会话存档审阅计划和回执，并在取得发送许可前延后或取消。 [调度规则与公开接口](social-agenda.md)

## 插件验证

连接声明和调用/回执数据分别使用 [声明 Schema](../src/digital_life/plugins/schemas/plugin-manifest.v1.schema.json) 和 [信封 Schema](../src/digital_life/plugins/schemas/plugin-invocation.v1.schema.json)。`core_api` 扩展使用独立的核心凭证，不由核心启动进程。`callback` 扩展通过插件部署授权绑定指定 HTTPS 地址、角色、会话、能力和协议版本。第三方负责部署与停机。

回执同时核对连接 ID、连接修订、调用 ID、运行代次、能力和快照版本。当前结果交给状态拥有者提交。旧代次或超时结果只可追加由独立验证器核实的外部事实，保存时按稳定证据 ID 去重。没有证据的结果留待核实。

合成测试覆盖双渠道、权限、连接丢失、超时回执、回声、插件断开及作用域。第三方插件也以独立进程调用 core_api 验证观察权限、进程重启去重和撤权。插件进程由插件接入方运行。真实账号联调从一个已登记测试群和一个已建立私聊开始，再扩大范围。 [独立进程回归](../tests/integration/test_plugin_process.py)

## 回复输入态与连接证据

Telegram 在已授权的模型回复等待超过 350 毫秒后查询生成状态。核心按当前领取请求、角色、渠道身份、会话和租约代次证明回复正在生成。连接器按话题发送输入提示，心跳间隔约 3 秒。领取结束、超时、失败或取消时先关闭提交闸门再进入发送流程。新来信进入新代次，重复来信沿用原标识。已交给网络层的请求可能仍在途，客户端显示的实际结束时间在真实联调中另行记录。OneBot v11 的通用接口保持正常收发，输入提示保留给支持它的网关扩展。Discord 本版使用现有收发。 [Telegram 输入提示](https://core.telegram.org/bots/api#sendchataction) · [OneBot v11 公共 API](https://github.com/botuniverse/onebot-11/blob/master/api/public.md)

运行过的连接检查和已通过身份验证的 OneBot 重连握手分别落入连接器的 SQLite 队列，再同步到核心。相同故障期间更新检查时间，保留故障段起点。只有新的成功检查结束旧故障段。检查超过两分钟时答复为「当前待确认」，并附最近检查和看到的重连证据。本机所有者对话可查询。其他平台通过手动白名单及专用开关选择可查询的私聊，群聊和频道不开放该信息。连接状态答复由已确认字段生成。

已单独允许连接诊断及主动发言的私聊可接收故障变化提醒。只从近期有往来且连接检查通过的会话中选择一处。安静时段、疲劳、忙碌和发言冷却沿用自主发言规则；同一故障段、同一证据版本最多生成一条主动递送，主动询问仍可读取已确认信息。实际受理回执更新最近报告时间，授权、来源或状态变化会拦截尚未发送的旧答复。回复和证据摘要仅使用操作编号、时间与结果，连接地址和凭证留在连接器。 [自主发言规则](social-agenda.md) · [故障回放](../tests/integration/test_channel_evidence.py) · [模型回复轮次回放](../tests/integration/test_reply_lifecycle.py)

| 方法与路径（角色路径下） | 访问范围 |
| --- | --- |
| `POST /deliveries/reply-activity` | 当前出站连接器，按领取时的 `claim_id` 查询同一账号仍在生成的回复。返回最小会话标识、代次和有效期。 |
| `POST /chat-settings/diagnostics/observations` | 已登记的入站连接器，只提交自己的检查及握手证据。按操作 ID 去重，每批最多 40 条。 |
| `GET /chat-settings/diagnostics` | 角色所有者查看故障段、最后检查、最近报告和最近六条可核对的操作。 |

本阶段同一模型生成回合对应一条出站递送。合成回放覆盖连续生成、尾随心跳、已受理提示、论坛话题和撤权；单回合分成多条平台消息需扩展部分递送的回执语义。

## 参考资料

1. Telegram. [Bot API · sendChatAction](https://core.telegram.org/bots/api#sendchataction)。
2. BotUniverse. [OneBot v11 公共 API](https://github.com/botuniverse/onebot-11/blob/master/api/public.md)。
