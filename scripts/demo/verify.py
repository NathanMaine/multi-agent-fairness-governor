"""Check docs, scripts and demo media for leaks, broken links and size limits.

    python3 -m scripts.demo.verify [--base origin/main]

The main guard against leaks is that the runner scans the exact text before it
is rendered. Reading images back with OCR is a second, best-effort check: OCR
misreads characters, and animations are sampled, not read frame by frame.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from scripts.demo import leakscan

REPO = Path(__file__).resolve().parents[2]
MEDIA = (".png", ".gif", ".mp4")
LIMITS = {".gif": 8 * 1024 * 1024, ".mp4": 10 * 1024 * 1024}
CONTAINER_TAGS = {
    "major_brand", "minor_version", "compatible_brands", "language", "handler_name", "vendor_id",
}
EXPECTED_ON_SCREEN = ("workspace", "scene")  # OCR must read these, or it has read nothing.
FRAMES_PER_SECOND = 2


def _run(args: List[str], cwd: Path) -> str:
    return subprocess.run(
        args, cwd=str(cwd), capture_output=True, encoding="utf-8", errors="replace",
        timeout=300, check=True,
    ).stdout


def find_ffmpeg() -> Optional[str]:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]
    except ImportError:
        return None
    return imageio_ffmpeg.get_ffmpeg_exe()


def targets(repo: Path, base: str) -> List[Path]:
    """README, docs, demo scripts, and every file changed or new since *base*."""
    paths = {repo / "README.md"}
    for folder in ("docs", "scripts/demo"):
        paths.update((repo / folder).rglob("*"))
    # -z keeps git from quoting unusual file names, which would hide those files.
    names = _run(["git", "diff", "--name-only", "-z", base], repo)
    names += _run(["git", "ls-files", "--others", "--exclude-standard", "-z"], repo)
    paths.update(repo / name for name in names.split("\0") if name)
    return sorted(p for p in paths if p.is_file() and "__pycache__" not in p.parts)


def ocr(path: Path) -> str:
    return _run(["tesseract", str(path), "stdout"], path.parent)


def check_media(path: Path, name: str, data: bytes) -> List[str]:
    """Reject metadata. Leaked values are looked for separately."""
    suffix = path.suffix.lower()
    if suffix == ".png":
        try:
            extra = set(leakscan.png_chunks(data)) - set(leakscan.PNG_KEEP)
        except (ValueError, IndexError):
            return [f"{name}: not a readable PNG"]
        return [f"{name}: metadata chunks {sorted(extra)}"] if extra else []
    if not shutil.which("ffprobe"):
        return []
    probe = json.loads(_run([
        "ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags",
        "-of", "json", str(path),
    ], path.parent))
    tags = dict(probe.get("format", {}).get("tags", {}))
    for stream in probe.get("streams", []):
        tags.update(stream.get("tags", {}))
    extra = set(tags) - CONTAINER_TAGS
    return [f"{name}: metadata tags {sorted(extra)}"] if extra else []


def check_screen_text(
    path: Path, name: str, blocklist: Dict[str, str], ffmpeg: Optional[str]
) -> List[str]:
    """OCR an image, or two frames per second of a GIF or video, as dark-on-light text."""
    with tempfile.TemporaryDirectory(prefix="platform-demo-ocr-") as temp:
        try:
            frames = [path]
            if ffmpeg:
                filters = "negate"
                if path.suffix.lower() != ".png":  # Animations are smaller: enlarge them.
                    filters = f"fps={FRAMES_PER_SECOND},scale=iw*2:-1:flags=lanczos,negate"
                subprocess.run(
                    [ffmpeg, "-loglevel", "error", "-i", str(path), "-vf", filters,
                     str(Path(temp) / "%05d.png")],
                    check=True, capture_output=True, timeout=300,
                )
                frames = sorted(Path(temp).glob("*.png"))
            text = "\n".join(ocr(frame) for frame in frames)
        except subprocess.CalledProcessError:
            return [f"{name}: could not be decoded, so it was not checked"]
    if not all(word in text.lower() for word in EXPECTED_ON_SCREEN):
        return [f"{name}: OCR read no expected text, so it proves nothing"]
    return [f"{name}: {f.category} on screen" for f in leakscan.scan_text(text, blocklist)]


def check_files(
    repo: Path, paths: Iterable[Path], blocklist: Dict[str, str]
) -> Tuple[List[str], List[str]]:
    """Return (problems, media that OCR could not read for lack of a tool)."""
    problems, unread = [], []  # type: Tuple[List[str], List[str]]
    ffmpeg = find_ffmpeg()
    for path in paths:
        name = str(path.relative_to(repo)) if repo in path.parents else path.name
        data = path.read_bytes()
        is_media = path.suffix.lower() in MEDIA
        if not is_media and b"\0" not in data:
            content = data.decode("utf-8", errors="replace")
            problems += [
                f"{name}:{f.line}: {f.category}" for f in leakscan.scan_text(content, blocklist)
            ]
            continue
        problems += [
            f"{name}: {f.category} in file bytes" for f in leakscan.scan_bytes(data, blocklist)
        ]
        if not is_media:
            problems.append(f"{name}: cannot inspect this binary format")
            continue
        problems += check_media(path, name, data)
        if shutil.which("tesseract") and (ffmpeg or path.suffix.lower() == ".png"):
            problems += check_screen_text(path, name, blocklist, ffmpeg)
        else:
            unread.append(name)
    return problems, unread


def check_links(repo: Path) -> List[str]:
    """Every relative link in README.md must exist and respect size limits."""
    readme = (repo / "README.md").read_text(encoding="utf-8")
    problems = []
    for link in re.findall(r"\]\(([^)\s]+)\)", readme):
        if link.startswith(("#", "http://", "https://", "mailto:")):
            continue
        target = repo / re.split(r"[?#]", link)[0]
        if not target.exists():
            problems.append(f"README.md: missing link target {link}")
        elif target.suffix.lower() in MEDIA and target.stat().st_size <= 5 * 1024:
            problems.append(f"{link}: only {target.stat().st_size} bytes")
    for path in (repo / "docs").rglob("*"):
        limit = LIMITS.get(path.suffix.lower())
        if limit and path.stat().st_size >= limit:
            problems.append(f"{path.relative_to(repo)}: over the size limit")
    return problems


def main(argv: Sequence[str] = (), repo: Path = REPO) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", help="revision to diff against (default: origin/main)")
    named = parser.parse_args(list(argv)).base
    base = "origin/main" if named is None else named
    known = subprocess.run(
        ["git", "rev-parse", "--verify", "-q", base], cwd=str(repo), capture_output=True,
        timeout=30, check=False,
    )
    if known.returncode != 0:
        if named is not None:  # Falling back would check less than was asked for.
            parser.error(f"unknown revision for --base: {named!r}")
        base = "HEAD"  # A clone without the default remote branch: check uncommitted work.

    blocklist = leakscan.local_blocklist(repo)
    paths = targets(repo, base)
    problems, unread = check_files(repo, paths, blocklist)
    diff = _run(["git", "--no-pager", "diff", base], repo)
    problems += [f"git diff line {f.line}: {f.category}" for f in leakscan.scan_text(diff, blocklist)]
    problems += check_links(repo)

    media = sum(p.suffix.lower() in MEDIA for p in paths)
    print(f"blocklist entries: {len(blocklist)} ({', '.join(sorted(set(blocklist.values())))})")
    print(f"patterns: {', '.join(sorted({c for c, _ in leakscan.PATTERNS} | {'email'}))}")
    print(f"scanned: {len(paths)} files ({media} media), git diff against {base}")
    print(f"media read by OCR: {media - len(unread)} of {media}")
    if unread:
        print(f"NOT READ (needs tesseract and ffmpeg): {', '.join(unread)}")
    for problem in sorted(set(problems)):
        print(f"FAIL {problem}")
    print("verification: " + ("FAILED" if problems else "passed"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
