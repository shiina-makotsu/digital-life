# 场景

「场景」是内置插件。服务器首装默认使用场景，桌面合包首装默认使用桌宠。在「插件」开启任意一项时，另一项会自动关闭。切回「场景」后可继续使用已经导入的地点和物品。生活壁纸可以独立开启，网页总览和壁纸跟随当前活动环境。

| 当前模式 | 角色的活动地点 |
| --- | --- |
| 场景 | 从内置房间、走廊和用户导入的地点中，选择具备所需物品的地点。 |
| 桌宠 | 电脑是唯一地点。角色可以用电脑和玩内置游戏，睡眠和身体状态继续更新。 |
| 两项均关闭 | 以基础角色画面展示当前状态，核心继续运行。 |

## 导入地点

1. 用所有者令牌登录。桌宠开启时，先在「插件」开启「场景」。
2. 打开「场景」，可替换内置房间、走廊，也可通过「新建场景」加入厨房、咖啡馆、图书馆等地点。
3. 上传静态 PNG、JPEG 或 WebP 图片。宽高各为 32–4096 像素，文件最大 8 MiB。展开「调整角色位置」可设置常驻点、桌边、操作台、休息处和角色大小。
4. 保留「导入时用视觉模型识别」并保存。识别完成后在「场景物品」检查结果，可增删勾选并再次保存。也可以在上传时直接选物品，或者给旧场景点「重新识别」。
5. 「优先活动地点」用于常驻及选择同样合适的地点。在该地点做不了的事会到具备所需物品的地方完成。选择「跟随活动」时，空闲回到房间，散步优先走廊。

识图复用「设置 → 模型配置」的视觉角色，留空时跟随主模型。开启识别时，只把缩小并移除元数据的图像发送给所绑定的供应商。使用在线模型时共享现有的 `DL_MODEL_CHAT_DAY_MICROUNITS` 与 `DL_MODEL_CHAT_RATE_CEILING`。本机回环地址的模型不要求配置计费单价，也会记调用和 token 用量。未配置、超预算或识别失败时保留原图，并允许手动选物品。

自动识别按角色和图片内容去重，读取已保存场景、切换和日常活动使用物品清单，均无需再次调用模型。背景以重编码的 WebP 保存，最长边为 2560 像素。壁纸和网页使用同一份生活投影和背景。 [Pillow WebP 格式](https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#webp) · [Electron 离屏渲染](https://www.electronjs.org/docs/latest/tutorial/offscreen-rendering/)

## 活动和地点

| 物品 | 调度示例 |
| --- | --- |
| 床 | 到具备床的地点睡觉。缺少床时，身体仍可进入睡眠。 |
| 咖啡机 | 到该地点磨豆、冲煮、喝咖啡，每一步结束才进入下一步并记下操作回执。 |
| 电脑或游戏主机 | 在作息允许时使用电脑、玩内置游戏。 |
| 书籍、炉灶、手机等 | 同一套物品条件也用于阅读、做饭、使用手机等活动。 |

核心持有睡眠、体力、饥饿、手部操作和活动进度。插件提供地点以及物品清单。替换图片或切换模式后，当前画面收起在旧地点执行的活动，运行器在下一次推进时暂停原任务，符合新地点条件的任务可以续做。历史回执保留当时的地点 ID 和名称。游戏和家务是数字生活内的模拟活动。

## 接口

以下路径以 `/v1/characters/{character_id}` 开头。修改需要所有者授权以及最近一次读取的 `if_revision`，版本冲突返回 `409 scene_settings_changed`。场景 ID 是 1–40 位小写字母、数字和连字符，以字母或数字开头，保留 `auto` 和 `selection`。

| 方法与路径 | 用途 |
| --- | --- |
| GET `/scenes` | 获取场景、物品词表、识别状态和当前版本。 |
| PUT `/scenes/{scene_id}` | 写入背景、布局或 `objects` 清单。默认在新背景未提供物品时识别，可用 `detect_objects=false` 关闭。 |
| POST `/scenes/{scene_id}/recognize` | 对已导入的图片重新识别，结果反映在 `recognition` 和 `objects`。 |
| PUT `/scenes/selection` | 设置优先活动地点，`auto` 表示跟随活动。 |
| DELETE `/scenes/{scene_id}` | 恢复内置地点或移除自建地点。 |
| GET `/life/scene-assets/{digest}` | 在场景启用时读取授权的 WebP 背景。 |
| GET `/life` | 返回 `environment`、可见 `scene`、身体状态与活动。已绑定的活动带 `location_id`，电脑固定使用 `@desktop`。 |

落脚点 `center`、`desk`、`counter`、`rest` 的 `x`、`y` 采用 0–100 的整数，`sprite_scale` 为 10–60 的整数。视觉识别结果经过固定词表校验，用户提交的空数组表示确认没有这些物品。 [OpenAPI 契约](../schemas/openapi.v1.json)

## 验收画面

以模拟视觉供应商验收识图接口。画面和活动来自实际运行的控制台和角色运行器。 [识别咖啡馆物品](images/scene-object-import.jpg) · [咖啡馆活动](images/scene-coffee-activity.jpg) · [切换到电脑](images/scene-desktop-exclusive.jpg)

## 参考资料

1. Pillow. [Image file formats · WebP](https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#webp).
2. Electron. [Offscreen Rendering](https://www.electronjs.org/docs/latest/tutorial/offscreen-rendering/).
