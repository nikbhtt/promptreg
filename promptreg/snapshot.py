"""Golden snapshots of rendered prompts, plus a lock on released versions.

`update_snapshots` renders every case with the latest version of each prompt and
stores the text under snapshots/<name>/<case>.txt. It also records the sha256 of
every template file in promptreg.lock.json.

`check` (run it in CI) fails when:
  * a rendered prompt differs from its snapshot (someone changed a prompt; the
    diff goes in the report so the change is reviewed, then accepted with update);
  * a case has no snapshot yet, or a snapshot has no case;
  * a released version was edited in place (its sha256 no longer matches the
    lock). Released versions are immutable: add v<N+1> instead, so callers that
    pin a version keep getting exactly what they tested.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .diff import unified
from .registry import Registry, RenderError
from .tokens import estimate_tokens

LOCK_NAME = "promptreg.lock.json"


@dataclass
class CheckResult:
    unchanged: list[str] = field(default_factory=list)
    changed: list[dict] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    orphaned: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    edited_releases: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.changed or self.new or self.orphaned or self.errors or self.edited_releases)


def _snap_path(reg: Registry, name: str, case: str) -> Path:
    return reg.root / "snapshots" / name / f"{case}.txt"


def _load_lock(reg: Registry) -> dict:
    p = reg.root / LOCK_NAME
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def edited_releases(reg: Registry) -> list[str]:
    lock = _load_lock(reg)
    out = []
    for name, versions in lock.items():
        for vkey, digest in versions.items():
            v = int(vkey.lstrip("v"))
            try:
                pv = reg.get(name, v)
            except Exception:
                out.append(f"{name}@{vkey} was released but its file is gone")
                continue
            if pv.sha256 != digest:
                out.append(f"{name}@{vkey} was edited after release; add v{max(reg.versions(name)) + 1} instead")
    return out


def check(reg: Registry) -> CheckResult:
    res = CheckResult()
    res.edited_releases = edited_releases(reg)
    for name in reg.names():
        latest = reg.get(name)
        cases = reg.cases(name)
        for case, values in cases.items():
            key = f"{name}/{case}"
            try:
                text = reg.render(name, values)
            except RenderError as exc:
                res.errors.append(f"{key}: " + "; ".join(exc.errors))
                continue
            path = _snap_path(reg, name, case)
            if not path.exists():
                res.new.append(key)
                continue
            old = path.read_text(encoding="utf-8")
            if old == text:
                res.unchanged.append(key)
            else:
                res.changed.append({
                    "case": key, "version": latest.version,
                    "tokens": (estimate_tokens(old), estimate_tokens(text)),
                    "diff": unified(old, text, f"snapshot/{key}", f"{latest.label}/{case}"),
                })
        snap_dir = reg.root / "snapshots" / name
        if snap_dir.is_dir():
            for f in sorted(snap_dir.glob("*.txt")):
                if f.stem not in cases:
                    res.orphaned.append(f"{name}/{f.stem}")
    snap_root = reg.root / "snapshots"
    if snap_root.is_dir():
        for d in sorted(p for p in snap_root.iterdir() if p.is_dir()):
            if d.name not in reg.names():
                res.orphaned.append(f"{d.name}/*")
    return res


def update_snapshots(reg: Registry) -> dict:
    """Accept the current renders as the new goldens. Refuses if a release was edited."""
    edited = edited_releases(reg)
    if edited:
        raise ValueError("refusing to update: " + "; ".join(edited))
    written = removed = 0
    for name in reg.names():
        cases = reg.cases(name)
        for case, values in cases.items():
            text = reg.render(name, values)
            path = _snap_path(reg, name, case)
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                path.write_text(text, encoding="utf-8")
                written += 1
        snap_dir = reg.root / "snapshots" / name
        for f in sorted(snap_dir.glob("*.txt")) if snap_dir.is_dir() else []:
            if f.stem not in cases:
                f.unlink()
                removed += 1
    lock = {name: {f"v{v}": reg.get(name, v).sha256 for v in reg.versions(name)} for name in reg.names()}
    (reg.root / LOCK_NAME).write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"written": written, "removed": removed}


def markdown_report(res: CheckResult) -> str:
    lines = ["# Prompt check", ""]
    total = len(res.unchanged) + len(res.changed) + len(res.new)
    lines.append(f"{total} cases rendered: {len(res.unchanged)} unchanged, "
                 f"{len(res.changed)} changed, {len(res.new)} without a snapshot.")
    lines.append("")
    for title, items in (("Released versions edited in place", res.edited_releases),
                         ("Render errors", res.errors),
                         ("Cases without a snapshot", res.new),
                         ("Snapshots without a case", res.orphaned)):
        if items:
            lines.append(f"## {title}")
            lines += [f"- {i}" for i in items]
            lines.append("")
    for c in res.changed:
        a, b = c["tokens"]
        lines.append(f"## Changed: {c['case']} (v{c['version']}, ~{a} -> ~{b} tokens)")
        lines += ["```diff", c["diff"].rstrip("\n"), "```", ""]
    if res.ok:
        lines.append("All prompts match their snapshots.")
    return "\n".join(lines) + "\n"
