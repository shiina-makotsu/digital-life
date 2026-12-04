using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

[ComImport, Guid("6D5140C1-7436-11CE-8034-00AA006009FA"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IShellServiceProvider {
    [PreserveSig] int QueryService(ref Guid service, ref Guid iid, out IntPtr result);
}

[ComImport, Guid("000214E2-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IShellBrowser {
    // 保留 IShellBrowser 继承的 IOleWindow 及其余槽位顺序。
    [PreserveSig] int GetWindow(out IntPtr hwnd);
    [PreserveSig] int ContextSensitiveHelp(int enter);
    [PreserveSig] int InsertMenusSB(IntPtr menu, IntPtr widths);
    [PreserveSig] int SetMenuSB(IntPtr menu, IntPtr oleMenu, IntPtr window);
    [PreserveSig] int RemoveMenusSB(IntPtr menu);
    [PreserveSig] int SetStatusTextSB(IntPtr text);
    [PreserveSig] int EnableModelessSB(int enable);
    [PreserveSig] int TranslateAcceleratorSB(IntPtr msg, ushort id);
    [PreserveSig] int BrowseObject(IntPtr pidl, uint flags);
    [PreserveSig] int GetViewStateStream(uint mode, out IntPtr stream);
    [PreserveSig] int GetControlWindow(uint id, out IntPtr hwnd);
    [PreserveSig] int SendControlMsg(uint id, uint message, UIntPtr wParam, IntPtr lParam, out IntPtr result);
    [PreserveSig] int QueryActiveShellView(out IntPtr view);
}

[ComImport, Guid("000214E3-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IShellViewWindow {
    [PreserveSig] int GetWindow(out IntPtr hwnd);
}

[StructLayout(LayoutKind.Sequential)]
internal struct Point {
    public int X;
    public int Y;
}

[ComImport, Guid("CDE725B0-CCC9-4519-917E-325D72FAB4CE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IFolderView {
    [PreserveSig] int GetCurrentViewMode(out uint mode);
    [PreserveSig] int SetCurrentViewMode(uint mode);
    [PreserveSig] int GetFolder(ref Guid iid, out IntPtr folder);
    [PreserveSig] int Item(int index, out IntPtr item);
    [PreserveSig] int ItemCount(uint flags, out int count);
    [PreserveSig] int Items(uint flags, ref Guid iid, out IntPtr items);
    [PreserveSig] int GetSelectionMarkedItem(out int index);
    [PreserveSig] int GetFocusedItem(out int index);
    [PreserveSig] int GetItemPosition(IntPtr item, out Point point);
    [PreserveSig] int GetSpacing(out Point point);
    [PreserveSig] int GetDefaultSpacing(out Point point);
    [PreserveSig] int GetAutoArrange();
    [PreserveSig] int SelectItem(int item, uint flags);
    [PreserveSig] int SelectAndPositionItems(
        uint count, [MarshalAs(UnmanagedType.LPArray, SizeParamIndex = 0)] IntPtr[] items,
        ref Point point, uint flags);
}

internal sealed class DesktopView : IDisposable {
    private const uint ViewAll = 2;
    private const uint FileSystemPath = 0x80058000;
    private const uint PositionItem = 0x80;
    private readonly IFolderView view;
    private readonly object shellView;
    private readonly IntPtr window;
    private readonly IntPtr desktop;
    public bool CanPlace => view.GetAutoArrange() == 1;

    [DllImport("shell32.dll")]
    private static extern int SHGetSpecialFolderLocation(IntPtr owner, int folder, out IntPtr pidl);
    [DllImport("shell32.dll")]
    private static extern IntPtr ILCombine(IntPtr parent, IntPtr child);
    [DllImport("shell32.dll")]
    private static extern void ILFree(IntPtr pidl);
    [DllImport("shell32.dll")]
    private static extern int SHGetNameFromIDList(IntPtr pidl, uint nameType, out IntPtr name);
    [DllImport("user32.dll")]
    private static extern bool ClientToScreen(IntPtr window, ref Point point);
    [DllImport("user32.dll")]
    private static extern bool ScreenToClient(IntPtr window, ref Point point);

    public DesktopView() {
        shellView = ActiveView();
        try {
            view = (IFolderView)shellView;
            Marshal.ThrowExceptionForHR(((IShellViewWindow)shellView).GetWindow(out window));
            Marshal.ThrowExceptionForHR(SHGetSpecialFolderLocation(IntPtr.Zero, 0, out desktop));
        } catch {
            Marshal.ReleaseComObject(shellView);
            throw;
        }
    }

    private static object ActiveView() {
        var clsid = new Guid("9BA05972-F6A8-11CF-A442-00A0C90A8F39");
        dynamic windows = Activator.CreateInstance(Type.GetTypeFromCLSID(clsid, true)!)!;
        object? dispatch = null;
        IShellBrowser? browser = null;
        IntPtr browserPointer = IntPtr.Zero;
        IntPtr viewPointer = IntPtr.Zero;
        try {
            object location = 0;
            object root = null!;
            // SWC_DESKTOP 与 SWFO_NEEDDISPATCH 返回当前 Explorer 桌面视图。
            dispatch = windows.FindWindowSW(ref location, ref root, 8, out int _, 1);
            var provider = (IShellServiceProvider)(dispatch ?? throw new InvalidOperationException());
            var serviceId = new Guid("4C96BE40-915C-11CF-99D3-00AA004AE837");
            var interfaceId = typeof(IShellBrowser).GUID;
            Marshal.ThrowExceptionForHR(provider.QueryService(ref serviceId, ref interfaceId, out browserPointer));
            browser = (IShellBrowser)Marshal.GetObjectForIUnknown(browserPointer);
            Marshal.ThrowExceptionForHR(browser.QueryActiveShellView(out viewPointer));
            return Marshal.GetObjectForIUnknown(viewPointer);
        } finally {
            if (viewPointer != IntPtr.Zero) Marshal.Release(viewPointer);
            if (browser != null) Marshal.ReleaseComObject(browser);
            if (browserPointer != IntPtr.Zero) Marshal.Release(browserPointer);
            if (dispatch != null) Marshal.ReleaseComObject(dispatch);
            Marshal.ReleaseComObject((object)windows);
        }
    }

    private string? PathFor(IntPtr item) {
        var absolute = ILCombine(desktop, item);
        if (absolute == IntPtr.Zero) return null;
        try {
            if (SHGetNameFromIDList(absolute, FileSystemPath, out var name) != 0) return null;
            try { return Marshal.PtrToStringUni(name); }
            finally { Marshal.FreeCoTaskMem(name); }
        } finally { ILFree(absolute); }
    }

    private int Count() {
        Marshal.ThrowExceptionForHR(view.ItemCount(ViewAll, out int count));
        return Math.Min(2048, count);
    }

    public List<object> List() {
        var result = new List<object>();
        int count = Count();
        for (int index = 0; index < count; index++) {
            if (view.Item(index, out var item) != 0 || item == IntPtr.Zero) continue;
            try {
                var path = PathFor(item);
                if (path == null || view.GetItemPosition(item, out var point) != 0
                    || !ClientToScreen(window, ref point)) continue;
                result.Add(new { path, point = new { x = point.X, y = point.Y } });
            } finally { Marshal.FreeCoTaskMem(item); }
        }
        return result;
    }

    public string Place(string path, Point point) {
        if (!CanPlace) return "desktop_auto_arrange";
        if (!ScreenToClient(window, ref point)) return "desktop_icon_unavailable";
        int count = Count();
        for (int index = 0; index < count; index++) {
            if (view.Item(index, out var item) != 0 || item == IntPtr.Zero) continue;
            try {
                if (!String.Equals(path, PathFor(item), StringComparison.OrdinalIgnoreCase)) continue;
                if (view.SelectAndPositionItems(1, new[] { item }, ref point, PositionItem) == 0) return "ok";
                return "desktop_place_failed";
            } finally { Marshal.FreeCoTaskMem(item); }
        }
        return "desktop_icon_unavailable";
    }

    public void Dispose() {
        Marshal.FreeCoTaskMem(desktop);
        Marshal.ReleaseComObject(shellView);
    }
}

internal static class Program {
    [DllImport("user32.dll")]
    private static extern bool SetProcessDpiAwarenessContext(IntPtr awareness);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true, ExactSpelling = true)]
    private static extern bool MoveFileExW(string source, string destination, uint flags);

    [STAThread]
    public static int Main(string[] args) {
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);
        try {
            if (args.Length != 1) return 2;
            if (args[0] == "move-file") {
                using var input = JsonDocument.Parse(Console.In.ReadToEnd());
                var source = input.RootElement.GetProperty("source").GetString()!;
                var destination = input.RootElement.GetProperty("destination").GetString()!;
                if (!Path.IsPathFullyQualified(source) || !Path.IsPathFullyQualified(destination)) return 2;
                // 仅在同一卷重命名；不允许替换目标文件或递归拷贝后删除源文件。
                bool moved = MoveFileExW(source, destination, 0);
                int error = Marshal.GetLastWin32Error();
                Console.WriteLine(JsonSerializer.Serialize(new { status = moved ? "ok" :
                    error is 80 or 183 ? "desktop_move_conflict" : "desktop_move_failed" }));
                return 0;
            }
            SetProcessDpiAwarenessContext(new IntPtr(-4));
            if (args[0] == "mouse") return MouseInput.Run();
            using var desktop = new DesktopView();
            if (args[0] == "list") {
                Console.WriteLine(JsonSerializer.Serialize(new { items = desktop.List(), canPlace = desktop.CanPlace }));
            } else if (args[0] == "place") {
                using var input = JsonDocument.Parse(Console.In.ReadToEnd());
                var location = input.RootElement.GetProperty("point");
                var position = new Point { X = location.GetProperty("x").GetInt32(), Y = location.GetProperty("y").GetInt32() };
                var path = input.RootElement.GetProperty("path").GetString()!;
                if (!Path.IsPathFullyQualified(path)) return 2;
                var status = desktop.Place(path, position);
                Console.WriteLine(JsonSerializer.Serialize(new { status }));
            } else return 2;
            return 0;
        } catch {
            Console.WriteLine("{\"error\":\"desktop_native_unavailable\"}");
            return 1;
        }
    }
}
