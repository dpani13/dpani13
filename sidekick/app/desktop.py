"""The real mouse, keyboard and screen. Everything above this file works in logical screen points."""
import sys
import time


class PyAutoGuiDesktop:
    def __init__(self):
        import mss
        import pyautogui

        self.gui = pyautogui
        pyautogui.PAUSE = 0.02
        # Slamming the mouse into the top-left corner raises FailSafeException: an emergency stop.
        pyautogui.FAILSAFE = True
        self.fail_safe = pyautogui.FailSafeException
        self._mss = mss.MSS() if hasattr(mss, "MSS") else mss.mss()
        # One wheel notch, in the units each platform's scroll call expects.
        self._notch = {"win32": 120, "darwin": 5}.get(sys.platform, 1)
        self._paste_key = "command" if sys.platform == "darwin" else "ctrl"

    def size(self) -> tuple[int, int]:
        w, h = self.gui.size()
        return int(w), int(h)

    def grab(self):
        from PIL import Image

        shot = self._mss.grab(self._mss.monitors[1])  # primary display
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def position(self) -> tuple[int, int]:
        x, y = self.gui.position()
        return int(x), int(y)

    def move(self, x: int, y: int, duration: float = 0.0) -> None:
        self.gui.moveTo(x, y, duration=duration)

    def mouse_down(self, button: str = "left") -> None:
        self.gui.mouseDown(button=button)

    def mouse_up(self, button: str = "left") -> None:
        self.gui.mouseUp(button=button)

    def click(self, button: str = "left", clicks: int = 1) -> None:
        self.gui.click(button=button, clicks=clicks, interval=0.06)

    def scroll(self, dx: int, dy: int) -> None:
        """Scroll by wheel notches: positive dy is up, positive dx is right."""
        if dy:
            self.gui.scroll(dy * self._notch)
        if dx:
            self.gui.hscroll(dx * self._notch)

    def key_down(self, key: str) -> None:
        self.gui.keyDown(key)

    def key_up(self, key: str) -> None:
        self.gui.keyUp(key)

    def write(self, text: str) -> None:
        typeable = all(c in "\n\t" or 32 <= ord(c) < 127 for c in text)
        if typeable and len(text) <= 300:
            self.gui.write(text, interval=0.0)
            return
        self._paste(text)

    def _paste(self, text: str) -> None:
        """Long or non-ASCII text goes through the clipboard, which is then put back."""
        import pyperclip

        try:
            before = pyperclip.paste()
        except Exception:
            before = None
        pyperclip.copy(text)
        time.sleep(0.05)
        self.gui.hotkey(self._paste_key, "v")
        time.sleep(0.25)
        if before is not None:
            try:
                pyperclip.copy(before)
            except Exception:
                pass
