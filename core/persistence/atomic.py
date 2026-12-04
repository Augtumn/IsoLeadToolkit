"""Atomic file writes with corruption isolation.

All persistence files are written via tmp + fsync + rename so a crash mid
write can never corrupt the previous snapshot. Unreadable files are renamed
to ``<name>.corrupt-<ts>`` instead of failing startup.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


#: How many times to retry a write that lost its temp file to another writer.
_WRITE_ATTEMPTS = 5

#: Directories already reported as unwritable, so the user is told once per session and not
#: every thirty seconds by the autosave hook.
_unwritable_reported: set[str] = set()


def _temp_path(path: Path, attempt: int = 0) -> Path:
    """A temp name that cannot collide with a concurrent write *or with a previous retry*.

    The name used to be ``<path>.tmp``, fixed: the autosave thread and an explicit save could
    both open it, and on Windows the second one fails with PermissionError. Adding the pid and
    the thread distinguished writers but not attempts - a retry on the same thread reused the
    name and failed identically five times, which is what the second report showed.
    """
    return path.with_name(
        f"{path.name}.{os.getpid()}.{threading.get_ident()}.{attempt}.tmp"
    )


def _directory_writable(directory: Path) -> bool:
    """True when a new file can be created in *directory*.

    The report''s log showed the same PermissionError on five different temp names: the
    directory itself refused new files, so retrying a different name could never help.
    """
    probe = directory / f".write-probe.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("probe")
        probe.unlink()
        return True
    except OSError as err:
        logger.warning("The state directory %s is not writable: %s", directory, err)
        return False


def _fallback_path(path: Path) -> Path:
    """Somewhere writable *and persistent* to keep a payload the state directory refuses.

    The system temp directory would be swept, which loses the session just as surely as not
    writing it; the per-user application data directory survives.
    """
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or tempfile.gettempdir()
    folder = Path(base) / "IsotopesAnalyse" / "state-fallback"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        logger.warning("Could not create the fallback state folder %s: %s", folder, err)
        return Path(tempfile.gettempdir()) / f"{path.name}.isotopes-fallback"
    return folder / path.name


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Write *data* as JSON atomically (temp file + fsync + rename).

    When the destination directory refuses the temp file outright - a state folder with a
    permission problem, which is what the report's log showed (the rename target was denied
    too) - the payload is written to the system temp directory and the location is reported
    once, so a session is not lost silently and the log is not flooded every autosave.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        logger.warning("Could not ensure the state directory %s: %s", path.parent, err)

    last_error: Exception | None = None
    for attempt in range(_WRITE_ATTEMPTS):
        tmp_path = _temp_path(path, attempt)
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
                "Save of %s was refused (%s); retrying with a fresh temp name", path, err
            )
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError as cleanup_err:
                logger.warning("Could not remove the temp file %s: %s", tmp_path, cleanup_err)
            if not _directory_writable(path.parent):
                # Retrying a different name cannot help a directory that refuses files.
                break
            if attempt == 0 and path.exists():
                # A read-only destination refuses the rename that publishes the temp file;
                # clearing the flag once is the fix, and it is what makes a state folder
                # restored from a read-only medium writable again.
                try:
                    os.chmod(path, 0o666)
                except OSError as chmod_err:
                    logger.warning(
                        "Could not clear the read-only flag on %s: %s", path, chmod_err
                    )
            continue
        except Exception as err:
            logger.exception("Failed to write %s: %s", path, err)
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError as cleanup_err:
                logger.warning("Could not remove the temp file %s: %s", tmp_path, cleanup_err)
            raise

    directory = str(path.parent)
    if directory not in _unwritable_reported:
        _unwritable_reported.add(directory)
        logger.error(
            "The state directory %s refuses writes (%s); keeping the payload in %s until it "
            "is writable again",
            directory,
            last_error,
            _fallback_path(path),
        )
    fallback = _fallback_path(path)
    with open(fallback, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())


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
