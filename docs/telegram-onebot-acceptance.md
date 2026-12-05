# Telegram 与 OneBot 首轮实测清单

首轮使用独立 Telegram 测试 Bot 和已登录测试 QQ 的 OneBot v11 网关。核心、连接器与平台三方连通后，只开放选中的测试会话。对话使用本地规则，费用上限保持默认 `0`。合成回放已经使用相同入口验证了 Telegram 长轮询、OneBot 反向 WebSocket 和实际存档。 [实现状态](core-readiness.md) · [连接器规范](channel-connectors.md)

## 准备与启动

1. 装好 [核心预览包](https://github.com/shiina-makotsu/digital-life/releases)，完成 `install`、`init` 和 `migrate`。已经有可用配置时，沿用 PostgreSQL、核心令牌和游标密钥。
2. 在部署环境设置四个变量。`DL_TELEGRAM_BOT_TOKEN` 是 Telegram 测试 Bot 的令牌，`DL_FIXTURE_TELEGRAM_TOKEN` 是自行生成的独立核心令牌，至少 32 字节。`DL_ONEBOT_ACCESS_TOKEN` 和网关一致，`DL_FIXTURE_CHANNEL_TOKEN` 使用核心 `.env` 已生成的值。只把变量名填写到 TOML，令牌留在部署环境。补齐变量后重新执行 `seed` 并启动接入服务和角色运行器。 [核心包使用说明](../packaging/RELEASE.md)
3. 把 `config/channel.example.toml` 复制到包目录的 `channel.local.toml`。只启用 Telegram 和 OneBot 两段，`bot_account_id` 分别填 Telegram Bot 的数字 ID 和当前 QQ 登录号，示例 `routes` 可清空。Telegram 从收到的更新发现会话，OneBot 从好友与群列表发现。两条渠道的 `channel_id` 沿用与现有核心授权一致的值。 [Telegram Bot API](https://core.telegram.org/bots/api#getme) · [OneBot v11 公共 API](https://github.com/botuniverse/onebot-11/blob/master/api/public.md#get_login_info-获取登录号信息)
4. 将 OneBot 客户端的反向 WebSocket 指向 `/channels/onebot/sim-chat-account/reverse`，同机完整地址为 `ws://127.0.0.1:8090/channels/onebot/sim-chat-account/reverse`。采用 `Universal` 或各自建立 `API`、`Event` 连接。Telegram 推荐 `ingress = "polling"`，使用一只没有其他进程轮询且没有注册 webhook 的专用 Bot。已有 webhook 的部署可配置 `ingress = "webhook"` 和 `webhook_public_url`，对比平台记录与反向代理地址。 [OneBot v11 反向 WebSocket](https://github.com/botuniverse/onebot-11/blob/master/communication/ws-reverse.md) · [Telegram getUpdates](https://core.telegram.org/bots/api#getupdates)

在包目录分别用两个终端运行连接器和查询命令。例如 Windows 的 PowerShell 使用以下命令。

```powershell
.\run.cmd channel --config channel.local.toml
.\run.cmd channel --config channel.local.toml --check
```

Linux 与 macOS 使用 `./run.sh channel --config channel.local.toml` 和 `./run.sh channel --config channel.local.toml --check`。源码部署使用 `uv run --locked digital-life-channel` 与相同参数。`--check` 查询正在运行的本机连接器，所有启用账号就绪时返回退出码 `0`。它不发送消息，也不会修改 webhook 或白名单。正式群聊仍以该群的 Bot 权限与 Telegram 隐私模式为准。 [Telegram 群消息接收规则](https://core.telegram.org/bots/faq#what-messages-will-my-bot-get)

## 连接状态与排障

| 输出代码 | 含义和处理 |
| --- | --- |
| `onebot_waiting_api_socket` / `onebot_waiting_event_socket` | 当前反向连接缺少相应角色。核对客户端的 WebSocket 地址、登录号、access token 和连接角色。 |
| `onebot_account_mismatch` | `get_login_info` 返回的真实 QQ 号与配置不符。核对客户端当前登录号。 |
| `telegram_webhook_already_registered` | 现有 webhook 占用 Bot 的更新入口。使用独立 Bot，或确认原用途后采用现有 webhook 的部署方式。 |
| `telegram_webhook_not_registered` / `telegram_webhook_mismatch` | 平台侧未设置 webhook，或与 `webhook_public_url` 不一致。核对现有部署和 `getWebhookInfo` 的 `url`。 |
| `telegram_polling_conflict` | Telegram 拒绝这一轮更新读取。确认没有另一进程在取更新，也核对是否刚切到了 webhook。 |
| `core_scope_denied` / `core_account_conflict` | 连接器的核心令牌或账号绑定不匹配。确认执行了 `seed`，并对照核心授权与 `channel_id`。已有绑定属于其他平台账号时，保持原历史，改用独立部署。 |
| `connector_not_reachable` | 这次 `--check` 未能访问本机连接器。核对进程与 `--host`、`--port`。 |

`GET /channels/status/{channel_id}` 使用该账号的连接器核心令牌。返回工作循环的当前原因、连续状态起点、最近检查和最近一次就绪时间。启用会话目录后，平台检查证据先在连接器落盘，再同步到核心的所有者诊断接口。该诊断接口与平台 webhook 路径分开。反向代理只转发需公开的入站路径。Webhook 模式的预检确认平台登记信息，实际入站仍以收到的测试消息为准。 [诊断 JSON Schema](../schemas/channel-diagnostics.v1.schema.json) · [状态与操作证据](channel-connectors.md#回复输入态与连接证据) · [Telegram getWebhookInfo](https://core.telegram.org/bots/api#getwebhookinfo)

## 逐项验收

| 步骤 | 通过条件 |
| --- | --- |
| 只开放测试范围 | 「会话存档」切到两个账号，选手动白名单，只勾选测试群和测试私聊。保留主动发言开关关闭，先验证被动回复。 |
| 验证双向文字 | 从两个测试会话各发一条带当前时间的文字。存档保留各自来源，回复显示在原会话，递送状态为「平台已受理」。用群话题时，Telegram 回复仍在原话题。 |
| 验证隔离与撤权 | 在其中一个渠道关闭测试群，使用新文字确认该群不再进入对话，另一渠道仍可回复。重开后使用新来信复查。 |
| 验证重连 | 断开专用 OneBot 网关后重新连接。诊断保持同一段故障的起点，收到新的 `get_login_info` 成功后才恢复就绪。Telegram 重启按已处理更新的游标继续。平台闲置可能更换更新 ID，连接器提前恢复从未确认的位置读取，并以核心事件键去重。 [Telegram Update](https://core.telegram.org/bots/api#update) |
| 验证输入提示 | 合成平台用慢回复回放正常结束、连接异常及新旧轮次交接。真实 Telegram 客户端记录最后发送时刻和提示消失时刻，单独标记已在途请求。 [Telegram sendChatAction](https://core.telegram.org/bots/api#sendchataction) |
| 单独验收主动发言 | 只在参加此项验收的群或私聊勾选「允许 Bot 主动发言」。使用一条带明确时间的续聊约定，核对计划、冷却与最终回执。 [自主发言规则](social-agenda.md) |

本地回放截图使用真实接入服务、PostgreSQL、连接器入口和模拟平台回包。

[Telegram 话题存档](images/telegram-test-archive.png) · [OneBot 群存档](images/onebot-test-archive.png) · [可重复跑的双渠道测试](../tests/integration/test_channel_service.py)

## 参考资料

1. Telegram. [Bot API](https://core.telegram.org/bots/api)，参见 `Update`、`getMe`、`getUpdates`、`getWebhookInfo` 和 `sendChatAction`。
2. Telegram. [Bots FAQ](https://core.telegram.org/bots/faq#what-messages-will-my-bot-get)，群聊隐私和消息接收。
3. BotUniverse. [OneBot v11 公共 API](https://github.com/botuniverse/onebot-11/blob/master/api/public.md) 与 [反向 WebSocket](https://github.com/botuniverse/onebot-11/blob/master/communication/ws-reverse.md)。
