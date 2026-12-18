"""Optional Discord ping for every clip."""
import requests


def discord(webhook, text):
    if not webhook:
        return
    try:
        requests.post(webhook, json={"content": text[:1900]}, timeout=15)
    except Exception as e:
        print(f"  discord message failed: {e}")
