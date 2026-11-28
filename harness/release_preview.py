# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Automatic candidate previews for releases awaiting the owner's visual test.

When a task reaches VISUAL_TEST_REQUIRED its reviewed code sits on a task
branch the owner never checks out.  This supervisor turns that gate into
something the owner can actually open: it materializes the exact reviewed
commit in a detached clone, launches the project's configured preview command
against a free loopback port, health-checks the URL, and records the result on
the release so Mission Control can show "Open the candidate preview".

The supervisor owns the full preview lifecycle: it starts previews for pending
releases, restarts them when a repaired candidate supersedes the old commit,
stops them once the owner responds, and reconciles stale processes after a
worker restart.  A preview failure is recorded on the release with the log
tail — never silently dropped.
"""
from __future__ import annotations

import json
import os
import plistlib
import sys
import ast
import shlex
import shutil
import signal
import socket
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from harness import board, git_process, owner_env, test_env, workspace_settings
from harness.project_context import project_context
from harness import platform_support
from harness import browser_acceptance


TICK_SECONDS = 5.0
HEALTH_POLL_SECONDS = 0.5
STOP_GRACE_SECONDS = 5.0
# Owner, 2026-10-02 ("so view app crashes"): failures say what happened and
# what to do, in words the owner can act on.
PORT_IN_USE = (
    "the app's port is already being used by another program, most likely a copy of this app "
    "you started yourself. Close that copy (press Control-C in its Terminal window), then press "
    "View app again."
)
NEVER_SERVED = (
    "the app is running but never opened a web page. A web app must serve on the port the "
    "harness gives it in PORT; ask Delivery to fix that, or run it yourself with the command below."
)
LOG_TAIL_BYTES = 1200
VIEW_APP = "view_app"
# One wake for every supervisor in this process: a View app click starts the
# candidate now instead of on the next tick.
_WAKE = threading.Event()


def wake() -> None:
    """Set the shared wake event so a pending preview tick runs immediately instead of waiting for the next tick cycle. Return: none; the effect is waking the supervisor thread."""
    _WAKE.set()


def preview_root(root: Any) -> Path:
    """Build the preview directory path for a given project root. Return: the board's preview subdirectory, derived from root, as a Path."""
    return board.board_dir(root) / "preview"


def _start_token(pid: int) -> str:
    """One ps-derived token so a reused PID is never mistaken for our child.

    An absent pid yields an empty token, as before. An environment that cannot
    run ``ps`` at all is a different thing entirely and says so by name.
    """
    return browser_acceptance._start_token(pid)


def preview_environment(source, extra=None, owner=None):
    """The environment a candidate preview is started with: the owner's own login-shell environment (`owner`, from
    owner_env.read — what his app gets when he starts it from his Terminal, his Claude sign-in included; owner 2026-11-21),
    PATH, and whatever this preview launch itself declares in `extra` (PORT, BROWSER) — nothing else from the worker's own
    environment, so a worker-only credential (the agents' Claude token, the manager's own proxy token) never reaches a
    candidate preview (P1).

    The owner's PATH comes first, then the worker's, and loses nothing; the folders the harness already
    searches for the owner's tools (Homebrew, ~/.local/bin, /usr/local/bin ...) follow,
    only where they exist, without repeats."""
    values = dict(owner or {})
    values.update(extra or {})
    folders = [item for item in str((owner or {}).get("PATH", "")).split(os.pathsep) if item]
    folders += [item for item in str(source.get("PATH", "")).split(os.pathsep) if item and item not in folders]
    tools = (*platform_support.discovery().owner_tool_directories(), *platform_support.discovery().GOVERNED_PATH_SUFFIX)
    folders += [item for item in tools if item not in folders and os.path.isdir(item)]
    values["PATH"] = os.pathsep.join(dict.fromkeys(folders))
    return values


def owner_preview_environment() -> tuple[dict[str, str], str]:
    """(the owner's own environment, "") or ({}, the plain reason it could not be read)."""
    try:
        return owner_env.read(), ""
    except owner_env.OwnerEnvError as error:
        return {}, str(error)


