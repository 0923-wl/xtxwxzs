"""Rollback helper: restore a previous presentation version recorded in version_log.json."""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from common import log, read_json


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--backup", default=None, help="Path to previous pptx; defaults to presentation.bak.pptx in out dir")
    args = ap.parse_args()
    out = Path(args.out)
    bak = Path(args.backup) if args.backup else out / "presentation.bak.pptx"
    dst = out / "presentation.pptx"
    if not bak.exists():
        log(f"Backup not found: {bak}", "ERROR")
        raise SystemExit(2)
    shutil.copy2(bak, dst)
    log(f"Restored {dst} from {bak}")


if __name__ == "__main__":
    main()
