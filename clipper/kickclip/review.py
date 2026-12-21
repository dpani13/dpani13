"""start.bat review: go through clips that haven't been posted and choose what to post."""
import json
import os
import subprocess
import sys
from pathlib import Path

from .util import log
from .youtube import QuotaError, _service, channel_name, make_title, post_clip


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
    clips_root = Path(clips_root)
    todo = []
    for f in sorted(clips_root.glob("*/*/info.json")):
        if f.parent.parent.name == "selftest":
            continue
        info = json.loads(f.read_text(encoding="utf-8"))
        if info.get("youtube", {}).get("status") in (None, "waiting", "review", "failed"):
            if (f.parent / "vertical.mp4").exists():
                todo.append((f.parent, info))
    if not todo:
        log("review", "no clips waiting to be posted")
        return 0
    try:
        svc = _service(data_dir)
        log("review", f"posting to YouTube channel: {channel_name(svc)}")
    except Exception as e:
        log("review", str(e))
        return 1

    print(f"\n{len(todo)} clip(s) to review. For each one the video opens; then type:")
    print("  y = post it   e = post with your own title   n = skip forever   Enter = decide later   q = quit\n")
    for folder, info in todo:
        title = make_title(info, cfg["youtube_title"])
        print(f"--- {info['channel']}  {info.get('local_time', folder.name)}  (hype x{info.get('score')})")
        print(f"    chat said: {', '.join(info.get('top_chat_words', [])[:8])}")
        print(f"    title:     {title}")
        _open(folder / "vertical.mp4")
        ans = input("    post? [y/e/n/Enter/q] ").strip().lower()
        if ans == "q":
            break
        if ans == "n":
            info["youtube"] = {"status": "skipped"}
            (folder / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
            continue
        if ans == "e":
            title = input("    your title: ").strip() or title
            ans = "y"
        if ans == "y":
            try:
                print(f"    uploading... ", end="", flush=True)
                print(post_clip(svc, folder, cfg, title))
            except QuotaError:
                print("YouTube's daily upload allowance is used up. Try again tomorrow.")
                break
            except Exception as e:
                print(f"failed: {str(e)[:200]}")
    return 0
