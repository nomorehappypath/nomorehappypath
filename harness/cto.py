#!/usr/bin/env python3
# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""CTO checks for board hygiene and user-test readiness.

The CTO does not implement or QA work. It verifies that a task has a passed QA
cycle, a complete Scenario Ledger, a clean main checkout, and an explicit
release candidate before it may be presented to the product owner.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness import (
    agent_confinement,
    accepted_bytes, board, browser_acceptance, certified_execution, child_process, contract, execution_identity, git_broker, git_process,
    lifecycle, runtime_probe, test_machine, review_rounds,
)
from harness.project_context import add_context_arguments, context_from_args, project_context

HEALTH_COMMAND_TIMEOUT_SECONDS = 3600


def _requests_for_task(state: dict[str, Any], task: str) -> list[dict[str, Any]]:
    """Return every QA/review request for task found in state.

    Combines the active, archived, and legacy-indexed request records (de-
    duplicated by id), filters to those matching task, and sorts them by
    stage then cycle.
    """
    active = list(state.get("qa_requests", {}).values())
    archived = [entry["value"] for entry in state.get("archive", []) if entry.get("kind") == "qa_request"]
    known = {value.get("id") for value in active + archived}
    indexed = [value for value in state.get("qa_request_index", {}).values() if value.get("id") not in known]
    return sorted([r for r in active + archived + indexed if r.get("task") == task], key=lambda r: (r.get("stage", board.DEVELOPMENT_QA), int(r["cycle"])))


def ledger_complete(path: Path) -> tuple[bool, list[str]]:
    """Use the board's PASS rule at the final CTO gate as well."""
    return contract.scenario_ledger_complete(path)


_SCOPE_STOPWORDS = {
    "about", "after", "also", "been", "before", "being", "from", "have",
    "into", "must", "only", "that", "their", "then", "this", "through",
    "with", "your", "task", "make", "sure", "will", "when", "where",
    "build", "create", "develop", "deliver", "implement", "provide", "ship",
    "support", "ensure", "allow", "need", "needs", "want", "wanted", "please",
    "review", "check", "verify", "test", "testing",
    # Scheduling/filler words describe emphasis or cadence, not a product
    # capability.  Treating them as scope made faithful PM paraphrases fail.
    "time", "times", "every", "each", "always",
}


def _scope_stem(term: str) -> str:
    """Return a conservative comparison stem for owner-scope words.

    This is deliberately not fuzzy matching: only common English plural and
    verb suffixes are normalized.  A terse confirmation such as "approved as
    discussed" may therefore still fail the audit; confirmations must retain
    the owner's actual capabilities.
    """
    value = term.lower()
    if len(value) > 4 and value.endswith("ies"):
        value = value[:-3] + "y"
    elif len(value) > 4 and value.endswith(("sses", "shes", "ches", "xes", "zes")):
        value = value[:-2]
    elif len(value) > 3 and value.endswith("s") and not value.endswith(("ss", "us", "is")):
        value = value[:-1]
    if len(value) > 5 and value.endswith("ing"):
        value = value[:-3]
        if len(value) > 2 and value[-1] == value[-2] and value[-1] not in "aeiou":
            value = value[:-1]
    elif len(value) > 4 and value.endswith("ied"):
        value = value[:-3] + "y"
    elif len(value) > 4 and value.endswith("ed"):
        value = value[:-2]
        if len(value) > 2 and value[-1] == value[-2] and value[-1] not in "aeiou":
            value = value[:-1]
    # Match silent-e verbs deterministically: create/created, use/used.
    if len(value) > 3 and value.endswith("e"):
        value = value[:-1]
    return value


_SCOPE_STOPWORD_STEMS = {_scope_stem(term) for term in _SCOPE_STOPWORDS}


def _scope_terms(text: str) -> set[str]:
    """Return the set of normalized scope-word stems extracted from text.

    Lowercases and tokenizes text, stems each token with _scope_stem, and
    drops short tokens and known stopword stems so only meaningful
    capability words remain.
    """
    return {
        stem for term in re.findall(r"[a-z0-9]+", contract.normalize_owner_direction(text).lower())
        if len(term) > 3
        for stem in [_scope_stem(term)]
        if len(stem) > 2 and stem not in _SCOPE_STOPWORD_STEMS
    }


def _git_output(repo: Path, *args: str) -> str:
    """Run `git` with args inside repo and return its trimmed stdout.

    Return an empty string when the git invocation exits non-zero, so
    callers can treat any failure as "no output" without raising.
    """
    result = git_process.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def _status_paths(repo: Path) -> list[str]:
    """Every path the working tree reports as changed, both endpoints of a rename, exact (NUL form).

    Strict on purpose: release-blocking checks use it, so the app's own .harness files stay visible
    here. Diagnostics that only display the list filter them at the call site.
    """
    result = git_process.run(
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=repo, capture_output=True, text=True,
    )
    if result.returncode != 0:
        return []
    return sorted({path for _code, paths in git_broker.porcelain_entries(result.stdout) for path in paths})


def _is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    """Return whether ancestor is a git ancestor of descendant in repo.

    Uses `git merge-base --is-ancestor`; returns False immediately when
    either ancestor or descendant is empty, without running git at all.
    """
    if not ancestor or not descendant:
        return False
    result = git_process.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=repo, capture_output=True, text=True,
    )
    return result.returncode == 0


def _changed_paths(repo: Path, base: str, candidate: str) -> list[str]:
    """Return the sorted file paths changed between base and candidate in repo.

    Runs a name-only git diff of base..candidate; returns an empty list when
    the git command fails instead of raising.
    """
    result = git_process.run(
        ["git", *accepted_bytes.name_only_arguments(f"{base}..{candidate}")],
        cwd=repo, capture_output=True, text=True,
    )
    if result.returncode != 0:
        return []
    return sorted(line for line in result.stdout.splitlines() if line)


def _runtime_verification_policy(
    *, broker_governed: bool, runtime_candidate_changed: bool,
) -> dict[str, bool]:
    """Keep candidate and deployed-runtime phases bound to the correct project."""
    gate_required = bool(runtime_candidate_changed and not broker_governed)
    return {
        "runtime_candidate_changed": bool(runtime_candidate_changed),
        "runtime_gate_required": gate_required,
        "runtime_verification_deferred_to_target_acceptance": bool(
            runtime_candidate_changed and broker_governed
        ),
        "runtime_verification_scope_correct": not (
            broker_governed and gate_required
        ),
    }


