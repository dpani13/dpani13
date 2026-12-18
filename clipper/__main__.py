"""python -m clipper [run | test | check | auth youtube | auth tiktok | post <video> <title>]"""
import asyncio
import sys
from pathlib import Path

from . import config, pipeline


def main():
    args = sys.argv[1:] or ["run"]
    cfg = config.load()
    cmd = args[0]
    if cmd == "run":
        try:
            asyncio.run(pipeline.run(cfg))
        except KeyboardInterrupt:
            print("Stopped.")
    elif cmd == "test":
        sys.exit(0 if asyncio.run(pipeline.selftest(cfg)) else 1)
    elif cmd == "check":
        from . import kick
        for s in cfg["channels"]:
            try:
                i = kick.channel_info(s)
                print(f"{s:20} {'LIVE: ' + i['title'] if i['live'] else 'offline'}")
            except Exception as e:
                print(f"{s:20} error: {e}")
    elif cmd == "auth" and len(args) > 1 and args[1] == "youtube":
        from .uploaders import youtube
        youtube.auth()
    elif cmd == "auth" and len(args) > 1 and args[1] == "tiktok":
        from .uploaders import tiktok
        tiktok.auth(cfg["tiktok"])
    elif cmd == "post" and len(args) >= 3:
        info = {"title": args[2], "hashtags": ["#shorts", "#clips"]}
        for r in pipeline.post(cfg, Path(args[1]), info):
            print(r)
    else:
        print(__doc__)


main()
