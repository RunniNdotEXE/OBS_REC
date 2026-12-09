/*
 * OBSFPS - tiny click-through FPS / REC indicator for OBS.
 *
 * Build (MinGW-w64 GCC):
 *   gcc OBSFPS.c -o OBSFPS.exe -O2 -s -mwindows -lgdi32 -lws2_32
 *
 * Listens on UDP 127.0.0.1:47321 for lines from the OBS script:
 *   "<show 0/1> <rec 0/1> <fps float> <circle|fps> <margin px> [size px]"
 * Draws a per-pixel-alpha window in the top-left of the primary monitor:
 * topmost, click-through, no focus stealing, excluded from screen capture.
 * It never touches any other process, so it can't crash or trip anti-cheat.
 */
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0601
#include <winsock2.h>
#include <windows.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define PORT          47321
#define POLL_MS       250
#define HIDE_AFTER_MS 3000    /* no packets -> hide                */
#define EXIT_AFTER_MS 30000   /* OBS gone for good -> quit process */

typedef struct { int show, rec, fps, margin, size; char mode[16]; } State;

static HWND   g_hwnd;
static SOCKET g_sock = INVALID_SOCKET;
static State  g_cur, g_drawn;
static int    g_haveDrawn, g_visible, g_gotPacket;
static DWORD  g_lastPacket;

static float clampf(float v) { return v < 0.f ? 0.f : (v > 1.f ? 1.f : v); }
static uint32_t pack(float a, float r, float g, float b) { /* premultiplied inputs, 0..1 */
    return ((uint32_t)(a * 255.f + .5f) << 24) | ((uint32_t)(r * 255.f + .5f) << 16) |
           ((uint32_t)(g * 255.f + .5f) << 8)  |  (uint32_t)(b * 255.f + .5f);
}

static void render(const State *s)
{
    int circle = strcmp(s->mode, "fps") != 0;
    int size = s->size < 10 ? 10 : (s->size > 100 ? 100 : s->size);
    float k = size / 28.0f;  /* 28 = original design height */
    int W = circle ? (int)(16 * k + .5f) : (int)(64 * k + .5f);
    int H = circle ? W : size;
    float tr = s->rec ? 1.00f : 0.18f, tg = s->rec ? 0.19f : 0.80f, tb = s->rec ? 0.19f : 0.25f;

    BITMAPINFO bi; memset(&bi, 0, sizeof bi);
    bi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bi.bmiHeader.biWidth = W; bi.bmiHeader.biHeight = -H;
    bi.bmiHeader.biPlanes = 1; bi.bmiHeader.biBitCount = 32; bi.bmiHeader.biCompression = BI_RGB;

    HDC screen = GetDC(NULL), mem = CreateCompatibleDC(screen);
    uint32_t *px = NULL;
    HBITMAP bmp = CreateDIBSection(screen, &bi, DIB_RGB_COLORS, (void **)&px, NULL, 0);
    if (!bmp || !px) { DeleteDC(mem); ReleaseDC(NULL, screen); return; }
    HGDIOBJ old = SelectObject(mem, bmp);
    memset(px, 0, (size_t)W * H * 4);

    if (circle) {
        float R = W / 2.0f - 0.5f, r = R - 1.6f * k;  /* dark rim + colored fill */
        for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
            float dx = x + .5f - W / 2.0f, dy = y + .5f - H / 2.0f, d = sqrtf(dx * dx + dy * dy);
            float inner = clampf(r + .5f - d), rim = clampf(R + .5f - d) * 0.65f;
            float a = inner + rim * (1.f - inner);
            px[y * W + x] = pack(a, tr * inner, tg * inner, tb * inner);
        }
    } else {
        /* 1) text into the DIB as a white-on-black mask */
        HFONT font = CreateFontA(-(int)(17 * k + .5f), 0, 0, 0, FW_BOLD, 0, 0, 0, DEFAULT_CHARSET, 0, 0,
                                 ANTIALIASED_QUALITY, FIXED_PITCH | FF_MODERN, "Consolas");
        HGDIOBJ oldFont = SelectObject(mem, font);
        SetBkMode(mem, TRANSPARENT); SetTextColor(mem, RGB(255, 255, 255));
        char txt[16]; snprintf(txt, sizeof txt, "%d", s->fps);
        RECT rc = { 0, 0, W, H };
        DrawTextA(mem, txt, -1, &rc, DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOCLIP);
        GdiFlush();
        SelectObject(mem, oldFont); DeleteObject(font);

        /* 2) composite text over a translucent dark pill */
        for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
            float ta = ((px[y * W + x] >> 8) & 0xFF) / 255.f;
            float dx = fmaxf(fabsf(x + .5f - W / 2.0f) - (W / 2.0f - H / 2.0f), 0.f);
            float dy = fabsf(y + .5f - H / 2.0f);
            float bga = clampf(H / 2.0f - sqrtf(dx * dx + dy * dy) + .5f) * 0.72f;
            float bgc = 0.07f * bga;  /* near-black, premultiplied */
            float a = ta + bga * (1.f - ta);
            px[y * W + x] = pack(a, tr * ta + bgc * (1.f - ta), tg * ta + bgc * (1.f - ta),
                                 tb * ta + bgc * (1.f - ta));
        }
    }

    POINT pos = { s->margin, s->margin }, src = { 0, 0 };
    SIZE sz = { W, H };
    BLENDFUNCTION bf = { AC_SRC_OVER, 0, 255, AC_SRC_ALPHA };
    UpdateLayeredWindow(g_hwnd, screen, &pos, &sz, mem, &src, 0, &bf, ULW_ALPHA);

    SelectObject(mem, old); DeleteObject(bmp); DeleteDC(mem); ReleaseDC(NULL, screen);
}

