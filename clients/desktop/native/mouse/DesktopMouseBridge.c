// 一个短寿命的本机助手。父进程断开管道时也会松开本次合成的按钮。
#include <signal.h>
#include <stdio.h>
#include <string.h>

static int held = -1, click_count;
static volatile sig_atomic_t stopping;
static void stop(int signum) { (void)signum; stopping = 1; }

#ifdef __APPLE__
#include <ApplicationServices/ApplicationServices.h>

static const char *initialize(int prompt) {
    const bool granted = prompt ? CGRequestPostEventAccess() : CGPreflightPostEventAccess();
    return granted ? NULL : "mouse_permission_required";
}

static int position(int *x, int *y, int *pressed) {
    CGEventRef event = CGEventCreate(NULL);
    if (!event) return 0;
    CGPoint point = CGEventGetLocation(event);
    CFRelease(event);
    *x = (int)point.x;
    *y = (int)point.y;
    *pressed = 0;
    for (int i = 0; i < 5; i++)
        *pressed |= CGEventSourceButtonState(kCGEventSourceStateCombinedSessionState, (CGMouseButton)i);
    return 1;
}

static int post(CGEventRef event) {
    if (!event) return 0;
    CGEventPost(kCGHIDEventTap, event);
    CFRelease(event);
    return 1;
}

static int move(int x, int y) {
    const CGPoint point = CGPointMake(x, y);
    uint32_t displays = 0;
    CGDirectDisplayID display_id;
    if (CGGetDisplaysWithPoint(point, 1, &display_id, &displays) != kCGErrorSuccess || !displays) return 0;
    CGEventType type = held < 0 ? kCGEventMouseMoved
        : held == 0 ? kCGEventLeftMouseDragged
        : held == 1 ? kCGEventRightMouseDragged : kCGEventOtherMouseDragged;
    return post(CGEventCreateMouseEvent(NULL, type, point, (CGMouseButton)(held < 0 ? 0 : held)));
}

static int button(int which, int pressed, int count) {
    int x, y, unused;
    if (!position(&x, &y, &unused)) return 0;
    CGEventType type = which == 0 ? (pressed ? kCGEventLeftMouseDown : kCGEventLeftMouseUp)
        : which == 1 ? (pressed ? kCGEventRightMouseDown : kCGEventRightMouseUp)
        : pressed ? kCGEventOtherMouseDown : kCGEventOtherMouseUp;
    CGEventRef event = CGEventCreateMouseEvent(NULL, type, CGPointMake(x, y), (CGMouseButton)which);
    if (!event) return 0;
    static int64_t event_number = 0;
    if (pressed) event_number++;
    CGEventSetIntegerValueField(event, kCGMouseEventClickState, count);
    CGEventSetIntegerValueField(event, kCGMouseEventButtonNumber, which);
    CGEventSetIntegerValueField(event, kCGMouseEventNumber, event_number);
    return post(event);
}

static int wheel(int y, int x) {
    return post(CGEventCreateScrollWheelEvent(NULL, kCGScrollEventUnitLine, 2, -y, -x));
}

static void dispose(void) {}

#else
#include <dlfcn.h>
#include <stdlib.h>

typedef struct _XDisplay Display;
typedef unsigned long Window;
static void *x11, *xtst;
static Display *display;
static Window root;
static int screen_number;
static int (*query_pointer)(Display *, Window, Window *, Window *, int *, int *, int *, int *, unsigned int *);
static int (*fake_motion)(Display *, int, int, int, unsigned long);
static int (*fake_button)(Display *, unsigned int, int, unsigned long);
static int (*pointer_mapping)(Display *, unsigned char *, int);
static int (*width)(Display *, int), (*height)(Display *, int);
static int (*sync_events)(Display *, int), (*close_display)(Display *);

static const char *initialize(int prompt) {
    (void)prompt;
    const char *session = getenv("XDG_SESSION_TYPE");
    const char *wayland = getenv("WAYLAND_DISPLAY");
    if ((session && !strcmp(session, "wayland")) || (wayland && *wayland))
        return "mouse_wayland_unavailable";
    x11 = dlopen("libX11.so.6", RTLD_NOW | RTLD_LOCAL);
    xtst = dlopen("libXtst.so.6", RTLD_NOW | RTLD_LOCAL);
    if (!x11 || !xtst) return "mouse_x11_unavailable";
    Display *(*open_display)(const char *) = dlsym(x11, "XOpenDisplay");
    int (*default_screen)(Display *) = dlsym(x11, "XDefaultScreen");
    Window (*default_root)(Display *) = dlsym(x11, "XDefaultRootWindow");
    int (*query_extension)(Display *, int *, int *, int *, int *) = dlsym(xtst, "XTestQueryExtension");
    query_pointer = dlsym(x11, "XQueryPointer");
    pointer_mapping = dlsym(x11, "XGetPointerMapping");
    sync_events = dlsym(x11, "XSync");
    close_display = dlsym(x11, "XCloseDisplay");
    width = dlsym(x11, "XDisplayWidth");
    height = dlsym(x11, "XDisplayHeight");
    fake_motion = dlsym(xtst, "XTestFakeMotionEvent");
    fake_button = dlsym(xtst, "XTestFakeButtonEvent");
    if (!open_display || !default_screen || !default_root || !query_extension ||
        !query_pointer || !pointer_mapping || !sync_events || !close_display || !width ||
        !height || !fake_motion || !fake_button) return "mouse_x11_unavailable";
    display = open_display(NULL);
    int a, b, c, d;
    if (!display || !query_extension(display, &a, &b, &c, &d)) return "mouse_x11_unavailable";
    screen_number = default_screen(display);
    root = default_root(display);
    return NULL;
}

