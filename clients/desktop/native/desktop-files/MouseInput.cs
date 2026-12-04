using System;
using System.Globalization;
using System.Runtime.InteropServices;

internal static class MouseInput {
    [StructLayout(LayoutKind.Sequential)]
    private struct MouseEvent {
        public int X;
        public int Y;
        public uint Data;
        public uint Flags;
        public uint Time;
        public UIntPtr Extra;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Input {
        public uint Type;
        public MouseEvent Mouse;
    }

    [DllImport("user32.dll", SetLastError = true)] private static extern uint SendInput(
        uint count, [In] Input[] inputs, int size);
    [DllImport("user32.dll")] private static extern bool GetCursorPos(out Point point);
    [DllImport("user32.dll")] private static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] private static extern int GetSystemMetrics(int index);
    [DllImport("user32.dll")] private static extern IntPtr MonitorFromPoint(Point point, uint flags);

    private static readonly int[] Keys = { 1, 2, 4, 5, 6 };
    private static readonly uint[] Down = { 0x0002, 0x0008, 0x0020, 0x0080, 0x0080 };
    private static readonly uint[] Up = { 0x0004, 0x0010, 0x0040, 0x0100, 0x0100 };
    private const string Blocked = "mouse_system_blocked";

    private static bool ButtonBusy() {
        foreach (int key in Keys)
            if (GetAsyncKeyState(key) < 0) return true;
        return false;
    }

    private static Input Event(uint flags, uint data = 0, int x = 0, int y = 0) =>
        new() { Mouse = new MouseEvent { Flags = flags, Data = data, X = x, Y = y } };

    private static bool Send(params Input[] inputs) =>
        SendInput((uint)inputs.Length, inputs, Marshal.SizeOf<Input>()) == (uint)inputs.Length;

    private static bool Move(int x, int y) {
        if (MonitorFromPoint(new Point { X = x, Y = y }, 0) == IntPtr.Zero) return false;
        int width = GetSystemMetrics(78);
        int height = GetSystemMetrics(79);
        if (width <= 0 || height <= 0) return false;
        // 按虚拟桌面换算物理像素，含缩放和主屏左侧或上方的副屏。
        int normalizedX = (int)((((long)x - GetSystemMetrics(76)) * 65536 + 32768) / width);
        int normalizedY = (int)((((long)y - GetSystemMetrics(77)) * 65536 + 32768) / height);
        return Send(Event(0xc001, x: normalizedX, y: normalizedY));
    }

    private static bool Button(int held, bool down) =>
        Send(Event((down ? Down : Up)[held], held >= 3 ? (uint)(held - 2) : 0));

    private static bool Wheel(int y, int x) =>
        y != 0 && x != 0 ? Send(Event(0x0800, unchecked((uint)(-120 * y))),
                                Event(0x1000, unchecked((uint)(120 * x))))
        : y != 0 ? Send(Event(0x0800, unchecked((uint)(-120 * y))))
        : x == 0 || Send(Event(0x1000, unchecked((uint)(120 * x))));

    private static int Number(string text) =>
        int.Parse(text, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture);

    public static int Run() {
        int held = -1;
        Console.WriteLine("ready");
        try {
            string? line;
            while ((line = Console.ReadLine()) != null) {
                string result;
                try {
                    string[] fields = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
                    switch (fields[0]) {
                        case "state" when fields.Length == 1:
                            result = GetCursorPos(out Point point)
                                ? FormattableString.Invariant($"point {point.X} {point.Y} {(ButtonBusy() ? 1 : 0)}")
                                : Blocked;
                            break;
                        case "move" when fields.Length == 3:
                            result = Move(Number(fields[1]), Number(fields[2])) ? "ok" : Blocked;
                            break;
                        case "down" when fields.Length == 3 && held < 0:
                            int which = Number(fields[1]);
                            int count = Number(fields[2]);
                            if (which < 0 || which > 4 || count < 1 || count > 3) result = "mouse_invalid";
                            else if (ButtonBusy()) result = "mouse_button_busy";
                            else if (Button(which, true)) { held = which; result = "ok"; }
                            else result = Blocked;
                            break;
                        case "up" when fields.Length == 1 && held >= 0:
                            if (Button(held, false)) { held = -1; result = "ok"; }
                            else result = Blocked;
                            break;
                        case "wheel" when fields.Length == 3:
                            int y = Number(fields[1]), x = Number(fields[2]);
                            result = y < -20 || y > 20 || x < -20 || x > 20 ? "mouse_invalid"
                                : Wheel(y, x) ? "ok" : Blocked;
                            break;
                        default: result = "mouse_invalid"; break;
                    }
                } catch (Exception error) when (error is FormatException or OverflowException or IndexOutOfRangeException) {
                    result = "mouse_invalid";
                }
                Console.WriteLine(result);
            }
        } catch (System.IO.IOException) {
            // 宿主退出后输出管道可能已关闭，仍走 finally 释放按钮。
        } finally {
            if (held >= 0) Button(held, false);
        }
        return 0;
    }
}
