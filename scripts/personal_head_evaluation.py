#!/usr/bin/env python3
"""Design evaluation on a personal head (plan 0005 slice 14): ``--head-root P``, the request on stdin.
Implementation: compact_eeg.workflows.personal_head."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from compact_eeg.workflows import personal_head  # noqa: E402

if __name__ == '__main__':
    raise SystemExit(personal_head.main())
