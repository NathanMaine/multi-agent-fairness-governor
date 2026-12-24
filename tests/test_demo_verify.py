"""Tests that the verification gate fails closed. Planted leaks are built by concatenation."""

import struct
import subprocess
import zlib

import pytest

from scripts.demo import verify

LEAK = "mail someone@corp" + ".io"


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path)] + list(args), check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.name", "Qzvfirst Qzvlast")
    git("config", "user.email", "qzv@example.com")
    (tmp_path / "README.md").write_text("hello\n")
    git("add", "-A")
    git("commit", "-qm", "start")
    return tmp_path


def test_passes_a_clean_repository(repo):
    assert verify.main([], repo=repo) == 0


@pytest.mark.parametrize(
    "name", ["README.md", "notes.txt", "r\u00e9sum\u00e9.txt", "docs/page.svg"]
)
def test_fails_on_a_leak_in_any_text_file(repo, name):
    (repo / name).parent.mkdir(exist_ok=True)
    (repo / name).write_text(LEAK + "\n", encoding="utf-8")
    assert verify.main([], repo=repo) == 1


@pytest.mark.parametrize("name", ["docs/shot.PNG", "scripts/demo/shot.png", "elsewhere.png"])
def test_fails_on_png_metadata_wherever_the_file_is(repo, name):
    hidden = _chunk(b"zTXt", b"Author\x00\x00" + zlib.compress(b"someone"))
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", b"\x00" * 13) + hidden + _chunk(b"IEND", b"")
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_bytes(png)
    problems, _ = verify.check_files(repo, [repo / name], {})
    assert any("metadata chunks" in problem for problem in problems)
    assert verify.main([], repo=repo) == 1


def test_fails_on_a_binary_format_it_cannot_inspect(repo):
    (repo / "docs").mkdir()
    (repo / "docs" / "picture.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBPxxxx")
    assert verify.main([], repo=repo) == 1


def test_fails_on_a_broken_readme_link(repo):
    (repo / "README.md").write_text("[x](docs/missing.gif)\n")
    assert verify.main([], repo=repo) == 1


def test_readme_link_with_a_query_is_checked_against_the_file(repo):
    (repo / "docs").mkdir()
    (repo / "docs" / "clip.mp4").write_bytes(b"\x00" * 6000)
    (repo / "README.md").write_text("[x](docs/clip.mp4?raw=true)\n")
    assert verify.check_links(repo) == []
    (repo / "docs" / "clip.mp4").write_bytes(b"\x00")
    assert verify.check_links(repo) == ["docs/clip.mp4?raw=true: only 1 bytes"]


def test_screen_text_that_reads_nothing_expected_is_a_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(verify, "ocr", lambda path: "unreadable noise")
    (tmp_path / "a.png").write_bytes(b"")
    problems = verify.check_screen_text(tmp_path / "a.png", "a.png", {}, None)
    assert problems and "proves nothing" in problems[0]