def _task_lineage(state: dict[str, Any], task: str, developers: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve replacement endpoints without treating historical sources as owners."""
    by_id = {agent["id"]: agent for agent in developers}
    superseded: set[str] = set()
    invalid: list[str] = []
    edges = list(state.get("task_lineage", {}).get(task, []))
    if not edges:
        edges = [event for event in state.get("events", []) if event.get("kind") == "task_resumed" and event.get("task") == task]
    for edge in edges:
        source_id = str(edge.get("source_agent_id", ""))
        target_id = str(edge.get("agent_id", ""))
        if not source_id or source_id not in by_id or target_id not in by_id or source_id == target_id:
            invalid.append(f"invalid replacement lineage {source_id}->{target_id}")
            continue
        superseded.add(source_id)
    endpoints = [agent for agent in developers if agent["id"] not in superseded]
    active = [agent for agent in developers if agent.get("active")]
    live_superseded = [agent["id"] for agent in active if agent["id"] in superseded]
    duplicate_active = len(active) > 1 or bool(live_superseded)
    return {
        "endpoints": endpoints,
        "superseded": sorted(superseded),
        "active": [agent["id"] for agent in active],
        "live_superseded": live_superseded,
        "duplicate_active": duplicate_active,
        "invalid": invalid,
    }


REOPENING_EVENTS = frozenset({
    "qa_requested", "independent_review_requested", "task_resumed",
    "owner_release_decision_recorded", "task_cancelled",
})


def readiness(checks: dict[str, Any], required: set[str]) -> tuple[bool, list[str]]:
    """(ready_for_owner_test, advisory_failures): ready when every required PRODUCT check passed; a failed process check
    (board.PROCESS_RELEASE_CHECKS) is listed, never a reason to hold (owner 2026-11-20: only bugs stop a release)."""
    product = set(required) - board.PROCESS_RELEASE_CHECKS
    advisory = sorted(key for key in set(required) & board.PROCESS_RELEASE_CHECKS if checks.get(key) is not True)
    return all(checks.get(key) is True for key in product), advisory


def _delivery_completed(state: dict[str, Any], task: str, agent: dict[str, Any]) -> bool:
    """A Delivery is complete when it says so, or when its recorded completion stands.

    2026-09-28: a review PASS recorded after Delivery completed set its status
    back to "independent_review_passed"; Delivery had ended, so no one set
    "done" again and the owner never got Accept. The board no longer does that
    (qa_result), and a board already in that state is read truthfully here: a
    stopped Delivery whose last `development_complete` was followed only by
    passing reviews has completed. Anything that reopens the work does not.
    """
    if agent.get("status") == "done":
        return True
    if agent.get("active") or agent.get("status") not in {"independent_review_passed", "development_qa_passed"}:
        return False
    events = [event for event in state.get("events", []) if event.get("task") == task]
    completions = [
        int(event.get("sequence") or 0) for event in events
        if event.get("kind") == "development_complete" and event.get("agent_id") == agent.get("id")
    ]
    if not completions:
        return False
    after = [event for event in events if int(event.get("sequence") or 0) > max(completions)]
    return not any(
        event.get("kind") in REOPENING_EVENTS
        or (event.get("kind") == "qa_result" and event.get("result") != "passed")
        for event in after
    )


def _coordinator_recorded_checks(root: Path, task: str, reviewed_commit: str) -> dict[str, Any]:
    """The release coordinator's trusted record for this exact commit, or {}.

    Read ONLY from the manager-owned store that no managed agent can write
    (`project_registry.trusted_project_store`). The human-readable copy under
    board/evidence is never consulted: the data root is in every agent's write
    grant, and a forged record there must not clear a release gate.
    """
    if not task or not reviewed_commit:
        return {}
    from harness import project_registry
    try:
        name = project_registry.trusted_record_name(task)
    except ValueError:
        return {}
    store = project_registry.trusted_project_store(root)
    if store is None:
        return {}
    path = store / name
    if store.is_symlink() or path.is_symlink() or path.resolve().parent != store.resolve():
        return {}
    try:
        recorded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(recorded, dict) or str(recorded.get("reviewed_commit") or "") != reviewed_commit:
        return {}
    return recorded


def _task_artifact_gate(root: Path, task: str, repo: Path, latest_review: dict[str, Any] | None, execute_health: bool, health_command: str, *, check_remote: bool = True) -> dict[str, Any]:
    """Verify the independently reviewed commit in a disposable Git checkout.

    The shared checkout may contain another task's work. Only files recorded in
    the reviewed task artifact are release-blocking; the tested artifact itself
    must still be the exact pushed commit and health runs with Git metadata.
    """
    artifact_started_at = lifecycle.now()
    reviewed_commit = str((latest_review or {}).get("reviewed_commit", ""))
    # Reviews saved before 2026-10-16 hold Git-quoted names for unusual filenames; decode so they still match.
    reviewed_files = sorted({git_broker.git_unquote(str(path)) for path in ((latest_review or {}).get("reviewed_files", []) or [])})
    repins = list((latest_review or {}).get("review_repins", []) or [])
    head = _git_output(repo, "rev-parse", "HEAD")
    branch = _git_output(repo, "branch", "--show-current")
    status_paths = _status_paths(repo)
    remote_line = _git_output(repo, "ls-remote", "origin", "refs/heads/main") if check_remote else ""
    remote_commit = remote_line.split()[0] if remote_line else ""
    exact_commit = bool(reviewed_commit and head and reviewed_commit == head)
    repin_verified = True
    if repins:
        repin = repins[-1]
        try:
            source_commit, source_tree = board._git_commit_and_tree(repo, str(repin.get("from_commit", "")))
            target_commit, target_tree = board._git_commit_and_tree(repo, str(repin.get("to_commit", "")))
            repin_verified = bool(
                repin.get("board_verified") is True
                and repin.get("verified_by")
                and source_commit == repin.get("from_commit")
                and target_commit == reviewed_commit == repin.get("to_commit")
                and source_tree == target_tree == repin.get("tree_hash")
            )
        except git_process.GitTimeout:
            raise
        except ValueError:
            repin_verified = False
    pushed = bool(head and remote_commit and head == remote_commit)
    uncommitted_task_files = sorted(set(status_paths).intersection(reviewed_files))
    archive_verified = False
    health_verified = False
    health_output = ""
    archive_error = ""
    health_measurement: dict[str, Any] = {}
    if exact_commit:
        try:
            with tempfile.TemporaryDirectory(prefix=f"harness-release-{task}-") as temporary:
                checkout = Path(temporary) / "checkout"
                broker = git_broker.GitBroker(
                    git_broker.context_for_repository(root, repo),
                )
                materialized = broker.materialize_readonly_candidate(
                    repo, reviewed_commit, checkout,
                )
                cloned = materialized["clone"]
                detached = materialized["checkout"]
                if not materialized["ok"]:
                    failed = detached or cloned
                    archive_error = failed.stderr.strip()[-1000:]
                else:
                    checkout_head = _git_output(checkout, "rev-parse", "HEAD")
                    checkout_tree = _git_output(checkout, "rev-parse", "HEAD^{tree}")
                    reviewed_tree = _git_output(repo, "rev-parse", f"{reviewed_commit}^{{tree}}")
                    archive_verified = bool(
                        checkout_head == reviewed_commit
                        and checkout_tree and checkout_tree == reviewed_tree
                        and not _status_paths(checkout)
                    )
                    if not archive_verified:
                        archive_error = "disposable Git checkout identity mismatch"
                    if execute_health and health_command:
                        health_started_at = lifecycle.now()
                        # Security scan finding 2: the agent-authored health
                        # command runs inside the agent's own write limits.
                        health_environment = child_process.with_live_board(child_process.execution_environment(), root)
                        health_code, health_text, health_timed_out = child_process.run_bounded(
                            agent_confinement.confine_agent_command(
                                ["/bin/sh", "-c", health_command], root,
                                claude_config_dir=health_environment.get("CLAUDE_CONFIG_DIR") or None),
                            cwd=checkout, env=health_environment, timeout=HEALTH_COMMAND_TIMEOUT_SECONDS,
                        )
                        if health_timed_out:
                            health_text = (
                                f"the health command did not finish within {HEALTH_COMMAND_TIMEOUT_SECONDS} seconds and was stopped "
                                "with everything it started; it must not wait for input, a provider or a child process | " + health_text
                            )
                        health_output = health_text[-2000:]
                        health_verified = health_code == 0 and not health_timed_out
                        health_measurement = lifecycle.command_measurement(
                            health_command, health_started_at, lifecycle.now(),
                            exit_code=health_code,
                        )
        except git_process.GitTimeout:
            raise
        except (OSError, git_broker.BrokerError) as error:
            archive_error = str(error)
    archive_source = "disposable-checkout" if archive_verified else ""
    archive_note = ""
    if exact_commit and not archive_verified:
        # 2026-09-25 defect #12: inside the CTO's own sandbox the broker's
        # nested sandbox wrapper is refused, so this step always failed there,
        # although the Python release coordinator had already verified the
        # same commit outside any agent sandbox. That record is the
        # authoritative out-of-sandbox check; reuse it for the exact commit.
        recorded = _coordinator_recorded_checks(root, task, reviewed_commit)
        if recorded.get("artifact_archive_verified") is True and recorded.get("artifact_commit_exact") is True:
            archive_verified = True
            archive_source = "release-coordinator"
            archive_note = (
                "the disposable checkout could not be made here"
                + (f" ({archive_error[-300:]})" if archive_error else "")
                + "; reusing the release coordinator's verified record for this exact commit"
            )
            if execute_health and not health_verified and recorded.get("artifact_health_verified") is True:
                health_verified = True
                health_output = str(recorded.get("artifact_health_output") or "")
    artifact_finished_at = lifecycle.now()
    return {
        "reviewed_commit": reviewed_commit,
        "reviewed_files": reviewed_files,
        "head_commit": head,
        "branch": branch,
        "remote_main_commit": remote_commit,
        "artifact_commit_exact": exact_commit,
        "review_repin_verified": repin_verified,
        "artifact_commit_pushed": pushed,
        "artifact_archive_verified": archive_verified,
        "artifact_archive_source": archive_source,
        "artifact_archive_note": archive_note,
        "artifact_health_verified": health_verified,
        "artifact_archive_error": archive_error,
        "artifact_health_output": health_output,
        "shared_worktree_dirty_files": [path for path in status_paths if not board._harness_owned_path(path)],
        "uncommitted_task_artifact_files": uncommitted_task_files,
        "task_artifact_clean": not uncommitted_task_files,
        "task_artifact_release_verified": bool(exact_commit and repin_verified and (pushed or not check_remote) and archive_verified and not uncommitted_task_files),
        "lifecycle": {
            "artifact_materialization": lifecycle.phase(artifact_started_at, artifact_finished_at),
            **({"health": health_measurement} if health_measurement else {}),
        },
        "command_executions": [health_measurement] if health_measurement else [],
    }


def _clean_process_audit(root: Path, entry: dict[str, Any]) -> bool:
    """Verify entry's recorded process-audit file is clean and authentic.

    Resolves the process_audit manifest attached to entry, confirms its
    path lives under root's execution-audits directory and its bytes match
    the recorded sha256, then checks the audit contents for problems,
    timeouts, forbidden browser descendants, and new keychain/permission
    prompts. Return True only when every one of those checks passes.
    """
    manifest = (entry.get("metadata") or {}).get("process_audit") or {}
    path_value = str(manifest.get("path") or "")
    expected = str(manifest.get("sha256") or "")
    if not path_value or len(expected) != 64:
        return False
    try:
        path = Path(path_value).resolve()
        audit_root = (board.board_dir(root) / "execution-audits").resolve()
        if not path.is_relative_to(audit_root):
            return False
        payload = path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != expected:
            return False
        audit = json.loads(payload)
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    return bool(
        isinstance(audit, dict)
        and not audit.get("problems")
        and not audit.get("timed_out")
        and not audit.get("forbidden_owner_browser_descendants")
        and not audit.get("new_keychain_or_permission_prompts")
        and audit.get("default_handlers_unchanged") is True
    )


def _certified_delivery_health(
    root: Path, request: dict[str, Any] | None,
) -> dict[str, Any]:
    """Verify and reuse the exact final Delivery full-suite certification."""
    failed = {
        "verified": False, "source": "", "output": "", "measurement": {},
    }
    if not request or not (
        request.get("phase") == "final_acceptance"
        and request.get("test_scope") == "full"
        and request.get("delivery_state") == "passed"
        # the owner's waiver for this exact candidate counts as its PASS; Delivery's certified suite is the same bytes either way
        and (request.get("status") == "passed" or board.review_counts_as_passed(board.snapshot(root), request))
    ):
        return failed
    command = str(request.get("unit_test_command") or "").strip()
    if not command:
        return failed
    try:
        argv = shlex.split(command, posix=True)
    except ValueError:
        return failed
    artifacts = request.get("certified_artifacts") or {}
    delivery_ledger = artifacts.get("delivery_ledger") or {}
    ledger_sha256 = str(request.get("ledger_sha256") or "")
    contract_sha256 = str((request.get("contract_revision") or {}).get("sha256") or "")
    environment_sha256 = str((request.get("environment_identity") or {}).get("sha256") or "")
    commit = str(request.get("reviewed_commit") or "")
    tree = str(request.get("reviewed_tree_hash") or "")
    try:
        certified_ledger = Path(str(delivery_ledger.get("path") or ""))
        if not (
            commit and tree and contract_sha256 and environment_sha256
            and delivery_ledger.get("sha256") == ledger_sha256
            and certified_ledger.is_file()
            and hashlib.sha256(certified_ledger.read_bytes()).hexdigest() == ledger_sha256
        ):
            return failed
    except OSError:
        return failed
    candidate = execution_identity.run_candidate_identity(commit, tree)
    expected_gate = (
        f"{request.get('phase', '')}:{request.get('subtask', '')}:"
        f"{request.get('chunk', '')}"
    )
    unit_rows = [
        row for row in request.get("command_executions", [])
        if row.get("kind") == "unit_test" and int(row.get("exit_code", 1)) == 0
        and row.get("execution_identity") and row.get("execution_record_id")
    ]
    if len(unit_rows) != 1:
        return failed
    measurement = unit_rows[0]
    try:
        entry = execution_identity.certified_success(
            root, str(measurement["execution_identity"]),
            str(measurement["execution_record_id"]),
        )
        fields = entry["identity_fields"]
        if not (
            fields.get("candidate_sha256") == candidate["sha256"]
            and fields.get("argv") == argv
            and fields.get("cwd") == "."
            and fields.get("environment_sha256") == environment_sha256
            and fields.get("machine") == test_machine.stamp_for_command_or_none(root, argv)
            and fields.get("role") == "delivery"
            and fields.get("gate") == expected_gate
            and int(fields.get("policy_version", 0)) in execution_identity.accepted_success_policy_versions()
            and _clean_process_audit(root, entry)
        ):
            return failed
        output = execution_identity.load_output(entry)
    except (KeyError, TypeError, ValueError):
        return failed
    count = certified_execution.executed_test_count(output)
    if not count or count < 1:
        return failed
    if browser_acceptance.blocked_note(output):
        return failed   # a reported browser failure is never release health (review r2 B3)
    if certified_execution.final_check_problem(output):
        return failed   # a stored run whose own final check did not pass is never release health
    return {
        "verified": True,
        "source": "certified_delivery_full_suite",
        "output": output[-2000:],
        "measurement": {
            **measurement,
            "cache_decision": "exact_success_reused_for_release_health",
            "kind": "release_health_reuse",
        },
    }


def _matching_certified_delivery_health(
    root: Path, request: dict[str, Any] | None, execute_health: bool,
    health_command: str,
) -> dict[str, Any]:
    """Reuse health only when the requested command is the certified command."""
    failed = {
        "verified": False, "source": "", "output": "", "measurement": {},
    }
    if not execute_health or not request:
        return failed
    requested = str(health_command or "").strip()
    certified_command = str(request.get("unit_test_command") or "").strip()
    if requested:
        try:
            if shlex.split(requested, posix=True) != shlex.split(
                certified_command, posix=True,
            ):
                return failed
        except ValueError:
            return failed
    return _certified_delivery_health(root, request)


# Owner's order 2026-10-07: "it said ready for me, when the reviewer could not run Claude to test".
# Since 2026-09-30 the final reviewer's verdict starts "TASK DONE: YES|NO - ..." (the end-to-end result
# rule). A final review whose verdict does not say YES - including "not tested" - never makes a project
# ready for the owner. Reviews recorded before the rule existed are not held to it.
END_TO_END_RULE_FROM = "2026-09-30"


def final_review_says_task_done_yes(review: dict[str, Any] | None) -> bool:
    """Return whether review's verdict text explicitly says TASK DONE: YES.

    Reviews recorded before END_TO_END_RULE_FROM predate the "TASK DONE:
    YES|NO" convention and are exempt (treated as yes). A missing review
    gives a result of False.
    """
    if not review:
        return False
    if str(review.get("completed_at") or "")[:10] < END_TO_END_RULE_FROM:
        return True
    if review.get("status") == "passed" and review.get("unproven_requirements"):
        return True  # D-023 / C5: the board's own last-round PASS; the owner's test lists what was not tested for real
    if review.get("status") == "passed":
        return not review_rounds.says_not_done(review.get("result_summary"))     # a passed review whose words do not say the task is not done
    text = str(review.get("result_summary") or "").lstrip(" \t\r\n>*-#`\"'")
    return text.upper().startswith("TASK DONE: YES")


def committed_report(root: Path | None, state: dict[str, Any], task: str, latest_review: dict[str, Any] | None, link: dict[str, Any]) -> tuple[str, bytes, str]:
    """The report file as committed in the commit the final review passed: (sha256, bytes, file name), or ("", b"", "") when there is
    no such source. "FINDINGS.md: ..." in the document or deliverable text names the file; the commit is the review's; the bytes come
    from the task workspace, else from the project repository (the task branch's commit is in the same object store) when the
    workspace is gone (accept-after-repair R1, 2026-11-08)."""
    from harness import standing_checks
    review = latest_review or {}
    commit = str(review.get("reviewed_commit") or "")
    name = standing_checks.report_file_name(link.get("document")) or standing_checks.report_file_name(link.get("deliverable"))
    if not board.review_counts_as_passed(state, review) or not commit or not name:
        return "", b"", ""
    places = [str((state.get("task_workspaces") or {}).get(task) or "")]
    if root is not None:
        try:
            places.append(str(board.project_context(root).code_root))
        except (OSError, ValueError):
            pass
    for place in places:
        if not place or not Path(place).is_dir():
            continue
        try:
            shown = git_process.run(["git", "show", f"{commit}:{name}"], cwd=place, capture_output=True, timeout=20, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        if shown.returncode == 0:
            return hashlib.sha256(shown.stdout).hexdigest(), shown.stdout, name
    return "", b"", ""


def _committed_report_sha(state: dict[str, Any], task: str, latest_review: dict[str, Any] | None, link: dict[str, Any]) -> str:
    """SHA-256 of the report file as committed in the commit the final review passed ("FINDINGS.md: ..." names the file), else ""."""
    return committed_report(None, state, task, latest_review, link)[0]


def owner_artifacts_readable(root: Path, state: dict[str, Any], task: str, latest_review: dict[str, Any] | None) -> tuple[bool, list[str], list[dict[str, Any]]]:
    """Every deliverable's CURRENT owner document is readable and, when the final review recorded the manifest, reviewed."""
    links = board.document_deliverable_links(root, task, state)
    # A review recorded before this change has no "owner_documents" key: only
    # readability is required. A review with the key (even an empty list)
    # certifies the files it saw: the current document must be one the review
    # listed for that deliverable, or a file that was already attached when
    # the review was requested (a designation-only repair of reviewed bytes).
    review_has_manifest = bool(latest_review) and "owner_documents" in (latest_review or {}) and latest_review.get("status") == "passed"
    reviewed = {(str(d.get("deliverable")), str(d.get("sha256"))) for d in ((latest_review or {}).get("owner_documents") or []) if d.get("sha256")}
    review_requested_at = str((latest_review or {}).get("requested_at") or "")
    problems: list[str] = []
    for link in links:
        if not link.get("latest"):
            continue  # earlier versions are history; they never block
        name = Path(str(link.get("path") or "")).name
        committed = _committed_report_sha(state, task, latest_review, link) if link.get("available") else ""
        is_reviewed_report = bool(committed) and committed == str(link.get("sha256") or "")   # the exact bytes of the file in the commit the review passed
        if not link.get("available"):
            problems.append(f"the owner's document for '{link.get('deliverable')}' ({name}) cannot be shown: {link.get('reason')}; {board.DOCUMENT_RECOVERY}")
        elif review_has_manifest and not is_reviewed_report and (str(link.get("deliverable")), str(link.get("sha256"))) not in reviewed \
                and not (str(link.get("attached_at") or "") and review_requested_at and str(link.get("attached_at")) <= review_requested_at):
            problems.append(f"the owner's document for '{link.get('deliverable')}' ({name}) was attached after the final review was requested and is not what the reviewer saw; request a new final review (on a new commit), mark the reviewed file again with deliverable-file, or retire a mistaken document name with deliverable-file --retire")
    for link in links:
        # The owner's copy is a board upload with its own bytes. After a repair the passed report is the committed file; an upload still
        # holding the draft the review rejected must never be the one "Open report" serves (found by the whole-app review 2026-11-02).
        committed = _committed_report_sha(state, task, latest_review, link) if link.get("latest") and link.get("available") else ""
        if committed and committed != str(link.get("sha256") or ""):
            name = Path(str(link.get("path") or "")).name
            problems.append(f"the owner's document for '{link.get('deliverable')}' ({name}) is an earlier copy: it differs from the report the independent review passed; "
                            "attach the committed report again with contract-evidence --for-owner so the owner opens the reviewed version")
    manifest = [{"deliverable": l.get("deliverable"), "path": l.get("path"), "sha256": l.get("sha256"), "title": l.get("title"), "marked_at": l.get("marked_at"), "latest": l.get("latest")} for l in links]
    return not problems, problems, manifest


def release_check(root: Path, task: str, ledger: Path, repo: Path, profile: dict | None = None, execute_health: bool = False, health_command: str = "") -> dict[str, Any]:
    """Run the full release gate for task and return its check results.

    Reads task state under root, evaluates requirements confirmation,
    delivery-plan structure, QA and independent-review evidence, the
    Scenario Ledger at ledger, owner-document readability, and the task
    artifact in repo (optionally running health_command there when
    execute_health is set; profile supplies a fallback health command and
    other defaults). Return a dict of named boolean/aux checks, including
    "ready_for_owner_test", which is True only when every required check
    for this task's delivery mode passes.
    """
    release_check_started_at = lifecycle.now()
    state = board.snapshot(root)
    requests = _requests_for_task(state, task)
    development_qa = [request for request in requests if request.get("stage", board.DEVELOPMENT_QA) == board.DEVELOPMENT_QA]
    reviews = [request for request in requests if request.get("stage") == board.INDEPENDENT_REVIEW]
    latest_qa = max(development_qa, key=lambda request: int(request["cycle"]), default=None)
    task_chunks = state.get("task_chunks", {}).get(task, {})
    task_plan = state.get("delivery_plans", {}).get(task, {})
    requirements_confirmation = state.get("requirement_confirmations", {}).get(task, {})
    current_structure_revision = int(task_plan.get("structure_revision", 0))
    final_reviews = [
        request for request in reviews
        if request.get("phase", "legacy") in {"final_acceptance", "legacy"}
        and (not task_plan or int(request.get("structure_revision", 0)) == current_structure_revision)
    ]
    latest_review = max(final_reviews, key=lambda request: int(request["cycle"]), default=None)
    broker_governed = bool(latest_review and latest_review.get("mirror_ref") and state.get("task_repositories", {}).get(task))
    delivery_mode = task_plan.get("mode") or ("chunked" if task_chunks else "atomic")
    subtasks = board._live_subtasks(task_plan) if delivery_mode == "application" else {}
    # A chunk Delivery retired (retire-chunk) is not required work; at least one live chunk must have passed.
    live_task_chunks = board.live_chunks(task_chunks)
    chunks_complete = bool(live_task_chunks) and all(chunk.get("status") == "passed" for chunk in live_task_chunks.values()) \
        and not board.unfinished_merge_targets(task_chunks)   # merged work never declared is not done
    subtasks_complete = bool(subtasks) and all(subtask.get("status") == "passed" for subtask in subtasks.values())
    nested_chunks_complete = all(
        all(chunk.get("status") == "passed" for chunk in subtask.get("chunks", {}).values())
        for subtask in subtasks.values()
    )
    structure_complete = (
        True if delivery_mode == "atomic"
        else chunks_complete if delivery_mode == "chunked"
        else subtasks_complete and nested_chunks_complete
    )
    plan_recorded = delivery_mode in board.DELIVERY_MODES and bool(task_plan.get("rationale"))
    chunk_flow = delivery_mode == "chunked"
    chunk_reviews = [request for request in reviews if request.get("phase") == "chunk"]
    latest_chunk_reviews = {
        chunk: max((request for request in chunk_reviews if request.get("chunk") == chunk), key=lambda request: int(request["cycle"]), default=None)
        for chunk in live_task_chunks
    }
    internal_chunk_proof = chunks_complete and all(
        request and request.get("status") == "passed" and request.get("delivery_evidence")
        for request in latest_chunk_reviews.values()
    )
    internal_final_proof = bool(latest_review and latest_review.get("delivery_evidence"))
    application_scope_reviews: list[dict[str, Any] | None] = []
    if delivery_mode == "application":
        for subtask_name, subtask in subtasks.items():
            for chunk_name in subtask.get("chunks", {}):
                application_scope_reviews.append(max(
                    (request for request in reviews if request.get("phase") == "chunk" and request.get("subtask") == subtask_name and request.get("chunk") == chunk_name),
                    key=lambda request: int(request["cycle"]), default=None,
                ))
            application_scope_reviews.append(max(
                (request for request in reviews if request.get("phase") == "subtask_acceptance" and request.get("subtask") == subtask_name),
                key=lambda request: int(request["cycle"]), default=None,
            ))
    application_internal_proof = bool(application_scope_reviews) and all(
        request and request.get("status") == "passed" and request.get("delivery_evidence")
        for request in application_scope_reviews
    )
    scoped_internal_proof = (
        True if delivery_mode == "atomic"
        else internal_chunk_proof if delivery_mode == "chunked"
        else application_internal_proof
    )
    development_proof = bool(latest_qa and latest_qa.get("status") == "passed" and latest_qa.get("evidence")) or (scoped_internal_proof and internal_final_proof)
    direct_unit_tests = bool(latest_review and latest_review.get("unit_test_command") and latest_review.get("unit_test_evidence")) and all(
        request and request.get("unit_test_command") and request.get("unit_test_evidence")
        for request in (latest_chunk_reviews.values() if delivery_mode == "chunked" else application_scope_reviews)
    )
    unit_tests_passed = direct_unit_tests
    checks: dict[str, Any] = {
        "requirements_confirmation_recorded": bool(requirements_confirmation.get("text")),
        "requirements_confirmation_scope_match": bool(requirements_confirmation.get("owner_direction")) and contract.normalize_owner_direction(requirements_confirmation.get("owner_direction", "")) == contract.normalize_owner_direction(board.owner_direction_for_task(state, requirements_confirmation.get("agent_id", ""), task)),
        "delivery_plan_recorded": plan_recorded,
        "product_structure_complete": structure_complete,
        "development_qa_passed": development_proof,
        "unit_tests_passed": unit_tests_passed,
        "delivery_mode": delivery_mode,
        "product_subtasks_complete": subtasks_complete if delivery_mode == "application" else True,
        "internal_chunk_qa_evidence_complete": internal_chunk_proof if chunk_flow else application_internal_proof if delivery_mode == "application" else internal_final_proof,
        "internal_final_qa_evidence_present": internal_final_proof,
        "latest_development_qa_request": latest_qa.get("id") if latest_qa else None,
        # accept-after-repair R8/R9: the owner's review waiver for exactly this candidate counts as the PASS (the FAIL record stays)
        # owner 2026-11-27: a review NMHP cancelled without finding a bug is a pass; its proof is Delivery's certified run on that version
        "independent_review_passed": bool(latest_review and board.review_counts_as_passed(state, latest_review) and (
            latest_review.get("evidence") or (board.cancelled_review_pass(state, latest_review) and latest_review.get("unit_test_evidence")))),
        "latest_independent_review_request": latest_review.get("id") if latest_review else None,
        "final_acceptance_review_present": bool(latest_review),
        "final_review_says_task_done_yes": final_review_says_task_done_yes(latest_review) or board.owner_review_waiver_for(state, latest_review) is not None,
        "owner_decided_review": board.owner_review_waiver_for(state, latest_review) is not None,
        "delivery_chunks_complete": structure_complete,
    }
    developers = [
        agent for agent in state.get("agents", {}).values()
        if agent.get("task") == task and agent.get("role") in board.DEVELOPER_ROLES
    ]
    lineage = _task_lineage(state, task, developers)
    checks["delivery_lineage_endpoint_ids"] = [agent["id"] for agent in lineage["endpoints"]]
    checks["delivery_lineage_superseded_ids"] = lineage["superseded"]
    checks["delivery_lineage_invalid"] = lineage["invalid"]
    checks["live_duplicate_delivery_agents"] = lineage["live_superseded"] if lineage["duplicate_active"] else []
    checks["development_agents_complete"] = bool(lineage["endpoints"]) and not lineage["duplicate_active"] and not lineage["invalid"] and all(_delivery_completed(state, task, agent) for agent in lineage["endpoints"])
    checks["incomplete_development_agents"] = [agent["id"] for agent in lineage["endpoints"] if not _delivery_completed(state, task, agent)] + lineage["live_superseded"] + lineage["invalid"]
    certified_delivery = Path(str((latest_review or {}).get("certified_artifacts", {}).get("delivery_ledger", {}).get("path", ""))) if latest_review else None
    ledger_for_gate = certified_delivery if certified_delivery and certified_delivery.is_file() else ledger
    ledger_ok, ledger_problems = ledger_complete(ledger_for_gate)
    checks["scenario_ledger_complete"] = ledger_ok
    checks["scenario_ledger_problems"] = ledger_problems
    challenge = Path(str(latest_review.get("certified_artifacts", {}).get("challenge_ledger", {}).get("path", ""))) if latest_review and latest_review.get("challenge_ledger") else None
    if challenge and not challenge.is_file() and latest_review and latest_review.get("challenge_ledger"):
        challenge = Path(latest_review["challenge_ledger"])
        if not challenge.is_absolute():
            challenge = project_context(root).code_root / challenge
    challenge_ok, challenge_problems = ledger_complete(challenge) if challenge else (False, ["independent reviewer challenge ledger missing"])
    checks["reviewer_challenge_ledger_complete"] = challenge_ok
    checks["reviewer_challenge_ledger_problems"] = challenge_problems
    delivery_simulations_ok, delivery_simulation_problems = (
        board.simulation_evidence_complete(root, latest_review, "delivery_simulations", "ledger")
        if latest_review else (False, ["final Delivery simulation evidence missing"])
    )
    reviewer_simulations_ok, reviewer_simulation_problems = (
        board.simulation_evidence_complete(root, latest_review, "reviewer_simulations", "challenge_ledger")
        if latest_review else (False, ["final reviewer simulation evidence missing"])
    )
    checks["delivery_scenario_simulations_executed"] = delivery_simulations_ok
    checks["delivery_scenario_simulation_problems"] = delivery_simulation_problems
    reviewer_simulations_ok, waiver_note = board.reviewer_checks_satisfied(state, latest_review, reviewer_simulations_ok)
    checks["reviewer_scenario_simulations_executed"] = reviewer_simulations_ok
    checks["reviewer_scenario_simulation_problems"] = ([waiver_note] if waiver_note else []) if reviewer_simulations_ok else reviewer_simulation_problems
    try:
        contract_ok, contract_problems, _ = contract.contract_complete(root, task)
    except (FileNotFoundError, json.JSONDecodeError):
        contract_ok, contract_problems = False, ["Completion Contract missing"]
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        contract_ok, contract_problems = False, ["Completion Contract could not be read"]
    checks["completion_contract_complete"] = contract_ok   # process (advisory): evidence rows, remaining work, fields
    checks["completion_contract_problems"] = contract_problems
    # Owner 2026-11-20: only product problems hold. The contract's product part (agreed scope unchanged, every exclusion approved)
    # and the completion's product gates (a no-product-code task's proof files, an answered app-spec card) are checked here on
    # EVERY release path, whether or not a builder ran `complete`.
    scope_problems = contract.scope_problems(root, task)
    checks["contract_scope_intact"] = not scope_problems
    checks["contract_scope_problems"] = scope_problems
    builder = board.current_builder(state, task, latest_review)
    product_problems = board._completion_gate_problems(root, state, task, str((builder or {}).get("id") or "")) if latest_review else ["no final review"]
    checks["completion_product_ready"] = not product_problems
    checks["completion_product_problems"] = product_problems
    # Owner 2026-11-21: the AI-tool calls and the app's own real run, fresh on the release commit, run by NMHP as the owner
    environment_ok, environment_problems = board.environment_release_status(state, task, latest_review)
    checks["environment_ready"] = environment_ok
    checks["environment_problems"] = environment_problems
    # Owner 2026-10-15: a document the owner must read is reachable before the
    # owner is asked to test; the latest marked file per deliverable must be
    # readable and, when the final review recorded a manifest, be a file that
    # review saw (a designation-only repair of reviewed bytes passes).
    documents_ok, document_problems, owner_documents = owner_artifacts_readable(root, state, task, latest_review)
    checks["owner_artifacts_readable"] = documents_ok
    checks["owner_artifact_problems"] = document_problems
    checks["owner_documents"] = owner_documents
    # Owner 2026-10-21: a declared program build must be collected from the test machine, tied to THIS final review, before the owner is asked.
    build_declared = bool(contract.build_declaration(root, task))
    checks["build_required"] = build_declared
    checks["build_collected"], checks["build_problem"] = board.build_release_check(root, state, task, latest_review) if build_declared else (True, "")
    # Owner 2026-10-14: what the owner waived is part of the release record.
    checks["owner_waived_deliverables"] = [
        {"deliverable": str(w.get("deliverable") or ""), "part": str(w.get("part") or ""), "waiver": str(w.get("id") or "")}
        for w in (state.get("deliverable_waivers") or {}).get(task, [])
    ]
    owner_directions = [
        board.owner_direction_for_task(state, agent["id"], task)
        for agent in developers
    ]
    owner_directions = [value for value in owner_directions if value]
    checks["owner_direction_recorded"] = bool(owner_directions)
    contract_objective = ""
    contract_value: dict[str, Any] = {}
    if contract_ok:
        try:
            contract_value = contract.contract_complete(root, task)[2]
            contract_objective = contract_value.get("objective", "")
        except (FileNotFoundError, json.JSONDecodeError):
            pass
    confirmation = state.get("requirement_confirmations", {}).get(task, {})
    coverage = " ".join([
        contract_objective,
        str(confirmation.get("text", "")),
        " ".join(str(item.get("name", "")) + " " + str(item.get("acceptance_proof", "")) for item in contract_value.get("deliverables", [])),
    ])
    missing_terms = [_scope_terms(direction) - _scope_terms(coverage) for direction in owner_directions]
    missing = sorted(set().union(*missing_terms)) if missing_terms else []
    # Term overlap is never evidence (CTO directive; finding-57a0fe813e3ee545).
    # Word gaps are ADVISORY input to the CTO's artifact-traced audit — they can
    # neither pass nor block a release on their own. A lexical block has no
    # agent-executable repair (the direction is owner-authored), and it blocks
    # exactly the sanctioned pointer-style directive whose words are a file
    # path. The enforceable mechanical fact is the final integrated acceptance
    # — whose delivery-mode audit IS the executed claim-scope audit — present
    # and passed (the direction record itself is advisory paperwork).
    checks["claim_scope_missing_terms"] = missing
    # Owner 2026-11-20: the record of the direction is paperwork (owner_direction_recorded, advisory); the audit's mechanical
    # fact is the final integrated acceptance review.
    checks["claim_scope_audit_passed"] = bool(checks.get("final_acceptance_review_present"))
    # A broker-governed candidate lives on its isolated task branch until the
    # owner accepts it.  The caller's ``repo`` is code_root/main and is
    # intentionally unchanged at this gate, so certify the board-derived task
    # workspace rather than accidentally inspecting main as the candidate.
    artifact_repo = board.task_workspace(root, task) if broker_governed else repo
    discovered_health = health_command or (profile or {}).get("health_command", "")
    certified_health = _matching_certified_delivery_health(
        root, latest_review, execute_health, discovered_health,
    )
    artifact = _task_artifact_gate(
        root, task, artifact_repo, latest_review,
        execute_health and not certified_health["verified"],
        discovered_health, check_remote=not broker_governed,
    )
    if (
        certified_health["verified"]
        and artifact.get("artifact_commit_exact")
        and artifact.get("artifact_archive_verified")
    ):
        artifact["artifact_health_verified"] = True
        artifact["artifact_health_output"] = certified_health["output"]
        artifact["artifact_health_source"] = certified_health["source"]
        artifact["command_executions"] = [certified_health["measurement"]]
    checks.update(artifact)
    runtime_paths = {
        "harness/board_viewer.py", "harness/global_settings.py",
        "harness/project_chat.py", "harness/project_manager.py",
        "harness/project_worker.py", "harness/runtime_identity.py",
        "harness/runtime_probe.py",
    }
    runtime_candidate_changed = bool(
        runtime_paths.intersection(artifact.get("reviewed_files", []))
    )
    # A broker candidate is still isolated from the target's live main at this
    # phase. Comparing it with the control-plane manager (often another repo and
    # port) is both false and impossible to satisfy. Its exact candidate tests
    # remain required; live-runtime identity is a post-acceptance target check.
    checks.update(_runtime_verification_policy(
        broker_governed=broker_governed,
        runtime_candidate_changed=runtime_candidate_changed,
    ))
    if checks["runtime_gate_required"]:
        checks.update(runtime_probe.verify(root, str(artifact.get("reviewed_commit", ""))))
    checks["git_broker_governed"] = broker_governed
    checks["main_branch"] = artifact.get("branch") == "main"
    checks["git_clean"] = artifact["task_artifact_clean"]
    checks["main_pushed"] = artifact["artifact_commit_pushed"] and artifact["artifact_commit_exact"]
    checks["main_health_verified"] = artifact["artifact_health_verified"]
    checks["main_health_output"] = artifact["artifact_health_output"]
    if broker_governed:
        repository = Path(state["task_repositories"][task]).resolve()
        main_commit = _git_output(repository, "rev-parse", "refs/heads/main")
        reviewed_commit = str(artifact.get("reviewed_commit", ""))
        fast_forward_safe = _is_ancestor(repository, main_commit, reviewed_commit)
        checks["candidate_branch"] = str(artifact.get("branch", "")).startswith("harness/tasks/")
        checks["acceptance_base_commit"] = main_commit
        checks["acceptance_manifest"] = (
            _changed_paths(repository, main_commit, reviewed_commit)
            if fast_forward_safe else []
        )
        checks["main_fast_forward_safe"] = fast_forward_safe
        # Compatibility field for old reports. It now reflects the enforceable
        # property rather than the obsolete task-start equality assumption.
        checks["main_unchanged_before_accept"] = fast_forward_safe
        checks["candidate_health_verified"] = artifact["artifact_health_verified"]
        mirror_verified = False
        try:
            mirror = project_context(root).storage_path("git-mirror")
            mirror_commit, mirror_tree = board._git_commit_and_tree(mirror, str(latest_review.get("mirror_ref", "")))
            mirror_verified = bool(
                mirror_commit == latest_review.get("reviewed_commit")
                and mirror_tree == latest_review.get("reviewed_tree_hash")
                and latest_review.get("mirror_commit") == mirror_commit
                and latest_review.get("mirror_tree_hash") == mirror_tree
            )
        except git_process.GitTimeout:
            raise
        except ValueError:
            mirror_verified = False
        checks["mirror_candidate_verified"] = mirror_verified
        required = {
            "requirements_confirmation_recorded", "requirements_confirmation_scope_match",
            "delivery_plan_recorded", "product_structure_complete", "development_qa_passed",
            "unit_tests_passed", "independent_review_passed", "final_acceptance_review_present", "final_review_says_task_done_yes",
            "delivery_chunks_complete", "scenario_ledger_complete",
            "reviewer_challenge_ledger_complete", "delivery_scenario_simulations_executed",
            "reviewer_scenario_simulations_executed", "completion_contract_complete",
            "owner_direction_recorded", "claim_scope_audit_passed", "development_agents_complete",
            "candidate_branch", "git_clean", "candidate_health_verified",
            "task_artifact_release_verified", "main_fast_forward_safe",
            "mirror_candidate_verified", "runtime_verification_scope_correct",
            "owner_artifacts_readable", "contract_scope_intact", "completion_product_ready", "environment_ready",
        }
    else:
        required = {"requirements_confirmation_recorded", "requirements_confirmation_scope_match", "delivery_plan_recorded", "product_structure_complete", "development_qa_passed", "unit_tests_passed", "independent_review_passed", "final_acceptance_review_present", "final_review_says_task_done_yes", "delivery_chunks_complete", "scenario_ledger_complete", "reviewer_challenge_ledger_complete", "delivery_scenario_simulations_executed", "reviewer_scenario_simulations_executed", "completion_contract_complete", "owner_direction_recorded", "claim_scope_audit_passed", "development_agents_complete", "main_branch", "git_clean", "main_pushed", "main_health_verified", "task_artifact_release_verified", "owner_artifacts_readable", "contract_scope_intact", "completion_product_ready", "environment_ready"}
    if checks.get("runtime_gate_required"):
        required |= {"deployed_runtime_verified", "deployed_chat_verified"}
    if checks.get("build_required"):
        required |= {"build_collected"}
    checks["ready_for_owner_test"], checks["advisory_failures"] = readiness(checks, required)
    artifact_lifecycle = checks.get("lifecycle", {}) if isinstance(checks.get("lifecycle"), dict) else {}
    checks["lifecycle"] = {
        **artifact_lifecycle,
        "release_checks": lifecycle.phase(release_check_started_at, lifecycle.now()),
    }
    checks["rule"] = "Only ready_for_owner_test=true may be presented for product-owner testing."
    return checks


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments (from argv, or sys.argv when argv is None) and run the requested CTO subcommand.

    Dispatches to board-watch, board-cleanup, or release-check, refusing the
    first two (and a --record-ready release-check) when run inside an agent
    sandbox, since those write harness-owned board storage directly.
    Return the process exit code (0 on success, 2 on a usage/sandbox error).
    """
    parser = argparse.ArgumentParser(description="Dev Harness CTO checks")
    add_context_arguments(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("board-watch")
    clean = sub.add_parser("board-cleanup")
    clean.add_argument("--confirm", action="store_true", help="required: archives completed QA requests")
    gate = sub.add_parser("release-check")
    gate.add_argument("--task", required=True)
    gate.add_argument("--ledger", required=True)
    gate.add_argument("--repo", default="", help="candidate repository; defaults to the task repository recorded by the board")
    gate.add_argument("--profile")
    gate.add_argument("--health-command", default="", help="agent-discovered main health command; no profile required")
    gate.add_argument("--execute-health", action="store_true")
    gate.add_argument("--record-ready", action="store_true", help="record VISUAL_TEST_REQUIRED when every release check passes")
    gate.add_argument("--agent", default="", help="registered CTO agent ID required with --record-ready")
    args = parser.parse_args(argv)
    from harness import board_client
    if args.command in {"board-cleanup", "board-watch"} or (args.command == "release-check" and args.record_ready):
        if board_client.environment_state() == "active":
            # F-1 follow-up: inside an agent session the board's storage is the
            # harness's, not the agent's - this command would write it directly
            # and the sandbox refuses. Name the remedy instead of failing on a lock.
            remedy = ("record the release through the board: `board.py ... record-release --task <task>` "
                      "(add --health-command only when no certified suite exists)"
                      if args.command == "release-check" else
                      "this maintenance command is the harness's, not an agent's")
            print(f"error: {args.command} writes harness-owned board storage; {remedy}", file=sys.stderr)
            return 2
    root = context_from_args(args)
    if args.command == "board-watch":
        out = {"updates_due": board.watch(root)}
    elif args.command == "board-cleanup":
        if not args.confirm:
            print("error: board cleanup requires --confirm", file=sys.stderr)
            return 2
        out = board.cleanup(root)
    else:
        ledger = Path(args.ledger)
        if not ledger.is_absolute():
            ledger = project_context(root).code_root / ledger
        profile = json.loads(Path(args.profile).read_text(encoding="utf-8")) if args.profile else None
        repository = Path(args.repo).resolve() if args.repo else board.task_workspace(root, args.task)
        out = release_check(root, args.task, ledger, repository, profile, args.execute_health, args.health_command)
        if args.record_ready:
            if not args.agent:
                print("error: --record-ready requires --agent", file=sys.stderr)
                return 2
            out["release_record"] = board.record_release_ready(root, args.agent, args.task, out)
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
