"""A system-wide hotkey (Ctrl+Shift+Q) to stop a run while iRacing is in front.

Registered only while a run is going, so it never takes the keys from other programs otherwise."""
import ctypes
import threading
import time
from ctypes import wintypes

MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x2, 0x4, 0x4000
WM_HOTKEY, PM_REMOVE = 0x0312, 0x1
LABEL = "Ctrl+Shift+Q"


class StopKey:
    def __init__(self, on_press, vk=ord("Q")):
        self.on_press, self.vk = on_press, vk
        self.done = threading.Event()
        self.ok = None
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        u = ctypes.windll.user32
        self.ok = bool(u.RegisterHotKey(None, 1, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, self.vk))
        if not self.ok:
            return
        msg = wintypes.MSG()
        try:
            while not self.done.is_set():
                while u.PeekMessageW(ctypes.byref(msg), None, WM_HOTKEY, WM_HOTKEY, PM_REMOVE):
                    if msg.message == WM_HOTKEY:
                        self.on_press()
                time.sleep(0.05)
        finally:
            u.UnregisterHotKey(None, 1)

    def close(self):
        self.done.set()
