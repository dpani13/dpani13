"""Carries out the computer actions Claude asks for (click, type, scroll, ...) on a desktop."""
import sys
import threading
from dataclasses import dataclass

from .screen import fit_size, to_jpeg

HALT_TEXT = "Not executed: an earlier computer action in this turn failed."

_SUPER = "command" if sys.platform == "darwin" else "win"
_KEYS = {
    "return": "enter", "enter": "enter", "kp_enter": "enter", "escape": "esc", "esc": "esc",
    "backspace": "backspace", "delete": "delete", "del": "delete", "tab": "tab", "space": "space",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "page_up": "pageup", "pageup": "pageup", "prior": "pageup",
    "page_down": "pagedown", "pagedown": "pagedown", "next": "pagedown",
    "home": "home", "end": "end", "insert": "insert",
    "ctrl": "ctrl", "control": "ctrl", "control_l": "ctrl", "control_r": "ctrl", "ctrl_l": "ctrl",
    "alt": "alt", "alt_l": "alt", "alt_r": "alt", "option": "alt",
    "shift": "shift", "shift_l": "shift", "shift_r": "shift",
    "super": _SUPER, "super_l": _SUPER, "super_r": _SUPER, "cmd": _SUPER, "command": _SUPER,
    "meta": _SUPER, "win": _SUPER, "windows": _SUPER,
    "caps_lock": "capslock", "capslock": "capslock", "print": "printscreen", "printscreen": "printscreen",
    "menu": "apps", "minus": "-", "plus": "+", "equal": "=", "comma": ",", "period": ".",
    "slash": "/", "backslash": "\\", "semicolon": ";", "apostrophe": "'", "grave": "`",
    "bracketleft": "[", "bracketright": "]",
}
_KEYS.update({f"f{n}": f"f{n}" for n in range(1, 25)})

_CLICKS = {
    "left_click": ("left", 1), "right_click": ("right", 1), "middle_click": ("middle", 1),
    "double_click": ("left", 2), "triple_click": ("left", 3),
}


class ActionError(Exception):
    """The action could not be done; the message is shown to Claude so it can try another way."""


class Stopped(Exception):
    """The user stopped Sidekick while an action was running."""


@dataclass
class Result:
    text: str = "OK"
    image: bytes | None = None


def parse_keys(text) -> list[str]:
    """'ctrl+shift+Tab' -> ['ctrl', 'shift', 'tab'], in the names the desktop uses."""
    if not isinstance(text, str) or not text.strip():
        raise ActionError("No key given.")
    text = text.strip()
    parts = text[:-2].split("+") + ["+"] if text.endswith("++") else text.split("+")
    if text == "+":
        parts = ["+"]
    keys = []
    for part in parts:
        name = part.strip()
        if len(name) == 1:
            keys.append(name.lower())
        elif name.lower() in _KEYS:
            keys.append(_KEYS[name.lower()])
        else:
            raise ActionError(f"Unknown key: {name!r}")
    return keys


