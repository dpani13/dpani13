"""start.bat review: go through clips that haven't been posted and choose what to post."""
import json
import os
import subprocess
import sys
from pathlib import Path

from .posting import QuotaError, platform_module, set_status
from .util import log
from .youtube import make_title

PLATFORMS = ("youtube", "instagram", "tiktok")
UNPOSTED = (None, "waiting", "review", "failed", "posting")


def _open(path):
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass


def run_review(cfg, data_dir, clips_root):
    clients = {}
    for name in PLATFORMS:
        if cfg[f"{name}_mode"] == "off":
            continue
        mod = platform_module(name)
        try:
            clients[name] = (mod, mod.connect(data_dir))
            log("review", f"{name}: posting as {mod.account_name(clients[name][1])}")
        except Exception as e:
            log("review", f"{name}: {e}")
    if not clients:
        log("review", "no platform is connected; run 'start.bat youtube', 'start.bat instagram' or 'start.bat tiktok'")
        return 1

    todo = []
    for f in sorted(Path(clips_root).glob("*/*/info.json")):
        if f.parent.parent.name == "selftest" or not (f.parent / "vertical.mp4").exists():
            continue
        info = json.loads(f.read_text(encoding="utf-8"))
        need = [n for n in clients if info.get(n, {}).get("status") in UNPOSTED]
        if need:
            todo.append((f.parent, info, need))
    if not todo:
        log("review", "no clips waiting to be posted")
        return 0

    print(f"\n{len(todo)} clip(s) to review. For each one the video opens; then type:")
    print("  y = post it   e = post with your own title   n = skip forever   Enter = decide later   q = quit\n")
    for folder, info, need in todo:
        title = make_title(info, cfg["youtube_title"], shorts_tag=False)
        print(f"--- {info['channel']}  {info.get('local_time', folder.name)}  (hype x{info.get('score')})")
        print(f"    chat said: {', '.join(info.get('top_chat_words', [])[:8])}")
        print(f"    title:     {title}")
        print(f"    post to:   {', '.join(need)}")
        _open(folder / "vertical.mp4")
        ans = input("    post? [y/e/n/Enter/q] ").strip().lower()
        if ans == "q":
            break
        if ans == "n":
            for n in need:
                set_status(folder, n, {"status": "skipped"})
            continue
        if ans == "e":
            title = input("    your title: ").strip() or title
            ans = "y"
        if ans != "y":
            continue
        for n in need:
            mod, client = clients[n]
            print(f"    {n}: uploading... ", end="", flush=True)
            try:
                print(mod.post_clip(client, folder, cfg, title))
            except QuotaError:
                print("posting limit reached for now; try again later")
                set_status(folder, n, {"status": "waiting"})
            except Exception as e:
                print(f"failed: {str(e)[:200]}")
                set_status(folder, n, {"status": "failed", "error": str(e)[:300]})
    return 0
