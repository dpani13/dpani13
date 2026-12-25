"""The eyes and hands: screenshots, mouse and keyboard on the main screen."""
from __future__ import annotations

import base64
import io
import sys
import time

import mss
from PIL import Image
from pynput.keyboard import Controller as Keyboard, Key, KeyCode
from pynput.mouse import Button, Controller as Mouse

LONG_EDGE = 1440  # screenshots are shrunk to this: enough to read, cheap and quick to send

KEYS = {
    "return": Key.enter, "enter": Key.enter, "tab": Key.tab, "escape": Key.esc, "esc": Key.esc,
    "space": Key.space, "backspace": Key.backspace, "delete": Key.delete, "del": Key.delete,
    "up": Key.up, "down": Key.down, "left": Key.left, "right": Key.right, "home": Key.home, "end": Key.end,
    "page_up": Key.page_up, "pageup": Key.page_up, "page_down": Key.page_down, "pagedown": Key.page_down,
    "ctrl": Key.ctrl, "control": Key.ctrl, "shift": Key.shift, "alt": Key.alt, "caps_lock": Key.caps_lock,
    "super": Key.cmd, "win": Key.cmd, "cmd": Key.cmd, "meta": Key.cmd,
    **{f"f{i}": getattr(Key, f"f{i}") for i in range(1, 13)},
}
RESERVED = {"f9", "f10"}  # the person's talk and stop keys


def use_real_pixels():
    """Without this, Windows display scaling makes clicks land in the wrong place."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)


def parse_keys(combo: str) -> list:
    names = ["+"] if combo == "+" else [n.strip() for n in combo.replace("++", "+plus").split("+")]
    keys = []
    for n in names:
        low = n.lower()
        if low in RESERVED:
            raise ValueError(f"{n} is reserved for the person using this computer")
        if low == "plus":
            keys.append(KeyCode.from_char("+"))
        elif low in KEYS:
            keys.append(KEYS[low])
        elif len(n) == 1:
            keys.append(KeyCode.from_char(low if len(names) > 1 else n))
        else:
            raise ValueError(f"Unknown key: {n}")
    return keys


class Computer:
    def __init__(self, before_click=lambda x, y: None):
        self.mouse, self.keyboard = Mouse(), Keyboard()
        self.before_click = before_click
        with mss.MSS() as s:
            m = s.monitors[1]
        self.left, self.top, self.width, self.height = m["left"], m["top"], m["width"], m["height"]
        self.scale = min(1, LONG_EDGE / max(self.width, self.height))
        self.size = round(self.width * self.scale), round(self.height * self.scale)

    # ---- seeing ----
    def _grab(self) -> Image.Image:
        with mss.MSS() as s:
            shot = s.grab(s.monitors[1])
        return Image.frombytes("RGB", shot.size, shot.rgb)

    @staticmethod
    def _block(img) -> dict:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82)
        return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(buf.getvalue()).decode()}}

    def screenshot(self) -> dict:
        return self._block(self._grab().resize(self.size, Image.LANCZOS))

    def zoom(self, region) -> dict:
        x0, y0, x1, y1 = region
        self._check(x0, y0), self._check(x1, y1)
        if x1 <= x0 or y1 <= y0:
            raise ValueError("The zoom region is empty")
        img = self._grab().crop([round(v / self.scale) for v in region])
        k = min(self.size[0] / img.width, self.size[1] / img.height)
        return self._block(img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS))

    # ---- acting ----
    def _check(self, x, y):
        if not (0 <= x <= self.size[0] and 0 <= y <= self.size[1]):
            raise ValueError(f"({x}, {y}) is off the screen, which is {self.size[0]}x{self.size[1]}")

    def to_screen(self, xy) -> tuple[int, int]:
        self._check(*xy)
        return (self.left + min(round(xy[0] / self.scale), self.width - 1),
                self.top + min(round(xy[1] / self.scale), self.height - 1))

    def move(self, xy):
        if xy is not None:
            self.mouse.position = self.to_screen(xy)
            time.sleep(.05)
        self.before_click(*self.mouse.position)

    def _held(self, combo, fn):
        keys = parse_keys(combo) if combo else []
        down = []
        try:
            for k in keys:
                self.keyboard.press(k)
                down.append(k)
            fn()
        finally:  # never leave Ctrl or Shift stuck down
            for k in reversed(down):
                self.keyboard.release(k)

    def drag(self, start, end):
        self.move(start)
        self.mouse.press(Button.left)
        try:
            (x0, y0), (x1, y1) = self.to_screen(start), self.to_screen(end)
            for i in range(1, 16):
                self.mouse.position = round(x0 + (x1 - x0) * i / 15), round(y0 + (y1 - y0) * i / 15)
                time.sleep(.015)
        finally:
            self.mouse.release(Button.left)

    def run(self, name: str, i: dict, sleep=time.sleep):
        """Do one action. Returns text or an image block."""
        clicks = {"left_click": (Button.left, 1), "right_click": (Button.right, 1),
                  "middle_click": (Button.middle, 1), "double_click": (Button.left, 2),
                  "triple_click": (Button.left, 3)}
        if name == "screenshot":
            return self.screenshot()
        if name == "zoom":
            return self.zoom(i["region"])
        if name in clicks:
            self.move(i.get("coordinate"))
            self._held(i.get("text"), lambda: self.mouse.click(*clicks[name]))
        elif name == "mouse_move":
            self.move(i["coordinate"])
        elif name == "left_click_drag":
            self.to_screen(i["coordinate"])  # check the end before pressing the button
            self._held(i.get("text"), lambda: self.drag(i["start_coordinate"], i["coordinate"]))
        elif name == "left_mouse_down":
            self.mouse.press(Button.left)
        elif name == "left_mouse_up":
            self.mouse.release(Button.left)
        elif name == "cursor_position":
            x, y = self.mouse.position
            return f"[{round((x - self.left) * self.scale)}, {round((y - self.top) * self.scale)}]"
        elif name == "scroll":
            self.move(i.get("coordinate"))
            dx, dy = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}[i["scroll_direction"]]
            n = max(1, min(int(i["scroll_amount"]), 50))
            self._held(i.get("text"), lambda: self.mouse.scroll(dx * n, dy * n))
        elif name == "type":
            for ch in i["text"].replace("\r\n", "\n"):
                self.keyboard.tap(Key.enter if ch == "\n" else Key.tab if ch == "\t" else ch)
                time.sleep(.004)
        elif name == "key":
            for _ in range(max(1, min(int(i.get("repeat") or 1), 100))):
                self._held(i["text"], lambda: None)
        elif name == "hold_key":
            self._held(i["text"], lambda: sleep(min(i["duration"], 30)))
        elif name == "wait":
            sleep(min(i["duration"], 30))
        else:
            raise ValueError(f"Unsupported action: {name}")
        return "OK"
