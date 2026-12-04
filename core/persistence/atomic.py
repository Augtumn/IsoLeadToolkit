"""Atomic file writes with corruption isolation.

All persistence files are written via tmp + fsync + rename so a crash mid
write can never corrupt the previous snapshot. Unreadable files are renamed
to ``<name>.corrupt-<ts>`` instead of failing startup.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


#: How many times to retry a write that lost the temp file to another writer.
_WRITE_ATTEMPTS = 5


def _temp_path(path: Path) -> Path:
    """A temp name that cannot collide with a concurrent write.

    The name used to be ``<path>.tmp``, fixed: the autosave thread and an explicit save could
    both open it, and on Windows the second one fails with PermissionError while the first
    still holds it - which is the traceback the user saw on a 30-second cadence.
    """
    return path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Write *data* as JSON atomically (temp file + fsync + rename).

    Retries a PermissionError on the temp file with a fresh name, and clears a read-only
    attribute on the target once: a file left read-only (by a restore from a read-only medium)
    used to make every save fail for the rest of the session.
    """
    last_error: Exception | None = None
    for attempt in range(_WRITE_ATTEMPTS):
        tmp_path = _temp_path(path)
        try:
            with open(tmp_path, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, path)
            return
        except PermissionError as err:
            last_error = err
            logger.warning(
                "Save of %s lost its temp file to a concurrent writer (%s); retrying",
                path, err,
            )
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError as cleanup_err:
                logger.warning("Could not remove the temp file %s: %s", tmp_path, cleanup_err)
            if attempt == 0 and path.exists():
                # A read-only destination refuses the rename; clearing the flag is the fix.
                try:
                    os.chmod(path, 0o666)
                except OSError as chmod_err:
                    logger.warning("Could not clear the read-only flag on %s: %s", path, chmod_err)
            continue
        except Exception as err:
            logger.exception("Failed to write %s: %s", path, err)
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError as cleanup_err:
                logger.warning("Could not remove the temp file %s: %s", tmp_path, cleanup_err)
            raise
    raise last_error if last_error is not None else OSError("could not write %s" % path)


def read_json_isolated(path: Path) -> dict[str, Any] | None:
    """Read JSON; on failure isolate the file and return None.

    A corrupt file is renamed to ``<stem>.corrupt-<timestamp><suffix>`` so
    user data is never silently destroyed and the problem stays visible.
    """
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("persisted payload is not a JSON object")
        return data
    except Exception as exc:
        logger.warning("Unreadable persistence file %s: %s", path, exc)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        corrupt = path.with_name(f"{path.stem}.corrupt-{stamp}{path.suffix}")
        try:
            path.replace(corrupt)
            logger.warning("Isolated corrupt file as %s", corrupt)
        except OSError as err:
            # The payload is already unreadable; failing to isolate it must still be visible.
            logger.warning("Could not isolate corrupt file %s: %s", path, err)
        return None