static int position(int *x, int *y, int *pressed) {
    Window window_root, child;
    int local_x, local_y;
    unsigned int mask;
    if (!query_pointer(display, root, &window_root, &child, x, y, &local_x, &local_y, &mask)) return 0;
    *pressed = (mask & 0x700u) != 0;
    return 1;
}

static int move(int x, int y) {
    if (x < 0 || y < 0 || x >= width(display, screen_number) || y >= height(display, screen_number)) return 0;
    if (!fake_motion(display, screen_number, x, y, 0)) return 0;
    sync_events(display, 0);
    return 1;
}

// X11 的键号按设备映射查找，保留系统调换主键和副键的设置。
static unsigned int physical_button(unsigned int logical) {
    unsigned char map[256];
    int count = pointer_mapping(display, map, sizeof map);
    for (int i = 0; i < count && i < (int)sizeof map; i++)
        if (map[i] == logical) return (unsigned int)i + 1;
    return 0;
}

static unsigned int pressed_button;
static int button(int which, int pressed, int count) {
    static const unsigned int buttons[] = {1, 3, 2, 8, 9};
    (void)count;
    unsigned int key = pressed ? physical_button(buttons[which]) : pressed_button;
    if (!key || !fake_button(display, key, pressed, 0)) return 0;
    sync_events(display, 0);
    pressed_button = pressed ? key : 0;
    return 1;
}

static int steps(int amount, unsigned int negative, unsigned int positive) {
    if (!amount) return 1;
    unsigned int key = physical_button(amount < 0 ? negative : positive);
    if (!key) return 0;
    for (int i = 0; i < abs(amount); i++) {
        if (!fake_button(display, key, 1, 0) || !fake_button(display, key, 0, 0)) return 0;
    }
    return 1;
}

static int wheel(int y, int x) {
    int ok = steps(y, 4, 5) && steps(x, 6, 7);
    sync_events(display, 0);
    return ok;
}

static void dispose(void) {
    if (display && close_display) close_display(display);
    if (xtst) dlclose(xtst);
    if (x11) dlclose(x11);
}
#endif

int main(int argc, char *argv[]) {
    if (argc != 2 || (strcmp(argv[1], "mouse") && strcmp(argv[1], "request"))) return 2;
    const int prompt = !strcmp(argv[1], "request");
    struct sigaction handler = {.sa_handler = stop};
    sigemptyset(&handler.sa_mask);
    sigaction(SIGTERM, &handler, NULL);
    sigaction(SIGINT, &handler, NULL);
    signal(SIGPIPE, SIG_IGN);
    setvbuf(stdout, NULL, _IOLBF, 0);

    const char *error = initialize(prompt);
    if (error) { puts(error); dispose(); return 0; }
    puts("ready");
    char line[128];
    while (!prompt && !stopping && fgets(line, sizeof line, stdin)) {
        int a, b, pressed;
        char tail;
        const char *result = "mouse_invalid";
        if (!strcmp(line, "state\n")) {
            if (position(&a, &b, &pressed)) { printf("point %d %d %d\n", a, b, !!pressed); continue; }
            result = "mouse_system_blocked";
        } else if (sscanf(line, "move %7d %7d %c", &a, &b, &tail) == 2) {
            result = move(a, b) ? "ok" : "mouse_system_blocked";
        } else if (sscanf(line, "down %2d %2d %c", &a, &b, &tail) == 2 &&
                   held < 0 && a >= 0 && a < 5 && b >= 1 && b <= 3) {
            if (!position(&(int){0}, &(int){0}, &pressed)) result = "mouse_system_blocked";
            else if (pressed) result = "mouse_button_busy";
            else if (button(a, 1, b)) { held = a; click_count = b; result = "ok"; }
            else result = "mouse_system_blocked";
        } else if (!strcmp(line, "up\n") && held >= 0) {
            if (button(held, 0, click_count)) { held = -1; result = "ok"; }
            else result = "mouse_system_blocked";
        } else if (sscanf(line, "wheel %3d %3d %c", &a, &b, &tail) == 2 &&
                   a >= -20 && a <= 20 && b >= -20 && b <= 20) {
            result = wheel(a, b) ? "ok" : "mouse_system_blocked";
        }
        if (puts(result) == EOF) break;
    }
    if (held >= 0) button(held, 0, click_count);
    dispose();
    return 0;
}
