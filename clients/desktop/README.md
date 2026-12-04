# Makotsu 桌面客户端

默认角色是 Makotsu。桌宠在系统桌面的透明窗口里显示，待机时正面朝向。点击角色可进入已开启的聊天演练，也可查看她正在做什么。拖动角色可移动位置，透明部分交给桌面上的其他程序。生活壁纸预览独立开启，按同一个角色修订展现已提交的活动。 [W8 设计与状态](../../docs/desktop-room.md)

## 启动

先启动本机接入服务和角色运行器。在核心 `.env` 配置两条互不相同的只读令牌，每条至少 32 字节，执行 `digital-life-seed` 补齐授权。打开核心的 `/settings`，用所有者令牌登录，在「展示插件」按需启用桌面宠物和生活壁纸。

桌面客户端进程也需要相应的环境变量 `DL_DESKTOP_PET_TOKEN` 和 `DL_LIFE_WALLPAPER_TOKEN`。只启用一项时，只需提供那一项的令牌。令牌留在主进程。服务默认是 `http://127.0.0.1:8765`，角色默认是 `test-roommate`，可用 `DL_DESKTOP_URL` 和 `DL_DESKTOP_CHARACTER_ID` 覆盖。地址必须是本机环回。 [核心启动说明](../../README.md) · [展示接口](../../docs/presentation-plugins.md)

源码启动需要 Node.js 24 和 npm。在本目录配置上述变量后执行 `npm ci` 和 `npm start`。

从测试候选包启动时，Windows 执行 `Makotsu.exe`，Linux 解压后执行 `Makotsu`，macOS 解压后使用 `Makotsu.app`。需注入进程环境时，macOS 可从终端执行 `Makotsu.app/Contents/MacOS/Electron`。macOS 候选采用临时签名，Linux 桌面依赖发行版提供的 Electron 系统库和沙箱支持。 [候选包和窗体验收](https://github.com/shiina-makotsu/digital-life/actions/workflows/desktop-check.yml)

## 使用

- 桌宠配置并授权后随客户端加载。托盘可以显示、隐藏或切换桌宠的点击穿透。
- 在托盘选择「生活壁纸预览」打开场景。角色活动、睡眠、房间时钟与已提交游戏帧显示在预览窗口里。Windows 可另选「启用 Windows 生活壁纸」，随活动更换系统图片，关闭或退出时恢复原图。 [Windows 系统壁纸与恢复](../../docs/windows-wallpaper.md)
- 临时断线时保持最后一次同步的画面。核心撤回插件授权时关闭对应显示窗口。重新启用授权以后，从托盘再打开即可恢复。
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

验收工作流为 Windows、Linux 及两种 macOS 架构构建候选包。`smoke.js` 实际启动 Electron，验证内置角色和动作图集、两份独立授权及投影一致性，输出 PNG 和附带提交号、运行号、状态修订的验收记录。Windows 从源码打包需要 .NET 8 SDK 编译内置宿主，发布包已包含其运行依赖。多显示器 DPI、系统图标层和 Linux 窗口协议的差异单列验证。