class Executor:
    def __init__(self, desktop, max_edge: int = 1400, max_image_tokens: int = 1568,
                 stop: threading.Event | None = None):
        self.desktop = desktop
        self.max_edge = max_edge
        self.max_image_tokens = max_image_tokens
        self.stop = stop or threading.Event()
        self.shot_size: tuple[int, int] | None = None  # size of the screenshots Claude sees
        self.injecting = False  # true while Sidekick itself is pressing keys

    # -- screen -----------------------------------------------------------------

    def screenshot(self) -> bytes:
        image = self._guard(self.desktop.grab)
        self.shot_size = fit_size(*image.size, self.max_edge, self.max_image_tokens)
        return to_jpeg(image, self.shot_size)

    def _zoom(self, region) -> bytes:
        if not (isinstance(region, (list, tuple)) and len(region) == 4):
            raise ActionError("region must be [x0, y0, x1, y1].")
        sw, sh = self._shot_size()
        x0, y0, x1, y1 = (float(v) for v in region)
        x0, x1 = max(0.0, min(x0, x1)), min(float(sw), max(x0, x1))
        y0, y1 = max(0.0, min(y0, y1)), min(float(sh), max(y0, y1))
        if x1 - x0 < 1 or y1 - y0 < 1:
            raise ActionError("region is empty or outside the screenshot.")
        image = self._guard(self.desktop.grab)
        fx, fy = image.width / sw, image.height / sh
        crop = image.crop((round(x0 * fx), round(y0 * fy), round(x1 * fx), round(y1 * fy)))
        scale = min(sw / crop.width, sh / crop.height, 1.0)  # never larger than a screenshot
        size = (max(1, round(crop.width * scale)), max(1, round(crop.height * scale)))
        return to_jpeg(crop, size)

    def _shot_size(self) -> tuple[int, int]:
        if self.shot_size is None:
            self.screenshot()
        return self.shot_size

    def _point(self, coordinate, name: str = "coordinate") -> tuple[int, int]:
        """Screenshot pixels -> real screen position."""
        if not (isinstance(coordinate, (list, tuple)) and len(coordinate) == 2):
            raise ActionError(f"{name} must be [x, y].")
        sw, sh = self._shot_size()
        x, y = float(coordinate[0]), float(coordinate[1])
        if not (0 <= x <= sw and 0 <= y <= sh):
            raise ActionError(f"{name} {[x, y]} is outside the {sw}x{sh} screenshot.")
        w, h = self.desktop.size()
        return min(w - 1, round(x * w / sw)), min(h - 1, round(y * h / sh))

    # -- actions ----------------------------------------------------------------

    def run(self, name: str, inp: dict) -> Result:
        """Run one action. Raises ActionError (tell Claude) or Stopped (the user stopped us)."""
        if self.stop.is_set():
            raise Stopped()
        inp = inp if isinstance(inp, dict) else {}
        d = self.desktop
        if name == "screenshot":
            return Result("Screenshot", self.screenshot())
        if name == "zoom":
            return Result("Zoomed region", self._zoom(inp.get("region")))
        if name == "cursor_position":
            sw, sh = self._shot_size()
            w, h = d.size()
            x, y = self._guard(d.position)
            return Result(f"X={round(x * sw / w)}, Y={round(y * sh / h)}")
        if name == "wait":
            self._sleep(self._duration(inp))
            return Result()
        if name in _CLICKS:
            button, clicks = _CLICKS[name]
            point = self._point(inp["coordinate"]) if inp.get("coordinate") is not None else None
            mods = parse_keys(inp["text"]) if inp.get("text") else []

            def click():
                if point:
                    d.move(*point)
                d.click(button=button, clicks=clicks)

            self._with_keys(mods, click)
            self._sleep(0.12)
            return Result()
        if name == "mouse_move":
            point = self._point(inp.get("coordinate"))
            self._guard(lambda: d.move(*point))
            return Result()
        if name == "left_click_drag":
            start = self._point(inp.get("start_coordinate"), "start_coordinate")
            end = self._point(inp.get("coordinate"))
            mods = parse_keys(inp["text"]) if inp.get("text") else []

            def drag():
                d.move(*start)
                d.mouse_down("left")
                try:
                    d.move(*end, duration=0.35)
                finally:
                    d.mouse_up("left")

            self._with_keys(mods, drag)
            return Result()
        if name == "left_mouse_down":
            self._guard(lambda: d.mouse_down("left"))
            return Result()
        if name == "left_mouse_up":
            self._guard(lambda: d.mouse_up("left"))
            return Result()
        if name == "scroll":
            direction = inp.get("scroll_direction")
            if direction not in ("up", "down", "left", "right"):
                raise ActionError("scroll_direction must be up, down, left or right.")
            try:
                amount = max(1, min(50, int(inp.get("scroll_amount", 3))))
            except (TypeError, ValueError):
                raise ActionError("scroll_amount must be a number.")
            point = self._point(inp["coordinate"]) if inp.get("coordinate") is not None else None
            mods = parse_keys(inp["text"]) if inp.get("text") else []
            dx = {"left": -amount, "right": amount}.get(direction, 0)
            dy = {"up": amount, "down": -amount}.get(direction, 0)

            def scroll():
                if point:
                    d.move(*point)
                d.scroll(dx, dy)

            self._with_keys(mods, scroll)
            return Result()
        if name == "type":
            text = inp.get("text")
            if not isinstance(text, str):
                raise ActionError("text is required.")
            self._with_keys([], lambda: d.write(text))
            return Result()
        if name == "key":
            keys = parse_keys(inp.get("text"))
            try:
                repeat = max(1, min(100, int(inp.get("repeat", 1))))
            except (TypeError, ValueError):
                raise ActionError("repeat must be a number.")
            for _ in range(repeat):
                if self.stop.is_set():
                    raise Stopped()
                self._with_keys(keys, lambda: None)
            return Result()
        if name == "hold_key":
            keys = parse_keys(inp.get("text"))
            self._with_keys(keys, lambda: self.stop.wait(self._duration(inp)))
            if self.stop.is_set():
                raise Stopped()
            return Result()
        raise ActionError(f"Unknown action: {name}")

    # -- helpers ----------------------------------------------------------------

    def _duration(self, inp: dict) -> float:
        try:
            return max(0.0, min(300.0, float(inp.get("duration", 1))))
        except (TypeError, ValueError):
            raise ActionError("duration must be a number of seconds.")

    def _sleep(self, seconds: float) -> None:
        if self.stop.wait(seconds):
            raise Stopped()

    def _with_keys(self, keys: list[str], body) -> None:
        """Hold keys down around body, always releasing them."""
        def go():
            self.injecting = True
            held = []
            try:
                for key in keys:
                    self.desktop.key_down(key)
                    held.append(key)
                body()
            finally:
                for key in reversed(held):
                    try:
                        self.desktop.key_up(key)
                    except Exception:
                        pass
                self.injecting = False

        self._guard(go)

    def _guard(self, fn):
        fail_safe = getattr(self.desktop, "fail_safe", None)
        try:
            return fn()
        except (ActionError, Stopped):
            raise
        except Exception as e:
            if fail_safe and isinstance(e, fail_safe):
                self.stop.set()  # mouse slammed into the corner
                raise Stopped()
            raise ActionError(f"{type(e).__name__}: {e}")