def _free_port() -> int:
    """Bind a loopback socket to port 0 so the OS picks an unused port, then close the socket. Return: the free port number."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _git(cwd: Path, *arguments: str) -> str:
    """Run a git command with the given arguments in cwd, raising ValueError if it exits non-zero. Return: the command's stripped stdout output."""
    result = git_process.run(
        ["git", *arguments], cwd=cwd, capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise ValueError(f"git {' '.join(arguments)} failed: {result.stderr.strip()[:300]}")
    return result.stdout.strip()


def _log_tail(path: Path) -> str:
    """Read the file at path and decode its last LOG_TAIL_BYTES as text, or give an empty string if it cannot be read. Return: the tail of the log output."""
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    return data[-LOG_TAIL_BYTES:].decode("utf-8", "replace").strip()


APP_BUNDLE_GLOBS = (
    "src-tauri/target/release/bundle/macos/*.app",
    "src-tauri/target/release/bundle/dmg/*.app",
    "dist/mac*/*.app",
    "out/*/*.app",
    "*.app",
)


def suggest_command(workspace: str) -> dict[str, str]:
    """Offer a one-click preview command ONLY when it executes no candidate code.

    workspace names the candidate checkout to look for a static index.html in.

    Review finding: suggesting `npm run dev` or `python3 app.py` puts the
    candidate's own scripts behind a single endorsed click - a destructive
    dev script would run with the owner's blessing. The suggestion is now
    limited to serving STATIC FILES with our interpreter's stock http.server,
    which executes nothing from the candidate. Projects that need their own
    process keep the deliberate type-it-yourself path, where the owner writes
    the command they are choosing to trust.

    Return: a dict with the suggested command and reason, or empty if none applies.
    """
    root = Path(workspace or "")
    if not workspace or not root.is_dir():
        return {}
    for entry in ("index.html", "public/index.html", "site/index.html", "dist/index.html"):
        candidate = root / entry
        if candidate.is_file():
            serve_dir = str(Path(entry).parent)
            return {
                "command": f"python3 -m http.server {{port}} --bind 127.0.0.1 --directory {serve_dir}",
                "reason": f"{entry} looks like a static site; this serves the files without running any candidate code",
            }
    return {}


def _imports_streamlit(text: str) -> bool:
    """Whether Python source really imports streamlit, in any import form.

    Takes the file's text. Reads the import statements themselves (`import streamlit`, `import os, streamlit as st`,
    `from streamlit import x`, `import streamlit.components.v1`), so the word in a comment or a string does not count.
    A file that does not parse is not a page the board can start: False."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "streamlit" for alias in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and not node.level and (node.module or "").split(".")[0] == "streamlit":
            return True
    return False


def _streamlit_page(source: Path) -> str:
    """The Streamlit page of a candidate checkout, or '' when it is not a Streamlit project.

    Takes the checkout folder. A project is Streamlit when one of its usual entry files (streamlit_app.py, app.py, main.py)
    imports streamlit; the first such file is returned by name. Unreadable files are skipped."""
    for name in ("streamlit_app.py", "app.py", "main.py"):
        try:
            text = (source / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if _imports_streamlit(text):
            return name
    return ""


def is_harness_checkout(source: Any) -> bool:
    """Whether this folder is a NoMoreHappyPath checkout (its manager and its start script are both there)."""
    try:
        if not str(source or "").strip():
            return False   # Path("") is the current folder; an unknown workspace is not a checkout
        root = Path(str(source))
        return (root / "scripts" / "start_project_manager.sh").is_file() and (root / "harness" / "project_manager.py").is_file()
    except (OSError, ValueError):
        return False


def detect_start(source: Path) -> dict[str, str]:
    """How to start a candidate checkout, found from its own files (backlog #12).

    Runs only when the owner clicks View app: that click is the owner's
    decision to run this candidate. Every command receives its port in PORT.
    """
    if (source / "start.sh").is_file():
        # 2026-11-05 (stranger run): a project that ships its own start script is started the way it says (a Streamlit app is
        # `streamlit run app.py`, not `python3 app.py`); the script receives its port in PORT like every other command.
        return {"command": "sh start.sh", "reason": "start.sh starts this project"}
    if is_harness_checkout(source):
        # 2026-11-09 (owner): a task that changes NoMoreHappyPath itself was told "not an app to open" because its start script lives in
        # scripts/, not in the top folder. The test copy gets the port in PORT, a throwaway data folder of its own and the next port for its
        # worker, so it can never touch the owner's real projects or the manager already running on 8740. The preview runs with a scrubbed
        # environment (no HOME), which the script refuses to start without, so HOME is set to the owner's own home folder.
        return {"command": "HOME=~ bash scripts/start_project_manager.sh --home {state_dir}/home --port {port} --worker-port $(({port} + 1)) --no-open",
                "reason": "scripts/start_project_manager.sh starts NoMoreHappyPath (a test copy with its own data folder)"}
    streamlit_page = _streamlit_page(source)
    if streamlit_page:
        # 2026-11-05 (second stranger run): a Streamlit page is not started by `python3 app.py` (it runs once in "bare mode" and
        # exits, so View app failed on an accepted app). It is served by Streamlit itself, on the port in PORT, on this computer only.
        return {"command": f"python3 -m streamlit run {shlex.quote(streamlit_page)} --server.port $PORT --server.address 127.0.0.1 "
                           "--server.headless true --browser.gatherUsageStats false",
                "reason": f"{streamlit_page} is a Streamlit page"}
    for name in ("app.py", "server.py", "main.py"):
        if (source / name).is_file():
            return {"command": f"python3 {name}", "reason": f"{name} starts this project"}
    package = source / "package.json"
    if package.is_file():
        try:
            scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts") or {}
        except (OSError, ValueError, AttributeError):
            scripts = {}
        if isinstance(scripts, dict) and scripts.get("start"):
            return {"command": "npm start", "reason": "package.json has a start script"}
    return suggest_command(str(source))


def copy_owner_files(project: Path, source: Path, names: list[str]) -> list[str]:
    """Copy the owner's local settings into a candidate checkout.

    Copies, never links, so a candidate cannot change the owner's files; a
    folder keeps the symlinks inside it as symlinks. A file the candidate
    already has (tracked) is left alone.
    """
    copied = []
    for name in names:
        origin, target = project / name, source / name
        if not (origin.exists() or origin.is_symlink()) or target.exists() or target.is_symlink():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if origin.is_dir() and not origin.is_symlink():
            shutil.copytree(origin, target, symlinks=True)
        else:
            shutil.copy2(origin, target, follow_symlinks=True)
        copied.append(name)
    return copied


def program_only(release: dict[str, Any]) -> bool:
    """A release whose task declared a program build (and no web app): it is downloaded, never previewed."""
    build = release.get("build")
    return isinstance(build, dict) and bool(build) and not build.get("with_web_app")


def request_view(root: Any, task: str) -> dict[str, Any]:
    """The owner clicked View app: open what runs, or start the candidate now."""
    state = board.snapshot(root)
    release = (state.get("releases") or {}).get(str(task or "")) or {}
    if release.get("status") != "VISUAL_TEST_REQUIRED" or (state.get("release_decisions") or {}).get(task):
        raise ValueError("this release is no longer waiting for your test")
    if (state.get("task_kinds") or {}).get(str(task or "")) == "analysis":
        raise ValueError("this task was an analysis, so there is no app to run. Use View FINDINGS.md on the card to read the report.")
    if program_only(release):
        raise ValueError("this release is a program built on a test machine: there is nothing to open in the browser. Use Get the build on the card.")
    preview = release.get("preview") or {}
    if preview.get("status") == "ready" and preview.get("url"):
        return {"status": "ready", "url": preview["url"]}
    if preview.get("status") == "app_bundle":
        return {"status": "opened", **open_app_bundle(root, task)}
    if preview.get("status") == "starting" and preview.get("requested") == VIEW_APP:
        return {"status": "starting"}
    branch_record = (state.get("task_branches") or {}).get(task)
    branch = (
        str(branch_record.get("branch") or "") if isinstance(branch_record, dict) else str(branch_record or "")
    ).removeprefix("refs/heads/")
    board.record_release_preview(root, task, {
        "status": "starting", "requested": VIEW_APP, "requested_at": board.now(),
        "head_commit": str(release.get("head_commit") or ""),
        "workspace": str((state.get("task_workspaces") or {}).get(task) or ""), "branch": branch,
        **({"kind": "phone"} if phone_project((state.get("task_workspaces") or {}).get(task)) else {}),
    })
    wake()
    return {"status": "starting"}


def find_app_bundle(workspace: str) -> Path | None:
    """The newest built macOS app bundle in a candidate workspace, if any."""
    base = Path(workspace or "")
    if not base.is_dir():
        return None
    candidates: list[Path] = []
    for pattern in APP_BUNDLE_GLOBS:
        for found in base.glob(pattern):
            if found.is_dir() and (found / "Contents" / "MacOS").is_dir():
                candidates.append(found)
    if not candidates:
        return None
    return max(candidates, key=lambda bundle: bundle.stat().st_mtime)


def open_app_bundle(root: Any, task: str) -> dict[str, Any]:
    """Open the release's recorded app bundle on the owner's desktop.

    Only the path the supervisor itself recorded is ever opened; the caller
    supplies nothing but the task name.
    """
    release = (board.snapshot(root).get("releases") or {}).get(str(task or "")) or {}
    preview = release.get("preview") or {}
    if preview.get("status") != "app_bundle":
        raise ValueError("this release has no built app bundle recorded")
    app_path = Path(str(preview.get("app_path") or ""))
    if (
        app_path.suffix != ".app"
        or not app_path.is_dir()
        or not (app_path / "Contents").is_dir()
    ):
        raise ValueError("the recorded app bundle is no longer present; rebuild or use the workspace path")
    # owner 2026-11-21: a bundle gets the owner's own environment too (`open --env`), as when he starts it himself
    owner_values, _ = owner_preview_environment()
    settings = [part for name, value in sorted(owner_values.items()) for part in ("--env", f"{name}={value}")]
    completed = subprocess.run(["/usr/bin/open", "-n", *settings, str(app_path)], capture_output=True, text=True, timeout=30)
    if completed.returncode != 0:
        raise ValueError(f"the app could not be opened: {completed.stderr.strip()[:200]}")
    return {"opened": True, "app_path": str(app_path), "app_name": app_path.stem}


PHONE_BUILD_SECONDS = 900
PHONE_APP = "build/ios/iphonesimulator/Runner.app"


def phone_project(source: Any) -> bool:
    """Owner 2026-11-28 ("Open on iPhone"): a Flutter app with an iOS folder, on a Mac, opens on the iPhone simulator, not in a
    browser tab."""
    try:
        if sys.platform != "darwin" or not str(source or "").strip():
            return False
        root = Path(str(source))
        pubspec = root / "pubspec.yaml"
        return pubspec.is_file() and (root / "ios").is_dir() and "flutter" in pubspec.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def phone_run_yourself(source: Path) -> str:
    """The command the owner can paste into Terminal to open the same copy on the simulator himself."""
    return f"(open -a DeviceHub || open -a Simulator) && cd {shlex.quote(str(source))} && flutter run"


def _simulator_device(environment: dict[str, str]) -> tuple[str, str]:
    """(id, name) of the iPhone simulator already running, else of the newest installed one."""
    listed = subprocess.run(["xcrun", "simctl", "list", "devices", "available", "-j"],
                            capture_output=True, text=True, timeout=60, env=environment)
    if listed.returncode != 0:
        raise ValueError("the iPhone simulator is not available on this Mac (Xcode's simulator tools did not answer)")
    phones = []
    for runtime, rows in (json.loads(listed.stdout or "{}").get("devices") or {}).items():
        if ".iOS-" not in runtime:
            continue
        version = tuple(int(part) for part in runtime.rpartition(".iOS-")[2].split("-") if part.isdigit())
        phones += [(row.get("state") == "Booted", version, row) for row in rows if str(row.get("name", "")).startswith("iPhone")]
    if not phones:
        raise ValueError("no iPhone simulator is installed. In Xcode open Settings, then Components, add an iOS simulator and try again.")
    _, _, row = max(phones, key=lambda item: (item[0], item[1]))
    return str(row["udid"]), str(row.get("name") or "iPhone")


def _show_simulator_window(udid: str) -> bool:
    """Put the simulated iPhone's window on screen: Device Hub (Xcode 27 and later), else the older Simulator app.
    Takes the simulator's id. Return: False when this Mac opened neither."""
    for arguments in ([f"devices://device/open?id={udid}"], ["-a", "Simulator"]):
        if subprocess.run(["/usr/bin/open", *arguments], capture_output=True, text=True, timeout=60).returncode == 0:
            return True
    return False


def open_on_iphone(source: Path, environment: dict[str, str], log_path: Path) -> str:
    """Build the copy at `source` for the simulator, start an iPhone simulator, install and launch the app, open its window.
    Return: the simulator's name. Raises ValueError with a plain reason."""
    if not shutil.which("flutter", path=environment.get("PATH")):
        raise ValueError("Flutter is not installed on this Mac (the flutter command was not found)")
    with log_path.open("ab") as log:
        log.write(f"\n=== open on iPhone {board.now()} | flutter build ios --simulator --debug\n".encode())
        log.flush()
        try:
            built = subprocess.run(["flutter", "build", "ios", "--simulator", "--debug"], cwd=source, env=environment,
                                   stdout=log, stderr=log, timeout=PHONE_BUILD_SECONDS)
        except subprocess.TimeoutExpired:
            raise ValueError(f"building the app for the iPhone simulator took longer than {PHONE_BUILD_SECONDS // 60} minutes") from None
    app = source / PHONE_APP
    if built.returncode != 0 or not app.is_dir():
        raise ValueError("the app did not build for the iPhone simulator (the log below says why)")
    with (app / "Info.plist").open("rb") as handle:
        bundle_id = str(plistlib.load(handle).get("CFBundleIdentifier") or "")
    udid, name = _simulator_device(environment)
    subprocess.run(["xcrun", "simctl", "boot", udid], capture_output=True, text=True, timeout=180, env=environment)  # already running is fine
    subprocess.run(["xcrun", "simctl", "terminate", udid, bundle_id], capture_output=True, text=True, timeout=60, env=environment)
    for step in (["xcrun", "simctl", "install", udid, str(app)], ["xcrun", "simctl", "launch", udid, bundle_id]):
        done = subprocess.run(step, capture_output=True, text=True, timeout=180, env=environment)
        if done.returncode != 0:
            raise ValueError(f"the app could not be opened on the {name} simulator: {done.stderr.strip()[:200]}")
    if not _show_simulator_window(udid):
        raise ValueError(f"the app is running on the {name} simulator, but this Mac could not open the window that shows it")
    return name


class Preview:
    """One running (or attempted) candidate preview process."""

    def __init__(self, task: str, head_commit: str, directory: Path) -> None:
        """Initialize a Preview for task at head_commit, rooted at directory, with no process, port, url, command or requested state yet. Return: none; the effect is only setting instance attributes."""
        self.task = task
        self.head_commit = head_commit
        self.directory = directory
        self.process: subprocess.Popen | None = None
        self.port = 0
        self.url = ""
        self.command = ""
        self.requested = ""
        # Identity of the processes this preview started: pid -> start time, recorded while they can be proven ours.
        self.members: dict[int, str] = {}

    @property
    def source(self) -> Path:
        """The checked-out candidate source directory. Return: directory's source subdirectory as a Path."""
        return self.directory / "source"

    @property
    def state_dir(self) -> Path:
        """The directory holding this preview's runtime state. Return: directory's state subdirectory as a Path."""
        return self.directory / "state"

    @property
    def log_path(self) -> Path:
        """The path to this preview's log file. Return: directory's preview.log file as a Path."""
        return self.directory / "preview.log"

    def alive(self) -> bool:
        """Check whether this preview's process is still running. Return: True if process is set and has not exited, False otherwise."""
        return bool(self.process and self.process.poll() is None)

    SAMPLE_SECONDS = 3.0         # sampled this fast right after launch...
    SAMPLE_INTERVAL = 0.01
    STEADY_INTERVAL = 0.5        # ...and at this pace for as long as the leader lives

    def remember_group(self) -> None:
        """Record who is in this preview's process group, but ONLY while the group's leader is alive.

        A group number cannot pass to another program while one of its members lives, so what is seen while the
        leader lives is ours. After the leader has exited, a process carrying its number could belong to anyone,
        so nothing more is recorded: the members seen earlier are all that can be proven.

        Return: none; the effect is updating self.members in place.
        """
        process = self.process
        if process is None or process.poll() is not None:
            return
        try:
            table = platform_support.process_identity().process_table()
        except OSError:
            return
        if process.poll() is not None:
            return                      # it left while the table was being read; this reading proves nothing
        leader = process.pid
        for pid, row in table.items():
            if row.get("pgid") == leader:
                self.members[pid] = str(row.get("start_token") or "")

    def watch_group(self) -> None:
        """Sample the group many times a second right after launch (a start script that daemonizes and exits at once), then twice a second while the leader lives."""
        def sample() -> None:
            """Poll the process group repeatedly: densely for SAMPLE_SECONDS after launch, then at the slower STEADY_INTERVAL while the leader lives. Return: none; the effect is looping, calling remember_group, until the process exits."""
            started = time.monotonic()
            while True:
                process = self.process
                if process is None or process.poll() is not None:
                    return
                self.remember_group()
                time.sleep(self.SAMPLE_INTERVAL if time.monotonic() - started < self.SAMPLE_SECONDS else self.STEADY_INTERVAL)
        threading.Thread(target=sample, name="harness-preview-group", daemon=True).start()

    def stop(self) -> None:
        """Terminate the preview's process group and any remembered members, giving STOP_GRACE_SECONDS for a SIGTERM exit before escalating to SIGKILL. Return: none; the effect is stopping the running process."""
        process = self.process
        self.process = None
        if process is None:
            return
        identity = platform_support.process_identity()
        if process.poll() is None:
            self.process = process
            self.remember_group()
            self.process = None
            identity.terminate_group(process, signal.SIGTERM)
            deadline = time.monotonic() + STOP_GRACE_SECONDS
            while process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.1)
            if process.poll() is None:
                identity.terminate_group(process, signal.SIGKILL)
                process.wait(timeout=5)
        # P18: the wrapping shell may already be gone (a start script that daemonizes) while the real server
        # lives on. Signal each remembered member that still has the same start time, one pid at a time.
        self._stop_remembered_members()
        self._stop_nested_agents()

    def _stop_nested_agents(self) -> None:
        """When this preview is a candidate copy of NMHP itself, a test project the owner created inside
        it may have launched its own Builder/Reviewer/CTO agent terminals; those are independent windowed
        processes, never members of this preview's own process group, so stopping the preview's own process
        never reached them (owner, candidate-preview test 2026-11-26: sessions it launched stayed open after
        the preview ended). Stop every active session of every project registered under the preview's own
        nested home, best-effort: a project or session this cannot reach is skipped, never raised."""
        if not is_harness_checkout(self.source):
            return
        nested_home = self.state_dir / "home"
        if not nested_home.is_dir():
            return
        from harness import control, project_registry
        try:
            projects = project_registry.entries(nested_home)
        except (OSError, ValueError):
            return
        for entry in projects:
            if not entry.get("code_root"):
                continue
            try:
                # the registered roots, not the code root alone: an adopted project keeps its sessions under its own data root
                # (Codex review 2026-11-27, R1-1)
                root = project_registry.context_for_entry(entry)
                sessions = control.snapshot(root).get("sessions", [])
            except (OSError, ValueError, KeyError):
                continue
            for session in sessions:
                if session.get("status") in control.ACTIVE_STATUSES:
                    try:
                        control.stop(root, session["id"])
                    except (OSError, ValueError):
                        pass

    def _stop_remembered_members(self) -> None:
        """Signal each still-live remembered member process, first SIGTERM then SIGKILL for whatever remains after a short grace period. Return: none; the effect is terminating the remembered members."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            members = self._live_remembered_members()
            if not members:
                return
            for pid in members:
                try:
                    os.kill(pid, sig)
                except (ProcessLookupError, PermissionError):
                    pass
            if sig == signal.SIGTERM:
                deadline = time.monotonic() + min(STOP_GRACE_SECONDS, 2.0)
                while self._live_remembered_members() and time.monotonic() < deadline:
                    time.sleep(0.1)

    def _live_remembered_members(self) -> list[int]:
        """Filter the remembered members to those still present in the process table with a matching start token. Return: the list of pids that are still provably ours."""
        if not self.members:
            return []
        try:
            table = platform_support.process_identity().process_table()
        except OSError:
            return []
        return [pid for pid, token in self.members.items() if pid in table and token and table[pid].get("start_token") == token]


class ReleasePreviewSupervisor:
    """Keep one healthy preview per release that awaits the owner's test."""

    def __init__(self, root: Any, *, tick_seconds: float = TICK_SECONDS) -> None:
        """Initialize the supervisor for root, ticking every tick_seconds, with no previews tracked yet and its own lock and stop event. Return: none; the effect is setting up the supervisor's state."""
        self.root = root
        self.tick_seconds = tick_seconds
        self.previews: dict[str, Preview] = {}
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self._last_failure = ""
        self._last_failure_at = 0.0

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        """Start the supervisor's background tick thread, raising ValueError if it is already started. Return: none; the effect is launching the worker thread."""
        if self.thread is not None:
            raise ValueError("release preview supervisor is already started")
        self.thread = threading.Thread(
            target=self._run, name="harness-release-preview", daemon=True,
        )
        self.thread.start()

    def _run(self) -> None:
        """Loop until stop_event is set, waking on the wake event or the tick_seconds timeout to run one tick, recording any tick failure without letting it kill the thread. Return: none; the effect runs until shutdown."""
        while not self.stop_event.is_set():
            _WAKE.wait(self.tick_seconds)
            _WAKE.clear()
            if self.stop_event.is_set():
                return
            try:
                self.tick()
            except Exception as error:  # noqa: BLE001 — a tick failure must never kill the worker
                print(f"HARNESS RELEASE PREVIEW | tick failed: {str(error)[:300]}", flush=True)
                self._record_tick_failure(error)

    def _record_tick_failure(self, error: BaseException) -> None:
        """P21: a crashed pass leaves a durable board event, not only a console line. A repeating failure is recorded again only after a minute."""
        message = f"{type(error).__name__}: {str(error)}"[:300]
        now = time.monotonic()
        if message == self._last_failure and now - self._last_failure_at < 60:
            return
        self._last_failure, self._last_failure_at = message, now
        try:
            board.record_preview_tick_failure(self.root, message)
        except (OSError, ValueError) as recording_error:
            print(f"HARNESS RELEASE PREVIEW | could not record the failure on the board: {str(recording_error)[:200]}", flush=True)

    def shutdown(self) -> None:
        """Stop the background thread, wait for it to join, then stop and clear every tracked preview. Return: none; the effect is a full supervisor shutdown."""
        self.stop_event.set()
        _WAKE.set()
        if self.thread is not None:
            self.thread.join(timeout=max(1.0, self.tick_seconds + 0.5))
        with self.lock:
            for preview in self.previews.values():
                preview.stop()
            self.previews.clear()

    # -- one pass ----------------------------------------------------------
    def tick(self) -> dict[str, Any]:
        """Run one supervisor pass under the lock. Return: the report dict produced by _tick_locked."""
        with self.lock:
            return self._tick_locked()

    def _tick_locked(self) -> dict[str, Any]:
        """Reconcile pending releases needing a preview: stop previews for closed, disappeared or changed-commit releases, then launch or update previews for the rest, honoring a paused project. Return: a report dict with the pending, stopped and paused state."""
        report: dict[str, Any] = {"pending": [], "stopped": [], "paused": False}
        paused = board.pause_state(self.root).get("status") != "active"
        report["paused"] = paused
        try:
            state = board.snapshot(self.root)
        except (OSError, ValueError):
            return report
        releases = state.get("releases") or {}
        decisions = state.get("release_decisions") or {}
        pending = {
            task: release for task, release in releases.items()
            if release.get("status") == "VISUAL_TEST_REQUIRED" and not decisions.get(task)
        }
        # Stop previews whose release closed, disappeared, or changed commit.
        for task in list(self.previews):
            release = pending.get(task)
            preview = self.previews[task]
            if release is None or str(release.get("head_commit") or "") != preview.head_commit:
                preview.stop()
                shutil.rmtree(preview.directory, ignore_errors=True)
                del self.previews[task]
                report["stopped"].append(task)
        if paused:
            # Never write board state or launch work under a paused project;
            # a preview that is already healthy keeps serving read-only.
            return report
        self._reconcile_recorded_processes(releases)
        settings = workspace_settings.load(self.root).get("preview") or {}
        for task, release in pending.items():
            report["pending"].append(task)
            if (state.get("task_kinds") or {}).get(task) == "analysis":
                continue        # an analysis has no app: no preview is started, checked or recorded for it
            self._ensure(task, release, settings, state)
        return report

    def _reconcile_recorded_processes(self, releases: dict[str, Any]) -> None:
        """Kill previous-worker preview processes we no longer own."""
        for task, release in releases.items():
            recorded = release.get("preview") or {}
            pid = recorded.get("pid")
            token = str(recorded.get("start_token") or "")
            if not pid or task in self.previews:
                continue
            # A recorded pid from a PREVIOUS worker: there is no Popen handle to
            # prove liveness with, so the start token is the only evidence that
            # this number is still the process we started. Even then the signal
            # goes to the pid alone, never to a GROUP addressed by that number -
            # a recycled pid would make that somebody else's group.
            if token and _start_token(int(pid)) == token:
                try:
                    os.kill(int(pid), signal.SIGTERM)
                except (ProcessLookupError, PermissionError, OSError):
                    pass

    def _record(self, task: str, preview_value: dict[str, Any]) -> None:
        """Record preview_value on the board for task, logging (but not raising) if the write fails. Return: none; the effect is a board write or a printed failure."""
        try:
            board.record_release_preview(self.root, task, preview_value)
        except (OSError, ValueError) as error:
            print(f"HARNESS RELEASE PREVIEW | record failed for {task}: {str(error)[:200]}", flush=True)

    def _ensure(
        self, task: str, release: dict[str, Any], settings: dict[str, Any],
        state: dict[str, Any],
    ) -> None:
        """Make sure task's preview matches release's head_commit and settings: skip program-only releases, honor an owner's skip, suggest or detect a start command, or launch/update a running preview using state. Return: none; the effect is a preview launch, record update or stop."""
        head_commit = str(release.get("head_commit") or "")
        recorded = release.get("preview") or {}
        workspace = str((state.get("task_workspaces") or {}).get(task) or "")
        branch_record = (state.get("task_branches") or {}).get(task)
        branch = (
            str(branch_record.get("branch") or "") if isinstance(branch_record, dict)
            else str(branch_record or "")
        ).removeprefix("refs/heads/")
        command = str(settings.get("command") or "").strip()
        if not head_commit:
            return
        if program_only(release):
            # Owner 2026-10-21: a program built on a test machine has nothing to start here, even if a command is saved.
            preview = self.previews.pop(task, None)
            if preview is not None:
                preview.stop()
                shutil.rmtree(preview.directory, ignore_errors=True)
            if recorded.get("status") != "skipped":
                self._record(task, {"status": "skipped", "head_commit": head_commit, "workspace": workspace, "branch": branch,
                                    "skipped_at": datetime.now(timezone.utc).isoformat()})
            return
        if not command and recorded.get("status") == "skipped":
            # The owner said there is nothing to run for this release; the
            # record stays until they change their mind (retry clears it).
            preview = self.previews.pop(task, None)
            if preview is not None:
                preview.stop()
                shutil.rmtree(preview.directory, ignore_errors=True)
            return
        if not command:
            preview = self.previews.get(task)
            if preview is not None and preview.requested == VIEW_APP and preview.alive():
                if recorded.get("status") != "ready" or recorded.get("pid") != preview.process.pid:
                    self._record(task, self._ready_value(preview, workspace, branch))
                return
            if recorded.get("requested") == VIEW_APP and recorded.get("status") == "starting":
                if preview is not None:
                    preview.stop()
                    del self.previews[task]
                self._launch(task, head_commit, "", settings, workspace, branch, requested=VIEW_APP)
                return
            if recorded.get("requested") == VIEW_APP and recorded.get("status") == "failed":
                # One plain line stays on the card until the owner clicks again.
                return
            preview = self.previews.pop(task, None)
            if preview is not None:
                # The owner cleared the command while a preview served: stop
                # the process before its record is overwritten, or an unclean
                # worker death later would orphan it invisibly.
                preview.stop()
                shutil.rmtree(preview.directory, ignore_errors=True)
            if phone_project(workspace):
                # Owner 2026-11-28: a phone app waits for "Open on iPhone"; an opened one stays recorded as opened.
                if recorded.get("status") not in {"phone", "phone_open"} or preview is not None:
                    self._record(task, {"status": "phone", "kind": "phone", "head_commit": head_commit, "workspace": workspace,
                                        "branch": branch})
                return
            bundle = find_app_bundle(workspace)
            if bundle is not None:
                built_at = datetime.fromtimestamp(
                    bundle.stat().st_mtime, tz=timezone.utc,
                ).isoformat()
                if (
                    recorded.get("status") != "app_bundle"
                    or recorded.get("app_path") != str(bundle)
                    or recorded.get("built_at") != built_at
                    or preview is not None
                ):
                    self._record(task, {
                        "status": "app_bundle",
                        "app_path": str(bundle),
                        "app_name": bundle.stem,
                        "built_at": built_at,
                        "head_commit": head_commit,
                        "workspace": workspace,
                        "branch": branch,
                    })
                return
            suggestion = suggest_command(workspace)
            if (
                recorded.get("status") != "unconfigured"
                or recorded.get("suggested_command") != suggestion.get("command", "")
                or preview is not None
            ):
                self._record(task, {
                    "status": "unconfigured",
                    "head_commit": head_commit,
                    "workspace": workspace,
                    "branch": branch,
                    "suggested_command": suggestion.get("command", ""),
                    "suggested_reason": suggestion.get("reason", ""),
                })
            return
        preview = self.previews.get(task)
        if preview and preview.alive() and preview.command == command:
            if recorded.get("status") != "ready" or recorded.get("pid") != preview.process.pid:
                self._record(task, self._ready_value(preview, workspace, branch))
            return
        if preview:
            preview.stop()
            del self.previews[task]
        if recorded.get("status") == "failed" and recorded.get("command") == command:
            # A recorded failure stays visible until the owner changes the
            # command or asks for a retry (which clears the record).
            return
        requested = VIEW_APP if recorded.get("requested") == VIEW_APP else ""
        self._launch(task, head_commit, command, settings, workspace, branch, requested=requested)

    def _ready_value(self, preview: Preview, workspace: str, branch: str) -> dict[str, Any]:
        """Build the board record for a preview that is ready and serving, using its workspace and branch. Return: a dict describing the ready preview, including its url, command, pid and start token."""
        return {
            "status": "ready",
            "requested": preview.requested or None,
            "url": preview.url,
            "command": preview.command,
            "pid": preview.process.pid,
            "start_token": _start_token(preview.process.pid),
            "head_commit": preview.head_commit,
            "workspace": workspace,
            "branch": branch,
            "started_at": board.now(),
        }

    def _launch(
        self, task: str, head_commit: str, command: str, settings: dict[str, Any],
        workspace: str, branch: str, *, requested: str = "",
    ) -> None:
        """Materialize the candidate checkout at workspace, detect or use command, start its process under settings, wait for it to answer, and record the outcome as ready or failed for task at head_commit on branch, tagged with requested. Return: none; the effect is launching the preview process and recording its result."""
        directory = preview_root(self.root) / task
        preview = Preview(task, head_commit, directory)
        preview.requested = requested
        environment = None
        declared = None
        failure = ""
        run_yourself = ""
        owner_values: dict[str, str] = {}
        hide = lambda text: owner_env.redactor(owner_values)(text) if owner_values else text
        try:
            self._materialize(preview, workspace)
            detected = requested == VIEW_APP and not command
            if detected:
                copy_owner_files(
                    project_context(self.root).code_root, preview.source,
                    list(settings.get("owner_files") or workspace_settings.DEFAULT_PREVIEW["owner_files"]),
                )
                if phone_project(preview.source):
                    self._open_phone(task, preview, head_commit, workspace, branch)
                    return
                start = detect_start(preview.source)
                if not start:
                    raise ValueError(
                        "there is nothing here we know how to start (no app.py, server.py, main.py, "
                        "npm start script or index.html)"
                    )
                command = start["command"]
            preview.port = _free_port()
            url_template = str(settings.get("url_template") or "http://127.0.0.1:{port}/")
            preview.url = url_template.replace("{port}", str(preview.port))
            preview.command = command
            rendered = command.replace("{port}", str(preview.port)).replace(
                "{state_dir}", shlex.quote(str(preview.state_dir)),
            )
            self._record(task, {
                "status": "starting", "url": preview.url, "command": command,
                "head_commit": head_commit, "workspace": workspace, "branch": branch,
                "requested": requested or None,
            })
            # PORT is how the candidate learns its port; BROWSER=true stops a
            # Python app from opening a second tab of its own. The PATH is widened
            # for every start, the owner's own command included: the worker is
            # started by launchd with only the system folders, so `npm` (Homebrew)
            # was "not found" for any Node project on a normal Mac.
            owner_values, owner_problem = owner_preview_environment()
            environment = preview_environment(
                os.environ, {"PORT": str(preview.port), "BROWSER": "true"} if detected else None, owner_values,
            )
            if detected:
                # 2026-11-05 (stranger run): the owner's try-it runs in the project's declared test environment (its interpreter
                # first on PATH, its variables), the one the review ran in; before, a Streamlit app was started with the computer's
                # plain Python and died on "No module named streamlit". An unready declaration never stops the try-it.
                try:
                    declared = test_env.resolve(self.root, preview.source)
                except test_env.TestEnvError:
                    declared = None
                environment = test_env.apply(environment, declared)
            # Owner, 2026-09-28 14:07: "if running the app crashes, let the
            # mission control give the full command ... the user will run it in
            # the shell." The clean checkout stays until the release closes.
            run_yourself = f"cd {shlex.quote(str(preview.source))} && " + (
                (f"PATH={shlex.quote(declared.python_dir)}:$PATH " if declared else "") + f"PORT={preview.port} {rendered}"
                if detected else rendered
            )
            with preview.log_path.open("ab") as log:
                log.write(f"\n=== preview launch {board.now()} | {rendered}\n".encode())
                if owner_problem:
                    log.write(f"=== your own setup could not be read, so the app starts without it: {owner_problem}\n".encode())
                log.flush()
                preview.process = subprocess.Popen(
                    rendered, shell=True, cwd=preview.source, env=environment,
                    stdout=log, stderr=log, start_new_session=True,
                )
                preview.watch_group()
            failure = self._await_health(preview, settings, find_listener=detected)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            failure = str(error)[:300]
        if failure:
            preview.stop()
            # A declared variable may come from a file outside the code (a URL with a password): the candidate's own output can
            # repeat it, and the board record is read by agents. Scrubbed before it is stored (Codex R1-1, 2026-11-05).
            self._record(task, {
                "status": "failed", "command": command, "head_commit": head_commit,
                "workspace": workspace, "branch": branch, "error": hide(test_env.scrub(failure, declared)),
                "log_tail": hide(test_env.scrub(_log_tail(preview.log_path), declared)), "requested": requested or None,
                "run_yourself": run_yourself or None,
            })
            return
        self.previews[task] = preview
        self._record(task, self._ready_value(preview, workspace, branch))

    def _open_phone(self, task: str, preview: Preview, head_commit: str, workspace: str, branch: str) -> None:
        """Owner 2026-11-28 ("Open on iPhone"): build the reviewed copy and open it on the iPhone simulator, with the owner's own
        environment (his Flutter and Xcode), and record "phone_open" with the simulator's name, or the plain reason it failed."""
        owner_values, _ = owner_preview_environment()
        hide = owner_env.redactor(owner_values) if owner_values else (lambda text: text)
        base = {"head_commit": head_commit, "workspace": workspace, "branch": branch, "requested": VIEW_APP, "kind": "phone"}
        environment = preview_environment(os.environ, None, owner_values)
        environment.setdefault("HOME", os.path.expanduser("~"))   # Flutter and Xcode keep their packages under the owner's home
        try:
            device = open_on_iphone(preview.source, environment, preview.log_path)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self._record(task, {**base, "status": "failed", "command": "flutter build ios --simulator --debug",
                                "error": hide(str(error)[:300]), "log_tail": hide(_log_tail(preview.log_path)),
                                "run_yourself": phone_run_yourself(preview.source)})
            return
        self._record(task, {**base, "status": "phone_open", "device": device, "started_at": board.now()})

    def _materialize(self, preview: Preview, workspace: str) -> None:
        """Check out the exact reviewed commit without touching the workspace."""
        if not workspace or not Path(workspace).is_dir():
            raise ValueError("the task workspace with the reviewed commit is not available")
        source = preview.source
        if source.is_dir():
            try:
                if _git(source, "rev-parse", "HEAD") == preview.head_commit:
                    preview.state_dir.mkdir(parents=True, exist_ok=True)
                    return
            except ValueError:
                pass
            shutil.rmtree(preview.directory, ignore_errors=True)
        preview.directory.mkdir(parents=True, exist_ok=True)
        preview.state_dir.mkdir(parents=True, exist_ok=True)
        result = git_process.run(
            ["git", "clone", "--no-checkout", workspace, str(source)],
            cwd=preview.directory, capture_output=True, text=True, timeout=300,
        )
        if result.returncode != 0:
            raise ValueError(f"could not clone the reviewed workspace: {result.stderr.strip()[:300]}")
        _git(source, "checkout", "--detach", preview.head_commit)

    def _await_health(self, preview: Preview, settings: dict[str, Any], *, find_listener: bool = False) -> str:
        """Poll preview's url until it answers, its process dies, or settings' startup_timeout_seconds elapses, optionally using find_listener to search the process group's own listening ports. Return: an empty string on success or a failure message explaining why health never arrived."""
        timeout = float(settings.get("startup_timeout_seconds") or 45)
        deadline = time.monotonic() + max(5.0, min(300.0, timeout))
        while time.monotonic() < deadline:
            preview.remember_group()
            if not preview.alive():
                return PORT_IN_USE if _port_in_use(preview.log_path) else \
                    "the preview command exited before serving its URL"
            if _answers(preview.url):
                return ""
            if find_listener:
                # A started app that ignores PORT is opened where it really
                # listens: a loopback port held by its own process group.
                for url in _group_listening_urls(preview.process):
                    if url != preview.url and _answers(url):
                        preview.url = url
                        preview.port = int(url.rstrip("/").rpartition(":")[2])
                        return ""
            time.sleep(HEALTH_POLL_SECONDS)
        if find_listener and not _group_listening_urls(preview.process):
            return NEVER_SERVED
        return f"the preview did not answer at {preview.url} within {int(timeout)}s"


def _answers(url: str) -> bool:
    """Check whether url responds to an HTTP GET without a server error. Return: True if the response status is below 500, False otherwise, including on any OSError."""
    try:
        with urlopen(url, timeout=3) as response:
            return response.status < 500
    except OSError:
        return False


def _group_listening_urls(process: subprocess.Popen | None) -> list[str]:
    """Loopback URLs served by the started command's own process group."""
    if process is None or process.poll() is not None:
        return []
    identity = platform_support.process_identity()
    try:
        table = identity.process_table()
    except OSError:
        return []
    pids = [pid for pid, row in table.items() if row.get("pgid") == process.pid]
    return identity.listening_urls(pids)


def _port_in_use(log_path: Path) -> bool:
    """Check whether the most recent preview launch recorded in log_path failed because its port was already in use.

    Return: True if the log's latest launch section mentions an address-in-use error, False otherwise.
    """
    try:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
    except OSError:
        return False
    # Only the latest launch counts; earlier attempts stay in the same log.
    tail = tail.rpartition("=== preview launch")[2]
    return any(marker in tail for marker in ("Address already in use", "EADDRINUSE", "address already in use"))
