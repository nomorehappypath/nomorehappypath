# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Bounded, project-scoped independent-review context projection."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from harness import analysis_pass, reference_chapters, review_cost, revert_proof

try:
    from harness.project_context import ProjectRoot, project_context
except ImportError:  # Legacy harness compatibility.
    from typing import Union
    from types import SimpleNamespace
    ProjectRoot = Union[Path, str]

    def project_context(value: ProjectRoot):
        """Build a legacy-compatible namespace of roots for value.

        Return: a SimpleNamespace with code_root, data_root, and workspace_root
        derived from value, used when harness.project_context is unavailable.
        """
        code = Path(value).resolve()
        return SimpleNamespace(
            code_root=code, data_root=code / ".harness",
            workspace_root=code.parent / ".harness-task-workspaces",
        )


MAX_ITEMS = 40
MAX_TEXT = 4000


def _process_rule(kind: str) -> str:
    """Return the review-process rule text that applies for task kind.

    kind selects between "spec", "analysis", and the development default.
    """
    if kind == "spec":
        return "Spec or document (the owner chose it): judge the text deliverable by reading it against the confirmed requirements."
    if kind == "analysis":
        return ("Code analysis (the owner chose it): the deliverable is FINDINGS.md, a report of issues and refactoring ideas, and the code is never changed. The builder and you each "
                "read ALL the code on your own, checked each other's list once, and the CTO grouped duplicates: the board's CLEAN LIST (in this brief) is what the report must hold. "
                "PASS only if EVERY clean-list item is in FINDINGS.md (by its ids, none dropped or silently changed; a disputed item is marked Disputed with both sides' evidence; "
                "each finding has a Level 1 to 3 as the report defines them and its location points at the code it names (open each one: a wrong location or a level the evidence does not support is a finding); the report opens with a summary table and keeps level 4 ideas apart; "
                "a builder may withdraw only its own disputed item in the report and you only yours here). Then verify EVERY finding "
                "of the report against the code yourself (the builder's suite is no proof) and say how many you confirmed, contradict a finding that is wrong, add any issue "
                "nobody listed, and never ask Delivery to fix code. Delivery may dispute a finding of yours with code evidence: re-check each "
                "dispute once and withdraw the finding if it was wrong, or keep it with your own evidence.")
    return "Development, the full process: no report-only shortcut applies, even for a report. Check it against the code yourself and put your own executed checks in the Challenge Ledger."


def _text(value: Any) -> str:
    """Coerce value to a stripped string truncated to MAX_TEXT characters.

    Return: the resulting string, or "" when value is falsy.
    """
    return str(value or "").strip()[:MAX_TEXT]


def _bounded(values: list[Any]) -> list[Any]:
    """Return the last MAX_ITEMS entries of values, dropping older ones."""
    return values[-MAX_ITEMS:]


def _helper_agents(state: dict[str, Any]) -> dict[str, Any]:
    """The project's helper-agents answer for the brief: takes the board state, returns {"on", "rule"[, "open_reference"]}.
    Imported here, not at the top, because board.py imports this module."""
    from harness import board
    return board.project_helper_agents_state(state)


