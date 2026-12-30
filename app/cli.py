"""Run the pipeline once from the command line: python -m app.cli [--force "Company"]"""
from __future__ import annotations

import argparse
import json

from app.config import get_settings
from app.pipeline import run_once


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="append", default=[], help="re-judge this company even if unchanged")
    args = ap.parse_args()
    print(json.dumps(run_once(get_settings(), trigger="cli", force=args.force), indent=2, default=str))


if __name__ == "__main__":
    main()
