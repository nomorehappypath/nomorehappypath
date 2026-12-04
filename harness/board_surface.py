# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Authenticated loopback identity for the Projects board command surface.

The raw bearer credential exists only in worker memory, the bootstrap HTTP
response, and the managed session environment.  Durable state contains a
project-bound SHA-256 verifier, never the credential itself.  Session state
owns authority: a stopped/paused session or a changed authentication epoch
invalidates the credential even if a stale verifier remains on disk.
"""
from __future__ import annotations

import base64
import binascii
import fcntl
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence
from urllib.parse import urlparse

from harness import control
from harness import platform_support
from harness.project_context import ProjectRoot, context_cli_arguments, project_context


PROTOCOL_VERSION = "1"
TOKEN_ENV = "HARNESS_BOARD_TOKEN"
ENDPOINT_ENV = "HARNESS_BOARD_ENDPOINT"
PROTOCOL_ENV = "HARNESS_BOARD_PROTOCOL"
TOKEN_BYTES = 48
TOKEN_RECORD_VERSION = 1
AUTHORIZED_SESSION_STATES = {"launching", "running", "stopping", "pausing"}

# Every command exposed by board.py has an explicit entry.  An empty role set
# means the operation belongs to an owner/worker surface and is deliberately
# unavailable to authenticated agent sessions.
ALL_BOARD_OPERATIONS = {
    "register", "poll", "recover", "status", "offline", "task-brief",
    "migrate-contract-scope", "expand-contract", "begin-task", "resume-task",
    "declare-build", "collect-build",
    "create-contract", "contract-evidence", "hook-event", "record-release",
    "attach-workspace", "bind-repository", "reconcile-baseline",
    "owner-direction", "clear-hold", "reconcile-unmerged-accept", "owner-message", "confirm-requirements", "propose-requirements", "propose-spec-questions", "record-finding",
    "contract-check-submit", "contract-check-correct", "contract-checks", "ask-owner", "contract-check-skip", "check-deviation", "send-to-full-lane",
    "project-history",
    "finding-decision", "execute-challenge", "finding-triage", "finding-resolved", "finding-route-around", "deliverable-waived", "deliverable-file",
    "findings", "request-qa", "request-independent-review", "define-plan",
    "declare-subtasks", "start-subtask", "declare-subtask-chunks", "git-commit",
    "declare-chunks", "retire-chunk", "request-review", "claim-qa", "reserve-qa",
    "review-brief", "review-intents", "analysis-list", "analysis-crosscheck", "analysis-merge", "relinquish-qa", "attach-challenge-ledger", "qa-result", "review-support", "retained-plan",
    "resolve-repair-package", "split-repair-package", "complete", "claim-release-repair",
    "repin-final-review", "push-instruction", "push-confirm", "snapshot", "view",
    "cleanup", "migrate-review-ledgers", "migrate-integrity", "recover-git",
    "reopen-integrity", "watch", "reopen-candidate-scope", "reevaluate-finalization",
    "reintegrate-main",
    "owner-action", "owner-action-done", "cto-disposition",
    "screen-check", "screen-script", "run-walk", "amend-exclusions",
    "supersede-subtask",
    "close-released",
    "need-test-machine", "machine-status", "machine-baseline", "reference",
    "test-env-set", "test-env-status", "test-env-run",
    "set-needs", "contract-screen", "propose-screens",
}
# hook-event: every agent's own CLI reports its lifecycle and asks for tool
# decisions (plumbing Stage 1); identity is the session's, never the caller's.
# reference: every role opens one named chapter of its reference directive (2026-10-25 directive diet); read-only.
# machine-status: every role reads the test machine's current connection, authorization and rule (2026-10-20).
COMMON_AGENT_OPERATIONS = {"register", "poll", "recover", "status", "offline", "hook-event", "machine-status", "reference", "test-env-status"}
# Delivery and the Reviewer ask for the owner's test machine and mark tool changes themselves; no CTO is needed.
MACHINE_OPERATIONS = {"need-test-machine", "machine-baseline"}
DELIVERY_OPERATIONS = COMMON_AGENT_OPERATIONS | MACHINE_OPERATIONS | {
    "task-brief", "migrate-contract-scope", "expand-contract", "begin-task",
    # F-1: the contract is harness-owned storage; Delivery writes it through the board.
    "create-contract", "contract-evidence",
    # Owner 2026-10-21: a program built on the test machine reaches the owner; Delivery declares it and may collect it.
    "declare-build", "collect-build",
    # 2026-11-05 (stranger run): Delivery declares the project's test environment itself; it built the virtual environment the tests
    # need and waited four hours for a CTO that never came. One person on one computer has no separate environment keeper.
    "test-env-set",
    # Owner 2026-11-21: a task already past its contract files the setup NMHP checks before its next review.
    "set-needs",
    # Owner 2026-11-21: the screens are part of the contract; Delivery uploads its designs and proposes screens found later.
    "contract-screen", "propose-screens",
    "resume-task", "reconcile-baseline", "confirm-requirements", "propose-requirements", "record-finding",
    # Owner repair 2026-11-09: write-specs-technical-chapters's question card never reached a
    # real app task — propose-spec-questions was missing here, so Delivery's own command channel
    # refused it with "board operation is not authorized" and the card never appeared.
    "propose-spec-questions",
    # 2026-10-23: Delivery reads the Reviewer's early checks as its target.
    "contract-checks", "ask-owner", "contract-check-skip",
    # 2026-11-08: Delivery and the Reviewer look up older accepted work one page or one task at a time (never the CTO).
    "project-history",
    # 2026-10-26: Delivery says a locked check does not match reality; the Reviewer answers once.
    "check-deviation",
    # 2026-10-29: Code analysis, two equal passes: Delivery files its own list and checks the Reviewer's.
    "analysis-list", "analysis-crosscheck",
    "findings", "request-qa", "request-independent-review", "define-plan",
    "declare-subtasks", "start-subtask", "declare-subtask-chunks", "git-commit",
    "declare-chunks", "retire-chunk", "request-review", "resolve-repair-package", "complete", "claim-release-repair",
    "repin-final-review",
    # Defect #19: Delivery merges main into its own task branch through the broker.
    "reintegrate-main",
    # Backlog #17: Product Management retires an obsolete subtask of its own task.
    "supersede-subtask",
    # Owner 2026-09-29 (option 1): the harness renders the project's own local
    # page outside the agent sandbox; the agent never gets a browser.
    "screen-check", "screen-script", "run-walk",
    # Recovery valve for the scaffold wedge: --repo is a PROTECTED argument the
    # surface refuses from clients, so an authenticated Delivery bind can only
    # ever target the server-derived project repository.
    "bind-repository",
}
REVIEWER_OPERATIONS = COMMON_AGENT_OPERATIONS | MACHINE_OPERATIONS | {
    # 2026-10-23: the Reviewer's one early look at the requirements, and the correction of a stored check.
    "contract-check-submit", "contract-check-correct", "contract-checks", "ask-owner", "project-history",
    # 2026-10-26: the Reviewer may send a Small change task back to the full lane once.
    "send-to-full-lane",
    "execute-challenge", "findings", "claim-qa", "reserve-qa", "test-env-run",
    "review-brief", "review-intents", "analysis-list", "analysis-crosscheck", "relinquish-qa", "attach-challenge-ledger", "qa-result", "split-repair-package", "review-support", "retained-plan",
    "screen-check", "screen-script", "run-walk",
}
CTO_OPERATIONS = COMMON_AGENT_OPERATIONS | {
    # 2026-10-28: the CTO (and the owner at the terminal) declares the project's test environment; the Reviewer may run a capture in it.
    # Since 2026-11-05 Delivery declares it too (see DELIVERY_OPERATIONS).
    "test-env-set", "test-env-run",
    "contract-checks", "ask-owner", "contract-check-skip",   # contract-checks is read-only: the CTO can see what a failing early check says
    "analysis-merge",   # 2026-10-29: the CTO only groups the duplicates of a Code analysis; the board builds the clean list
    "record-finding", "finding-triage", "finding-resolved", "findings",
    # Owner 2026-10-14: the CTO sets an in-scope finding aside as not material,
    # and records the owner's waiver of a contract deliverable.
    "finding-route-around", "deliverable-waived",
    # Owner order 2026-10-15: the CTO records an owner-approved amendment of a contract's exclusions.
    "amend-exclusions",
    # Owner 2026-10-15: the CTO marks the attached file the owner reads.
    "deliverable-file",
    "repin-final-review", "push-instruction", "push-confirm", "snapshot", "view",
    "cleanup", "migrate-review-ledgers", "migrate-integrity", "recover-git",
    "reopen-integrity", "reopen-candidate-scope",
    # Task F PART 3: the governed re-evaluation of finalization coverage is a
    # CTO operation, like reopen-integrity; Delivery and the reviewer are
    # refused, so a stuck task is unstuck only by the role that audits it.
    "reevaluate-finalization",
    # Defects #9/#22: what the owner must do is pinned in Mission Control, not
    # typed into a scrolling terminal.
    "owner-action", "owner-action-done",
    # 2026-10-26: the CTO closes a judgment item it was woken for; a poll or a status post never does.
    "cto-disposition",
    # Backlog #17: the CTO retires an obsolete subtask, reason recorded.
    "supersede-subtask",
    # Batch 2 A2: the CTO records a task the owner shipped by hand.
    "close-released",
    # F-1 follow-up: the release is recorded by the board, not written by the CTO.
    "record-release",
    # Owner 2026-10-21: the CTO collects the declared build before it records the release.
    "collect-build",
}
AUTHORIZATION_MATRIX = {
    operation: frozenset(
        role for role, allowed in (
            ("engineering", DELIVERY_OPERATIONS),
            ("qa", REVIEWER_OPERATIONS),
            ("cto", CTO_OPERATIONS),
        ) if operation in allowed
    )
    for operation in ALL_BOARD_OPERATIONS
}

# These operations carry agent-authored file bytes through the authenticated
# request body.  The worker accepts only the upload marker, never a client path.
UPLOAD_ARGUMENTS = {
    "request-qa": ("--ledger", "ledger", True),
    "request-review": ("--ledger", "ledger", True),
    "attach-challenge-ledger": ("--challenge-ledger", "challenge_ledger", True),
    "claim-qa": ("--challenge-ledger", "challenge_ledger", False),
    "qa-result": ("--evidence", "evidence", False),
    "contract-evidence": ("--evidence", "evidence", True),
    "screen-script": ("--steps", "steps", True),
    "contract-check-submit": ("--submission", "submission", True),
    "contract-check-correct": ("--submission", "submission", True),
    "review-support": ("--submission", "submission", True),
    "contract-screen": ("--file", "file", False),
}
RAW_PATH_OPERATIONS = {"attach-workspace", "bind-repository"}
IDENTITY_AGENT_ARGUMENT = "--agent"
IDENTITY_SESSION_ARGUMENT = "--session-id"
CURRENT_TASK_OPERATIONS = {"record-finding", "claim-release-repair", "repin-final-review", "supersede-subtask", "collect-build"}
AGENT_ARGUMENT_OPERATIONS = {
    "poll", "recover", "status", "offline", "task-brief",
    "migrate-contract-scope", "expand-contract", "declare-build", "collect-build", "create-contract", "contract-evidence", "hook-event", "record-release", "begin-task", "resume-task",
    "attach-workspace", "bind-repository", "reconcile-baseline", "owner-message",
    "confirm-requirements", "propose-requirements", "set-needs", "contract-screen", "propose-screens", "propose-spec-questions", "contract-check-submit", "contract-check-correct", "contract-checks", "ask-owner", "contract-check-skip", "check-deviation", "send-to-full-lane", "project-history", "execute-challenge", "request-qa",
    "request-independent-review", "define-plan", "declare-subtasks",
    "start-subtask", "declare-subtask-chunks", "git-commit", "declare-chunks", "retire-chunk",
    "request-review", "claim-qa", "reserve-qa", "review-brief", "review-intents", "relinquish-qa", "attach-challenge-ledger", "analysis-list", "analysis-crosscheck", "analysis-merge", "review-support", "retained-plan",
    "qa-result", "resolve-repair-package", "split-repair-package", "complete", "claim-release-repair", "repin-final-review",
    "reopen-candidate-scope", "reintegrate-main",
    "reopen-candidate-scope", "owner-action", "owner-action-done", "cto-disposition", "screen-check",
    "supersede-subtask", "close-released", "deliverable-waived", "deliverable-file", "screen-script", "run-walk", "amend-exclusions",
    "need-test-machine", "machine-status", "machine-baseline", "reference",
}
PROTECTED_ARGUMENTS = {
    "--agent", "--session-id", "--task", "--role", "--vendor", "--name",
    "--root", "--data-root", "--workspace-root", "--challenge-ledger", "--repo",
}
MAX_COMMAND_ARGUMENTS = 256
MAX_COMMAND_ARGUMENT_BYTES = 1024 * 1024
MAX_ARTIFACT_BYTES = 32 * 1024 * 1024
MAX_ARTIFACT_WIRE_BYTES = (MAX_ARTIFACT_BYTES * 4 // 3) + 4096
NONCE_RECORD_VERSION = 1
_PROJECT_COMMAND_LOCKS: dict[str, threading.Lock] = {}
_PROJECT_NONCE_LOCKS: dict[str, threading.Lock] = {}
_PROJECT_COMMAND_LOCKS_GUARD = threading.Lock()
# These board operations are deliberately safe during a long certified command.
# Their board functions use the durable state lock, and staged review authoring
# depends on them remaining responsive while Delivery evidence executes.
CONCURRENT_BOARD_OPERATIONS = {
    "poll", "reserve-qa", "review-brief", "review-intents", "screen-check", "screen-script", "run-walk",
}
# `screen-check` is here because Delivery's own rendered test calls it while
# `request-review` is running that very test. Serialised behind it, the nested
# call could never start: the test failed, the review was cancelled, and the
# project looped (found on a live project, 2026-10-09). It holds no board lock
# while the browser renders; it only takes the durable state lock briefly.
# Short heartbeat and read commands never queue behind a long serialized
# command (finding: agent commands failed under load while the worker
# reported ready). They skip only the gateway's coarse serialization; the
# board's own file lock still orders every state access.
# 2026-11-26: `hook-event` (every agent tool call asks it first; fail closed) and `register` (a new terminal, before its CLI
# starts) waited behind a 43-minute certified check: every agent was frozen, the CTO went silent and its restarts died
# "busy". Both only take the durable state lock briefly.
# 2026-12-03 (the owner's project): while a Reviewer's certified run held the queue for an hour, the CTO could not record its
# judgment, route a note to the Reviewer or record the owner's waiver ("the board refuses writes while that run is going"), and
# the owner carried the messages between the two terminals by hand. These writes only take the durable state lock briefly.
SHORT_BOARD_OPERATIONS = {"status", "recover", "findings", "snapshot", "view", "machine-status", "reference",
                          "hook-event", "register",
                          "cto-disposition", "owner-action", "owner-action-done", "ask-owner", "record-finding", "finding-triage",
                          "finding-resolved", "finding-route-around", "deliverable-waived", "offline"}
# The commands that run a project's tests: one may run as long as its tests are allowed to (certified_execution.TEST_COMMAND_SECONDS
# each). The agent's own command waits this long for the answer (board_client), and the gateway knows the agent stopped waiting
# when a run outlived it. 2026-12-03: the wait was 360 seconds; the Reviewer was told "busy" six minutes into its own run, sent
# the run again behind itself, reported itself blocked, and the project was paused.
LONG_BOARD_OPERATIONS = {"request-review", "execute-challenge"}
LONG_COMMAND_CLIENT_SECONDS = 7200
STILL_RUNNING = ("your earlier {operation} is still running on the board (accepted {since} UTC). It is not lost and you are not "
                 "blocked: do not send it again and do not report blocked. The board tells you in this terminal when it has "
                 "ended; then send {operation} once more to read the result (finished checks are reused, not run again).")
RUN_ENDED = ("[SYSTEM CONTROL run-ended] Your {operation} has ended on the board after you stopped waiting for its answer. "
             "Send the same {operation} once more now to read the result: finished checks are reused, not run again.")
# A refused read changes nothing, so it never opens a hold (backlog #15).
READ_ONLY_BOARD_OPERATIONS = {"findings", "snapshot", "view", "contract-checks", "retained-plan", "reference", "project-history"}


# Reserved legacy frame sentinel (pre-1.0 wire format); kept for compatibility.
_LEGACY_SENTINEL = b"S3BpTWluZHMgTExD"

class SurfaceAuthenticationError(ValueError):
    """A deliberately sanitized authentication failure."""


class SurfaceAuthorizationError(ValueError):
    """A command is not authorized for the board-derived identity."""


class SurfaceReplayError(ValueError):
    """A command nonce was duplicated or arrived out of order."""


class SurfaceProtocolError(ValueError):
    """A command request did not satisfy the bounded wire protocol."""


class _GarbledAnswer(SurfaceProtocolError):
    """The board command finished with exit 0 but printed something that is not its JSON answer (2026-11-04)."""



@dataclass(frozen=True)
class SessionIdentity:
    project_id: str
    session_id: str
    agent_id: str
    role: str
    task: str
    status: str
    auth_epoch: int

    def public(self) -> dict[str, Any]:
        """Return this identity as a plain dict, safe to hand back to a caller."""
        return asdict(self)


def _now() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def project_id(root: ProjectRoot) -> str:
    """Derive the stable project identifier from root's code, data, and workspace roots.

    Return: a sha256 hex digest that uniquely names the project.
    """
    context = project_context(root)
    material = "\0".join(
        (str(context.code_root), str(context.data_root), str(context.workspace_root))
    ).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _verifier(project: str, session_id: str, token: str) -> str:
    """Derive the durable verifier hash for project, session_id, and token.

    Return: a sha256 hex digest; the raw token is never stored, only this.
    """
    material = f"{project}\0{session_id}\0{token}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _role_for_session(session: dict[str, Any]) -> str:
    """Map session's provider kind to the board authorization role.

    Return: "engineering", "qa", or "cto".
    """
    role = control.role_for_kind(str(session.get("kind", "")))
    return {"delivery": "engineering", "reviewer": "qa", "cto": "cto"}[role]


class SessionTokenAuthority:
    """Issue and validate project-private, session-scoped credentials."""

    def __init__(self, root: ProjectRoot):
        """Bind this authority to the project located at root.

        Return: none; the effect is setting up context, project_id, and the
        storage paths used for the durable verifier records.
        """
        self.context = project_context(root)
        self.project_id = project_id(self.context)
        self.directory = self.context.storage_path("control")
        self.path = self.directory / "session-token-verifiers.json"
        self.lock_path = self.directory / ".session-token-verifiers.lock"
        self._pending: dict[str, str] = {}

    @contextmanager
    def _records(self) -> Iterator[dict[str, Any]]:
        """Open the durable session-token-verifiers file under an exclusive file lock.

        Yields the parsed record dict for the caller to read or mutate; on exit,
        writes it back atomically if it changed. Return: none directly; the
        effect is this context manager's yielded value and any resulting write.
        """
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                if self.path.is_file():
                    value = json.loads(self.path.read_text(encoding="utf-8"))
                    if value.get("version") != TOKEN_RECORD_VERSION or not isinstance(value.get("sessions"), dict):
                        raise SurfaceAuthenticationError("session authentication state is unavailable")
                else:
                    value = {"version": TOKEN_RECORD_VERSION, "project_id": self.project_id, "sessions": {}}
                if not hmac.compare_digest(str(value.get("project_id", "")), self.project_id):
                    raise SurfaceAuthenticationError("session authentication state belongs to another project")
                before = json.dumps(value, sort_keys=True)
                yield value
                if json.dumps(value, sort_keys=True) != before or not self.path.exists():
                    temporary = self.path.with_suffix(".tmp")
                    with temporary.open("w", encoding="utf-8") as handle:
                        json.dump(value, handle, indent=2, sort_keys=True)
                        handle.write("\n")
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temporary, self.path)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _session(self, session_id: str) -> dict[str, Any]:
        """Look up session_id in the control snapshot.

        Return: the session dict. Raises SurfaceAuthenticationError when no
        matching session exists.
        """
        sessions = {item["id"]: item for item in control.snapshot(self.context).get("sessions", [])}
        session = sessions.get(str(session_id))
        if not session:
            raise SurfaceAuthenticationError("session authentication failed")
        return session

    def prepare(self, session_id: str) -> None:
        """Create a verifier and retain the matching token only in worker memory."""
        session = self._session(session_id)
        if session.get("status") not in AUTHORIZED_SESSION_STATES:
            raise SurfaceAuthenticationError("session authentication failed")
        token = secrets.token_urlsafe(TOKEN_BYTES)
        epoch = int(session.get("auth_epoch", 1))
        with self._records() as value:
            value["sessions"][session_id] = {
                "verifier": _verifier(self.project_id, session_id, token),
                "auth_epoch": epoch,
                "issued_at": _now(),
                "claimed_at": "",
                "revoked_at": "",
            }
        self._pending[session_id] = token

    def claim(self, session_id: str, pid: int) -> str:
        """Return a prepared token once to the attached managed process.

        If the worker restarted before the first claim, its verifier survives
        but the raw token does not.  In that one state a replacement token is
        generated and the old verifier is atomically replaced.
        """
        session = self._session(session_id)
        if (
            session.get("status") != "running"
            or int(session.get("pid") or 0) != int(pid)
            or int(pid) <= 0
        ):
            raise SurfaceAuthenticationError("session authentication failed")
        epoch = int(session.get("auth_epoch", 1))
        with self._records() as value:
            record = value["sessions"].get(session_id)
            if not record or record.get("revoked_at") or record.get("claimed_at"):
                raise SurfaceAuthenticationError("session authentication failed")
            if int(record.get("auth_epoch", 0)) != epoch:
                raise SurfaceAuthenticationError("session authentication failed")
            token = self._pending.pop(session_id, "")
            if not token:
                token = secrets.token_urlsafe(TOKEN_BYTES)
                record.update({
                    "verifier": _verifier(self.project_id, session_id, token),
                    "issued_at": _now(),
                })
            record["claimed_at"] = _now()
        return token

    def claim_from_peer(self, session_id: str, peer_pid: int) -> str:
        """Claim from an OS-authenticated local peer, never a caller PID claim."""
        session = self._session(session_id)
        attached_pid = int(session.get("pid") or 0)
        if peer_pid <= 0 or attached_pid <= 0:
            raise SurfaceAuthenticationError("session authentication failed")
        current_pid = peer_pid
        for _ in range(16):
            if current_pid == attached_pid:
                break
            try:
                parent_pid = platform_support.process_identity().parent_process_id(
                    current_pid, timeout_seconds=2,
                )
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                raise SurfaceAuthenticationError("session authentication failed") from error
            if parent_pid <= 1 or parent_pid == current_pid:
                raise SurfaceAuthenticationError("session authentication failed")
            current_pid = parent_pid
        else:
            raise SurfaceAuthenticationError("session authentication failed")
        return self.claim(session_id, attached_pid)

    def revoke(self, session_id: str) -> None:
        """Mark session_id's verifier record revoked, if it exists and is not already.

        Return: none; the effect is dropping any pending token and stamping
        revoked_at in the durable record.
        """
        self._pending.pop(session_id, None)
        with self._records() as value:
            record = value["sessions"].get(session_id)
            if record and not record.get("revoked_at"):
                record["revoked_at"] = _now()

    def authenticate(self, token: str) -> SessionIdentity:
        """Resolve token to the SessionIdentity of the session it was issued for.

        Return: the matching SessionIdentity. Raises SurfaceAuthenticationError
        when token is malformed, matches no live, authorized session, or its
        derived role does not match the session's expected role.
        """
        if not isinstance(token, str) or len(token) < 32:
            raise SurfaceAuthenticationError("session authentication failed")
        matched_session = ""
        matched_record: dict[str, Any] | None = None
        with self._records() as value:
            for session_id, record in value["sessions"].items():
                candidate = _verifier(self.project_id, session_id, token)
                if hmac.compare_digest(str(record.get("verifier", "")), candidate):
                    matched_session, matched_record = session_id, dict(record)
        if not matched_session or not matched_record or matched_record.get("revoked_at"):
            raise SurfaceAuthenticationError("session authentication failed")
        session = self._session(matched_session)
        epoch = int(session.get("auth_epoch", 1))
        if (
            session.get("status") not in AUTHORIZED_SESSION_STATES
            or session.get("read_only")
            or session.get("superseded_by_session_id")
            or int(matched_record.get("auth_epoch", 0)) != epoch
        ):
            raise SurfaceAuthenticationError("session authentication failed")

        # Import lazily to keep control/session lifecycle usable without
        # importing the large board module during manager initialization.
        from harness import board

        state = board.snapshot(self.context)
        agents = [
            item for item in state.get("agents", {}).values()
            if item.get("session_id") == matched_session and item.get("active")
        ]
        agent = agents[0] if len(agents) == 1 else {}
        derived_role = str(agent.get("role") or _role_for_session(session))
        expected_role = _role_for_session(session)
        if derived_role != expected_role:
            raise SurfaceAuthenticationError("session authentication failed")
        return SessionIdentity(
            project_id=self.project_id,
            session_id=matched_session,
            agent_id=str(agent.get("id", "")),
            role=derived_role,
            task=str(agent.get("task") or session.get("task") or ""),
            status=str(session.get("status", "")),
            auth_epoch=epoch,
        )


def session_environment(endpoint: str, token: str) -> dict[str, str]:
    """Return the exact environment injected into the provider session."""
    endpoint = str(endpoint).rstrip("/")
    try:
        parsed = urlparse(endpoint)
        port = parsed.port
    except ValueError as error:
        raise ValueError("board endpoint must use IPv4 loopback") from error
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username is not None
        or parsed.password is not None
        or not port
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("board endpoint must use IPv4 loopback")
    if not token:
        raise ValueError("board session token is required")
    return {TOKEN_ENV: token, ENDPOINT_ENV: endpoint, PROTOCOL_ENV: PROTOCOL_VERSION}


def _project_command_lock(project: str) -> threading.Lock:
    """Return the shared command-serialization lock for project, creating it if needed."""
    with _PROJECT_COMMAND_LOCKS_GUARD:
        return _PROJECT_COMMAND_LOCKS.setdefault(project, threading.Lock())


# (project, session, operation) of each long command in flight -> when it was accepted and whether its agent asked again.
_RUNNING_LONG_COMMANDS: dict[tuple[str, str, str], dict[str, Any]] = {}


def _project_nonce_lock(project: str) -> threading.Lock:
    """Return the shared nonce-tracking lock for project, creating it if needed."""
    with _PROJECT_COMMAND_LOCKS_GUARD:
        return _PROJECT_NONCE_LOCKS.setdefault(project, threading.Lock())


def _argument_value(arguments: list[str], name: str) -> str | None:
    """Find the single value given for option name in arguments (as "name value" or "name=value").

    Return: the value, or None when name is absent. Raises SurfaceProtocolError
    when name has no value or is given more than once.
    """
    found: list[str] = []
    for index, argument in enumerate(arguments):
        if argument == name:
            if index + 1 >= len(arguments):
                raise SurfaceProtocolError(f"{name} requires a value")
            found.append(arguments[index + 1])
        if argument.startswith(name + "="):
            found.append(argument[len(name) + 1:])
    if len(found) > 1:
        raise SurfaceProtocolError(f"{name} may be supplied only once")
    return found[0] if found else None


def _screen_check_arguments(arguments: list[str], extra: str = "--expect") -> tuple[str, str, str, bool]:
    """Strictly parse `screen-check --agent A --url U [--expect T] [--machine]` (or screen-script's required `--steps`) for the direct-call path."""
    values: dict[str, list[str]] = {"--agent": [], "--url": [], extra: []}
    machine = False
    index = 1
    while index < len(arguments):
        name, separator, inline = arguments[index].partition("=")
        if name == "--machine" and not separator:
            if machine:
                raise SurfaceProtocolError("--machine may be supplied only once")
            machine, index = True, index + 1
            continue
        if name not in values:
            raise SurfaceProtocolError("concurrent board command arguments are invalid")
        if separator:
            value, index = inline, index + 1
        else:
            if index + 1 >= len(arguments):
                raise SurfaceProtocolError(f"{name} requires a value")
            value, index = arguments[index + 1], index + 2
        values[name].append(value)
    required = ("--agent", "--url") + (("--steps",) if extra == "--steps" else ())
    for name in required:
        if len(values[name]) != 1 or not values[name][0]:
            raise SurfaceProtocolError(f"{name} must be supplied exactly once")
    if len(values[extra]) > 1:
        raise SurfaceProtocolError(f"{extra} may be supplied only once")
    return values["--agent"][0], values["--url"][0], (values[extra] or [""])[0], machine


def _concurrent_arguments(
    operation: str, arguments: list[str],
) -> tuple[str, str, list[str], bool]:
    """Strictly parse the small direct-call surface without argparse side effects."""
    value_options = {"--agent"}
    if operation in {"reserve-qa", "review-brief", "review-intents"}:
        value_options.add("--request")
    if operation == "run-walk":
        value_options.add("--criterion")
    if operation == "review-intents":
        value_options.add("--intent")
    flag_options = {"--amend"} if operation == "review-intents" else set()
    values: dict[str, list[str]] = {name: [] for name in value_options}
    flags: set[str] = set()
    index = 1
    while index < len(arguments):
        argument = arguments[index]
        name, separator, inline = argument.partition("=")
        if name in value_options:
            if separator:
                value = inline
                index += 1
            else:
                if index + 1 >= len(arguments) or arguments[index + 1].startswith("--"):
                    raise SurfaceProtocolError(f"{name} requires a value")
                value = arguments[index + 1]
                index += 2
            if not value:
                raise SurfaceProtocolError(f"{name} requires a value")
            values[name].append(value)
            continue
        if argument in flag_options:
            if argument in flags:
                raise SurfaceProtocolError(f"{argument} may be supplied only once")
            flags.add(argument)
            index += 1
            continue
        raise SurfaceProtocolError("concurrent board command arguments are invalid")
    for name in ("--agent",):
        if len(values.get(name, [])) != 1:
            raise SurfaceProtocolError(f"{name} must be supplied exactly once")
    request_values = values.get("--request", [])
    if operation in {"review-brief", "review-intents"} and len(request_values) != 1:
        raise SurfaceProtocolError("--request must be supplied exactly once")
    if operation == "reserve-qa" and len(request_values) > 1:
        raise SurfaceProtocolError("--request may be supplied only once")
    intents = values.get("--intent", [])
    if operation == "review-intents" and not intents:
        raise SurfaceProtocolError("--intent must be supplied at least once")
    return (
        values["--agent"][0], request_values[0] if request_values else "",
        intents, "--amend" in flags,
    )


def _without_argument(arguments: list[str], name: str) -> list[str]:
    """Return arguments with every occurrence of option name (and its value) removed."""
    result: list[str] = []
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == name:
            if index + 1 >= len(arguments):
                raise SurfaceProtocolError(f"{name} requires a value")
            index += 2
            continue
        if argument.startswith(name + "="):
            index += 1
            continue
        result.append(argument)
        index += 1
    return result


def _canonical_argument(
    arguments: list[str], name: str, value: str, *, required: bool = True,
) -> list[str]:
    """Force option name in arguments to value, refusing a caller-supplied mismatch.

    required controls whether name must already be present (an identity argument
    the surface itself always fills in). Return: arguments with name set to value.
    """
    claimed = _argument_value(arguments, name)
    if required and claimed is None:
        raise SurfaceProtocolError(f"{name} is required")
    if claimed is not None and claimed != value:
        raise SurfaceAuthorizationError(f"{name.removeprefix('--')} does not match the authenticated session")
    return [*_without_argument(arguments, name), name, value]


def _sanitized_text(value: str, context: ProjectRoot) -> str:
    """Replace any occurrence of context's trusted data_root path in value with an opaque label.

    Return: the sanitized text.
    """
    result = value
    root = project_context(context)
    for path in (root.data_root,):
        raw = str(path)
        if raw and raw in result:
            label = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
            result = result.replace(raw, f"trusted://{label}")
    return result


def _sanitized_value(value: Any, context: ProjectRoot) -> Any:
    """Recursively sanitize value for context: redact secret-looking dict keys and trusted paths in text.

    Return: the sanitized copy of value (strings, lists, and dicts are rebuilt;
    other types are returned unchanged).
    """
    if isinstance(value, str):
        return _sanitized_text(value, context)
    if isinstance(value, list):
        return [_sanitized_value(item, context) for item in value]
    if isinstance(value, dict):
        return {
            key: "[redacted]" if any(word in str(key).lower() for word in ("token", "verifier", "secret"))
            else _sanitized_value(item, context)
            for key, item in value.items()
        }
    return value


@contextmanager
def _without_client_environment() -> Iterator[None]:
    """Run a board command without the client session variables in the process environment.

    Commands run on threads at the same time (a short read beside a long test run), so the scrub is counted: the
    variables leave when the first command starts and return only when the last one ends. Before 2026-11-04 each
    command restored them on its own exit while another was still running.
    """
    with _CLIENT_ENVIRONMENT_LOCK:
        if _CLIENT_ENVIRONMENT_STATE["depth"] == 0:
            _CLIENT_ENVIRONMENT_STATE["saved"] = {name: os.environ.pop(name) for name in (TOKEN_ENV, ENDPOINT_ENV, PROTOCOL_ENV) if name in os.environ}
        _CLIENT_ENVIRONMENT_STATE["depth"] += 1
    try:
        yield
    finally:
        with _CLIENT_ENVIRONMENT_LOCK:
            _CLIENT_ENVIRONMENT_STATE["depth"] -= 1
            if _CLIENT_ENVIRONMENT_STATE["depth"] == 0:
                os.environ.update(_CLIENT_ENVIRONMENT_STATE.pop("saved", {}))


_CLIENT_ENVIRONMENT_LOCK = threading.Lock()
_CLIENT_ENVIRONMENT_STATE: dict[str, Any] = {"depth": 0}


class _ThreadOutput:
    """sys.stdout / sys.stderr stand-in that captures per thread.

    contextlib.redirect_stdout swaps the one process-wide sys.stdout, so two board commands on two threads wrote into
    each other's buffer: a reference read got another command's chapter, a request-review got "invalid response" and
    the board then deleted the evidence it had just stored (2026-11-04, Codex finding R4F-1). A thread that has started
    a capture gets its own buffer; every other thread keeps the real stream.
    """

    def __init__(self, real: Any) -> None:
        """Wrap the real stream; per-thread buffers start empty."""
        self._real = real
        self._local = threading.local()

    def start(self) -> io.StringIO:
        """Begin capturing this thread's output into a fresh buffer and return it."""
        self._local.buffer = io.StringIO()
        return self._local.buffer

    def stop(self) -> None:
        """End this thread's capture; its output goes to the real stream again."""
        self._local.buffer = None

    def _target(self) -> Any:
        """This thread's buffer while capturing, else the real stream."""
        return getattr(self._local, "buffer", None) or self._real

    def write(self, text: str) -> int:
        """Write text to this thread's target; returns the count written."""
        return self._target().write(text)

    def flush(self) -> None:
        """Flush this thread's target."""
        self._target().flush()

    def __getattr__(self, name: str) -> Any:
        """Everything else (encoding, isatty, fileno) comes from the real stream."""
        return getattr(self._real, name)


_THREAD_OUTPUT_LOCK = threading.Lock()


def _thread_streams() -> tuple[_ThreadOutput, _ThreadOutput]:
    """Install the per-thread stand-ins once (they forward to whatever streams were there) and return them."""
    with _THREAD_OUTPUT_LOCK:
        if not isinstance(sys.stdout, _ThreadOutput):
            sys.stdout = _ThreadOutput(sys.stdout)
        if not isinstance(sys.stderr, _ThreadOutput):
            sys.stderr = _ThreadOutput(sys.stderr)
        return sys.stdout, sys.stderr


@contextmanager
def _captured_output() -> Iterator[tuple[io.StringIO, io.StringIO]]:
    """Capture this thread's stdout and stderr for the duration; yields the two buffers."""
    out_stream, err_stream = _thread_streams()
    stdout, stderr = out_stream.start(), err_stream.start()
    try:
        yield stdout, stderr
    finally:
        out_stream.stop()
        err_stream.stop()


_TASK_BRIEF_LIMIT_MESSAGE = "task brief needs a plan (1-420 chars) and update (1-240 chars)"


def _refusal_task(state: dict[str, Any], agent: dict[str, Any], operation: str, arguments: Sequence[str]) -> str:
    """The task a repeatedly refused command is about, or "" for no hold (backlog #15).

    Never a guess: the CTO's own task is GLOBAL_MONITOR, and falling back to
    the project's first task put holds on long-finished, unrelated tasks. A
    read-only command, or a task already released or accepted, gets no hold.
    """
    from harness import board
    if operation in READ_ONLY_BOARD_OPERATIONS:
        return ""
    try:
        task = _argument_value(list(arguments), "--task") or ""
        finding = _argument_value(list(arguments), "--finding") or ""
    except SurfaceProtocolError:
        return ""
    if not task:
        task = str(((state.get("deferred_findings") or {}).get(finding) or {}).get("task") or "") if finding else ""
    if not task:
        own = str(agent.get("task") or "")
        task = "" if own in {"AWAITING_OWNER_DIRECTION", "GLOBAL_MONITOR", "REVIEW_QUEUE"} else own
    if not task or board._task_finished(state, task):
        return ""
    return task


# (operation, refusal text) pairs that never count toward the repeated-refusal hold (owner's Windows walk, 2026-10-21:
# five over-long status notes froze a task). Substantive limits (findings, triage notes, proposals) are decisions, not formatting.
def _cosmetic_refusals() -> tuple[tuple[str, str, bool], ...]:
    """Return the (operation, message, exact) triples that never count toward a refusal hold."""
    from harness import board   # lazy: board imports this module's neighbours
    return (
        ("task-brief", _TASK_BRIEF_LIMIT_MESSAGE, True),
        ("status", board.STATUS_NOTE_REQUIRED_MESSAGE, True),
        ("status", "status note is ", False),
        ("offline", board.OFFLINE_NOTE_REQUIRED_MESSAGE, True),
        ("offline", "offline note is ", False),
    )


def _is_cosmetic_refusal(operation: str, error: str) -> bool:
    """Return whether error for operation matches one of the cosmetic-refusal messages.

    Return: whether this refusal is formatting-only and should never count
    toward a repeated-refusal hold.
    """
    text = error.strip()
    for name, message, exact in _cosmetic_refusals():
        if operation != name:
            continue
        if exact and text == message:
            return True
        if not exact and re.fullmatch(re.escape(message) + r"\d+ characters; the limit is \d+; shorten it and post again", text):
            return True
    return False


# Refusals whose own text already tells the agent the exact fix (a verdict correction with "To fix it:", the "Test changed:" line, the ledger
# wording list). Repeating one is the agent still typing, not a wedge: it never puts a task on hold or sends the owner a card (owner's order
# 2026-10-26: paperwork never holds a task).
_SELF_EXPLAINING_REFUSALS = (
    "To fix it:",
    "Test changed: <file> - <why",
    "Scenario Ledger simulation plan is invalid:",
    "its scenario ledger is not usable:",
)


def _names_its_own_fix(error: str) -> bool:
    """Return whether error already tells the agent its own exact fix, needing no escalation."""
    return any(marker in error for marker in _SELF_EXPLAINING_REFUSALS)


class CommandGateway:
    """Authenticate, authorize, serialize, and execute board CLI commands."""

    # Owner's order 2026-10-28: the third identical refusal is a harness defect, never a reason to stop the work (it used to be a
    # fifth refusal and froze the task behind a red hold).
    REFUSAL_HOLD_THRESHOLD = 3
    _pending_refusal_cards: set[tuple[str, str]] | None = None     # per instance once loaded; see _clear_refusal_card
    REFUSAL_WINDOW_SECONDS = 45 * 60.0

    def __init__(self, root: ProjectRoot, authority: SessionTokenAuthority):
        """Set up the gateway for the project at root, authenticating through authority.

        Return: none; the effect is initializing the nonce/command lock paths,
        served_ports, and the refusal-tracking state.
        """
        self.context = project_context(root)
        self.authority = authority
        self.directory = self.context.storage_path("control")
        self.nonce_path = self.directory / "board-command-nonces.json"
        self.lock_path = self.directory / ".board-command.lock"
        self.execution_lock_path = self.directory / ".board-command-execution.lock"
        self.thread_lock = _project_command_lock(authority.project_id)
        # Ports this worker itself serves; a screen check may never render them.
        self.served_ports: set[int] = set()
        self.nonce_thread_lock = _project_nonce_lock(authority.project_id)
        self._refusals: dict[tuple[str, str, str], list[float]] = {}
        self._refusal_holds: set[tuple[str, str, str]] = set()
        # (task, operation) of each unresolved refused-command card; None until first needed, then read from the stored
        # board so a card raised before a worker restart is cleared by a later success too (owner 2026-11-12)
        self._pending_refusal_cards: set[tuple[str, str]] | None = None

    def _track_refusal(self, identity, operation: str, error: str, arguments: Sequence[str] = ()) -> str:
        """A repeated identical refusal is a harness defect, not a reason to stop the work (owner's order 2026-10-28).

        The 2026-08-21 run repeated one refusal for four hours; the 2026-10-28 run asked for a review ten times behind a hidden ledger
        rule. From the third identical refusal the board records a defect (no hold on the task), wakes the CTO to fix it locally or hand
        the agent the exact workaround, and tells the agent to stop retrying. Returns the sentence to add to the refusal ("" before).
        """
        import time as _time
        if _is_cosmetic_refusal(operation, error) or _names_its_own_fix(error):
            # A formatting slip (a task brief or a status/offline note over its stated length, or an empty note): the refusal already
            # names the fix, so it is not a defect. Only these exact messages on these operations.
            return ""
        # The count and the "already reported" memory belong to one task: a later task refused for the same reason must escalate too.
        agent: dict[str, Any] = {}
        task = ""
        try:
            from harness import board
            state = board.snapshot(self.context)
            agent = next((
                value for value in (state.get("agents") or {}).values()
                if value.get("session_id") == identity.session_id
            ), None) or {}
            task = _refusal_task(state, agent, operation, arguments)
        except (OSError, ValueError):
            pass
        key = (task, operation, error[:160])
        stamp = _time.monotonic()
        window = [t for t in self._refusals.get(key, []) if stamp - t < self.REFUSAL_WINDOW_SECONDS]
        window.append(stamp)
        self._refusals[key] = window
        if len(window) < self.REFUSAL_HOLD_THRESHOLD:
            return ""
        told = (f" [This has been refused {len(window)} times for the same reason. It is logged as a harness defect and sent to the CTO, "
                "who will fix it or give you the exact workaround. Do not retry it. Post a status saying what you tried, then continue "
                "with other work or wait for the CTO.]")
        if len(window) > self.REFUSAL_HOLD_THRESHOLD:
            return told         # the same series: recorded at its third refusal; a new series after the window records again (2026-11-08)
        if task:
            try:
                from harness import board
                board.record_refusal_defect(self.context, task, operation, error, len(window), str(agent.get("role") or ""))
                if self._pending_refusal_cards is not None:
                    self._pending_refusal_cards.add((task, operation))
            except (OSError, ValueError):
                pass
        return told

    def _clear_refusal_card(self, identity, operation: str, arguments: Sequence[str]) -> None:
        """The same operation for the same task succeeded: close its refused-command card and forget the refusal counters, so three
        new refusals later raise a new card (owner 2026-11-12: a card must clear when its cause is fixed).

        A command that already succeeded is never reported as failed because of this: any failure to read or write the board is
        swallowed, and the card stays pending for the next success. Counters are dropped only after the card is closed."""
        try:
            from harness import board
            if self._pending_refusal_cards is None:
                self._pending_refusal_cards = board.open_refusal_cards(self.context)
            if not any(pending[1] == operation for pending in self._pending_refusal_cards):
                return
            state = board.snapshot(self.context)
            agent = next((
                value for value in (state.get("agents") or {}).values()
                if value.get("session_id") == identity.session_id
            ), None) or {}
            task = _refusal_task(state, agent, operation, arguments)
            if (task, operation) not in self._pending_refusal_cards:
                return                  # another task, or the same operation for no refused task: nothing to close
            board.close_refusal_card(self.context, task, operation)
            self._pending_refusal_cards.discard((task, operation))
            for key in [key for key in self._refusals if key[0] == task and key[1] == operation]:
                del self._refusals[key]
        except (OSError, ValueError):
            pass

    def _consume_nonce(self, session_id: str, nonce: int) -> None:
        """Record nonce as used for session_id, rejecting a duplicate or out-of-order value.

        Return: none; the effect is persisting the new highest nonce. Raises
        SurfaceReplayError when nonce is not strictly greater than the previous one.
        """
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.nonce_path.is_file():
            try:
                state = json.loads(self.nonce_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise SurfaceReplayError("command replay state is unavailable") from error
            if state.get("version") != NONCE_RECORD_VERSION or not isinstance(state.get("sessions"), dict):
                raise SurfaceReplayError("command replay state is unavailable")
        else:
            state = {"version": NONCE_RECORD_VERSION, "project_id": self.authority.project_id, "sessions": {}}
        if not hmac.compare_digest(str(state.get("project_id", "")), self.authority.project_id):
            raise SurfaceReplayError("command replay state belongs to another project")
        previous = int(state["sessions"].get(session_id, 0))
        if nonce <= previous:
            raise SurfaceReplayError("command nonce was duplicated or arrived out of order")
        state["sessions"][session_id] = nonce
        temporary = self.nonce_path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, self.nonce_path)

    def _validated_request(self, request: Any) -> tuple[int, str, list[str], dict[str, Any]]:
        """Validate the bounded wire shape of request and extract its fields.

        Return: the (nonce, operation, arguments, artifacts) tuple. Raises
        SurfaceProtocolError or SurfaceAuthorizationError when request fails any
        shape, size, or protected-argument check.
        """
        required = {"protocol", "nonce", "operation", "arguments"}
        if (
            not isinstance(request, dict) or not required.issubset(request)
            or set(request) - (required | {"artifacts"})
        ):
            raise SurfaceProtocolError("command request fields are invalid")
        if request.get("protocol") != PROTOCOL_VERSION:
            raise SurfaceProtocolError("board protocol version is incompatible")
        nonce = request.get("nonce")
        operation = request.get("operation")
        arguments = request.get("arguments")
        artifacts = request.get("artifacts", {})
        if isinstance(nonce, bool) or not isinstance(nonce, int) or nonce <= 0:
            raise SurfaceProtocolError("command nonce must be a positive integer")
        if not isinstance(operation, str) or operation not in ALL_BOARD_OPERATIONS:
            raise SurfaceAuthorizationError("board operation is not authorized")
        if not isinstance(arguments, list) or len(arguments) > MAX_COMMAND_ARGUMENTS:
            raise SurfaceProtocolError("command arguments are invalid")
        if any(not isinstance(item, str) or "\0" in item for item in arguments):
            raise SurfaceProtocolError("command arguments are invalid")
        if sum(len(item.encode("utf-8")) for item in arguments) > MAX_COMMAND_ARGUMENT_BYTES:
            raise SurfaceProtocolError("command arguments are too large")
        if not isinstance(artifacts, dict) or len(artifacts) > 1:
            raise SurfaceProtocolError("command artifacts are invalid")
        if not arguments or arguments[0] != operation:
            raise SurfaceProtocolError("command operation does not match arguments")
        for argument in arguments[1:]:
            option = argument.partition("=")[0]
            if option.startswith("--") and option not in PROTECTED_ARGUMENTS and any(
                protected.startswith(option) for protected in PROTECTED_ARGUMENTS
            ):
                raise SurfaceAuthorizationError("abbreviated protected arguments are not accepted")
        for forbidden in ("--root", "--data-root", "--workspace-root"):
            if _argument_value(arguments, forbidden) is not None:
                raise SurfaceAuthorizationError("client-supplied trusted roots are not accepted")
        return nonce, operation, list(arguments), dict(artifacts)

    def _authorized_arguments(self, identity: SessionIdentity, operation: str, arguments: list[str]) -> list[str]:
        """Check identity is authorized for operation and rewrite arguments with its own identity fields.

        Return: arguments with agent/task/session identity forced to identity's own
        values. Raises SurfaceAuthorizationError when operation is not permitted
        for identity's role, or a caller-supplied identity field disagrees.
        """
        roles = AUTHORIZATION_MATRIX.get(operation)
        if roles is None or identity.role not in roles:
            raise SurfaceAuthorizationError("board operation is not authorized for this session")
        if operation in RAW_PATH_OPERATIONS:
            raise SurfaceAuthorizationError("raw trusted-store paths are not accepted by the Projects command surface")

        if operation == "register":
            session = self.authority._session(identity.session_id)
            vendor = control.PROVIDERS.get(str(session.get("provider", "")).lower(), control.PROVIDERS["codex"])["vendor"]
            display = {"engineering": "Delivery Agent", "qa": "Independent Reviewer", "cto": "CTO"}[identity.role]
            initial_task = {"engineering": "AWAITING_OWNER_DIRECTION", "qa": "REVIEW_QUEUE", "cto": "GLOBAL_MONITOR"}[identity.role]
            canonical = [operation]
            for name, value in (
                ("--role", identity.role), ("--task", initial_task), ("--name", display),
                ("--vendor", vendor), ("--session-id", identity.session_id),
            ):
                canonical.extend((name, value))
            return canonical

        if operation in AGENT_ARGUMENT_OPERATIONS:
            if not identity.agent_id:
                raise SurfaceAuthorizationError("the authenticated session has no board agent")
            # A CLI hook (plumbing Stage 1) does not know its board agent id;
            # the session's own is filled in. A different id is still refused.
            arguments = _canonical_argument(
                arguments, IDENTITY_AGENT_ARGUMENT, identity.agent_id,
                required=operation != "hook-event",
            )
        claimed_session = _argument_value(arguments, IDENTITY_SESSION_ARGUMENT)
        if claimed_session is not None:
            raise SurfaceAuthorizationError("caller-supplied session identity is not accepted")
        if identity.role == "engineering" and operation in CURRENT_TASK_OPERATIONS:
            claimed_task = _argument_value(arguments, "--task")
            if claimed_task is not None and claimed_task != identity.task:
                raise SurfaceAuthorizationError("caller task does not match the authenticated session")
            if operation in {"record-finding", "claim-release-repair", "repin-final-review", "supersede-subtask"}:
                arguments = _canonical_argument(arguments, "--task", identity.task)
        if operation in {"screen-check", "screen-script"}:
            from urllib.parse import urlsplit
            try:
                port = urlsplit(_argument_value(arguments, "--url") or "").port
            except ValueError:
                port = None
            if port in self.served_ports:
                raise SurfaceAuthorizationError("a screen check cannot render the harness's own board")
        if operation == "repin-final-review":
            if _argument_value(arguments, "--repo") is not None:
                raise SurfaceAuthorizationError("client-supplied repository paths are not accepted")
            task = _argument_value(arguments, "--task") or identity.task
            from harness import board
            repository = str(board.snapshot(self.context).get("task_repositories", {}).get(task, ""))
            if not repository:
                raise SurfaceAuthorizationError("the task has no board-derived repository")
            arguments = [*arguments, "--repo", repository]

        return arguments

    def _validated_artifacts(
        self, operation: str, arguments: list[str], artifacts: dict[str, Any],
    ) -> dict[str, dict[str, Any]]:
        """Validate artifacts against operation's upload specification and decode their bytes.

        arguments supplies the upload marker argument that must reference each
        artifact field. Return: a dict mapping field to its decoded payload and
        metadata. Raises SurfaceProtocolError or SurfaceAuthorizationError when
        shape, size, hash, encoding, or media type checks fail.
        """
        specification = UPLOAD_ARGUMENTS.get(operation)
        if not specification:
            if artifacts:
                raise SurfaceAuthorizationError("this board operation does not accept artifact bytes")
            return {}
        option, field, required = specification
        marker = _argument_value(arguments, option)
        if marker is None:
            if required:
                raise SurfaceProtocolError(f"{option} is required")
            if artifacts:
                raise SurfaceProtocolError("unexpected artifact bytes")
            return {}
        if marker != f"upload:{field}":
            raise SurfaceAuthorizationError("agent paths are not accepted by the artifact ingestion surface")
        if set(artifacts) != {field}:
            raise SurfaceProtocolError("artifact field does not match the command")
        metadata = artifacts[field]
        if not isinstance(metadata, dict) or set(metadata) != {"content", "length", "sha256", "media_type"}:
            raise SurfaceProtocolError("artifact metadata is invalid")
        content = metadata.get("content")
        length = metadata.get("length")
        digest = metadata.get("sha256")
        media_type = metadata.get("media_type")
        if not isinstance(content, str) or len(content) > MAX_ARTIFACT_WIRE_BYTES:
            raise SurfaceProtocolError("artifact payload is too large")
        if isinstance(length, bool) or not isinstance(length, int) or length < 0 or length > MAX_ARTIFACT_BYTES:
            raise SurfaceProtocolError("artifact length is invalid")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SurfaceProtocolError("artifact hash is invalid")
        expected_media_type = "text/markdown" if "ledger" in field else "text/plain"
        if media_type != expected_media_type:
            raise SurfaceProtocolError("artifact media type is invalid")
        try:
            payload = base64.b64decode(content, validate=True)
        except (ValueError, binascii.Error) as error:
            raise SurfaceProtocolError("artifact payload is not valid base64") from error
        if len(payload) != length:
            raise SurfaceProtocolError("artifact length does not match its bytes")
        actual = hashlib.sha256(payload).hexdigest()
        if not hmac.compare_digest(actual, digest):
            raise SurfaceProtocolError("artifact hash does not match its bytes")
        try:
            payload.decode("utf-8")
        except UnicodeDecodeError as error:
            raise SurfaceProtocolError("artifact must be valid UTF-8") from error
        return {field: {"payload": payload, "length": length, "sha256": digest, "media_type": media_type, "option": option}}

    @staticmethod
    def _write_new_file(path: Path, payload: bytes) -> None:
        """Atomically create path with payload's bytes, refusing to overwrite an existing file.

        Return: none; the effect is writing a new regular file at path with mode
        0o600. Raises SurfaceProtocolError when path already exists.
        """
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(path.parent, 0o700)
        if os.path.lexists(path):
            raise SurfaceProtocolError("artifact destination already exists")
        temporary = path.with_name(path.name + f".tmp-{secrets.token_hex(6)}")
        try:
            descriptor = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            try:
                offset = 0
                while offset < len(payload):
                    written = os.write(descriptor, payload[offset:])
                    if written <= 0:
                        raise OSError("artifact write made no progress")
                    offset += written
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            try:
                os.link(temporary, path, follow_symlinks=False)
            except FileExistsError as error:
                raise SurfaceProtocolError("artifact destination already exists") from error
            temporary.unlink()
        except Exception:
            if os.path.lexists(temporary):
                temporary.unlink()
            raise

    def _store_artifacts(
        self, identity: SessionIdentity, operation: str, nonce: int,
        artifacts: dict[str, dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        """Persist each decoded entry in artifacts as a payload file plus a manifest, scoped to identity's session.

        operation and nonce are recorded in each manifest for provenance. Return:
        a dict mapping field to its stored metadata, including the files' paths
        and a derived artifact_id. On any failure, the partial writes are cleaned up.
        """
        stored: dict[str, dict[str, Any]] = {}
        session_label = hashlib.sha256(identity.session_id.encode("utf-8")).hexdigest()[:20]
        directory = self.context.storage_path("evidence", "uploads", session_label)
        try:
            for field, metadata in artifacts.items():
                suffix = ".md" if "ledger" in field else ".txt"
                stem = f"{nonce}-{field}-{metadata['sha256']}"
                payload_path = directory / f"{stem}{suffix}"
                manifest_path = directory / f"{stem}.json"
                stored[field] = {
                    **metadata,
                    "path": payload_path,
                    "manifest_path": manifest_path,
                    "created_paths": [],
                    "artifact_id": hashlib.sha256(
                        f"{identity.project_id}\0{identity.session_id}\0{nonce}\0{field}\0{metadata['sha256']}".encode("utf-8")
                    ).hexdigest(),
                }
                self._write_new_file(payload_path, metadata["payload"])
                stored[field]["created_paths"].append(payload_path)
                manifest = {
                    "version": 1,
                    "project_id": identity.project_id,
                    "session_id": identity.session_id,
                    "agent_id": identity.agent_id,
                    "task": identity.task,
                    "operation": operation,
                    "nonce": nonce,
                    "field": field,
                    "sha256": metadata["sha256"],
                    "byte_count": metadata["length"],
                    "media_type": metadata["media_type"],
                    "stored_at": _now(),
                }
                self._write_new_file(
                    manifest_path,
                    (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
                )
                stored[field]["created_paths"].append(manifest_path)
        except Exception:
            self._cleanup_artifacts(stored)
            raise
        return stored

    @staticmethod
    def _cleanup_artifacts(stored: dict[str, dict[str, Any]]) -> None:
        """Remove every file previously written for stored's artifacts, in reverse order.

        Return: none; the effect is deleting each created_paths entry that still exists.
        """
        for metadata in stored.values():
            for path in reversed(metadata.get("created_paths", [])):
                if isinstance(path, Path) and os.path.lexists(path):
                    path.unlink()

    @staticmethod
    def _artifact_arguments(
        arguments: list[str], stored: dict[str, dict[str, Any]],
    ) -> list[str]:
        """Replace each upload marker in arguments with the on-disk path of its stored artifact.

        Return: the rewritten arguments list, ready for board.main.
        """
        result = list(arguments)
        for metadata in stored.values():
            result = [*_without_argument(result, metadata["option"]), metadata["option"], str(metadata["path"])]
        return result

    def execute(self, token: str, request: Any) -> dict[str, Any]:
        """Authenticate token, authorize and run request's board operation, and return its output.

        Return: a dict with the sanitized board result, the authenticated
        identity, and a summary of any stored artifacts. Raises a Surface* error
        when authentication, authorization, replay protection, or execution fails.
        """
        started_at = control.now()   # when the agent's CLI sent this command (2026-11-21: proof it was signed in then)
        nonce, operation, arguments, raw_artifacts = self._validated_request(request)
        # Authentication, replay protection, and byte ingestion are one short
        # transaction. Do not hold the long-command serialization lock here:
        # Reviewer authoring and board polls must remain responsive while
        # request-review executes its certified suite.
        with self.nonce_thread_lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            with self.lock_path.open("a+", encoding="utf-8") as file_lock:
                fcntl.flock(file_lock.fileno(), fcntl.LOCK_EX)
                try:
                    identity = self.authority.authenticate(token)
                    if any(token in argument for argument in arguments):
                        raise SurfaceAuthorizationError("session credentials are not accepted as command data")
                    arguments = self._authorized_arguments(identity, operation, arguments)
                    artifacts = self._validated_artifacts(operation, arguments, raw_artifacts)
                    self._consume_nonce(identity.session_id, nonce)
                    stored = self._store_artifacts(identity, operation, nonce, artifacts)
                finally:
                    fcntl.flock(file_lock.fileno(), fcntl.LOCK_UN)
        recorded = False     # a command that ran and succeeded may have recorded the stored evidence: it stays even when its
        try:                 # answer cannot be read (2026-11-04: deleting it then left a review nobody could claim)
            execution_arguments = self._artifact_arguments(arguments, stored)
            running_key = (self.authority.project_id, identity.session_id, operation) if operation in LONG_BOARD_OPERATIONS else None
            if running_key is not None:
                with _PROJECT_COMMAND_LOCKS_GUARD:
                    earlier = _RUNNING_LONG_COMMANDS.get(running_key)
                    if earlier is not None:
                        earlier["asked_again"] = True
                    else:
                        _RUNNING_LONG_COMMANDS[running_key] = {"since": started_at, "clock": time.monotonic(), "asked_again": False}
                if earlier is not None:
                    # The agent stopped waiting and sent the command again: a plain answer at once, never a second run queued behind
                    # the first and never "busy". Not a counted refusal (nothing is wrong with the command).
                    raise SurfaceProtocolError(STILL_RUNNING.format(operation=operation, since=str(earlier["since"])[11:16]))
            try:
                if operation in CONCURRENT_BOARD_OPERATIONS:
                    output = self._execute_concurrent(operation, execution_arguments)
                elif operation in SHORT_BOARD_OPERATIONS:
                    output = self._execute_serialized(execution_arguments)
                else:
                    try:
                        with self.thread_lock:
                            with self.execution_lock_path.open("a+", encoding="utf-8") as execution_lock:
                                fcntl.flock(execution_lock.fileno(), fcntl.LOCK_EX)
                                try:
                                    output = self._execute_serialized(execution_arguments)
                                finally:
                                    fcntl.flock(execution_lock.fileno(), fcntl.LOCK_UN)
                    finally:
                        if running_key is not None:
                            self._long_command_ended(running_key, identity.session_id, operation)
            except _GarbledAnswer:
                recorded = True       # the board finished (exit 0); only its answer was unreadable
                raise
            except SurfaceProtocolError as refusal:
                told = self._track_refusal(identity, operation, str(refusal), arguments)
                if told:
                    raise SurfaceProtocolError(str(refusal) + told) from refusal
                raise
            recorded = True
            self._clear_refusal_card(identity, operation, arguments)
            if operation != "hook-event":   # a CLI's local hooks run even when it is signed out: not proof of a working model
                try:   # live board activity outranks a screen read as signed out; never fails a command that succeeded
                    control.clear_sign_in_after_board_call(self.context, identity.session_id, started_at)
                except (OSError, ValueError, TypeError, KeyError):
                    pass
            return {
                "result": _sanitized_value(output, self.context),
                "identity": identity.public(),
                "artifacts": {
                    field: {
                        "artifact_id": metadata["artifact_id"],
                        "sha256": metadata["sha256"],
                        "byte_count": metadata["length"],
                        "media_type": metadata["media_type"],
                    }
                    for field, metadata in stored.items()
                },
            }
        finally:
            if stored and not recorded:
                self._cleanup_artifacts(stored)

    def _long_command_ended(self, running_key: tuple[str, str, str], session_id: str, operation: str) -> None:
        """A long command left the board: forget it, and tell its agent when the agent is no longer waiting for the answer
        (it asked again meanwhile, or the run outlived the agent's own wait). Never fails the command."""
        with _PROJECT_COMMAND_LOCKS_GUARD:
            entry = _RUNNING_LONG_COMMANDS.pop(running_key, None) or {}
        if not (entry.get("asked_again") or time.monotonic() - float(entry.get("clock") or time.monotonic()) >= LONG_COMMAND_CLIENT_SECONDS):
            return
        try:
            control.enqueue_instruction(self.context, session_id, RUN_ENDED.format(operation=operation), source="run-ended")
        except (OSError, ValueError):
            pass   # the terminal is gone or the project is paused: the next poll or resume carries the work on

    def _execute_serialized(self, arguments: list[str]) -> Any:
        """Run board.main with arguments under the long-command serialization path.

        Return: the parsed JSON result of the board command. Raises
        SurfaceProtocolError when the command fails or returns invalid JSON.
        """
        from harness import board

        with _without_client_environment(), _captured_output() as (stdout, stderr):
            try:
                return_code = board.main([*context_cli_arguments(self.context), *arguments])
            except SystemExit as error:
                return_code = int(error.code or 0)
        if return_code != 0:
            message = stderr.getvalue().strip() or "board command failed"
            raise SurfaceProtocolError(
                _sanitized_text(message.removeprefix("error: ").strip(), self.context)
            )
        try:
            return json.loads(stdout.getvalue())
        except json.JSONDecodeError as error:
            raise _GarbledAnswer("board command returned an invalid response") from error

    def _execute_concurrent(self, operation: str, arguments: list[str]) -> Any:
        """Run the small staged-authoring surface without global command contention."""
        from harness import board

        if operation == "screen-check":
            agent_id, url, expect, machine = _screen_check_arguments(arguments)
            try:
                return board.screen_check(self.context, agent_id, url, expect, **({"machine": True} if machine else {}))
            except ValueError as error:
                # The serialised path turned every board refusal into this; keep it.
                raise SurfaceProtocolError(
                    _sanitized_text(str(error).removeprefix("error: ").strip(), self.context)
                ) from error
        if operation == "screen-script":
            agent_id, url, steps, machine = _screen_check_arguments(arguments, "--steps")
            try:
                return board.screen_script(self.context, agent_id, url, steps, **({"machine": True} if machine else {}))
            except ValueError as error:
                raise SurfaceProtocolError(
                    _sanitized_text(str(error).removeprefix("error: ").strip(), self.context)
                ) from error
        agent_id, request_id, intents, amendment = _concurrent_arguments(
            operation, arguments,
        )
        if operation == "run-walk":
            try:
                return _sanitized_value(board.run_walk(self.context, agent_id, _argument_value(arguments, "--criterion") or ""), self.context)
            except ValueError as error:
                raise SurfaceProtocolError(_sanitized_text(str(error).strip(), self.context)) from error
        if operation == "poll":
            return board.poll(self.context, agent_id)
        if operation == "reserve-qa":
            return board.reserve_qa(self.context, agent_id, request_id)
        if operation == "review-brief":
            return board.review_brief(self.context, request_id, agent_id)
        if operation == "review-intents":
            return board.record_review_intents(
                self.context, agent_id, request_id, intents,
                amendment=amendment,
            )
        raise SurfaceProtocolError("concurrent board operation is not supported")
