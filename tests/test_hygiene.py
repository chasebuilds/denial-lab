"""Repo hygiene: no em dash, no local paths, no PHI-shaped data, packaging metadata."""

import csv
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "build", "dist", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv"}
TEXT_EXT = {".py", ".md", ".toml", ".csv", ".json", ".txt", ".html", ".yml", ".yaml", ".cfg",
            ".835", ".gitignore", ".gitattributes", ""}
EM_DASH = chr(0x2014)
LOCAL_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")


def text_files():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS or part.endswith(".egg-info")
                                  for part in p.relative_to(ROOT).parts):
            continue
        if p.suffix in TEXT_EXT or p.name in {"LICENSE", ".gitignore", ".gitattributes"}:
            out.append(p)
    return sorted(out)


FILES = text_files()


def test_found_text_files():
    names = {p.name for p in FILES}
    assert {"README.md", "pyproject.toml", "LICENSE", "ci.yml", "flags.csv", "claims.csv",
            "report.html", "policy.toml", "balances.csv"} <= names
    assert any(p.suffix == ".835" for p in FILES)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_em_dash(path):
    assert EM_DASH not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_unix_line_endings(path):
    assert b"\r" not in path.read_bytes()


PUBLIC = [p for p in FILES
          if p.relative_to(ROOT).parts[0] in ("docs", "examples") or p.name == "README.md"]


@pytest.mark.parametrize("path", PUBLIC, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_local_paths_in_public_files(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


def test_local_path_regex_works():
    assert LOCAL_PATH.search("C:" + chr(92) + "x")
    assert LOCAL_PATH.search("/" + "home" + "/x")
    assert not LOCAL_PATH.search("https://github.com/chasebuilds/denial-lab")
    assert not LOCAL_PATH.search("DL001: CLP totals differ")


SRC = sorted((ROOT / "src" / "denial_lab").glob("*.py"))


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_builtin_hash_in_source(path):
    text = path.read_text(encoding="utf-8")
    assert "hash" + "(" not in text and "random.seed(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_stdlib_only_imports(path):
    import sys

    allowed = set(sys.stdlib_module_names) | {"denial_lab", "__future__"}
    for m in re.finditer(r"^(?:from|import)\s+([A-Za-z_][\w]*)", path.read_text(encoding="utf-8"),
                         re.M):
        assert m.group(1) in allowed, m.group(1)


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_is_typed_with_future_annotations(path):
    if path.name in ("__init__.py", "__main__.py"):
        pytest.skip("no annotations here")
    assert "from __future__ import annotations" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_has_a_docstring_or_is_tiny(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith('"""') or len(text) < 100


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_never_names_a_local_path(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


def test_generator_uses_an_explicit_seeded_random():
    text = (ROOT / "src" / "denial_lab" / "demo.py").read_text(encoding="utf-8")
    assert "random.Random(seed)" in text
    assert "import time" not in text and "datetime.now" not in text and "today(" not in text


def test_tests_never_seed_with_hash():
    for p in (ROOT / "tests").glob("*.py"):
        text = p.read_text(encoding="utf-8")
        bad = "hash" + "("
        assert "seed(" + bad not in text and "Random(" + bad not in text


def test_demo_claims_look_synthetic():
    with (ROOT / "examples" / "demo" / "claims.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) > 500
    assert all(re.fullmatch(r"C\d{6}", r["claim_id"]) for r in rows)
    assert all(re.fullmatch(r"Payer [A-F]|", r["payer"]) for r in rows)
    forbidden = {"name", "dob", "ssn", "mrn", "address", "phone", "email", "zip", "npi"}
    assert not forbidden & {c.lower() for c in rows[0]}


def test_835_identifiers_are_placeholders():
    for p in (ROOT / "examples" / "demo" / "remits").glob("*.835"):
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"XX.(?!0000000001)\d{10}", text), p.name
        assert "SYNTH" in text and "PAYER" in text


def test_no_email_addresses_or_phone_numbers_in_examples():
    email = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
    phone = re.compile(r"\b\d{3}[-.]\d{3}[-.]\d{4}\b")
    for p in PUBLIC:
        if p.name == "README.md" or p.suffix == ".html":
            continue
        text = p.read_text(encoding="utf-8")
        assert not email.search(text) and not phone.search(text), p.name


def test_readme_says_synthetic_plainly():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "All data in this repository is synthetic" in text
    assert "no real patient" in text.lower()


@pytest.fixture(scope="module")
def pyproject():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_script_and_python(pyproject):
    assert pyproject["project"]["scripts"]["denial-lab"] == "denial_lab.cli:main"
    assert pyproject["project"]["requires-python"] == ">=3.11"
    assert pyproject["project"]["dependencies"] == []
    assert pyproject["build-system"]["build-backend"] == "setuptools.build_meta"


def test_pyproject_identity(pyproject):
    assert pyproject["project"]["authors"] == [{"name": "Chase Caicedo"}]
    assert pyproject["project"]["urls"]["Homepage"] == "https://github.com/chasebuilds/denial-lab"
    assert pyproject["project"]["name"] == "denial-lab"


def test_pytest_config(pyproject):
    ini = pyproject["tool"]["pytest"]["ini_options"]
    assert ini["pythonpath"] == ["src"]
    assert "-q" not in ini.get("addopts", "")


def test_ruff_excludes_build_dist(pyproject):
    assert {"build", "dist"} <= set(pyproject["tool"]["ruff"]["extend-exclude"])


def test_license_text():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License")
    assert "Copyright (c) 2026 Chase Caicedo" in text


def test_ci_workflow():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for s in ("ubuntu-latest", "windows-latest", '"3.11"', '"3.14"', "actions/checkout@v7",
              "actions/setup-python@v7", "contents: read", "ruff check .", "pytest"):
        assert s in ci, s
    assert " -q" not in ci


def test_gitignore_covers_caches():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for s in (".venv/", "__pycache__/", ".pytest_cache/", ".ruff_cache/", "*.egg-info/"):
        assert s in text


def test_gitattributes_normalizes_line_endings():
    assert "text=auto eol=lf" in (ROOT / ".gitattributes").read_text(encoding="utf-8")


def test_version_matches(pyproject):
    from denial_lab import __version__

    assert pyproject["project"]["version"] == __version__


def test_no_double_q_flag_anywhere():
    for p in FILES:
        if p.suffix in (".md", ".yml", ".toml"):
            assert " -qq" not in p.read_text(encoding="utf-8"), p.name
