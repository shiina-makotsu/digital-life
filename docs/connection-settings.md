# 模型设置与会话存档

通过本地观测台进入「接入与存档」，使用角色的所有者令牌。供应商、模型绑定和会话目录按角色隔离。页面只显示凭证状态，API Key 加密保存，API 和日志中不回传原值。数据库恢复仍需要原来的密钥材料。

## 模型 API

1. **添加供应商**。类型默认「自定义」，适合支持 OpenAI 风格接口的中转或本地模型服务。选择 OpenAI、Google Gemini、Anthropic、DeepSeek、xAI 等预设会填入对应接口地址。显示名称留空时使用地址域名。
2. **获取并添加模型**。保存 URL 和 Key 后自动请求模型目录。可搜索、逐个勾选、全选或全不选，再添加所选模型。相同模型 ID 可在多个供应商同时存在，选择时显示供应商名称。已有供应商可修改名称、替换凭证或重新拉取列表。
3. **配置运行角色**。分别绑定主模型、视觉、手部、视频、音频或记忆模型。留空的功能随当前主模型。主模型已接入按预算启用的私聊和群聊回复生成。手部即时执行仍走游戏快路径。其他绑定供对应模块取用。
4. **验证媒体输入**。点击测试会向指定模型发送一段内置图片、视频或音频并核对答案，供应商可能对调用计费。状态区分已通过、收到响应但未验证、当前协议没有这种输入。视频测试指视频理解，音频测试指音频输入。Google 使用原生多模态输入，OpenAI 使用官方图像和音频接口，兼容网关的视频与音频测试取决于其输入格式支持。 [OpenAI 音频](https://platform.openai.com/docs/guides/audio) · [Gemini 视频理解](https://ai.google.dev/gemini-api/docs/video-understanding)

实际对话生成默认使用本地规则。正式模型取用需要在服务端同时配置 `DL_MODEL_CHAT_DAY_MICROUNITS` 和 `DL_MODEL_CHAT_RATE_CEILING`，单位分别为所选币种的日预算微单位和每百万 token 的保守费率上限。保存模型和绑定时不自动触发用于对话生成的付费推理。已打开的直接来信仍受睡眠、会话权限、社交限频和预算约束。遇到故障使用本地应答。同一递送预算按递送 ID 去重，回执缺失保留未知用量。

### OpenAI 授权登录

从本机 `http://127.0.0.1:8765/console/settings` 登录控制台。在「供应商 → 添加」选 OpenAI，可以在「接入方式」切换 API Key 和 ChatGPT 授权登录。点击 **Continue with ChatGPT**，在 OpenAI 页面选择账号并同意使用 ChatGPT 套餐。回到设置后拉取该账号可用的模型，选择一项并保存。也可以在供应商列表直接打开「OpenAI · ChatGPT 套餐」。

套餐模型可用于该页的角色试聊，以及人设管理中勾选「用 ChatGPT 套餐补充识别」的主动操作。试聊会读取私聊人设片段，结果只显示在当前页面。人设识别只提交需要补充归类的原文，识别结果需保存才会写入正式人设。额度耗尽时可从「管理用量」查看应用限额和重置情况。 [套餐用量](https://chatgpt.com/settings/usage) · [官方模型与调用协议](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

这条授权用于角色所有者主动触发的本机操作。Telegram、OneBot、Discord 的来信处理及无人值守的生活任务沿用已配置的普通供应商或本地规则。公开 HTTPS 控制台可继续使用 API Key 接入。 [授权使用条款](https://openai.com/policies/sign-in-with-chatgpt-terms/)

授权会话默认加密保存在当前系统用户的 `~/.digital-life/chatgpt-plan`，与 PostgreSQL 备份独立。Windows 便携版使用当前 Windows 用户的保管库，启动时会沿用已有授权，也会尝试从可识别的旧版资料自动恢复。其他部署可通过 `DL_CHATGPT_PLAN_DIR` 指定本机目录，并保留 `DL_CURSOR_KEY` 续用授权。选择已保存的账号可重新登录。解除授权会清除本机令牌并尝试撤销 OpenAI 会话。 [官方会话与令牌说明](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)

## 会话开放和存档

启动 [渠道连接器](channel-connectors.md) 后进入「会话存档」，选中平台账号，然后保存会话范围。连接器默认使用自动目录，可在配置为具体账号时将 `discover_conversations` 设为 `false` 沿用部署方明确指定的既有路由。

Telegram 与 OneBot 分别登记私聊和群聊权限。确认直接回复可用后，可以单独打开已授权会话的主动发言。 [连接器部署](channel-connectors.md#telegram-与-onebot-部署)

| 选项 | 保存后的效果 |
| --- | --- |
| 全部关闭 | 新账号默认值，发现的信息可以显示在目录，但正文不进入存档和认知流程。 |
| 全部会话 | 已发现的会话和随后发现的会话都开放，名单可留空。 |
| 手动白名单 | 只开放勾选的会话，空名单不开放任何会话。可先按会话号手动加入目录。 |

主动发言使用账户独立开关。已授权的私聊仍需要有已建立的会话。关闭会话时核心同时更新连接器授权和待发件的作用域校验。按「软件 · 群聊／私聊／频道 · 会话号」区分来源，Telegram 话题号附在会话号后。不同机器人账号的会话分开显示。

要在 Telegram 私聊查询 QQ 连线，先选「手动白名单」，勾选相应私聊，再打开「允许手动选中的私聊查询连接诊断」。群聊、频道与「全部会话」范围不开放连接诊断。Bot 回复可附最近检查与重连握手的时间和编号。已登记的直接来信可以连续回复，主动问候的冷却单独计算。 [连接证据规则](channel-connectors.md#回复输入态与连接证据)

- **OneBot v11**通过好友列表和群列表发现已有会话。 [OneBot 公共 API](https://github.com/botuniverse/onebot-11/blob/master/api/public.md)
- **Telegram Bot API**通过 Bot 收到的普通消息、频道发言和成员状态更新发现会话，也支持手工补充已知号。Bot API 使用当前更新与已知会话的查询，没有获取整个账号历史会话目录的接口。 [Telegram Bot API](https://core.telegram.org/bots/api)
- **Discord Bot**通过官方 Gateway 收到频道和私聊事件，通过服务器频道列表发现已授予查看权限的文字频道。私聊逐步随来信发现。使用 Discord Developer Portal 的 Bot token 并配置 Message Content intent、服务器邀请和相应频道权限。现阶段发送纯文本。 [Discord Gateway](https://docs.discord.com/developers/events/gateway) · [频道发现](https://docs.discord.com/developers/resources/guild#get-guild-channels)

存档默认显示全部发言，可切换为「只看 Bot」并加载更早记录。对话正文与供应商返回的思考分开保存，已提交或已递送的 Bot 发言下可展开可读内容。DeepSeek 的 `reasoning_content`、兼容网关的 Grok 前置标签、结构化思考摘要分开识别。Grok 官方加密思考保持不可读，界面仅显示供应商提供的可读内容。原来信撤回、修改或原文过期时清理对应思考正文。 [DeepSeek 思考模式](https://api-docs.deepseek.com/guides/thinking_mode/) · [Grok 思考](https://docs.grok.com/developers/model-capabilities/text/reasoning)

## 验收截图

以下画面来自本地 PostgreSQL 和真实 HTTP 接口的运行记录，供应商与聊天平台使用模拟数据。

[模型目录与角色配置](images/settings-models.png) · [会话白名单和展开思考](images/settings-archive.png)

[OpenAI 授权登录与试聊](images/settings-chatgpt-plan.png)使用实际控制台和模拟 ChatGPT 授权响应截图。

## 参考资料

1. OpenAI. [Models API](https://platform.openai.com/docs/api-reference/models/list)；[Audio](https://platform.openai.com/docs/guides/audio)。
2. Google. [Gemini Models API](https://ai.google.dev/api/models)；[Video understanding](https://ai.google.dev/gemini-api/docs/video-understanding)。
3. Anthropic. [List Models](https://platform.claude.com/docs/en/api/models/list)。
4. DeepSeek. [Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/)。
5. xAI. [Grok Reasoning](https://docs.grok.com/developers/model-capabilities/text/reasoning)。
6. BotUniverse. [OneBot v11 公共 API](https://github.com/botuniverse/onebot-11/blob/master/api/public.md)。
7. Telegram. [Bot API](https://core.telegram.org/bots/api)。
8. OpenAI. [Registration and sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)。
9. OpenAI. [Models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)。
10. OpenAI. [Accounts and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)。
11. OpenAI. [Sign in with ChatGPT Terms](https://openai.com/policies/sign-in-with-chatgpt-terms/)。
12. Discord. [Gateway](https://docs.discord.com/developers/events/gateway)；[Get Guild Channels](https://docs.discord.com/developers/resources/guild#get-guild-channels)。
