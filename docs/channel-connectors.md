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

合成测试覆盖双渠道、权限、连接丢失、超时回执、回声、插件断开及作用域。真实账号联调从一个已登记测试群和一个已建立私聊开始，再扩大范围。
