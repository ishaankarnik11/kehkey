"""Keeps dictations before and after refinement, to build examples from.

Only with APP_REFINE_RECORD=true. The file holds what was said, so it lives in
testdata/, which is never committed.
"""

import json
import logging
from datetime import datetime
from pathlib import Path

from .base import Refinement

log = logging.getLogger(__name__)


def record_pair(path: Path, before: str, after: str, result: Refinement) -> None:
    entry = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "input": before,
        "output": after,
        "steps": result.steps,
        "rejected": result.rejected,
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as error:
        log.warning("Could not record the dictation: %s", error)
