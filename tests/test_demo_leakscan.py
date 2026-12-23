"""Tests for the demo pipeline's leak scanner.

Planted leaks are built by concatenation so this file never contains one.
"""

import struct
import subprocess
import zlib

import pytest

from scripts.demo import leakscan


def _blocklist():
    return leakscan.make_blocklist(
        username="zqxuser",
        home="/srv/homes/hhh111",
        hostname="wvk-box.local",
        repo_parent="/opt/work/ppp222",
        identities=["Patrice Qjmname", "patrice@qjm" + ".dev"],
    )


@pytest.mark.parametrize(
    "text",
    [
        "owner: ZQXUSER",
        "cwd /srv/homes/HHH111/x",
        "cwd /opt/work/ppp222/repo",
        "on wvk-box today",
        "by Patrice Qjmname",
        "hello qjmname",
    ],
)
def test_flags_local_identifiers_in_any_case(text):
    assert leakscan.scan_text(text, _blocklist())


@pytest.mark.parametrize(
    "text,category",
    [
        ("/Us" + "ers/someone/x", "local path"),
        ("C:\\Us" + "ers\\someone", "local path"),
        ("host 192.168" + ".1.20", "private IP"),
        ("host 10." + "1.2.3", "private IP"),
        ("host 172.20" + ".0.9", "private IP"),
        ("key s" + "k-abcdEFGH1234", "secret"),
        ("gh" + "p_" + "A1" * 12, "secret"),
        ("AK" + "IA" + "ABCDEFGHIJKLMNOP", "secret"),
        ("Authorization: Bear" + "er abcdef0123456789", "secret"),
        ("-----BEGIN RSA PRIV" + "ATE KEY-----", "secret"),
        ("mail someone@corp" + ".io", "email"),
        ("/ho" + "me/someone/x", "local path"),
        ("see /var/fol" + "ders/ab/cd", "local path"),
        ("see /private/tm" + "p/claude-501/s", "local path"),
        ("see /Volu" + "mes/Disk/x", "local path"),
        ("see /mn" + "t/share/x", "local path"),
        ("see /ro" + "ot/x", "local path"),
        ("see ~" + "/projects/thing", "local path"),
        ("tail 100.101" + ".2.3", "private IP"),
        ("ula fd12" + ":3456:789a::1", "private IP"),
        ("link fe80" + "::1ff:fe23:4567", "private IP"),
        ("h" + "f_" + "Ab1" * 10, "secret"),
        ("github_" + "pat_" + "Ab1_" * 8, "secret"),
        ("AI" + "za" + "Ab1_" * 9, "secret"),
        ("xox" + "b-1234567890-abcdef", "secret"),
        ("sk_" + "live_" + "Ab1" * 8, "secret"),
        ("eyJ" + "hbGciOiJI.eyJ" + "zdWIiOiIx.c2lnbmF0dXJl", "secret"),
        ("pass" + 'word = "hunter2hunter2"', "secret"),
        ("API_" + "KEY=Zz9Zz9Zz9Zz9", "secret"),
        ("postgres://admin:" + "s3cretpw@db/x", "secret"),
    ],
)
def test_flags_generic_leak_patterns(text, category):
    assert [f.category for f in leakscan.scan_text(text, {})] == [category]


@pytest.mark.parametrize(
    "text",
    [
        "alex.rivera@example.com and ops@acme.example",
        "bind 127.0.0.1 then reach 203.0.113.7",
        "task-count and risk-review and demo_tok_000000",
        "+@pytest.fixture",
        "demo@platform:/workspace$ python -m src allocate",
    ],
)
def test_allows_synthetic_values(text):
    assert leakscan.scan_text(text, _blocklist()) == []


def test_findings_name_the_category_and_line_but_not_the_value():
    findings = leakscan.scan_text("fine\nby Patrice Qjmname\n", _blocklist())
    assert findings and all(f.line == 2 for f in findings)
    assert "qjm" not in repr(findings).lower()


def test_finds_identifier_inside_binary_data():
    data = b"\x00\x01\xff" + b"tEXtauthor\x00zqxuser" + b"\xfe\x00"
    assert leakscan.scan_bytes(data, _blocklist())


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def test_strip_png_keeps_the_image_and_drops_metadata():
    header = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    idat = _chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
    text = _chunk(b"tEXt", b"Author\x00zqxuser")
    png = header + ihdr + text + idat + _chunk(b"IEND", b"")

    stripped = leakscan.strip_png(png)

    assert leakscan.png_chunks(stripped) == ["IHDR", "IDAT", "IEND"]
    assert stripped == header + ihdr + idat + _chunk(b"IEND", b"")


ADDRESS = b"someone@corp" + b".io"


def _gif(pixels=b"", comment=b""):
    def blocks(body):
        return (bytes([len(body)]) + body if body else b"") + b"\x00"

    screen = b"GIF89a" + struct.pack("<HHBBB", 1, 1, 0, 0, 0)
    note = b"\x21\xfe" + blocks(comment) if comment else b""
    image = b"\x2c" + struct.pack("<HHHHB", 0, 0, 1, 1, 0) + b"\x02" + blocks(pixels)
    return screen + note + image + b"\x3b"


def _box(kind, body):
    return struct.pack(">I", 8 + len(body)) + kind + body


@pytest.mark.parametrize(
    "data",
    [
        _gif(comment=ADDRESS),
        _box(b"ftyp", b"isom") + _box(b"moov", ADDRESS),
        b"\x89PNG\r\n\x1a\n" + _chunk(b"tEXt", ADDRESS) + _chunk(b"IEND", b""),
    ],
    ids=["gif-comment", "mp4-moov", "png-text"],
)
def test_patterns_apply_to_media_metadata(data):
    assert [f.category for f in leakscan.scan_bytes(data, {})] == ["email"]


@pytest.mark.parametrize(
    "data",
    [
        _gif(pixels=ADDRESS),
        _box(b"ftyp", b"isom") + _box(b"mdat", ADDRESS),
        b"\x89PNG\r\n\x1a\n" + _chunk(b"IDAT", ADDRESS) + _chunk(b"IEND", b""),
    ],
    ids=["gif-pixels", "mp4-mdat", "png-idat"],
)
def test_patterns_skip_compressed_pixels_but_exact_values_do_not(data):
    assert leakscan.scan_bytes(data, {}) == []
    assert leakscan.scan_bytes(data, {ADDRESS.decode(): "git identity"})


def test_unparseable_media_is_scanned_whole():
    assert leakscan.scan_bytes(b"GIF89a\x00 " + ADDRESS, {})


def test_local_blocklist_reads_env_values_and_git_identities(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path)] + list(args), check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.name", "Qzvfirst Qzvlast")
    git("config", "user.email", "qzv@example.com")
    (tmp_path / ".env").write_text("SERVICE=wholly-made-up-value\nSHORT=abc\n")
    (tmp_path / ".env.example").write_text("LOG_LEVEL=placeholder-value\n")
    (tmp_path / ".envs").mkdir()

    blocklist = leakscan.local_blocklist(tmp_path)

    assert blocklist["wholly-made-up-value"] == ".env value"
    assert blocklist["qzvfirst qzvlast"] == blocklist["qzv@example.com"] == "git identity"
    assert str(tmp_path.resolve().parent).lower() in blocklist
    assert "placeholder-value" not in blocklist and "abc" not in blocklist
