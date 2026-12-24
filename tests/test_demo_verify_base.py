"""The leak gate must not quietly check less than it was asked to.

The planted leak is built by concatenation so this file never contains one.
"""

import subprocess

import pytest

from scripts.demo import verify


@pytest.fixture
def repo(tmp_path):
    """A repository whose second commit leaks an address outside README.md and docs/."""

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path)] + list(args), check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.name", "Qzvfirst Qzvlast")
    git("config", "user.email", "qzv@example.com")
    (tmp_path / "README.md").write_text("hello\n")
    git("add", "-A")
    git("commit", "-qm", "start")
    git("tag", "start")
    (tmp_path / "notes.txt").write_text("mail someone@corp" + ".io\n")
    git("add", "-A")
    git("commit", "-qm", "notes")
    return tmp_path


@pytest.mark.parametrize("base", ["strat", "origin/mian", ""])
def test_a_named_base_that_does_not_exist_is_an_error(repo, capsys, base):
    assert verify.main(["--base", "start"], repo=repo) == 1

    with pytest.raises(SystemExit) as stopped:
        verify.main(["--base", base], repo=repo)

    assert stopped.value.code == 2
    assert "unknown revision for --base" in capsys.readouterr().err


def test_only_the_default_base_may_be_missing(repo, capsys):
    # No remote here, so the default falls back to HEAD and sees no committed change.
    assert verify.main([], repo=repo) == 0
    assert "git diff against HEAD" in capsys.readouterr().out

    with pytest.raises(SystemExit):
        verify.main(["--base", "origin/main"], repo=repo)
