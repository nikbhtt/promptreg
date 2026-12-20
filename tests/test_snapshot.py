import json

from promptreg import Registry, check, compare_versions, update_snapshots
from promptreg.cli import main
from promptreg.snapshot import markdown_report
from conftest import write_case, write_prompt


def test_committed_example_is_clean(reg_dir):
    res = check(Registry(reg_dir))
    assert res.ok and len(res.unchanged) == 4


def test_new_version_shows_diff_until_accepted(reg_dir):
    src = (reg_dir / "prompts/support_reply/v2.j2").read_text()
    (reg_dir / "prompts/support_reply/v3.j2").write_text(
        src.replace("Write a short reply", "Write a reply of at most 80 words"))
    res = check(Registry(reg_dir))
    assert not res.ok
    assert sorted(c["case"] for c in res.changed) == ["support_reply/late_delivery", "support_reply/refund_request"]
    report = markdown_report(res)
    assert "+Write a reply of at most 80 words" in report and "-Write a short reply" in report
    update_snapshots(Registry(reg_dir))
    assert check(Registry(reg_dir)).ok
    assert "v3" in json.loads((reg_dir / "promptreg.lock.json").read_text())["support_reply"]


def test_editing_a_released_version_is_caught_and_update_refused(reg_dir):
    p = reg_dir / "prompts/support_reply/v1.j2"
    p.write_text(p.read_text().replace("polite", "very polite"))
    reg = Registry(reg_dir)
    res = check(reg)
    assert res.edited_releases == ["support_reply@v1 was edited after release; add v3 instead"]
    try:
        update_snapshots(reg)
        raise AssertionError("update should refuse")
    except ValueError as exc:
        assert "edited after release" in str(exc)


def test_new_and_orphaned_cases(reg_dir):
    write_case(reg_dir, "invoice_extract", "gst_invoice", {"fields": ["gstin"], "invoice_text": "GSTIN: x"})
    (reg_dir / "prompts/invoice_extract/cases/basic.json").unlink()
    res = check(Registry(reg_dir))
    assert res.new == ["invoice_extract/gst_invoice"]
    assert res.orphaned == ["invoice_extract/basic"]
    stats = update_snapshots(Registry(reg_dir))
    assert stats == {"written": 1, "removed": 1}


def test_compare_versions_reports_schema_breaks(reg_dir):
    rows = {r["case"]: r for r in compare_versions(Registry(reg_dir), "support_reply", 1, 2)}
    assert rows["late_delivery"]["changed"] and rows["late_delivery"]["tokens"][1] > rows["late_delivery"]["tokens"][0]
    assert "unknown variable 'refund_limit'" in rows["refund_request"]["v1_error"]


def test_cli_exit_codes(reg_dir, tmp_path, capsys):
    root = str(reg_dir)
    assert main(["--root", root, "lint"]) == 0
    assert main(["--root", root, "check"]) == 0
    assert main(["--root", root, "render", "support_reply", "--set", "customer_name=Asha",
                 "--set", "product=X", "--set", "ticket_text=hi", "--set", "refund_limit=20"]) == 0
    assert "refund of up to 20" in capsys.readouterr().out
    assert main(["--root", root, "render", "support_reply", "--set", "customer_name=Asha"]) == 1
    assert main(["--root", str(tmp_path / "nope"), "list"]) == 2
    p = reg_dir / "prompts/invoice_extract/v1.j2"
    p.write_text(p.read_text().replace("Do not guess.", "Guess if unsure."))
    out = tmp_path / "report.md"
    assert main(["--root", root, "check", "--report", str(out)]) == 1
    assert "edited after release" in out.read_text()
