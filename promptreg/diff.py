"""Compare two versions of a prompt on its example cases."""
from __future__ import annotations

import difflib

from .registry import Registry, RenderError
from .tokens import estimate_tokens


def unified(old: str, new: str, old_label: str, new_label: str) -> str:
    return "".join(difflib.unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True),
        fromfile=old_label, tofile=new_label,
    ))


def compare_versions(reg: Registry, name: str, a: int, b: int) -> list[dict]:
    """For each case: whether the rendered prompt changed, the diff and the token delta.

    A case that one version rejects (schema change) is reported with its error,
    which is exactly what a reviewer needs to see before callers break.
    """
    rows = []
    for case, values in reg.cases(name).items():
        row = {"case": case}
        texts = {}
        for v in (a, b):
            try:
                texts[v] = reg.render(name, values, v)
            except RenderError as exc:
                row[f"v{v}_error"] = "; ".join(exc.errors)
        if len(texts) == 2:
            row["changed"] = texts[a] != texts[b]
            row["tokens"] = (estimate_tokens(texts[a]), estimate_tokens(texts[b]))
            row["diff"] = unified(texts[a], texts[b], f"{name}@v{a}/{case}", f"{name}@v{b}/{case}")
        else:
            row["changed"] = True
        rows.append(row)
    return rows
