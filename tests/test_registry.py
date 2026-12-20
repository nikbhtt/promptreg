import pytest

from promptreg import Registry, RegistryError, RenderError
from conftest import write_case, write_prompt


def test_loads_versions_and_latest(reg_dir):
    reg = Registry(reg_dir)
    assert reg.names() == ["invoice_extract", "support_reply"]
    assert reg.versions("support_reply") == [1, 2]
    assert reg.get("support_reply").version == 2
    assert reg.get("support_reply", 1).version == 1
    with pytest.raises(RegistryError):
        reg.get("support_reply", 9)


def test_render_pinned_version_and_schema_errors(reg_dir):
    reg = Registry(reg_dir)
    vals = {"customer_name": "Asha", "product": "ParcelPro", "ticket_text": "Where is my order?"}
    v1 = reg.render("support_reply", vals, version=1)
    v2 = reg.render("support_reply", vals)
    assert v1.startswith("You are a support agent for ParcelPro.\n")
    assert "Do not promise refunds" in v2 and "Do not promise refunds" not in v1
    with pytest.raises(RenderError) as exc:
        reg.render("support_reply", {**vals, "refund_limit": 50}, version=1)
    assert exc.value.errors == ["unknown variable 'refund_limit'"]


def test_sandbox_blocks_python_internals(tmp_path):
    write_prompt(tmp_path, "evil", 1, {"description": "x", "variables": {"x": {"type": "str"}}},
                 "{{ x.__class__.__mro__[1].__subclasses__() }}")
    reg = Registry(tmp_path)
    with pytest.raises(RenderError):
        reg.render("evil", {"x": "a"})


def test_malformed_files_are_rejected(tmp_path):
    d = tmp_path / "prompts" / "p"
    d.mkdir(parents=True)
    (d / "v1.j2").write_text("Hello {{ name }}")
    with pytest.raises(RegistryError, match="meta"):
        Registry(tmp_path)
    (d / "v1.j2").write_text('{#- meta {"variables": {}} -#}\n{% if %}')
    with pytest.raises(RegistryError):
        Registry(tmp_path)
    (d / "v1.j2").unlink()
    (d / "latest.j2").write_text('{#- meta {} -#}\nhi')
    with pytest.raises(RegistryError, match="v<N>"):
        Registry(tmp_path)


def test_lint_finds_undeclared_unused_and_budget(tmp_path):
    write_prompt(tmp_path, "p", 1, {"description": "d", "max_tokens": 5,
                                    "variables": {"a": {"type": "str"}, "unused": {"type": "str", "required": False}}},
                 "{{ a }} and {{ b }}")
    write_case(tmp_path, "p", "long", {"a": "x" * 100})
    findings = Registry(tmp_path).lint()
    msgs = [(lvl, m) for lvl, _, m in findings]
    assert ("error", "template uses 'b' but the schema does not declare it") in msgs
    assert ("warning", "'unused' is declared but never used") in msgs
    # rendering the case fails on 'b' (StrictUndefined), reported as an error not a crash
    assert any(lvl == "error" and "'b' is undefined" in m for lvl, m in msgs)


def test_lint_budget(tmp_path):
    write_prompt(tmp_path, "p", 1, {"description": "d", "max_tokens": 5, "variables": {"a": {"type": "str"}}},
                 "{{ a }}")
    write_case(tmp_path, "p", "long", {"a": "x" * 100})
    findings = Registry(tmp_path).lint()
    assert any("over max_tokens 5" in m for _, _, m in findings)
