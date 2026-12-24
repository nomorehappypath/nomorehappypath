# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Projects manager: the landing page and per-project board worker (spec §6.4, §7).

One stable manager process serves the scrolling project list. Opening a project
takes the exclusive activation lock and starts a SEPARATELY BOUND board worker
(the existing Mission Control viewer) on the board port for that project's
context; the manager never mutates a root captured by a running worker. Derived
information — task counts, running state, health — is computed from each
project's board at render time, never stored.

Phase 1 scope: Open, New project, Adopt existing, Repair, Delete (list-only), Close. The
Agent-reach disclosure lives in Help, not on the project view, and states
plainly that agent sessions run unconfined. Only the app's own Git work is
sandboxed.
"""
from __future__ import annotations

import html
import functools
import hmac
import json
import math
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness.local_server import ThreadingHTTPServer
from harness import board, board_surface, cli_capabilities, control, cost_center, global_settings, project_chat, project_memory, project_registry as registry, runtime_identity, update_check, warning_email
from harness.project_context import context_cli_arguments
from harness import story, upload_on_accept, workspace_settings
from harness import test_machine
from harness import contract_screens, platform_support, web_guard
from harness import support_mode
from harness.project_manager_page import PAGE

MANAGER_PORT = 8740
BOARD_PORT = 8741
PROJECT_ROUTE = "/project/"
PROXY_HEADER = "X-Harness-Manager-Proxy"
MACHINE_SETUP_FINISHED_NOTE = "Setup marked finished by the owner; the tools already on the machine are used as they are."
PROXY_TOKEN_ENV = "HARNESS_MANAGER_PROXY_TOKEN"
PROXY_BODY_LIMIT = board.MAX_TOTAL_ATTACHMENT_BYTES + 512 * 1024
# Studio's board (45 MB of state, ~35k events) needs ~6 s to start on a busy Mac;
# 5 s made every Open fail (2026-10-15). Adjust with HARNESS_WORKER_START_TIMEOUT
# or --worker-start-timeout, in seconds.
WORKER_START_TIMEOUT = 60.0
WORKER_START_TIMEOUT_ENV = "HARNESS_WORKER_START_TIMEOUT"


def _env_seconds(name: str, default: float) -> float:
    """A positive, finite number of seconds from the environment, else the default."""
    raw = os.environ.get(name, "")
    try:
        value = float(raw) if raw != "" else default
    except ValueError:
        return default
    return value if math.isfinite(value) and value > 0 else default


# Waits on the open/start path (2026-10-15: no project, however large, may be failed
# by a short fixed limit). Each can be raised with its environment variable.
# The board start wait above is a NO-PROGRESS window: it restarts whenever the
# worker's CPU time or memory changes.
READY_PROBE_TIMEOUT = _env_seconds("HARNESS_READY_PROBE_TIMEOUT", 5.0)      # one /api/ready request
RESUME_LAUNCH_TIMEOUT = _env_seconds("HARNESS_RESUME_LAUNCH_TIMEOUT", 300.0)  # one terminal relaunch request
WORKER_STOP_TIMEOUT = _env_seconds("HARNESS_WORKER_STOP_TIMEOUT", 30.0)      # worker flushing state on stop
PROXY_TIMEOUT = _env_seconds("HARNESS_PROXY_TIMEOUT", 120.0)                  # manager -> board request
PROGRESS_SAMPLE_SECONDS = 1.0
PAUSE_DRAIN_SECONDS = 1.0
PAUSE_STOP_TIMEOUT = 3.0
FOLDER_PROMPTS = {
    "new-parent": "Choose where the new project folder will be created",
    "adopt-project": "Choose the existing project folder to adopt",
    "repair-project": "Choose the project's current folder",
}

def project_folder_name(name: str) -> str:
    """Return a predictable safe folder name derived from a project name."""
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", str(name).strip()).strip("-._").lower()
    if not value:
        raise ValueError("the project name needs at least one letter or number")
    return value


def scaffold_code_root(parent_root: str, name: str) -> Path:
    """Compute the folder a new scaffolded project would be created at.

    Args:
        parent_root: the absolute path of the folder the new project folder
            will be created inside.
        name: the project name used to derive the folder's name.

    Return: the Path of the not-yet-created project folder; raises
    ValueError if parent_root is not an absolute, existing directory or a
    folder with that name already exists inside it.
    """
    parent = Path(str(parent_root)).expanduser()
    if not parent.is_absolute():
        raise ValueError("choose a parent folder")
    parent = parent.resolve()
    if not parent.is_dir():
        raise ValueError("the selected parent folder no longer exists")
    target = parent / project_folder_name(name)
    if target.exists():
        raise ValueError(f"{target.name} already exists in that folder; adopt it instead")
    return target


def choose_folder(purpose: str) -> str:
    """Open one fixed-purpose native macOS folder chooser."""
    prompt = FOLDER_PROMPTS.get(str(purpose))
    if not prompt:
        raise ValueError("unknown folder selection purpose")
    # The closed-set check above is the only thing keeping arbitrary text out of
    # the AppleScript, so it runs BEFORE the platform layer is reached.
    try:
        return platform_support.folder_chooser().choose(prompt)
    except platform_support.UnsupportedPlatformOperation as error:
        raise ValueError("native folder selection is available on macOS only") from error
    except platform_support.FolderSelectionTimeout as error:
        raise ValueError("folder selection timed out; try again") from error


def native_folder_selection_available() -> bool:
    """Can this platform open a folder dialog at all?

    False headless and on Linux, which is the normal case for the servers this
    port exists to support. The page asks this so it can offer a typed path
    instead of a button that cannot work.
    """
    try:
        platform_support.folder_chooser()
    except platform_support.UnsupportedPlatformOperation:
        return False
    return hasattr(os, "uname") and os.uname().sysname == "Darwin"


def folder_from_typed_path(raw: str, purpose: str, *, home=None) -> str:
    """Validate a typed folder path. Never fails silently.

    The interim answer where no native dialog exists. Every refusal below names
    what is wrong in words the owner can act on: a path that is merely rejected
    with "invalid" turns a typo into a support question.

    Validation is here, not in the platform layer, for the same reason the
    purpose table is: it is product policy, and the closed-set purpose check
    must still run first.
    """
    if not FOLDER_PROMPTS.get(str(purpose)):
        raise ValueError("unknown folder selection purpose")

    text = str(raw or "").strip()
    if not text:
        raise ValueError("type the full path to the folder, starting with /")
    if text.startswith("~"):
        text = os.path.expanduser(text)
    if not text.startswith("/"):
        raise ValueError("the path must be absolute — start it with /")

    candidate = Path(text)
    if not candidate.exists():
        raise ValueError(f"there is no folder at {candidate}")
    if not candidate.is_dir():
        raise ValueError(f"{candidate} is a file, not a folder")
    resolved = candidate.resolve()
    if not os.access(resolved, os.W_OK):
        raise ValueError(f"{resolved} is not writable by this user")

    # A project inside a project makes two boards fight over the same tree.
    if home is not None:
        for existing in registry.entries(home):
            root = existing.get("code_root")
            if not isinstance(root, str) or not root.strip() or not Path(root).is_absolute():
                raise ValueError("the project registry has an invalid code_root; repair the existing project folder")
            other = Path(root).resolve()
            if other == resolved:
                raise ValueError(f"{resolved} is already a project")
            if other in resolved.parents:
                raise ValueError(f"{resolved} is inside the existing project at {other}")
            # A new project's parent is not itself adopted: sibling projects
            # can share it. The generated child is checked again on creation.
            if purpose != "new-parent" and resolved in other.parents:
                raise ValueError(f"{resolved} contains the existing project at {other}")
    return str(resolved)


def list_folders(raw: str, *, start: Path) -> dict[str, Any]:
    """List server-side directories for the in-app folder browser."""
    text = str(raw or "").strip()
    folder = Path(text).expanduser() if text else Path(start)
    if not folder.is_absolute():
        raise ValueError("the path must be absolute — start it with /")
    folder = folder.resolve()
    if not folder.is_dir():
        raise ValueError(f"there is no folder at {folder}")
    try:
        children = sorted((child for child in folder.iterdir() if child.is_dir()),
                          key=lambda child: (child.name.casefold(), child.name))
    except OSError as error:
        raise ValueError(f"cannot read folders at {folder}: {error.strerror}") from error
    return {"path": str(folder), "parent": str(folder.parent),
            "folders": [{"name": child.name, "path": str(child)} for child in children]}


PROC_MOUNTS = "/proc/mounts"
_VOLUME_ROOTS = ("/media/", "/run/media/", "/mnt/")
# Mount points that belong to the operating system, never a place to keep a project.
_SYSTEM_MOUNTS = ("/boot", "/snap", "/var", "/usr", "/etc", "/proc", "/sys", "/dev", "/run", "/tmp", "/opt", "/home")
_NETWORK_FS = ("nfs", "nfs4", "cifs", "smb3", "smbfs", "fuse.sshfs")


def _mounted_volumes(mounts_text: str) -> list[dict[str, str]]:
    """Drives and network shares a person would pick: external disks, a second disk, a share.

    Read from the mount table, so a USB disk that is plugged in appears and one that
    is removed does not. Pseudo file systems, snaps and system folders are left out.
    """
    volumes: dict[str, dict[str, str]] = {}
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        device, mount, kind = parts[0], re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), parts[1]), parts[2]
        if mount == "/" or mount in volumes:
            continue
        under_volume_root = mount.startswith(_VOLUME_ROOTS)
        system = any(mount == prefix or mount.startswith(prefix + "/") for prefix in _SYSTEM_MOUNTS)
        real_disk = device.startswith("/dev/") and not device.startswith(("/dev/loop", "/dev/ram"))
        if not (under_volume_root or (not system and (real_disk or kind in _NETWORK_FS))):
            continue
        path = Path(mount)
        if not path.is_dir() or not os.access(path, os.R_OK | os.X_OK):
            continue
        volumes[mount] = {"name": path.name or mount, "path": mount, "kind": "drive"}
    return sorted(volumes.values(), key=lambda item: (item["name"].casefold(), item["path"]))


def folder_places() -> dict[str, Any]:
    """The left-hand list of the folder dialog: Home and its usual folders, Computer, then drives."""
    home = Path.home()
    places = [{"name": "Home", "path": str(home), "kind": "home"}]
    for name in ("Desktop", "Documents", "Downloads"):
        child = home / name
        if child.is_dir():
            places.append({"name": name, "path": str(child), "kind": "home-folder"})
    places.append({"name": "Computer", "path": "/", "kind": "root"})
    try:
        mounts = Path(PROC_MOUNTS).read_text(errors="replace")
    except OSError:
        mounts = ""
    places.extend(_mounted_volumes(mounts))
    return {"places": places}


def create_folder(raw_parent: str, raw_name: str) -> dict[str, Any]:
    """Make one new folder inside a folder the dialog is showing, like New Folder in the macOS dialog."""
    listing = list_folders(raw_parent, start=Path.home())
    name = str(raw_name or "").strip()
    if not name:
        raise ValueError("type a name for the new folder")
    if name in {".", ".."} or "/" in name or "\0" in name or len(name.encode()) > 255:
        raise ValueError("a folder name cannot contain / and must be 255 bytes or fewer")
    target = Path(listing["path"]) / name
    if target.exists():
        raise ValueError(f"{name} already exists in this folder")
    try:
        target.mkdir()
    except OSError as error:
        raise ValueError(f"cannot create {name} here: {error.strerror}") from error
    return {**list_folders(listing["path"], start=Path.home()), "created": str(target)}


def page_version() -> str:
    """One digest of the served page so stale browser tabs reload themselves."""
    import hashlib
    return hashlib.sha256(PAGE.encode("utf-8")).hexdigest()[:16]


def _limit_notices(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """One calm line for each terminal of this project that is waiting out its provider's usage limit."""
    try:
        return control.limit_notices(registry.context_for_entry(entry))
    except (OSError, ValueError, TypeError, KeyError):
        return []


