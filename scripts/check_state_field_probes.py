"""Guard: managed state fields are read directly, never probed.

The self-attribute-probe guard (check_self_attribute_probes) covers ``self``; this one
covers the state layer. A managed field - every field the snapshot carries - is guaranteed
to exist on AppState (declared at construction by declare_snapshot_fields) and on its
holders, so ``getattr(app_state, "x", default)`` defends against a state that cannot
happen and hides typos. Two counts are ratcheted:

- getattr probes on concrete singletons and holders (app_state, self.overlay, ...):
  baseline 0 - any new probe fails.
- ``app_state.field or <empty>`` fallbacks: baseline pinned at today's level. Each of
  these needs a per-field decision (can the field legitimately be None?); the ratchet
  keeps the number from growing while that audit happens, and records the direction it
  must go: down.
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BASELINE = Path(__file__).resolve().parent / "state_field_probes_baseline.json"

#: Concrete objects whose managed fields are guaranteed; probing them is the defect.
CONCRETE_OBJECTS = {"app_state", "self.overlay", "self.legend", "self", "self.cache"}
#: Objects that may legitimately be duck-typed (function parameters, test stubs, the
#: half-built AppState during construction); probing them is the contract, not a defect.
DUCK_OBJECTS = {"state", "self._state", "self.store", "snapshot"}

SCANNED = ("adapters", "application", "core", "data", "ui", "utils", "visualization")


def _managed_names() -> frozenset[str]:
    from core.state.fields import SIMPLE_FIELDS
    from core import app_state as _as

    names = {field.name for field in SIMPLE_FIELDS}
    names |= set(_as.state_store.snapshot())
    names |= {"plot_panel_windows", "plot_panel_states", "plot_panels", "paleoisochron_ages"}
    names.discard("notify_language_change")
    return frozenset(names)


def count_probes(managed: frozenset[str]) -> tuple[dict[str, int], dict[str, int]]:
    getattr_hits: dict[str, int] = {}
    or_hits: dict[str, int] = {}
    for base in SCANNED:
        for path in sorted((ROOT / base).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            rel = path.relative_to(ROOT).as_posix()
            g = 0
            o = 0
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id == "getattr" and len(node.args) >= 2):
                    obj = ast.unparse(node.args[0])
                    arg1 = node.args[1]
                    if obj in CONCRETE_OBJECTS and isinstance(arg1, ast.Constant) \
                            and isinstance(arg1.value, str) and arg1.value in managed:
                        g += 1
                elif isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and len(node.values) == 2:
                    left, right = node.values
                    right_text = ast.unparse(right)
                    if right_text not in ("{}", "[]", "''", '""', "0", "0.0", "None", "dict()", "list()"):
                        continue
                    left_text = ast.unparse(left)
                    parts = left_text.split(".")
                    if len(parts) == 2 and parts[0] in ("app_state", "self.overlay", "self.legend") \
                            and parts[1] in managed:
                        o += 1
            if g:
                getattr_hits[rel] = g
            if o:
                or_hits[rel] = o
    return getattr_hits, or_hits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--fail-on-hits", action="store_true")
    args = parser.parse_args()

    managed = _managed_names()
    getattr_hits, or_hits = count_probes(managed)
    current = {"getattr": getattr_hits, "or_fallback": or_hits}

    if args.update:
        BASELINE.write_text(json.dumps(current, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("baseline updated: %d getattr + %d or-fallback in %d file(s)" % (
            sum(getattr_hits.values()), sum(or_hits.values()),
            len(set(getattr_hits) | set(or_hits))))
        return 0

    baseline = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {"getattr": {}, "or_fallback": {}}
    problems = []
    base_getattr = sum(baseline.get("getattr", {}).values())
    base_or = sum(baseline.get("or_fallback", {}).values())
    now_getattr = sum(getattr_hits.values())
    now_or = sum(or_hits.values())
    if now_getattr > base_getattr:
        problems.append("getattr probes grew: %d -> %d" % (base_getattr, now_getattr))
        for rel, count in sorted(getattr_hits.items()):
            if baseline.get("getattr", {}).get(rel, 0) < count:
                problems.append("  %s: %d probes" % (rel, count))
    if now_or > base_or:
        problems.append("or-fallbacks grew: %d -> %d" % (base_or, now_or))
        for rel, count in sorted(or_hits.items()):
            if baseline.get("or_fallback", {}).get(rel, 0) < count:
                problems.append("  %s: %d" % (rel, count))
    total = now_getattr + now_or
    print("# state-field probes: %d getattr + %d or-fallback (baseline %d + %d)" % (
        now_getattr, now_or, base_getattr, base_or))
    if problems:
        for line in problems:
            print(line)
    print("TOTAL=%d" % len(problems))
    if args.fail_on_hits and problems:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
