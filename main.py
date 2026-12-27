"""Sandbox entrypoint for predicted-perps-week-01 (program/v1, Python 3.13, stdlib only).

Archipelago Perp Carry: copies PREDICTED.json from the repository root (/bot)
to /output/PREDICTED.json. Live trading runs on our own infrastructure via
bot.py against predicted.gg; this sandbox runs network-isolated and nothing
else it writes is scored.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    src = bot_dir / "PREDICTED.json"
    dst = output_dir / "PREDICTED.json"
    try:
        shutil.copyfile(src, dst)
    except OSError as exc:
        print(f"PREDICTED.json could not be copied from {bot_dir}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
