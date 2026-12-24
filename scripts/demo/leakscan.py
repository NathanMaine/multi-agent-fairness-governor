"""Find local identifiers and secrets in demo text and media.

Standard library only. Findings name a category and a line, never the value,
so that reports and logs do not repeat what they caught.
"""

import getpass
import os
import platform
import re
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List

PATTERNS = [
    ("secret", r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}"),
    ("secret", r"(?<![A-Za-z0-9])(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}"),
    ("secret", r"gh[pousr]_[A-Za-z0-9]{16,}"),
    ("secret", r"github_pat_[A-Za-z0-9_]{20,}"),
    ("secret", r"(?<![A-Za-z0-9])hf_[A-Za-z0-9]{20,}"),
    ("secret", r"AKIA[0-9A-Z]{16}"),
    ("secret", r"AIza[0-9A-Za-z_-]{30,}"),
    ("secret", r"xox[abprs]-[A-Za-z0-9-]{10,}"),
    ("secret", r"Bearer\s+[A-Za-z0-9._~+/=-]{12,}"),
    ("secret", r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"),
    ("secret", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("secret", r"(?i:password|passwd|secret|api[_-]?key|token)[\"']?\s*[:=]\s*[\"']?[^\s\"',()\[\]{}]{8,}"),
    ("secret", r"[a-z][a-z0-9+.-]*://[^\s/:@\"']+:[^\s/@\"']+@"),
    # A neighbouring digit or dotted digit means a longer number. A full stop alone does not.
    ("private IP", r"(?<!\d)(?<!\d\.)(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])"
                   r"|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.\d{1,3}\.\d{1,3}(?!\.?\d)"),
    ("private IP", r"(?i)(?<![0-9a-z:])(?:f[cd][0-9a-f]{2}|fe80):[0-9a-f]{0,4}:[0-9a-f:]*"),
    ("local path", r"/(?:Users|home)/[A-Za-z0-9._-]+"),
    ("local path", r"(?<![\w.])/(?:Volumes|mnt|root)/[A-Za-z0-9._-]+"),
    ("local path", r"(?<!\w)~/[A-Za-z0-9._-]+"),
    ("local path", r"[A-Za-z]:\\{1,2}Users\\{1,2}[A-Za-z0-9._-]+"),
    ("local path", r"/(?:private/)?(?:var/folders|tmp/claude-)"),
]
EMAIL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%+-]*@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
# Domains reserved for documentation by RFC 2606.
RESERVED = re.compile(r"(?:^|\.)(?:example\.(?:com|net|org)|example|test|invalid|localhost)$", re.I)
GENERIC_IDENTITIES = {"github", "root", "localhost"}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_KEEP = ("IHDR", "PLTE", "tRNS", "IDAT", "IEND")


@dataclass(frozen=True)
class Finding:
    category: str
    line: int


def make_blocklist(
    username: str, home: str, hostname: str, repo_parent: str, identities: Iterable[str]
) -> Dict[str, str]:
    """Map each lower-cased sensitive value to its category."""
    values = [(username, "OS username"), (home, "home directory"), (repo_parent, "local path")]
    values += [(hostname, "hostname"), (hostname.split(".")[0], "hostname")]
    for identity in identities:
        values.append((identity, "git identity"))
        if "@" not in identity:
            values += [(word, "git identity") for word in identity.split() if len(word) >= 5]
    return {
        value.lower(): category
        for value, category in values
        if len(value) >= 3 and value.lower() not in GENERIC_IDENTITIES
        and not value.lower().startswith("noreply@")
    }


def local_blocklist(repo_root: Path) -> Dict[str, str]:
    """Collect this machine's identifiers. Held in memory, never written out."""

    def git(*args: str) -> List[str]:
        done = subprocess.run(
            ["git", "--no-pager"] + list(args),
            cwd=str(repo_root), capture_output=True, text=True, timeout=30, check=False,
        )
        return [line.strip() for line in done.stdout.splitlines() if line.strip()]

    identities = set(git("config", "user.name") + git("config", "user.email"))
    identities.update(git("log", "--all", "--format=%an%n%ae%n%cn%n%ce"))
    blocklist = make_blocklist(
        username=getpass.getuser(),
        home=os.path.expanduser("~"),
        hostname=platform.node(),
        repo_parent=str(repo_root.resolve().parent),
        identities=identities,
    )
    for env_file in repo_root.glob(".env*"):
        if not env_file.is_file() or env_file.suffix in (".example", ".sample", ".template"):
            continue  # Templates hold placeholders, and ".envs/" is not a settings file.
        for line in env_file.read_text(errors="ignore").splitlines():
            value = line.partition("=")[2].strip().strip("\"'")
            if len(value) >= 8:
                blocklist[value.lower()] = ".env value"
    return blocklist


def scan_text(text: str, blocklist: Dict[str, str]) -> List[Finding]:
    """Return one finding per category per line."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        lowered = line.lower()
        categories = [category for value, category in blocklist.items() if value in lowered]
        categories += [category for category, pattern in PATTERNS if re.search(pattern, line)]
        if any(not RESERVED.search(match.group(1)) for match in EMAIL.finditer(line)):
            categories.append("email")
        found += [Finding(category, number) for category in dict.fromkeys(categories)]
    return found


def _gif_without_pixels(data: bytes) -> bytes:
    def skip_table(offset: int, flags: int) -> int:
        return offset + (3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0)

    def sub_blocks(offset: int):
        parts = []
        while data[offset]:
            parts.append(data[offset + 1 : offset + 1 + data[offset]])
            offset += 1 + data[offset]
        return b"".join(parts), offset + 1

    offset = skip_table(13, data[10])
    kept = [data[:13]]
    while data[offset] != 0x3B:  # Trailer.
        if data[offset] == 0x21:  # Extension: comments and application data.
            body, offset = sub_blocks(offset + 2)
            kept.append(body)
        elif data[offset] == 0x2C:  # Image: skip its compressed pixels.
            offset = skip_table(offset + 10, data[offset + 9])
            _, offset = sub_blocks(offset + 1)
        else:
            raise ValueError("unknown GIF block")
    return b"\n".join(kept + [data[offset + 1 :]])


def _mp4_without_pixels(data: bytes) -> bytes:
    kept, offset = [], 0
    while offset < len(data):
        size = struct.unpack(">I", data[offset : offset + 4])[0]
        if size < 8:
            raise ValueError("unsupported MP4 box size")
        if data[offset + 4 : offset + 8] != b"mdat":
            kept.append(data[offset : offset + size])
        offset += size
    return b"\n".join(kept)


def _metadata(data: bytes) -> bytes:
    """Return *data* without compressed pixel payloads, whose bytes look random.

    Anything that cannot be parsed is returned whole.
    """
    try:
        if data.startswith(PNG_SIGNATURE):
            return b"\n".join(raw for kind, raw in _chunks(data) if kind != "IDAT")
        if data.startswith(b"GIF8"):
            return _gif_without_pixels(data)
        if data[4:8] == b"ftyp":
            return _mp4_without_pixels(data)
    except (IndexError, ValueError, struct.error):
        pass
    return data


def scan_bytes(data: bytes, blocklist: Dict[str, str]) -> List[Finding]:
    """Scan binary data: exact identifiers anywhere, patterns outside pixel data."""
    lowered = data.lower()
    found = [
        Finding(category, 0)
        for value, category in blocklist.items()
        if value.encode("utf-8") in lowered
    ]
    runs = b"\n".join(re.findall(rb"[\x20-\x7e]{6,}", _metadata(data))).decode("ascii")
    found += [Finding(f.category, 0) for f in scan_text(runs, {})]
    return list(dict.fromkeys(found))


def _chunks(data: bytes):
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("not a PNG file")
    offset = len(PNG_SIGNATURE)
    while offset < len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        end = offset + 12 + length
        yield data[offset + 4 : offset + 8].decode("ascii"), data[offset:end]
        offset = end


def png_chunks(data: bytes) -> List[str]:
    return [kind for kind, _ in _chunks(data)]


def strip_png(data: bytes) -> bytes:
    """Drop every chunk that is not needed to draw the image."""
    return PNG_SIGNATURE + b"".join(raw for kind, raw in _chunks(data) if kind in PNG_KEEP)
