"""Small helpers shared by the clipper: logging, HTTP and finding ffmpeg."""
import os
import shutil
import sys
import threading
import time

_print_lock = threading.Lock()


def log(tag, msg):
    with _print_lock:
        print(f"{time.strftime('%H:%M:%S')} [{tag}] {msg}", flush=True)


# ---------------------------------------------------------------- HTTP
# Kick sits behind Cloudflare. curl_cffi looks like a real Chrome browser, which
# gets through far more reliably than plain requests. Fall back if it's missing.
try:
    from curl_cffi import requests as _http  # type: ignore
    _IMPERSONATE = {"impersonate": "chrome"}
except Exception:  # pragma: no cover
    import requests as _http  # type: ignore
    _IMPERSONATE = {}

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def http_get(url, accept="application/json", timeout=15):
    headers = {"User-Agent": UA, "Accept": accept,
               "Referer": "https://kick.com/", "Origin": "https://kick.com"}
    if _IMPERSONATE:
        headers.pop("User-Agent")  # let curl_cffi send a matching Chrome UA
    return _http.get(url, headers=headers, timeout=timeout, **_IMPERSONATE)


# ---------------------------------------------------------------- ffmpeg
_ffmpeg = None


def ffmpeg_path():
    """System ffmpeg if installed, otherwise the copy bundled with imageio-ffmpeg."""
    global _ffmpeg
    if _ffmpeg:
        return _ffmpeg
    found = shutil.which("ffmpeg")
    if not found:
        try:
            import imageio_ffmpeg
            found = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            pass
    if not found:
        sys.exit("ffmpeg not found. Run the start script, or install ffmpeg.")
    _ffmpeg = found
    return found


# Hide the console window ffmpeg would otherwise pop up on Windows.
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}
