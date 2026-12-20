"""Load versioned prompt templates from a folder and render them safely.

Layout of a registry:

    prompts/<name>/v1.j2, v2.j2, ...   one file per released version
    prompts/<name>/cases/<case>.json   example inputs used for golden snapshots

Each template starts with a meta header in a Jinja comment:

    {#- meta {"description": "...", "max_tokens": 800,
              "variables": {"customer_name": {"type": "str"}}} -#}
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from jinja2 import StrictUndefined, TemplateSyntaxError, UndefinedError, meta as jmeta
from jinja2.sandbox import SandboxedEnvironment, SecurityError

from . import schema
from .tokens import estimate_tokens

META_RE = re.compile(r"\A\{#-?\s*meta\s*(\{.*?\})\s*-?#\}", re.DOTALL)
VERSION_RE = re.compile(r"^v(\d+)\.j2$")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class RegistryError(Exception):
    """The registry or a template file is malformed."""


class RenderError(Exception):
    """Values did not pass the schema, or the template failed to render."""

    def __init__(self, message: str, errors: list[str]):
        super().__init__(message + ": " + "; ".join(errors))
        self.errors = errors


@dataclass
class PromptVersion:
    name: str
    version: int
    path: Path
    source: str
    meta: dict
    sha256: str
    used_variables: set = field(default_factory=set)

    @property
    def variables(self) -> dict:
        return self.meta.get("variables", {})

    @property
    def label(self) -> str:
        return f"{self.name}@v{self.version}"


def _env() -> SandboxedEnvironment:
    # Sandboxed: a template cannot reach Python internals (e.g. __class__.__mro__),
    # and StrictUndefined turns a typo in a variable name into an error, not "".
    return SandboxedEnvironment(
        undefined=StrictUndefined, autoescape=False,
        keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True,
    )


class Registry:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.prompts_dir = self.root / "prompts"
        self.env = _env()
        self._prompts: dict[str, dict[int, PromptVersion]] = {}
        self.load()

    # loading -------------------------------------------------------------
    def load(self) -> None:
        if not self.prompts_dir.is_dir():
            raise RegistryError(f"no prompts/ folder under {self.root}")
        self._prompts = {}
        for pdir in sorted(p for p in self.prompts_dir.iterdir() if p.is_dir()):
            if not NAME_RE.match(pdir.name):
                raise RegistryError(f"bad prompt name '{pdir.name}' (use lower_snake_case)")
            versions = {}
            for f in sorted(pdir.glob("*.j2")):
                m = VERSION_RE.match(f.name)
                if not m:
                    raise RegistryError(f"{f}: template files must be named v<N>.j2")
                pv = self._parse(pdir.name, int(m.group(1)), f)
                versions[pv.version] = pv
            if versions:
                self._prompts[pdir.name] = versions

    def _parse(self, name: str, version: int, path: Path) -> PromptVersion:
        source = path.read_text(encoding="utf-8")
        m = META_RE.match(source)
        if not m:
            raise RegistryError(f"{path}: missing '{{#- meta {{...}} -#}}' header on the first line")
        try:
            meta = json.loads(m.group(1))
        except json.JSONDecodeError as exc:
            raise RegistryError(f"{path}: meta header is not valid JSON ({exc.msg})") from exc
        try:
            ast = self.env.parse(source)
        except TemplateSyntaxError as exc:
            raise RegistryError(f"{path}:{exc.lineno}: {exc.message}") from exc
        used = jmeta.find_undeclared_variables(ast)
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        return PromptVersion(name, version, path, source, meta, digest, used)

    # lookup --------------------------------------------------------------
    def names(self) -> list[str]:
        return sorted(self._prompts)

    def versions(self, name: str) -> list[int]:
        return sorted(self._get_all(name))

    def _get_all(self, name: str) -> dict[int, PromptVersion]:
        if name not in self._prompts:
            raise RegistryError(f"unknown prompt '{name}'")
        return self._prompts[name]

    def get(self, name: str, version: int | None = None) -> PromptVersion:
        all_versions = self._get_all(name)
        if version is None:
            version = max(all_versions)
        if version not in all_versions:
            raise RegistryError(f"{name} has no v{version} (has {sorted(all_versions)})")
        return all_versions[version]

    def cases(self, name: str) -> dict[str, dict]:
        out = {}
        cdir = self.prompts_dir / name / "cases"
        for f in sorted(cdir.glob("*.json")) if cdir.is_dir() else []:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise RegistryError(f"{f}: not valid JSON ({exc.msg})") from exc
            if not isinstance(data, dict):
                raise RegistryError(f"{f}: a case must be a JSON object of variable values")
            out[f.stem] = data
        return out

    # rendering -----------------------------------------------------------
    def render(self, name: str, values: dict, version: int | None = None) -> str:
        pv = self.get(name, version)
        resolved, errors = schema.validate(pv.variables, values)
        if errors:
            raise RenderError(f"{pv.label} rejected the input", errors)
        body = META_RE.sub("", pv.source, count=1)
        if body.startswith("\n"):
            body = body[1:]
        try:
            return self.env.from_string(body).render(**resolved)
        except (UndefinedError, SecurityError) as exc:
            raise RenderError(f"{pv.label} failed to render", [str(exc)]) from exc

    # linting -------------------------------------------------------------
    def lint(self) -> list[tuple[str, str, str]]:
        """Returns (level, where, message) tuples; level is 'error' or 'warning'."""
        out: list[tuple[str, str, str]] = []
        for name in self.names():
            for v in self.versions(name):
                pv = self.get(name, v)
                for e in schema.check_spec(pv.variables):
                    out.append(("error", pv.label, e))
                if "description" not in pv.meta:
                    out.append(("warning", pv.label, "no description in meta"))
                declared = set(pv.variables)
                for var in sorted(pv.used_variables - declared):
                    out.append(("error", pv.label, f"template uses '{var}' but the schema does not declare it"))
                for var in sorted(declared - pv.used_variables):
                    out.append(("warning", pv.label, f"'{var}' is declared but never used"))
            latest = self.get(name)
            cases = self.cases(name)
            if not cases:
                out.append(("warning", name, "no cases/ examples, so changes are not snapshot-tested"))
            budget = latest.meta.get("max_tokens")
            for case, values in cases.items():
                try:
                    text = self.render(name, values)
                except RenderError as exc:
                    for e in exc.errors:
                        out.append(("error", f"{latest.label} case '{case}'", e))
                    continue
                if budget is not None and estimate_tokens(text) > budget:
                    out.append(("error", f"{latest.label} case '{case}'",
                                f"about {estimate_tokens(text)} tokens, over max_tokens {budget}"))
        return out
