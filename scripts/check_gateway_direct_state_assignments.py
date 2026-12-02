"""Check direct app_state assignments in gateway against runtime-only allowlist."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

_PATTERN = re.compile(r"self\._state\.(\w+)\s*=")

# These fields are runtime object references or transient diagnostics and are
# intentionally kept as direct assignments (not StateStore-managed domains).
ALLOWED_DIRECT_FIELDS = {
    "fig",
    "ax",
    "canvas",
    "legend_ax",
    "legend_update_callback",
    "embedding_progress_callback",
    "group_reveal_callback",
    "notify_callback",
    "group_marker_map",
    "annotation",
    "embedding_worker",
    "rectangle_selector",
    "lasso_selector",
    "selection_overlay",
    "selection_ellipse",
}


def scan_disallowed_fields(gateway_file: Path) -> dict[str, int]:
    try:
        text = gateway_file.read_text(encoding="utf-8")
    except Exception:
        return {}

    counts: dict[str, int] = {}
    for field in _PATTERN.findall(text):
        if field in ALLOWED_DIRECT_FIELDS:
            continue
        counts[field] = counts.get(field, 0) + 1
    return counts


def print_scan_result(counts: dict[str, int]) -> None:
    total = sum(counts.values())
    print(f"TOTAL={total}")

    if total <= 0:
        return

    for field, count in sorted(counts.items(), key=lambda item: item[1], reverse=True):
        print(f"{count}\t{field}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fail-on-hits", action="store_true")
    args = parser.parse_args()

    # Anchor to the repository root via this script's own location so the
    # scan works from any working directory (a hardcoded CWD path silently
    # returned an empty result -> false TOTAL=0 when run elsewhere).
    repo_root = Path(__file__).resolve().parents[1]
    gateway_file = repo_root / "core" / "state" / "gateway.py"
    if not gateway_file.exists():
        print(f"ERROR: gateway file not found at {gateway_file}")
        return 1
    counts = scan_disallowed_fields(gateway_file)
    total = sum(counts.values())
    print_scan_result(counts)

    if args.fail_on_hits and total > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
