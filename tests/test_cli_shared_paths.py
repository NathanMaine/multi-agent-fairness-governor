"""A run must not overwrite its own inputs or evidence log through --out or --log."""

import json
import os
import shutil

import pytest
from click.testing import CliRunner

from src.cli import cli

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "fixtures")
HISTORY = '{"old": 1}\n{"old": 2}\n'


@pytest.fixture
def work(tmp_path):
    """Copies of the three inputs plus an evidence log that already has records."""
    for name in ("tasks.json", "agents.json", "policy.json"):
        shutil.copy(os.path.join(FIXTURES, name), str(tmp_path / name))
    (tmp_path / "evidence.jsonl").write_text(HISTORY, encoding="utf-8")
    return tmp_path


def _allocate(work, *extra):
    args = ["allocate"]
    for name in ("tasks", "agents", "policy"):
        args += [f"--{name}", str(work / f"{name}.json")]
    return CliRunner().invoke(cli, args + list(extra))


def _snapshot(work):
    return {p.name: p.read_bytes() for p in work.iterdir() if p.is_file()}


def _assert_rejected(work, before, result, first, second):
    assert result.exit_code == 2, result.output
    assert f"{first} and {second} name the same file" in result.output
    assert _snapshot(work) == before


def test_out_and_log_on_an_existing_evidence_log(work):
    log = str(work / "evidence.jsonl")
    before = _snapshot(work)
    result = _allocate(work, "--out", log, "--log", log)
    _assert_rejected(work, before, result, "--log", "--out")


def test_out_and_log_on_one_new_file_spelled_two_ways(work):
    (work / "sub").mkdir()
    before = _snapshot(work)
    result = _allocate(
        work, "--out", str(work / "new.jsonl"),
        "--log", os.path.join(str(work), "sub", "..", "new.jsonl"),
    )
    _assert_rejected(work, before, result, "--log", "--out")


@pytest.mark.parametrize("option", ["--out", "--log"])
@pytest.mark.parametrize("name", ["tasks", "agents", "policy"])
def test_writing_over_an_input_is_rejected(work, option, name):
    before = _snapshot(work)
    result = _allocate(work, option, str(work / f"{name}.json"))
    _assert_rejected(work, before, result, option, f"--{name}")


def test_another_name_for_an_input_is_still_that_input(work):
    os.link(str(work / "agents.json"), str(work / "alias.json"))
    before = _snapshot(work)
    result = _allocate(work, "--out", str(work / "alias.json"))
    _assert_rejected(work, before, result, "--out", "--agents")


def test_only_regular_files_collide(work):
    """Discarding both outputs stays allowed; the same real file for both does not."""
    discard = _allocate(work, "--out", os.devnull, "--log", os.devnull)
    assert discard.exit_code == 0, discard.output

    separate = _allocate(work, "--out", str(work / "out.json"), "--log", str(work / "evidence.jsonl"))
    assert separate.exit_code == 0, separate.output
    assert json.loads((work / "out.json").read_text(encoding="utf-8"))["allocation"]
    assert (work / "evidence.jsonl").read_text(encoding="utf-8").startswith(HISTORY)

    again = str(work / "out.json")
    assert _allocate(work, "--out", again, "--log", again).exit_code == 2
