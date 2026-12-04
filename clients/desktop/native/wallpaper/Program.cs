using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

[ComImport, Guid("B92B56A9-8B55-4E14-9A89-0199BBB6F93B"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IDesktopWallpaper {
    [PreserveSig] int SetWallpaper([MarshalAs(UnmanagedType.LPWStr)] string id, [MarshalAs(UnmanagedType.LPWStr)] string path);
    [PreserveSig] int GetWallpaper([MarshalAs(UnmanagedType.LPWStr)] string id, out IntPtr path);
    [PreserveSig] int GetMonitorDevicePathAt(uint index, out IntPtr id);
    [PreserveSig] int GetMonitorDevicePathCount(out uint count);
    [PreserveSig] int GetMonitorRECT([MarshalAs(UnmanagedType.LPWStr)] string id, out DesktopRect rect);
    [PreserveSig] int SetBackgroundColor(uint color);
    [PreserveSig] int GetBackgroundColor(out uint color);
    [PreserveSig] int SetPosition(uint position);
    [PreserveSig] int GetPosition(out uint position);
    [PreserveSig] int SetSlideshow(IntPtr items);
    [PreserveSig] int GetSlideshow(out IntPtr items);
    [PreserveSig] int SetSlideshowOptions(uint options, uint interval);
    [PreserveSig] int GetSlideshowOptions(out uint options, out uint interval);
    [PreserveSig] int AdvanceSlideshow([MarshalAs(UnmanagedType.LPWStr)] string id, uint direction);
    [PreserveSig] int GetStatus(out uint flags);
}

[StructLayout(LayoutKind.Sequential)]
internal struct DesktopRect {
    public int Left;
    public int Top;
    public int Right;
    public int Bottom;
}

internal sealed class DesktopWallpaper : IDisposable {
    private readonly IDesktopWallpaper service = (IDesktopWallpaper)Activator.CreateInstance(
        Type.GetTypeFromCLSID(new Guid("C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD"), true)!)!;

    private static string TakeString(IntPtr pointer) {
        try { return Marshal.PtrToStringUni(pointer) ?? ""; }
        finally { if (pointer != IntPtr.Zero) Marshal.FreeCoTaskMem(pointer); }
    }

    public string[] Monitors() {
        Marshal.ThrowExceptionForHR(service.GetMonitorDevicePathCount(out uint count));
        if (count > 64) throw new InvalidOperationException();
        string[] ids = new string[count];
        for (uint i = 0; i < count; i++) {
            Marshal.ThrowExceptionForHR(service.GetMonitorDevicePathAt(i, out IntPtr pointer));
            ids[i] = TakeString(pointer);
        }
        return ids;
    }

    public string Get(string id) {
        Marshal.ThrowExceptionForHR(service.GetWallpaper(id, out IntPtr pointer));
        return TakeString(pointer);
    }

    public bool IsStatic() {
        Marshal.ThrowExceptionForHR(service.GetStatus(out uint flags));
        // 幻灯片和受远程会话限制的图像不接管。是否有可恢复图片再按显示器确认。
        return (flags & 6) == 0;
    }

    public string CompareAndSet(string id, string expected, string desired) {
        if (!IsStatic()) return "unsupported";
        if (!String.Equals(Get(id), expected, StringComparison.OrdinalIgnoreCase)) return "changed";
        if (!File.Exists(desired) || service.SetWallpaper(id, desired) < 0) return "failed";
        return String.Equals(Get(id), desired, StringComparison.OrdinalIgnoreCase) ? "applied" : "failed";
    }

    public void Dispose() => Marshal.FinalReleaseComObject(service);
}

internal static class Program {
    [STAThread]
    public static int Main(string[] args) {
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);
        try {
            if (args.Length != 1 || args[0] is not ("inspect" or "replace")) return 2;
            using DesktopWallpaper wallpaper = new();
            string[] ids = wallpaper.Monitors();
            if (args[0] == "inspect") {
                Console.WriteLine(JsonSerializer.Serialize(new {
                    @static = wallpaper.IsStatic(), monitors = ids.Select(id => {
                        string path = wallpaper.Get(id);
                        return new { id, path, restorable = File.Exists(path) };
                    }),
                }));
            } else {
                using JsonDocument input = JsonDocument.Parse(Console.In.ReadToEnd());
                JsonElement entries = input.RootElement.GetProperty("changes");
                if (entries.GetArrayLength() > 64) return 2;
                List<object> results = new();
                foreach (JsonElement entry in entries.EnumerateArray()) {
                    string id = entry.GetProperty("id").GetString()!;
                    string status = ids.Contains(id, StringComparer.Ordinal) ? wallpaper.CompareAndSet(id,
                        entry.GetProperty("expected").GetString()!, entry.GetProperty("desired").GetString()!) : "missing";
                    results.Add(new { id, status });
                }
                Console.WriteLine(JsonSerializer.Serialize(new { results }));
            }
            return 0;
        } catch (Exception) {
            Console.WriteLine("{\"error\":\"windows_wallpaper_unavailable\"}");
            return 1;
        }
    }
}
