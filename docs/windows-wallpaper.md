# Windows 系统生活壁纸

项目基线修订 9 延续 W8-D03 A。生活壁纸插件随合包分发，首次处于关闭状态。启用插件后，Windows 可从托盘另行开启系统背景，按 Makotsu 提交的活动、睡眠和昼夜换图。动作与棋盘在预览中连续播放，Linux 与 macOS 提供同样的预览。 [项目基线](../schemas/project-baseline.v1.json) · [生活投影](presentation-plugins.md)

## 开启与恢复

1. 给核心与桌面进程设置同一条专用 `DL_LIFE_WALLPAPER_TOKEN`，为桌面客户端保留各自独立的展示凭证。核心执行 `seed` 后，在 `/settings` 的「展示插件」启用生活壁纸。
2. 从桌面托盘选择「启用 Windows 生活壁纸」。Windows 先读取当前使用的图片，逐显示器记录可恢复的原路径。需要启用的屏幕应先有一张可读的系统背景图片。系统幻灯片、远程会话限制和找不到原图的屏幕保留原设置。 [Microsoft IDesktopWallpaper](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nn-shobjidl_core-idesktopwallpaper) · [GetStatus](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-idesktopwallpaper-getstatus)
3. 关闭系统壁纸、撤回插件授权或退出桌面程序时，应用恢复仍使用本程序图片的屏幕。运行期间手动设置的新壁纸会保留。异常退出后，下次启动尝试恢复。显示器临时拔掉时会保留待恢复记录，接回后重试。启用首版时只管理当时登记且有可恢复图片的显示器。 [系统壁纸与显示器](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-idesktopwallpaper-setwallpaper)

## 提交边界

| 情况 | 系统壁纸行为 |
| --- | --- |
| 游戏进行中 | 进入该活动时截取已提交的棋盘。局内每帧继续更新预览，系统壁纸等到下个活动、完成或暂停时才换图。 |
| 锁屏或系统挂起 | 暂停读取和新的渲染。解锁或恢复后以最新快照继续。 |
| 连接暂时断开 | 保持最后一张由核心活动生成的图。 |
| 授权撤销 | 停止更新并执行同一套恢复。 |
| 截图与系统应用之间出现新活动 | 旧截图失效。主进程按最新活动重取。 |
| 系统确认丢失 | 原路径与待确认图片已记录。恢复时重新向系统查询实际使用的路径。 |

离屏渲染与预览共用角色场景。每次请求以核心快照为输入，最多每 8 秒尝试换图一次，不调用模型。主进程交给 Windows 宿主的是每屏幕的预期旧图与目标新图。宿主复核当前图片，提交后再次查询实际路径。登记记录不含聊天内容或其他桌面应用信息。活动判断、画面渲染、操作系统宿主相互独立，后续连续动画可复用同一个生活投影，并替换提交端。 [Electron 离屏渲染](https://www.electronjs.org/docs/latest/tutorial/offscreen-rendering)

| 验收 | 当前验证方法 |
| --- | --- |
| 同一场景、不抢占新壁纸、崩溃后恢复 | 桌面单测覆盖独立屏幕、应用前手动换图、应用后丢回执、临时拔屏、授权或休眠时丢弃旧帧。 [桌面测试](../clients/desktop/test/wallpaper.test.js) |
| Electron 真实画面 | 三平台运行离屏渲染用例，保存同一房间的白天阅读与夜间休眠图。 |
| Windows 原生应用和恢复 | Windows 验收查看系统是否提供可恢复的静态图片，条件满足时执行应用和还原，并写入 `wallpaper-acceptance.json`。另可在用户自己的授权电脑复查多显示器与系统设置。 [桌面验收工作流](https://github.com/shiina-makotsu/digital-life/actions/workflows/desktop-check.yml) |

![壁纸渲染器实际输出的夜间睡眠画面](images/windows-wallpaper-sleep.jpg)

## 参考资料

1. Microsoft. [IDesktopWallpaper](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nn-shobjidl_core-idesktopwallpaper)、[GetStatus](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-idesktopwallpaper-getstatus) 与 [SetWallpaper](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-idesktopwallpaper-setwallpaper)。Win32 桌面壁纸界面。
2. Electron. [Offscreen Rendering](https://www.electronjs.org/docs/latest/tutorial/offscreen-rendering)。源码使用的离屏画面能力。
