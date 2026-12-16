import sys
import threading
from pathlib import Path


def start_hotkey(stop):
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    ready = threading.Event()
    state = {}

    def listen():
        state["thread_id"] = ctypes.windll.kernel32.GetCurrentThreadId()
        state["registered"] = bool(user32.RegisterHotKey(None, 1, 0x4003, 0x7B))
        ready.set()
        if not state["registered"]:
            return
        message = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == 0x0312:
                    stop()
        finally:
            user32.UnregisterHotKey(None, 1)

    class Hotkey:
        def close(self):
            user32.PostThreadMessageW(state["thread_id"], 0x0012, 0, 0)

    threading.Thread(target=listen, daemon=True).start()
    return Hotkey() if ready.wait(2) and state.get("registered") else None


def scroll_portal(profile: Path, title: str, direction: str, check):
    if sys.platform != "win32":
        raise ValueError("Desktop input requires an unlocked Windows session.")
    import pyautogui
    import win32gui
    import win32process
    from win32com.client import GetObject
    from pywinauto import Desktop

    hwnd = win32gui.GetForegroundWindow()
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    processes = GetObject("winmgmts:").ExecQuery(f"SELECT CommandLine FROM Win32_Process WHERE ProcessId={pid}")
    args = next((process.CommandLine for process in processes), "") or ""
    if "chrome.exe" not in args.casefold() or f"--user-data-dir={profile}".casefold() not in args.casefold().replace('"', ""):
        raise ValueError("Bring the dedicated Orbit Chromium window to the foreground.")
    window = Desktop(backend="uia").window(handle=hwnd)
    if not title or not window.window_text().startswith(title):
        raise ValueError("Bring the active application tab to the foreground.")
    check()
    if win32gui.GetForegroundWindow() != hwnd:
        raise ValueError("The foreground window changed.")
    pyautogui.press("pagedown" if direction == "down" else "pageup")
