import json
from pathlib import Path

import pytest

from denial_lab.cli import build_parser, main

ROOT = Path(__file__).resolve().parents[1]
DEMO = str(ROOT / "examples" / "demo")


def run_cli(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.mark.parametrize("cmd", ["report", "flags", "worklist", "claims", "demo"])
def test_subcommands_exist(cmd):
    assert cmd in build_parser()._subparsers._group_actions[0].choices


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0 and "denial-lab 0.1.0" in capsys.readouterr().out


def test_no_command_is_an_error(capsys):
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


def test_report_text(capsys):
    code, out, _ = run_cli(capsys, "report", DEMO)
    assert code == 0 and out.startswith("denial-lab report: ")


@pytest.mark.parametrize("fmt,start", [("json", "{"), ("csv", "payer,"), ("html", "<!doctype")])
def test_report_formats(capsys, fmt, start):
    code, out, _ = run_cli(capsys, "report", DEMO, "--format", fmt)
    assert code == 0 and out.startswith(start)


def test_report_to_file(tmp_path, capsys):
    p = tmp_path / "r.json"
    code, out, _ = run_cli(capsys, "report", DEMO, "--format", "json", "-o", str(p))
    assert code == 0 and out == "" and json.loads(p.read_text(encoding="utf-8"))["flags"]


def test_report_limit(capsys):
    _, out, _ = run_cli(capsys, "report", DEMO, "--limit", "0")
    assert "more (use the flags command)" not in out


def test_flags_all_and_one_rule(capsys):
    _, out, _ = run_cli(capsys, "flags", DEMO)
    assert out.count("DL002-") == 6
    _, out, _ = run_cli(capsys, "flags", DEMO, "--rule", "dl004")
    assert out.count("DL004-") == 4 and "DL002-" not in out


@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_flags_formats(capsys, fmt):
    _, out, _ = run_cli(capsys, "flags", DEMO, "--format", fmt, "--rule", "DL008")
    assert "DL008-001" in out
    if fmt == "json":
        assert len(json.loads(out)) == 4


def test_worklist_top(capsys):
    _, out, _ = run_cli(capsys, "worklist", DEMO, "--top", "3")
    assert len(out.strip().splitlines()) == 4


def test_worklist_json(capsys):
    _, out, _ = run_cli(capsys, "worklist", DEMO, "--format", "json", "--top", "2")
    assert [w["rank"] for w in json.loads(out)] == [1, 2]


def test_top_must_be_positive(capsys):
    code, _, err = run_cli(capsys, "worklist", DEMO, "--top", "0")
    assert code == 2 and "--top" in err


def test_claims(capsys):
    _, out, _ = run_cli(capsys, "claims", DEMO)
    assert out.startswith("claim_id,source,") and len(out.splitlines()) == 1097


def test_as_of_changes_aging(capsys):
    _, a, _ = run_cli(capsys, "report", DEMO, "--format", "json")
    _, b, _ = run_cli(capsys, "report", DEMO, "--format", "json", "--as-of", "2027-03-01")
    assert json.loads(a)["ar_aging"] != json.loads(b)["ar_aging"]
    assert json.loads(b)["as_of"] == "2027-03-01"


def test_bad_as_of(capsys):
    code, _, err = run_cli(capsys, "report", DEMO, "--as-of", "soon")
    assert code == 2 and "--as-of" in err


def test_missing_data_dir(capsys, tmp_path):
    code, _, err = run_cli(capsys, "report", str(tmp_path / "nope"))
    assert code == 2 and err.startswith("error: ")


def test_policy_option(capsys, tmp_path):
    p = tmp_path / "p.toml"
    p.write_text('org_name = "Other Org"\n', encoding="utf-8")
    _, out, _ = run_cli(capsys, "report", DEMO, "--policy", str(p))
    assert out.startswith("denial-lab report: Other Org")


def test_bad_policy_names_the_file(capsys, tmp_path):
    p = tmp_path / "p.toml"
    p.write_text("bogus = 1\n", encoding="utf-8")
    code, _, err = run_cli(capsys, "report", DEMO, "--policy", str(p))
    assert code == 2 and "p.toml" in err and "bogus" in err


def test_demo_command_writes_inputs_and_reports(tmp_path, capsys):
    out = tmp_path / "d"
    code, text, _ = run_cli(capsys, "demo", str(out))
    assert code == 0 and "no real patients" in text
    assert (out / "claims.csv").exists() and (out / "out" / "report.html").exists()
    assert len(list((out / "remits").glob("*.835"))) == 34


def test_demo_refuses_non_empty_folder(tmp_path, capsys):
    (tmp_path / "x").write_text("1", encoding="utf-8")
    code, _, err = run_cli(capsys, "demo", str(tmp_path))
    assert code == 2 and "--force" in err


def test_demo_force_and_seed(tmp_path, capsys):
    (tmp_path / "x").write_text("1", encoding="utf-8")
    code, _, _ = run_cli(capsys, "demo", str(tmp_path), "--force", "--seed", "7")
    assert code == 0


def test_demo_other_seed_changes_claims(tmp_path, capsys):
    a, b = tmp_path / "a", tmp_path / "b"
    run_cli(capsys, "demo", str(a))
    run_cli(capsys, "demo", str(b), "--seed", "1")
    assert (a / "claims.csv").read_bytes() != (b / "claims.csv").read_bytes()


def test_single_835_file_runs(capsys):
    f = next((ROOT / "examples" / "demo" / "remits").glob("*.835"))
    code, out, _ = run_cli(capsys, "report", str(f))
    assert code == 0 and "Files read / claims used          1 /" in out
