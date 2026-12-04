# 桌宠的本机桌面操作

右键点击 Makotsu，或从系统托盘打开「桌面文件」。面板列出本机个人桌面的文件与目录。选中对象后，角色会在可定位的桌面环境中跑到图标旁，再表演相应动作。

| 动作 | 系统结果 |
| --- | --- |
| 打开文件、打开目录 | 交给系统默认应用或文件管理器。 |
| 运行程序 | 确认目标后启动所选程序。 |
| 吃掉文件 | 播放捡起和吞下动画，将文件送进系统回收站，可从那里恢复。 |
| 拖到新位置 | 选择屏幕位置后，Windows Explorer 移动原桌面图标。由 Explorer 决定对齐网格。 |
| 拖进目录 | 把文件或目录移进你选中的桌面目录。发现同名目标时保留原文件。 |

桌宠在 Windows 用 Explorer 的图标位置走到文件旁。Windows 若开启自动排列，可拖进目录。macOS、Linux 和无法查询 Explorer 布局的环境可在操作前点出图标位置。部分 Wayland 环境限制应用移动窗口。文件打开、回收和同卷移动使用系统操作。自主操作在无位置数据时会在桌宠当前位置播放动作。 [Windows Explorer 图标位置](https://devblogs.microsoft.com/oldnewthing/20211122-00/?p=105948) · [Electron 本机文件操作](https://www.electronjs.org/docs/latest/api/shell) · [macOS FileManager](https://developer.apple.com/documentation/foundation/filemanager/moveitem%28atpath%3Atopath%3A%29)

## 系统鼠标操作

右键 Makotsu，切到「鼠标操作」，也可从托盘直接进入。选定动作后点击画面取点，或者把光标停在目标上按 F8 取点。拖拽依次选起点和终点。F8 取点适合已经打开的菜单和弹出窗口。

- 左键、右键、中键和前进、后退侧键都可以单击、双击、三击、按住或拖拽。移动和悬停、纵向和横向滚动也会产生真实的系统鼠标输入。
- Makotsu 会走到目标旁再动手，拖拽时沿实际光标路径移动。按 Esc 或挪动自己的鼠标可以停止，正在按住的键会释放。
- Windows 受系统输入完整性检查约束。macOS 需先从面板申请鼠标控制权限。Linux 支持 X11，Wayland 会话会提示当前系统接口不可用。 [Win32 输入](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput) · [macOS Core Graphics](https://developer.apple.com/documentation/coregraphics/cgeventpost) · [X11 XTEST](https://www.x.org/docs/Xext/xtestlib.pdf)

系统鼠标操作由本机界面逐次启动。操作记录只确认已向系统发送鼠标输入，操作结果以目标窗口显示为准。自主整理、回收和运行继续使用针对具体文件的一次性授权。

## 自主授权

在「自主操作」选中文件和操作。整理时可选择移入的目录，回收和运行均可选择「执行前确认」或「允许自主」。选择确认后，桌宠会显示待确认提示，你可以在文件面板执行或跳过。选择允许自主后，角色会在符合作息的活动中执行一次。每项授权可独立撤销，执行后会核销。

授权会绑定文件和移动目标的身份。同名替换后的文件需要重新授权。自动运行的程序还会核对授权时的内容哈希，适用于可以核对完整内容的单个可执行文件。应用包和快捷方式可以从面板手动打开。打开程序时不会附加指令或命令行参数。

实际操作和最近记录保存在桌宠的本机配置。自动整理由当前清理、用电脑等活动和授权一起决定，无需调用模型。聊天和网页生命投影不提供操作本机文件的入口。锁屏、休眠和切离桌宠时会取消仍在等待或走位中的操作。

## 本机接口与验收

Electron 主进程在本机操作面板接收 `desktop-actions:submit`。文件操作传入当次查询产生的文件 ID、操作类型及可选目标目录 ID。鼠标操作传入动作、按键或滚动方向和取点方式。主进程另外接收取点，并把动作阶段传给桌宠窗口。文件绝对路径由主进程管理。

实测使用临时桌面中的样例文件。验收先让桌宠按一次性授权整理文件，再确认回收另一份样例并核对回收结果。 [授权面板](images/desktop-file-authorization.png) · [吞下文件的动作帧](images/desktop-file-eating.png)

鼠标验收通过真实系统输入取点，另开应用窗口接收并核对双击、右键、中键、上下和左右滚动及拖放。长按中断时读取系统按键状态，确认提前松键。结果和界面截图随桌面验收产物保存。

## 参考资料

1. Raymond Chen. [A reminder about the correct way of accessing and manipulating the position of icons on the desktop](https://devblogs.microsoft.com/oldnewthing/20211122-00/?p=105948).
2. Microsoft Learn. [IFolderView::GetItemPosition](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-ifolderview-getitemposition) · [IFolderView::SelectAndPositionItems](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nf-shobjidl_core-ifolderview-selectandpositionitems).
3. Electron. [shell](https://www.electronjs.org/docs/latest/api/shell).
4. Apple. [FileManager.moveItem(atPath:toPath:)](https://developer.apple.com/documentation/foundation/filemanager/moveitem%28atpath%3Atopath%3A%29).
5. Microsoft Learn. [SendInput function](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput).
6. Apple. [CGEventPost](https://developer.apple.com/documentation/coregraphics/cgeventpost) · [CGRequestPostEventAccess](https://developer.apple.com/documentation/coregraphics/cgrequestposteventaccess()).
7. X.Org. [XTEST Extension Library](https://www.x.org/docs/Xext/xtestlib.pdf).