def build(
    root: ProjectRoot, state: dict[str, Any], request: dict[str, Any],
    *, delivery_scenarios: list[dict[str, Any]] | None = None,
    include_delivery_evidence: bool = True,
) -> dict[str, Any]:
    """Assemble the bounded independent-review brief for one request.

    root locates the project context; state holds the harness board state;
    request is the review request being briefed; delivery_scenarios supplies
    the candidate delivery scenarios to report, and include_delivery_evidence
    controls whether their outcomes are disclosed. Return: a dict with the
    full brief, including its own sha256 digest.
    """
    from harness import board, contract_check  # local: board imports this module
    task = _text(request.get("task"))
    if not task:
        raise ValueError("review brief requires an exact task")
    confirmation = (state.get("requirement_confirmations") or {}).get(task)
    if not isinstance(confirmation, dict) or not _text(confirmation.get("text")):
        raise ValueError("review brief requires the confirmed final requirements")
    task_requests = [
        value for value in (state.get("qa_requests") or {}).values()
        if value.get("task") == task and value.get("id") != request.get("id")
    ]
    narrowed = []
    for prior in task_requests + [request]:
        scope = _text(prior.get("test_scope") or "full")
        if scope != "full" and not _text(prior.get("scope_reason")):
            raise ValueError(
                f"review brief cannot certify narrowed scope for {prior.get('id', 'request')}: reason missing"
            )
        if scope != "full":
            narrowed.append({
                "request": _text(prior.get("id")), "scope": scope,
                "risk_reason": _text(prior.get("scope_reason")),
            })
    deviations = _bounded([{
        "check": _text(item.get("check")), "requirement": item.get("criterion_index"), "builder_said": _text(item.get("why")),
        "reviewer": {"open": "has not answered yet; judge the check as stored", "kept": "kept the check: " + _text(item.get("answer_reason")),
                     "replaced": "replaced the check: " + _text(item.get("answer_reason"))}.get(_text(item.get("status")), ""),
    } for item in ((((state.get("requirement_confirmations") or {}).get(task) or {}).get("contract_check") or {}).get("deviations") or [])])
    measured = (state.get("revert_proofs") or {}).get(task) or {}
    shown_revert = revert_proof.brief(measured) if measured and (measured.get("tree") == revert_proof.tree_of(request) or measured.get("commit") == _text(request.get("reviewed_commit"))) else {}
    confirmed = (state.get("requirement_confirmations") or {}).get(task) or {}
    sent_back = (confirmed.get("contract_check") or {}).get("lane_sent_back")
    lane = ({"name": "small change", "tests_written_in_advance": False, "may_send_back_to_full_lane_once": True} if confirmed.get("small_change")
            else {"name": "full (sent back from small change: " + _text(sent_back.get("reason")) + ")"} if sent_back else {})
    failures = [{
        "request": _text(value.get("id")), "scope": {
            "phase": _text(value.get("phase")), "subtask": _text(value.get("subtask")),
            "chunk": _text(value.get("chunk")),
        }, "finding": _text(value.get("result_summary")),
        "repair": _text(next((
            later.get("changes_summary") for later in task_requests
            if later.get("phase") == value.get("phase")
            and later.get("subtask", "") == value.get("subtask", "")
            and later.get("chunk", "") == value.get("chunk", "")
            and int(later.get("cycle", 0)) > int(value.get("cycle", 0))
        ), "")),
    } for value in task_requests if value.get("status") == "failed"]
    plan = (state.get("delivery_plans") or {}).get(task) or {}
    integrations = [{
        "request": _text(value.get("id")),
        "transaction": _text(value.get("integration_transaction_id") or value.get("mirror_transaction_id")),
        "accepted_byte_verification": value.get("accepted_byte_verification") or {},
        "accepted_byte_manifest_sha256": _text((value.get("accepted_byte_manifest") or {}).get("sha256")),
    } for value in task_requests if value.get("phase") == "subtask_acceptance" and value.get("status") == "passed"]
    if (state.get("task_repositories") or {}).get(task):
        missing = [row["request"] for row in integrations if not row["accepted_byte_manifest_sha256"]]
        if missing:
            raise ValueError("review brief is missing accepted-byte integration identity: " + ", ".join(missing))
    context = project_context(root)
    repair_context = request.get("repair_context") or {}
    current_reviewer = _text(
        request.get("reserved_by") or request.get("claimed_by") or request.get("routed_to")
    )
    prior_reviewer = _text(repair_context.get("prior_reviewer_id"))
    challenge_prefill = repair_context.get("challenge_prefill") or {}
    repair_authoring = None
    if repair_context:
        repair_authoring = {
            "mode": "repair_delta",
            "prior_request": _text(repair_context.get("prior_request_id")),
            "prior_blocking_summary": _text(repair_context.get("prior_blocking_summary")),
            "changed_paths": _bounded(list(repair_context.get("diff_files") or [])),
            "diff_available": bool(repair_context.get("diff_available")),
            "prior_challenge_ledger": _text(repair_context.get("prior_challenge_ledger")),
            "prior_challenge_ledger_sha256": _text(repair_context.get("prior_challenge_ledger_sha256")),
            "same_reviewer_may_reuse_own_wording": bool(
                current_reviewer and prior_reviewer and current_reviewer == prior_reviewer
            ),
            "prior_command_rows": _bounded(list(challenge_prefill.get("mechanical_rows") or [])),
            "prefill_unavailable_reasons": _bounded(list(challenge_prefill.get("unavailable_reasons") or [])),
            "requirements": [
                "Rerun every retained prior command against the new candidate.",
                "Add or escalate checks for the exact repair and changed paths.",
                "Run the complete suite again for final acceptance.",
                "Form a fresh semantic verdict from the new execution evidence.",
            ],
        }
    # Code analysis: the clean list the board built from both passes (the Reviewer's own list is its own until both are closed; by review time it is merged).
    kind = (state.get("task_kinds") or {}).get(task)
    if kind is None:
        from harness import board as _board       # one effective kind: a task begun before the choice is read the way the gates read it
        kind = _board.task_kind(state, task, root)
    clean = ((state.get("analysis_passes") or {}).get(task) or {}).get("clean") if kind == "analysis" else None
    scenarios = []
    if include_delivery_evidence:
        outcomes = set((request.get("delivery_simulations") or {}).get("scenario_ids") or [])
        scenarios = [{
            "id": _text(row.get("id")),
            "what_was_tested": _text(row.get("what_was_tested") or row.get("expected_response")),
            "recorded": "executed" if row.get("id") in outcomes else "unavailable",
        } for row in (delivery_scenarios or [])]
    reduction = review_cost.reduce_candidate(
        context.code_root, request, list(request.get("reviewed_files") or []),
        context.storage_path("reviews", f"{_text(request.get('id')) or 'request'}.reading-list.json"),
    )
    # the owner's saved Not accepted while its repair is open (board.ACTIVE_REPAIR_STATUSES); {} otherwise
    owner_repair = (state.get("release_repairs") or {}).get(task) or {}
    if owner_repair.get("status") not in board.ACTIVE_REPAIR_STATUSES:
        owner_repair = {}
    brief = {
        "version": 1, "task": task, "request_id": _text(request.get("id")),
        "requirements": {
            # the whole accepted text (confirmation allows 12,000 characters): the final Reviewer reconciles every line of it
            "text": str(confirmation.get("text") or "").strip()[:12000],
            "confirmed_at": _text(confirmation.get("confirmed_at")),
            "version": confirmation.get("version", 1),
            "contract_revision": request.get("contract_revision") or {},
            # accept-after-repair R9(a): who uses the app, from the contract; security is judged against this line only
            "users": board.users_line(_text(confirmation.get("text"))),
            # accept-after-repair R8: findings the owner closed on earlier reviews of this task; binding, never restated
            "owner_decisions": board.owner_decisions_text(state, task),
            # owner 2026-11-21: the screens are part of the contract; the final review compares the real app with each design
            # (one Challenge Ledger row per design name with its rendered screen id) — see skills/ux-ui-design/SKILL.md, Workflow 3
            "screens": [{"name": item["name"], "file": str(board.screens_folder(root, task) / item["file"]), "sha256": item["sha256"]}
                        for item in board.agreed_screens(state, task)],
        },
        "risk_and_scope": {
            "required_review_scope": "complete full suite" if request.get("phase") == "final_acceptance" else _text(request.get("test_scope") or "full"),
            # owner 2026-11-11: the Reviewer's one whole-suite run is the only whole run; a failure that also fails at the task's start is inherited
            "whole_suite_rule": "You run the whole suite once. A failing test that also fails at the commit the task started from is inherited (the board marks it \"INHERITED FAILURES\" in the output): it is not a finding and not a reason to fail the review. Only a failure this task causes is a finding.",
            "narrowed_scope_decisions": _bounded(narrowed),
            "unresolved_findings": _bounded([{
                "title": _text(value.get("title")), "description": _text(value.get("description")),
            } for value in (state.get("deferred_findings") or {}).values()
                if value.get("task") == task and value.get("status") == "in_scope"]),
            # Owner 2026-10-14: findings the CTO set aside as not material to the
            # owner's objective, with its reason; the reviewer judges the
            # acceptance proof against this disposition, never repairs it.
            # Owner 2026-10-14: deliverables the owner waived (recorded by the CTO
            # from the owner's own words) are not required; the confirmed text
            # above is history and stays as it was.
            # Owner 2026-10-15: the documents the owner will read, frozen at this
            # request (path and sha256); the reviewer reads what the owner gets.
            "owner_documents": _bounded(list(request.get("owner_documents") or [])),
            # Owner 2026-10-15: a task that changes no product code is judged on its
            # attached proof files alone. When the mechanical check could not run, it
            # says so here and is never presented as verified proof.
            "no_product_code_evidence": {
                "applies": bool(request.get("no_product_code_task")),
                "check": _text(request.get("no_product_code_check")),
                "pinned_files": _bounded(list(request.get("no_product_code_evidence_pins") or [])),
                "pinned_total": len(request.get("no_product_code_evidence_pins") or []),
                "pinned_omitted": max(0, len(request.get("no_product_code_evidence_pins") or []) - MAX_ITEMS),
                "instruction": (
                    "These files are the only proof of this task. Read each one against its deliverable; "
                    "FAIL the review if a file reports a failed, missing or unsupported claim, even though the "
                    "harness confirmed the file is present and unchanged."
                ) if request.get("no_product_code_task") else "",
            },
            "owner_waived_deliverables": _bounded([{
                "deliverable": _text(value.get("deliverable")), "part": _text(value.get("part")),
                "owner_words": _text(value.get("owner_words")), "owner_message_at": _text(value.get("owner_message_at")),
                "recorded_at": _text(value.get("recorded_at")),
            } for value in (state.get("deliverable_waivers") or {}).get(task, [])]),
            "routed_around_findings": _bounded([{
                "title": _text(value.get("title")), "description": _text(value.get("description")),
                "reason": _text(value.get("routed_around_reason")),
            } for value in (state.get("deferred_findings") or {}).values()
                if value.get("task") == task and value.get("status") == "routed_around"]),
        },
        # D-014: the owner's document-only checkbox. Off (the default) means the full process: no report-only shortcut applies, even when the
        # deliverable is a report; the reviewer runs its own checks against the code.
        "process": {
            "document_only": bool((state.get("task_document_only") or {}).get(task)),
            "task_kind": kind or ("spec" if (state.get("task_document_only") or {}).get(task) else "development"),
            "rule": _process_rule(kind or ("spec" if (state.get("task_document_only") or {}).get(task) else "development")),
        },
        # Owner 2026-10-12: the enhanced-security choice frozen into this
        # request at its creation; the reviewer judges against exactly this.
        "enhanced_security": {
            "on": bool((request.get("enhanced_security") or {}).get("on", False)),
            "revision": int((request.get("enhanced_security") or {}).get("revision", 0) or 0),
        },
        # Directive diet: when Enhanced security is on for this review, the brief says which chapter holds what to check.
        **({"open_reference": reference_chapters.reference_hint("enhanced-security")} if (request.get("enhanced_security") or {}).get("on") else {}),
        # Owner 2026-12-21: whether this project's agents may use helper agents, read live so his Off reaches a running review.
        "helper_agents": _helper_agents(state),
        "owner_clarifications": _bounded([{
            "text": _text(value.get("text")), "at": _text(value.get("created_at")),
        } for value in (state.get("owner_clarifications") or {}).get(task, [])]),
        # Owner 2026-11-26: a repair passed review twice and failed his test the same way twice; the Reviewer never saw his
        # Not accepted reason. While a repair of his rejection is open, the brief carries his own words, to be replayed.
        **({"owner_rejection": {
            "reason": _text(owner_repair.get("reason")),
            "attachments": _bounded(list(owner_repair.get("attachments") or [])),
            "rejected_at": _text(owner_repair.get("created_at")),
            "rule": "The owner really hit this failure. Replay his exact steps from this reason yourself, the way he ran "
                    "them, as a row of your ledger, and FAIL if they still fail. It is never a `Not run for real` line.",
        }} if owner_repair else {}),
        "prior_failures_and_repairs": _bounded(failures),
        "repair_package": request.get("repair_package"),
        "repair_authoring": repair_authoring,
        # 2026-10-25: which round this is, the round-1 findings the scope is frozen on, and the stored round-1 checks.
        "frozen_scope": request.get("frozen_scope"),
        # Delivery changed these tests of the last judged version during the repair and said why; the verdict must name each one.
        "changed_tests": list(request.get("changed_tests") or []),
        # 2026-10-26: Delivery said these locked checks did not match reality; an unanswered one is still the check as stored (no auto-accept).
        **({"check_deviations": deviations} if deviations else {}),
        # 2026-10-26: the Small change lane. The Reviewer may send the task back to the full lane ONCE (send-to-full-lane) if it is not small.
        **({"lane": lane} if lane else {}),
        # 2026-10-26: which changed files no stored check notices (information only; the verdict is the reviewer's own judgment).
        **({"revert_proof": shown_revert} if shown_revert else {}),
        "product_structure": {
            "mode": _text(plan.get("mode")), "rationale": _text(plan.get("rationale")),
            "revision": int(plan.get("structure_revision", 0)),
            "subtasks": _bounded([{
                "id": _text(name), "title": _text(value.get("title")),
                "status": _text(value.get("status")),
            } for name, value in (plan.get("subtasks") or {}).items()]),
            "scope_changes": _bounded(list(plan.get("structure_changes") or [])),
            # Delivery retired these planned chunks (never reviewed); they are not unfinished work and not required for this review.
            "removed_chunks": _bounded([{
                "id": _text(name),
                "status": ("Merged into " + _text((value.get("retired") or {}).get("merged_into"))) if (value.get("retired") or {}).get("merged_into")
                else "Removed by Delivery: " + _text((value.get("retired") or {}).get("reason")),
            } for name, value in ((state.get("task_chunks") or {}).get(task) or {}).items() if value.get("status") == "retired"]),
        },
        "candidate": {
            "commit": _text(request.get("reviewed_commit")),
            "tree": _text(request.get("reviewed_tree_hash")),
            "changed_paths": _bounded(list(request.get("reviewed_files") or [])),
            "accepted_byte_manifest": request.get("accepted_byte_manifest") or {},
            # Task F PART 2: already-accepted bytes this subtask owns that its
            # base carried in a changed form. Certifying this candidate
            # certifies them too; the reviewer must know.
            "base_carried_accepted_paths": _bounded(list(
                ((plan.get("subtasks") or {}).get(_text(request.get("subtask")) or "") or {}).get("base_carried_accepted_paths") or []
            )),
        },
        # Review cost controls (2026-10-25): present only for a change above the owner's size limits in Settings.
        **({"input_reduction": reduction} if reduction else {}),
        "integration_integrity": _bounded(integrations),
        "finalization_diff": request.get("finalization_diff"),
        "environment": request.get("environment_identity") or {},
        "isolation": {
            "code_root": str(context.code_root), "data_root": str(context.data_root),
            "workspace_root": str(context.workspace_root),
        },
        "reviewer_initial_intents": _bounded(list(request.get("reviewer_initial_intents") or [])),
        "analysis_clean_list": {
            "items": len(clean), "disputed": sum(1 for e in clean if e["disputed"]), "text": analysis_pass.clean_text(clean),
            "instruction": ("PASS only if every item of this clean list is in FINDINGS.md. Your verdict needs the line `Clean list items in the report: N of %d`." % len(clean)),
        } if clean is not None else None,
        "delivery_evidence_withheld": not include_delivery_evidence,
        "delivery_scenarios": _bounded(scenarios),
        "reviewer_responsibility": (
            "Identify missing risks, author distinct adversarial checks, execute them, "
            "and record an independent semantic verdict."
        ),
    }
    if request.get("phase") == "final_acceptance":
        # Owner 2026-09-30: the final review ends with the whole app, end to
        # end, and a plain statement of whether the owner's task is done.
        brief["final_stage"] = {
            "end_to_end": (
                "Start the whole app from the candidate (its own ports and data, never the "
                "owner's running copy), walk the owner's path from start to finish on the "
                "running or rendered surface, and compare what happens with the expected "
                "result in the confirmed requirements. Make the walk a Challenge Ledger row."
            ),
            "verdict_first_line": "TASK DONE: YES|NO — <expected result> vs <what happened>",
            "rule": (
                "PASS always means TASK DONE: YES. Walk the whole path, not a fragment; do not "
                "hunt boundaries that never or only rarely happen - note them as non-blocking. "
                "This product serves one person on one computer (owner 2026-11-05): a theoretical variant of a case already handled "
                "(another spelling of the same call, a path a solo user never takes) is a note, never a blocker or another round. "
                "Code documentation is the exception (owner 2026-11-15): in a file this task created or changed, a missing opening "
                "note on what the file does, a missing takes-and-returns line on a function added or changed, or a missing why-comment "
                "where the reason is not obvious is a bug: FAIL, naming each gap by file:line. The wording or style of a note that is "
                "there, and files the task did not touch, are never a finding. "
                "Only bugs fail a review (D-024, owner 2026-11-22). An agreed requirement you could not really run is never a FAIL "
                "and never an owner card: write a line 'Not run for real: <requirement> - <what refused>' and judge the rest; the "
                "board lists it as not tested for real and the CTO gets it run. A process limit not tied to an agreed requirement is "
                "a 'Process note:' line."
            ),
        }
        # 2026-11-15 (PropDesk Public): a requirement the Reviewer's early checks did not fully check ("Replace visible PropDesk
        # branding", covered only by another requirement's home-page check) passed on the screen while 52 old names stayed in the code.
        block = confirmation.get("contract_check") or {}
        results = block.get("results") or {}
        reasons = block.get("did_not_run") or {}
        labels = [item for item in (block.get("labels") or []) if isinstance(item, dict)]
        unchecked = []
        for item in labels:
            outcome = str(results.get(str(item.get("n"))) or "")
            # a "checked" label says a check was declared, not that it ran: a check that failed or did not run counts as not checked
            if item.get("label") != contract_check.CHECKED or outcome in ("failed", "did_not_run"):
                entry = {key: item.get(key, "") for key in ("n", "criterion", "label", "coverage", "reason", "note")}
                if outcome:
                    entry["last_run"] = outcome + (f": {_text(reasons.get(str(item.get('n'))))}" if reasons.get(str(item.get("n"))) else "")
                unchecked.append(entry)
        if unchecked:
            brief["final_stage"]["not_checked_in_advance"] = unchecked[:MAX_ITEMS]
        # task 2026-11-23_real-scenario-run: NMHP ran the owner's whole scenario through the app with the real AI tools; the
        # Reviewer judges its saved result (the one not-run exception)
        from harness import environment_check, review_rounds
        needs = ((state.get("environment_checks") or {}).get(task) or {}).get("needs") or {}
        if environment_check.real_run_required(state, task, needs) and needs.get("real_output"):
            saved = environment_check.evidence_of(state, task, _text(request.get("reviewed_commit")))
            brief["final_stage"]["real_scenario"] = {
                "scenario": _text(needs.get("real_scenario")), "files": _bounded(list(needs.get("real_data") or [])),
                "saved_result": saved, "evidence_folder": str(Path(saved).parent) if saved else "",
                "rule": ("Open saved_result and judge it as the owner would against the contract: complete, about the given files, no "
                         "error text, nothing invented. A PASS carries the line '" + review_rounds.SCENARIO_JUDGED + " <saved_result>' "
                         "with what you found. This is the one exception to not-tested: if you could not judge it, write "
                         "'Not run for real: real scenario - <why>', which is a FAIL, never a PASS."),
            }
        # task 2026-11-24_tdd-examples-first: every requirement of the accepted contract is tested for real by the end. The list is the
        # accepted contract's own numbered requirements with their examples; with no such list the Reviewer files it first.
        if block.get("rules") == 2 and not confirmation.get("small_change") and brief["process"]["task_kind"] == "development":
            from harness import examples_first
            criteria = (((state.get("requirement_proposals") or {}).get(task) or {}).get("contract_check") or {}).get("criteria") or []
            rows = examples_first.inventory(criteria)
            need = [item["n"] for item in rows if not examples_first.stored_test_passed(item, criteria, results)]
            brief["final_stage"]["examples_first"] = {
                "requirements": [{"n": item["n"], "requirement": _text(item.get("plain") or item.get("text")), "examples": _bounded(list(item.get("examples") or [])),
                                  "stored_test": "passed on this version" if item["n"] not in need else "none that counts"} for item in rows][:MAX_ITEMS],
                "need_a_real_test_in_this_review": need[:MAX_ITEMS],
                "result_must_contain": _bounded(list(block.get("result_must_contain") or [])),
                "examples_approved_before_the_build": bool(rows) and not block.get("late_inventory"),
                "rule": (
                    ("Nothing was prepared before the build. FIRST file the numbered requirements of the whole accepted text, each with its plain "
                     "line and examples, with contract-check-submit (same format as the early look; checks optional; no questions). " if not rows else
                     "First reconcile this list with the whole accepted requirements text; a requirement it left out is added with "
                     "contract-check-correct --criterion <next number> and a JSON file carrying text, plain and examples. ")
                    + "Then, for every number under need_a_real_test_in_this_review, your Challenge Ledger has a row that runs one of its examples "
                    "through the real program and names the number in a `Requirement` column (`3` or `3, 5`; one row may name several; these rows "
                    "are outside the twelve-row guidance), or your summary has a line `Not run for real: requirement <n> - <why>`. A PASS without "
                    "one of the two for each number is refused, to correct; it is not a failed review. "
                    + ("For each line of result_must_contain, your summary has `Result item <k>: MET - <where in the result>`; `NOT MET` means the "
                       "result lacks what the owner was shown it would contain: record FAIL. " if block.get("result_must_contain") else "")
                ),
            }
        # always at the final review (Codex R1-1): the early criteria are not an inventory, a line they left out has no label at all
        brief["final_stage"]["verify_yourself"] = (
                ("No requirement was checked in advance (no early checks were recorded). " if not labels else
                 "Each requirement under not_checked_in_advance had no passed check of its own before this review. " if unchecked else
                 "Every early criterion has a passed check, but the criteria may not cover every line. ")
                + "Reconcile the whole of requirements.text, the owner's accepted words, line by line, not only the short criteria: "
                "the criteria may have shortened or left out a line. Verify each line that no passed check covers yourself and record "
                "how. A rename, a removal, or a change required everywhere is verified by searching the delivered code for what must "
                "be gone, never by the screen alone, and is never a wording note. One that is not met is a missing deliverable, except "
                "where the owner waived it or closed it (risk_and_scope and requirements.owner_decisions)."
            )
        if brief["process"]["task_kind"] == "analysis":
            brief["final_stage"]["end_to_end"] = (
                "Code analysis: do NOT start the app. The deliverable is the report, so the walk is opening FINDINGS.md exactly as the owner "
                "receives it, checking every finding against the code, and comparing the report with the confirmed requirements."
            )
        saved_data_info = request.get("saved_data") or {}
        if saved_data_info.get("rules"):
            hint_paths = _bounded(list(saved_data_info.get("hint_paths") or []))
            brief["final_stage"]["saved_data"] = {
                "delivery_declared_changed": bool(saved_data_info.get("declared_changed")),
                "delivery_description": _text(saved_data_info.get("description")),
                "previous_version_state": _text(saved_data_info.get("previous_state")),
                "previous_commit": _text(saved_data_info.get("previous_commit")),
                "hint": hint_paths,
                "instruction": (
                    (
                        "These paths look like they might change saved data (migration/schema location, or an added "
                        "destructive SQL statement): " + ", ".join(hint_paths) + ". This is a hint only — it never "
                        "decides the result; make your own call."
                    ) if hint_paths else
                    "No path looks like it changes saved data by name or added SQL. This is a hint only — make your own call."
                ),
                "required_verdict_line": (
                    'Exactly one line starting "Saved data:" is required in your verdict summary, next to your '
                    '"Security check:" line. One of: "Saved data: unchanged" (refused if Delivery declared a change, or '
                    'if the hint above is non-empty and no reason is given after the dash); "Saved data: unchanged — '
                    '<why the hinted files do not change saved data>"; "Saved data: changed — <what> — upgrade check '
                    '<row id>: passed" (row must be a certified PASSED result of this review); "Saved data: changed — '
                    '<what> — upgrade check: not run (<why>)"; "Saved data: changed — <what> — first version, nothing '
                    'to upgrade" (only when previous_version_state above is "first"); or "Saved data: changed — <what> '
                    '— upgrade check: missing <the missing parts>" (this verdict must be FAIL).'
                ),
            }
        if brief["risk_and_scope"]["owner_waived_deliverables"]:
            brief["final_stage"]["owner_waivers"] = (
                "The owner waived the deliverables listed under risk_and_scope.owner_waived_deliverables "
                "(the owner's words and date are there). They are not required and take precedence over "
                "the confirmed requirements text, which stays unchanged as history: judge TASK DONE on the "
                "remaining deliverables and name the waiver in the verdict."
            )
    encoded = json.dumps(brief, sort_keys=True, separators=(",", ":")).encode("utf-8")
    brief["sha256"] = hashlib.sha256(encoded).hexdigest()
    return brief
