"""promptreg: a versioned prompt-template registry with schema checks and golden snapshots."""
from .registry import Registry, RegistryError, RenderError, PromptVersion
from .snapshot import check, update_snapshots, CheckResult
from .diff import compare_versions

__all__ = [
    "Registry", "RegistryError", "RenderError", "PromptVersion",
    "check", "update_snapshots", "CheckResult", "compare_versions",
]
__version__ = "0.1.0"
