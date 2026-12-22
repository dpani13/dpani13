"""Reads secrets from the .env file."""
import os
from pathlib import Path


def read(path: Path, name: str) -> str:
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == name:
                return v.strip().strip("\"'")
    return os.environ.get(name, "")
