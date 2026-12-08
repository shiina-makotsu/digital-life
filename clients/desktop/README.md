# Makotsu 桌面客户端

默认角色是 Makotsu。桌宠在系统桌面的透明窗口里显示，待机时正面朝向。单击可打招呼，双击可打开已启用的简易对话。右键菜单可查看和操作桌面物件。拖动角色可移动位置，透明部分交给桌面上的其他程序。生活壁纸预览独立开启，按同一个角色修订展现已提交的活动。 [W8 设计与状态](../../docs/desktop-room.md)

## 启动

使用合包的启动脚本即可连同核心启动 Makotsu。默认只开启桌宠。托盘中的「管理桌面插件」与本机 `/settings` 都能打开设置页，独立启停、卸载和重新安装两项内置插件。 [合包安装与升级](../../packaging/RELEASE.md)

独立从源码运行时，先启动接入服务和角色运行器。在核心配置对应的只读凭证，执行 `digital-life-seed` 并从设置页启用要验证的插件。向桌面进程传入对应的 `DL_DESKTOP_PET_TOKEN` 或 `DL_LIFE_WALLPAPER_TOKEN`。服务默认是 `http://127.0.0.1:8765`，角色默认是 `test-roommate`，可用 `DL_DESKTOP_URL` 和 `DL_DESKTOP_CHARACTER_ID` 覆盖。 [展示接口](../../docs/presentation-plugins.md)

源码启动需要 Node.js 24 和 npm。在本目录配置上述变量后执行 `npm ci` 和 `npm start`。

## 使用

- 桌宠配置并授权后随客户端加载。托盘可以显示、隐藏或切换桌宠的点击穿透。
- 在设置页启用「生活壁纸」后出现场景预览。角色活动、睡眠、房间时钟与已提交游戏帧显示在预览窗口里。Windows 可在壁纸托盘另选「启用 Windows 生活壁纸」，随活动更换系统图片，关闭或退出时恢复原图。 [Windows 系统壁纸与恢复](../../docs/windows-wallpaper.md)
- 临时断线时保持最后一次同步的画面。核心撤回插件授权时关闭对应显示窗口。合包启动器会根据设置重新启动启用的插件。
- 动效使用随包的正面待机图集，包括蹲坐、坐椅子、趴着、侧躺、伸懒腰、点头、整理衣服等。锁屏、挂起、隐藏及减少动效时会暂停相应刷新或动画。 [Makotsu 图集](room/assets/makotsu/README.md)

## 聊天演练

同一配置下启用 `DL_SIMULATED_SOCIAL=1`，为核心及桌面进程配好独立的 `DL_FIXTURE_DESKTOP_TOKEN`，然后重新运行 `digital-life-seed` 并重启。角色能根据当下活动选择回应、稍后再聊或保持安静。作用域为合成角色 `test-roommate`、账号 `sim-desktop-account` 和私聊 `sim-desktop-private`，收件和递送可在离线测试环境回放。

先前的普通房间窗与动作预览供开发者对照。设置 `DL_DESKTOP_LEGACY_REHEARSAL=1` 和旧的 `DL_DESKTOP_TOKEN` 可以开启原型；此设置适合复跑旧演练和动作预览。

## 验证

```sh
npm test
node smoke.js
python package_desktop.py
node smoke.js --plugins --packaged
npm exec -- electron smoke-wallpaper-app.js
```

桌面验收工作流为 Windows、Linux 及两种 macOS 架构构建内部暂存程序。`smoke.js` 实际启动 Electron，验证内置角色和动作图集、两份独立授权及投影一致性，输出 PNG 和包含提交号、运行号、状态修订的验收记录。Windows 构建需要 .NET 8 SDK，合包包含宿主的运行依赖。 [窗体验收](https://github.com/shiina-makotsu/digital-life/actions/workflows/desktop-check.yml)

「鼠标操作」可在真实桌面窗口中移动、点击、滚动或拖拽。每次在桌宠或托盘面板选动作和目标，Esc 可停止。Linux 需要可用的 X11 XTEST，macOS 需授予鼠标控制权限。 [操作说明](../../docs/desktop-files.md#系统鼠标操作)
