"""
Desktop icons "OBS - <setup>" run this:  pythonw -I open_obs.pyw "PC Game"
  - OBS already open: brings it to the front (no 2nd OBS).
  - else starts the Task Scheduler task "\\Advance OBS\\<setup>" = OBS as administrator, no Windows
    prompt (made once by Setup-OBS-Admin.ps1). Admin is needed so Game Capture can grab games that
    are set to "Run as administrator" (God of War, RE9, ...: 2026-12-17).
  - no task: asks Windows for admin (Yes/No); No = OBS opens normally.
"""
import ctypes, ctypes.wintypes as wt, os, subprocess, sys, winreg

SETUP = sys.argv[1] if len(sys.argv) > 1 else "PC Game"
user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
shell32 = ctypes.WinDLL("shell32")
kernel32.OpenProcess.restype = wt.HANDLE
shell32.ShellExecuteW.restype = ctypes.c_void_p


def obs_path():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\OBS Studio") as k:
            p = os.path.join(winreg.QueryValueEx(k, "")[0], "bin", "64bit", "obs64.exe")
            if os.path.isfile(p):
                return p
    except OSError:
        pass
    return r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"


def exe_of(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION (works on admin OBS)
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        return buf.value if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        kernel32.CloseHandle(h)


def obs_window():
    found = []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindow(hwnd, 4) == 0:     # visible, not owned
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if os.path.basename(exe_of(pid.value)).lower() == "obs64.exe":
                n = user32.GetWindowTextLengthW(hwnd)
                t = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, t, n + 1)
                if t.value.startswith("OBS "):
                    found.append(hwnd)
                    return False
        return True

    user32.EnumWindows(proc(cb), 0)
    return found[0] if found else None


def main():
    hwnd = obs_window()
    if hwnd:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)        # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return
    r = subprocess.run(["schtasks", "/run", "/tn", "\\Advance OBS\\" + SETUP],
                       capture_output=True, creationflags=0x08000000)
    if r.returncode == 0:
        return
    exe = obs_path()
    args = '--profile "%s" --collection "%s"' % (SETUP, SETUP)
    rc = shell32.ShellExecuteW(None, "runas", exe, args, os.path.dirname(exe), 1) or 0
    if rc <= 32:                              # admin refused: open OBS normally
        shell32.ShellExecuteW(None, "open", exe, args, os.path.dirname(exe), 1)


if __name__ == "__main__":
    main()
