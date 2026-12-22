/* Optional native thread-specific WH_CBT focus veto guard for Icon Control v1.5.0.
 *
 * Design reference: PC-Control (MIT). Installs ONLY on a single target GUI thread
 * (no global hook, no keyboard/mouse injection, no elevation). Vetoes HCBT_ACTIVATE
 * and HCBT_SETFOCUS for the guarded window while a background transaction is active.
 *
 * Optional build (Zig / MSVC / MinGW x64):
 *   zig cc -target x86_64-windows-gnu -shared -O2 native/focus_guard.c -o native/focus_guard_x64.dll -luser32
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

static HMODULE g_module = NULL;
static HHOOK g_hook = NULL;
static volatile HWND g_guarded_hwnd = NULL;
static volatile LONG g_veto_count = 0;

static LRESULT CALLBACK CbtProc(int nCode, WPARAM wParam, LPARAM lParam) {
    if (nCode == HCBT_ACTIVATE || nCode == HCBT_SETFOCUS) {
        HWND target = (HWND)wParam;
        HWND guarded = g_guarded_hwnd;
        if (guarded != NULL && (target == guarded || IsChild(guarded, target))) {
            InterlockedIncrement(&g_veto_count);
            return 1; /* Veto activation / focus steal */
        }
    }
    return CallNextHookEx(g_hook, nCode, wParam, lParam);
}

__declspec(dllexport) BOOL WINAPI ic_guard_install(HWND hwnd) {
    if (!hwnd || !IsWindow(hwnd)) return FALSE;
    DWORD tid = GetWindowThreadProcessId(hwnd, NULL);
    if (!tid) return FALSE;
    g_guarded_hwnd = hwnd;
    InterlockedExchange(&g_veto_count, 0);
    g_hook = SetWindowsHookExW(WH_CBT, CbtProc, g_module, tid);
    return g_hook != NULL;
}

__declspec(dllexport) LONG WINAPI ic_guard_uninstall(void) {
    LONG count = InterlockedExchange(&g_veto_count, 0);
    g_guarded_hwnd = NULL;
    if (g_hook != NULL) {
        UnhookWindowsHookEx(g_hook);
        g_hook = NULL;
    }
    return count;
}

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        g_module = hinst;
        DisableThreadLibraryCalls(hinst);
    }
    return TRUE;
}
