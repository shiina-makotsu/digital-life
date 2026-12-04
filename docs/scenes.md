# 场景插件

「场景」随 Digital Life 安装，默认开启。房间和走廊是首批内置地点。每个场景有独立的 ID、显示名称、背景和角色位置，场景库可以继续添加客厅、厨房、后花园、咖啡厅和图书馆等独立地点。

## 导入与使用

1. 用所有者令牌登录，在控制台打开「场景」。要替换默认房间，在「编辑场景」里选择 Makotsu 的房间。要加入其他地点，点「新建场景」，再填写名称。
2. 选择 PNG、JPEG 或 WebP 静态背景，宽高各为 32–4096 像素，文件最大 8 MiB。可以在保存前看角色预览。
3. 需要时展开「调整角色位置」。常驻点、桌边、操作台和休息处都采用相对于整张图片左边、顶部的百分比坐标。角色大小按图片宽度设定。不同尺寸的窗口可用留边保持图片比例。
4. 点「保存场景」。导入会替换选中地点的背景。在「当前显示」选中地点并点「应用」，会让总览和生活壁纸同时使用它。选择「跟随活动」时，散步动作用走廊，其他活动用房间。
5. 可更换图片、调整位置、恢复内置房间或走廊，也可移除自建场景。在「插件」关闭「场景」会切换为基础角色画面。重新开启可继续使用已保存的设置。

桌宠开启后生活总览显示桌面活动。需要看房间时可打开「场景」预览，或在「插件」关闭桌宠后回到总览。Windows 系统壁纸仍可由用户从托盘开启，使用和网页一致的布景选择。 [系统壁纸与复原](windows-wallpaper.md)

## 核心与插件边界

| 部分 | 管理内容 |
| --- | --- |
| 角色核心 | 大脑决策、手部输入、睡眠、合成健康状态、体温、活动进度与姿态。 |
| 场景插件 | 地点和显示选择、导入素材、落脚点及渲染参数。 |
| 展示客户端 | 用同一份生活投影绘制网页、生活壁纸预览和系统壁纸。桌宠用系统桌面呈现角色。 |

活动和身体状态可在场景插件关闭后继续更新。选择场景影响展示，同一活动、姿态和时间保持可追溯。场景 ID 和素材修订由插件持有。导入、切换及查看场景均通过本地存储和绘制完成，模型调用为零。场景状态存放在 `scene_preferences` 与 `scene_imports`，角色历史、库存和检查点沿用原有存储。

背景经完整解码并转为静态 WebP，保存时去除源图片元数据，最长边缩放至 2560 像素。场景图片按角色授权读取，地址使用内容哈希。生活壁纸读取变更后的场景和图片，再用 Electron 离屏窗出图。 [Pillow 图片格式](https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#webp) · [Electron 离屏渲染](https://www.electronjs.org/docs/latest/tutorial/offscreen-rendering/)

## 接口

所有路径以 `/v1/characters/{character_id}` 开头。场景配置由角色所有者操作，写入带最近一次读取的 `if_revision`。修订不匹配返回 `409 scene_settings_changed`。场景 ID 使用 1–40 位小写字母、数字和连字符，以字母或数字开头，`auto` 和 `selection` 为保留值。

| 方法与相对路径 | 用途 |
| --- | --- |
| GET `/scenes` | 读取 `selection`、`revision` 与带场景 ID 的 `slots`。 |
| PUT `/scenes/{scene_id}` | 导入场景或编辑已有场景。请求包含 `if_revision`、`name`、`image_base64`、`anchors` 和 `sprite_scale`。已有图片时可省略 `image_base64`。 |
| PUT `/scenes/selection` | 将 `selection` 设置为 `auto` 或已经存在的场景 ID。 |
| DELETE `/scenes/{scene_id}` | 恢复内置背景或移除自建场景。移除当前自建场景时回到跟随活动。 |
| GET `/life/scene-assets/{digest}` | 角色所有者及启用的壁纸客户端读取授权的 WebP 背景。 |
| GET `/body` | 读取健康状态、合成体温、体力、饥饿、如厕需求及姿态。 |
| PUT `/body` | 所有者设定测试用的 `temperature_c` 与 `unwell`。可用来模拟健康、身体不适和发烧。 |

`anchors` 由 `center`、`desk`、`counter`、`rest` 四项组成，各项传入 0–100 的整数 `x`、`y`。 `sprite_scale` 为 10–60 的整数。`/life` 的 `scene`、`body` 使用同一读快照。关闭场景时 `scene` 返回 `null`。 [OpenAPI](../schemas/openapi.v1.json)

## 实际效果

[场景编辑器](images/scene-editor.png) · [导入后显示的房间](images/imported-room.png)

## 参考资料

1. Pillow. [Image file formats · WebP](https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#webp).
2. Electron. [Offscreen Rendering](https://www.electronjs.org/docs/latest/tutorial/offscreen-rendering/).
