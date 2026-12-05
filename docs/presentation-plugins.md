# 展示插件与只读生活轨迹

项目基线修订 11。核心和首批内置展示插件通过同一平台包分发。桌面总开关默认开启，桌宠与壁纸的安装和连接可各自管理。核心以插件协议 1.1 的 `world.read_life` 能力提供生活投影。 [项目基线](../schemas/project-baseline.v1.json) · [OpenAPI](../schemas/openapi.v1.json)

| 内置插件 | 首次启动 | 凭证环境变量 | 展示与交互 |
| --- | --- | --- | --- |
| `builtin.desktop-pet` | 已启用 | `DL_DESKTOP_PET_TOKEN` | 透明桌宠位于系统桌面。点击可打开互动面板，支持拖动和透明区域穿透。 |
| `builtin.life-wallpaper` | 已安装、已关闭 | `DL_LIFE_WALLPAPER_TOKEN` | 预览使用「场景」插件的布景及核心生活轨迹，Windows 可在托盘另行启用系统图片。 [Windows 壁纸](windows-wallpaper.md) |

合包按角色分别初始化只读凭证。源码运行可自行配置独立凭证，每条至少 32 字节。运行 `digital-life-seed` 为配置凭证的主体建立 `life.read` 授权。桌宠打开的演练窗口使用独立会话授权。

「场景」与桌宠互斥。桌面合包首装启用桌宠，电脑是唯一活动地点。开启「场景」可恢复导入的地点，角色按物品选择活动。网页和壁纸读取同一份生活投影。 [场景插件](scenes.md)

默认卧室的光线、设备状态和自动机位来自 `scene.bedroom`。网页和实时壁纸预览显示角色移动，近景可以展开全景。Windows 系统壁纸使用同一渲染器输出活动所在机位的一张图。 [默认卧室与验收](scenes.md#默认卧室)

右键 Makotsu 可打开桌面操作面板。面板支持针对文件的一次性自主授权，以及逐次选定的系统鼠标动作。 [桌面操作说明](desktop-files.md)

## 开关和只读接口

| 方法与路径 | 约定 |
| --- | --- |
| `GET /v1/characters/{character_id}/presentation-plugins` | 管理员从同一快照读 `desktop` 总开关及两份插件的 `installed`、`enabled` 和修订。 |
| `GET /v1/characters/{character_id}/desktop-plugin` | 管理员读取桌面总开关与修订。 |
| `PUT /v1/characters/{character_id}/desktop-plugin` | 管理员用 `enabled` 和 `if_revision` 切换桌面总开关。 |
| `PUT /v1/characters/{character_id}/presentation-plugins/{plugin_id}` | 管理员用 `enabled` 和 `if_revision` 保存开关，可额外发送 `installed`。关闭且 `installed: false` 表示卸载。界面重装会设置 `installed: true` 并保持关闭。 |
| `GET /v1/characters/{character_id}/life` | 已启用的对应插件读取同一数据库快照里的角色时间、睡眠、运行状态、主活动、后台活动与已提交事件。请求的 `limit` 在 1 到 100 之间，默认 24。 |

开关或安装状态变更都会增加对应修订。`409 plugin_connection_changed` 表示修订不匹配，应先重读。启用已卸载的插件返回 `409 plugin_not_installed`。兼容旧调用者，省略 `installed` 会沿用当前值。

总开关关闭、单项关闭或卸载后，对应投影立即返回 `403 plugin_disabled`。每个合包启动器通过管理接口同步本角色的设置，停止对应进程，再清理已卸载插件的正式安装文件。包内压缩安装来源可供离线重装。独立运行的源码桌面自行处理进程启停。角色运行器和聊天连接器持续运行。

Windows 在停用生活壁纸进程时先尝试恢复原背景，遇到显示器缺失会保留恢复记录。重新启用壁纸后可从托盘重试。 [Windows 壁纸恢复](windows-wallpaper.md)

![首次启动时，桌面总开关和桌宠开启，生活壁纸关闭](images/desktop-plugins-default.png)

![卸载生活壁纸后显示重新安装，桌宠仍开启](images/desktop-plugins-uninstalled.png)

## 首次读取与续读

- 首次读取不传 `after`，拿到最近一页已提交事件，按提交顺序排列。`history_truncated` 标记较早的记录已省略或不在保留范围。`next_cursor` 指向同一读事务看到的最新提交位置。
- 后续用 `after=next_cursor`。如有 `has_more`，使用新游标继续读取。客户端按 `event_id` 去重，并读取每一页的快照。运行器启动、接管和停止可在同一角色修订号下提交不同事件，按游标消费这些变化。旧记录如尚无状态修订号，其 `state_revision` 为 `null`。
- 游标与角色、插件主体、授权修订、单项连接修订和桌面总开关修订绑定。任何相关开关变更都会使先前游标失效，客户端收到 `410 cursor_expired` 后重新读取快照。
- 事件限于活动、后台活动、睡眠、运行状态及恢复。活动投影保留 ID、种类、状态和开始时间。离线时把当前快照标为最后已知状态，待有新的已提交事件再播放后续进度。

外层可以自行播放眨眼、转头等姿势。壁纸的煮面、睡觉或项目进度由核心事件驱动，动画只表达对应事件。同一环境下，打开、关闭或重新读取展示只改变投影访问。开启桌宠或「场景」会改变可用地点与物品，角色按新环境选择活动。 [20 次展示开关回放](../tests/integration/test_presentation.py)
