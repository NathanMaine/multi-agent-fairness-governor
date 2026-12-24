"""Run the CLI on synthetic data and record the result under docs/demo/.

    python3 -m scripts.demo.run_demo_capture

The governor is a command-line tool, so no server is started and no port is
opened. Commands run for real in a temporary directory with a minimal
environment; their output is rendered into showcase.html and recorded with
headless Chromium, with network access blocked.
"""

import json
import os
import shlex
import shutil
import site
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional

from scripts.demo import leakscan, storyboard, verify

REPO = Path(__file__).resolve().parents[2]
DEMO_DIR = REPO / "docs" / "demo"
SIZE = {"width": 1280, "height": 720}
NAMES = [
    "01-overview",
    "02-weighted-allocation",
    "03-capacity-limits",
    "04-evidence-log",
    "05-input-guardrails",
    "06-fairness-label",
    "07-verification",
]
CLIPS = {"02-capacity-limits": 2, "03-input-guardrails": 4}  # GIF name -> scene index


class Sandbox:
    """A temporary workspace where the demo commands run."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.paths = {}  # type: Dict[str, str]
        # The home folder is not rewritten: a home path in output must fail the leak check.
        for path, label in ((root, "/workspace"), (REPO, ".")):
            self.paths[str(path)] = label
            self.paths[str(path.resolve())] = label
        for name, text in storyboard.FIXTURES.items():
            (root / name).write_text(text, encoding="utf-8")
        self.env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(root),
            "PYTHONUSERBASE": site.getuserbase(),  # Keep user-installed packages importable.
            "PYTHONPATH": str(REPO),
            "PYTHONDONTWRITEBYTECODE": "1",
            "CI": "1",
            "NO_UPDATE_NOTIFIER": "1",
            "FORCE_COLOR": "1",
            "COLUMNS": "100",
        }
        if "SYSTEMROOT" in os.environ:  # Windows cannot start Python without it.
            self.env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]

    def run(
        self, args: List[str], expect: int = 0, cwd: Optional[Path] = None, columns: int = 100
    ) -> Dict[str, str]:
        done = subprocess.run(
            [sys.executable] + args,
            cwd=str(cwd or self.root), env=dict(self.env, COLUMNS=str(columns)),
            capture_output=True,
            text=True, timeout=600, check=False,
        )
        if done.returncode != expect:
            raise RuntimeError(
                f"{args} exited {done.returncode}, expected {expect}:\n{done.stdout}{done.stderr}"
            )
        return {
            "out": storyboard.normalize(done.stdout, self.paths).rstrip(),
            "err": storyboard.normalize(done.stderr, self.paths).strip(),
        }

    def cat(self, name: str) -> Dict[str, str]:
        return {"command": f"cat {name}", "output": (self.root / name).read_text().rstrip()}

    def allocate(self, tasks: str, agents: str, policy: str, *extra: str, expect: int = 0):
        args = ["-m", "src", "allocate", "--tasks", tasks, "--agents", agents, "--policy", policy]
        args += list(extra)
        return "python -m " + " ".join(map(shlex.quote, args[1:])), self.run(args, expect)


def build_scenes(box: Sandbox) -> List[dict]:
    """Run every command and arrange the real output into seven scenes."""

    def step(command: str, output: str, tone: str = "", stderr: str = "") -> Dict[str, str]:
        return {"command": command, "output": output, "tone": tone, "stderr": stderr}

    def ran(command: str, result: Dict[str, str]) -> Dict[str, str]:
        """A command with everything it printed: standard output, then standard error."""
        return step(command, storyboard.compact_allocation(result["out"]), stderr=result["err"])

    def panel(heading: str, *steps: Dict[str, str]) -> dict:
        return {"heading": heading, "steps": list(steps)}

    def scene(title, stages, columns, caption, *panels):
        return {"title": title, "stages": stages, "columns": columns,
                "caption": caption, "panels": list(panels)}

    def printed(result: Dict[str, str], stream: str = "out") -> str:
        """One stream of a command that must not have used the other, so nothing is dropped."""
        other = result["err" if stream == "out" else "out"]
        if other:
            raise RuntimeError(f"output would be hidden: {other}")
        return result[stream]

    version = printed(box.run(["--version"]))
    help_text = printed(box.run(["-m", "src", "allocate", "--help"]))

    weighted = ran(*box.allocate("tasks.json", "agents.json", "policy.json"))
    capped = ran(*box.allocate("tasks.json", "agents_capped.json", "policy.json"))

    first = ran(*box.allocate(
        "tasks.json", "agents.json", "policy.json",
        "--out", "allocation.json", "--log", "evidence.jsonl",
    ))
    second = ran(*box.allocate(
        "tasks.json", "agents_capped.json", "policy_fifo.json",
        "--out", "capped.json", "--log", "evidence.jsonl",
    ))
    evidence = storyboard.normalize((box.root / "evidence.jsonl").read_text(), box.paths).rstrip()
    saved = storyboard.compact_allocation((box.root / "allocation.json").read_text().rstrip())

    rejected = []
    for agents, policy, bad in (
        ("agents_duplicate.json", "policy.json", "agents_duplicate.json"),
        ("agents.json", "policy_string.json", "policy_string.json"),
        ("agents_fraction.json", "policy.json", "agents_fraction.json"),
    ):
        command, result = box.allocate(
            "tasks.json", agents, policy, "--log", "rejected.jsonl", expect=1
        )
        rejected += [
            step(**box.cat(bad)),
            step(command, printed(result, "err") + "\n(exit code 1)", "err"),
        ]
    if (box.root / "rejected.jsonl").exists():
        raise RuntimeError("a rejected run wrote an evidence record")
    history = (box.root / "evidence.jsonl").read_bytes()
    command, result = box.allocate(
        "tasks.json", "agents.json", "policy.json",
        "--out", "evidence.jsonl", "--log", "evidence.jsonl", expect=2,
    )
    if (box.root / "evidence.jsonl").read_bytes() != history:
        raise RuntimeError("a rejected run changed the evidence log")
    rejected.append(step(command, printed(result, "err") + "\n(exit code 2)", "err"))

    uneven = ran(*box.allocate("four_tasks.json", "uneven.json", "policy.json"))
    judged = printed(box.run(["judge.py"]))

    tests = printed(box.run(
        ["-m", "pytest", "tests/", "-q", "-p", "no:cacheprovider",
         "--basetemp", str(box.root / "pytest")],
        cwd=REPO, columns=70,
    ))
    checker = printed(box.run(
        ["-m", "scripts.check_shares", "--cases", "300", "--max-agents", "3"], cwd=REPO
    ))

    return [
        scene(
            "Overview: one command, three JSON inputs", ["load"], "7fr 5fr",
            "A command-line governor: tasks, agents and a policy go in; an allocation, "
            "fairness metrics and an optional evidence record come out.",
            panel("Entry point",
                  step("python --version", version),
                  step("python -m src allocate --help", help_text)),
            panel("Configuration",
                  step(**box.cat("policy.json")), step(**box.cat("agents.json"))),
        ),
        scene(
            "Priority-aware weighted allocation", ["load", "allocate", "measure"], "5fr 7fr",
            "High priority goes first. jordan-taylor has weight 2 and receives half "
            "of the six tasks, interleaved rather than in one block.",
            panel("Inputs", step(**box.cat("tasks.json")), step(**box.cat("agents.json"))),
            panel("Allocation and metrics", weighted),
        ),
        scene(
            "Capacity limits and unassigned work", ["allocate", "measure"], "4fr 8fr",
            "No agent exceeds its capacity. Work that does not fit is listed as "
            "unassigned, not dropped silently.",
            panel("Agents with limits", step(**box.cat("agents_capped.json"))),
            panel("Allocation and metrics", capped),
        ),
        scene(
            "Saved output and an append-only evidence log", ["record"], "1fr",
            "Each logged run appends one JSON line with a digest of the policy, so "
            "two different policies are distinguishable afterwards.",
            panel("Two logged runs",
                  first, step(**box.cat("policy_fifo.json")), second,
                  step("cat evidence.jsonl", evidence)),
        ),
        scene(
            "Input guardrails: reject before writing", ["load"], "1fr",
            "Three bad inputs, then one file named for both outputs. Every run stops "
            "with an error, writes nothing, and leaves the existing log as it was.",
            panel("Four rejected runs", *rejected),
        ),
        scene(
            "Fairness judged against the best achievable split", ["measure"], "1fr 1fr",
            "Rounding every share up or down scores 1.0, however lopsided the counts. "
            "The label stays balanced up to 1.5; all six tasks on one of three scores 6.0.",
            panel("Weights 1 and 10, four tasks", step(**box.cat("uneven.json")), uneven),
            panel("A split from somewhere else",
                  step(**box.cat("judge.py")),
                  step("python judge.py", judged)),
        ),
        scene(
            "Verification", ["load", "allocate", "measure", "record"], "1fr 1fr",
            "The test suite and a search for allocations that stray from their share, "
            "both run live during this capture, beside the file the first run saved.",
            panel("Checks",
                  step("python -m pytest tests/ -q", tests),
                  step("python -m scripts.check_shares --cases 300 --max-agents 3", checker)),
            panel("Saved allocation", step("cat allocation.json", saved)),
        ),
    ]


def assert_clean(page, blocklist: Dict[str, str]) -> None:
    findings = leakscan.scan_text(page.evaluate("document.body.innerText"), blocklist)
    if findings:
        raise RuntimeError(f"leak in rendered page: {sorted({f.category for f in findings})}")


def capture(scenes: List[dict], out: Path, blocklist: Dict[str, str]) -> Dict[str, tuple]:
    """Write screenshots to *out* and return {name: (webm path, seconds to trim)}."""
    from playwright.sync_api import sync_playwright

    html = (Path(__file__).parent / "showcase.html").read_text(encoding="utf-8")
    videos = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)

        def open_page(**options):
            context = browser.new_context(viewport=SIZE, offline=True, **options)
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            started = time.monotonic()
            page.set_content(html)
            page.evaluate("data => { scenes = data; }", scenes)
            return context, page, started

        context, page, _ = open_page(device_scale_factor=2)
        for index, name in enumerate(NAMES):
            page.evaluate("index => showScene(index, true)", index)
            clipped = page.evaluate("clippedPanels()")
            if clipped:
                raise RuntimeError(f"scene {index + 1} does not fit: {clipped}")
            assert_clean(page, blocklist)
            (out / f"{name}.png").write_bytes(leakscan.strip_png(page.screenshot()))
        context.close()

        plans = {"01-hero-walkthrough": list(range(len(scenes)))}
        plans.update({name: [index] for name, index in CLIPS.items()})
        for name, indexes in plans.items():
            context, page, started = open_page(
                record_video_dir=str(out / "raw"), record_video_size=SIZE
            )
            page.evaluate("index => showScene(index, false)", indexes[0])
            trim = time.monotonic() - started
            for index in indexes:
                page.evaluate("index => playScene(index)", index)
                assert_clean(page, blocklist)
            video = page.video
            context.close()
            videos[name] = (video.path(), trim)
        browser.close()
    return videos


def encode(ffmpeg: str, videos: Dict[str, tuple], out: Path) -> None:
    def run(source: str, trim: float, options: List[str], target: Path) -> None:
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-ss", f"{trim:.2f}", "-i", source]
            + options + ["-map_metadata", "-1", "-fflags", "+bitexact", str(target)],
            check=True, timeout=300,
        )

    palette = (
        "fps=12,scale=960:-2:flags=lanczos,split[s0][s1];[s0]palettegen=stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer:bayer_scale=5"
    )
    for name, (source, trim) in videos.items():
        run(source, trim, ["-vf", palette, "-loop", "0"], out / f"{name}.gif")
    source, trim = videos["01-hero-walkthrough"]
    run(
        source, trim,
        ["-c:v", "libx264", "-preset", "slow", "-crf", "23", "-pix_fmt", "yuv420p", "-an",
         "-flags:v", "+bitexact", "-metadata:s:v:0", "encoder=", "-bsf:v", "filter_units=remove_types=6",
         "-movflags", "+faststart"],
        out / "01-hero-walkthrough.mp4",
    )


def main() -> int:
    blocklist = leakscan.local_blocklist(REPO)
    ffmpeg = verify.find_ffmpeg()
    print(f"ffmpeg: {'found' if ffmpeg else 'missing, writing screenshots only'}")
    with tempfile.TemporaryDirectory(prefix="platform-demo-") as temp:
        root = Path(temp)
        out = root / "out"
        out.mkdir()
        (root / "work").mkdir()
        print("running commands...")
        scenes = build_scenes(Sandbox(root / "work"))
        transcript = json.dumps(scenes, indent=1).replace("\\n", "\n")
        findings = leakscan.scan_text(transcript, blocklist)
        if findings:
            raise RuntimeError(f"leak in transcript: {sorted({f.category for f in findings})}")
        print("recording...")
        videos = capture(scenes, out, blocklist)
        if ffmpeg:
            print("encoding...")
            encode(ffmpeg, videos, out)
        print("checking media before publishing...")
        media = sorted(p for p in out.iterdir() if p.suffix in verify.MEDIA)
        problems, _ = verify.check_files(out, media, blocklist)
        if problems:
            raise RuntimeError("media failed the check, nothing published:\n" + "\n".join(problems))
        for pattern, folder in (("*.png", "screenshots"), ("*.gif", "gifs"), ("*.mp4", "videos")):
            target = DEMO_DIR / folder
            target.mkdir(parents=True, exist_ok=True)
            for path in sorted(out.glob(pattern)):
                shutil.copyfile(str(path), str(target / path.name))
                print(f"  {target.relative_to(REPO)}/{path.name} {path.stat().st_size // 1024} KB")
    return verify.main()


if __name__ == "__main__":
    sys.exit(main())