static int same(const State *a, const State *b)
{
    return a->rec == b->rec && a->fps == b->fps && a->margin == b->margin && a->size == b->size &&
           strcmp(a->mode, b->mode) == 0;
}

static void poll(void)
{
    char buf[128]; int n;
    while ((n = recv(g_sock, buf, sizeof buf - 1, 0)) > 0) {
        buf[n] = 0;
        int show, rec, margin, size = 28; float fps; char mode[16];
        if (sscanf(buf, "%d %d %f %15s %d %d", &show, &rec, &fps, mode, &margin, &size) >= 5) {
            g_cur.show = show; g_cur.rec = rec; g_cur.fps = (int)(fps + .5f);
            g_cur.margin = margin; g_cur.size = size; strcpy(g_cur.mode, mode);
            g_lastPacket = GetTickCount(); g_gotPacket = 1;
        }
    }
    DWORD silent = g_gotPacket ? GetTickCount() - g_lastPacket : 0;
    if (g_gotPacket && silent > EXIT_AFTER_MS) { PostQuitMessage(0); return; }

    int want = g_gotPacket && silent < HIDE_AFTER_MS && g_cur.show;
    if (want) {
        if (!g_haveDrawn || !same(&g_cur, &g_drawn)) { render(&g_cur); g_drawn = g_cur; g_haveDrawn = 1; }
        if (!g_visible) { ShowWindow(g_hwnd, SW_SHOWNOACTIVATE); g_visible = 1; }
        SetWindowPos(g_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    } else if (g_visible) {
        ShowWindow(g_hwnd, SW_HIDE); g_visible = 0;
    }
}

static LRESULT CALLBACK wndproc(HWND h, UINT m, WPARAM w, LPARAM l)
{
    if (m == WM_TIMER) { poll(); return 0; }
    if (m == WM_DESTROY) { PostQuitMessage(0); return 0; }
    if (m == WM_NCHITTEST) return HTTRANSPARENT;
    return DefWindowProcA(h, m, w, l);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show)
{
    (void)prev; (void)cmd; (void)show;
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa)) return 1;
    g_sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    struct sockaddr_in a; memset(&a, 0, sizeof a);
    a.sin_family = AF_INET; a.sin_port = htons(PORT); a.sin_addr.s_addr = inet_addr("127.0.0.1");
    if (bind(g_sock, (struct sockaddr *)&a, sizeof a) != 0) return 0;  /* already running */
    u_long nb = 1; ioctlsocket(g_sock, FIONBIO, &nb);

    SetProcessDPIAware();

    WNDCLASSA wc; memset(&wc, 0, sizeof wc);
    wc.lpfnWndProc = wndproc; wc.hInstance = inst; wc.lpszClassName = "OBSFPS_Overlay";
    RegisterClassA(&wc);
    g_hwnd = CreateWindowExA(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST |
                             WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                             wc.lpszClassName, "OBSFPS", WS_POPUP, 0, 0, 1, 1,
                             NULL, NULL, inst, NULL);
    if (!g_hwnd) return 1;

    /* WDA_EXCLUDEFROMCAPTURE (Win10 2004+): never shows up in your recordings */
    typedef BOOL (WINAPI *SWDA)(HWND, DWORD);
    SWDA f = (SWDA)GetProcAddress(GetModuleHandleA("user32.dll"), "SetWindowDisplayAffinity");
    if (f) f(g_hwnd, 0x11);

    SetTimer(g_hwnd, 1, POLL_MS, NULL);
    MSG msg;
    while (GetMessageA(&msg, NULL, 0, 0) > 0) { TranslateMessage(&msg); DispatchMessageA(&msg); }
    closesocket(g_sock); WSACleanup();
    return 0;
}