def _waiting_sessions(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Managed terminals of this project that stopped to wait for the owner.

    Read from the project's own session records; a project whose storage is
    unreadable simply reports none, its health row already says why.
    """
    try:
        context = registry.context_for_entry(entry)
        return [
            {
                "id": str(item.get("id", "")),
                "label": str(item.get("label", "")),
                "role": str(item.get("role", "")),
                "reason": str(item.get("attention_reason") or "is waiting for you"),
                "since": str(item.get("attention_since") or ""),
            }
            for item in control.waiting_sessions(context)
        ]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def _project_sessions(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """The few session facts the Now card needs (kind, state, an open Claude sign-in or consent card); unreadable storage reads as none."""
    try:
        return [
            {"id": str(item.get("id", "")), "kind": str(item.get("kind", "")), "status": str(item.get("status", "")),
             "provider": str(item.get("provider", "")), "vendor": str(item.get("vendor", "")), "claude_auth_action": item.get("claude_auth_action")}
            for item in control.snapshot(registry.context_for_entry(entry)).get("sessions", [])
            if item.get("status") in control.ACTIVE_STATUSES
        ]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def _started_agent_models(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Kind, company and model of each agent this project has started and not ended (each keeps the model it started with); unreadable reads as none."""
    try:
        return [{"kind": item.get("kind", ""), "provider": item.get("provider", ""), "model": item.get("model", "")}
                for item in control.snapshot(registry.context_for_entry(entry)).get("sessions", [])
                if item.get("status") in control.ACTIVE_STATUSES]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def _project_cost(entry: dict[str, Any]) -> dict[str, Any]:
    """What the project's agents cost so far (cost center, read-only); unreadable reads as not measured, never as zero."""
    try:
        return cost_center.summarize(Path(entry["data_root"]) / "board")
    except Exception:   # noqa: BLE001 - one unreadable ledger never hides the project
        return {"available": False}


def _open_cards(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect this board's still-open, not-yet-expired owner action cards.

    Args:
        state: the board's full state document, read for its owner_actions.

    Return: a list of the owner_actions entries whose status is "open" and
    whose expiry (if any) has not yet passed.
    """
    current = datetime.now(timezone.utc)
    cards = []
    for card in (state.get("owner_actions") or {}).values():
        if not isinstance(card, dict) or card.get("status") != "open":
            continue
        expires = board.owner_action_expires_at(card)
        if expires is not None and expires <= current:
            continue
        cards.append(card)
    return cards


def derive_status(entry: dict[str, Any]) -> dict[str, Any]:
    """Truthful render-time status straight from the project's own board."""
    health = registry.entry_health(entry)
    counts = {"total": 0, "passed": 0, "open": 0, "awaiting_owner": 0}
    agent_counts = {"total": 0, "delivery": 0, "reviewer": 0, "cto": 0}
    running = False
    latest_progress = "No work has been started yet."
    latest_task = ""
    last_board_activity = ""
    resume_available = False
    paused = False
    board_pause_status = ""
    control_plane_hold = ""
    control_plane_hold_task = ""
    project_now = story.project_now({}, "")
    state_path = Path(entry["data_root"]) / "board" / "state.json"
    if state_path.is_file():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if not isinstance(state, dict):
                raise ValueError("board document is not an object")
            directions = state.get("task_owner_directions", {})
            releases = state.get("release_decisions", {})
            agents = state.get("agents", {})
            briefs = state.get("task_briefs", {})
            events = state.get("events", [])
            pause = state.get("project_pause", {"status": "active"})
            if not isinstance(directions, dict):
                raise ValueError("task_owner_directions is not an object")
            if not isinstance(releases, dict) or any(not isinstance(row, dict) for row in releases.values()):
                raise ValueError("release_decisions is not an object of records")
            if not isinstance(agents, dict) or any(not isinstance(row, dict) for row in agents.values()):
                raise ValueError("agents is not an object of records")
            if not isinstance(briefs, dict) or any(not isinstance(row, dict) for row in briefs.values()):
                raise ValueError("task_briefs is not an object of records")
            if not isinstance(events, list) or any(not isinstance(row, dict) for row in events):
                raise ValueError("events is not a list of records")
            if not isinstance(pause, dict):
                raise ValueError("project_pause is not an object")

            paused = pause.get("status") in {"paused", "resuming"}
            board_pause_status = str(pause.get("status") or "")
            # Backlog #11: a hold on a task that has since been cancelled,
            # accepted or released (recorded before holds closed themselves)
            # needs no repair; the card names the task that does.
            concluded = set(state.get("cancelled_tasks") or {}) | {
                str(task) for task, decision in releases.items() if board.owner_accept_is_real(state, str(task), decision)
            } | {
                str(task) for task, record in (state.get("releases") or {}).items()
                if isinstance(record, dict) and record.get("status") in {"VISUAL_TEST_REQUIRED", "ACCEPTED"}
            }
            for held_task, hold in sorted((state.get("control_plane_holds") or {}).items()):
                if isinstance(hold, dict) and hold.get("status") == "open" and str(hold.get("task") or held_task) not in concluded:
                    control_plane_hold = str(hold.get("reason") or "the app needs a repair before this task can move on")[:300]
                    control_plane_hold_task = str(hold.get("task") or held_task)
                    break

            counts["total"] = len(directions)
            resume_available = bool(directions)
            known_tasks = {str(task) for task in directions}
            accepted_tasks = {
                str(task) for task, decision in releases.items()
                if str(task) in known_tasks and board.owner_accept_is_real(state, str(task), decision)
            }
            counts["passed"] = len(accepted_tasks)
            sentinels = {"AWAITING_OWNER_DIRECTION", "GLOBAL_MONITOR", "REVIEW_QUEUE"}
            active_agents = [agent for agent in agents.values() if agent.get("active")]
            live = {
                agent.get("task") for agent in active_agents
                if agent.get("task") not in sentinels
            }
            # A live agent record on an ACCEPTED task is residue (a dead
            # terminal's board entry), never work in progress.
            live = {task for task in live if str(task) not in accepted_tasks}
            pending_release_records = state.get("releases", {})
            awaiting_owner = {
                str(task) for task, record in pending_release_records.items()
                if isinstance(record, dict)
                and record.get("status") == "VISUAL_TEST_REQUIRED"
                and str(task) not in accepted_tasks
                and not releases.get(str(task))
            }
            # Backlog #4 (2026-09-27): a requirements proposal waiting for the
            # owner's Go ahead / Modify is also waiting on the owner.
            confirmations = state.get("requirement_confirmations") or {}
            cancelled = state.get("cancelled_tasks") or {}
            awaiting_requirements = {
                str(task) for task, proposal in (state.get("requirement_proposals") or {}).items()
                if isinstance(proposal, dict) and proposal.get("status") == "awaiting_owner"
                and str(task) not in accepted_tasks and str(task) not in cancelled
                and not (confirmations.get(str(task)) or {}).get("text")
            }
            # Windows walk 2026-10-21: work that could not be fully tested for a cause only the owner can settle is waiting on him too.
            open_gaps = [
                gap for gap in (state.get("verification_gaps") or {}).values()
                if isinstance(gap, dict) and gap.get("state") in {"diagnosing", "owner_decision", "answered"}
                and str(gap.get("task")) not in accepted_tasks and str(gap.get("task")) not in cancelled
            ]
            awaiting_owner = awaiting_owner | awaiting_requirements
            counts["awaiting_owner"] = len(awaiting_owner)
            counts["open"] = len({task for task in live if str(task) not in awaiting_owner})
            running = bool({task for task in live if str(task) not in awaiting_owner})
            agent_counts["total"] = len(active_agents)
            for agent in active_agents:
                role = str(agent.get("role", "")).casefold()
                if role in {"engineering", "delivery", "developer"}:
                    agent_counts["delivery"] += 1
                elif role in {"qa", "reviewer", "independent reviewer"}:
                    agent_counts["reviewer"] += 1
                elif role == "cto":
                    agent_counts["cto"] += 1

            pending_tasks = [str(task) for task in directions if str(task) not in accepted_tasks]
            active_tasks = [str(task) for task in live if task]
            brief_candidates = [
                (str(task), brief) for task, brief in briefs.items()
                if (not active_tasks or str(task) in active_tasks)
                and str(task) not in accepted_tasks
            ]
            if brief_candidates:
                latest_task, brief = max(
                    brief_candidates, key=lambda item: str(item[1].get("updated_at", ""))
                )
                update = brief.get("update") or brief.get("plan")
                latest_progress = update if isinstance(update, str) and update.strip() else (
                    "Work is in progress and ready to continue." if latest_task in active_tasks
                    else "Saved work is ready to resume."
                )
            elif active_tasks:
                latest_task = sorted(active_tasks)[0]
                latest_progress = "Work is in progress and ready to continue."
            elif pending_tasks:
                latest_task = pending_tasks[-1]
                brief = briefs.get(latest_task, {})
                update = brief.get("update") or brief.get("plan")
                latest_progress = update if isinstance(update, str) and update.strip() else "Saved work is ready to resume."
            elif accepted_tasks:
                latest_task = max(
                    accepted_tasks,
                    key=lambda task: (str(releases.get(task, {}).get("recorded_at", "")), task),
                )
                latest_progress = "Accepted and complete. Reopen to add new instructions or tasks."

            if awaiting_owner and (not latest_task or str(latest_task) in awaiting_owner):
                latest_task = latest_task or sorted(awaiting_owner)[0]
                latest_progress = "Complete — waiting for your test and acceptance."
            elif str(latest_task) in awaiting_owner:
                latest_progress = "Complete — waiting for your test and acceptance."
            if awaiting_requirements and (not latest_task or str(latest_task) in awaiting_requirements
                                          or str(latest_task) not in awaiting_owner):
                latest_task = str(latest_task) if str(latest_task) in awaiting_requirements else sorted(awaiting_requirements)[0]
                latest_progress = (
                    "Your decision needed: the requirements are ready. Open Mission Control and "
                    "press Go ahead, or Modify to ask for changes."
                )
            if open_gaps:
                gap = open_gaps[0]
                latest_task = str(gap.get("task"))
                latest_progress = f"Not fully tested: the harness is settling it by itself ({str(gap.get('reason') or '')[:200]})."
            # 2026-10-25: a part the harness stopped repairing after repeated failed reviews. Information, never a request to the owner.
            stopped = [e for e in (state.get("review_escalations") or {}).values()
                       if e.get("status") == "could_not_finish" and str(e.get("task")) not in accepted_tasks and str(e.get("task")) not in cancelled]
            if stopped:
                latest_task = str(stopped[0].get("task"))
                latest_progress = str(stopped[0].get("outcome") or "Could not finish one part of the work; nothing of it was released.")
            # Batch 2 item C: a review waiting on a signed-out reviewer stops all
            # progress; the card says so before anything else.
            needed = state.get("reviewer_needed") or {}
            if isinstance(needed, dict) and needed.get("sign_in"):
                latest_progress = (
                    f"{board.REVIEWER_SIGN_IN_HEADLINE}. Open the Reviewer's terminal and {needed.get('sign_in_how') or 'run /login'}."
                )
            event_times = [str(event.get("at", "")) for event in events if event.get("at")]
            if event_times:
                last_board_activity = max(event_times)
            # 2026-10-27 Mission Control story: the same pure computation the task page reads, over the full persisted board.
            project_now = story.project_now(
                state, str(latest_task), paused=paused, accepted_tasks=accepted_tasks, awaiting_owner=awaiting_owner,
                awaiting_requirements=awaiting_requirements, tasks_total=counts["total"], owner_cards=_open_cards(state),
                sessions=_project_sessions(entry), agents=active_agents, cost=_project_cost(entry), redact=board._redact_secrets)
            if paused:
                running = False
                resume_available = True
                latest_progress = (
                    "Resume recovery is in progress. The board remains read-only until reconciliation completes."
                    if pause.get("status") == "resuming" else
                    "Paused safely. Saved work is read-only and ready to resume."
                )
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            health = {
                "ok": False,
                "reasons": health["reasons"] + ["board state unreadable or malformed (recovery will run on open)"],
            }
            counts = {"total": 0, "passed": 0, "open": 0, "awaiting_owner": 0}
            agent_counts = {"total": 0, "delivery": 0, "reviewer": 0, "cto": 0}
            running = False
            latest_progress = "No work has been started yet."
            latest_task = ""
            last_board_activity = ""
            resume_available = False
            paused = False
            project_now = story.project_now({}, "")
    waiting = _waiting_sessions(entry)
    return {
        "health": health,
        "waiting_sessions": waiting,
        "limit_notices": _limit_notices(entry),
        "task_counts": counts,
        "agent_counts": agent_counts,
        "running": running,
        "paused": paused,
        "board_pause_status": board_pause_status,
        "control_plane_hold": control_plane_hold,
        "control_plane_hold_task": control_plane_hold_task,
        "resume_available": resume_available,
        "latest_task": latest_task,
        "latest_progress": latest_progress,
        "last_board_activity": last_board_activity,
        "project_now": project_now,
    }


NOT_OPEN_NOW = "Not open. Open or resume it to see its progress."


def closed_status(entry: dict[str, Any]) -> dict[str, Any]:
    """What a project that is not open shows: registry basics only. Its board is never read here (owner 2026-10-28: one project loaded at a time)."""
    return {
        "health": registry.entry_health(entry),
        "waiting_sessions": [], "limit_notices": [],
        "task_counts": {"total": 0, "passed": 0, "open": 0, "awaiting_owner": 0},
        "agent_counts": {"total": 0, "delivery": 0, "reviewer": 0, "cto": 0},
        "running": False, "paused": False, "board_pause_status": "",
        "control_plane_hold": "", "control_plane_hold_task": "",
        "resume_available": False, "latest_task": "", "latest_progress": NOT_OPEN_NOW,
        "last_board_activity": "",
        "project_now": {**story.project_now({}, ""), "state": "closed", "now": NOT_OPEN_NOW, "next": "", "tell_builder": False},
        "board_loaded": False,
    }


def _one_lifecycle_step(method):
    """Run a project lifecycle step while holding the manager's lifecycle lock."""
    @functools.wraps(method)
    def serialized(self, *args, **kwargs):
        """Run the wrapped lifecycle method under the lifecycle lock, after
        the re-entrancy and cancellation checks above decide it may proceed.

        Args:
            self: the ProjectManager instance the wrapped method runs on.
            args: positional arguments forwarded to the wrapped method.
            kwargs: keyword arguments forwarded to the wrapped method.

        Return: whatever the wrapped method returns.
        """
        starting = self.__dict__.get("worker_starting", "")
        if starting and self.__dict__.get("_starting_thread") != threading.get_ident():
            # Another thread's start is in flight (re-entrant calls from the same start,
            # e.g. Open of a paused project resuming it, pass straight through).
            target = args[0] if args else kwargs.get("project_id", "")
            if method.__name__ in {"open_project", "resume_project"} and target == starting:
                raise ValueError("this project is already starting; wait for it to finish")
            # Close, Pause or opening another project must not wait behind a slow start.
            if method.__name__ in {"close_project", "pause_project"} or (
                    method.__name__ in {"open_project", "resume_project"} and target != starting):
                self.__dict__.setdefault("_start_cancel", threading.Event()).set()
        with self.__dict__.setdefault("_lifecycle", threading.RLock()):
            return method(self, *args, **kwargs)
    return serialized


class ProjectManager:
    """Registry-backed state machine behind the HTTP surface (unit-testable)."""

    def __init__(self, home: Path, board_port: int = BOARD_PORT,
                 manager_url: str = "",
                 public_board_url: str = "",
                 worker_start_timeout: float = WORKER_START_TIMEOUT,
                 terminal_launcher: Any = None,
                 runtime: dict[str, Any] | None = None):
        """Build the manager's in-memory state from the registry on disk.

        Args:
            home: the settings/registry home directory this manager serves.
            board_port: the port the per-project board worker binds to.
            manager_url: this manager's own externally reachable URL.
            public_board_url: the public URL prefix the board is proxied
                under, or empty to use the worker's own loopback URL.
            worker_start_timeout: seconds to wait for a started worker to
                become ready before giving up.
            terminal_launcher: optional override used by tests in place of
                the real terminal relaunch call.
            runtime: this process's runtime identity, or None to use the
                process-wide default.

        Return: None; it initializes self in place.
        """
        self.home = Path(home)
        try:
            registered = registry.entries(self.home)
        except (OSError, ValueError, KeyError, TypeError):
            registered = []
        # App start touches no project (owner 2026-10-28: projects load when opened or resumed, one at a time, never at a restart).
        # Only the very first creation of the global settings may look at the projects, to migrate an older per-project copy once.
        roots = [] if global_settings.exists(self.home) else [Path(entry["data_root"]) for entry in registered]
        global_settings.initialize(self.home, roots)
        self.execution_root = Path.cwd().resolve()
        self.installation_root = Path(__file__).resolve().parents[1]
        # Overridable seam: production sends SIGTERM so the KeepAlive service
        # (or the private launcher) relaunches on the new code; tests inject
        # a recorder instead of killing the test process.
        self.request_restart = self._request_restart
        self.board_port = board_port
        self.worker_start_timeout = max(0.05, float(worker_start_timeout))
        self.manager_url = manager_url or f"http://127.0.0.1:{MANAGER_PORT}/"
        self.public_board_url = public_board_url.rstrip("/") + "/" if public_board_url else ""
        self.worker: subprocess.Popen | None = None
        self.worker_project: str = ""
        self.worker_action_token: str = ""
        self.worker_proxy_token: str = ""
        self.worker_failure: dict[str, str] = {}
        self.terminal_launcher = terminal_launcher
        self.runtime = runtime or runtime_identity.PROCESS
        # 2026-09-28: two Resume clicks ran at once; the second released the
        # first's activation and started a second worker, orphaning the first.
        # Opening, resuming, closing and pausing a project are one at a time.
        self._lifecycle = threading.RLock()
        self.worker_starting = ""
        self._starting_thread = None
        self.worker_starting_since = 0.0
        self._start_cancel = threading.Event()
        # Test machine (2026-10-20): one identity per manager process; a new instance never inherits an authorization.
        self.machine_identity = test_machine.manager_identity()
        self.machine_challenges = test_machine.Challenges()
        self._machine_jobs: dict[str, dict[str, Any]] = {}
        self._machine_jobs_guard = threading.Lock()
        self._machine_stop_generation: dict[str, int] = {}   # moved by every stop and release; a Connect compares it (works with no descriptor)
        # A project's test machine is reconciled the first time this manager touches that project (listing it, opening it,
        # resuming it or using its machine), never for every project at start. Fail closed stays: nothing uses a project's machine
        # before this has run for it.
        self._machine_reconciled: set[str] = set()

    def _machine_reconcile_once(self, entry: dict[str, Any]) -> None:
        """Reconcile this project's test machine against this manager, once.

        Args:
            entry: the project's registry entry to reconcile the machine for.

        Return: None; it records entry's id as reconciled and leaves it in
        self._machine_reconciled so later calls for the same entry are a
        no-op.
        """
        if entry["id"] in self._machine_reconciled:
            return
        self._machine_reconciled.add(entry["id"])
        try:
            context = registry.context_for_entry(entry)
            test_machine.reconcile_on_start(context, self.machine_identity)
            # no Connect is running at start: a leftover pending reservation (the app died mid-Connect) is dropped
            test_machine.reconcile_reservation(context, self.home, entry["id"]) if test_machine.descriptor_path(context).exists() else None
        except (OSError, ValueError, KeyError):
            pass

    # -- render ------------------------------------------------------------
    def projects_payload(self) -> dict[str, Any]:
        """Build the project list page's full payload: one row per registered
        project, plus the active project and page metadata.

        Return: a dict with "projects" (a list of per-project status rows),
        "active", "native_folder_picker", and "page_version".
        """
        self._reconcile_worker()
        active = registry.active_project(self.home)
        rows = []
        for entry in registry.entries(self.home):
            row = dict(entry)
            row["active"] = bool(active and active.get("project_id") == entry["id"])
            # Only the open project's board is read; every other card is built from the registry alone.
            row.update({**derive_status(entry), "board_loaded": True} if row["active"] else closed_status(entry))
            # Owner 2026-12-24: the open project's tile turns red when Settings or one of its started agents names an obsolete model.
            row["obsolete_models"] = self._obsolete_models(_started_agent_models(entry)) if row["active"] else []
            row["starting"] = self.worker_starting == entry["id"]
            row["starting_seconds"] = int(time.monotonic() - self.worker_starting_since) if row["starting"] else 0
            row["board_url"] = self._browser_board_url() if row["active"] else ""
            row["test_machine"] = self._machine_summary(entry) if row["active"] else {"state": "unknown"}
            row["worker_error"] = (
                self.worker_failure.get("message", "")
                if self.worker_failure.get("project_id") == entry["id"] else ""
            )
            if row["worker_error"]:
                row["latest_progress"] = row["worker_error"]
                row["resume_available"] = True
                # The Now card says the same thing in the same place: the board stopped, and opening the project starts it again.
                row["project_now"] = {**(row.get("project_now") or story.project_now({}, "")), "state": "attention", "now": f"The project's board stopped: {row['worker_error']}",
                                      "next": "Next: open the project to start its board again.", "exception": None, "needs_you": None}
            row["reopen_restores"] = bool(
                not row["active"] and not row.get("paused") and (
                    row.get("resume_available")
                    or (row.get("agent_counts") or {}).get("total")
                    or (row.get("task_counts") or {}).get("open")))
            rows.append(row)
        rows.sort(key=lambda row: row["name"].casefold())
        rows.sort(key=lambda row: row.get("last_board_activity") or row.get("last_active_at") or "", reverse=True)
        rows.sort(key=lambda row: not row["active"])
        companies = self._role_companies()
        for row in rows:
            if row.get("project_now"):
                row["project_now"] = {**row["project_now"], "companies": companies}
        return {
            "projects": rows, "active": active,
            "native_folder_picker": native_folder_selection_available(),
            "page_version": page_version(),
        }

    def _obsolete_models(self, sessions: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
        """Where Settings (and the given started agents) name a model that is no longer current; unreadable Settings report none."""
        try:
            value = global_settings.load(self.home)
        except (OSError, ValueError, TypeError):
            value = {}
        return control.obsolete_model_uses(
            value.get("agent_settings"), recovery_models=value.get("recovery_models"),
            reviewer_retry_models=value.get("reviewer_retry_models"), app_test_models=value.get("app_test_models"), sessions=sessions or ())

    def _role_companies(self) -> dict[str, str]:
        """Which AI company does each role's work now (Settings, read-only): builder, independent reviewer, CTO."""
        try:
            chosen = global_settings.load(self.home).get("agent_settings") or {}
        except (OSError, ValueError, TypeError):
            chosen = {}
        pick = lambda role: story.company_of((chosen.get(role) or {}).get("provider", ""))   # noqa: E731
        return {"builder": pick("delivery"), "reviewer": pick("reviewer"), "cto": pick("cto")}

    def costs_payload(self) -> dict[str, Any]:
        """The Costs view: what each project and task has cost in agent work, API-equivalent (information only; read from each project's own cost record)."""
        from harness import cost_center
        rows, summaries = [], []
        for entry in registry.entries(self.home):
            try:
                view = cost_center.overview(Path(entry["data_root"]) / "board")
                summaries.append(cost_center.summarize(Path(entry["data_root"]) / "board"))
            except Exception:   # noqa: BLE001 - one unreadable project never hides the others
                view = {"available": False}
            rows.append({"id": entry["id"], "name": entry["name"], **view})
        try:
            tiles = cost_center.rollup(summaries)
        except Exception:   # noqa: BLE001 - the tiles never hide the table
            tiles = {key: {"value": cost_center.NOT_MEASURED, "note": ""} for key in ("week", "average", "split")}
        return {"projects": rows, "tiles": tiles, "prices": cost_center.prices_line()}

    def settings_payload(self) -> dict[str, Any]:
        """Build the Settings page's full payload: the stored settings plus
        every read-only reference table the page needs to render choices.

        Return: a dict of the stored settings merged with roles, providers,
        provider efforts/models/descriptions, provider availability, OpenAI
        status, the chat model, and the plumbing view.
        """
        # Opening Settings is the one read that still repairs and creates the file (`load` is read-only since
        # 2026-10-17 so that no launch or refresh poll can change Settings).
        value = global_settings.initialize(self.home)
        obsolete = control.obsolete_model_uses(
            value.get("agent_settings"), recovery_models=value.get("recovery_models"),
            reviewer_retry_models=value.get("reviewer_retry_models"), app_test_models=value.get("app_test_models"))
        return {
            **value,
            # Shown, never saved: which saved choices name a model that is no longer current (owner 2026-12-24).
            "notices": list(value.get("notices") or []) + [
                f"{use['where'].replace(' (Settings)', '')}: {use['model']} is no longer current. Choose {use['replacement']} instead." for use in obsolete],
            "obsolete_models": obsolete,
            "roles": control.ROLE_SETTINGS,
            "providers": control.PROVIDERS,
            "provider_efforts": control.PROVIDER_EFFORTS,
            "provider_models": control.PROVIDER_MODELS,
            "recovery_defaults": control.STRONGEST_MODELS,
            "app_test_defaults": global_settings.APP_TEST_MODEL_DEFAULTS,
            "role_color_choices": control.ROLE_COLOR_CHOICES,
            "role_color_defaults": control.DEFAULT_ROLE_COLORS,
            "provider_model_descriptions": control.PROVIDER_MODEL_DESCRIPTIONS,
            "provider_availability": {name: cli_capabilities.provider_availability(self.home, name) for name in control.PROVIDERS},
            "openai": global_settings.openai_status(self.home),
            "warning_email": global_settings.warning_email_status(self.home),
            "chat_model": global_settings.chat_settings(self.home)["model"],
            "plumbing_view": self._plumbing_view(value),
        }

    def _plumbing_view(self, value: dict[str, Any]) -> dict[str, Any]:
        """The limits and stage switches the Settings page shows read-only (nothing here is written)."""
        plumbing = value.get("plumbing") or {}
        stages = global_settings.plumbing_status(self.home, settings=value)
        return {
            "file": str(global_settings._path(self.home)),
            "limits": [{"name": name, "value": plumbing.get(name, default), "default": default, "low": low, "high": high}
                       for name, (default, low, high) in global_settings.PLUMBING_LIMITS.items()],
            "stages": [{"name": name, "label": name.replace("_", " ").replace("stage", "stage ", 1).replace("  ", " "),
                        "enabled": bool(item.get("enabled")), "reason": "" if item.get("enabled") else str(item.get("reason") or "")}
                       for name, item in stages.items()],
        }

    # -- OpenAI API key ----------------------------------------------------
    def _verify_openai_api_key(self, key: str, *, store: bool) -> dict[str, Any]:
        """Check a key against OpenAI, then store it only if OpenAI accepts it.

        A failed check is recorded only when it describes the key that is
        actually in force.  Typing a bad key into the form must not retract a
        working key's verified state and silently disable chat.
        """
        setting = global_settings.chat_settings(self.home)
        fingerprint = global_settings.openai_key_fingerprint(key)
        tested_at = datetime.now(timezone.utc).isoformat()
        try:
            in_force = global_settings.openai_api_key(self.home)
        except ValueError:
            in_force = ""
        try:
            result = project_chat.verify_api_key(
                key, model=setting["model"], effort=setting["effort"],
            )
        except project_chat.ChatError as error:
            if not in_force or global_settings.openai_key_fingerprint(in_force) == fingerprint:
                global_settings.record_openai_connectivity(self.home, {
                    "ok": False, "key_fingerprint": fingerprint, "model": setting["model"],
                    "tested_at": tested_at, "message": str(error),
                })
            raise ValueError(str(error)) from error
        if store:
            global_settings.store_openai_api_key(self.home, key)
        global_settings.record_openai_connectivity(self.home, {
            "ok": True, "key_fingerprint": fingerprint, "model": setting["model"],
            "tested_at": tested_at, "message": result["message"],
        })
        return self.settings_payload()

    def save_openai_api_key(self, key: str) -> dict[str, Any]:
        """Validate, verify against OpenAI, and store a new chat API key.

        Args:
            key: the raw OpenAI API key text typed into Settings.

        Return: the refreshed settings payload with the new connectivity
        result; raises ValueError if the key is malformed or OpenAI rejects
        it.
        """
        return self._verify_openai_api_key(
            global_settings.validate_openai_api_key(key), store=True,
        )

    def test_openai_api_key(self) -> dict[str, Any]:
        """Re-verify the OpenAI API key already stored, without changing it.

        Return: the refreshed settings payload with the connectivity test's
        result; raises ValueError if no key is stored or OpenAI rejects it.
        """
        return self._verify_openai_api_key(
            global_settings.openai_api_key(self.home), store=False,
        )

    def remove_openai_api_key(self) -> dict[str, Any]:
        """Delete the stored OpenAI API key and disable the chat surface.

        Return: the refreshed settings payload, now with no OpenAI key.
        """
        global_settings.remove_openai_api_key(self.home)
        return self.settings_payload()

    # -- Warning email -----------------------------------------------------
    def save_warning_email(self, value: dict[str, Any]) -> dict[str, Any]:
        """Save the Settings page's warning-email card.

        Args:
            value: the posted fields: to, host, port, user, and password ("" keeps the saved password).

        Return: the refreshed settings payload (it says whether a password is saved, never what it is); raises
        ValueError with a plain sentence if a field is refused.
        """
        global_settings.save_warning_email(
            self.home, {name: value.get(name) for name in ("to", "host", "port", "user")}, str(value.get("password") or ""),
        )
        return self.settings_payload()

    def test_warning_email(self) -> dict[str, Any]:
        """Send a test email with the saved settings. Return: {"sent": bool, "error": plain sentence}; nothing is changed."""
        return warning_email.send_test(self.home)

    # -- lifecycle ---------------------------------------------------------
    def worker_argv(self, entry: dict[str, Any], ready_token: str = "") -> list[str]:
        """The exact, cwd-independent argv for the separately bound board worker."""
        context = registry.context_for_entry(entry)
        worker = Path(__file__).resolve().parent / "project_worker.py"
        arguments = [sys.executable, str(worker), *context_cli_arguments(context),
                     "--port", str(self.board_port),
                     "--project-name", entry["name"],
                     "--project-description", entry.get("description", ""),
                     "--manager-url", self.manager_url,
                     "--project-id", entry["id"],
                     "--settings-home", str(self.home.resolve())]
        if self.public_board_url:
            arguments.extend(["--browser-prefix", PROJECT_ROUTE.rstrip("/")])
        if ready_token:
            arguments.extend(["--ready-token", ready_token])
        return arguments

    def _worker_progress(self):
        """(cpu time, memory) of the starting worker, or None when it cannot be sampled.

        A sampling failure is never read as the worker having exited (only
        Popen.poll() says that); it just records no progress this time.
        """
        pid = getattr(self.worker, "pid", None)
        if not isinstance(pid, int):
            return None
        try:
            done = subprocess.run(["ps", "-o", "time=,rss=", "-p", str(pid)],
                                  capture_output=True, text=True, timeout=3)
            fields = done.stdout.split()
        except Exception:
            return None
        return tuple(fields[:2]) if len(fields) >= 2 else None

    def _worker_board_url(self) -> str:
        """The private, manager-process-local URL the board worker listens on.

        Return: the loopback URL for self.board_port.
        """
        return f"http://127.0.0.1:{self.board_port}/"

    def _browser_board_url(self) -> str:
        """The URL a browser should use to reach the board.

        Return: self.public_board_url if one is configured, else the
        private worker URL from _worker_board_url.
        """
        return self.public_board_url or self._worker_board_url()

    def _stop_worker(self) -> None:
        """Terminate the board worker process, if one is running, and clear
        every piece of state tied to it (project id and proxy tokens).

        Return: None.
        """
        worker = self.worker
        if worker and worker.poll() is None:
            worker.terminate()
            try:
                worker.wait(timeout=WORKER_STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                worker.kill()
        self.worker, self.worker_project = None, ""
        self.worker_action_token, self.worker_proxy_token = "", ""

    def _worker_request(self, path: str, *, data: bytes | None = None,
                        method: str = "GET") -> Request:
        """Build an authenticated urllib Request aimed at the board worker.

        Args:
            path: the worker-local URL path to request.
            data: the request body, or None for a bodyless request.
            method: the HTTP method to use.

        Return: a Request carrying the proxy-auth header and, if data is
        given, a JSON content-type header.
        """
        headers = {PROXY_HEADER: self.worker_proxy_token}
        if data is not None:
            headers["Content-Type"] = "application/json"
        return Request(
            self._worker_board_url().rstrip("/") + path,
            data=data, headers=headers, method=method,
        )

    def _reconcile_worker(self) -> None:
        """Turn an unexpected worker exit into truthful, recoverable UI state."""
        if not self.worker or self.worker.poll() is None:
            return
        project_id = self.worker_project
        status = self.worker.poll()
        self.worker, self.worker_project = None, ""
        self.worker_action_token, self.worker_proxy_token = "", ""
        if project_id:
            active = registry.active_project(self.home)
            if active and active.get("project_id") == project_id:
                registry.deactivate(self.home, project_id)
            self.worker_failure = {
                "project_id": project_id,
                "message": (
                    f"Project board stopped unexpectedly (status {status}). "
                    "Resume the project to restore its saved work."
                ),
            }

    def _wait_for_worker(self, ready_token: str, expected_project_ref: str) -> None:
        """Return only after this exact child serves its readiness nonce."""
        # Existing unit fixtures use port 0 as an explicit no-network sentinel;
        # production defaults and CLI launches always use a concrete port.
        if self.board_port == 0:
            return
        deadline = time.monotonic() + self.worker_start_timeout
        last_error = "connection refused"
        last_progress = self._worker_progress()
        next_sample = time.monotonic() + PROGRESS_SAMPLE_SECONDS
        while time.monotonic() < deadline:
            if self._start_cancel.is_set():
                raise ValueError("opening was cancelled because the project was closed or paused, or another project was opened")
            if not self.worker or self.worker.poll() is not None:
                status = None if not self.worker else self.worker.poll()
                raise ValueError(
                    f"project board worker exited before serving on port "
                    f"{self.board_port} (status {status})"
                )
            if time.monotonic() >= next_sample:
                next_sample = time.monotonic() + PROGRESS_SAMPLE_SECONDS
                progress = self._worker_progress()
                if progress is not None and progress != last_progress:
                    # The worker is visibly working (CPU time or memory moved):
                    # a big board loading is not a stall.
                    last_progress = progress
                    deadline = time.monotonic() + self.worker_start_timeout
            try:
                # Short probes inside the loop (it retries, and must notice a worker that
                # exited while another service holds the port); the single probes of an
                # already-running board use the generous READY_PROBE_TIMEOUT.
                with urlopen(self._worker_request("/api/ready"), timeout=min(READY_PROBE_TIMEOUT, 1.0)) as response:
                    payload = json.loads(response.read())
                if payload.get("ready") is not True or payload.get("ready_token") != ready_token:
                    last_error = "another service answered the readiness check"
                    time.sleep(0.05)
                    continue
                if payload.get("project_ref") != expected_project_ref:
                    last_error = "the worker answered for a different project"
                    time.sleep(0.05)
                    continue
                if not runtime_identity.matches(self.runtime, payload.get("runtime") or {}):
                    last_error = "the worker loaded a different Harness runtime"
                    time.sleep(0.05)
                    continue
                if (payload.get("surface") or {}).get("project_chat") is not True:
                    last_error = "the worker did not load the project chat surface"
                    time.sleep(0.05)
                    continue
                watchdog = payload.get("watchdog") or {}
                if (
                    watchdog.get("active") is not True
                    or watchdog.get("interval_seconds") != board.WATCHDOG_INTERVAL_SECONDS
                    or watchdog.get("cto_poll_deadline_seconds") != board.CTO_MONITOR_INTERVAL_SECONDS
                ):
                    last_error = "the worker did not start the bounded CTO watchdog"
                    time.sleep(0.05)
                    continue
                return
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
                # Nothing listening yet (refused / no answer) is "still starting";
                # classified by type, not by the platform's message text.
                reason = getattr(error, "reason", error)
                if isinstance(reason, (ConnectionRefusedError, TimeoutError)):
                    last_error = "connection refused"
                else:
                    last_error = str(error) or type(error).__name__
            time.sleep(0.05)
        if last_error == "connection refused":
            raise ValueError(
                f"the project board made no progress for {self.worker_start_timeout:g} seconds "
                "(the computer may be busy, or the board is stuck); it was stopped, press Open again"
            )
        raise ValueError(
            f"project board worker did not begin serving on port {self.board_port}: "
            f"{last_error}"
        )

    def _launch_resumed_terminal(self, context, session: dict[str, Any]) -> None:
        """Relaunch one preserved terminal session on resume, via the test
        launcher if one is injected, else by asking the board worker.

        Args:
            context: the project context the session belongs to.
            session: the session record to relaunch, with its id.

        Return: None; raises ValueError if the worker refuses the relaunch.
        """
        if self.terminal_launcher is not None:
            self.terminal_launcher(context, session)
            return
        request = self._worker_request(
            f"/api/sessions/{session['id']}/resume-launch", data=b"{}", method="POST",
        )
        with urlopen(request, timeout=max(RESUME_LAUNCH_TIMEOUT, 5, control.claude_launch_budget_seconds())) as response:  # the worker checks the Claude sign-in first
            value = json.loads(response.read())
        if value.get("status") != "launch_requested":
            raise ValueError("project worker did not accept the resume launch")

    def _existing_worker_result(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        """Check whether a board worker already running is this project's own,
        ready worker, so an open or resume can reuse it instead of starting
        a new one.

        Args:
            entry: the registry entry of the project being opened or resumed.

        Return: a dict with "board_url" and "worker_pid" if a matching,
        ready worker is already running; None if no worker is usable;
        raises ValueError if a worker is running but answers for something
        else or fails its readiness check.
        """
        self._reconcile_worker()
        if not self.worker or self.worker_project != entry["id"] or self.worker.poll() is not None:
            return None
        if self.board_port != 0:
            try:
                with urlopen(self._worker_request("/api/ready"), timeout=READY_PROBE_TIMEOUT) as response:
                    value = json.loads(response.read())
                if (
                    value.get("ready") is not True
                    or value.get("project_name") != entry["name"]
                    or value.get("project_ref") != board_surface.project_id(registry.context_for_entry(entry))
                    or not runtime_identity.matches(self.runtime, value.get("runtime") or {})
                    or (value.get("surface") or {}).get("project_chat") is not True
                    or (value.get("watchdog") or {}).get("active") is not True
                    or (value.get("watchdog") or {}).get("interval_seconds") != board.WATCHDOG_INTERVAL_SECONDS
                    or (value.get("watchdog") or {}).get("cto_poll_deadline_seconds") != board.CTO_MONITOR_INTERVAL_SECONDS
                ):
                    raise ValueError("a different service answered the board readiness check")
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
                raise ValueError(f"resumed project board is not serving: {error}") from error
        return {
            "board_url": self._browser_board_url(),
            "worker_pid": self.worker.pid,
        }

    @_one_lifecycle_step
    def open_project(self, project_id: str, _from_resume: bool = False) -> dict[str, Any]:
        """Open one project, tracking it as the one currently starting so a
        concurrent lifecycle call can see and react to the in-flight start.

        Args:
            project_id: the id of the project to open.
            _from_resume: True when this open is itself part of a resume, so
                the outer bookkeeping below is only done once per start.

        Return: the dict _open_project returns for the opened project.
        """
        outer = not self.worker_starting
        if outer:
            self.worker_starting, self.worker_starting_since = project_id, time.monotonic()
            self._starting_thread = threading.get_ident()
            self._start_cancel.clear()
        try:
            return self._open_project(project_id, _from_resume)
        finally:
            if outer:
                self.worker_starting, self._starting_thread = "", None

    def _open_project(self, project_id: str, _from_resume: bool = False) -> dict[str, Any]:
        """Switch the active project to project_id and start its board
        worker: close any other active project, apply provider access files,
        and launch and wait for the new worker to become ready.

        Args:
            project_id: the id of the project to open.
            _from_resume: True when called from resume_project, in which
                case a paused board is not itself resumed again here.

        Return: a dict with "provider_access", "activated", "board_url",
        "worker_pid", "memory", and "runtime"; raises ValueError if the
        project's folder is missing or its worker fails to start.
        """
        self._reconcile_worker()
        entry = registry._find(registry.load(self.home), project_id)
        # The owner's rule: any registered project opens at any time. Health
        # problems are repaired by the open itself (board recovery runs on
        # read, a broken memory index is rebuilt from the board); only a
        # genuinely deleted or moved folder can stop an open.
        if not Path(entry["code_root"]).is_dir():
            raise ValueError(
                f"the project folder no longer exists at {entry['code_root']}; "
                "use Repair to point at its new location, or Remove the project"
            )
        if not _from_resume:
            probe_context = registry.context_for_entry(entry)
            if board.pause_state(probe_context).get("status") in {"paused", "resuming"}:
                # Open means "give me a usable project". Complete the paused
                # board's reconciliation; no terminal is spawned by this.
                return self.resume_project(project_id)
        # Opening a different project IS the owner asking to switch. Boards
        # are durable and certified executions resume, so the previous project
        # is drained and released automatically - no separate Pause/Close
        # ceremony. The one refusal left is a certified check mid-execution.
        active = registry.active_project(self.home)
        if active and active.get("project_id") not in {"", project_id}:
            # Switching is unconditional: certified executions survive
            # interruption and resume, so even a mid-check switch only costs
            # the interrupted remainder, never certified work.
            self.close_project(active["project_id"])
        context = registry.context_for_entry(entry)
        self._machine_reconcile_once(entry)
        # This project, and only this one, gets its memory index and the shared legacy cleanup now (not at app start).
        global_settings.initialize(self.home, [Path(entry["data_root"])])
        # Opening always materializes the external control document used by
        # session lifecycle recovery, but provider/model/effort stay solely in
        # manager-home settings.json.
        control.initialize(context)
        pause = board.pause_state(context)
        if pause.get("status") in {"paused", "resuming"}:
            resumed_memory = {"status": "paused_read_only", "pause_id": pause.get("pause_id", "")}
        else:
            project_memory.initialize(context, project_name=entry["name"], description=entry.get("description", ""))
            try:
                resumed_memory = project_memory.resume_context(context, board_state=board.snapshot(context))
            except (ValueError, OSError):
                # A broken memory index never blocks an open: memory is
                # derived state and the board is the authority - rebuild it.
                resumed_memory = project_memory.reconcile_from_board(context, board.snapshot(context))
        record = registry.activate(self.home, project_id)
        Path(entry["data_root"]).mkdir(parents=True, exist_ok=True)
        Path(entry["workspace_root"]).mkdir(parents=True, exist_ok=True)
        # Provider access is automatic, per the owner's directive: every open
        # (re)applies this project's Claude permissions file and Codex trust
        # entry. Both writes are idempotent and project-scoped; a failure is
        # surfaced but never blocks the open - agents would surface it again
        # at launch anyway.
        provider_access: dict[str, Any] = {}
        access_settings = workspace_settings.load(context)
        for provider in ("claude", "codex"):
            try:
                provider_access[provider] = workspace_settings.apply_provider_files(
                    access_settings, provider,
                )
            except (OSError, ValueError) as error:
                provider_access[provider] = {"error": str(error)[:300]}
                print(
                    f"HARNESS PROVIDER ACCESS | {provider} apply failed for "
                    f"{entry['name']}: {str(error)[:200]}", flush=True,
                )
        if self.worker is not None and self.worker.poll() is None:
            # Never overwrite the handle of a worker that still runs: it would
            # be orphaned on the board port and every later start would fail
            # with "Address already in use" (2026-09-28).
            self._stop_worker()
        ready_token = uuid.uuid4().hex
        try:
            self.worker_action_token = ready_token
            self.worker_proxy_token = secrets.token_urlsafe(32)
            from harness import claude_auth
            environment = claude_auth.manager_environment({**os.environ, PROXY_TOKEN_ENV: self.worker_proxy_token})
            self.worker = subprocess.Popen(
                self.worker_argv(entry, ready_token), env=environment,
            )
            self.worker_project = project_id
            self._wait_for_worker(ready_token, board_surface.project_id(context))
        except Exception as error:
            self._stop_worker()
            registry.deactivate(self.home, project_id)
            self.worker_failure = {
                "project_id": project_id,
                "message": (
                    f"Project board could not start: {str(error)[:300]}. "
                    "Open the project again once that is corrected."
                ),
            }
            raise
        self.worker_failure = {}
        return {
            "provider_access": provider_access,
            "activated": record,
            "board_url": self._browser_board_url(),
            "worker_pid": self.worker.pid,
            "memory": resumed_memory,
            "runtime": runtime_identity.public(self.runtime),
        }

    def _request_restart(self) -> None:
        """Schedule this process to receive SIGTERM shortly, so the update
        apply call can return its response before the restart tears the
        process down.

        Return: None.
        """
        import threading

        def stop() -> None:
            """Send this process SIGTERM, asking it to shut down gracefully.

            Return: None.
            """
            os.kill(os.getpid(), signal.SIGTERM)

        threading.Timer(0.7, stop).start()

    def _open_project_blocks_update(self) -> bool:
        """True only for a live, UNPAUSED project - pause is the app's own
        safe parking, so a paused project must not block the update the app
        told the user pausing enables (review finding r1)."""
        if not self.worker or self.worker.poll() is not None:
            return False
        entry = None
        try:
            entry = registry._find(registry.load(self.home), self.worker_project)
        except (OSError, ValueError, KeyError):
            return True
        try:
            context = registry.context_for_entry(entry)
            return board.pause_state(context).get("status") not in {"paused", "resuming"}
        except (OSError, ValueError, KeyError):
            return True

    def apply_update(self, expected_version: str = "", expected_commit: str = "") -> dict[str, Any]:
        """Install the exact release the owner was shown, then schedule a
        restart so the new code takes effect.

        Args:
            expected_version: the version string the owner confirmed.
            expected_commit: the commit the owner confirmed, checked against
                what is actually installed.

        Return: the result of update_check.apply_update; raises ValueError
        if an update is already in progress or a project is still open.
        """
        if getattr(self, "_update_in_progress", False):
            raise ValueError("An update is already being applied; the app is restarting.")
        if self._open_project_blocks_update():
            raise ValueError(
                "A project is open. Close or pause it first - the app never "
                "restarts under running work."
            )
        self._update_in_progress = True
        try:
            result = update_check.apply_update(self.installation_root, expected_version, expected_commit)
        except Exception:
            self._update_in_progress = False
            raise
        self.request_restart()
        return result

    def readiness_payload(self) -> dict[str, Any]:
        """Report the code loaded by this process and its exact active worker."""
        self._reconcile_worker()
        value: dict[str, Any] = {
            "ready": True,
            "runtime": runtime_identity.public(self.runtime),
            "worker": None,
            "board_url": self._browser_board_url(),
        }
        if self.worker and self.worker.poll() is None:
            try:
                with urlopen(self._worker_request("/api/ready"), timeout=READY_PROBE_TIMEOUT) as response:
                    worker = json.loads(response.read())
                value["worker"] = worker
                value["ready"] = bool(
                    worker.get("ready") is True
                    and runtime_identity.matches(self.runtime, worker.get("runtime") or {})
                    and (worker.get("surface") or {}).get("project_chat") is True
                )
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                value["ready"] = False
        elif registry.active_project(self.home):
            value["ready"] = False
        return value

    @_one_lifecycle_step
    def close_project(self, project_id: str) -> dict[str, Any]:
        """Stop this project's test machine authorization and board worker,
        and release it from the registry's active slot.

        Args:
            project_id: the id of the project to close.

        Return: a dict {"closed": project_id}.
        """
        self._machine_stop(project_id, "project_stopped")
        if self.worker_project == project_id:
            self._stop_worker()
        registry.deactivate(self.home, project_id)
        return {"closed": project_id}

    def delete_project(self, project_id: str) -> dict[str, Any]:
        """Take a project off the list (owner, 2026-10-28: Delete is list-only). An open project is closed the usual way first.
        Nothing here deletes a file or a folder: the code folder and the work area are left exactly as they are."""
        registry._find(registry.load(self.home), project_id)  # a wrong id changes nothing, open project included
        active = registry.active_project(self.home)
        if self.worker_project == project_id or (active and str(active.get("project_id") or "") == project_id):
            self.close_project(project_id)
        return registry.remove(self.home, project_id)

    def shutdown(self) -> None:
        """Stop the private worker and release this manager's activation.

        A PAUSED open project stays open across the restart (owner, 2026-09-28:
        an app update must not close it): its activation is kept for the next
        manager instead of released. Anything else is released as before.
        """
        project_id = self.worker_project
        if not project_id:
            active = registry.active_project(self.home)
            if active and int(active.get("pid", 0)) == os.getpid():
                project_id = str(active.get("project_id") or "")
        keep = bool(project_id) and self._paused(project_id)
        self._stop_worker()
        try:
            for entry in registry.entries(self.home):
                self._machine_stop(entry["id"], "manager_restarted")
        except (OSError, ValueError, KeyError):
            pass
        if project_id:
            if not (keep and registry.hold_for_restart(self.home, project_id)):
                registry.deactivate(self.home, project_id)

    def keep_held_project_open(self) -> dict[str, Any] | None:
        """On start, take over a paused project the previous manager kept open."""
        return registry.adopt_held(self.home)

    def _paused(self, project_id: str) -> bool:
        """Whether a project's board is currently paused.

        Args:
            project_id: the id of the project to check.

        Return: True if the project's board pause status is "paused"; False
        otherwise, including when the project cannot be read.
        """
        try:
            entry = registry._find(registry.load(self.home), project_id)
            return board.pause_state(registry.context_for_entry(entry)).get("status") == "paused"
        except (OSError, ValueError, KeyError):
            return False

    # -- test machine ------------------------------------------------------------
    def _machine_context(self, project_id: str):
        """Load a project's context, reconciling its test machine first.

        Args:
            project_id: the id of the project to load.

        Return: the project's context, ready for test-machine operations.
        """
        entry = registry._find(registry.load(self.home), project_id)
        self._machine_reconcile_once(entry)
        return registry.context_for_entry(entry)

    def _machine_summary(self, entry: dict[str, Any]) -> dict[str, Any]:
        """The test machine's current public status for one project, with a
        heartbeat and any pending handoff or recovery refresh applied.

        Args:
            entry: the project's registry entry.

        Return: the machine's public status dict, with "reserved", "busy",
        and "busy_seconds" added; {"state": "unknown"} if it cannot be read.
        """
        self._machine_reconcile_once(entry)
        try:
            context = registry.context_for_entry(entry)
            status = test_machine.public_status(context)
            if status.get("usable"):
                test_machine.heartbeat(context, self.machine_identity)
            if status.get("usable"):
                self._machine_handoff_if_pending(entry["id"], context)
            if status.get("recovering"):
                from harness import test_machine_followup
                status["recovering"] = test_machine_followup.refresh_recovering(context)
        except (OSError, ValueError, KeyError):
            return {"state": "unknown"}
        try:
            status["reserved"] = test_machine.reserved_for(self.home, entry["id"])
        except OSError:
            status["reserved"] = False
        job = self._machine_jobs.get(entry["id"])
        status["busy"] = bool(job and job.get("running"))
        status["busy_seconds"] = int(time.monotonic() - job["since"]) if status["busy"] else 0
        return status

    def machine_status(self, project_id: str) -> dict[str, Any]:
        """Look up and summarize one project's test machine status.

        Args:
            project_id: the id of the project to look up.

        Return: the dict from _machine_summary for that project's entry.
        """
        return self._machine_summary(registry._find(registry.load(self.home), project_id))

    def machine_scan(self, project_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Step 1 of Connect: read the machine's identity and show it. No password is involved."""
        context = self._machine_context(project_id)
        address, user, port = test_machine.validate_target(body.get("address"), body.get("user"), body.get("port", 22))
        found = test_machine.scan_host_key(address, port)
        current = test_machine.read(context) if test_machine.descriptor_path(context).exists() else None
        pinned = ((current or {}).get("host_key") or {}) if (current or {}).get("connected") and (current or {}).get("address") == address and int((current or {}).get("port", 22)) == port else {}
        changed = bool(pinned.get("fingerprint")) and pinned.get("fingerprint") != found["fingerprint"]
        challenge = self.machine_challenges.issue(project_id, address, user, port, found, changed, not pinned.get("fingerprint"))
        from harness import machine_notices
        return {
            "same_computer": machine_notices.same_computer_warning(self.home, project_id, address, port, found["fingerprint"]),
            "test_running": machine_notices.running_test_notice(context) if (current or {}).get("connected") else "",
            "challenge": challenge["id"], "address": address, "user": user, "port": port,
            "fingerprint": found["fingerprint"], "key_type": found["type"], "changed": changed,
            "first_use": challenge["first_use"],
            "note": ("This machine's identity is different from the one saved. If you rebuilt or restored the VM, confirm it; if not, stop."
                     if changed else "First connection to this machine: the identity shown here is saved and checked on every later connection."),
        }

    def machine_connect(self, project_id: str, body: dict[str, Any], *, loopback: bool) -> dict[str, Any]:
        """Step 2 of Connect: use the owner's password to authenticate to the
        test machine, pinning or confirming its host key as scanned.

        Args:
            project_id: the id of the project whose machine is connecting.
            body: the request body, carrying the password, the scan
                challenge id, and confirmation flags.
            loopback: True only when the request came from this computer;
                the password is refused otherwise.

        Return: the machine's refreshed status summary, with "seconds"
        added; raises test_machine.MachineError on any refusal or failure.
        """
        if not loopback:
            raise test_machine.MachineError(
                "The password is only accepted on the computer that runs Mission Control. Open Mission Control there "
                "(or through an ssh tunnel to 127.0.0.1) and press Connect again.", "not_loopback")
        password = body.get("password")
        if not isinstance(password, str) or not password or len(password) > 512 or "\n" in password or "\r" in password:
            raise test_machine.MachineError("Enter the machine account's password.", "invalid")
        context = self._machine_context(project_id)
        generation = self._machine_stop_generation.get(project_id, 0)   # before the challenge is consumed: a stop after this cancels the Connect
        challenge = self.machine_challenges.consume(str(body.get("challenge", "")), project_id)
        from harness import machine_notices
        if not body.get("confirm_running") and (test_machine.read(context) or {}).get("connected"):
            running = machine_notices.running_test_notice(context)   # a test that started after the scan: the owner has not seen the warning yet
            if running:
                raise test_machine.MachineError(running.replace("Press Confirm only", "Press Connect again and Confirm only"), "test_running")
        with self._machine_jobs_guard:
            job = self._machine_jobs.setdefault(project_id, {"running": False})
            if job.get("running"):
                raise test_machine.MachineError("A Connect is already running for this project.", "busy")
            if self._machine_stop_generation.get(project_id, 0) != generation:
                raise test_machine.MachineError("Connect was stopped (the project was paused, closed or restarted). Nothing was kept.", "cancelled")
            job.update({"running": True, "since": time.monotonic(), "cancel": threading.Event()})
        started = time.monotonic()
        try:
            connector = test_machine.Connector(context, self.home, project_id, self.machine_identity, cancel=job["cancel"])
            try:
                connector.run(challenge, password, bool(body.get("confirm_changed")))
            except test_machine.MachineError as error:
                if error.code == "key_refused":
                    # the password worked but the key did not: this project's machine record can no longer be trusted
                    # (a mistyped password proves nothing about the key, so it changes nothing)
                    test_machine.mark_reauth(context, "key_failed")
                raise
            self._machine_after_connect(project_id, context)
        finally:
            password = ""
            job["running"] = False
            self._machine_jobs.pop(project_id, None) if self._machine_jobs.get(project_id) is job else None
        status = self._machine_summary(registry._find(registry.load(self.home), project_id))
        status["seconds"] = int(time.monotonic() - started)
        return status

    def machine_check(self, project_id: str) -> dict[str, Any]:
        """Run the test machine's diagnostic self-check for one project.

        Args:
            project_id: the id of the project whose machine is checked.

        Return: the diagnostic result from test_machine.diagnose.
        """
        return test_machine.diagnose(self._machine_context(project_id))

    def machine_finish_setup(self, project_id: str) -> dict[str, Any]:
        """Mark a tool setup that an agent left unfinished as finished, on the owner's word.

        Args:
            project_id: the id of the project whose machine setup is closed.

        Return: the machine's public status after the change. Raises MachineError
        when the machine is not connected or no setup is open.
        """
        test_machine.baseline_done(self._machine_context(project_id), "owner", MACHINE_SETUP_FINISHED_NOTE)
        return self.machine_status(project_id)

    def machine_release(self, project_id: str) -> dict[str, Any]:
        """Release a project's test machine reservation, cancelling any
        Connect still running and voiding its open scan challenge.

        Args:
            project_id: the id of the project whose machine is released.

        Return: the result of test_machine.release for that project.
        """
        context = self._machine_context(project_id)
        with self._machine_jobs_guard:
            self._machine_stop_generation[project_id] = self._machine_stop_generation.get(project_id, 0) + 1
        job = self._machine_jobs.get(project_id)
        if job and job.get("cancel") is not None:
            job["cancel"].set()   # a running Connect is stopped, not allowed to publish after the release
        self.machine_challenges.void(project_id)
        return test_machine.release(context, self.home, project_id)

    def _machine_stop(self, project_id: str, cause: str = "project_stopped", *, resume: bool = False) -> str:
        """A project stop (pause, close, resume, shutdown) voids any open Connect and requires the password again. A RESUME keeps the
        authorization of a Connect the owner made after the last stop (during the pause); it still cancels a Connect that is running.
        Returns "kept", "required" or "none"."""
        with self._machine_jobs_guard:
            self._machine_stop_generation[project_id] = self._machine_stop_generation.get(project_id, 0) + 1
        job = self._machine_jobs.get(project_id)
        if job and job.get("cancel") is not None:
            job["cancel"].set()
        self.machine_challenges.void(project_id)
        try:
            context = self._machine_context(project_id)
            if resume:
                return test_machine.mark_resume(context)
            test_machine.mark_reauth(context, cause)
            return "required"
        except (OSError, ValueError, KeyError):
            return "none"

    def _machine_handoff_if_pending(self, project_id: str, context) -> None:
        """Retry an owed announcement (after a Connect or a kept Resume) until it completes for the authorization that stands."""
        from harness import test_machine_followup
        try:
            if test_machine_followup.handoff_pending(context):
                self._machine_after_connect(project_id, context)
        except (OSError, ValueError, KeyError):
            pass

    def _machine_after_connect(self, project_id: str, context) -> bool:
        """Tell every running agent the current rule and connection, and hand stale work back to its owner (X1, S8)."""
        from harness import test_machine_followup
        try:
            return bool(test_machine_followup.after_connect(context)["completed"])
        except (OSError, ValueError, KeyError, RuntimeError):
            return False   # `handoff_pending` stays set: the status refresh and the next Resume retry it

    @_one_lifecycle_step
    def pause_project(
        self, project_id: str, *, drain_seconds: float = PAUSE_DRAIN_SECONDS,
        stop_timeout: float = PAUSE_STOP_TIMEOUT,
    ) -> dict[str, Any]:
        """Quiesce, close the board write gate, and stop terminals as paused."""
        entry = registry._find(registry.load(self.home), project_id)
        context = registry.context_for_entry(entry)
        pause = board.begin_project_pause(context, drain_seconds)
        sessions = [
            value for value in control.snapshot(context).get("sessions", [])
            if value.get("status") in control.ACTIVE_STATUSES
        ]
        session_ids = [str(value["id"]) for value in sessions]
        signalled = []
        for session_id in session_ids:
            try:
                control.enqueue_instruction(
                    context, session_id,
                    "[SYSTEM CONTROL — project-pause] Project pause requested. "
                    "Finish the current board write and preserve your saved next action; "
                    "the terminal will stop after the bounded drain window.",
                    source=control.PAUSE_NOTICE_SOURCE,
                )
                signalled.append(session_id)
            except ValueError:
                # A session that exits during signalling is reconciled below;
                # it cannot make the durable board pause fail.
                pass
        deadline = datetime.fromisoformat(pause["drain_deadline"])
        remaining = max(0.0, (deadline - datetime.now(timezone.utc)).total_seconds())
        if remaining:
            time.sleep(remaining)
        paused = board.finish_project_pause(context)
        stopped = control.pause_sessions(context, session_ids, timeout=stop_timeout)
        self._machine_stop(project_id, "project_stopped")
        return {
            "project_id": project_id,
            "pause": paused,
            "signalled_sessions": signalled,
            "sessions": stopped,
        }

    def _wake_after_resume(self, context) -> list[str]:
        """Tell every live session that the board accepts commands again (plan check 2026-10-20).

        A relaunched agent registers while the resume is still finishing and may have had its first poll refused; agents poll once and
        return to the prompt, so without this the first turn would wait for the stall ladder. Every ACTIVE session is told, including a
        survivor a retried Resume re-adopted and one that attached late. A duplicate wake is harmless (it only asks for a poll), so
        none of this needs bookkeeping; a wake lost to a crash is the stall ladder's to recover, as before."""
        woken: list[str] = []
        try:
            sessions = control.snapshot(context).get("sessions", [])
        except (OSError, ValueError):
            return woken
        for session in sessions:
            if session.get("status") not in control.ACTIVE_STATUSES or session.get("read_only") or session.get("superseded_by_session_id"):
                continue
            try:
                control.enqueue_instruction(
                    context, str(session["id"]),
                    "[SYSTEM CONTROL — project-resumed] The project resume has completed and the board accepts commands again. "
                    "Poll the board now and continue your preserved task and next action. USER ACTION: None.",
                    source=control.RESUME_COMPLETE_SOURCE,
                )
                woken.append(str(session["id"]))
            except ValueError:
                continue   # the session ended while the resume finished; nothing to wake
        return woken

    @_one_lifecycle_step
    def resume_project(self, project_id: str) -> dict[str, Any]:
        """Reconcile authoritative state and terminals, then reopen one project."""
        entry = registry._find(registry.load(self.home), project_id)
        context = registry.context_for_entry(entry)
        self._machine_reconcile_once(entry)
        transaction = board.begin_project_resume(context)
        resume_id = str(transaction.get("resume_id") or transaction.get("last_resume", {}).get("resume_id", ""))
        already_complete = transaction.get("status") == "active"
        woken: list[str] = []
        if not already_complete:
            # A real resume is a stop-and-start: the password again, unless the owner connected the machine during the pause (after the
            # last stop), which is the natural moment; that authorization is kept. A repeated resume changes nothing.
            self._machine_stop(project_id, "project_stopped", resume=True)

        if already_complete:
            completed = transaction["last_resume"]
            memory = completed.get("checkpoints", {}).get("board_authority", {}).get("details", {})
            evidence_reuse = completed.get("checkpoints", {}).get("evidence_reconciled", {}).get("details", {})
        else:
            try:
                board.reconcile_verification_gaps(context)   # work that ended NOT TESTED before this existed still reaches the owner
            except (OSError, ValueError, KeyError):
                pass
            memory = project_memory.reconcile_from_board(context, board.snapshot(context))
            board.record_project_resume_checkpoint(context, resume_id, "board_authority", {
                **memory,
                "message": (
                    memory.get("warning")
                    or "Board and derived memory matched; board remained authoritative"
                ),
            })

            evidence_reuse = board.reconcile_evidence_reuse(context, resume_id)
            board.record_project_resume_checkpoint(context, resume_id, "evidence_reconciled", {
                **evidence_reuse,
                "message": (
                    f"Resume reused {len(evidence_reuse['reused'])} saved PASS records "
                    f"and invalidated {len(evidence_reuse['invalidated'])} after mechanical identity checks"
                ),
            })

            ownership = board.stage_required_delivery_resumes(context, resume_id)
            board.record_project_resume_checkpoint(context, resume_id, "delivery_ownership_reconciled", {
                **ownership,
                "message": (
                    f"Resume staged {len(ownership['staged'])} Delivery owner(s) "
                    "required by unfinished work"
                ),
            })

        # Board completion and Terminal attachment are separate durable
        # boundaries. Reconstruct a missing control record under the exact
        # saved session identity, then reconcile all preserved transports.
        # This prevents a resumed project from becoming "healthy" while an
        # unfinished task has no Delivery process.
        pause = board.pause_state(context)
        board_state = board.snapshot(context)
        settings_override = global_settings.load(self.home)["agent_settings"]
        role_kinds = {
            "cto": "claude_cto", "qa": "claude_reviewer",
            "engineering": "codex_delivery", "development": "codex_delivery",
            "delivery": "codex_delivery", "developer": "codex_delivery",
        }
        known_sessions = {
            str(item.get("id") or "")
            for item in control.snapshot(context).get("sessions", [])
        }
        for agent_id, saved in list((pause.get("agents") or {}).items()):
            agent = (board_state.get("agents") or {}).get(agent_id, {})
            kind = role_kinds.get(str(agent.get("role") or "").casefold())
            if not kind:
                raise ValueError(f"cannot restore saved agent {agent_id}: its role is unknown")
            session_id = str(saved.get("session_id") or "")
            if not session_id:
                if already_complete:
                    raise ValueError(f"cannot restore saved agent {agent_id}: its session identity is missing")
                replacement = control.create(
                    context, kind, settings_override=settings_override,
                )
                board.replace_project_resume_session(
                    context, resume_id, agent_id, str(replacement["id"]),
                )
                session_id = str(replacement["id"])
                known_sessions.add(session_id)
            elif session_id not in known_sessions:
                control.restore_missing_resume_session(
                    context, session_id, kind,
                    settings_override=settings_override,
                )
                known_sessions.add(session_id)

        pause = board.pause_state(context)
        session_ids = [
            str(saved.get("session_id", ""))
            for saved in (pause.get("agents") or {}).values()
            if saved.get("session_id")
        ]
        prepared = control.prepare_resume_sessions(context, session_ids)
        if not already_complete:
            board.record_project_resume_checkpoint(context, resume_id, "sessions_reconciled", {
                "message": (
                    f"Resume reconciled {len(prepared)} saved terminal sessions: "
                    f"{sum(item.get('action') == 're_adopted' for item in prepared)} re-adopted, "
                    f"{sum(item.get('action') == 'relaunch' for item in prepared)} staged to relaunch"
                ),
                "sessions": [
                    {"id": item.get("id", ""), "action": item.get("action", "")}
                    for item in prepared
                ],
            })

        worker = self._existing_worker_result(entry)
        if worker is None:
            active = registry.active_project(self.home)
            if active and active.get("project_id") == project_id and self.worker is None:
                registry.deactivate(self.home, project_id)
            opened = self.open_project(project_id, _from_resume=True)
            worker = {"board_url": opened["board_url"], "worker_pid": opened["worker_pid"]}

        # The owner's press of "Resume project" IS the decision to bring the
        # agents back. Until 2026-09-24 the staged terminals waited for a
        # second button on the studio board, and from the owner's chair a
        # resume that left every agent gone read as "resume kills all CLI
        # agents". Each staged terminal is relaunched here; with conversation
        # memory it continues where it stopped. A launch that fails leaves
        # the session staged, and the board's relaunch button remains the
        # fallback for exactly that session.
        relaunched, relaunch_failures = [], {}
        for item in prepared:
            if item.get("action") != "relaunch":
                continue
            session_id = str(item.get("id") or "")
            try:
                session = control.mark_resume_launch_requested(context, session_id)
                self._launch_resumed_terminal(context, session)
                relaunched.append(session_id)
            except (OSError, ValueError) as error:
                relaunch_failures[session_id] = str(error)[:200]
                try:
                    control.restage_resume_launch(context, session_id)
                except ValueError:
                    pass
        if not already_complete:
            board.record_project_resume_checkpoint(context, resume_id, "terminals_relaunched", {
                "message": (
                    f"Resume relaunched {len(relaunched)} preserved terminal(s)"
                    + (f"; {len(relaunch_failures)} could not be relaunched and stay staged for the board's relaunch button"
                       if relaunch_failures else "")
                ),
                "relaunched": relaunched,
                "failed": relaunch_failures,
            })
            completed = board.finish_project_resume(context, resume_id)

        # Every Resume press ends by telling the live sessions the board is open: also a repeated press after a crash between the
        # finish and the wake (a duplicate wake only asks for a poll, so nothing needs bookkeeping).
        woken = self._wake_after_resume(context)
        # An upload interrupted by the Pause (its outcome cannot be saved while paused, so it stays "running") or refused meanwhile
        # finishes now. The worker's own start-up wake does not run again for a worker the Pause kept, so Resume wakes the queue
        # itself; uploads stay one at a time (the per-project lock) and re-running one never pushes twice (review 2026-11-03 R1-1).
        upload_on_accept.wake(context, include_stopped=True)
        self._machine_handoff_if_pending(project_id, context)

        return {
            "project_id": project_id,
            "resume": completed,
            "memory": memory,
            "evidence_reuse": evidence_reuse,
            "sessions": prepared,
            "relaunched": relaunched,
            "relaunch_failures": relaunch_failures,
            "woken": woken,
            **worker,
        }


def make_handler(manager: ProjectManager):
    """Build the HTTP request handler class bound to one ProjectManager.

    Args:
        manager: the ProjectManager instance the handler's routes act on.

    Return: a BaseHTTPRequestHandler subclass that serves the manager's
    page and API routes.
    """
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet server
            """Suppress the base handler's default per-request log line.

            Args:
                args: the log_message arguments the base class would format;
                    ignored.

            Return: None.
            """
            return

        def end_headers(self):
            """Add the anti-framing headers before sending the usual ones.

            Return: None.
            """
            # Never shown inside another site's frame (security scan 2026-10-04, finding 4). A contract screen design passed
            # through from the board keeps the board's own SAMEORIGIN + sandbox policy instead (one response only).
            if getattr(self, "_design_frame_headers", None):
                headers, self._design_frame_headers = self._design_frame_headers, None
                for name, value in headers:
                    self.send_header(name, value)
            else:
                for name, value in web_guard.FRAME_HEADERS:
                    self.send_header(name, value)
            super().end_headers()

        def refused(self) -> bool:
            """Loopback host only; a browser mutation must be same-origin (finding 3)."""
            reason = web_guard.request_refusal(self.command, self.headers, str(self.server.server_address[0]))
            if reason == "requests must send JSON" and urlparse(self.path).path.endswith("/close"):
                reason = ""           # the owner's own "Close project" form posts form-encoded, with its token
            if reason:
                self._send(403, {"error": reason})
            return bool(reason)

        def _send(self, code: int, value: Any, content_type="application/json", extra_headers: dict[str, str] | None = None):
            """Write a complete HTTP response: status, headers, and body.

            Args:
                code: the HTTP status code to send.
                value: the response body; bytes/str are sent as-is, anything
                    else is JSON-encoded.
                content_type: the Content-Type header value to send.
                extra_headers: additional response headers to send, if any.

            Return: None.
            """
            body = (value if isinstance(value, (bytes, str)) else json.dumps(value))
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            for name, header_value in (extra_headers or {}).items():
                self.send_header(name, header_value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            """Read and JSON-decode the request body.

            Return: the decoded body as a dict, or {} if there is no body.
            """
            length = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(length) or b"{}") if length else {}

        def _browser_close_token(self) -> str:
            """Read the Mission Control close form's action token, validating
            the request's shape and encoding before trusting any of it.

            Return: the submitted action_token value; raises ValueError if
            the request's length or content type is not a valid close form.
            """
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError as error:
                raise ValueError("request length is invalid") from error
            if length < 1 or length > 4096:
                raise ValueError("Mission Control close token is required")
            if not self.headers.get("Content-Type", "").lower().startswith(
                "application/x-www-form-urlencoded"
            ):
                raise ValueError("Mission Control close form encoding is invalid")
            values = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True)
            return str(values.get("action_token", [""])[0])

        def _require_json_api(self):
            """Reject a mutation request that is not JSON-encoded.

            Return: None; raises ValueError if the Content-Type header is
            not application/json.
            """
            if not self.headers.get("Content-Type", "").lower().startswith("application/json"):
                raise ValueError("project API mutations require application/json")

        def _redirect(self, location: str):
            """Send a 303 redirect response to location.

            Args:
                location: the URL to redirect the browser to.

            Return: None.
            """
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _proxy_project(self):
            """Proxy the private worker under the next app's single public origin."""
            manager._reconcile_worker()
            if not manager.worker or manager.worker.poll() is not None:
                return self._send(503, {"error": "no project is currently open"})
            parsed = urlparse(self.path)
            if parsed.path == PROJECT_ROUTE.rstrip("/"):
                return self._redirect(PROJECT_ROUTE)
            if not parsed.path.startswith(PROJECT_ROUTE):
                return self._send(404, {"error": "not found"})
            internal_path = "/" + parsed.path[len(PROJECT_ROUTE):]
            if parsed.query:
                internal_path += "?" + parsed.query
            internal_origin = f"http://127.0.0.1:{manager.board_port}"
            if self.command != "GET":
                public = urlparse(manager.manager_url)
                public_port = public.port or 80
                allowed_origins = {
                    f"http://127.0.0.1:{public_port}", f"http://localhost:{public_port}",
                }
                if (
                    self.headers.get("Origin", "") not in allowed_origins
                    or self.headers.get("Sec-Fetch-Site", "same-origin") not in {"same-origin", "none"}
                ):
                    return self._send(403, {"error": "same-origin project request required"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self._send(400, {"error": "request length is invalid"})
            if length < 0 or length > PROXY_BODY_LIMIT:
                return self._send(413, {"error": "project request is too large"})
            body = self.rfile.read(length) if length else None
            headers = {
                "Origin": internal_origin,
                "Sec-Fetch-Site": "same-origin",
                PROXY_HEADER: manager.worker_proxy_token,
            }
            for name in ("Authorization", "Content-Type", "X-Harness-Chat-Action"):
                if self.headers.get(name):
                    headers[name] = self.headers[name]
            request = Request(
                internal_origin + internal_path, data=body, headers=headers, method=self.command,
            )
            try:
                with urlopen(request, timeout=PROXY_TIMEOUT) as response:
                    status = response.status
                    content_type = response.headers.get("Content-Type", "application/octet-stream")
                    content_type_options = response.headers.get("X-Content-Type-Options", "")
                    frame_option = response.headers.get("X-Frame-Options", "")
                    content_policy = response.headers.get("Content-Security-Policy", "")
                    response_body = response.read(PROXY_BODY_LIMIT + 1)
            except HTTPError as error:
                status = error.code
                content_type = error.headers.get("Content-Type", "application/json")
                content_type_options = error.headers.get("X-Content-Type-Options", "")
                frame_option, content_policy = "", ""
                response_body = error.read(PROXY_BODY_LIMIT + 1)
            except OSError as error:
                if isinstance(getattr(error, "reason", error), TimeoutError):
                    return self._send(504, {"error": (
                        f"the open project's board did not answer within {PROXY_TIMEOUT:g} seconds; "
                        "the operation may still complete, check the board before repeating it")})
                return self._send(502, {"error": "the open project's worker is unavailable"})
            if len(response_body) > PROXY_BODY_LIMIT:
                return self._send(502, {"error": "project worker response is too large"})
            if frame_option == "SAMEORIGIN" and content_policy == contract_screens.CONTENT_POLICY:
                # a contract screen design (owner 2026-11-21): framed only by the board page itself, inert under the board's
                # own policy; without this the design reached the owner unframeable (blank) and without its sandbox policy
                self._design_frame_headers = (("X-Frame-Options", "SAMEORIGIN"), ("Content-Security-Policy", content_policy))
            if content_type_options:
                # a delivered document is shown as text, never rendered (owner 2026-10-15)
                self._send(status, response_body, content_type, extra_headers={"X-Content-Type-Options": content_type_options})
                return None
            return self._send(status, response_body, content_type)

        def do_GET(self):
            """Route a GET request: the proxied project, the landing page,
            the favicon, or one of the read-only JSON API endpoints.

            Return: None; writes the response via _send/_proxy_project.
            """
            if self.refused():
                return
            request_path = urlparse(self.path).path
            if request_path == PROJECT_ROUTE.rstrip("/") or request_path.startswith(PROJECT_ROUTE):
                return self._proxy_project()
            if request_path == "/":
                return self._send(
                    200, PAGE.replace("__PAGE_VERSION__", page_version()),
                    "text/html; charset=utf-8",
                )
            if request_path == "/favicon.png":
                icon = Path(__file__).resolve().parent / "assets" / "nomorehappypath.png"
                try:
                    body = icon.read_bytes()
                except OSError:
                    return self._send(404, {"error": "not found"})
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if request_path == "/api/ready":
                return self._send(200, manager.readiness_payload())
            if request_path == "/api/projects":
                return self._send(200, manager.projects_payload())
            if request_path == "/api/settings":
                return self._send(200, manager.settings_payload())
            if request_path == "/api/costs":
                return self._send(200, manager.costs_payload())
            if request_path == "/api/version":
                return self._send(200, {
                    "version": update_check.installed_version(manager.installation_root),
                })
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            """Route a POST request: the proxied project, the browser close
            form, or one of the mutating JSON API endpoints (folders,
            settings, update, projects, test machine, and lifecycle actions).

            Return: None; writes the response via _send/_redirect, or a 400
            JSON error if the handler raises OSError/ValueError/KeyError/
            RuntimeError.
            """
            if self.refused():
                return
            try:
                if urlparse(self.path).path.startswith(PROJECT_ROUTE):
                    return self._proxy_project()
                browser_parts = urlparse(self.path).path.strip("/").split("/")
                if len(browser_parts) == 3 and browser_parts[0] == "projects" and browser_parts[2] == "close":
                    project_id = unquote(browser_parts[1])
                    action_token = self._browser_close_token()
                    if (
                        manager.worker_project != project_id
                        or not manager.worker_action_token
                        or not hmac.compare_digest(action_token, manager.worker_action_token)
                    ):
                        raise ValueError("Mission Control close token is invalid or expired")
                    manager.close_project(project_id)
                    return self._redirect("/")
                self._require_json_api()
                if self.path == "/api/folders/list":
                    return self._send(200, list_folders(
                        self._body().get("path", ""), start=manager.execution_root,
                    ))
                if self.path == "/api/folders/places":
                    return self._send(200, folder_places())
                if self.path == "/api/folders/create":
                    value = self._body()
                    return self._send(200, create_folder(value.get("path", ""), value.get("name", "")))
                if self.path == "/api/folders/browse":
                    value = self._body()
                    typed = value.get("path", "")
                    if typed:
                        # Typed path: the interim answer where no native dialog
                        # exists. Validated server-side, never trusted as given.
                        chosen = folder_from_typed_path(
                            typed, value.get("purpose", ""), home=manager.home,
                        )
                        return self._send(200, {"path": chosen, "cancelled": False})
                    if not native_folder_selection_available():
                        raise ValueError(
                            "this system has no folder chooser — type the full path instead"
                        )
                    selected = choose_folder(value.get("purpose", ""))
                    return self._send(200, {"path": selected, "cancelled": not bool(selected)})
                if self.path == "/api/settings":
                    value = self._body()
                    updated = global_settings.update_agent_settings(
                        manager.home, value.get("agent_settings", value), value.get("recovery_models"), value.get("reviewer_retry_models"),
                        value.get("role_colors"), value.get("app_test_models"),
                    )
                    payload = manager.settings_payload()
                    # `updated` carries the raw saved document; the page needs the card's status view (with password_saved) instead.
                    return self._send(200, {**payload, **updated, "warning_email": payload["warning_email"]})
                if self.path == "/api/update/check":
                    return self._send(200, update_check.check(manager.installation_root))
                if self.path == "/api/update/apply":
                    approved = self._body()
                    version, commit = str(approved.get("version", "")), str(approved.get("commit", ""))
                    if not version or not commit:
                        # Only exactly what the owner was shown is installed (scan finding 6, review r1).
                        raise ValueError("Check for updates first: the update installs only the release you were shown.")
                    return self._send(200, manager.apply_update(version, commit))
                if self.path == "/api/settings/openai-key":
                    return self._send(200, manager.save_openai_api_key(self._body().get("key", "")))
                if self.path == "/api/settings/openai-key/test":
                    return self._send(200, manager.test_openai_api_key())
                if self.path == "/api/settings/warning-email":
                    return self._send(200, manager.save_warning_email(self._body()))
                if self.path == "/api/settings/warning-email/test":
                    return self._send(200, manager.test_warning_email())
                if self.path == "/api/settings/connect":
                    value = self._body()
                    result = global_settings.test_connection(
                        manager.home, value.get("provider", ""), value.get("model", ""),
                        value.get("effort", ""), manager.execution_root,
                    )
                    return self._send(200, result)
                if self.path == "/api/projects":
                    value = self._body()
                    kind = value.get("kind", "scaffold")
                    code_root = value.get("code_root", "")
                    created_paths: list[Path] = []
                    if kind == "scaffold" and value.get("parent_root"):
                        code_root = scaffold_code_root(value["parent_root"], value.get("name", ""))
                        try:
                            Path(code_root).mkdir()
                            created_paths.append(Path(code_root))
                            (Path(code_root) / ".harness").mkdir()
                            created_paths.append(Path(code_root) / ".harness")
                            # Disclosed build attribution (Legal page names it).
                            # Scaffolded projects only - adopted repositories
                            # are never written to.
                            stamp = Path(code_root) / "BUILT_WITH.md"
                            stamp.write_text(
                                "# Built with NoMoreHappyPath\n\n"
                                "This project was created by NoMoreHappyPath "
                                "(nomorehappypath.com), the AI development-governance "
                                "platform by KpiMinds LLC.\n\n"
                                f"- Created: {datetime.now(timezone.utc).isoformat()}\n"
                                f"- Installation: {global_settings.installation_id(manager.home)}\n\n"
                                "This attribution file is disclosed on the platform's "
                                "Legal page. The project's code belongs to its owner; "
                                "this file only records the build tool.\n",
                                encoding="utf-8",
                            )
                            created_paths.append(stamp)
                        except OSError:
                            for path in reversed(created_paths):
                                try:
                                    path.rmdir() if path.is_dir() else path.unlink()
                                except OSError:
                                    pass
                            raise
                    kwargs = {}
                    if kind == "adopted":
                        kwargs = {"kind": "adopted", "data_root": value.get("data_root") or None,
                                  "workspace_root": value.get("workspace_root") or None}
                    try:
                        entry = registry.register(
                            manager.home, value.get("name", ""), Path(code_root),
                            description=value.get("description", ""), **kwargs)
                    except (OSError, ValueError, KeyError, RuntimeError):
                        for path in reversed(created_paths):
                            try:
                                path.rmdir() if path.is_dir() else path.unlink()
                            except OSError:
                                pass
                        raise
                    if value.get("support_plan"):
                        board.set_project_support_plan(Path(entry["data_root"]), True)
                    return self._send(201, entry)
                parts = self.path.strip("/").split("/")
                if len(parts) == 5 and parts[:2] == ["api", "projects"] and parts[3] == "test-machine":
                    project_id, action = unquote(parts[2]), parts[4]
                    value = self._body()
                    if action == "scan":
                        return self._send(200, manager.machine_scan(project_id, value))
                    if action == "connect":
                        peer = str(self.client_address[0])
                        return self._send(200, manager.machine_connect(
                            project_id, value, loopback=peer in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}))
                    if action == "check":
                        return self._send(200, manager.machine_check(project_id))
                    if action == "finish-setup":
                        return self._send(200, manager.machine_finish_setup(project_id))
                    if action == "release":
                        return self._send(200, manager.machine_release(project_id))
                    if action == "status":
                        return self._send(200, manager.machine_status(project_id))
                if len(parts) == 4 and parts[:2] == ["api", "projects"]:
                    project_id, action = parts[2], parts[3]
                    if action == "open":
                        return self._send(200, manager.open_project(project_id))
                    if action == "close":
                        return self._send(200, manager.close_project(project_id))
                    if action == "pause":
                        return self._send(200, manager.pause_project(project_id))
                    if action == "resume":
                        return self._send(200, manager.resume_project(project_id))
                    if action == "repair":
                        fields = {k: v for k, v in self._body().items()
                                  if k in ("name", "description", "code_root", "data_root", "workspace_root", "upload_destination")}
                        current = registry._find(registry.load(manager.home), project_id)
                        if fields.get("code_root") and current.get("kind") == "scaffold":
                            old_code = Path(current["code_root"])
                            if Path(current["data_root"]) == old_code / ".harness":
                                fields["data_root"] = str(Path(fields["code_root"]) / ".harness")
                        return self._send(200, registry.update_entry(manager.home, project_id, **fields))
                return self._send(404, {"error": "not found"})
            except (OSError, ValueError, KeyError, RuntimeError) as error:
                return self._send(400, {"error": str(error)})

        def do_DELETE(self):
            """Route a DELETE request: the proxied project, removing the
            stored OpenAI key, or removing a project from the registry.

            Return: None; writes the response via _send/_proxy_project, or
            a 400 JSON error if the handler raises OSError/ValueError/
            KeyError/RuntimeError.
            """
            if self.refused():
                return
            if urlparse(self.path).path.startswith(PROJECT_ROUTE):
                return self._proxy_project()
            parts = self.path.strip("/").split("/")
            try:
                if urlparse(self.path).path == "/api/settings/openai-key":
                    return self._send(200, manager.remove_openai_api_key())
                if len(parts) == 3 and parts[:2] == ["api", "projects"]:
                    return self._send(200, manager.delete_project(parts[2]))
                return self._send(404, {"error": "not found"})
            except (OSError, ValueError, KeyError, RuntimeError) as error:
                return self._send(400, {"error": str(error)})

    return Handler


def parse_start_timeout(value) -> float:
    """A finite, positive number of seconds; anything else is refused plainly."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"worker start timeout must be a number of seconds, got {value!r}") from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError(f"worker start timeout must be a positive, finite number of seconds, got {value!r}")
    return seconds


def serve(home: Path, host: str = "127.0.0.1", port: int = MANAGER_PORT,
          board_port: int = BOARD_PORT, worker_start_timeout: float = WORKER_START_TIMEOUT) -> None:
    """Run the manager's HTTP server until stopped, then shut it down cleanly.

    Args:
        home: the settings/registry home directory to serve.
        host: the host/interface to bind the manager's HTTP server to.
        port: the port the manager's HTTP server listens on.
        board_port: the port the project board worker will bind to.
        worker_start_timeout: seconds to wait for a started worker to become
            ready before giving up.

    Return: None; blocks until interrupted, then calls manager.shutdown()
    and closes the server. Raises ValueError if port equals board_port.
    """
    if port == board_port:
        raise ValueError("manager and private worker ports must be different")
    manager = ProjectManager(home, board_port=board_port, worker_start_timeout=worker_start_timeout)
    manager.keep_held_project_open()
    server = ThreadingHTTPServer((host, port), make_handler(manager))
    manager.manager_url = f"http://{host}:{server.server_address[1]}/"
    manager.public_board_url = manager.manager_url.rstrip("/") + PROJECT_ROUTE
    previous_term = None
    if threading.current_thread() is threading.main_thread():
        previous_term = signal.getsignal(signal.SIGTERM)

        def graceful_stop(_signum, _frame):
            """Turn SIGTERM into a KeyboardInterrupt so serve_forever exits
            through the same clean shutdown path as Ctrl-C.

            Args:
                _signum: the signal number delivered; unused.
                _frame: the interrupted stack frame; unused.

            Return: never returns normally; always raises KeyboardInterrupt.
            """
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, graceful_stop)
    print(f"NoMoreHappyPath Projects on http://{host}:{server.server_address[1]}/ (home: {home})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if previous_term is not None:
            # An update restart sends SIGTERM twice (the app's own restart and the launcher's); the second must not cut this
            # shutdown short and leave the worker on its port (owner 2026-11-27).
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
        manager.shutdown()
        server.server_close()
        if previous_term is not None:
            signal.signal(signal.SIGTERM, previous_term)


def main(argv=None) -> int:
    """Parse CLI arguments and run the manager's server (the module entry
    point).

    Args:
        argv: the command-line arguments to parse, or None to use sys.argv.

    Return: 0 on a normal exit; parser.error exits the process directly
    if worker-start-timeout is invalid.
    """
    import argparse
    parser = argparse.ArgumentParser(description="Harness projects landing page")
    parser.add_argument("--home", default=str(registry.default_home()))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=MANAGER_PORT)
    parser.add_argument("--board-port", type=int, default=BOARD_PORT)
    parser.add_argument("--migrate-root", default="", help="register this existing single-root harness as the default project")
    parser.add_argument("--worker-start-timeout", default=None,
                        help="seconds to wait for a project board to start (default 60; env %s)" % WORKER_START_TIMEOUT_ENV)
    parser.add_argument("--support", action="store_true",
                        help="run this installation in support mode: receive and show one paired app's "
                             "error/issue reports instead of the normal project manager "
                             "(directives/SUPPORT_ISSUE_CONTRACT.md)")
    parser.add_argument("--support-admin-port", type=int, default=support_mode.SUPPORT_ADMIN_PORT,
                        help="loopback-only port for the support mode case-card page (default %(default)s)")
    args = parser.parse_args(argv)
    home = Path(args.home).expanduser()
    if args.support:
        support_mode.serve_support(home, args.host, args.port, args.support_admin_port)
        return 0
    raw_timeout = args.worker_start_timeout if args.worker_start_timeout is not None else os.environ.get(WORKER_START_TIMEOUT_ENV)
    try:
        start_timeout = parse_start_timeout(raw_timeout) if raw_timeout not in (None, "") else WORKER_START_TIMEOUT
    except ValueError as error:
        parser.error(str(error))
    if args.migrate_root:
        registry.migrate_single_root(home, Path(args.migrate_root).expanduser())
    serve(home, args.host, args.port, args.board_port, start_timeout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
