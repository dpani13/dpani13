"""Settings, read from the environment and an optional .env file next to the app."""
import os
import platform
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def load_env(path: Path = ROOT / ".env") -> None:
    """Copy KEY=value lines from .env into the environment, without overriding what is already set."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off", "")


def os_name() -> str:
    system = platform.system()
    if system == "Darwin":
        return f"macOS {platform.mac_ver()[0]}".strip()
    return f"{system} {platform.release()}".strip()


@dataclass
class Settings:
    model: str = "claude-opus-5-6"
    effort: str = "low"
    # Screenshots are shrunk to this before they are sent: smaller is faster, larger reads small text better.
    max_edge: int = 1400
    max_image_tokens: int = 1568
    max_steps: int = 60          # model turns allowed for one request
    reset_images: int = 40       # start a fresh conversation once this many screenshots have piled up
    settle: float = 0.45         # seconds to let the screen update before the automatic screenshot
    speak: bool = True
    whisper: str = "base"
    language: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            model=env.get("SIDEKICK_MODEL", cls.model),
            effort=env.get("SIDEKICK_EFFORT", cls.effort),
            max_edge=int(env.get("SIDEKICK_MAX_EDGE", cls.max_edge)),
            max_steps=int(env.get("SIDEKICK_MAX_STEPS", cls.max_steps)),
            speak=_flag("SIDEKICK_SPEAK", True),
            whisper=env.get("SIDEKICK_WHISPER", cls.whisper),
            language=env.get("SIDEKICK_LANGUAGE", ""),
        )
