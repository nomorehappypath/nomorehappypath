#!/usr/bin/env python3
# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Zero-config local Mission Control for the visible development harness."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default as email_default
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness.local_server import ThreadingHTTPServer
from harness import board, board_surface, child_process, cli_capabilities, contract, control, git_process, global_settings, workspace_settings, release_coordinator, lifecycle_metrics, runtime_identity
from harness import upload_on_accept
from harness import platform_support, web_guard, agent_view, test_machine, failure_words, review_rounds, review_cost, difficulty_note, revert_proof, code_quality, cost_center, story
from harness.project_context import ProjectRoot, add_context_arguments, context_cli_arguments, context_from_args, project_context


OWNER_DIRECTIVE_EXTENSIONS = {".md", ".txt"}
# Backlog #7: the Mission Control lines for what the harness did by itself.
HARNESS_ACTION_EVENTS = {
    "agent_restart_requested", "agent_restarted_by_harness", "reviewer_started_by_harness", "self_heal_retired_reviewer", "self_heal_failed", "self_heal_gave_up",
    "agent_stall_step", "agent_replacement_requested", "replacement_handoff_failed",
    # 2026-10-15: the CTO acted instead of asking the owner, or its stated default was applied after the deadline
    "cto_acted", "owner_default_applied",
}
HARNESS_ACTION_LINES = 5
# A "replacing the Delivery Agent" line describes something under way. Once one of these later events exists for the same task
# (the fresh attempt started work, the review passed, the release was prepared or the owner decided) the line is history, not news.
REPLACEMENT_ENDED_BY = {
    "task_resumed", "release_routing_requested", "development_complete", "visual_test_required",
    "owner_release_decision_recorded", "git_acceptance_completed", "delivery_stopped_after_acceptance",
}
DASHBOARD_REVIEW_LIMIT_PER_TASK = 40


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="harness-viewer-version" content="__VIEWER_VERSION__">
<meta name="harness-runtime-commit" content="__RUNTIME_COMMIT__">
<title>NoMoreHappyPath</title>
<link rel="icon" type="image/png" href="favicon.png?v=2">
<style>
:root{--ink:#18212b;--muted:#687583;--line:#dce3e8;--paper:#f7f9fb;--card:#fff;--nav:#0d1728;--blue:#155eef;--blue-soft:#eaf1ff;--green:#067647;--green-soft:#e7f6ee;--amber:#b54708;--amber-soft:#fff1db;--red:#b42318;--red-soft:#ffebe9}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.45 Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}.wrap{max-width:1360px;margin:auto;padding:34px 28px 56px}.top,.launch,.row,.task-head{display:flex;justify-content:space-between;gap:18px;align-items:flex-start}.top{border-bottom:1px solid var(--line);padding-bottom:24px}.eyebrow{font-size:12px;font-weight:750;letter-spacing:.09em;color:var(--blue);text-transform:uppercase}.back-link{display:inline-block;font-size:13px;font-weight:700;color:var(--blue);text-decoration:none;margin-bottom:10px}.back-link:hover{text-decoration:underline}#board-offline{position:fixed;inset:0;background:rgba(247,249,251,.97);display:none;align-items:center;justify-content:center;z-index:50}#board-offline.show{display:flex}#board-offline .panel{max-width:440px;text-align:center;padding:30px}#board-offline h2{margin:0 0 8px}h1{font-size:30px;line-height:1.12;letter-spacing:-.04em;margin:5px 0 8px}h2{font-size:17px;margin:0}h3{font-size:16px;margin:0}.sub,#updated,.section>p,.launch p,small{color:var(--muted)}.live{display:inline-flex;gap:8px;align-items:center;background:var(--green-soft);color:var(--green);border-radius:999px;padding:7px 11px;font-size:13px;font-weight:700}.dot{width:7px;height:7px;border-radius:50%;background:currentColor}.panel{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;box-shadow:0 1px 2px #1018280a}.launch{align-items:center;margin-top:24px}.launch p,.section>p{margin:4px 0 0}.actions{display:flex;gap:9px;flex-wrap:wrap}button{appearance:none;border:0;border-radius:8px;background:var(--blue);color:#fff;padding:10px 13px;font:inherit;font-weight:700;cursor:pointer}button:hover{filter:brightness(.94)}button.secondary{background:var(--blue-soft);color:#174ea6}.actions a.conversation-link{display:inline-flex;align-items:center;box-sizing:border-box;border-radius:8px;background:var(--blue-soft);color:#174ea6;padding:7px 10px;font:inherit;font-size:13px;font-weight:700;text-decoration:none;line-height:normal}.actions a.conversation-link:hover{text-decoration:none;filter:brightness(.97)}button.stop{background:var(--red-soft);color:var(--red)}.task-actions{display:flex;gap:10px;align-items:center;margin-top:12px}.security-choice{display:block;margin-top:12px;padding:10px 12px;border:1px solid var(--line,#dde3ee);border-radius:10px}.security-choice label{font-weight:650;display:flex;gap:8px;align-items:center;cursor:pointer}.security-choice input[type=checkbox]{width:16px;height:16px}.security-choice small{display:block;color:var(--muted);margin-top:4px}.security-choice .notice{margin-top:4px;min-height:0}.task-actions small{color:var(--muted)}button:disabled{background:#e4e8ec;color:#8994a0;cursor:not-allowed}.notice{margin-top:13px;color:var(--muted);min-height:22px}
.waiting-banner{margin:14px 0 0;padding:16px 20px;border-radius:14px;background:var(--red);color:#fff;font-size:17px;font-weight:800;line-height:1.35;box-shadow:0 12px 32px rgba(180,35,24,.28);animation:waiting-blink 1.1s steps(2,start) infinite}
.waiting-banner p{margin:6px 0 0;font-size:15px;font-weight:600}
.limit-notice{margin:14px 0 0;padding:14px 18px;border-radius:12px;background:#fff7e0;color:#4a3500;border:1px solid #e3c766;font-size:15px;line-height:1.4}.limit-notice p{margin:4px 0}
@media (prefers-color-scheme:dark){.limit-notice{background:#3a2f0d;color:#f4e3a6;border-color:#7a6420}}
.badge.tone-limit{background:#e3c766;color:#3a2a00}
.waiting-banner small{display:block;margin-top:8px;font-size:13px;font-weight:500;opacity:.92}
@keyframes waiting-blink{50%{background:#7a1610}}
@media (prefers-reduced-motion:reduce){.waiting-banner{animation:none;outline:4px solid #7a1610}}
.badge.tone-waiting{background:var(--red);color:#fff;animation:waiting-blink 1.1s steps(2,start) infinite}
@media (prefers-reduced-motion:reduce){.badge.tone-waiting{animation:none}}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:20px 0}.stat{padding:16px}.stat strong{display:block;font-size:29px;letter-spacing:-.05em}.stat span{color:var(--muted);font-size:13px}.layout{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(360px,1fr);gap:18px}.section{margin-top:18px}.empty{border:1px dashed #c7d1db;border-radius:10px;padding:24px;color:var(--muted);text-align:center}.task,.queue,.session,.agent-row{border-top:1px solid var(--line);padding:16px 0}.task:first-of-type,.queue:first-of-type,.session:first-of-type,.agent-row:first-of-type{border-top:0}.task-key{font-size:12px;font-weight:700;color:var(--muted);margin-top:4px}.task-static{display:block}.task-dynamic{margin-top:14px;border:1px solid var(--line);border-radius:10px;background:#f7f9fc;padding:11px 14px 14px}.task-dynamic .progress{margin-top:10px}.live-label{display:inline-flex;align-items:center;gap:7px;font-size:11px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--blue)}.live-label::before{content:"";width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 0 3px var(--green-soft)}.task-usage{margin:6px 0 0;font-size:13px;color:var(--ink)}.task-usage:empty{display:none}.badge{display:inline-block;border-radius:999px;padding:4px 8px;font-size:11px;font-weight:800;white-space:nowrap}.tone-ready{background:var(--green-soft);color:var(--green)}.tone-repair{background:var(--red-soft);color:var(--red)}.tone-active{background:var(--amber-soft);color:var(--amber)}.tone-muted{background:#edf1f4;color:#596775}.progress{height:8px;background:#e8edf1;border-radius:8px;overflow:hidden;margin:13px 0 7px}.progress i{display:block;height:8px;border-radius:8px;background:var(--blue)}.progress i.repair{background:var(--red)}.progress i.ready{background:var(--green)}.meta{display:flex;gap:14px;flex-wrap:wrap;color:var(--muted);font-size:13px}.cto-chip{display:inline-flex;align-items:center;border:1px solid #b8c9e8;border-radius:999px;background:var(--blue-soft);color:#174ea6;padding:4px 9px;font-size:12px;font-weight:800}.next{margin-top:13px;background:#f5f8ff;border-left:3px solid var(--blue);padding:10px 12px;border-radius:0 7px 7px 0;color:#27476f;font-size:13px}.delivery-brief{margin-top:12px;background:#f8fafc;border:1px solid var(--line);border-radius:8px;padding:10px 12px;font-size:13px}.delivery-brief strong{color:#27476f}.delivery-brief p{margin:3px 0 8px;color:var(--ink)}.directive{margin:12px 0;border:1px solid var(--line);border-radius:8px;background:#fbfcfe}.directive-title{padding:9px 11px;color:#27476f;font-size:13px;font-weight:800;border-bottom:1px solid var(--line)}.directive-body{height:180px;max-height:180px;overflow-y:scroll;overscroll-behavior:contain;padding:10px 14px 14px;font-size:13px}.directive-body h4{font-size:14px;margin:12px 0 5px}.directive-body p{margin:6px 0;color:var(--ink)}.directive-body ul,.directive-body ol{margin:5px 0 8px;padding-left:22px}.directive-body li{margin:3px 0}.directive-body code{background:#edf1f4;border-radius:3px;padding:1px 3px}.agent-row .meta-line{color:var(--muted);font-size:12px;margin-top:3px}.status-button{padding:7px 10px;font-size:13px}.session{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:12px}.session strong{display:block}.session small{display:block;margin-top:4px}.audit{margin-top:18px}.audit summary{cursor:pointer;color:var(--muted);font-weight:700}.audit pre{margin:12px 0 0;padding:14px;border-radius:8px;background:#111827;color:#e5edf6;overflow:auto;white-space:pre-wrap;font-size:12px}dialog{border:0;border-radius:14px;box-shadow:0 24px 64px #10182844;width:min(560px,calc(100% - 32px));padding:0}dialog::backdrop{background:#10182866}.modal{padding:24px}.modal h2{margin:0 0 6px;font-size:20px}.modal dl{margin:0}.modal dt{font-size:12px;font-weight:750;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;margin-top:12px}.modal dd{margin:3px 0 0}.modal-actions{display:flex;justify-content:flex-end;gap:9px;margin-top:18px}dialog.screens-dialog{width:min(1100px,calc(100% - 32px))}#screens-frame{width:100%;height:min(70vh,760px);border:1px solid var(--line);border-radius:8px;background:#fff}.screens-note{color:var(--muted);font-size:13px;margin:0 0 6px}.screens-name{font-weight:750;margin:6px 0}.screens-pos{align-self:center;color:var(--muted);font-size:13px}.screens-none{font-size:13px;margin:8px 0}@media(max-width:900px){.top,.launch{display:block}.actions{margin-top:15px}.stats,.layout{grid-template-columns:1fr}.wrap{padding:24px 16px}}
.attempts{margin:8px 0;padding:8px 10px;border:1px solid #e3b4a8;border-radius:8px;background:#fff6f3;font-size:13px}.attempts summary{cursor:pointer;font-weight:600;margin-top:4px}.attempts ul{margin:6px 0 0;padding-left:18px}.attempt-tech{white-space:pre-wrap;word-break:break-word;font-size:12px;margin:2px 0 8px}
.harness-actions{border:1px solid #b8c9e8;background:#f7faff}.harness-actions h2{margin:0 0 6px;font-size:16px}.harness-actions ul{margin:0;padding-left:20px}.harness-actions li{margin:4px 0}.harness-actions li.gave-up{color:#8a2c1f;font-weight:700}.harness-actions small{color:var(--muted)}.owner-actions{border:2px solid #d58b82;background:#fff6f4}.owner-actions h2{margin:0 0 6px}.owner-action{margin:10px 0;padding:12px 14px;border:1px solid #e3b7b0;border-radius:9px;background:#fff}.owner-action strong{display:block;font-size:15px;margin-bottom:4px}.owner-action p{margin:4px 0 8px}.owner-action pre{margin:6px 0;padding:10px 12px;background:#f4f4f4;border-radius:7px;font-size:13px;white-space:pre-wrap;overflow-wrap:anywhere;user-select:all}.owner-action .actions{display:flex;gap:8px;align-items:center}.owner-action small{color:#5b4a46}.release-response{margin-top:14px;padding:14px;border:1px solid #b8c9e8;border-radius:9px;background:#f7faff}.release-response h4{margin:0 0 4px;font-size:14px}.release-response p{margin:4px 0 10px;color:var(--muted)}.release-response .actions{margin-top:8px}.release-response.recorded{border-color:#b6dfc8;background:var(--green-soft)}.release-response.recorded strong{color:var(--green)}.owner-test-plan{margin:10px 0 12px;padding:10px 12px;border-left:3px solid var(--blue);background:#fff}.owner-test-plan strong{color:#174ea6}.owner-test-plan ol{margin:7px 0 0;padding-left:22px}.owner-test-plan li{margin:5px 0;color:var(--ink)}.release-reason{max-height:180px;margin:10px 0;padding-left:11px;overflow:auto;border-left:3px solid #d58b82;scrollbar-gutter:stable}.release-reason span{display:block;color:var(--muted);font-size:11px;font-weight:800;text-transform:uppercase}.release-reason p{margin:3px 0;color:var(--ink);white-space:pre-wrap;overflow-wrap:anywhere}
.delivered-documents{margin:0 0 12px;padding:12px 14px;border:1px solid #b6dfc8;border-radius:9px;background:var(--green-soft)}.delivered-documents strong{display:block;font-size:14px;color:var(--green);margin-bottom:6px}.delivered-documents ul{margin:0;padding-left:20px}.delivered-documents li{margin:5px 0;font-size:14px}.delivered-documents a{font-weight:700;color:#174ea6}.delivered-documents small{display:block;color:var(--muted);margin-top:6px}.delivered-documents .unavailable{color:#8a2c1f}#attention.blocked{border:2px solid var(--red);background:var(--red-soft)}#attention.blocked h2{color:var(--red)}.owner-action.blocked{border:2px solid var(--red);background:var(--red-soft)}.owner-action.blocked strong{color:var(--red);font-size:16px}.owner-action.blocked p{white-space:pre-line;color:#5c1410}.owner-action .card-links{margin:6px 0 8px}.owner-action .card-links a{font-weight:700;color:#174ea6;margin-right:12px}.owner-action .card-links small{display:block;color:#5b4a46;margin-top:4px}.release-build{margin:0 0 12px;padding:12px 14px;border:1px solid #8fbfa4;border-radius:9px;background:var(--green-soft)}.release-nodownload{margin:0 0 12px;padding:12px 14px;border:1px solid #d9b45a;border-radius:9px;background:#fff8e1;color:#1d1d1f}.release-nodownload strong{display:block;margin-bottom:6px}.release-build strong{color:var(--green)}.release-build.failed{border-color:#d58b82;background:var(--red-soft)}.release-build.failed strong{color:var(--red)}.release-build .build-files{margin:6px 0;padding-left:20px}.release-build .build-files li{margin:6px 0;overflow-wrap:anywhere}.release-build .build-download{display:inline-block;margin-left:8px;padding:6px 12px;border-radius:8px;background:var(--green);color:#fff;font-weight:700;text-decoration:none}.release-build .build-how p{margin:5px 0}.release-build .build-how ol{margin:4px 0 8px;padding-left:22px}.release-build .build-problem{color:var(--red)}
.release-preview{margin:0 0 12px;padding:12px 14px;border:1px solid #b8c9e8;border-radius:9px;background:#fff}.release-preview strong{color:#174ea6}.release-preview.ready{border-color:#8fbfa4;background:var(--green-soft)}.release-preview.ready strong{color:var(--green)}
.upload-card .spin{display:inline-block;width:12px;height:12px;margin-right:8px;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:view-app-spin .8s linear infinite;vertical-align:-2px}@media (prefers-reduced-motion: reduce){.upload-card .spin{animation-duration:2.4s}}
.release-preview .view-app .spin{display:inline-block;width:12px;height:12px;margin-right:8px;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:view-app-spin .8s linear infinite;vertical-align:-2px}@keyframes view-app-spin{to{transform:rotate(360deg)}}@media (prefers-reduced-motion: reduce){.release-preview .view-app .spin{animation-duration:2.4s}}.release-preview .preview-log-details{margin-top:6px}.release-preview .preview-log-details summary{cursor:pointer}
.release-preview .preview-where{margin:8px 0 0;word-break:break-all}.release-preview .preview-where small{color:var(--muted)}.release-preview.failed{border-color:#d58b82;background:var(--red-soft)}.release-preview.failed strong{color:var(--red)}.release-preview p{margin:5px 0 8px;color:var(--muted)}.release-preview .preview-link{display:inline-block;padding:9px 16px;border-radius:8px;background:var(--green);color:#fff;font-weight:700;text-decoration:none}.release-preview .preview-link:focus-visible{outline:3px solid #174ea6;outline-offset:2px}.preview-log{max-height:140px;margin:8px 0;padding:8px 10px;overflow:auto;background:#fff;border:1px solid var(--line);border-radius:7px;font-size:11px;white-space:pre-wrap;overflow-wrap:anywhere}.preview-setup{display:flex;gap:8px;flex-wrap:wrap}.preview-setup input{flex:1;min-width:240px;border:1px solid #b8c4cf;border-radius:8px;padding:9px 11px;font:inherit}.preview-hint{font-size:12px}
.modal label{display:block;margin-top:14px;font-size:13px}.modal textarea{display:block;width:100%;min-height:150px;margin-top:6px;border:1px solid var(--line);border-radius:8px;padding:10px;font:inherit;resize:vertical}.modal input[type=file]{display:block;width:100%;margin-top:6px}.modal small{display:block;margin-top:6px}.directive-file-panel{margin-top:14px;padding:11px 12px;border:1px solid var(--line);border-radius:8px;background:#f8fafc}.directive-file-panel label{margin-top:0}.input-valid{color:var(--green)}.input-error{color:var(--red)}.wish-list-items{list-style:none;margin:14px 0 0;padding:0}.wish-item{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px 0;border-bottom:1px solid var(--line)}.wish-item:last-child{border-bottom:0}.wish-number{color:var(--muted);font-weight:700;min-width:1.6em}.wish-attachments{display:block;margin-top:4px;font-size:12px}.wish-attachments a{color:var(--blue);text-decoration:none}.wish-attachments a:hover{text-decoration:underline}
.terminal-color{display:inline-flex;align-items:center;gap:5px;margin-top:5px;color:var(--muted);font-size:12px}.terminal-color-swatch{display:inline-block;width:12px;height:12px;border-radius:3px;border:1px solid #8994a0;vertical-align:-1px}
.history-panel{margin-top:18px}.history-details>summary{display:flex;justify-content:space-between;align-items:center;gap:16px;cursor:pointer}.history-count{color:var(--muted);font-size:13px;font-weight:600}.history-intro{margin:8px 0 0;color:var(--muted);font-size:13px}.history-search{width:min(100%,560px);margin-top:12px;border:1px solid #b8c4cf;border-radius:8px;padding:9px 11px;font:inherit}.history-search-status{margin:6px 0;color:var(--muted);font-size:13px}.history-list{height:520px;max-height:60vh;overflow-y:scroll;overscroll-behavior:contain;margin-top:10px;border:1px solid var(--line);border-radius:9px;padding:0 12px;background:#fbfcfe}.history-date-group{border-top:1px solid var(--line)}.history-date-group:first-child{border-top:0}.history-date-group>summary{display:flex;justify-content:space-between;gap:12px;cursor:pointer;padding:13px 2px;color:var(--blue);font-size:12px;font-weight:800;text-transform:uppercase}.history-date-count{color:var(--muted);text-transform:none}.history-date-items{padding-left:16px}.history-item{border-top:1px solid var(--line);padding:13px 0}.history-item:first-child{border-top:0}.history-item-head{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}.history-item h3{font-size:15px}.history-item .task-key{margin-top:2px}.history-time{color:var(--muted);font-size:12px;white-space:nowrap}.history-meta{display:flex;gap:12px;flex-wrap:wrap;margin-top:7px;color:var(--muted);font-size:13px}.history-empty{border:1px dashed #c7d1db;border-radius:10px;padding:18px;color:var(--muted);text-align:center;margin:12px 0}.history-match{margin-top:9px;padding:8px 10px;border-radius:7px;background:var(--amber-soft);font-size:13px}.history-match mark{background:#ffd98b}.history-directive{margin-top:10px;border:1px solid var(--line);border-radius:8px;background:#fff}.history-directive-title{padding:8px 11px;color:#27476f;font-size:12px;font-weight:800;border-bottom:1px solid var(--line)}.history-directive-body{height:150px;max-height:150px;overflow-y:scroll;overscroll-behavior:contain;padding:10px 14px 14px;font-size:13px}.history-directive-body h4{font-size:14px;margin:10px 0 5px}.history-directive-body p{margin:5px 0;color:var(--ink)}.history-directive-body ul,.history-directive-body ol{margin:5px 0 8px;padding-left:22px}.history-directive-body li{margin:3px 0}.history-directive-body code{background:#edf1f4;border-radius:3px;padding:1px 3px}.findings-panel{margin-top:18px}.findings-intro{margin:8px 0 0;color:var(--muted);font-size:13px}.finding-card{border:1px solid var(--line);border-radius:10px;padding:14px;margin-top:12px;background:#fff}.finding-card h3{font-size:15px;margin:0 0 4px}.finding-card p{margin:6px 0;color:var(--ink)}.finding-meta{display:flex;gap:10px;flex-wrap:wrap;color:var(--muted);font-size:12px}.finding-evidence{margin-top:8px;padding:8px 10px;border-radius:7px;background:#f8fafc;color:var(--muted);font-size:12px}.finding-card .actions{margin-top:11px}.finding-card.queued{border-color:#b8c9e8;background:#f7faff}.finding-card.dismissed{border-color:#b6dfc8;background:var(--green-soft)}.finding-limit{margin-top:10px;color:var(--muted);font-size:12px}
.settings-panel{margin-top:18px}.settings-details>summary{display:flex;justify-content:space-between;gap:16px;align-items:center;cursor:pointer}
/* A flex summary drops the browser's disclosure triangle, so a collapsible
   panel looks like a fixed window. Draw the caret back explicitly. */
.settings-details>summary,.history-details>summary{list-style:none}.settings-details>summary::-webkit-details-marker,.history-details>summary::-webkit-details-marker{display:none}.summary-end{display:inline-flex;align-items:center;gap:10px}.summary-caret{flex:none;width:7px;height:7px;border-right:2px solid var(--muted);border-bottom:2px solid var(--muted);transform:rotate(-45deg);transition:transform .15s ease}.settings-details[open]>summary .summary-caret,.history-details[open]>summary .summary-caret{transform:rotate(45deg)}@media(prefers-reduced-motion:reduce){.summary-caret{transition:none}}.settings-grid{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;margin-top:14px}.settings-grid input{width:100%;border:1px solid #b8c4cf;border-radius:8px;padding:9px 11px;font:inherit}.settings-provider{margin-top:14px;border-top:1px solid var(--line);padding-top:12px}.settings-provider strong{display:block}.settings-provider code{display:block;margin-top:4px;color:var(--muted);font-size:12px;overflow-wrap:anywhere}.settings-warning{margin-top:8px;color:#7a3b00;background:var(--amber-soft);border-radius:7px;padding:8px 10px;font-size:13px}.settings-actions{margin-top:12px;display:flex;gap:9px;flex-wrap:wrap}
</style>
<style>.progress-heading{display:flex;justify-content:space-between;gap:12px;margin-top:12px;font-size:13px}.progress-heading span{color:var(--muted);text-align:right}.task-dynamic .progress{margin-top:6px}.whole-task-steps{margin:8px 0 0;padding-left:22px;font-size:13px;line-height:1.6}.whole-task-steps li.step-todo{color:var(--muted)}.whole-task-steps li.step-now{font-weight:600}.whole-task-steps .step-mark{display:inline-block;min-width:62px;color:var(--muted);font-weight:400}.whole-task-steps li.step-done .step-mark{color:var(--green)}</style>
<style>.launch-choice{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:12px}.launch-choice label{display:flex;flex-direction:column;gap:4px;font-size:13px;color:var(--ink)}.launch-choice select,.launch-choice input{font:inherit;padding:7px 8px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);min-width:0;max-width:100%}.launch-choice input[hidden]{display:none}.launch-choice-note{margin:8px 0 0;font-size:13px;color:var(--ink)}.launch-choice-note.bad{color:#9b1c1c}.launch-choice-origin{margin:6px 0 0;font-size:13px}.modal-links{margin-top:8px;font-size:13px}@media(max-width:600px){.launch-choice{grid-template-columns:1fr}}.color-options{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:16px}.color-choice{display:flex;align-items:center;gap:9px;border:1px solid var(--line);border-radius:9px;padding:10px;background:#fff;color:var(--ink);cursor:pointer}.color-choice:hover{border-color:var(--blue)}.color-choice input{accent-color:var(--blue)}.color-swatch{width:24px;height:24px;border-radius:6px;border:1px solid #9aa6b2;display:inline-block}</style>
<style>.requirements-confirmation{margin:12px 0;border:1px solid #b6dfc8;border-radius:8px;background:var(--green-soft);padding:10px 12px}.requirements-title{color:var(--green);font-weight:800;font-size:13px}.requirements-body{margin-top:5px;font-size:13px}.requirements-body p{margin:4px 0;color:var(--ink)}.requirements-confirmation small{display:block;margin-top:8px;color:var(--muted)}.requirements-pending{border-left-color:var(--amber);background:var(--amber-soft);color:#6b3a08}.contract-questions{margin:10px 0;padding:10px 12px;border:1px solid #b8c9e8;border-radius:8px;background:#f7faff}.cq{border:0;margin:10px 0;padding:0}.cq legend{font-weight:700;padding:0}.cq-option{display:block;margin:5px 0;font-weight:500}.cq-option input[type=text]{width:min(100%,360px);margin-left:6px;font:inherit}.checked-in-advance{margin-top:10px;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:#fff}.checked-in-advance-list{margin:6px 0;padding-left:20px}</style>
<style>.requirements-section{border-top:1px solid #cce6d7;padding-top:8px;margin-top:8px}.requirements-section:first-child{border-top:0;padding-top:0;margin-top:0}.requirements-section h4{font-size:12px;color:#286344;margin:0 0 3px;text-transform:uppercase}.requirements-section ul,.requirements-section ol{margin:5px 0 8px;padding-left:22px}.requirements-section li{margin:5px 0;overflow-wrap:anywhere}.scope-change{border-left:3px solid var(--amber);padding:7px 10px;margin-top:8px;background:var(--amber-soft)}.scope-change small{display:block}.cto-task-list{max-height:min(52vh,520px);overflow:auto;overscroll-behavior:contain;border-top:1px solid var(--line);margin-top:14px}.cto-task{padding:12px 0;border-bottom:1px solid var(--line)}.cto-task:last-child{border-bottom:0}.cto-task h3{font-size:14px}.cto-task p{margin:5px 0}.cto-task .row{align-items:center}.task-counts{font-weight:750;color:#27476f}</style>
<style>.history-requirements{margin-top:10px;border:1px solid #b6dfc8;border-radius:8px;background:var(--green-soft);padding:9px 11px}.history-requirements-title{color:var(--green);font-size:12px;font-weight:800}.history-requirements-body{margin-top:5px;font-size:13px}.history-requirements-body p{margin:4px 0}.history-requirements small{display:block;margin-top:6px;color:var(--muted)}</style>
<style>.test-ledger{margin-top:12px;border:1px solid var(--line);border-radius:8px;background:#fbfcfe;padding:10px 12px;min-width:0;max-width:100%}.test-ledger+.test-ledger{margin-top:8px}.test-ledger h3{font-size:13px;color:#27476f;margin:0}.test-ledger-list{list-style:none;margin:7px 0 0;padding:0}.test-ledger-list li{display:grid;grid-template-columns:1.35em minmax(0,1fr);gap:2px 7px;margin:7px 0;align-items:start}.test-ledger-description{grid-column:2;min-width:0;overflow-wrap:anywhere;word-break:break-word}.test-ledger-check{grid-row:1 / span 2;display:inline-block;width:1.35em;font-weight:900;line-height:1.45}.test-ledger-check.passed{color:var(--green)}.test-ledger-check.failed{color:var(--red)}.test-ledger-check.pending{color:var(--muted)}.test-ledger-check.exception{color:var(--amber)}.test-ledger-state{grid-column:2;color:var(--muted);font-size:12px;font-weight:700}.test-ledger-check.failed+.test-ledger-description+.test-ledger-state{color:var(--red)}.test-ledger-check.exception+.test-ledger-description+.test-ledger-state{color:var(--amber)}.test-ledger-empty{margin:7px 0 0;color:var(--muted);font-size:13px;overflow-wrap:anywhere}.evidence-attempt{margin-top:12px;padding-top:10px;border-top:1px solid var(--line)}.evidence-attempt:first-of-type{border-top:0}.evidence-attempt-label{font-size:12px;font-weight:800;color:var(--muted)}.evidence-attempt-status{margin:3px 0 0;color:var(--muted);font-size:12px}@media(max-width:480px){dialog{width:calc(100% - 16px)}.modal{padding:18px}.test-ledger{padding:9px}.history-date-items{padding-left:6px}.history-item-head{display:block}.history-time{display:block;margin-top:4px;white-space:normal}}</style>
<style>.owner-clarifications{margin:12px 0;border:1px solid #b8c9e8;border-radius:8px;background:#f7faff;padding:10px 12px}.clarification-item{border-top:1px solid #dce3e8;margin-top:8px;padding-top:8px;font-size:13px}.clarification-item:first-of-type{border-top:0;margin-top:4px;padding-top:0}.clarification-item p{margin:4px 0}.owner-clarifications small{display:block;margin-top:5px;color:var(--muted)}</style>
<style>.agent-meta{display:block;margin-top:4px;color:var(--muted);font-size:12px}.session-starting{border-left:4px solid #b8c9e8;padding-left:10px}</style>
<style>.left-column{min-width:0}.delivery-progress-panel{margin-top:18px}.active-panel{min-width:0}.left-column>.panel:first-child{margin-top:18px}#tasks{height:auto;min-height:0;max-height:none;overflow-y:auto;overscroll-behavior:contain;padding-right:10px}@media(max-width:900px){#tasks{max-height:none;overflow-y:auto}}</style>
<style>.paused-banner{display:flex;align-items:center;justify-content:space-between;gap:18px;margin-top:18px;border:1px solid #c9b7eb;background:#f5f0ff}.paused-banner[hidden]{display:none}.paused-banner h2{color:#533183}.paused-banner p{margin:5px 0 0;color:#5d5270}.resume-link{display:inline-block;white-space:nowrap;border-radius:8px;background:var(--blue);color:#fff;padding:10px 13px;font-weight:700;text-decoration:none}.project-paused .live{background:#f0eaff;color:#5a398e}@media(max-width:700px){.paused-banner{display:block}.resume-link{margin-top:14px}}</style>
<style>html,body{max-width:100%;overflow-x:hidden}.project-controls{display:flex;justify-content:flex-end;align-items:center;flex-wrap:wrap;gap:8px;margin-top:10px}.project-controls button,.project-controls a.machine-link{padding:7px 10px;font-size:13px}.project-controls a.machine-link{display:inline-block;max-width:100%;overflow-wrap:anywhere;border:1px solid #b8c4cf;border-radius:8px;background:#fff;color:#174ea6;font-weight:600;text-decoration:none;line-height:1.3}.project-controls a.machine-link:hover{background:#eef3fb}.project-controls a.machine-link:focus-visible{outline:3px solid #1d4fd8;outline-offset:2px}.project-chat-panel,.project-chat-panel form,.project-chat-head,.project-chat-history,.project-chat-actions{min-width:0;max-width:100%}.project-chat-panel{margin-bottom:18px}.project-chat-head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.project-chat-head p{margin:4px 0 0;color:var(--muted);font-size:13px}.project-chat-history{min-height:72px;max-height:min(460px,60vh);overflow-y:auto;overscroll-behavior:contain;margin:14px 0 10px;padding:8px;border:1px solid var(--line);border-radius:9px;background:#fbfcfe}.chat-empty{color:var(--muted);font-size:13px;padding:12px;text-align:center}.chat-turn{margin:7px 0;padding:9px 11px;border-radius:9px;font-size:13px;white-space:pre-wrap;overflow-wrap:anywhere}.chat-question{margin-left:12%;background:var(--blue-soft);color:#174ea6}.chat-answer{margin-right:12%;background:#edf1f4}.project-chat-panel label{display:block;font-size:13px;font-weight:700}.project-chat-panel textarea{display:block;width:100%;min-width:0;max-width:100%;min-height:72px;max-height:150px;margin-top:6px;border:1px solid #b8c4cf;border-radius:8px;padding:9px 11px;font:inherit;resize:vertical}.project-chat-actions{display:flex;align-items:center;gap:8px;margin-top:9px;flex-wrap:wrap}.project-chat-status{color:var(--muted);font-size:13px;min-height:20px;flex:1 1 220px;overflow-wrap:anywhere}.project-chat-error{color:var(--red)}.project-chat-locked{margin:0 0 10px;padding:9px 11px;border:1px solid #f0d9a8;border-radius:9px;background:#fff8e8;color:#7a5410;font-size:13px}.project-chat-panel textarea:disabled,.project-chat-panel button:disabled{opacity:.55;cursor:not-allowed;background:#f1f3f6}@media(max-width:900px){.project-controls{justify-content:flex-start}.project-chat-history{max-height:200px}}@media(max-height:700px){.project-chat-history{max-height:150px}.project-chat-panel textarea{min-height:58px;max-height:90px}}</style>
<style>.project-topbar{position:fixed;inset:0 0 auto;z-index:60;height:68px;display:flex;align-items:center;padding:0 34px;background:rgba(13,23,40,.97);color:#fff;box-shadow:0 1px 0 rgba(255,255,255,.08);backdrop-filter:blur(14px)}.project-topbar+.wrap{margin-top:68px}.project-brand{display:flex;align-items:center;gap:11px;min-width:230px;color:#fff;font-size:16px;font-weight:780;text-decoration:none}.project-brand-mark{width:30px;height:30px;display:grid;place-items:center;border-radius:8px;color:#fff;background:linear-gradient(145deg,#5576ff,#7a52f5);box-shadow:0 8px 20px rgba(83,91,245,.35)}.project-nav{display:flex;align-items:center;gap:5px;height:100%}.project-nav a{height:40px;display:flex;align-items:center;border-radius:8px;padding:0 15px;color:#9eabc0;font-weight:680;text-decoration:none}.project-nav a:hover{color:#fff;background:rgba(255,255,255,.07)}.project-nav a[aria-current=page]{color:#fff;background:rgba(255,255,255,.1)}.project-nav-status{margin-left:auto;display:inline-flex;align-items:center;gap:8px;color:#cbd5e5;font-size:13px;font-weight:650}.project-nav-status .dot{width:8px;height:8px;background:#42d69a;box-shadow:0 0 0 4px rgba(66,214,154,.12)}@media(max-width:760px){.project-topbar{height:102px;padding:12px 18px;flex-wrap:wrap;gap:8px}.project-topbar+.wrap{margin-top:102px}.project-brand{min-width:0;margin-right:auto}.project-nav{order:3;width:100%;height:40px;overflow-x:auto}.project-nav a{flex:1;justify-content:center;white-space:nowrap;padding:0 10px}.project-nav-status{font-size:0}}@media(max-width:420px){.project-nav a{font-size:12px;padding:0 7px}}</style>
<style>
/* Mission Control story (2026-10-27): the Now section, the agent strip, the tabs. Colours keep 4.5:1; status is words, never colour alone. */
:root{--mc-muted:#4b5a70;--mc-teal:#14b8a6;--mc-coral:#f97361;--mc-purple:#8b7cf6;--mc-amber-bg:#fff7e6;--mc-amber-line:#f5c26b;--mc-amber-ink:#78350f}
.mc-tabs{display:flex;gap:6px;margin:18px 0 0;border-bottom:1px solid var(--line);overflow-x:auto}
.mc-tabs button{flex:none;min-height:44px;padding:10px 18px;border:0;border-bottom:3px solid transparent;border-radius:8px 8px 0 0;background:transparent;color:var(--mc-muted);font-weight:700}
.mc-tabs button[aria-selected=true]{color:#0f1b33;border-bottom-color:var(--blue);background:var(--blue-soft)}
.mc-tabs button:focus-visible,.mc-agent button:focus-visible,.mc-now button:focus-visible{outline:3px solid #1d4fd8;outline-offset:2px}
.mc-panel[hidden]{display:none}
.mc-now{display:flex;flex-wrap:wrap;gap:20px;align-items:center;margin-top:18px}
.mc-now.mc-needs{border-color:var(--mc-amber-line);background:var(--mc-amber-bg)}
.mc-now-main{flex:1 1 480px;min-width:0}
.mc-kind{display:inline-block;padding:1px 8px;border-radius:999px;border:1px solid var(--mc-muted);font-size:12px;font-weight:700;letter-spacing:0;text-transform:none}
.mc-eyebrow{font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--mc-muted)}
.mc-now-text{margin-top:4px;font-size:19px;font-weight:600;line-height:1.4;overflow-wrap:anywhere}
.mc-next{margin-top:5px;color:var(--mc-muted);font-size:14px;overflow-wrap:anywhere}
.mc-needs-line{margin-top:10px;padding:9px 12px;border:1px solid var(--mc-amber-line);border-radius:10px;background:var(--mc-amber-bg);color:var(--mc-amber-ink);font-weight:700;font-size:14px}
.mc-step{display:flex;justify-content:space-between;gap:10px;margin:12px 0 5px;color:var(--mc-muted);font-size:13px}
.mc-bar{height:8px;border-radius:999px;background:#e2e8f0;overflow:hidden}.mc-bar>i{display:block;height:100%;background:var(--mc-teal)}
.mc-tiles{display:flex;gap:12px;flex-wrap:wrap}
.mc-tile{min-width:130px;padding:12px 16px;border:1px solid var(--line);border-radius:12px;background:#f8fafc}
.mc-tile span{display:block;font-size:12px;color:var(--mc-muted)}.mc-tile strong{display:block;font-size:18px;overflow-wrap:anywhere}.mc-tile small{display:block;margin-top:2px;color:var(--mc-muted)}
.mc-others{flex:1 1 100%;margin:0;padding:10px 0 0;border-top:1px solid var(--line);color:var(--mc-muted);font-size:13px;list-style:none}.mc-others li{margin:4px 0}
.mc-tell{margin-top:12px;min-height:46px;font-size:15px}
.task-kind-choice{border:1px solid var(--line,#cfd8e3);border-radius:8px;padding:10px 12px;margin:10px 0}.task-kind-choice label{display:block;margin:6px 0;line-height:1.4}
.mobile-choice{border:1px solid var(--line,#cfd8e3);border-radius:8px;padding:10px 12px;margin:10px 0}.mobile-choice label{display:block;margin:6px 0;line-height:1.4}.mobile-iphone-row{margin:6px 0 2px 24px;padding:8px 10px;border-radius:7px;background:var(--blue-soft,#eaf1ff)}.mobile-iphone-row label{margin:0;font-weight:600}.mobile-iphone-row.disabled{background:#f1f3f6}.mobile-iphone-row.disabled label{color:var(--muted,#687583)}.mobile-non-mac-note{margin:6px 0 0;font-size:13px;color:var(--muted,#687583)}
.mc-cancel{margin-top:12px;min-height:40px}
.mc-agents{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px;margin-top:18px}
.mc-agent{background:#fff;border:1px solid var(--line);border-top:4px solid var(--mc-teal);border-radius:14px;padding:16px 18px;min-width:0}
/* Issue #92: one colour per role (builder, reviewer, CTO), used wherever that agent appears: its name, its row and its screen. The owner picks it in Settings (applyRoleColors); these are the defaults. The -ink tone is for text and keeps 4.5:1 on white. */
.mc-builder{--mc-role:var(--mc-builder-color,var(--mc-teal));--mc-role-ink:var(--mc-builder-ink,#0f766e)}.mc-reviewer{--mc-role:var(--mc-reviewer-color,var(--mc-coral));--mc-role-ink:var(--mc-reviewer-ink,#b8392a)}.mc-cto{--mc-role:var(--mc-cto-color,var(--mc-purple));--mc-role-ink:var(--mc-cto-ink,#5b4bc4)}
.mc-agent[data-agent-role]{border-top-color:var(--mc-role)}.mc-agent[data-agent-role] .mc-agent-head strong{color:var(--mc-role-ink)}
.agent-row[data-agent-role]{border-left:4px solid var(--mc-role);padding-left:12px}.agent-row[data-agent-role]>.row>div>strong{color:var(--mc-role-ink)}
#agent-view-dialog[data-agent-role]{border-top:6px solid var(--mc-role)}#agent-view-dialog[data-agent-role] #agent-view-title{color:var(--mc-role-ink)}
.mc-agent-head{display:flex;justify-content:space-between;gap:8px;align-items:center}.mc-agent-head span{font-size:12px;color:var(--mc-muted)}
.mc-doing{margin-top:8px;font-size:14px;line-height:1.45;overflow-wrap:anywhere}
.mc-agent small{display:block;margin-top:8px;color:var(--mc-muted);font-size:12.5px;overflow-wrap:anywhere}
.mc-agent .actions{margin-top:12px}.mc-agent .actions button{min-height:44px;font-size:13px}
.mc-agent .mc-note{margin:8px 0 0;font-size:12.5px;color:#7c2d12}
.mc-advanced-intro p{margin:4px 0 0;color:var(--mc-muted)}.mc-panel>.active-panel{margin-top:18px}
.mc-panel>.launch:first-child,.mc-panel>.settings-panel:first-child{margin-top:18px}
.mc-timeline{margin-top:18px}.mc-timeline h2,.mc-proof h2{margin:0 0 6px}
.mc-hint{margin:0 0 14px;color:var(--mc-muted);font-size:13px}
.mc-attention{margin:0 0 16px;padding:12px 14px;border:1px solid var(--mc-amber-line);border-radius:12px;background:var(--mc-amber-bg);color:var(--mc-amber-ink);font-size:14px;line-height:1.45}
.mc-attention strong{display:block;margin-bottom:2px}
.mc-steps{list-style:none;margin:0;padding:0}
.mc-steps>li{position:relative;margin:0;padding:0 0 0 38px}
.mc-steps>li::before{content:"";position:absolute;left:10px;top:24px;bottom:-2px;width:2px;background:#d6dde6}
.mc-steps>li:last-child::before{display:none}
.mc-steps>li::after{content:"";position:absolute;left:3px;top:6px;width:16px;height:16px;border-radius:50%;box-sizing:border-box;background:#fff;border:2px solid #94a3b8}
.mc-steps>li.mc-done::after,.mc-steps>li.mc-earlier::after{background:#16a34a;border-color:#16a34a;content:"\2713";color:#fff;font-size:11px;font-weight:700;line-height:12px;text-align:center}.mc-steps>li.mc-earlier::after{background:#4ade80;border-color:#4ade80;color:#14532d}.mc-steps>li.mc-done::before,.mc-steps>li.mc-earlier::before{background:#16a34a}.mc-steps>li.mc-done .mc-st-tag,.mc-steps>li.mc-earlier .mc-st-tag{background:#dcfce7;color:#166534;border-radius:999px;padding:1px 9px;font-weight:600}.mc-steps>li.mc-done>details>summary,.mc-steps>li.mc-earlier>details>summary{background:#f0fdf4;border-radius:8px}
.mc-steps>li.mc-now::after{border-color:#d97706;box-shadow:0 0 0 4px #fde9c4}
.mc-steps>li.mc-gap::after{border-color:#c2410c;background:#fed7aa}
.mc-steps>li.mc-earlier::after{background:#cbd5e1;border-color:#94a3b8}
.mc-steps>li.mc-skipped::after,.mc-steps>li.mc-not_recorded::after{border-style:dashed}
.mc-steps>li.mc-band{padding:14px 0 6px 38px;font-weight:700;color:#0f1b33;font-size:14px}.mc-steps>li.mc-band::after{display:none}
.mc-steps details{border-radius:10px}
.mc-steps summary{display:block;list-style:none;cursor:pointer;padding:6px 8px;margin:0 0 0 -8px;border-radius:10px;min-height:44px;box-sizing:border-box}
.mc-steps summary::-webkit-details-marker{display:none}
.mc-steps summary:hover{background:#f1f5f9}
.mc-steps summary:focus-visible{outline:3px solid #1d4fd8;outline-offset:2px}
.mc-st-head{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline}
.mc-st-title{font-size:15px;font-weight:700;color:#0f172a}.mc-st-who{font-size:12.5px;color:var(--mc-muted)}
.mc-st-tag{font-size:12.5px;font-weight:700;color:#334155}
.mc-done .mc-st-tag{color:#047857}.mc-now .mc-st-tag{color:#92400e}.mc-gap .mc-st-tag{color:#9a3412}.mc-next .mc-st-tag,.mc-earlier .mc-st-tag{color:#475569}
.mc-st-owner{font-size:12.5px;font-weight:700;color:#78350f;background:var(--mc-amber-bg);border:1px solid var(--mc-amber-line);border-radius:999px;padding:0 8px}
.mc-st-text{display:block;margin-top:2px;font-size:14px;line-height:1.45;color:#334155;overflow-wrap:anywhere}
.mc-st-more{margin:2px 0 10px;padding:8px 12px;border-left:3px solid #cbd5e1;background:#f8fafc;border-radius:0 8px 8px 0;font-size:13.5px;color:#1f2d3d}
.mc-st-more ul{margin:4px 0 0;padding-left:18px}.mc-st-more li{margin:3px 0}
.mc-fold{margin-top:12px;border-top:1px solid var(--line);padding-top:8px}
.mc-fold>summary{cursor:pointer;min-height:44px;display:flex;align-items:center;font-weight:700;color:#1e3a8a;font-size:14px}
.mc-fold>summary:focus-visible{outline:3px solid #1d4fd8;outline-offset:2px}
.mc-proof-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-top:18px}
.mc-proof-tiles .mc-tile{background:#fff;min-width:0}
.mc-earlier-note{margin:12px 0 0;padding:10px 12px;border:1px solid #cbd5e1;border-radius:10px;background:#f1f5f9;color:#1f2d3d;font-size:14px}
.mc-table-wrap{overflow-x:auto;margin-top:18px;border:1px solid var(--line);border-radius:14px;background:#fff}
.mc-table{width:100%;border-collapse:collapse;font-size:14px}
.mc-table th{padding:12px 14px;text-align:left;background:#f8fafc;color:var(--mc-muted);font-weight:700}
.mc-table td{padding:13px 14px;vertical-align:top;border-top:1px solid var(--line)}
.mc-table td strong{display:block}.mc-table td small{display:block;margin-top:3px;color:var(--mc-muted);font-size:12.5px}
.mc-pill{display:inline-block;padding:3px 9px;border-radius:12px;font-size:12.5px;font-weight:700;background:#e2e8f0;color:#1f2d3d}
.mc-pill.good{background:#d1fae5;color:#065f46}.mc-pill.bad{background:#fee2e2;color:#991b1b}
.mc-notes-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px;margin-top:18px}
.mc-notes-grid .panel{margin:0}.mc-notes-grid ul{margin:6px 0 0;padding-left:18px;color:#334155;line-height:1.55}
.mc-linkbtn{margin-top:4px;padding:6px 0;min-height:44px;background:transparent;border:0;color:#1e3a8a;font-weight:700;text-decoration:underline;cursor:pointer;text-align:left}
@media(max-width:760px){.mc-table thead{position:absolute;left:-9999px}.mc-table,.mc-table tbody,.mc-table tr,.mc-table td{display:block;width:100%;box-sizing:border-box}.mc-table td{border-top:0;padding:6px 14px}.mc-table tr{border-top:1px solid var(--line);padding:8px 0}.mc-table tr:first-child{border-top:0}.mc-table td[data-label]::before{content:attr(data-label);display:block;font-size:12px;font-weight:700;color:var(--mc-muted)}}
@media(max-width:760px){.mc-now-text{font-size:17px}.mc-tabs button{padding:10px 14px}.mc-agent .actions button{flex:1 1 100%}}
@media(prefers-reduced-motion:reduce){.mc-bar>i{transition:none}}
</style>
</head>
<body>__PROJECT_NAV__<main class="wrap">
<header class="top"><div style="display:flex;gap:14px;align-items:flex-start"><img src="favicon.png" alt="" aria-hidden="true" style="width:44px;height:44px;border-radius:10px;object-fit:contain;margin-top:3px"><div><div class="eyebrow">Local delivery system</div><h1>NoMoreHappyPath Mission Control</h1>__PROJECT_DESC__<div class="sub" id="project">Loading project…</div><div class="sub" id="project-cost" data-project-cost></div></div></div><div><div class="live"><i class="dot"></i>Board connected</div><div id="updated"></div>__PROJECT_CONTROLS__</div></header>__PROJECT_CLOSE_DIALOG__<div id="board-offline"><div class="panel"><h2>This project is closed</h2><p class="sub">Its board is not running. Return to Projects to open it again.</p><p><a id="board-offline-link" class="back-link" href="#">Projects</a></p></div></div>
<section class="waiting-banner" id="waiting-banner" hidden role="alert" aria-live="assertive"></section>
<section class="limit-notice" id="limit-notice" hidden role="status" aria-live="polite"></section>
<section class="panel paused-banner" id="paused-banner" hidden role="status"><div><h2>Project paused</h2><p>This board is read-only. Saved work, review ownership, and evidence are preserved exactly where they stopped.</p></div><a class="resume-link" id="resume-project" href="__RESUME_LINK__">Resume project</a></section>

<div id="notice" class="notice" aria-live="polite"></div>
<section id="agent-questions" class="panel section owner-actions agent-questions" role="alert" hidden></section>
<section id="sign-in-banner" class="panel section owner-actions" role="alert" hidden></section>
<section id="decision-banner" class="panel section owner-actions" aria-live="polite" hidden></section>
<section id="claude-auth-actions" class="panel section owner-actions" role="alert" hidden></section>
<section id="machine-card" class="panel section owner-actions" role="alert" hidden></section>
<section id="owner-actions" class="panel section owner-actions" aria-live="polite" hidden></section>
<section id="harness-actions" class="panel section harness-actions" aria-live="polite" hidden></section>
<div class="mc-tabs" role="tablist" aria-label="Views of this project" id="mc-tablist"><button type="button" role="tab" id="tab-story-btn" aria-controls="tab-story" aria-selected="true" data-mc-keep="1" data-mc-tab="story">Story</button><button type="button" role="tab" id="tab-advanced-btn" aria-controls="tab-advanced" aria-selected="false" tabindex="-1" data-mc-keep="1" data-mc-tab="advanced">Advanced</button><button type="button" role="tab" id="tab-wish-btn" aria-controls="tab-wish" aria-selected="false" tabindex="-1" data-mc-keep="1" data-mc-tab="wish">Wish list</button></div>
<div class="mc-panel" id="tab-story" role="tabpanel" aria-labelledby="tab-story-btn">
<section class="panel mc-now" id="story-now" aria-label="Now"></section>
<section class="mc-agents" id="agent-strip" aria-label="Agents"></section>
<section class="panel mc-timeline" id="story-timeline" aria-labelledby="story-timeline-title"></section>
<div class="left-column">__PROJECT_CHAT_PANEL__<section class="panel delivery-progress-panel"><h2>Delivery progress</h2><p>Only the work in progress appears here. The numbers show completed steps. When the work is ready for your test, try it and choose Accepted or Not accepted.</p><div id="tasks"></div></section><section class="panel history-panel"><details class="history-details" id="history"><summary><span><strong>Task history</strong></span><span class="summary-end"><span class="history-count" id="history-count"></span><i class="summary-caret" aria-hidden="true"></i></span></summary><p class="history-intro">Completed tasks are grouped under collapsible dates.</p><input class="history-search" id="history-search" type="search" placeholder="Search history by word or sentence…" aria-label="Search task history"><div class="history-search-status" id="history-search-status" aria-live="polite"></div><div class="history-list" id="history-list"></div></details></section></div>
</div>
<div class="mc-panel" id="tab-advanced" role="tabpanel" aria-labelledby="tab-advanced-btn" hidden>
<section class="panel mc-advanced-intro" style="margin-top:18px"><h2>Advanced</h2><p>Everything for running the agents by hand: start and stop them, give direction, see every terminal and the review queue, and where this project’s AI access lives. Nothing here is needed for a normal task.</p></section>
<section class="panel launch"><div><h2>Start visible work</h2><p>Open a role now. Give Delivery direction through its safe composer; its Product Manager designs the objective and plan. The Delivery button first asks what kind of work this is (Write code, Analyze code or Write specs), then lets you pick the provider, model and effort for this launch only (pre-filled from Settings); each agent's window opens in its colour from Settings so you can tell them apart, or pick another for this start; Cancel uses Settings' values and colour.</p></div><div class="actions"><button id="codex">CODEX CLI · Delivery Agent</button><button class="secondary" id="claude">CLAUDE CLI · Reviewer</button><button class="secondary" id="cto">CTO (CLAUDE)</button><button class="stop" id="stop-all" disabled>Stop all agents</button><button class="secondary" id="relaunch-preserved" hidden>Relaunch preserved agents</button></div><div class="direction-start" id="direction-start"><button type="button" class="secondary" id="give-direction" title="Write what you want built. Delivery, the Independent Reviewer and the CTO start by themselves and Delivery receives it.">Give direction (starts the agents)</button><p class="launch-choice-note" id="direction-start-note" role="status" aria-live="polite" hidden></p><button type="button" class="secondary" id="direction-discard" hidden disabled title="Nothing is saved to discard. When you save a direction (also while the project is paused) this forgets it; nothing has been sent.">Discard the saved direction</button></div></section>
<section class="panel settings-panel"><details class="settings-details" id="access-details"><summary><span><strong>AI access for this project</strong></span><span class="summary-end"><span class="history-count">Where this project’s provider permissions live</span><i class="summary-caret" aria-hidden="true"></i></span></summary><div id="access-notice" class="notice" role="status" aria-live="polite"></div><div class="settings-provider"><strong>Claude — project permissions file</strong><code id="access-claude-path">Loading…</code><div>Applies only to this project folder. Bypass mode retains the deny guardrails for destructive commands and force-pushes.</div></div><div class="settings-provider"><strong>Codex — project trust entry</strong><code id="access-codex-path">Loading…</code><div>The global file carries one trust entry per project — this project’s is shown. Approval and sandbox access are passed per launch to this project’s agents and are never written globally, so they cannot leak into other projects or your own codex sessions.</div></div><div class="settings-provider"><strong>Gemini — operating-system write limits</strong><code>No project file</code><div>Gemini’s agents run inside the same operating-system write limit as the others: they can write this project’s folders and Gemini’s own sign-in folder, nothing else. Your own Gemini settings and controls (~/.gemini/config and settings.json) cannot be changed by an agent. Gemini uses your Google subscription sign-in; nothing is written for it when a project opens.</div></div><p class="history-intro">Access is configured automatically every time this project opens — nothing to click. This panel only shows where it lives.</p></details></section>
<section class="panel settings-panel"><details class="settings-details" id="helper-agents-details"><summary><span><strong>Helper agents</strong></span><span class="summary-end"><span class="history-count">Your builder and reviewer may split work among helpers</span><i class="summary-caret" aria-hidden="true"></i></span></summary><div id="helper-agents-notice" class="notice" role="status" aria-live="polite"></div><label><input type="checkbox" id="helper-agents-switch" checked> Let the agents use helper agents</label><p class="history-intro">When this is on, your builder sends helpers to read and search the project and to run separate groups of tests at the same time, and sends one helper to try to break its work before it hands in. Your reviewer may split its reading among helpers and says in its verdict which part each one covered. Helpers only read and test; all writing stays with the one builder, and the builder and the reviewer stay answerable for everything a helper reports. Helpers can make the work faster and catch more mistakes, but they use several times more of your Claude or Codex usage limit while they run. Turn this off when you are close to your limit: the agents are told at their next look at the board and then work alone. The CTO never uses helpers.</p></details></section>
<section class="panel settings-panel"><details class="settings-details" id="skill-library-details"><summary><span><strong>Skill library</strong></span><span class="summary-end"><span class="history-count">Shared written guides your builder and reviewer can use</span><i class="summary-caret" aria-hidden="true"></i></span></summary><div id="skill-library-notice" class="notice" role="status" aria-live="polite"></div><label><input type="checkbox" id="skill-library-switch" checked> Use the skill library</label><p class="history-intro">Twelve written guides (screens, server code, data, security, payments, testing, deployment and more) live inside NMHP itself. For each task your builder proposes which ones it needs, with a reason; you tick the ones you agree with on that task's Go ahead card, and only those are given to the agents, by Claude or Codex, for that whole task. A guide steers the work; it does not guarantee the result. Task details show, per agent, what was really opened: a guide it read in full, one it opened without agreeing to first (opened, not agreed), one whose file could not be read, or one the record simply does not know about (not known). A builder on Gemini gets no block at all for that task (Skills: not available, the builder runs on Gemini); a Claude or Codex builder with a Gemini reviewer still gets its list, and Skills used says "Reviewer: not available for Gemini." The CTO is never given a guide. Turning this off removes the block from the next task you propose; a task you already agreed to keeps its list to the end.</p></details></section>
<section id="attention" class="panel section" aria-live="polite"></section>
<section class="stats"><div class="panel stat"><strong id="active">0</strong><span>active board agents</span></div><div class="panel stat"><strong id="open">0</strong><span>reviews waiting</span></div><div class="panel stat"><strong id="claimed">0</strong><span>reviews in QA</span></div><div class="panel stat"><strong id="passed">0</strong><span>review passes</span></div></section>
<aside class="panel active-panel"><h2>Active agents and terminals</h2><p>Each agent appears once with its exact task, board status, terminal color, and controls.</p><div id="agents"></div><h2 style="margin-top:24px">Review queue</h2><p>Independent reviewers claim these items.</p><div id="queue"></div></aside>
</div>
<div class="mc-panel" id="tab-wish" role="tabpanel" aria-labelledby="tab-wish-btn" hidden>
<section class="panel wish-list-panel"><h2>Wish list</h2><p>Ideas for this project, in your own words. They stay here, on this project's page only, until you build one or remove it. A wish is at most 20,000 characters; a project holds at most 200 wishes.</p><button type="button" id="wish-add-open">Add to wish list</button><ul id="wish-list-items" class="wish-list-items"></ul></section>
<dialog id="wish-add-dialog" aria-labelledby="wish-add-title"><form class="modal" id="wish-add-form"><h2 id="wish-add-title">Add to wish list</h2><p id="wish-add-help">Write the wish in your own words. Add a document or a screenshot if that helps explain it. Nothing is sent until you press Add.</p><label for="wish-title-input"><strong>Title</strong></label><input id="wish-title-input" type="text" placeholder="A short title shown in the list"><small id="wish-title-count">0 characters.</small><label for="wish-add-text"><strong>What do you wish this project had?</strong></label><textarea id="wish-add-text" rows="6" required placeholder="Type a wish…"></textarea><small id="wish-add-count">0 of 20,000 characters used.</small><div id="wish-existing-attachments" hidden><strong>Already attached</strong><ul id="wish-existing-attachments-list"></ul></div><label for="wish-add-attachments" id="wish-add-attachments-label"><strong>Supporting documents or screenshots</strong></label><input id="wish-add-attachments" type="file" multiple><small id="wish-add-attachments-help">Any files, up to 100 MB each. Choosing files again adds to this list rather than replacing it. Nothing is sent until you press Add.</small><ul id="wish-pending-attachments-list"></ul><p id="wish-error" class="notice" role="alert" aria-live="polite"></p><div class="modal-actions"><button type="button" class="secondary" id="wish-add-cancel">Cancel</button><button type="submit" id="wish-add-button">Add to wish list</button></div></form></dialog>
</div>
<dialog id="screens-dialog" class="screens-dialog" aria-labelledby="screens-dialog-title"><div class="modal"><h2 id="screens-dialog-title" tabindex="-1">The screens</h2><p class="screens-note">These are the builder's designs, so you can see each screen before it is built. They are pictures, not the working app.</p><p id="screens-dialog-name" class="screens-name" aria-live="polite"></p><iframe id="screens-frame" sandbox="" referrerpolicy="no-referrer" title="Screen design"></iframe><p id="screens-dialog-error" class="notice" role="alert"></p><div class="modal-actions"><button type="button" class="secondary" id="screens-prev">Previous</button><span id="screens-pos" class="screens-pos"></span><button type="button" class="secondary" id="screens-next">Next</button><button type="button" id="screens-close">Close</button></div></div></dialog>
<dialog id="status-dialog" aria-labelledby="status-dialog-title"><div class="modal"><h2 id="status-dialog-title" tabindex="-1">Agent status</h2><div id="status-dialog-body"></div><div class="modal-actions"><button class="secondary" id="status-dialog-close">Close</button></div></div></dialog>
<dialog id="color-dialog" aria-labelledby="color-dialog-title"><form class="modal" id="color-form"><h2 id="color-dialog-title">Choose terminal color</h2><div id="launch-choice" hidden><fieldset class="task-kind-choice" id="launch-task-kind"><legend><strong>What kind of work is this?</strong></legend><label><input type="radio" name="launch-task-kind" value="development" checked> <strong>Write code</strong> — build or change code. Full process: tests first, independent review, end to end.</label><label><input type="radio" name="launch-task-kind" value="analysis"> <strong>Analyze code</strong> — read the code and report issues and refactoring ideas. Changes no code; the reviewer checks every finding.</label><label><input type="radio" name="launch-task-kind" value="spec"> <strong>Write specs</strong> — a spec, a deck or text. No code to build or examine.</label></fieldset><fieldset id="launch-mobile" class="mobile-choice"><legend>Does this task need a mobile build or test environment?</legend><label><input type="radio" name="launch-mobile-choice" id="launch-mobile-no" checked> No — nothing is built or run on a phone. Right for writing a spec or reading and reviewing code of a phone app, on any computer.</label><label><input type="radio" name="launch-mobile-choice" id="launch-mobile-yes"> Yes — NMHP builds the Flutter app and runs it on a simulated phone on this computer.</label><div id="launch-mobile-iphone-row" class="mobile-iphone-row" hidden><label><input type="checkbox" id="launch-mobile-iphone"> iPhone</label><p id="launch-mobile-non-mac" class="mobile-non-mac-note" hidden>Running an iPhone app needs a Mac with Xcode. Specs and code reviews for iPhone apps work here: choose No.</p></div></fieldset><p class="launch-choice-origin" id="launch-choice-origin">Loading Settings…</p><div class="launch-choice"><label>Provider<select id="launch-provider" disabled></select></label><label>Model<select id="launch-model-select" disabled></select><input id="launch-model" placeholder="type a model id" autocomplete="off" hidden disabled></label><label>Reasoning effort<select id="launch-effort" disabled></select></label></div><p class="launch-choice-note" id="launch-choice-note"></p></div><p id="color-dialog-copy">This colour identifies this CLI window. It starts on this agent's colour from Settings; pick another for this start only. Cancel uses the Settings colour.</p><div id="color-options" class="color-options"></div><div class="modal-actions"><button type="button" class="secondary" id="color-close">Close</button><button type="button" class="secondary" id="color-cancel">Cancel — use the Settings colour</button><button type="submit" id="color-launch">Launch selected color</button></div><p class="modal-links"><a id="launch-settings-link" href="#" hidden>Open Settings</a></p></form></dialog>
<dialog id="decision-dialog" aria-labelledby="decision-dialog-title"><form class="modal" id="decision-form"><h2 id="decision-dialog-title">Tell us what needs changing</h2><p>Explain why you did not accept this release. Your explanation is saved with the release record and sent to Delivery.</p><label for="decision-reason"><strong>What should be changed?</strong></label><textarea id="decision-reason" rows="9" required placeholder="Add as much detail as you need."></textarea><label for="decision-attachments"><strong>Documents or screenshots</strong></label><input id="decision-attachments" type="file" multiple><small>Any files, up to 100 MB each. Choosing files again adds to this list rather than replacing it. Files are stored safely and are not displayed as web pages.</small><ul id="decision-attachments-list"></ul><p id="decision-error" class="notice" role="alert" aria-live="polite"></p><div class="modal-actions"><button type="button" class="secondary" id="decision-cancel">Cancel</button><button type="submit" id="decision-submit">Send response</button></div></form></dialog>
<dialog id="push-dialog" aria-labelledby="push-dialog-title"><form class="modal" id="push-form"><h2 id="push-dialog-title">Push the accepted commit</h2><p id="push-help">This is separate from accepting the local release. Choose an existing approved remote and branch. Nothing contacts the remote until you confirm in the next step.</p><label for="push-remote"><strong>Configured remote</strong></label><input id="push-remote" value="origin" required><label for="push-branch"><strong>Branch</strong></label><input id="push-branch" value="main" required><p id="push-error" class="notice" role="alert" aria-live="polite"></p><div class="modal-actions"><button type="button" class="secondary" id="push-cancel">Cancel</button><button type="submit" id="push-submit">Record push instruction</button></div></form></dialog>
<dialog id="owner-message-dialog" aria-labelledby="owner-message-title"><form class="modal" id="owner-message-form"><h2 id="owner-message-title">Give direction</h2><p id="owner-message-help">This message is sent as one complete instruction to Delivery. Pressing Enter starts a new line; it does not send the message. Use the Send button when you are ready.</p><div id="owner-message-kind-choice" hidden></div><p id="owner-message-task-kind" class="task-kind-note" hidden></p><label id="owner-message-split" class="task-kind-note" hidden><input type="checkbox" id="owner-message-allow-split"> Allow Delivery to split this task into parts that are each reviewed on their own. Leave it off for one build and one review.</label><label id="owner-message-support-plan" class="task-kind-note" hidden><input type="checkbox" id="owner-message-support-plan-check"> This app gets Support. Delivery writes <code>SUPPORT_PLAN.md</code> into the build and makes the app send its version and an <code>nmhp.support.check</code> event, so a dedicated Support installation can watch it.</label><fieldset id="owner-message-mobile" class="mobile-choice" hidden><legend>Does this task need a mobile build or test environment?</legend><label><input type="radio" name="owner-message-mobile-choice" id="owner-message-mobile-no" checked> No — nothing is built or run on a phone. Right for writing a spec or reading and reviewing code of a phone app, on any computer.</label><label><input type="radio" name="owner-message-mobile-choice" id="owner-message-mobile-yes"> Yes — NMHP builds the Flutter app and runs it on a simulated phone on this computer.</label><div id="owner-message-mobile-iphone-row" class="mobile-iphone-row" hidden><label><input type="checkbox" id="owner-message-mobile-iphone"> iPhone</label><p id="owner-message-mobile-non-mac" class="mobile-non-mac-note" hidden>Running an iPhone app needs a Mac with Xcode. Specs and code reviews for iPhone apps work here: choose No.</p></div></fieldset><label for="owner-message-text"><strong>What should Delivery do?</strong></label><textarea id="owner-message-text" rows="12" required placeholder="Write the full direction or clarification here…"></textarea><small id="owner-message-count">0 units written.</small><div class="directive-file-panel"><label for="owner-message-directive-file"><strong>Or use a .md or .txt file as the complete message</strong></label><input id="owner-message-directive-file" type="file" accept=".md,.txt,text/markdown,text/plain"><small id="owner-message-file-status">You can use a plain text file (.txt or .md). Its text fills the message box; check it before sending.</small></div><label for="owner-message-attachments" id="owner-message-attachments-label"><strong>Separate supporting documents or screenshots</strong></label><input id="owner-message-attachments" type="file" multiple><small id="owner-message-attachments-help">Attachments stay separate from the message. Any files, up to 100 MB each. Choosing files again adds to this list rather than replacing it. Nothing is sent until you press Send.</small><ul id="owner-message-attachments-list"></ul><p id="owner-message-error" class="notice" role="alert" aria-live="polite"></p><div class="modal-actions"><button type="button" class="secondary" id="owner-message-cancel">Cancel</button><button type="submit" id="owner-message-submit">Send direction</button></div></form></dialog>
</main>
<dialog id="spec-questions-dialog" aria-labelledby="spec-questions-title"><form class="modal" id="spec-questions-form"><h2 id="spec-questions-title">A few questions before the plan is written</h2><p id="spec-questions-help">Answer what you want; skip anything and NMHP assumes a sensible default from your description, written into the plan as its own line.</p><div id="spec-questions-app" class="spec-questions-app"></div><fieldset class="spec-question"><legend>How do you use it?</legend><label><input type="checkbox" name="how_used" value="Web page, hosted"> Web page, hosted</label><label><input type="checkbox" name="how_used" value="Desktop app"> Desktop app</label><label><input type="checkbox" name="how_used" value="Phone app"> Phone app</label><label><input type="checkbox" name="how_used" value="No screen, just reports"> No screen, just reports</label></fieldset><fieldset class="spec-question"><legend>Who uses it?</legend><label><input type="checkbox" name="who_uses" value="Just me"> Just me</label><label><input type="checkbox" name="who_uses" value="Me and a few people I invite"> Me and a few people I invite</label><label><input type="checkbox" name="who_uses" value="The public"> The public</label></fieldset><fieldset class="spec-question" id="spec-question-concurrency" hidden><legend>At its busiest, how many people at the same time?</legend><label><input type="checkbox" name="concurrency" value="A few"> A few</label><label><input type="checkbox" name="concurrency" value="Dozens"> Dozens</label><label><input type="checkbox" name="concurrency" value="Hundreds or more"> Hundreds or more</label></fieldset><fieldset class="spec-question"><legend>What will it hold?</legend><label><input type="checkbox" name="what_holds" value="Nothing private"> Nothing private</label><label><input type="checkbox" name="what_holds" value="My own private information"> My own private information</label><label><input type="checkbox" name="what_holds" value="Other people's personal information"> Other people's personal information</label><label><input type="checkbox" name="what_holds" value="Money, payments or bank access"> Money, payments or bank access</label></fieldset><fieldset class="spec-question"><legend>If it stops for a day, what happens?</legend><label><input type="checkbox" name="if_stops" value="No big deal"> No big deal</label><label><input type="checkbox" name="if_stops" value="Annoying"> Annoying</label><label><input type="checkbox" name="if_stops" value="It costs me money or customers"> It costs me money or customers</label></fieldset><fieldset class="spec-question"><legend>Internet connection?</legend><label><input type="checkbox" name="internet" value="Always online"> Always online</label><label><input type="checkbox" name="internet" value="Must also work offline"> Must also work offline</label></fieldset><fieldset class="spec-question" id="spec-question-existing-data" hidden><legend>Is there existing data to bring in?</legend><label><input type="checkbox" name="existing_data" value="No"> No</label><label><input type="checkbox" name="existing_data" value="From spreadsheets or files"> From spreadsheets or files</label><label><input type="checkbox" name="existing_data" value="From another app"> From another app</label></fieldset><fieldset class="spec-question" id="spec-question-data-loss" hidden><legend>If its data were lost, what happens?</legend><label><input type="checkbox" name="data_loss" value="Nothing, it can be rebuilt"> Nothing, it can be rebuilt</label><label><input type="checkbox" name="data_loss" value="I lose some work"> I lose some work</label><label><input type="checkbox" name="data_loss" value="Serious loss (money, customers, records I can't recreate)"> Serious loss (money, customers, records I can't recreate)</label></fieldset><fieldset class="spec-question" id="spec-question-data-loss-window" hidden><legend>How much recent data could you afford to lose?</legend><label><input type="checkbox" name="data_loss_window" value="A day"> A day</label><label><input type="checkbox" name="data_loss_window" value="An hour"> An hour</label><label><input type="checkbox" name="data_loss_window" value="Nothing"> Nothing</label></fieldset><p id="spec-questions-error" class="notice" role="alert" aria-live="polite"></p><div class="modal-actions"><button type="button" class="secondary" id="spec-questions-cancel">Close</button><button type="submit" id="spec-questions-continue">Continue</button></div></form></dialog>
<dialog id="agent-view-dialog" aria-labelledby="agent-view-title" style="width:min(1050px,calc(100% - 32px))"><div class="modal"><div class="row"><h2 id="agent-view-title">Live agent</h2><button class="secondary" id="agent-view-close">Close view</button></div><p>Type here to interact with this existing session. Closing this view leaves the agent running. Select text with the mouse, copy with Ctrl+Shift+C and paste with Ctrl+Shift+V.</p><p id="agent-view-error" role="alert"></p><div id="agent-terminal" style="background:#111827;padding:12px;overflow:auto"></div></div></dialog>
<script>
const loadedViewerVersion='__VIEWER_VERSION__';
const loadedRuntimeCommit='__RUNTIME_COMMIT__';
const loadedRuntimeManaged=__RUNTIME_MANAGED__;
const apiPrefix=__API_PREFIX__;
const machineManagerRoot=__MANAGER_ROOT__;
const machineProjectId=__PROJECT_ID__;
let boardFailures=0;
const activeStates=['launching','running','stopping','pausing'];
const preservedSessionStates=['paused'];
const terminalColors=[
  {id:'settings',label:"This agent's colour from Settings",hex:''},   // pre-selected: the hex is the role's, filled in when the dialog opens
  {id:'black',label:'Standard black',hex:'#000000'},
  {id:'blue',label:'Ocean blue',hex:'#123B5D'},
  {id:'purple',label:'Plum purple',hex:'#42275A'},
  {id:'green',label:'Forest green',hex:'#164A35'},
  {id:'red',label:'Brick red',hex:'#5A2525'},
  {id:'amber',label:'Dark amber',hex:'#5A4314'},
];
const el=selector=>document.querySelector(selector);
let refreshing=false;
let lastBoard=null;
let lastSentMobile=null;   // the owner's most recently sent mobile/iPhone choice this page has seen, independent of lastBoard (which can still be null on a fresh page, e.g. the dialog's very first open)
let historyEntries=[];
let historyLoaded=false;
let historyLoadedAtVersion='';
let currentHistoryVersion='';
let historyLoading=false;
let pendingLaunchKind='';
let roleColorView=null;   // {builder|reviewer|cto: {hex, ink, terminal, label}} from the last board read
let directionAfterLaunch=false;   // Give direction with no Delivery agent running opens the Start dialog first, then the direction box
let pendingDirectionLaunch=null;  // 2026-11-08: the launch choices wait until the direction is read and accepted; a pasted screen starts nothing
// task build-wish-list, review cycle 1 finding: Build this must still carry the wish's text
// into the box after the no-agent-yet launcher's provider/color step, which reopens this same
// dialog on its own schedule; a one-shot override read (and cleared) only where the box is
// actually filled survives that hand-off without disturbing the launcher's own choice flow.
let pendingWishBuildText=null;
let pendingWishAttachmentSource=null;   // {wishId, attachments:[{id,name}]}, persisted into writePendingDirection; see buildThisWish
let pendingWishBuildAttachments=[];   // File objects fetched from the wish's own attachments, consumed the same one-shot way as pendingWishBuildText
let lastWishes=[];   // the project_wishes array from the last render, read by Build this and the edit dialog
let lastManaged=null;   // the latest /api/control snapshot, for the launch dialog's provider list
let ownerMessageAgentId='';
const waitingForReview=new Set();   // 'task:version' the owner chose to wait for the reviewer on (2026-10-28: the click showed nothing)
let directionLauncher=false;   // the dialog was opened by Give direction in the launch panel (no Delivery agent exists yet)
let ownerMessageType='direction';
let ownerDirectiveLoading=false;

const esc=value=>String(value??'').replace(/[&<>"']/g,character=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const apiPath=path=>`${apiPrefix}${path}`;

async function call(path,body){
  const response=await fetch(apiPath(path),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
  const data=await response.json();
  if(!response.ok)throw Error(data.error||'request failed');
  return data;
}

async function callMultipart(path,form){
  const response=await fetch(apiPath(path),{method:'POST',body:form});
  const data=await response.json();
  if(!response.ok){const error=Error(data.error||data.message||'We could not save your response. Please try again.');error.decisionRecorded=Boolean(data.decision_recorded);throw error;}
  return data;
}

function normalizeOwnerMessageText(value){return String(value??'').replace(/\r\n?/g,'\n');}
function ownerMessageBytes(value){return new TextEncoder().encode(value).byteLength;}
function validateOwnerMessageText(value){
  const text=normalizeOwnerMessageText(value).trim(),bytes=ownerMessageBytes(text);
  if(!text)throw Error('Write the complete message before sending it.');
  return{text,bytes};
}
function updateOwnerMessageCount(){
  const count=el('#owner-message-count'),bytes=ownerMessageBytes(normalizeOwnerMessageText(el('#owner-message-text').value).trim());
  count.textContent=`${bytes.toLocaleString()} units written.`;count.className='';
}
async function loadOwnerDirectiveFile(){
  const input=el('#owner-message-directive-file'),status=el('#owner-message-file-status'),error=el('#owner-message-error'),file=input.files?.[0];
  error.textContent=''; status.className='';
  if(!file){status.textContent='You can use a plain text file (.txt or .md). Its text fills the message box; check it before sending.';return;}
  ownerDirectiveLoading=true;el('#owner-message-submit').disabled=true;
  try{
    if(file.size===0){input.value='';status.className='input-error';status.textContent='The directive file is empty.';return;}
    const decoded=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer()),validated=validateOwnerMessageText(decoded);
    el('#owner-message-text').value=validated.text; updateOwnerMessageCount();
    status.className='input-valid';status.textContent=`Loaded ${file.name} as your message. Check the text before sending it.`;
  }catch(failure){input.value='';status.className='input-error';status.textContent=failure instanceof TypeError?'This file is not a plain text file. Choose a .txt or .md file.':failure.message;}
  finally{ownerDirectiveLoading=false;el('#owner-message-submit').disabled=false;}
}
function editOwnerMessageText(){
  const input=el('#owner-message-directive-file');
  if(input.files?.length){input.value='';el('#owner-message-file-status').className='';el('#owner-message-file-status').textContent='The loaded file was edited in the text box; the edited text will be sent as the message.';}
  updateOwnerMessageCount();
}

const STATUS_WORDS={'ACCEPT SAVED, NOT IN MAIN YET':'APPROVAL SAVED, APP NOT UPDATED YET','AWAITING FINAL REQUIREMENTS':'WAITING FOR YOU TO CONFIRM WHAT TO BUILD','BLOCKED — GIT WRITE REFUSED':'SAVING CHANGES FAILED, THE CTO IS FIXING IT','DELIVERY TESTING / REVIEW READY':'BUILDER CHECKING, REVIEW NEXT','DELIVERY TESTING / REVIEWER AUTHORING':'BUILDER CHECKING, REVIEWER PREPARING','DEPLOYMENT REFRESH REQUIRED':'UPDATING THE APP FOR YOUR TEST','FINAL RELEASE CHECKS':'FINAL CHECKS BEFORE YOUR TEST','INDEPENDENT REVIEW IN PROGRESS':'INDEPENDENT REVIEW UNDER WAY','OWNER REJECTED / REPAIR REQUIRED':'YOU ASKED FOR CHANGES','RE-INTEGRATION NEEDED':'UPDATING WITH OTHER APPROVED CHANGES','REPAIR IN PROGRESS':'FIXING PROBLEMS FOUND','REVIEWER PREPARING CHALLENGE LEDGER':'REVIEWER PREPARING ITS TESTS','STATUS UPDATE OVERDUE':'WAITING FOR A PROGRESS UPDATE','STOPPED — TASK KEPT':'STOPPED, YOUR WORK IS KEPT','OWNER ACCEPTED':'YOU ACCEPTED THIS','DEVELOPMENT IN PROGRESS':'BEING BUILT'};
function badge(status){
  const value=String(status||'');
  const key=value.toLowerCase();
  const tone=key==='ready for your test'?'tone-ready':key.includes('repair')||key.includes('failed')||key.includes('blocked')?'tone-repair':key.includes('progress')||key.includes('review')||key.includes('checks')||key.includes('waiting')||key.includes('recover')||key.includes('monitor')||key.includes('start')?'tone-active':'tone-muted';
  return `<span class="badge ${tone}">${esc(STATUS_WORDS[value]||value)}</span>`;
}

function inline(text){
  return esc(text).replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>');
}

function displayMultilineText(value){
  const text=String(value||'');
  // Some CLI callers preserve pasted line breaks as the two visible characters
  // "\\n". Decode only text that has no real line breaks and clearly represents
  // multiple lines, so an inline code example containing one "\\n" stays exact.
  const escapedBreaks=text.match(/\\r\\n|\\n/g)||[];
  if(!text.includes('\n')&&escapedBreaks.length>=2)return text.replace(/\\r\\n|\\n/g,'\n');
  return text;
}

function directionHtml(text){
  let output='',list='';
  const close=()=>{if(list){output+=`</${list}>`;list='';}};
  for(const raw of displayMultilineText(text).replace(/\x1b\[200~/g,'').replace(/\x1b\[201~/g,'').split(/\r?\n/)){
    const line=raw.trim();
    if(!line||/^```/.test(line))continue;
    const heading=line.match(/^#{1,6}\s+(.+)/),bullet=line.match(/^[-*]\s+(.+)/),numbered=line.match(/^\d+\.\s+(.+)/);
    if(heading){close();output+=`<h4>${inline(heading[1])}</h4>`;}
    else if(bullet||numbered){const wanted=numbered?'ol':'ul';if(list&&list!==wanted)close();if(!list){list=wanted;output+=`<${list}>`;}output+=`<li>${inline((bullet||numbered)[1])}</li>`;}
    else{close();output+=`<p>${inline(line)}</p>`;}
  }
  close();
  return output||'<p>No readable owner direction was recorded.</p>';
}

function requirementsHtml(text){
  const value=displayMultilineText(text).replace(/\x1b\[200~/g,'').replace(/\x1b\[201~/g,'');
  const pattern=/(^|(?:[\n.!?]\s+))(Objective|Requirements?|Deliverables|Acceptance|Approved exclusions|Status|Remaining work|Decided before coding):\s*/gim;
  const matches=[...value.matchAll(pattern)];
  if(matches.length<2)return directionHtml(value);
  const labels={requirement:'Requirements',status:'Status when requirements were confirmed','remaining work':'Remaining work when requirements were confirmed'};
  return matches.map((match,index)=>{
    const start=(match.index||0)+match[0].length;
    const next=matches[index+1];
    const end=next?(next.index||value.length)+String(next[1]||'').length:value.length;
    const raw=String(match[2]||''),label=labels[raw.toLowerCase()]||raw;
    const body=value.slice(start,end).trim();
    const listSection=/^(requirements?|deliverables|acceptance|approved exclusions|remaining work)$/i.test(raw);
    const items=listSection?body.split(/\s*;\s*/).map(item=>item.trim()).filter(Boolean):[];
    const content=items.length>1?`<ul class="requirements-list">${items.map(item=>`<li>${inline(item)}</li>`).join('')}</ul>`:directionHtml(body);
    return `<section class="requirements-section"><h4>${esc(label)}</h4>${content}</section>`;
  }).join('');
}

function objectiveSummary(fallback){
  return String(fallback||'Delivery task').replace(/[_-]+/g,' ').toLowerCase().replace(/\b\w/g,character=>character.toUpperCase());
}

function orderedReviews(reviews){
  return [...reviews].sort((left,right)=>String(left.completed_at||left.claimed_at||left.reserved_at||left.requested_at||'').localeCompare(String(right.completed_at||right.claimed_at||right.reserved_at||right.requested_at||'')));
}

function reviewScope(review){
  if(!review)return'current work';
  if(review.phase==='final_acceptance')return'the complete task';
  const scope=review.subtask&&review.subtask!=='subtask-final'?review.subtask:review.chunk&&review.chunk!=='subtask-final'?review.chunk:'current chunk';
  return objectiveSummary(scope);
}

function taskGate(state,name,contract,agent,reviews,total,done){
  const release=(state.releases||{})[name];
  const decision=(state.release_decisions||{})[name]?.decision;
  const released=['VISUAL_TEST_REQUIRED','ACCEPTED'].includes(release?.status);
  const externalTarget=release?.runtime_verification_deferred_to_target_acceptance===true;
  const runtimeGated=Boolean(release?.checks?.deployed_runtime_verified||release?.checks?.deployed_chat_verified);
  const deployedRelease=externalTarget||!runtimeGated||!released||!loadedRuntimeManaged||(Boolean(loadedRuntimeCommit)&&release?.head_commit===loadedRuntimeCommit);
  const ordered=orderedReviews(reviews);
  const structureRevision=Number((state.delivery_plans||{})[name]?.structure_revision||0);
  const latest=ordered.at(-1);
  // Only the newest open/claimed request is the current gate. Looking for any
  // open and any claimed request could report an older review as the next step.
  const currentReview=['authoring','open','reserved','claimed'].includes(latest?.status)?latest:null;
  const finalPassed=ordered.some(item=>item.phase==='final_acceptance'&&item.status==='passed'&&(!structureRevision||Number(item.structure_revision||0)===structureRevision));
  const ratio=total?Math.min(1,done/total):0;
  // Reviews are progress within the current leaf of work. Give that leaf
  // provisional credit while it is reviewed, then replace it with full
  // credit on PASS. This prevents review -> next-chunk and FAIL -> repair
  // transitions from making the percentage move backwards.
  let leaf=total?1/total:1;
  const creditReview=currentReview||latest;
  const plan=(state.delivery_plans||{})[name]||{};
  if(plan.mode==='application'&&total&&creditReview?.subtask){
    const subtask=(plan.subtasks||{})[creditReview.subtask]||{};
    const nested=Object.keys(subtask.chunks||{}).length;
    if(creditReview.phase==='chunk'&&nested)leaf=.9/(total*nested);
    else if(creditReview.phase==='subtask_acceptance'&&nested)leaf=.1/total;
  }
  const staged=fraction=>Math.min(79,Math.round(10+Math.min(1,ratio+leaf*fraction)*60));
  const deliveryProgress=Math.min(70,Math.round(10+ratio*60));
  if(decision==='accepted'&&(state.release_decisions||{})[name]?.git_acceptance?.status==='failed')return{status:'ACCEPT SAVED, NOT IN MAIN YET',progress:96,progressTone:'repair',ctoAction:'Your acceptance is saved',next:'Your approval was saved, but the app could not be updated with the approved work, so the task is not finished. Ask the CTO to fix the reason shown below, then press Try Accept again.'};
  if(decision==='accepted')return{status:'OWNER ACCEPTED',progress:100,progressTone:'ready',ctoAction:'Your response is saved',next:'You accepted this release. Your visual-test response is closed.'};
  const reintegration=(state.git_reintegration_required||{})[name];
  if(reintegration&&!decision)return{status:'RE-INTEGRATION NEEDED',progress:Math.max(deliveryProgress,60),progressTone:'repair',ctoAction:reintegration.delivery==='relaunch_required'?'Owner: relaunch Delivery for this task':'Delivery: merging main in',next:String(reintegration.owner_line||'Other approved work changed the app while this task was underway. Delivery is combining the changes and will test again before the final review. Nothing for you to do.')};
  if(decision==='not_accepted')return{status:'OWNER REJECTED / REPAIR REQUIRED',progress:100,progressTone:'repair',ctoAction:'Delivery: repair required',next:'Your reason and attachments are saved. Delivery will use them in a new repair, review, and release cycle.'};
  if(released&&!deployedRelease)return{status:'DEPLOYMENT REFRESH REQUIRED',progress:96,progressTone:'repair',ctoAction:'CTO: loading the reviewed release',next:'Mission Control is running a different version from the one that was reviewed, so Accept is switched off for now. The CTO is loading the reviewed version. Nothing for you to do.'};
  if((state.stopped_tasks||{})[name]&&!released)return{status:'STOPPED — TASK KEPT',progress:deliveryProgress,progressTone:'repair',ctoAction:'Waiting for a new Delivery agent',next:'You stopped the Delivery agent. The task is kept with all its work. Start a new Delivery agent to carry on, or use Cancel task to abandon it.'};
  if(agent?.task===name&&!released&&!((state.requirement_confirmations||{})[name]?.text))return{status:'AWAITING FINAL REQUIREMENTS',progress:0,progressTone:'active',ctoAction:'CTO: monitoring requirements capture',next:'Delivery is clarifying the request. No implementation or review may begin until you say go ahead and the final requirements are recorded.'};
  if(released)return{status:'READY FOR YOUR TEST',progress:100,progressTone:'ready',ctoAction:'CTO: release approved',next:'The reviewed version is ready. Try it using the steps below, then choose Accepted or Not accepted.'};
  if(latest?.status==='failed'){const final=latest.phase==='final_acceptance';return{status:'REPAIR IN PROGRESS',progress:final?86:staged(.85),progressTone:'repair',ctoAction:'CTO: blocking release and routing repair',next:'The independent review found a problem. Delivery is fixing it and will send it for review again. Nothing for you to do.'};}
  if(agent?.broker_refusal)return{status:'BLOCKED — GIT WRITE REFUSED',progress:deliveryProgress,progressTone:'repair',ctoAction:'CTO: repairing why the changes could not be saved',next:`The Delivery agent could not save its latest changes (${agent.broker_refusal.reason}). Trying again will not help; the CTO has to repair this. Nothing for you to do.`};
  if(agent?.liveness==='stalled'&&(recentOutputActive(agent)&&!agent.stall_exhausted))return{status:'STATUS UPDATE OVERDUE',progress:deliveryProgress,progressTone:'active',ctoAction:'CTO: requesting a short status update',next:'The Delivery agent is working but has not posted a progress update recently. The app has asked it for one. Nothing for you to do.'};
  if(agent?.liveness==='stalled')return{status:'REPAIR IN PROGRESS',progress:deliveryProgress,progressTone:'repair',ctoAction:'CTO: recovering automation',next:'The Delivery agent stopped reporting. The app is restarting it from its saved work. Nothing for you to do.'};
  if(currentReview?.status==='claimed'){const final=currentReview.phase==='final_acceptance';return{status:'INDEPENDENT REVIEW IN PROGRESS',progress:final?86:staged(.85),progressTone:'active',ctoAction:'CTO: monitoring independent review',next:`An Independent Reviewer is testing ${reviewScope(currentReview)} with its own set of checks, separate from the ones Delivery ran. Nothing for you to do.`};}
  if(currentReview?.status==='reserved'&&currentReview.delivery_state==='executing'){return{status:'DELIVERY TESTING / REVIEWER AUTHORING',progress:staged(.65),progressTone:'active',ctoAction:'CTO: monitoring bounded parallel work',next:`Delivery is running its own checks while the independent reviewer prepares separate tests for ${reviewScope(currentReview)}. The reviewer starts testing when Delivery's checks pass. Nothing for you to do.`};}
  if(currentReview?.status==='reserved'){const final=currentReview.phase==='final_acceptance';return{status:'REVIEWER PREPARING CHALLENGE LEDGER',progress:final?84:staged(.7),progressTone:'active',ctoAction:'CTO: the reviewer is preparing its tests',next:`The independent reviewer has taken ${reviewScope(currentReview)} and is preparing its own tests, different from the ones Delivery ran. The review starts when they are ready. Nothing for you to do.`};}
  if(currentReview?.status==='authoring'){return{status:'DELIVERY TESTING / REVIEW READY',progress:staged(.55),progressTone:'active',ctoAction:'CTO: arranging the independent review',next:`Delivery is running its checks for ${reviewScope(currentReview)}. A copy of the work is set aside so the reviewer can prepare tests now; the review starts after Delivery's checks pass. Nothing for you to do.`};}
  if(currentReview?.status==='open'){const final=currentReview.phase==='final_acceptance';return{status:'INDEPENDENT REVIEW IN PROGRESS',progress:final?82:staged(.55),progressTone:'active',ctoAction:'CTO: monitoring the review queue',next:`The review for ${reviewScope(currentReview)} is waiting for the independent reviewer to pick it up. Nothing for you to do.`};}
  if(finalPassed||agent?.status==='release_wait'||agent?.status==='done'||agent?.status==='final_review_passed')return{status:'FINAL RELEASE CHECKS',progress:92,progressTone:'active',ctoAction:'CTO: checking that the version prepared for you is the one that passed review',next:'Building and the independent review have passed. The CTO is checking that the version prepared for you is exactly the one that passed. It is not ready for your test yet. Nothing for you to do.'};
  if(total>0&&done===total){const application=(state.delivery_plans||{})[name]?.mode==='application';return{status:'INDEPENDENT REVIEW IN PROGRESS',progress:78,progressTone:'active',ctoAction:'CTO: requiring final acceptance',next:`The separate ${application?'parts':'steps'} have each passed. The whole ${application?'app':'task'} still needs a complete test and an independent review. Nothing for you to do.`};}
  if(agent?.status==='repairing'||agent?.status==='CONSOLIDATED_REPAIR')return{status:'REPAIR IN PROGRESS',progress:staged(.85),progressTone:'repair',ctoAction:'CTO: monitoring the repair cycle',next:'The review found a problem. Delivery is fixing it and will send it for a new independent review. Nothing for you to do.'};
  const mode=(state.delivery_plans||{})[name]?.mode||((state.task_chunks||{})[name]?'chunked':'atomic');
  const next=mode==='application'?'Delivery is building and checking the next part of your app. Nothing for you to do.':mode==='atomic'?'Delivery is building your requested change and checking it. An independent reviewer checks the result next. Nothing for you to do.':'Delivery is building and checking the next small step. Nothing for you to do.';
  return{status:'DEVELOPMENT IN PROGRESS',progress:deliveryProgress,progressTone:'active',ctoAction:'CTO: monitoring delivery gates',next};
}

// item 24: failed test attempts in plain words (count, one sentence, full text behind Details).
const openAttempts=new Set();
if(typeof document!=='undefined'&&typeof document.addEventListener==='function')document.addEventListener('toggle',event=>{const node=event.target;if(node&&node.dataset&&node.dataset.attemptKey){if(node.open)openAttempts.add(node.dataset.attemptKey);else openAttempts.delete(node.dataset.attemptKey);}},true);
function attemptsHtml(summary,key,label){
  if(!summary)return'';
  const rows=(summary.details||[]).map(item=>`<li><span>${esc(item.at?relativeUpdate(item.at):'')}</span> ${esc(item.sentence)}<pre class="attempt-tech">${esc(item.technical)}</pre></li>`).join('');
  return`<div class="attempts" data-attempts="${esc(key)}">${label?`<strong>${esc(label)}</strong> `:''}${esc(summary.headline)}<details data-attempt-key="${esc(key)}"><summary>Details</summary><small>${esc(summary.details_note||'')}. The technical text is exactly as recorded.</small><ul>${rows}</ul></details></div>`;
}
function keepAttempts(container,rewrite){
  if(typeof document==='undefined'||typeof container?.querySelectorAll!=='function'){rewrite();return;}
  const active=document.activeElement,holder=active&&active.tagName==='SUMMARY'&&container.contains(active)?active.closest('details[data-attempt-key]'):null,key=holder?holder.dataset.attemptKey:'';
  rewrite();
  container.querySelectorAll('details[data-attempt-key]').forEach(node=>{if(openAttempts.has(node.dataset.attemptKey))node.open=true;});
  if(key){const again=[...container.querySelectorAll('details[data-attempt-key]')].find(node=>node.dataset.attemptKey===key);again?.querySelector('summary')?.focus({preventScroll:true});}
}
function deliveryFailures(state,task){return(state.failure_words||{}).delivery?.[task]||null;}
function staleBrief(state,task,brief){
  const failures=deliveryFailures(state,task);
  return Boolean(failures&&brief&&brief.update&&brief.updated_at&&Date.parse(failures.latest_at)>Date.parse(brief.updated_at));
}
function currentUpdateText(state,task,brief,stage){
  if(!staleBrief(state,task,brief))return brief?.update||'';
  return`Delivery's last note ("${brief.update}", ${relativeUpdate(brief.updated_at)}) is older than the latest failed test, so it may be out of date. Where things stand now: ${stage?`stage "${stage}". `:''}${deliveryFailures(state,task).headline}`;
}
function agentAttemptsHtml(agent,state){
  if(agent.role==='engineering'||agent.role==='development'){
    return agent.task&&agent.task!=='AWAITING_OWNER_DIRECTION'?attemptsHtml(deliveryFailures(state,agent.task),'a:'+agent.id,''):'';
  }
  if(agent.role!=='qa')return'';
  const task=reviewerAssignment(agent,state)?.task||'';
  if(!task)return'';
  const own=((state.failure_words||{}).reviewer||{})[task],delivery=deliveryFailures(state,task);
  return(own?attemptsHtml(own,'a:'+agent.id,''):'<div class="attempts">No test by this reviewer has failed.</div>')+(delivery?`<div class="attempts"><em>This review waits on Delivery's own test run.</em></div>`+attemptsHtml(delivery,'a:'+agent.id+':d',''):'');
}
function taskProgress(state,name,facts,gate,confirmation={}){
  const reviews=orderedReviews(facts.reviews),latest=reviews.at(-1),plan=(state.delivery_plans||{})[name],brief=(state.task_briefs||{})[name];
  const confirmed=Boolean(confirmation.text||(state.requirement_confirmations||{})[name]?.text);
  const deliveryCertified=reviews.some(item=>item.delivery_state==='passed'&&Boolean(item.delivery_evidence));
  // owner 2026-12-14: a version he released himself (he closed the findings or took it as it was) is past the review step too
  const waiver=(state.owner_review_waivers||{})[name]||{};
  const newestFinal=reviews.filter(item=>item.phase==='final_acceptance').at(-1)||{};     // a later review replaces his decision on an earlier one
  const ownerReleased=waiver.kind!=='cancelled_without_bug'&&Boolean(newestFinal.id)&&newestFinal.id===waiver.request_id&&newestFinal.reviewed_commit===waiver.head_commit;
  const finalReviewed=ownerReleased||reviews.some(item=>item.phase==='final_acceptance'&&item.status==='passed');
  const released=['VISUAL_TEST_REQUIRED','ACCEPTED'].includes((state.releases||{})[name]?.status);
  const accepted=(state.release_decisions||{})[name]?.decision==='accepted';
  const overallChecks=[confirmed,deliveryCertified,finalReviewed,released,accepted];
  const paused=['draining','paused'].includes(state.project_pause?.status);
  let label='Development',checks=[Boolean(plan),Boolean(brief?.update),Boolean(latest),deliveryCertified];
  if(paused){label='Paused safely';checks=[true];}
  else if(gate.status==='AWAITING FINAL REQUIREMENTS'){label='Requirements';checks=[confirmed];}
  else if(gate.status.includes('DELIVERY TESTING')){label='Delivery testing';checks=[Boolean(latest),latest?.delivery_state==='executing'||deliveryCertified,deliveryCertified];}
  else if(gate.status==='REVIEWER PREPARING CHALLENGE LEDGER'){label='Review preparation';checks=[Boolean(latest),Boolean(latest?.reviewer_initial_intents?.length),Boolean(latest?.challenge_ledger)];}
  else if(gate.status==='INDEPENDENT REVIEW IN PROGRESS'){label='Independent review';checks=[Boolean(latest?.challenge_ledger),Boolean(latest?.claimed_by),Boolean(latest?.evidence),['passed','failed'].includes(latest?.status)];}
  else if(gate.status==='OWNER REJECTED / REPAIR REQUIRED'){
    const repair=(state.release_repairs||{})[name]||{},created=String(repair.created_at||'');
    label='Owner-requested repair';checks=[Boolean(repair.reason),repair.status==='DELIVERY_REPAIR_IN_PROGRESS',reviews.some(item=>String(item.requested_at||'')>created)];
  }
  else if(gate.status==='REPAIR IN PROGRESS'){label='Repair and re-review';checks=[reviews.some(item=>item.status==='failed'),Boolean(latest?.repair_package_id),Boolean(latest&&latest.status!=='failed')];}
  else if(gate.status==='FINAL RELEASE CHECKS'||gate.status==='DEPLOYMENT REFRESH REQUIRED'){label='Release checks';checks=[finalReviewed,facts.agent?.status==='done',released];}
  else if(gate.status==='READY FOR YOUR TEST'){label='Owner testing';checks=[released];}
  else if(gate.status==='OWNER ACCEPTED'){label='Completed';checks=[accepted];}
  const count=list=>list.filter(Boolean).length,total=Math.max(1,checks.length);
  // owner 2026-12-14 ("we are at final review why it shows 2 out of 5"): the five steps are named, each marked done, now or to come
  const stepLabels=['Your requirements, confirmed',"The builder's own tests",ownerReleased?'Your own release of this version, in place of a passed review':'The independent final review','The version prepared for you to try','Your acceptance'];
  const firstOpen=overallChecks.indexOf(false);
  const steps=stepLabels.map((text,index)=>({label:text,state:overallChecks[index]?'done':index===firstOpen?'now':'todo'}));
  return{overall:{completed:count(overallChecks),total:overallChecks.length,steps},current:{label,completed:count(checks),total}};
}

function taskFacts(state,contracts,name){
  const allChunks=Object.entries((state.task_chunks||{})[name]||{});
  // A chunk Delivery retired (removed or merged) is shown but never counted: progress is live work only.
  const chunks=allChunks.map(entry=>entry[1]).filter(item=>item.status!=='retired');
  const plan=(state.delivery_plans||{})[name]||{};
  const mode=plan.mode||(allChunks.length?'chunked':'atomic');
  // A retired (superseded) subtask is shown but never counted: progress is live work only.
  const allSubtasks=Object.values(plan.subtasks||{});
  const subtasks=allSubtasks.filter(item=>item.status!=='superseded');
  const reviews=Object.values(state.qa_requests||{}).filter(item=>item.task===name);
  const agents=Object.values(state.agents||{});
  const agent=agents.find(item=>item.task===name&&['engineering','development'].includes(item.role))||agents.find(item=>item.task===name);
  const passedSubtasks=subtasks.filter(item=>item.status==='passed').length;
  const done=mode==='application'?subtasks.reduce((credit,item)=>{
    if(item.status==='passed')return credit+1;
    const leaves=Object.values(item.chunks||{});
    // Nested chunks can earn most of their subtask's credit, but the last 10%
    // belongs to the independent subtask-acceptance gate itself.
    return credit+(leaves.length ? .9*leaves.filter(chunk=>chunk.status==='passed').length/leaves.length : 0);
  },0):chunks.filter(item=>item.status==='passed').length;
  const total=mode==='application'?subtasks.length:chunks.length;
  const nestedChunks=subtasks.flatMap(item=>Object.values(item.chunks||{}));
  const progressText=mode==='application'?`${passedSubtasks} product ${passedSubtasks===1?'subtask':'subtasks'} checked by the independent reviewer · ${Math.max(0,total-passedSubtasks)} remaining`:mode==='atomic'?'One piece of work · an independent reviewer must check it before you try it':`${done} ${done===1?'change':'changes'} checked and passed · ${Math.max(0,total-done)} remaining`;
  return{mode,plan,subtasks,allSubtasks,chunks,allChunks,reviews,agent,done,total,nestedChunks,progressText,contract:(contracts||{})[name]||{}};
}

// 2026-09-28 backlog #12: one View app button per release card. No command or
// port input: the click starts the exact reviewed candidate with the owner's
// settings and opens it in a tab.
const viewAppRuns={};
function releasePreviewHtml(release){
  if(release?.build&&!release.build.with_web_app)return'';   // a program to download has nothing to open in a browser
  const preview=release?.preview||{};
  const commit=String(release?.head_commit||'').slice(0,10);
  const name=String(release?.task||''), task=esc(JSON.stringify(name)), id=esc(name);
  const location=[preview.branch?`branch <code>${esc(preview.branch)}</code>`:'',commit?`commit <code>${esc(commit)}</code>`:''].filter(Boolean).join(' · ');
  const where=preview.workspace?`<p class="preview-where"><strong>Where the delivered work is:</strong> <code>${esc(preview.workspace)}</code>${location?` <small>(${location})</small>`:''}</p>`:'';
  // Owner, 2026-11-07: decided once at delivery (record_release_ready), not recomputed here on
  // every render — a change to a non-app's workspace after release never makes the button return.
  // Owner 2026-11-28: a phone app (Flutter with an iOS folder) opens on the iPhone simulator; a release recorded before this
  // knew phone apps said "not an app to open", so the supervisor's "phone" status wins over that older answer.
  const phone=preview.kind==='phone';
  if(release?.app_openable===false&&!phone){
    return `<div class="release-preview"><strong>This work is not an app to open.</strong>${where}</div>`;
  }
  const run=viewAppRuns[name];
  const starting=Boolean(run)||(preview.status==='starting'&&preview.requested==='view_app');
  const failed=!run&&preview.status==='failed';
  const notStartable=failed&&/nothing here we know how to start/.test(String(preview.error||''));
  const tone=failed?' failed':(preview.status==='ready'||preview.status==='app_bundle'||preview.status==='phone_open')?' ready':'';
  const line=starting?viewAppStartingText(run?.started||Date.parse(preview.requested_at||'')||Date.now())
    :failed?(notStartable?`Mission Control could not find a web page to open here, and no download was kept for this release. See the note above for how to get the program.`:`The app could not start: ${esc(preview.error||'unknown reason')}`)
    :preview.status==='ready'?'The reviewed version is running on this computer.'
    :preview.status==='phone_open'?`The reviewed version is open on the ${esc(preview.device||'iPhone')} simulator. Look at the iPhone window on your screen.`:'';
  const log=failed&&preview.log_tail?`<details class="preview-log-details"><summary>Show the log</summary><pre class="preview-log">${esc(preview.log_tail)}</pre></details>`:'';
  // Owner, 2026-09-28: when the app will not start here, the card gives the full command to run it yourself.
  const runYourself=failed&&preview.run_yourself?`<p>Or run it yourself:</p><pre class="preview-run" id="run-yourself-${id}">${esc(preview.run_yourself)}</pre><div class="actions"><button type="button" class="secondary" onclick="copyRunYourself(${task})">Copy</button><small>Paste it into Terminal and press Return.</small></div>`:'';
  const intro=phone?`Open on iPhone builds the reviewed version (<code>${esc(commit)}</code>) and opens it on the iPhone simulator on this computer.`
    :`View app opens the reviewed version (<code>${esc(commit)}</code>) in a new tab, running on this computer only, with your settings.`;
  const label=phone?'Open on iPhone':'View app';
  return `<div class="release-preview${tone}"><strong>See it running before you decide</strong><p>${intro}</p>${where}<div class="actions"><button type="button" class="preview-link view-app${starting?' busy':''}" id="view-app-${id}" onclick="viewApp(${task},${phone})"${starting?' disabled aria-busy="true"':''}>${starting?'<span class="spin" aria-hidden="true"></span>Starting…':label}</button></div><p class="preview-hint" id="preview-hint-${id}" role="status">${line}</p>${runYourself}${log}</div>`;
}
async function copyRunYourself(task){
  const node=document.getElementById('run-yourself-'+task),hint=el('#preview-hint-'+CSS.escape(task));
  try{await navigator.clipboard.writeText(node?.textContent||'');if(hint)hint.textContent='Copied. Paste it into Terminal and press Return.';}
  catch(error){if(node){const range=document.createRange();range.selectNodeContents(node);const selection=getSelection();selection.removeAllRanges();selection.addRange(range);}if(hint)hint.textContent='Selected. Press Command-C to copy it.';}
}
function viewAppStartingText(started){
  const seconds=Math.max(0,Math.round((Date.now()-started)/1000));
  return `Starting the app… ${seconds} s (usually under a minute)`;
}
async function releasePreviewNow(task){
  const data=await fetch(apiPath('/api/dashboard'),{cache:'no-store'}).then(response=>response.json());
  return ((data.state||{}).releases||{})[task]?.preview||{};
}
async function viewApp(task,phone){
  if(viewAppRuns[task])return;
  const hint=()=>el('#preview-hint-'+CSS.escape(task));
  const run=viewAppRuns[task]={started:Date.now()};
  // Opened inside the click so the browser allows it; pointed at the app once it answers. A phone app opens on the simulator: no tab.
  const tab=phone?null:window.open('about:blank','_blank');if(tab){try{tab.opener=null;}catch(error){}}
  try{if(tab){tab.document.title='Starting the app…';tab.document.body.innerHTML='<p style="font:16px -apple-system,system-ui,sans-serif;padding:32px">Starting the app you are reviewing…</p>';}}catch(error){}
  const timer=setInterval(()=>{const node=hint();if(node)node.textContent=viewAppStartingText(run.started);},1000);
  await refresh();
  let outcome={};
  try{
    outcome=await call('/api/releases/'+encodeURIComponent(task)+'/view-app',{});
    // The worker gives up after its startup timeout (at most 300 s) and records why; a phone build may take up to 15 minutes.
    while(outcome.status==='starting'&&Date.now()-run.started<(phone?930000:330000)){
      await new Promise(resolve=>setTimeout(resolve,1000));
      const preview=await releasePreviewNow(task);
      if(preview.status==='ready'&&preview.url)outcome={status:'ready',url:preview.url};
      else if(preview.status==='phone_open')outcome={status:'phone_open',device:preview.device};
      else if(preview.status==='failed')outcome={status:'failed'};
    }
  }catch(error){outcome={status:'error',error:error.message};}
  clearInterval(timer);
  delete viewAppRuns[task];
  if(outcome.status==='ready'){
    if(tab&&!tab.closed)tab.location.href=outcome.url;else window.open(outcome.url,'_blank','noopener');
  }else if(outcome.status==='opened'||outcome.status==='phone_open'){if(tab&&!tab.closed)tab.close();}
  else if(tab&&!tab.closed){
    // Owner, 2026-10-02: never a window that opens empty and vanishes - it says why.
    let reason=outcome.error||'';
    if(outcome.status==='failed'){try{reason=(await releasePreviewNow(task)).error||'';}catch(error){}}
    const title=outcome.status==='starting'?'The app is still starting':'The app could not start';
    const detail=outcome.status==='starting'?'Click View app again in a moment.':(reason?reason.charAt(0).toUpperCase()+reason.slice(1):'The reason is shown in Mission Control.');
    try{tab.document.title=title;tab.document.body.innerHTML=`<div style="font:16px -apple-system,system-ui,sans-serif;padding:32px;max-width:640px;line-height:1.5"><h1 style="font-size:22px">${esc(title)}</h1><p>${esc(detail)}</p><p>Mission Control shows the details and a command to run it yourself. You can close this tab.</p></div>`;}catch(error){}
  }
  await refresh();
  const node=hint();
  if(!node)return;
  if(outcome.status==='opened')node.textContent=`${outcome.app_name||'The app'} is opening on your screen.`;
  else if(outcome.status==='phone_open')node.textContent=`The reviewed version is open on the ${outcome.device||'iPhone'} simulator. Look at the iPhone window on your screen.`;
  else if(outcome.status==='error')node.textContent='The app could not start: '+outcome.error;
  else if(outcome.status==='starting')node.textContent='The app is still starting. Click View app again in a moment.';
}
async function loadAccessPanel(){
  try{
    const response=await fetch(apiPath('/api/settings'),{cache:'no-store'});
    if(!response.ok)return;
    const data=await response.json();
    el('#access-claude-path').textContent=data?.claude?.settings_path||'Unavailable';
    el('#access-codex-path').textContent=(data?.codex?.config_path||'Unavailable')+'  →  [projects."'+(data?.workspace_root||'')+'"]';
  }catch(error){}
}
// Owner 2026-10-15: a task whose deliverable is a document (a report, a
// plan, an assessment) shows the owner where it is - the file Delivery marked
// with contract-evidence --for-owner (or the CTO with deliverable-file).
// View app is left exactly as it is; it starts the app, not the document.
function documentLinksHtml(links,name,where){
  const items=Array.isArray(links)?links.filter(Boolean):[];
  if(!items.length)return'';
  const latest=items.filter(item=>item.latest),earlier=items.filter(item=>!item.latest);
  const line=item=>item.available
    ?`<li><a href="${esc(apiPath(item.url))}" target="_blank" rel="noopener" data-deliverable-link="${esc(item.deliverable)}">${esc(item.label)}</a>: ${esc(item.title)}</li>`
    :`<li class="unavailable">${esc(item.title)} — cannot be shown: ${esc(item.reason)}. ${esc(item.recovery||'')}</li>`;
  const earlierBlock=earlier.length?`<details><summary>Earlier versions (${earlier.length})</summary><ul>${earlier.map(line).join('')}</ul></details>`:'';
  const note=where==='release'?'<small>This task delivered a document. View app starts the app itself; it does not show the document.</small>':'';
  return `<div class="delivered-documents" data-delivered-documents="${esc(name)}"><strong>Read what was delivered</strong><ul>${latest.map(line).join('')}</ul>${earlierBlock}${note}</div>`;
}
function deliveredDocumentsHtml(name,where){
  return documentLinksHtml((lastBoard&&lastBoard.deliverable_links||{})[name],name,where);
}
function ownerTestPlanHtml(release){
  const fallback='Verify the released result against the final agreed requirements shown above.';
  // the owner never runs or verifies a test: a step about the agents' own tests (older records carry them) is not shown
  const agentTests=/\b(automated|unit|integration|regression|e2e|end-to-end)\b.*\btests?\b|\btests?\b.*\b(pass|passing|suite|coverage)\b|\btest suite\b|\bpytest\b|\bunittest\b|\blint/i;
  const listed=Array.isArray(release?.owner_test_steps)?release.owner_test_steps.filter(step=>!agentTests.test(String(step))):[];
  const steps=listed.length?listed.slice(0,8):[fallback];
  // D-023: what the review could not run for real is listed first, in plain words ("Not tested for real: <requirement> — <why>")
  const unproven=Array.isArray(release?.not_tested_for_real)?release.not_tested_for_real:[];
  const unprovenBlock=unproven.length?`<p class="not-tested-for-real"><strong>Not tested for real by the review:</strong></p><ul class="not-tested-for-real">${unproven.map(line=>`<li>${esc(line)}</li>`).join('')}</ul>`:'';
  return `<div class="owner-test-plan"><strong>What to test before accepting</strong>${unprovenBlock}<ol>${steps.map(step=>`<li>${esc(step)}</li>`).join('')}</ol></div>`;
}
// Owner 2026-10-21 ("Get the build"): a program built on the test machine is downloaded from the card, never previewed.
function formatBytes(count){
  const n=Number(count)||0;
  if(n<1024)return n+' bytes';
  if(n<1048576)return (n/1024).toFixed(1)+' KB';
  return (n/1048576).toFixed(1)+' MB';
}
function buildBlockHtml(card){
  if(!card||!Array.isArray(card.outputs)||!card.outputs.length)return'';
  const broken=card.intact===false;
  const launch=item=>{const check=(card.launch_checks||{})[item.name]||{status:'unverified',note:''};return check.status==='ok'?'<br><small>Launched from the test machine before it was collected: it started.</small>':`<br><small>Not launched on the test machine${check.note?': '+esc(check.note):''}. Try it yourself with the steps below.</small>`;};
  const rows=card.outputs.map(item=>`<li><strong>${esc(item.name)}</strong> · ${esc(formatBytes(item.size))}<br><small>SHA-256 <code>${esc(item.sha256)}</code></small>${launch(item)}${broken?'':` <a class="build-download" href="${esc(apiPath('/api/builds/'+encodeURIComponent(card.manifest_id)+'/'+encodeURIComponent(item.name)))}" download>Download</a>`}</li>`).join('');
  const steps=Array.isArray(card.steps)&&card.steps.length?`<ol>${card.steps.map(step=>`<li>${esc(step)}</li>`).join('')}</ol>`:'';
  const problem=broken?`<p class="build-problem"><strong>This build cannot be downloaded now.</strong> ${esc(card.problem||'The collected file is missing or changed.')} The record of the original build is kept. If you have not accepted yet, Delivery will provide a replacement. If you already accepted, a replacement needs a new task: ask Delivery.</p>`:'';
  const where=card.machine?` on <code>${esc(card.machine)}</code>`:'';
  const commit=card.reviewed_commit?` from commit <code>${esc(String(card.reviewed_commit).slice(0,10))}</code>`:'';
  return `<div class="release-build${broken?' failed':' ready'}" data-build="${esc(card.manifest_id||'')}"><strong>Get the build</strong><p>Built and tested${where}${commit}. Check the SHA-256 of what you download against the line under each file.</p><ul class="build-files">${rows}</ul>${problem}<div class="build-how"><p><strong>For:</strong> ${esc(card.platform||'')}</p><p><strong>You need:</strong> ${esc(card.requirements||'')}</p><p><strong>How to try it:</strong></p>${steps}<p><strong>You should see:</strong> ${esc(card.expect||'')}</p><p><small>Your computer may warn that it cannot confirm who made this program, because this test download has no verified publisher signature. That is expected; run it only if it is the program you asked for.</small></p></div></div>`;
}
function releaseBuildCard(state,name){
  return ((lastBoard&&lastBoard.builds)||{})[name]||(((state.releases||{})[name])||{}).build||null;
}
// Owner 2026-10-22 (why-windows): a release made before downloads existed has no file to hand out and View app cannot
// start it. Said once, in plain words, on the open and on the accepted release card alike; hedged, because the failure
// itself only proves that no web page was found.
function noDownloadNoticeHtml(state,name){
  const release=(state.releases||{})[name];
  if(!release||release.build||releaseBuildCard(state,name))return'';
  const preview=release.preview||{};
  if(preview.status!=='failed'||!/nothing here we know how to start/.test(String(preview.error||'')))return'';
  return noDownloadHtml(name);
}
function noDownloadHtml(name){
  return `<div class="release-nodownload" role="note"><strong>No download is available for this release</strong><p>Mission Control found no web page to open and no downloadable file was kept. If this is a program (for example a Windows program), it was made before downloads were kept. To get it, resume the project if it is paused, then give Delivery this direction: "Build ${esc(name)} again and publish it for download."</p></div>`;
}
// Stage 6b: an Analyze code task has no app. The card opens the report from the delivered work instead.
function analysisReportHtml(name){
  const task=esc(JSON.stringify(name));
  return `<div class="release-preview"><strong>Read the report</strong><p>This task was an analysis, so there is no app to run. View FINDINGS.md opens the report from the delivered work in a new tab.</p><div class="actions"><button type="button" class="preview-link view-findings" onclick="viewFindings(${task})">View FINDINGS.md</button></div></div>`;
}
function viewFindings(task){window.open(apiPath('/api/releases/'+encodeURIComponent(task)+'/findings'),'_blank','noopener');}
function releaseResponseHtml(state,name){
  const inner=releaseResponseCore(state,name);
  return inner?noDownloadNoticeHtml(state,name)+buildBlockHtml(releaseBuildCard(state,name))+inner:'';
}
// The card for an Accept that uploads by itself (the project has an upload destination). Plain words only; the saved git
// output stays on the board for the CTO and is never shown. "Upload again" is the owner's only control.
// Saved-data upgrade safety (owner 2026-11-16): a changed-data release shows this box above the Accept buttons, with
// the plain result of the board's upgrade/go-back check and the four UPGRADING.md sections; Accept is disabled until
// the owner ticks "I have made the backup", and submitAccepted() then sends the frozen snapshot's sha256 back so the
// server can tie that one confirmation to this exact release (record_release_decision's saved_data_confirmed).
function savedDataBoxHtml(info){
  if(!info||info.status!=='changed')return'';
  const resultLine={
    passed:'Tested on a test copy, updating from the last version you accepted: your earlier data was kept, and going back to that version restored it.',
    failed:`The test on a test copy FAILED: ${esc(info.reason||'the upgrade check did not pass')}. Accepting may damage your saved data.`,
    not_run:`Not tested here: ${esc(info.reason||'the check could not run on this machine')}. Make the backup before you update.`,
    first_version:'This is the first version, so there is nothing to update from.',
    missing:`The update could not be tested because ${esc(info.reason||'required information')} were not provided. Make the backup yourself before you update.`,
  }[info.result]||'Not tested here. Make the backup before you update.';
  const sections=(info.upgrading_sections||[]).map(section=>`<div class="saved-data-section"><strong>${esc(section.heading)}</strong><p>${esc(section.body)}</p></div>`).join('');
  return `<div class="saved-data-box" data-saved-data-box role="note"><strong>Saved data</strong><p>This update changes your saved data: ${esc(info.what||'')}.</p>${sections}<p class="saved-data-result">${resultLine}</p></div>`;
}
function savedDataConfirmHtml(info){
  if(!info||info.status!=='changed')return'';
  return `<label class="saved-data-confirm"><input type="checkbox" id="saved-data-confirm-checkbox" onchange="savedDataConfirmChanged(this)"> I have made the backup described above.</label>`;
}
function savedDataConfirmChanged(box){
  const button=document.getElementById('accept-button');
  if(button)button.disabled=!box.checked;
}
function uploadCardHtml(name,upload){
  const where=`${esc(upload.url)} (${esc(upload.branch)})`,task=esc(JSON.stringify(name));
  const last=(upload.attempts||[]).slice(-1)[0]||{};
  if(upload.status==='uploaded')return `<div class="release-response recorded upload-card uploaded" aria-live="polite"><strong>Accepted and uploaded to ${where}</strong><p>The approved version is now on that branch. Nothing more to do.</p></div>`;
  if(upload.status==='failed'||upload.status==='diverged'){
    const why=upload.status==='diverged'?'The repository already has work this project does not have, so nothing was uploaded and nothing there was changed.':(last.reason||'The upload did not go through.');
    return `<div class="release-response recorded upload-card upload-stopped" aria-live="polite"><strong>Accepted, but not uploaded to ${where}</strong><div class="release-reason"><span>Why</span><p>${esc(why)}</p></div><p>Your approval is saved and the approved version is in this project. Nothing was sent to the repository.</p><div class="actions"><button type="button" onclick="retryUpload(${task})">Upload again</button></div></div>`;
  }
  const started=last.started_at?` <small>(started ${esc(String(last.started_at).slice(11,19))} UTC)</small>`:'';
  return `<div class="release-response recorded upload-card uploading" aria-live="polite"><strong><span class="spin" aria-hidden="true"></span>Accepted. Uploading to ${where}…</strong>${started}<p>This can take a minute. You can keep working.</p></div>`;
}
async function retryUpload(task){
  try{await call('/api/uploads/'+encodeURIComponent(task)+'/retry',{});el('#notice').textContent='Uploading again.';await refresh();}
  catch(error){el('#notice').textContent='We could not start the upload. '+(error?.message||'Please try again.');await refresh();}
}
function releaseResponseCore(state,name){
  const release=(state.releases||{})[name];
  // Once the merge is done the release reads ACCEPTED: a project that uploads on Accept keeps showing its upload until it ends.
  const savedAccept=(state.release_decisions||{})[name];
  if(release?.status==='ACCEPTED'&&savedAccept?.decision==='accepted'&&savedAccept.upload?.url)return uploadCardHtml(name,savedAccept.upload);
  if(release?.status!=='VISUAL_TEST_REQUIRED')return'';
  const acceptRuntimeGated=Boolean(release?.checks?.deployed_runtime_verified||release?.checks?.deployed_chat_verified);
  if(loadedRuntimeManaged&&acceptRuntimeGated&&release?.runtime_verification_deferred_to_target_acceptance!==true&&(!loadedRuntimeCommit||release?.head_commit!==loadedRuntimeCommit))return `<div class="release-response recorded" aria-live="polite"><strong>Acceptance unavailable</strong><p>Mission Control is running a different version from the one that was reviewed, so Accept is switched off for now. The CTO is loading the reviewed version; nothing for you to do.</p></div>`;
  const response=(state.release_decisions||{})[name];
  if(!response&&acceptedByOwner.has(name))return acceptedThanksHtml(name);
  if(!response&&((state.accepted_tasks||[]).includes(name)||(state.git_acceptances||{})[name]))return acceptedThanksHtml(name);   // never offer Accepted again
  if(response){
    if(response.decision==='accepted'){
      const acceptance=(state.git_acceptances||{})[name],instruction=(state.remote_push_instructions||{})[name],outcome=(state.remote_push_outcomes||{})[name],task=esc(JSON.stringify(name));
      const failed=response.git_acceptance;
      if(!acceptance&&failed?.status==='failed')return `<div class="release-response recorded acceptance-failed" aria-live="polite"><strong>Accepted, but the app was not updated yet</strong><div class="release-reason"><span>Why</span><p>${esc(failed.reason||'The approved work could not be added to the project.')}</p></div><p>Your approval is saved. Ask the CTO to fix the reason above, then press the button to add the approved work to the project.</p><div class="actions"><button type="button" onclick="submitAccepted(${task})">Try Accept again</button></div></div>`;
      if(response.upload&&response.upload.url&&(acceptance||response.upload.commit))return uploadCardHtml(name,response.upload);   // a project with a destination: Accept uploads by itself
      if(!acceptance)return `<div class="release-response recorded" aria-live="polite"><strong>Your response: Accepted</strong><p>Your approval is saved, but the approved work has not been added to the project yet. Nothing was sent to online storage. The agents are finishing this; nothing for you to do.</p></div>`;
      if(outcome?.outcome==='pushed')return `<div class="release-response recorded" aria-live="polite"><strong>Accepted and uploaded</strong><p>The approved version was uploaded to ${esc(outcome.remote)} (${esc(outcome.branch)}) after your confirmation. Nothing more to do for this upload.</p></div>`;
      if(instruction&&!instruction.used_at)return `<div class="release-response recorded" aria-live="polite"><strong>Accepted on this computer</strong><p>Your upload request is saved. Press the button to upload the approved version. The upload stops by itself if the destination changed since it was checked.</p><div class="actions"><button type="button" onclick="confirmPush(${task},${esc(JSON.stringify(instruction.id))})">Confirm upload now</button></div></div>`;
      return `<div class="release-response recorded" aria-live="polite"><strong>Accepted on this computer</strong><p>Your approved changes are now part of the project on this computer. They have not been sent to online storage. Use the button if you want to upload them.</p><div class="actions"><button type="button" onclick="openPushDialog(${task})">Upload approved version…</button></div></div>`;
    }
    const count=Number(response.attachments?.length||0);
    const files=count===1?'1 attachment':`${count} attachments`;
    const repair=(state.release_repairs||{})[name]||{};
    const reason=String(response.reason||repair.reason||'').trim();
    const reasonText=reason?esc(reason):'Reason unavailable for this older response.';
    return `<div class="release-response recorded" aria-live="polite"><strong>OWNER REJECTED / REPAIR REQUIRED</strong><div class="release-reason"><span>Reason</span><p>${reasonText}</p></div><p>Your explanation and ${files} are saved. Delivery will use them in a new repair, review, and release cycle.</p></div>`;
  }
  const task=esc(JSON.stringify(name));
  const savedDataInfo=release?.saved_data;
  const needsBackupConfirm=savedDataInfo?.status==='changed';
  return `<div class="release-response">${deliveredDocumentsHtml(name,'release')}${(state.task_kinds||{})[name]==='analysis'?analysisReportHtml(name):releasePreviewHtml(release)}${checkedInAdvanceHtml((state.requirement_confirmations||{})[name],name)}<h4>When you finish your test</h4>${ownerTestPlanHtml(release)}${savedDataBoxHtml(savedDataInfo)}<p>Tell us whether you accept this release.</p>${savedDataConfirmHtml(savedDataInfo)}<div class="actions"><button type="button" class="secondary" id="accept-button" ${needsBackupConfirm?'disabled':''} onclick="submitAccepted(${task})">Accepted</button><button type="button" onclick="openDecisionDialog(${task})">Not accepted</button></div></div>`;
}

function taskLatestTimestamp(state,name){
  const indexed=state.latest_event_at_by_task?.[name];
  if(indexed)return Date.parse(String(indexed))||0;
  const values=[];
  for(const item of Object.values(state.qa_requests||{})){if(item.task===name)values.push(item.requested_at,item.claimed_at,item.completed_at,item.updated_at);}
  for(const item of Object.values(state.agents||{})){if(item.task===name)values.push(item.last_status_at,item.spawned_at);}
  for(const item of state.events||[]){if(item.task===name)values.push(item.at);}
  for(const item of Object.values(state.releases||{})){if(item.task===name)values.push(item.recorded_at);}
  for(const item of Object.values(state.release_decisions||{})){if(item.task===name)values.push(item.recorded_at);}
  for(const item of Object.values(state.release_repairs||{})){if(item.task===name)values.push(item.updated_at,item.created_at);}
  for(const item of Object.values(state.owner_clarifications||{}).flat()){if(item.task===name)values.push(item.created_at);}
  const timestamps=values.map(value=>Date.parse(String(value||''))).filter(value=>Number.isFinite(value));
  return timestamps.length?Math.max(...timestamps):0;
}

function orderTasksByLatest(state,names){
  return [...new Set(names)].filter(Boolean).sort((left,right)=>taskLatestTimestamp(state,right)-taskLatestTimestamp(state,left)||String(left).localeCompare(String(right)));
}

function taskNames(state,contracts,directions,liveTasks){
  if(Array.isArray(liveTasks))return orderTasksByLatest(state,liveTasks);
  const names=new Set([...Object.keys(state.task_chunks||{}),...Object.keys(state.delivery_plans||{}),...Object.values(state.qa_requests||{}).map(item=>item.task),...Object.keys(contracts||{}),...Object.keys(directions||{})]);
  names.delete('AWAITING_OWNER_DIRECTION');
  names.delete('GLOBAL_MONITOR');
  names.delete('REVIEW_QUEUE');
  return orderTasksByLatest(state,[...names]);
}

// The Reviewer's early look at a filed proposal (spec 2026-10-23_contract-first-checks): the Go ahead is never held; the card says what the
// reviewer is doing, shows its questions ONCE, and every decision names the version and card state the owner was shown.
// Examples first (task 2026-11-24_tdd-examples-first): a requirement recorded with examples has a real test only when one of its checks is
// marked checked AND says what it runs and which example it asserts (a document or source-wide requirement: its reading check). The same rule
// as contract_check.criterion_label; an older record without examples keeps the older rule.
function readingKind(item){return item&&(item.kind==='document'||item.kind==='source');}
function requirementCounted(item){const checks=item.stale?[]:(item.checks||[]);return readingKind(item)?checks.length>0:checks.some(check=>check.coverage==='checked'&&check.runs&&check.example);}
function requirementLabel(item){
  const checks=item.checks||[];
  if(item.stale||!checks.length)return'not checked in advance';
  if((item.examples||[]).length)return requirementCounted(item)?'checked':'partly checked';
  return checks.every(check=>check.coverage==='checked')?'checked':'partly checked';
}
function proposalLabels(cc){
  return(Array.isArray(cc?.criteria)?cc.criteria:[]).map(item=>{const checks=item.checks||[];return{n:item.n,criterion:item.text,plain:item.plain||'',kind:item.kind||'',examples:item.examples||[],walks:checks.map(check=>check.walk).filter(Boolean),reason:item.why_not_checked||'',coverage:item.stale?'gap: no test covers this yet':(item.coverage_line||'not mapped'),label:requirementLabel(item)};});
}
// A non-functional requirement (speed, phone layout, accessibility...) is labelled plainly wherever the list is drawn.
function qualityTag(item){return item&&item.kind==='non-functional'?'<strong data-quality-requirement>Quality requirement:</strong> ':item&&item.kind==='document'?'<strong data-document-requirement>Document:</strong> ':item&&item.kind==='source'?'<strong data-source-requirement>Across the code:</strong> ':'';}
// The requirement's examples, under its plain line: what goes in or what the user does, and the exact result (agreed before the build).
function examplesHtml(item){
  const list=Array.isArray(item&&item.examples)?item.examples:[];
  // not a nested list: the rows of "What will be tested" stay one per requirement
  return list.length?`<div class="requirement-examples" data-examples>${list.map(text=>`<small data-example style="display:block">Example: ${esc(text)}</small>`).join('')}</div>`:'';
}
// The walks of a requirement (task 2026-11-24_tdd-walks): the steps NMHP itself takes on the app's screens, agreed before the build.
function walksHtml(item){
  const list=Array.isArray(item&&item.walks)?item.walks:[];
  return list.map(text=>`<small data-walk style="display:block">NMHP will try it: ${esc(text)}</small>`).join('');
}
// What each walk did on the finished version, with the screenshot of its last step.
function walkResultsHtml(name,cc){
  const rows=Object.entries((cc&&cc.walks)||{});
  if(!rows.length)return'';
  return `<div class="delivery-brief" data-walk-results><strong>Tried on the finished app, in the browser:</strong><ul>${rows.map(([n,item])=>`<li>${esc(item.walk||('Walk '+n))} — <strong>${item.status==='passed'?'passed':item.status==='failed'?'failed':'could not be tried'}</strong>${item.status!=='passed'&&item.reason?` <small>(${esc(item.reason)})</small>`:''}${item.picture?` <a target="_blank" rel="noopener" data-walk-picture href="${esc(apiPath(`/api/tasks/${encodeURIComponent(name)}/walks/${encodeURIComponent(n)}`))}">See the last screen</a>`:''}</li>`).join('')}</ul></div>`;
}
// What the reviewer found in the owner's own direction and files, the honest count of real tests, and what his result will be checked for.
// `cc` is a proposal's early look (lists and criteria) or a confirmed contract's block (the board's own lines).
function examplesFirstHtml(cc){
  if(!cc)return'';
  const asks=Array.isArray(cc.owner_asks)?cc.owner_asks:[],unread=Array.isArray(cc.not_read)?cc.not_read:[],result=Array.isArray(cc.result_must_contain)?cc.result_must_contain:[];
  const missing=asks.filter(item=>!(item.requirements||[]).length).map(item=>item.ask);
  const asksHtml=!asks.length?'':missing.length?`<div class="next owner-asks" data-owner-asks="missing"><strong>In your direction, not in the requirements:</strong><ul>${missing.map(text=>`<li>${esc(text)}</li>`).join('')}</ul><p>The builder has been told. You can go ahead as it is, or press Modify… to have them added.</p></div>`
    :unread.length?`<p class="owner-asks" data-owner-asks="unread">The reviewer could not read: ${unread.map(esc).join('; ')}. What it could read is in the requirements.</p>`
    :`<p class="owner-asks" data-owner-asks="found">The reviewer found everything you asked for in the requirements (${asks.length} points).</p>`;
  let count=cc.real_tests||'';
  if(!count&&Array.isArray(cc.criteria)){
    const rows=cc.criteria.filter(item=>(item.examples||[]).length&&!readingKind(item));
    if(rows.length)count=`${rows.filter(item=>requirementCounted(item)||(item.also_by||0)>0).length} of ${rows.length} requirements have a real test before the build; the others are tested for real at the final review.`;
  }
  const countHtml=count?`<p class="real-tests" data-real-tests>${esc(count)}</p>`:'';
  const resultHtml=result.length?`<div class="delivery-brief" data-result-list><strong>Your scenario’s result will be checked for:</strong><ul>${result.map(text=>`<li>${esc(text)}</li>`).join('')}</ul></div>`:'';
  return asksHtml+countHtml+resultHtml;
}
function contractCheckLabels(cc){
  const list=Array.isArray(cc?.labels)?cc.labels:(Array.isArray(cc?.criteria)?cc.criteria.map(item=>({criterion:item.text,kind:item.kind||'',label:requirementLabel(item)})):[]);
  if(!list.length)return'';
  return `<ul class="checked-in-advance-list">${list.map(item=>`<li>${qualityTag(item)}${esc(item.criterion)} — <strong>${esc(item.label)}</strong></li>`).join('')}</ul>`;
}
// Plain words first (owner 2026-10-24): a stored requirements text that starts with "In plain words:" shows that block, the owner's recorded
// choices and the full text behind a toggle. Text stored before this rule gets a plain notice and the same toggle - never an error.
function splitPlainBlock(text){
  const lines=String(text||'').replace(/\r\n/g,'\n').trim().split('\n');
  if(!lines.length||lines[0].trim().toLowerCase()!=='in plain words:')return null;
  const block=[];let index=1;
  while(index<lines.length&&lines[index].trim()){block.push(lines[index].trim());index++;}
  if(block.length<1||block.length>3||!lines.slice(index).join('\n').trim())return null;
  return block;
}
// The second block (spec 2026-11-08_project-brief): "Already in the project:" follows the plain block and a blank line; text stored before it existed has none and shows nothing extra.
function splitFitBlock(text){
  const lines=String(text||'').replace(/\r\n/g,'\n').trim().split('\n');
  let index=1;
  while(index<lines.length&&lines[index].trim())index++;
  while(index<lines.length&&!lines[index].trim())index++;
  if(index>=lines.length||lines[index].trim().toLowerCase()!=='already in the project:')return null;
  const block=[];index++;
  while(index<lines.length&&lines[index].trim()){block.push(lines[index].trim());index++;}
  return block.length&&block.length<=3?block:null;
}
function plainRequirementsHtml(text,answers,kind,copyHtml){
  const block=splitPlainBlock(text);
  const given=Array.isArray(answers)?answers:[];
  const choices=given.length?`<div class="plain-choices" data-plain-choices><strong>Your choices</strong> (they replace anything above that says otherwise)<ul>${given.map(item=>`<li>${esc(item.text)} — ${esc(item.answer)}</li>`).join('')}</ul></div>`:'';
  const summary=block?`<div class="plain-summary" data-plain-summary="plain"><strong>In plain words</strong>${block.map(line=>`<p>${esc(line)}</p>`).join('')}</div>`
    :`<div class="plain-summary" data-plain-summary="legacy"><p>This agreement was written in developer language, before plain summaries existed. To get a plain summary, press <strong>Send clarification</strong> and ask Delivery for one.</p></div>`;
  const fit=block?splitFitBlock(text):null;
  const fitHtml=fit?`<div class="plain-summary" data-fit-summary="fit"><strong>Already in the project</strong>${fit.map(line=>`<p>${esc(line)}</p>`).join('')}</div>`:'';
  return `${summary}${fitHtml}${choices}<div class="full-requirements-head" style="display:flex;gap:10px;align-items:flex-start"><details class="full-requirements" data-keep="full-requirements-${esc(kind)}" style="flex:1"><summary>${block?'Full requirements':'Full requirements (developer language)'}</summary><div class="requirements-body">${requirementsHtml(text||'')}</div></details>${copyHtml||''}</div>`;
}
function testedListHtml(labels,results,title,compare,finalProof){
  const list=Array.isArray(labels)?labels:[];
  if(!list.length)return'';
  const proof={fails_before:'fails before the work (good)',passes_on_nothing:'passes on nothing: did not distinguish, so it proves nothing yet',could_not_compare:'could not compare with the project before the work (no failure of the work)'};
  const said=(value,mark)=>{const before=proof[mark]?` · ${proof[mark]}`:'';if(mark==='passes_on_nothing')return before;return(value==='passed'?' · passed when the board ran it':value==='failed'?' · failed when the board ran it':value==='did_not_run'?' · the board could not run this check (no failure of the work)':'')+before;};
  return `<div class="checked-in-advance" data-checked-in-advance><div class="requirements-title">${esc(title||'What will be tested')}</div><p>Written by the reviewer before coding; the board runs them on the finished work.</p><ul class="checked-in-advance-list">${list.map(item=>`<li>${qualityTag(item)}${esc(item.plain||'A check the developer wrote; open Details to read it.')} — <strong>${esc(item.label)}</strong>${esc(item.label==='not checked in advance'?'':said((results||{})[String(item.n)],(compare||{})[String(item.n)]))}${item.note?` <small>(skipped: ${esc(item.note)})</small>`:''}${item.reason&&item.label==='not checked in advance'?` <small data-no-test-reason>(no test: ${esc(item.reason)})</small>`:''} · <span data-coverage>${esc(item.coverage||'not mapped')}</span>${(finalProof||{})[String(item.n)]?` · <strong data-final-proof>${esc((finalProof||{})[String(item.n)])}</strong>`:''}${examplesHtml(item)}${walksHtml(item)}</li>`).join('')}</ul><details class="tested-details" data-keep="tested-details"><summary>Details</summary><ul>${list.map(item=>`<li>${qualityTag(item)}${esc(item.criterion)}</li>`).join('')}</ul></details><small>For your information only; there is nothing for you to do. “Not checked in advance” means the reviewer could not turn that requirement into a test before the work started, or a test the board could not run was set aside with a recorded reason.</small></div>`;
}
function deviationLinesHtml(cc){
  const items=Array.isArray(cc?.deviations)?cc.deviations:[];
  if(!items.length)return'';
  const answer=item=>item.status==='replaced'?'changed the check':item.status==='kept'?`kept it: ${item.answer_reason||''}`:'has not answered yet';
  return `<ul class="check-deviations" data-check-deviations>${items.map(item=>`<li>${esc(`The builder said check ${item.check} did not match reality: ${item.why}. The reviewer ${answer(item)}.`)}</li>`).join('')}</ul>`;
}
function checkedInAdvanceHtml(confirmation,name){
  const cc=confirmation?.contract_check;
  if(!cc)return'';
  const list=testedListHtml(cc.labels,cc.results,'',cc.compare,cc.final_proof)+(cc.late_inventory?`<p class="notice" data-late-inventory>The examples were written by the reviewer at the final review; you did not approve them before the build.</p>`:'');
  const reason=cc.reason?` (${esc(cc.reason)})`:'';
  const lane=cc.lane==='small'?`<p class="lane-line" data-lane="small">Small change: tests are not written in advance. The independent reviewer still reviews the finished work.</p>`:cc.lane_sent_back?`<p class="lane-line" data-lane="full">The reviewer sent this back to the full process: ${esc(cc.lane_sent_back.reason||'')}</p>`:'';
  return lane+(list||`<div class="checked-in-advance" data-checked-in-advance><div class="requirements-title">What will be tested</div><p>Not checked in advance${reason}. The finished work is judged only after it is built, as before.</p></div>`)+(name?walkResultsHtml(name,cc):'')+examplesFirstHtml(cc)+deviationLinesHtml(cc);
}
// Gaps above the Go ahead (owner 2026-10-26): when a requirement has a coverage gap or a test that proved nothing, say so plainly right above the
// buttons. The Go ahead is never held and nothing is asked; nothing is shown when everything is covered.
function gapSummaryHtml(labels,compare){
  const rows=[];
  (Array.isArray(labels)?labels:[]).forEach(item=>{
    const coverage=String(item.coverage||'');
    const idle=(compare||{})[String(item.n)]==='passes_on_nothing';
    const tail=coverage.replace(/^(gap|not mapped):?\s*/,'');
    const reason=coverage.startsWith('gap')?(tail||'no test covers this yet'):coverage.startsWith('not mapped')?(tail||'no test is linked to this yet'):idle?'its test passes on nothing, so it proves nothing yet':'';
    if(!reason)return;
    rows.push(`<li>${esc(item.n)}. ${esc(item.plain||item.criterion||'This requirement')}: ${esc(reason)}</li>`);
  });
  if(!rows.length)return'';
  return `<div class="next gap-summary" data-gap-summary><strong>Before you go ahead: ${rows.length===1?'1 requirement is':rows.length+' requirements are'} not fully tested yet</strong><ul>${rows.join('')}</ul><p>The reviewer has been asked to add them; you can go ahead now or wait.</p></div>`;
}
function proposalQuestionsHtml(name,proposal,gaps){
  const cc=proposal.contract_check||{};
  const questions=Array.isArray(cc.questions)?cc.questions:[];
  const recommended=questions.map(q=>`${esc(q.text)} → ${esc(q.options[q.recommended])}`).join('; ');
  const cards=questions.map(q=>{
    const order=[q.recommended,...q.options.map((_,index)=>index).filter(index=>index!==q.recommended)];
    const radios=order.map((index,position)=>`<label class="cq-option"><input type="radio" data-keep="cq-${esc(name)}-${q.n}-${index}" name="cq-${esc(name)}-${q.n}" value="${index}"${position===0?' checked':''}> ${esc(q.options[index])}${index===q.recommended?' <small>(recommended)</small>':''}</label>`).join('');
    return `<fieldset class="cq" data-cq="${q.n}"><legend>${q.n}. ${esc(q.text)}</legend>${radios}<label class="cq-option"><input type="radio" data-keep="cq-${esc(name)}-${q.n}-other" name="cq-${esc(name)}-${q.n}" value="other"> Other: <input type="text" data-keep="cq-${esc(name)}-${q.n}-text" data-cq-other aria-label="Your own answer to question ${q.n}"></label></fieldset>`;
  }).join('');
  return `<div class="contract-questions" data-contract-questions="${esc(name)}"><div class="requirements-title">The reviewer needs a few choices from you</div><p>It cannot write a test for these without guessing. The recommended answer is already chosen; change it only if you want something different. You will not be asked again.</p>${cards}<p><small>The recommended answers: ${recommended}</small></p>${gaps||''}<div class="actions"><button type="button" data-cq-answer="${esc(name)}">Answer the questions</button><button type="button" class="secondary" data-req-go="${esc(name)}">Go ahead using the recommended answers</button></div></div>`;
}
// D-014: the owner's checkbox decides the process; the card says which one this task runs as, and (full process) how many criteria have no test yet.
function runningAsHtml(proposal){
  const kind=proposal.task_kind||(proposal.document_only?'spec':'development');const words={development:'full process (tests first, independent review, end-to-end)',analysis:'code analysis (reads the code, reports issues and refactoring ideas, changes no code; the reviewer checks every finding)',spec:'document only (plain-words contract, text review)'};
  return `<p class="running-as" data-running-as="${kind==='spec'?'document':kind==='analysis'?'analysis':'full'}"><strong>Running as:</strong> ${words[kind]||words.development}</p>`;
}
function noTestCountHtml(proposal){
  const list=proposalLabels(proposal.contract_check||{});
  const missing=list.filter(item=>item.label==='not checked in advance').length;
  if(proposal.document_only||(proposal.task_kind&&proposal.task_kind!=='development')||!list.length||!missing)return'';
  return `<p class="no-test-count" data-no-test-count>${missing} of ${list.length} criteria have no test yet.</p>`;
}
// task build-skill-library: the library's own plain name + one-line owner description for
// the card's "Other skills in the library" fold, in the fixed order of SKILL_LIBRARY_SPEC.md
// section 4 — mirrors harness/skill_library.py's SKILLS tuple (12 fixed entries, rarely changed).
const SKILL_LIBRARY_CATALOGUE=[
  ['requirements-architecture','Requirements and architecture','Turns the idea into clear requirements and a design sized to the job.'],
  ['ux-ui-design','Screen and experience design','Decides what the user sees and does, in every state of every screen.'],
  ['frontend','Screens (front end)','Builds screens that work on phone and desktop, with real data.'],
  ['backend','Server (back end)','Builds the server side: rules, checks on input, clear errors.'],
  ['data-databases','Data and databases','Stores data safely and changes it without losing any.'],
  ['integrations','Outside services','Connects to other services so that slowness or failure does no harm.'],
  ['payments','Payments and subscriptions','Takes money safely: no double charge, access follows payment.'],
  ['security','Security and sign-in','Sign-in, permissions, private data, and trying to break them.'],
  ['qa-testing','QA and testing','Proves it works and looks for where it does not.'],
  ['cloud-devops','Cloud and deployment','Gets the app deployed, watched, backed up and able to roll back.'],
  ['code-review-maintenance','Code review and upkeep','Reviews changes and keeps existing code healthy.'],
  ['support-troubleshooting','Troubleshooting','Finds the true cause of a reported problem and resolves it.'],
];
function skillsBlockHtml(proposal,name){
  // spec SKILL_LIBRARY_SPEC.md section 2a: placed after requirements/"What will be tested",
  // before the "Small change" tick and the buttons.
  // switch-vendor-legacy-v2 repair: the switch off or a Gemini builder (frozen on the
  // proposal at the moment it was filed, in skills_unavailable) means no block at all -
  // never "0 of 12 chosen" with every guide foldable, which still invited a tick.
  if(proposal.skills_unavailable)return'';
  const proposed=proposal.skills_proposed||[];
  const dropped=proposal.skills_dropped||[];
  const broken=proposal.skills_broken||[];
  const brokenNames=new Set(broken);
  const proposedSlugs=new Set(proposed.map(item=>item.slug));
  // Final review (B2): the fold used to come from a fixed 12-entry client-side list, so a
  // guide added to the library after this file was written never appeared. The real, current
  // catalogue is frozen on the proposal itself (skills_catalogue, set when it was filed);
  // SKILL_LIBRARY_CATALOGUE is kept only as the fallback for a proposal filed before this fix.
  const catalogue=(proposal.skills_catalogue&&proposal.skills_catalogue.length?proposal.skills_catalogue.map(item=>[item.slug,item.plain_name,item.owner_description]):SKILL_LIBRARY_CATALOGUE);
  const rest=catalogue.filter(([slug,plainName])=>!proposedSlugs.has(slug)&&!brokenNames.has(plainName));
  const count=proposed.length;
  const total=proposed.length+rest.length;
  // The owner's ticks and the fold survive a redraw of the same proposal (data-keep, read by keepOwnerState): the early review
  // finishing rewrites this card, and without a key the ticks went back to the builder's proposal and Go ahead froze that list
  // (final review B1). The key carries the task and the proposal version, so a new proposal starts again from its own list.
  const keepKey=slug=>`skill-${name}-${proposal.version||1}-${slug}`;
  const proposedRows=proposed.map(item=>`<li class="skill-row"><label><input type="checkbox" checked data-keep="${esc(keepKey(item.slug))}" data-skill-tick="${esc(item.slug)}"> ${esc(item.plain_name)}</label><div class="skill-why">Why: ${esc(item.reason||'')}</div></li>`).join('');
  const restRows=rest.map(([slug,plainName,description])=>`<li class="skill-row"><label><input type="checkbox" data-keep="${esc(keepKey(slug))}" data-skill-tick="${esc(slug)}"> ${esc(plainName)}</label><div class="skill-why">${esc(description)}</div></li>`).join('');
  const emptyLine=count===0?'<p>The builder proposed no skill for this task.</p>':'';
  const droppedLines=dropped.map(name=>`<p class="skill-dropped">Not in the library, left out: ${esc(name)}</p>`).join('');
  const brokenLines=broken.map(name=>`<p class="skill-broken">Left out because its file is damaged: ${esc(name)}</p>`).join('');
  return `<div class="skills-block" data-skills-block data-skill-total="${total}"><div class="requirements-title">Skills for this task <span class="skills-count">${count} of ${total} chosen</span></div><p>Skills are written expert guides the agents follow for this task. Tick the ones you want used. The agents are given exactly these.</p><ul class="skill-list">${proposedRows}</ul>${emptyLine}${droppedLines}${brokenLines}<details class="skill-fold" data-keep="${esc(`skillfold-${name}-${proposal.version||1}`)}"><summary>Other skills in the library (${rest.length})</summary><ul class="skill-list">${restRows}</ul></details></div>`;
}
// owner 2026-11-21: "the UX is part of the contract and I will have a button to see the different UX screens"
function screensButtonHtml(task,screens,source){
  const list=(screens&&Array.isArray(screens.manifest))?screens.manifest:[];
  if(list.length)return `<div class="actions screens-actions"><button type="button" class="secondary" data-screens-task="${esc(task)}" data-screens-source="${esc(source)}">See the screens (${list.length})</button></div>`;
  if(screens&&screens.no_screens)return `<p class="screens-none" data-screens-none><strong>No screens:</strong> ${esc(screens.no_screens)}</p>`;
  return '';
}

// task 2026-11-23_real-scenario-run: the owner's whole scenario and its files, which NMHP runs through the app for real before review
function realScenarioHtml(proposal){
  const real=proposal.real_scenario||{};
  if(!real.scenario)return '';
  return `<div class="delivery-brief" data-real-scenario><strong>Your real test, from start to finish</strong><p>${esc(real.scenario)}</p>${(real.files||[]).length?`<p>Files it uses: ${(real.files||[]).map(esc).join(', ')}</p>`:''}<small>Before each review and before release, NoMoreHappyPath runs this through your app with its real AI tools, on the Settings model for testing apps.</small></div>`;
}
// Phone apps, step 1 (owner 2026-11-25): the contract's "what was checked" line for a task that answered
// Yes - iPhone, read straight from the passed contract-stage setup check (never recomputed here).
function mobileSetupHtml(state,name){
  if(!((state.task_mobile||{})[name]||{}).iphone)return'';
  const run=(((state.environment_checks||{})[name]||{}).runs||{}).contract;
  const item=run&&run.status==='passed'?(run.items||[]).find(entry=>entry.kind==='mobile'):null;
  if(!item||!item.ok)return'';
  return `<div class="delivery-brief" data-mobile-setup><strong>What was checked</strong><p>iPhone: ${esc(item.detail)}.</p></div>`;
}
function proposalCardHtml(name,proposal){
  const cc=proposal.contract_check||{};
  const status=cc.status||'';
  const reading=status==='reading',rechecking=status==='rechecking',questions=status==='questions';
  const gaps=gapSummaryHtml(proposalLabels(cc),cc.compare);
  const note=rechecking?`<div class="next contract-check-note" data-contract-check="rechecking"><strong>The reviewer is reviewing the contract based on your answers.</strong> It is updating the tests for the requirements your answers changed. Do you want to go ahead without waiting, or wait?</div>${testedListHtml(proposalLabels(cc))}`
    :reading?`<div class="next contract-check-note" data-contract-check="reading"><strong>The reviewer is reviewing the contract.</strong> It is checking how each requirement can be tested before any work starts. Do you want to go ahead without waiting, or wait?</div>`
    :questions?proposalQuestionsHtml(name,proposal,gaps)+testedListHtml(proposalLabels(cc))
    :status==='ready'?`<div class="next contract-check-note" data-contract-check="ready"><strong>${(cc.answers||[]).length?'Your answers are recorded under “Decided before coding”, and the reviewer has updated the tests.':'The reviewer read this first and wrote tests for it.'}</strong>${cc.reason?` ${esc(cc.reason)}.`:''}</div>${testedListHtml(proposalLabels(cc))}`
    :proposal.small_change&&status==='not_checked'?`<div class="next contract-check-note" data-contract-check="small_change"><strong>Small change: tests are not written in advance.</strong> ${proposal.small_change_by==='owner'?'You chose this.':'Delivery proposed this; your Go ahead confirms it, or press Modify… to ask for the full process.'} The finished work is still reviewed by the independent reviewer and the board still runs the project's own checks.</div>`
    :proposal.task_kind==='analysis'&&status==='not_checked'?`<div class="next contract-check-note" data-contract-check="analysis"><strong>Nothing is tested in advance.</strong> After you press Go ahead, the builder and the reviewer each read all the code and make their own list of issues; nobody has to wait for anything.</div>`
    :status==='not_checked'?`<div class="next contract-check-note" data-contract-check="not_checked"><strong>Not checked in advance.</strong> ${esc(cc.reason||'The reviewer did not look at this first.')} The work will be judged after it is built, as before.</div>`
    :'';
  const canSmall=!proposal.small_change&&proposal.task_kind!=='analysis'&&(reading||status==='not_checked');
  const smallBox=canSmall?`<label class="small-change-choice" data-small-change-choice><input type="checkbox" data-small-change> Small change: skip the question round and the advance test checks</label>`:'';
  const goLabel=(reading||rechecking)?'Go ahead without waiting':'Go ahead — this is the contract';
  const buttons=questions?`<div class="actions" style="margin-top:10px"><button type="button" class="secondary" data-req-modify="${esc(name)}">Modify…</button></div>`
    :`<div class="actions" style="margin-top:10px"><button type="button" data-req-go="${esc(name)}">${goLabel}</button>${(reading||rechecking)?(waitingForReview.has(name+':'+(proposal.version||1))?`<button type="button" class="secondary" disabled>Waiting for the review…</button>`:`<button type="button" class="secondary" data-req-wait="${esc(name)}">Wait for the review, then start</button>`):''}<button type="button" class="secondary" data-req-modify="${esc(name)}">Modify…</button></div>${(reading||rechecking)&&waitingForReview.has(name+':'+(proposal.version||1))?`<p class="notice" role="status" data-waiting-note>You chose to wait. The reviewer is checking how each requirement can be tested. When it is done the work starts by itself, so keep this page open. If the reviewer has questions for you, it asks them first and nothing starts. You can still go ahead without waiting.</p>`:''}`;
  return `<div class="requirements-confirmation requirements-proposal" id="req-decision-${esc(name)}" data-version="${esc(proposal.version||1)}" data-token="${esc(cc.token||'')}"><div class="requirements-title">Final agreed requirements — your decision</div>${plainRequirementsHtml(proposal.text,proposal.contract_check?.answers,'proposal',copyButtonHtml('proposal',name,proposal.text))}<small>Proposed ${esc(proposal.proposed_at||'')} · version ${esc(proposal.version||1)}. Nothing is built until you decide.</small>${runningAsHtml(proposal)}${note}${noTestCountHtml(proposal)}${['ready','questions','rechecking','answered'].includes(status)?examplesFirstHtml(cc):''}${questions?'':gaps}${realScenarioHtml(proposal)}${screensButtonHtml(name,proposal.screens,'proposal')}${skillsBlockHtml(proposal,name)}${smallBox}${buttons}<p class="notice" id="req-decision-note-${esc(name)}" role="status" aria-live="polite"></p></div>`;
}

// A task card is split into two independently-refreshed regions so the window
// stops jumping.  The STATIC region (title, the full user directive, the final
// agreed requirements, owner clarifications) is the settled agreement: it is
// written once and only rewritten on the rare occasions it genuinely changes, so
// a long directive you are reading is never rebuilt underneath you.  The DYNAMIC
// region — the "Live delivery status" sub-window — carries the frequently-moving
// values (progress, plain-language update, next step, release response) and is
// the only part that refreshes on the two-second tick.  Each region is guarded by
// its own content signature (see tasks()), so an unchanged region is never
// touched at all.
function _taskCardParts(state,name,facts,gate,brief,directive,confirmation,clarifications,inScopeFindings){
  const blockers=(Array.isArray(inScopeFindings)?inScopeFindings:[]).filter(finding=>finding.task===name&&finding.status==='in_scope');
  const scopeNotice=blockers.length?`<div class="next" style="border-left-color:var(--red);background:var(--red-soft);color:#7a271a"><strong>Required before this task can finish:</strong> ${esc(blockers.map(finding=>finding.title).join('; '))}. Delivery is fixing and re-testing this as part of the current task.</div>`:'';
  const routed=(Array.isArray(inScopeFindings)?inScopeFindings:[]).filter(finding=>finding.task===name&&finding.status==='routed_around');
  const waived=(Array.isArray(facts.contract?.deliverables)?facts.contract.deliverables:[]).filter(item=>item&&item.owner_waiver&&item.owner_waiver.owner_words);
  const waivedNotice=waived.length?`<div class="next owner-waived" data-owner-waived="${esc(name)}"><strong>Waived by you:</strong> ${waived.map(item=>`${item.owner_waiver.part?`the part “${esc(item.owner_waiver.part)}” of `:''}${esc(item.owner_waiver.part?item.name:item.name)} — “${esc(item.owner_waiver.owner_words)}” (${esc(String(item.owner_waiver.owner_message_at||item.owner_waiver.recorded_at||'').slice(0,10))})`).join('; ')}. ${waived.some(item=>!item.owner_waiver.part)?'Not required any more; the review judges the remaining deliverables.':'The rest of that deliverable is still required.'}</div>`:'';
  const routedNotice=routed.length?`<div class="next routed-around" data-routed-around="${esc(name)}"><strong>Set aside by the CTO as not material to your objective:</strong> ${routed.map(finding=>`${esc(finding.title)} — ${esc(finding.routed_around_reason||'no reason recorded')}`).join('; ')}. Delivery is not held on this.</div>`:'';
  const structureLabel=facts.mode==='application'?'Full application with product subtasks':facts.mode==='chunked'?'One task split into logical chunks':'One cohesive task with no artificial chunks';
  const structureChanges=Array.isArray(facts.plan.structure_changes)?facts.plan.structure_changes.slice(-3):[];
  const changeHistory=structureChanges.map(change=>{const removed=change.kind==='delivery work removed',retired=change.kind==='product subtask superseded';return`<div class="scope-change"><strong>${removed?'Work removed':retired?'Work retired':'Work added after planning'}</strong><p>${esc(change.reason||'Reason unavailable.')}</p><small>${esc(change.at||'Time unavailable')} · ${esc(((removed?change.removed:retired?change.superseded:change.added)||[]).join(', '))}${retired&&change.replaced_by?.length?` · replaced by ${esc(change.replaced_by.join(', '))}`:''}${removed&&change.merged_into?` · merged into ${esc(change.merged_into)}`:''}</small></div>`;}).join('');
  const technicalStructure=`<p>${esc(structureLabel)}${facts.plan.rationale?` — ${esc(facts.plan.rationale)}`:''}</p>`;
  const structureBody=`${facts.mode==='application'?`<strong>Product subtasks</strong>${(facts.allSubtasks||facts.subtasks).map(item=>item.status==='superseded'?`<p class="subtask-retired">– <s>${esc(item.title)}</s> · retired: ${esc(item.superseded?.reason||'no longer needed')}</p>`:`<p>${item.status==='passed'?'✓':'○'} ${esc(item.title)}${item.dependencies?.length?` · after ${esc(item.dependencies.join(', '))}`:''}</p>`).join('')}`:''}${facts.mode==='chunked'?(()=>{const declared=new Set((facts.allChunks||[]).map(entry=>entry[0])),targets=[...new Set((facts.allChunks||[]).filter(entry=>entry[1].status==='retired'&&entry[1].retired?.merged_into).map(entry=>entry[1].retired.merged_into))].filter(target=>!declared.has(target));return(facts.allChunks||[]).filter(entry=>entry[1].status==='retired').map(entry=>`<p class="subtask-retired">– <s>${esc(entry[0])}</s> · ${entry[1].retired?.merged_into?`Merged into ${esc(entry[1].retired.merged_into)}`:`Removed by Delivery: ${esc(entry[1].retired?.reason||'no longer needed')}`}</p>`).join('')+(targets.length?`<p class="subtask-retired">Merge not finished: Delivery still has to declare ${targets.map(esc).join(', ')} with declare-chunks --reason.</p>`:'');})():''}${changeHistory}`;
  const structurePlan=structureBody?`<div class="delivery-brief">${structureBody}</div>`:'';
  const proposal=(state.requirement_proposals||{})[name]||{};
  const proposalBlock=!confirmation.text&&proposal.status==='awaiting_owner'?proposalCardHtml(name,proposal)
    :!confirmation.text&&proposal.status==='modify_requested'?`<div class="next requirements-pending"><strong>Requirements change requested.</strong> Your change request was sent to Delivery${proposal.decided_at?` at ${esc(proposal.decided_at)}`:''}; the Go ahead buttons return when it files a revised proposal.</div>`
    :!confirmation.text&&proposal.status==='accepted'?`<div class="next requirements-pending"><strong>You accepted the requirements${proposal.decided_at?` at ${esc(proposal.decided_at)}`:''}.</strong> Delivery is recording the contract and starting work.${(proposal.contract_check?.answers||[]).length?` Your answers were added at the end of the requirements under “Decided before coding”${proposal.contract_check.used_recommended?' (the recommended answers were used)':''}.`:''}</div>`
    // owner 2026-11-25 (Phone apps, step 1): while NMHP checks the project's setup before showing the
    // contract, say so - with the phone-specific words for a task that answered Yes to the mobile question.
    :!confirmation.text&&proposal.status==='checking_setup'?`<div class="next contract-check-note" data-contract-check="checking_setup"><strong>${((state.task_mobile||{})[name]||{}).iphone?'Checking the phone setup: building a starter app for iPhone. A first build can take several minutes.':'NMHP is checking the project’s setup before showing you the contract.'}</strong></div>`
    :'';
  // task build-skill-library, requirement 9: the owner's frozen skill-library agreement,
  // once Go ahead has recorded one, next to the other confirmed facts of the task.
  const skillsAgreed=(state.task_skills_agreed||{})[name];
  const skillsUnavailable=(state.task_skills_unavailable||{})[name];
  // switch-vendor-legacy-v2: the switch off, or a Gemini builder, means the whole task ran
  // without a skills block at all - the owner sees the plain reason instead of "Skills agreed".
  const skillsAgreedLine=skillsUnavailable==='gemini'?'<p class="skills-agreed-line" data-skills-agreed>Skills: not available, the builder runs on Gemini</p>'
    :skillsUnavailable==='off'?'<p class="skills-agreed-line" data-skills-agreed>Skills: the skill library is off for this project</p>'
    :skillsAgreed?`<p class="skills-agreed-line" data-skills-agreed>Skills agreed: ${skillsAgreed.length?skillsAgreed.map(item=>esc(item.plain_name)).join(', '):'none'}</p>`:'';
  const skillsUsedLines=(state.task_skill_usage||{})[name]||[];
  const skillsUsedLine=skillsUsedLines.length?`<p class="skills-used-line" data-skills-used>Skills used: ${skillsUsedLines.map(esc).join(' ')}</p>`:'';
  const confirmationBlock=confirmation.text?`<div class="requirements-confirmation"><div class="requirements-title">Final agreed requirements</div>${plainRequirementsHtml(confirmation.text,confirmation.contract_check?.answers,'confirmed',copyButtonHtml('requirements',name,confirmation.text))}<small>Confirmed ${esc(confirmation.confirmed_at||'Time unavailable')} · version ${esc(confirmation.version||1)}. Status and remaining-work statements above describe this confirmation moment, not the live task.</small>${checkedInAdvanceHtml(confirmation,name)}${mobileSetupHtml(state,name)}${screensButtonHtml(name,confirmation.screens,'contract')}${skillsAgreedLine}${skillsUsedLine}</div>`:proposalBlock||`<div class="next requirements-pending"><strong>Final requirements confirmation:</strong> Delivery is clarifying the request and has not filed its requirements proposal yet. The Go ahead and Modify buttons appear here the moment it does; nothing is built before your recorded decision.</div>`;
  const clarificationBlock=clarifications.length?`<div class="owner-clarifications"><div class="requirements-title">Owner clarifications</div>${clarifications.slice(-3).map(item=>`<div class="clarification-item"><div>${directionHtml(item.text)}</div><small>${esc(item.created_at||'')} · ${Number(item.attachments?.length||0)} attachment(s)</small></div>`).join('')}</div>`:'';
  // TITLE-FIRST: the task-head (title + key + status badge) leads the card, then
  // the static directive/requirements, then the live progress region.
  const kindWords={development:'Write code',analysis:'Analyze code',spec:'Write specs'}[(state.task_kinds||{})[name]]||'Write code';
  const mobileChip=((state.task_mobile||{})[name]||{}).iphone?`<span class="mc-kind" data-task-mobile>Phone: iPhone</span>`:'';
  const head=`<div class="task-head"><div><h3>${esc(objectiveSummary(name))}</h3><span class="mc-kind" data-task-kind>${esc(kindWords)}</span>${mobileChip}</div>${badge(gate.status)}</div><details class="technical-details" data-keep="technical-details"><summary>Technical details</summary><div class="task-key">Task: ${esc(name)} · ${esc(facts.mode)}</div>${technicalStructure}</details>`;
  const staticRegion=`${head}<div class="directive"><div class="directive-title">Full user directive ${copyButtonHtml('directive',name,directive)}</div><div class="directive-body">${directive?directionHtml(directive):'<p>No user directive has been recorded for this task.</p>'}</div></div>${confirmationBlock}${clarificationBlock}${deliveredDocumentsHtml(name,'task')}`;
  const progress=taskProgress(state,name,facts,gate,confirmation),overallWidth=Math.round(100*progress.overall.completed/progress.overall.total),currentWidth=Math.round(100*progress.current.completed/progress.current.total);
  const accepted=progress.overall.completed===progress.overall.total;
  const dynamicRegion=`<div class="live-label">Live delivery status</div><p class="task-usage" data-task-usage="${esc(name)}">${esc(((state.task_usage||{})[name]||{}).line||'')}</p>${(((state.task_cost||{})[name]||{}).line)?`<p class="task-usage" data-task-cost="${esc(name)}">${esc(state.task_cost[name].line)}</p>`:''}${(((state.task_difficulty||{})[name]||{}).line)?`<p class="task-usage" data-task-difficulty="${esc(name)}">${esc(state.task_difficulty[name].line)}</p>`:''}${(((state.task_revert_proof||{})[name]||{}).line)?`<p class="task-usage" data-task-revert-proof="${esc(name)}">${esc(state.task_revert_proof[name].line)}</p>`:''}<div class="progress-heading"><strong>Whole task</strong><span>${progress.overall.completed} of ${progress.overall.total} required steps done</span></div><div class="progress" role="progressbar" aria-label="Whole task progress" aria-valuemin="0" aria-valuemax="${progress.overall.total}" aria-valuenow="${progress.overall.completed}"><i class="${accepted?'ready':''}" style="width:${overallWidth}%"></i></div><ol class="whole-task-steps">${progress.overall.steps.map(step=>`<li class="step-${step.state}"><span class="step-mark">${step.state==='done'?'Done':step.state==='now'?'Now':'To come'}</span> ${esc(step.label)}</li>`).join('')}</ol><div class="progress-heading"><strong>Current stage: ${esc(progress.current.label)}</strong><span>${progress.current.completed} of ${progress.current.total} checks complete</span></div><div class="progress" role="progressbar" aria-label="Current stage progress" aria-valuemin="0" aria-valuemax="${progress.current.total}" aria-valuenow="${progress.current.completed}"><i class="${esc(gate.progressTone)}" style="width:${currentWidth}%"></i></div><div class="meta"><span class="task-counts">${esc(facts.progressText)}</span><span>${facts.reviews.filter(item=>item.status==='passed').length} independent review passes recorded</span><span class="cto-chip">${esc(gate.ctoAction)}</span></div>${attemptsHtml(deliveryFailures(state,name),'p:'+name,'Attempts:')}<div class="delivery-brief"><strong>What Delivery will do</strong><p>${esc(brief.plan||'Delivery has not yet published its plain-language plan.')}</p><strong>Current update</strong><p>${esc(currentUpdateText(state,name,brief,progress.current.label)||'Waiting for the next plain-language Delivery update.')}</p></div>${structurePlan}${scopeNotice}${routedNotice}${waivedNotice}<div class="next"><strong>What happens next:</strong> ${esc(gate.next)}</div>${releaseResponseHtml(state,name)}${securityHtml(state,name)}${cancelTaskHtml(state,name)}`;
  return {static:staticRegion,dynamic:dynamicRegion};
}

// Owner 2026-10-12: one "Enhanced security" checkbox per task, Off by default,
// locked for good at Delivery's first review request. Pending-save and notice
// state live OUTSIDE the card DOM (the dynamic region is rebuilt on refresh)
// and are rendered into every replacement card.
const securityPending={},securityNotice={};
function securityHtml(state,name){
  const record=(state.task_security||{})[name]||{on:false,locked:false};
  const pending=Boolean(securityPending[name]);
  const note=securityNotice[name]||'';
  const stateText=record.on?'On':'Off';
  if(record.locked)return `<div class="security-choice" data-security-card="${esc(name)}"><strong>Enhanced security: ${stateText} (locked at review)</strong><small>Locked when Delivery made its first review request. For security work on a task that was reviewed without it, start a new task.</small></div>`;
  return `<div class="security-choice" data-security-card="${esc(name)}"><label><input type="checkbox" data-security-task="${esc(name)}"${record.on?' checked':''}${pending?' disabled':''}> Enhanced security for this task${pending?' — saving…':''}</label><small>Adds extra security checks: a list of ways the app could be attacked, tests that try them, and a record of what protects it. Choose before Delivery's first review request; it then locks.</small><p class="notice" id="security-note-${esc(name)}" role="status" aria-live="polite">${esc(note)}</p></div>`;
}

// Backlog #10: abandoning a task is its own action on the task, never a side
// effect of stopping an agent. Only unfinished work can be cancelled.
function cancelTaskHtml(state,name){
  const releaseStatus=(state.releases||{})[name]?.status;
  // a release the owner answered "Not accepted" is back in repair: unfinished work, so Cancel is offered (the server allows it too)
  const ownerRejected=(state.release_decisions||{})[name]?.decision==='not_accepted';
  if((['VISUAL_TEST_REQUIRED','ACCEPTED'].includes(releaseStatus)&&!ownerRejected)||(state.release_decisions||{})[name]?.decision==='accepted'||(state.accepted_tasks||[]).includes(name))return '';
  return `<div class="task-actions"><button type="button" class="stop cancel-task" onclick="confirmCancelTask(${esc(JSON.stringify(name))})">Cancel task</button><small>Abandon this task for good. Stopping an agent never does this.</small></div>`;
}

async function confirmCancelTask(task){
  const approved=window.confirm(`Cancel the task “${objectiveSummary(task)}” (${task})?\n\nThis abandons the task for good. Its board records will be removed (its work copy is kept for recovery), and any agent working on it will be stopped.\n\nTo only close an agent and keep the task, use Stop instead.`);
  if(!approved)return false;
  try{
    await call('/api/tasks/'+encodeURIComponent(task)+'/cancel',{});
    el('#notice').textContent=`Task cancelled — ${objectiveSummary(task)}. Its records were removed; its work copy is kept for recovery.`;
    await refresh();
    return true;
  }catch(error){el('#notice').textContent='Could not cancel the task: '+error.message;return false;}
}

// Batch 2 item C (2026-09-30): a review waiting on a signed-out reviewer stops
// all progress. Say so at the very top, with the one thing to do.
function renderSignInBanner(state){
  const section=el('#sign-in-banner');if(!section)return;
  const needed=state.reviewer_needed||{};
  if(!needed.sign_in){if(ownerHolds(section))return;section.hidden=true;section.innerHTML='';section.dataset.signature='';return;}
  section.hidden=false;
  const since=needed.sign_in_since?` A review has been waiting since ${esc(historyTimestamp(needed.sign_in_since))}.`:'';
  const html=`<h2>Reviewer needs sign-in: nothing will progress</h2><p>Open the Reviewer's terminal and ${needed.sign_in_how&&needed.sign_in_how!=='run /login'?esc(needed.sign_in_how):'run <strong>/login</strong>'}.${since} Work continues by itself once it is signed in.</p>`;
  const signature=stamp(html);
  if(section.dataset.signature===signature)return;
  if(ownerHolds(section))return;
  section.dataset.signature=signature;
  keepOwnerState(section,()=>{section.innerHTML=html;});
  domWrites+=1;
}

// Backlog #4 (2026-09-27): a requirements proposal waiting for the owner is
// named at the top of the board, with a button that brings its Go ahead /
// Modify block into view. Only tasks whose block is actually on the page.
function renderDecisionBanner(state){
  const section=el('#decision-banner');if(!section)return;
  const confirmations=state.requirement_confirmations||{};
  const waiting=Object.entries(state.requirement_proposals||{})
    .filter(([name,proposal])=>proposal?.status==='awaiting_owner'&&!(confirmations[name]||{}).text)
    .map(([name])=>name)
    .filter(name=>typeof document.getElementById!=='function'||document.getElementById(`req-decision-${name}`));
  if(!waiting.length){if(ownerHolds(section))return;section.hidden=true;section.innerHTML='';section.dataset.signature='';return;}
  section.hidden=false;
  const html=`<h2>Your decision needed</h2>${waiting.map(name=>`<p>Delivery has written the final requirements for <strong>${esc(objectiveSummary(name))}</strong>. Nothing is built until you press <strong>Go ahead</strong> or <strong>Modify…</strong>.</p><div class="actions"><button type="button" data-show-decision="${esc(name)}">Show me the requirements</button></div>`).join('')}`;
  // Rewrite only on a real change: every refresh re-announcing the live region
  // (and dropping keyboard focus on its button) is noise for the owner.
  const signature=stamp(html);
  if(section.dataset.signature===signature)return;
  if(ownerHolds(section))return;
  section.dataset.signature=signature;
  keepOwnerState(section,()=>{section.innerHTML=html;});
  domWrites+=1;
  section.querySelectorAll('[data-show-decision]').forEach(button=>button.onclick=()=>{
    const target=document.getElementById(`req-decision-${button.dataset.showDecision}`);
    if(target){target.scrollIntoView({behavior:'smooth',block:'center'});target.querySelector('[data-req-go]')?.focus({preventScroll:true});}
  });
}

function agentQuestionAnswerHtml(item){
  const id=esc(item.id);
  const options=(item.options||[]).map((option,index)=>`<button type="button" data-aq-choice="${index}" data-aq="${id}">${esc(option)}</button>`).join('');
  return `<div class="actions" data-aq-box="${id}">${options}</div><div class="actions"><input type="text" data-keep="aq-${id}" data-aq-text="${id}" placeholder="${(item.options||[]).length?'Or write your own answer':'Write your answer'}" aria-label="Your answer" style="min-width:260px;font:inherit"><button type="button" class="secondary" data-aq-send="${id}">Send answer</button></div><p class="notice" data-aq-note="${id}" role="status" aria-live="polite"></p>`;
}
// One loud banner for everything an agent needs the owner to answer (owner, live test 2026-10-23): each task or card once, with what is asked.
function renderAgentQuestions(state){
  const section=el('#agent-questions');if(!section)return;
  const found=document.getElementById?selector=>document.querySelector(selector):()=>true;
  const rows=[];
  for(const item of Object.values(state.owner_actions||{})){
    if(item.status!=='open'||!(item.default_action||item.kind==='decision'))continue;
    rows.push({who:'The CTO asks',text:`${item.title||'A question'}${item.clears_when?` (${item.clears_when})`:''}`,target:`[data-action-id="${CSS.escape(String(item.id))}"]`});
  }
  for(const item of Object.values(state.agent_questions||{})){
    if(item.status!=='open'||!(state.agents||{})[item.agent_id]?.active)continue;
    rows.push({who:`${item.role==='qa'?'The reviewer':item.role==='cto'?'The CTO':'Delivery'} asks`,text:item.question,question:item,target:'#agent-questions'});
  }
  const confirmations=state.requirement_confirmations||{};
  for(const [name,proposal] of Object.entries(state.requirement_proposals||{})){
    if(proposal?.status!=='awaiting_owner'||(confirmations[name]||{}).text)continue;
    const check=proposal.contract_check||{},count=(check.questions||[]).length;
    const target=`#req-decision-${CSS.escape(name)}`;
    if(check.status==='questions'&&count)rows.push({who:'The reviewer asks',text:`${count} question${count===1?'':'s'} about “${objectiveSummary(name)}”. Pick an answer for each; the recommended one is already chosen.`,target});
    else rows.push({who:'Delivery asks',text:`Your Go ahead on the requirements for “${objectiveSummary(name)}”.`,target});
  }
  const shown=rows.filter(row=>found(row.target));
  if(!shown.length){if(ownerHolds(section))return;section.hidden=true;section.innerHTML='';section.dataset.signature='';return;}
  section.hidden=false;
  const heading=shown.length===1?'1 question from your agents needs your answer':`${shown.length} questions from your agents need your answer`;
  const html=`<h2>${heading}</h2><p>Agents ask only here in Mission Control, never in their own windows.</p>${shown.map((row,index)=>`<div class="owner-action" data-agent-question="${index}"><strong>${esc(row.who)}</strong><p>${esc(row.text)}</p>${row.question?agentQuestionAnswerHtml(row.question):`<div class="actions"><button type="button" data-jump-question="${esc(row.target)}">Show me</button></div>`}</div>`).join('')}`;
  const signature=stamp(html);
  if(section.dataset.signature===signature)return;
  if(ownerHolds(section))return;
  section.dataset.signature=signature;
  keepOwnerState(section,()=>{section.innerHTML=html;});
  domWrites+=1;
  section.querySelectorAll('[data-jump-question]').forEach(button=>button.onclick=()=>{
    const node=document.querySelector(button.dataset.jumpQuestion);
    if(node)node.scrollIntoView({behavior:'smooth',block:'center'});
  });
}

// ---- Page stability (owner 2026-10-24): a box is rewritten only when its content changed and the owner is not holding it (a selection or
// typing inside it); drafts and the focused control survive any rewrite; nothing a refresh does scrolls the page.
let layoutEpoch=0,domWrites=0,renderWasPaused=false,layoutDirty=true;
const copyTexts=new Map();
function stamp(html){return _cardSignature(html)+':'+layoutEpoch;}
function ownerHolds(node){
  if(typeof window==='undefined'||typeof document==='undefined'||!node||typeof node.contains!=='function')return false;
  try{
    const selection=typeof window.getSelection==='function'?window.getSelection():null;
    if(selection&&!selection.isCollapsed&&selection.rangeCount&&(node.contains(selection.anchorNode)||node.contains(selection.focusNode)))return true;
    const active=document.activeElement;
    return Boolean(active&&active!==document.body&&node.contains(active)&&/^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName));
  }catch(error){return false;}
}
function focusPath(node,root){const path=[];let current=node;while(current&&current!==root){const parent=current.parentNode;if(!parent)return null;path.unshift(Array.prototype.indexOf.call(parent.children,current));current=parent;}return path;}
function keepOwnerState(node,write){
  if(typeof document==='undefined'||!node||typeof node.querySelectorAll!=='function'){write();return;}
  const saved=[...node.querySelectorAll('[data-keep]')].map(item=>[item.dataset.keep,item.tagName==='DETAILS'?item.open:item.type==='radio'||item.type==='checkbox'?item.checked:item.value]);
  const active=document.activeElement,inside=Boolean(active&&active!==document.body&&node.contains(active));
  const activeKey=inside&&active.dataset?active.dataset.keep||'':'',path=inside&&!activeKey?focusPath(active,node):null;
  write();
  for(const [key,value] of saved){
    const target=node.querySelector(`[data-keep="${CSS.escape(key)}"]`);
    if(!target)continue;
    if(target.tagName==='DETAILS')target.open=Boolean(value);else if(target.type==='radio'||target.type==='checkbox')target.checked=Boolean(value);else target.value=value;
  }
  for(const block of node.querySelectorAll('[data-skills-block]'))refreshSkillCount(block);   // the restored ticks decide the counter
  let again=null;
  if(activeKey)again=node.querySelector(`[data-keep="${CSS.escape(activeKey)}"]`);
  else if(path){again=node;for(const index of path){again=again&&again.children?again.children[index]:null;}}
  if(again&&again!==document.activeElement&&typeof again.focus==='function')again.focus({preventScroll:true});
}
function writeHtml(node,html){
  if(!node)return false;
  const tracked=Boolean(node.dataset)&&typeof node.contains==='function';
  const sig=tracked?stamp(html):'';
  if(tracked&&node.dataset.sig===sig)return false;
  if(tracked&&ownerHolds(node))return false;
  keepOwnerState(node,()=>{node.innerHTML=html;});
  if(tracked)node.dataset.sig=sig;
  domWrites+=1;
  return true;
}
// Copy: the raw stored text (not its formatted display), kept by what the button was rendered with so a card the owner is holding
// copies what that card shows. 'task' only names it.
function copyButtonHtml(kind,task,text){
  const raw=String(text||'');
  if(!raw)return'';
  const key=`${kind}|${task}|${_cardSignature(raw)}`;
  copyTexts.set(key,raw);
  if(copyTexts.size>200)copyTexts.delete(copyTexts.keys().next().value);
  return `<button type="button" class="secondary copy-text" data-copy-key="${esc(key)}" aria-label="Copy this text">Copy</button>`;
}
function writeText(node,text){if(node&&node.textContent!==String(text))node.textContent=text;}
// A list that rebuilds node by node (so its buttons keep their handlers) is built off to the side and swapped in only when it changed.
function commitList(target,fill){
  if(!target||typeof document==='undefined'||typeof Node==='undefined'||!(target instanceof Node)){fill(target);return;}   // a stand-in page (tests) is filled directly
  const stage=document.createElement('div');
  fill(stage);
  const sig=stamp(stage.innerHTML);
  if(target.dataset&&target.dataset.sig===sig)return;
  if(ownerHolds(target))return;
  keepOwnerState(target,()=>target.replaceChildren(...stage.childNodes));
  if(target.dataset)target.dataset.sig=sig;
  domWrites+=1;
}
function _cardSignature(html){let hash=5381;for(let i=0;i<html.length;i++){hash=((hash<<5)+hash+html.charCodeAt(i))|0;}return String(hash);}

function tasks(state,contracts,directions,liveTasks,inScopeFindings,requirements){
  const out=el('#tasks');
  const previousScrollTop=out.scrollTop;
  const existing=new Map((typeof out.querySelectorAll==='function'?[...out.querySelectorAll('.task')]:[]).map(node=>[node.dataset.task,node]));
  const names=taskNames(state,contracts,directions,liveTasks).filter(name=>!hiddenAccepted.has(name)||((state.release_decisions||{})[name]?.git_acceptance?.status==='failed')||['pending','running','failed','diverged'].includes((state.release_decisions||{})[name]?.upload?.status));
  if(!names.length){
    const waiting=Object.values(state.agents||{}).some(agent=>agent.active&&agent.task==='AWAITING_OWNER_DIRECTION');
    if(!ownerHolds(out)){
      out.replaceChildren();
      out.innerHTML=waiting?'<div class="empty"><strong>Delivery Agent is standing by.</strong><br>Use Give direction beside the waiting agent.</div>':'<div class="empty"><strong>No active delivery task.</strong><br>Completed work is preserved in Task history below.</div>';
      out.scrollTop=0;
    }
    return;
  }
  const seen=new Set();
  const anyHeld=ownerHolds(out);
  let position=0;
  for(const name of names){
    const facts=taskFacts(state,contracts,name);
    const gate=taskGate({...state,requirement_confirmations:requirements||state.requirement_confirmations||{}},name,facts.contract,facts.agent,facts.reviews,facts.total,facts.done);
    const brief=(state.task_briefs||{})[name]||{};
    const directive=(directions||{})[name]||'';
    const confirmation=(requirements||{})[name]||{};
    const clarifications=(state.owner_clarifications||{})[name]||[];
    const parts=_taskCardParts(state,name,facts,gate,brief,directive,confirmation,clarifications,inScopeFindings);
    const staticSig=stamp(parts.static);     // the pause epoch is part of it: a card re-renders once when the project pauses or resumes
    const dynamicSig=stamp(parts.dynamic);
    let node=existing.get(name);
    let staticNode,dynamicNode;
    if(!node){
      node=document.createElement('article');
      node.className='task';
      node.dataset.task=name;
      staticNode=document.createElement('div');
      staticNode.className='task-static';
      dynamicNode=document.createElement('div');
      dynamicNode.className='task-dynamic';
      if(typeof node.appendChild==='function'){node.appendChild(staticNode);node.appendChild(dynamicNode);}
    }else{
      staticNode=typeof node.querySelector==='function'?node.querySelector('.task-static'):null;
      dynamicNode=typeof node.querySelector==='function'?node.querySelector('.task-dynamic'):null;
    }
    // The settled agreement (title + directive + agreed requirements) is rewritten
    // ONLY when it actually changes — never on the two-second tick — so a long
    // directive you are reading is never rebuilt underneath you.  Its scroll
    // position is carried across the rare rewrite.
    const held=Boolean(node)&&ownerHolds(node);
    if(staticNode&&staticNode.dataset.sig!==staticSig&&!held){
      domWrites+=1;
      const priorDirectiveScroll=(typeof staticNode.querySelector==='function'?staticNode.querySelector('.directive-body')?.scrollTop:0)||0;
      keepOwnerState(staticNode,()=>{staticNode.innerHTML=parts.static;});   // drafts and the chosen option survive, deferred rewrites included
      staticNode.dataset.sig=staticSig;
      const directiveNode=typeof staticNode.querySelector==='function'?staticNode.querySelector('.directive-body'):null;
      if(directiveNode)directiveNode.scrollTop=priorDirectiveScroll;
    }
    // The Live delivery status sub-window is the only region that moves with the
    // refresh, and even it is rewritten only when its own content changed.
    if(dynamicNode&&dynamicNode.dataset.sig!==dynamicSig&&!held){
      domWrites+=1;
      keepAttempts(dynamicNode,()=>{keepOwnerState(dynamicNode,()=>{dynamicNode.innerHTML=parts.dynamic;});});
      dynamicNode.dataset.sig=dynamicSig;
    }
    // a card is moved only when its place changed, and nothing moves while the owner is holding text in the list
    if(typeof out.insertBefore==='function'&&out.children){
      if(out.children[position]!==node&&!anyHeld){out.insertBefore(node,out.children[position]||null);domWrites+=1;}
    }else out.append(node);
    position+=1;
    seen.add(name);
  }
  for(const[cardName,node]of existing){if(!seen.has(cardName)&&typeof node.remove==='function'&&!ownerHolds(node)){node.remove();domWrites+=1;}}
  // Keep the user's place unless the refreshed content became shorter.
  out.scrollTop=Math.min(previousScrollTop,Math.max(0,out.scrollHeight-out.clientHeight));
}

// Keep the Delivery list scrollable while using all of the viewport below its
// heading.  A fixed height cuts a card at an arbitrary point on different
// screens; measuring its actual position keeps the bottom edge predictable.
function fitTaskScroller(){
  const tasksNode=el('#tasks');
  if(!tasksNode||typeof window==='undefined'||typeof tasksNode.getBoundingClientRect!=='function')return;
  const previousScrollTop=tasksNode.scrollTop;
  const top=tasksNode.getBoundingClientRect().top;
  if(!Number.isFinite(top))return;
  tasksNode.style.height='auto';
  const rightPanel=el('.active-panel');
  const rightBottom=rightPanel?.getBoundingClientRect?.().bottom;
  const bottom=Math.min(window.innerHeight-28,Number.isFinite(rightBottom)?rightBottom:window.innerHeight-28);
  const available=Math.max(220,Math.floor(bottom-Math.max(0,top)-28));
  if(tasksNode.scrollHeight>available)tasksNode.style.height=`${available}px`;
  tasksNode.scrollTop=Math.min(previousScrollTop,Math.max(0,tasksNode.scrollHeight-tasksNode.clientHeight));
}

function historyTimestamp(value){
  const date=new Date(value);
  return Number.isNaN(date.getTime())?'Timestamp unavailable':date.toLocaleString([], {dateStyle:'medium',timeStyle:'short'});
}

function historyDateKey(value){
  const date=new Date(value);
  if(Number.isNaN(date.getTime()))return'undated';
  return [date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
}

function historyDateLabel(key){
  if(key==='undated')return'Date unavailable';
  const date=new Date(`${key}T12:00:00`);
  return date.toLocaleDateString([], {weekday:'long',month:'long',day:'numeric',year:'numeric'});
}

function historyMatch(item,query){
  const needle=String(query||'').trim().toLowerCase();
  if(!needle)return'';
  const ledgerLines=(Array.isArray(item.test_ledgers)&&item.test_ledgers.length?item.test_ledgers:[item.test_ledger]).flatMap(ledger=>['delivery','reviewer'].flatMap(role=>Array.isArray(ledger?.[role]?.scenarios)?ledger[role].scenarios:role==='delivery'&&Array.isArray(ledger?.scenarios)?ledger.scenarios:[])).map(scenario=>`${scenario.what_was_tested||scenario.scenario||''} ${scenario.label||''}`.trim());
  const lines=[`Task: ${item.task||''}`,`Result: ${historyResultLabel(item.result)}`,...String(item.owner_direction||'').split(/\r?\n/).map(line=>line.trim()).filter(Boolean),...String(item.requirements_confirmation?.text||'').split(/\r?\n/).map(line=>line.trim()).filter(Boolean),...ledgerLines];
  return lines.find(line=>line.toLowerCase().includes(needle))||'';
}

function highlightHistory(text,query){
  const value=String(text||''),needle=String(query||'').trim(),index=value.toLowerCase().indexOf(needle.toLowerCase());
  if(!needle||index<0)return esc(value);
  return esc(value.slice(0,index))+`<mark>${esc(value.slice(index,index+needle.length))}</mark>`+esc(value.slice(index+needle.length));
}

function requirementsHistoryHtml(item){
  const confirmation=item.requirements_confirmation||{};
  if(!confirmation.text)return'';
  return`<div class="history-requirements"><div class="history-requirements-title">Final agreed requirements</div><div class="history-requirements-body">${plainRequirementsHtml(confirmation.text,confirmation.contract_check?.answers,'history',copyButtonHtml('history-requirements',item.task||item.title||'',confirmation.text))}</div>${confirmation.contract_check?testedListHtml(confirmation.contract_check.labels,confirmation.contract_check.results,'',confirmation.contract_check.compare):''}<small>Confirmed ${esc(confirmation.confirmed_at||'Time unavailable')} · version ${esc(confirmation.version||1)}. Historical status wording describes that confirmation moment.</small></div>`;
}

function usageLineHtml(item){return (item.usage_line?`<p class="task-usage" data-task-usage-history>${esc(item.usage_line)}</p>`:'')+(item.cost_line?`<p class="task-usage" data-task-cost-history>${esc(item.cost_line)}</p>`:'')+(item.difficulty_line?`<p class="task-usage" data-task-difficulty-history>${esc(item.difficulty_line)}</p>`:'')+(item.upload_line?`<p class="task-usage" data-task-upload-history>${esc(item.upload_line)}</p>`:'')+(item.revert_proof_line?`<p class="task-usage" data-task-revert-proof-history>${esc(item.revert_proof_line)}</p>`:'');}

function reviewNotesHtml(item){
  // Information only (2026-10-25): what the checks judged minor and left as notes, and, if the harness stopped repairing a part, the plain outcome. Nothing here asks the owner to act.
  const notes=Array.isArray(item.review_notes)?item.review_notes:[];
  const outcome=String(item.review_outcome||'');
  const quality=Array.isArray(item.code_quality)?item.code_quality:[];
  return`<div class="history-review-notes" data-review-notes>${outcome?`<p class="review-outcome"><strong>${esc(outcome)}</strong></p>`:''}${notes.length?`<div><strong>Left as notes (judged minor; nothing for you to do):</strong><ul>${notes.map(note=>`<li>${esc(note)}</li>`).join('')}</ul></div>`:''}${quality.length?`<div data-code-quality><strong>Code quality</strong> (the reviewer's observations on how the code is built; for your information, nothing for you to do):<ul>${quality.map(note=>`<li>${esc(note)}</li>`).join('')}</ul></div>`:`<div data-code-quality><strong>Code quality</strong>: no code-quality check was recorded for this task.</div>`}</div>`;
}

function historyResultLabel(value){
  const key=String(value||'').toLowerCase();
  if(key.includes('owner accepted'))return'Accepted';
  if(key.includes('ready for your test'))return'Ready for your test';
  if(key.includes('failed')||key.includes('repair'))return'Needs repair';
  if(key.includes('passed'))return'Checks complete';
  if(key.includes('completed'))return'Completed';
  return'Recorded';
}

function checklistSectionHtml(section,role){
  const reviewer=role==='reviewer',heading=reviewer?'What the independent reviewer tested':'What Delivery tested';
  const scenarios=Array.isArray(section?.scenarios)?section.scenarios:[];
  if(!scenarios.length){
    const message=section?.message||(reviewer?'The independent reviewer has not submitted checks for this attempt.':'Delivery has not submitted checks for this attempt.');
    return`<section class="test-ledger" aria-label="${esc(heading)}"><h3>${esc(heading)}</h3><p class="test-ledger-empty">${esc(message)}</p></section>`;
  }
  const items=scenarios.map(item=>{
    const status=['passed','failed','exception'].includes(item.status)?item.status:'pending';
    const symbol=status==='passed'?'☑':status==='failed'?'☒':status==='exception'?'◇':'☐';
    const defaultLabel=status==='passed'?'Passed':status==='failed'?'Needs attention':status==='exception'?'Not required for this change':'Not tested yet';
    const label=String(item.label||defaultLabel),description=String(item.what_was_tested||item.scenario||'A recorded check has no plain-language summary.');
    return`<li><span class="test-ledger-check ${status}" role="img" aria-label="${esc(label)}">${symbol}</span><span class="test-ledger-description">${esc(description)}</span><span class="test-ledger-state">${esc(label)}</span></li>`;
  }).join('');
  return`<section class="test-ledger" aria-label="${esc(heading)}"><h3>${esc(heading)}</h3><ul class="test-ledger-list">${items}</ul></section>`;
}

function testLedgerHtml(ledger){
  const delivery=ledger?.delivery||{state:ledger?.state,scenarios:Array.isArray(ledger?.scenarios)?ledger.scenarios:[]};
  const reviewer=ledger?.reviewer||{state:'absent',scenarios:[]};
  const label=ledger?.attempt_label?`<div class="evidence-attempt-label">${esc(ledger.attempt_label)}</div>`:'';
  const status=ledger?.attempt_status?`<p class="evidence-attempt-status">${esc(ledger.attempt_status)}</p>`:'';
  return`<div class="evidence-attempt">${label}${status}${checklistSectionHtml(delivery,'delivery')}${checklistSectionHtml(reviewer,'reviewer')}</div>`;
}

function agentChecklistHtml(checklist){
  if(!checklist)return'';
  if(checklist.state==='idle')return checklistSectionHtml({state:'idle',message:checklist.message,scenarios:[]},'reviewer');
  return checklistSectionHtml(checklist.section||{},checklist.role==='reviewer'?'reviewer':'delivery');
}

function renderHistory(entries,queryValue){
  const out=el('#history-list'),count=el('#history-count'),search=el('#history-search'),status=el('#history-search-status');
  if(!out||!count)return;
  if(ownerHolds(out)){setTimeout(()=>renderHistory(entries,queryValue),2000);return;}   // the owner is selecting in the history: apply the update when he lets go
  const previousScrollTop=out.scrollTop;
  const historyDirectiveScrollTops=new Map((typeof out.querySelectorAll==='function'?[...out.querySelectorAll('.history-item')]:[]).map(item=>[item.dataset.historyKey,(typeof item.querySelector==='function'?item.querySelector('.history-directive-body')?.scrollTop:0)||0]));
  const openDates=new Set(out.querySelectorAll?[...out.querySelectorAll('.history-date-group[open]')].map(group=>group.dataset.historyDate):[]);
  const items=(Array.isArray(entries)?entries:[]).slice().sort((left,right)=>String(right.completed_at||right.started_at||'').localeCompare(String(left.completed_at||left.started_at||'')));
  const query=String(queryValue===undefined?(search?.value||''):queryValue).trim();
  const visible=query?items.filter(item=>historyMatch(item,query)):items;
  count.textContent=items.length?`${items.length} ${items.length===1?'completed task':'completed tasks'}`:'No completed tasks yet';
  if(!items.length){out.innerHTML='<div class="history-empty">Completed task results will appear here after the first delivery finishes.</div>';return;}
  if(status)status.textContent=query?`${visible.length} of ${items.length} tasks match “${query}”`:`${items.length} tasks grouped by date`;
  if(!visible.length){out.innerHTML='<div class="history-empty">No history item matches this search.</div>';return;}
  const groups=new Map();
  for(const item of visible){const key=historyDateKey(item.completed_at||item.started_at);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(item);}
  out.innerHTML=[...groups.entries()].map(([key,group])=>`<details class="history-date-group" data-history-date="${esc(key)}"${query||openDates.has(key)?' open':''}><summary><span>${esc(historyDateLabel(key))}</span><span class="history-date-count">${group.length} ${group.length===1?'task':'tasks'}</span></summary><div class="history-date-items">${group.map(item=>{const directive=String(item.owner_direction||''),match=historyMatch(item,query),structure=item.delivery_mode==='application'?`${Number(item.subtasks_passed||0)}/${Number(item.subtasks_total||0)} work areas completed`:item.delivery_mode==='atomic'?'Single focused change':`${Number(item.chunks_passed||0)}/${Number(item.chunks_total||0)} focused changes completed`,historyKey=`${item.task}|${item.completed_at||item.started_at||''}`;return`<article class="history-item" data-history-key="${esc(historyKey)}"><div class="history-item-head"><div><h3>${esc(objectiveSummary(item.task))}</h3><div class="task-key">Task: ${esc(item.task)}</div></div><span class="history-time">${esc(historyTimestamp(item.completed_at||item.started_at))}</span></div>${match?`<div class="history-match"><strong>Matching line:</strong> ${highlightHistory(match,query)}</div>`:''}<div class="history-directive"><div class="history-directive-title">Full user directive ${copyButtonHtml('history-directive',item.task||item.title||'',directive)}</div><div class="history-directive-body">${directive?directionHtml(directive):'<p>No user directive was recorded for this older task.</p>'}</div></div>${requirementsHistoryHtml(item)}${documentLinksHtml(item.deliverable_links,item.task,'history')}${item.no_download?noDownloadHtml(item.task):''}${buildBlockHtml(item.build)}${(Array.isArray(item.test_ledgers)&&item.test_ledgers.length?item.test_ledgers:[item.test_ledger]).map(testLedgerHtml).join('')}${usageLineHtml(item)}${reviewNotesHtml(item)}<div class="history-meta"><span>${esc(historyResultLabel(item.result))}</span><span>${esc(structure)}</span><span>${Number(item.review_passes||0)} independent checks completed</span>${item.owner_decision?`<span>Owner response recorded</span>`:''}</div></article>`;}).join('')}</div></details>`).join('');
  if(typeof out.querySelectorAll==='function')out.querySelectorAll('.history-item').forEach(item=>{const directive=typeof item.querySelector==='function'?item.querySelector('.history-directive-body'):null;if(directive)directive.scrollTop=historyDirectiveScrollTops.get(item.dataset.historyKey)||0;});
  out.scrollTop=Math.min(previousScrollTop,Math.max(0,out.scrollHeight-out.clientHeight));
}

function reviewerAssignment(agent,state){
  return orderedReviews(Object.values(state?.qa_requests||{}).filter(item=>((item.status==='claimed'||item.status==='suspended')&&item.claimed_by===agent.id)||(item.status==='reserved'&&item.reserved_by===agent.id)||((item.status==='authoring'||item.status==='open')&&item.routed_to===agent.id))).at(-1)||null;
}

function reviewExecutionActive(agent){
  const execution=agent?.review_execution;
  if(!execution?.active||!execution.last_heartbeat_at)return false;
  const heartbeat=Date.parse(execution.last_heartbeat_at);
  return Number.isFinite(heartbeat)&&Date.now()-heartbeat<240000;
}

function recentOutputActive(agent){
  // A real turn signal from the CLI's hooks (plumbing Stage 1) wins over the
  // byte-activity guess: a finished turn is idle even if it printed recently.
  if(agent?.turn_state==='idle_at_prompt'||agent?.turn_state==='session_ended')return false;
  if(agent?.turn_state==='working')return true;
  if(!agent?.recent_output_at)return false;
  const output=Date.parse(agent.recent_output_at);
  return Number.isFinite(output)&&Date.now()-output<240000;
}

function humanTask(agent,state={}){
  if(agent.role==='cto')return'All project tasks';
  if(agent.role==='qa'){
    const assignment=reviewerAssignment(agent,state);
    return assignment?objectiveSummary(assignment.task):'Independent review queue';
  }
  if(agent.task==='AWAITING_OWNER_DIRECTION')return'Waiting for your next task';
  return objectiveSummary(agent.task||'Current task');
}

function deliveryTaskAccepted(agent,state){
  // Owner, 2026-10-03: after Accept the Delivery card said the task was still
  // being clarified. An accepted task's Delivery agent says so, and only that.
  // An accepted task is no longer live: the page gets it as accepted_tasks.
  return ['engineering','development'].includes(agent.role)&&((state.accepted_tasks||[]).includes(agent.task)||(state.release_decisions||{})[agent.task]?.decision==='accepted');
}
function humanStage(agent,state,contracts){
  if(deliveryTaskAccepted(agent,state))return'TASK ACCEPTED';
  if(agent.status==='paused')return'PAUSED';
  if(agent.liveness==='usage_limit')return'WAITING: USAGE LIMIT';
  if(agent.liveness==='needs_sign_in')return String(agent.liveness_note||'').includes('Bypass Permissions')?'WAITING FOR YOU':String(agent.liveness_note||'').includes('out of Gemini quota')?'OUT OF QUOTA':'NEEDS SIGN-IN';
  if(agent.role==='cto'){
    if(agent.recovery_state==='unresponsive')return'CTO NOT RESPONDING';
    if(agent.liveness==='stalled')return'CTO RECOVERY REQUIRED';
    const rows=ctoTaskRows(state,contracts);
    if(rows.some(row=>row.ownerAction!=='None.'))return'OWNER TEST READY';
    if(rows.some(row=>row.stage.includes('REPAIR')||row.blocker))return'MONITORING REQUIRED REPAIRS';
    return`MONITORING ${rows.length} ACTIVE ${rows.length===1?'TASK':'TASKS'}`;
  }
  if(agent.task==='AWAITING_OWNER_DIRECTION')return'WAITING FOR YOUR TASK';
  if(agent.role==='qa'){
    const assignment=reviewerAssignment(agent,state);
    return reviewExecutionActive(agent)?'INDEPENDENT REVIEW EXECUTION IN PROGRESS':agent.liveness==='stalled'&&(recentOutputActive(agent)&&!agent.stall_exhausted)?'STATUS UPDATE OVERDUE':agent.liveness==='stalled'?'REPAIR IN PROGRESS':assignment?.status==='authoring'?'INDEPENDENT TEST AUTHORING READY':assignment?.status==='open'?'REVIEW ROUTED — RESERVE NOW':assignment?.status==='reserved'&&assignment.delivery_state==='executing'?'AUTHORING INDEPENDENT TESTS':assignment?.status==='reserved'?'PREPARING CHALLENGE LEDGER':assignment?'INDEPENDENT REVIEW IN PROGRESS':'MONITORING REVIEW QUEUE';
  }
  const facts=taskFacts(state,contracts,agent.task);
  return taskGate(state,agent.task,facts.contract,agent,facts.reviews,facts.total,facts.done).status;
}

function relativeUpdate(value){
  if(!value)return'No update recorded yet';
  const seconds=Math.max(0,Math.round((Date.now()-new Date(value).getTime())/1000));
  if(seconds<60)return'Updated less than a minute ago';
  if(seconds<3600)return`Updated ${Math.floor(seconds/60)} minutes ago`;
  return`Updated ${Math.floor(seconds/3600)} hours ago`;
}

function ctoTaskRows(state,contracts){
  const names=Array.isArray(state.live_tasks)?state.live_tasks:taskNames(state,contracts,{});
  const findings=Array.isArray(state.in_scope_findings)?state.in_scope_findings:[];
  return names.slice(0,20).map(name=>{
    const facts=taskFacts(state,contracts,name),gate=taskGate(state,name,facts.contract,facts.agent,facts.reviews,facts.total,facts.done);
    const failed=orderedReviews(facts.reviews).filter(item=>item.status==='failed').at(-1);
    const finding=findings.find(item=>item.task===name&&item.status==='in_scope');
    const repair=(state.release_repairs||{})[name]||{};
    const blocker=String(repair.reason||finding?.description||failed?.result_summary||failed?.summary||'').trim();
    const ready=(state.releases||{})[name]?.status==='VISUAL_TEST_REQUIRED'&&!(state.release_decisions||{})[name];
    const stamp=taskLatestTimestamp(state,name);
    return{
      task:name,stage:gate.status,counts:facts.progressText,
      blocker:blocker||(gate.status.includes('REPAIR')?'A required repair is recorded; its older record has no plain-language reason.':''),
      next:gate.next.replace(/\s*(USER|Your) ACTION:\s*None\.?/i,''),
      updated:stamp?relativeUpdate(new Date(stamp).toISOString()):'No task update recorded yet',
      ownerAction:ready?'Open this task, test the released version, then record your decision.':'None.',
    };
  });
}

function ctoTaskRowsHtml(state,contracts){
  const rows=ctoTaskRows(state,contracts),total=(Array.isArray(state.live_tasks)?state.live_tasks:taskNames(state,contracts,{})).length;
  if(!rows.length)return'<div class="empty">No project task is active.</div>';
  const items=rows.map(row=>`<article class="cto-task"><div class="row"><h3>${esc(objectiveSummary(row.task))}</h3>${badge(row.stage)}</div><p>${esc(row.counts)}</p>${row.blocker?`<p><strong>Current blocker or repair reason:</strong> ${esc(row.blocker)}</p>`:''}<p><strong>Next:</strong> ${esc(row.next)}</p><small>${esc(row.updated)} · Your action: ${esc(row.ownerAction)}</small></article>`).join('');
  const remainder=total>rows.length?`<p><strong>${total-rows.length} additional active tasks are omitted from this bounded view.</strong></p>`:'';
  return`<section aria-label="Tasks monitored by the CTO"><h3>Tasks under CTO monitoring</h3><div class="cto-task-list">${items}</div>${remainder}</section>`;
}

function routeObligationNote(agent,state){
  // 2026-10-15: failures the CTO must route before it may report "waiting"; shown with whatever else applies to the CTO
  if(agent.role!=='cto'||!Array.isArray(state.route_obligations)||!state.route_obligations.length)return'';
  const first=state.route_obligations[0],more=state.route_obligations.length>1?` (+${state.route_obligations.length-1} more)`:'';
  return `The CTO has follow-up work to arrange on ${first.task} (since ${relativeUpdate(first.at)})${more}. The CTO cannot report that it is waiting until it has done so. `;
}
function agentStatusSummary(agent,state,contracts){
  const wording=agentStatusSummaryCore(agent,state,contracts),note=routeObligationNote(agent,state);
  return note?{...wording,summary:note+wording.summary}:wording;
}
function agentStatusSummaryCore(agent,state,contracts){
  if(deliveryTaskAccepted(agent,state))return{summary:agent.status==='stopped'?'Task accepted, Dev agent stopped.':'Task accepted. The work is in main; this Delivery terminal is closing.',next:'Nothing to do: the task is finished.'};
  if(agent.status==='paused')return{summary:'This agent and its exact next action are intentionally paused. The terminal is stopped and the board is read-only.',next:'Resume the project to continue from the saved gate. No work has been reset or re-queued.'};
  if(agent.role==='qa'&&reviewExecutionActive(agent))return{summary:'The independent reviewer is running a long test. It is still working even though its usual status update is late; it has not given up. You do not need to do anything.',next:'Wait for the test to finish; the reviewer will then report pass or fail. Nothing for you to do.'};
  if(agent.broker_refusal)return{summary:`The last Git write by the ${agent.role==='qa'?'Independent Reviewer':'Delivery Agent'} for ${humanTask(agent,state)} could not be saved: ${agent.broker_refusal.reason}. The agent is blocked, not stuck; every retry will fail until the cause is fixed.`,next:'The CTO repairs this; the agent then continues by itself. Nothing for you to do.'};
  if(agent.liveness==='stalled'&&(recentOutputActive(agent)&&!agent.stall_exhausted))return{summary:`The ${agent.role==='qa'?'Independent Reviewer':'Delivery Agent'} for ${humanTask(agent,state)} is working but has not posted a progress update recently. The app has asked it for one.`,next:'The agent posts a short update. Nothing for you to do.'};
  if(agent.liveness==='usage_limit')return{summary:agent.liveness_note||'This agent shows its provider\'s usage-limit message.',next:'Nothing to do. The harness sends it nothing until the message goes, and it continues by itself.',ownerAction:'None needed.'};
  if(agent.liveness==='needs_sign_in'&&String(agent.liveness_note||'').includes('Bypass Permissions'))return{summary:agent.liveness_note,next:'Nothing is wrong with the harness. In your own terminal run claude --dangerously-skip-permissions once and choose Yes, I accept; then restart this agent. The harness types nothing into the warning for you.',ownerAction:'Run claude --dangerously-skip-permissions once and accept.'};
  if(agent.liveness==='needs_sign_in'&&agent.vendor==='Anthropic')return{summary:'Claude needs a new setup-token. Follow the Claude authentication card, then retry this agent.',next:'Generate the token in your own terminal and supply it to the harness.',ownerAction:'Follow the Claude authentication card.'};
  if(agent.liveness==='needs_sign_in'&&String(agent.liveness_note||'').includes('out of Gemini quota'))return{summary:agent.liveness_note,next:'Choose another provider for this role in Settings, or wait for the quota to refresh. The harness holds its messages until then and carries on by itself.',ownerAction:'Open Settings and choose another provider, or upgrade your Google plan.'};
  if(agent.liveness==='needs_sign_in'&&String(agent.liveness_note||'').includes('sign-in prompt'))return{summary:agent.liveness_note,next:'Follow the sign-in prompt in its window. The harness holds its messages until then and carries on by itself.',ownerAction:'Open its terminal and follow the sign-in prompt.'};
  if(agent.liveness==='needs_sign_in')return{summary:agent.liveness_note||'This agent needs you to sign in again: open its terminal and run /login.',next:'Run /login in its terminal. The harness holds its messages until then and carries on by itself.',ownerAction:'Open its terminal and run /login.'};
  if(agent.role==='cto'&&agent.recovery_state==='unresponsive')return{summary:'CTO is not responding - it may need /login. Three wake-ups in a row went unanswered, so the harness has stopped pinging it.',next:'Open the CTO terminal; if it shows a login prompt, run /login. The CTO resumes once it checks the board again.',ownerAction:'Open the CTO terminal and run /login if it asks you to sign in.'};
  if(agent.liveness==='stalled')return{summary:`The ${agent.role==='qa'?'Independent Reviewer':agent.role==='cto'?'CTO':'Delivery Agent'} for ${humanTask(agent,state)} stopped reporting. The app restarts it from its saved work; you do not need to do anything.`,next:'It continues from its saved work and posts an update. Nothing for you to do.'};
  if(agent.task==='AWAITING_OWNER_DIRECTION')return{summary:'This Delivery Agent is open and waiting for your development direction.',next:'Use Give direction in Mission Control when you are ready.'};
  if(agent.role==='cto'){
    const names=Array.isArray(state.live_tasks)?state.live_tasks:taskNames(state,contracts,{}),releases=state.releases||{},decisions=state.release_decisions||{};
    const ready=names.filter(name=>releases[name]?.status==='VISUAL_TEST_REQUIRED'&&!decisions[name]);
    const taskCount=`${names.length} current ${names.length===1?'task':'tasks'}`;
    if(ready.length){
      const readyCount=`${ready.length} ${ready.length===1?'task is':'tasks are'}`;
      return{summary:`The CTO is monitoring ${taskCount}. ${readyCount} ready for your test.`,next:'The reviewed version is waiting for your decision.',ownerAction:`Test ${ready.length===1?'the ready task':'the ready tasks'}, then choose Accepted or Send feedback.`};
    }
    return{summary:`The CTO is monitoring ${taskCount}. No current task is ready for your test yet. You do not need to do anything.`,next:'Keep work moving and offer you only the version that passed the independent review.',ownerAction:'None.'};
  }
  if(agent.role==='qa'){
    const assignment=reviewerAssignment(agent,state);
    if(assignment?.status==='authoring')return{summary:`This Independent Reviewer was asked to review ${objectiveSummary(assignment.task)} while Delivery's checks are still running.`,next:'The reviewer prepares its tests now and starts testing after the Delivery checks pass. Nothing for you to do.'};
    if(assignment?.status==='open')return{summary:`This Independent Reviewer was asked to review ${objectiveSummary(assignment.task)} and is about to pick it up.`,next:'It takes the review now and prepares its own tests. Nothing for you to do.'};
    if(assignment?.status==='reserved'&&assignment.delivery_state==='executing')return{summary:`The Independent Reviewer has taken ${objectiveSummary(assignment.task)} while Delivery's checks continue, and is preparing its own tests.`,next:'It starts testing when the Delivery checks pass. Nothing for you to do.'};
    if(assignment?.status==='reserved')return{summary:`The Independent Reviewer has taken ${objectiveSummary(assignment.task)} and is preparing its own tests, different from the ones Delivery ran. The review has not started yet.`,next:'It runs its tests as soon as they are ready. Nothing for you to do.'};
    return assignment?{summary:`The Independent Reviewer is checking ${objectiveSummary(assignment.task)} with its own tests, separate from the ones Delivery ran.`,next:'It reports pass or fail with its evidence, then takes the next waiting review. Nothing for you to do.'}:{summary:'The Independent Reviewer has no review to do right now and is waiting for the next one.',next:'The app wakes the reviewer automatically when a review is ready. Nothing for you to do.'};
  }
  const facts=taskFacts(state,contracts,agent.task);
  const gate=taskGate(state,agent.task,facts.contract,agent,facts.reviews,facts.total,facts.done);
  const brief=(state.task_briefs||{})[agent.task];
  return{summary:currentUpdateText(state,agent.task,brief,gate.status)||gate.next,next:gate.next};
}

let decisionTask='';
let pushTask='';
// Stage 6a: what this page itself has done with Accepted. The decision request runs the merge before it answers, so
// for a few seconds the board still says "waiting". These sets keep the card honest meanwhile and stop a second press.
const acceptedByOwner=new Set(),acceptingNow=new Set(),hiddenAccepted=new Set();
function acceptedThanksHtml(name){
  const line=acceptingNow.has(name)?'Saving your answer and adding the approved work to the project. Nothing more to do.':'Your answer is saved. This card closes by itself.';
  return `<div class="release-response recorded accepted-thanks" data-accepted-task="${esc(name)}" role="status" aria-live="polite"><strong>Accepted, thank you</strong><p>${line}</p></div>`;
}
function showAcceptedNow(task){
  const needle='submitAccepted('+JSON.stringify(task)+')';
  for(const button of [...document.querySelectorAll('button[onclick]')]){
    if(button.getAttribute('onclick')!==needle)continue;
    const card=button.closest('.release-response');
    if(card)card.outerHTML=acceptedThanksHtml(task);
  }
}
function removeTaskCard(task){
  for(const node of [...document.querySelectorAll('.task')])if(node.dataset.task===task)node.remove();
}

// Batch 2 item F (owner, 2026-10-01): accepting closes the release, and the
// preview supervisor then stops its test copy (View app), along with any task
// the owner started in it. Say so first, plainly.
function testCopyRunning(state,task){
  const status=((state.releases||{})[task]?.preview||{}).status;
  return status==='ready'||status==='starting';
}

async function submitAccepted(task){
  const saved=((lastBoard?.state||{}).release_decisions||{})[task];
  const retry=saved?.decision==='accepted'&&saved?.git_acceptance?.status==='failed';     // "Try Accept again": the saved Accept is retried exactly as before
  if(!retry&&(acceptedByOwner.has(task)||saved?.decision==='accepted')){el('#notice').textContent='This task is already accepted.';return;}
  if(testCopyRunning(lastBoard?.state||{},task)&&!window.confirm('The test copy of this release is still running on this computer (View app).\n\nIf a task is still running in the test copy, Accept will stop it: accepting closes the test copy.\n\nAccept anyway?'))return;
  const savedDataInfo=((lastBoard?.state||{}).releases||{})[task]?.saved_data;
  const payload={decision:'accepted'};
  if(!retry&&savedDataInfo?.status==='changed'){
    if(!document.getElementById('saved-data-confirm-checkbox')?.checked)return;   // the button is disabled until ticked; this guards a direct call too
    if(!window.confirm('This update changes your saved data. Have you made the backup described above?'))return;
    payload.saved_data_confirmed=savedDataInfo.sha256;
  }
  if(retry){
    try{await call('/api/releases/'+encodeURIComponent(task)+'/decision',payload);el('#notice').textContent='Your response was saved with this release.';await refresh();}
    catch(error){el('#notice').textContent='We could not save your response. '+(error?.message||'Please try again.');}
    return;
  }
  acceptedByOwner.add(task);acceptingNow.add(task);
  showAcceptedNow(task);                                  // at once: the buttons are gone and the card says it worked
  el('#notice').textContent='Accepted, thank you.';
  try{
    const result=await call('/api/releases/'+encodeURIComponent(task)+'/decision',payload);
    acceptingNow.delete(task);
    const merged=result?.decision?.git_acceptance?.status;
    if(merged==='failed'||merged==='reintegration_required'){
      acceptedByOwner.delete(task);                       // saved, but the work is not in the project yet: the card explains and offers the retry
      el('#notice').textContent='Your Accept was saved, but the approved work is not in the project yet. The card explains why.';
      await refresh();return;
    }
    if(result?.decision?.upload){el('#notice').textContent='Accepted. The upload has started.';await refresh();return;}   // this project uploads on Accept: the card now shows the upload, so it is not closed
    showAcceptedNow(task);
    setTimeout(()=>{hiddenAccepted.add(task);removeTaskCard(task);refresh();},2500);
  }catch(error){
    acceptedByOwner.delete(task);acceptingNow.delete(task);
    el('#notice').textContent='We could not save your response. '+(error?.message||'Please try again.');
    await refresh();
  }
}

// Owner 2026-12-04: the not-accepted form keeps several files like Give direction does: a second
// pick adds to the first (a plain file field replaces its selection), with a list and Remove.
let decisionAttachmentFiles=[];
function setDecisionAttachmentFiles(files){
  const transfer=new DataTransfer();
  for(const file of files)transfer.items.add(file);
  el('#decision-attachments').files=transfer.files;
  decisionAttachmentFiles=Array.from(files);
  el('#decision-attachments-list').innerHTML=decisionAttachmentFiles.map((file,index)=>
    `<li>${esc(file.name)} <button type="button" class="secondary decision-attachment-remove" data-index="${index}">Remove</button></li>`
  ).join('');
}
function setupDecisionAttachments(){
  const input=el('#decision-attachments'),list=el('#decision-attachments-list');
  if(!input||!list)return;
  input.addEventListener('change',()=>{
    const same=(a,b)=>a.name===b.name&&a.size===b.size&&a.lastModified===b.lastModified;
    const merged=decisionAttachmentFiles.slice();
    for(const file of Array.from(input.files||[]))if(!merged.some(kept=>same(kept,file)))merged.push(file);
    setDecisionAttachmentFiles(merged);
  });
  list.addEventListener('click',event=>{
    const button=event.target.closest('.decision-attachment-remove');if(!button)return;
    setDecisionAttachmentFiles(decisionAttachmentFiles.filter((_,index)=>index!==Number(button.dataset.index)));
  });
}

function openDecisionDialog(task){
  decisionTask=task;
  el('#decision-reason').value='';
  setDecisionAttachmentFiles([]);
  el('#decision-error').textContent='';
  el('#decision-submit').disabled=false;
  el('#decision-dialog').showModal();
}

function openPushDialog(task){
  pushTask=task;el('#push-remote').value='origin';el('#push-branch').value='main';el('#push-error').textContent='';el('#push-submit').disabled=false;el('#push-dialog').showModal();
}

async function confirmPush(task,instruction){
  try{await call('/api/releases/'+encodeURIComponent(task)+'/push-confirm',{instruction_id:instruction});el('#notice').textContent='The accepted commit was pushed after your confirmation.';await refresh();}
  catch(error){el('#notice').textContent=error.message||'Push stopped safely; local acceptance is unchanged.';await refresh();}
}

async function submitPushInstruction(event){
  event.preventDefault();const error=el('#push-error'),submit=el('#push-submit');submit.disabled=true;error.textContent='';
  try{await call('/api/releases/'+encodeURIComponent(pushTask)+'/push-instruction',{remote:el('#push-remote').value,branch:el('#push-branch').value});el('#push-dialog').close();el('#notice').textContent='Push instruction saved. Review it, then use Confirm upload now for the separate network-contact confirmation.';await refresh();}
  catch(failure){error.textContent=failure.message;}finally{submit.disabled=false;}return false;
}

async function submitRejection(event){
  event.preventDefault();
  const reason=el('#decision-reason').value;
  const error=el('#decision-error');
  if(!reason.trim()){error.textContent='Please explain what should be changed before sending your response.';return false;}
  const form=new FormData();
  form.append('decision','not_accepted');
  form.append('reason',reason);
  for(const file of Array.from(el('#decision-attachments').files||[]))form.append('attachments',file,file.name);
  const submit=el('#decision-submit');
  submit.disabled=true;
  error.textContent='';
  try{
    await callMultipart('/api/releases/'+encodeURIComponent(decisionTask)+'/decision',form);
    el('#decision-dialog').close();
    el('#notice').textContent='Your response was saved. Delivery has your explanation and attachments for the repair cycle.';
    await refresh();
  }catch(failure){error.textContent=failure.message;}
  finally{submit.disabled=false;}
  return false;
}

// Issue #92: the colours the owner chose in Settings ({builder|reviewer|cto: {hex, ink}}, from the server's fixed list).
function applyRoleColors(colors){
  const style=typeof document!=='undefined'&&document.documentElement&&document.documentElement.style;
  if(colors)roleColorView=colors;            // the start dialog and the agent rows show each window's Settings colour
  if(!style||!colors)return;
  for(const role of ['builder','reviewer','cto']){const color=colors[role];if(!color)continue;style.setProperty(`--mc-${role}-color`,color.hex);style.setProperty(`--mc-${role}-ink`,color.ink);}
}
// Issue #92: the role whose colour an agent wears, as story._role_of_agent and story._role_of_kind decide it.
function agentColorRole(agent,session){
  if(agent){const role=String(agent.role||'');return role==='qa'?'reviewer':role==='cto'?'cto':'builder';}
  const kind=String(session?.kind||'');
  return !kind?'':kind.includes('reviewer')?'reviewer':kind.includes('cto')?'cto':'builder';
}
function paintAgentRole(node,role){
  // className and dataset only, so the plain stand-in elements the unit tests use work too.
  node.className=String(node.className||'').split(/\s+/).filter(name=>name&&!/^mc-(builder|reviewer|cto)$/.test(name)).concat(role?['mc-'+role]:[]).join(' ');
  if(node.dataset){if(role)node.dataset.agentRole=role;else delete node.dataset.agentRole;}
}

// The window colour of a session started with no colour of its own: its role's Settings colour (owner 2026-11-17).
function settingsWindowColor(kind){
  const view=(roleColorView||{})[agentColorRole(null,{kind})];
  return {hex:view?.terminal||'#000000',label:view?.label?`Settings colour (${view.label})`:'Settings colour'};
}
function sessionColorHtml(session){
  // The colour the window really opened in wins; before it opens, a Settings-colour session shows today's Settings colour.
  const opened=session?.window_color?.label?session.window_color:null;   // hex '' = the terminal refused the colour
  // An older session with no recorded window keeps showing what it opened in (its stored colour) until it is relaunched.
  const fromSettings=!opened&&session?.color==='settings'?settingsWindowColor(session.kind):null;
  const color=opened?(opened.hex||'transparent'):(fromSettings?.hex||session?.color_hex||'#000000'), label=opened?.label||fromSettings?.label||session?.color_label||'Standard black';
  return `<span class="terminal-color"><i class="terminal-color-swatch" style="background:${esc(color)}" aria-hidden="true"></i>Terminal color: ${esc(label)}</span>`;
}

function sessionCanRepresentAgent(session){
  return Boolean(session&&(
    activeStates.includes(session.status)||
    preservedSessionStates.includes(session.status)
  ));
}

function sessionIsVisibleTerminal(session){
  return Boolean(session&&activeStates.includes(session.status));
}

function unmatchedSessionStage(session){
  if(session.status==='stopping')return'STOPPING';
  if(session.status==='pausing')return'PAUSING';
  return'STARTING';
}

function unmatchedSessionNote(session){
  if(session.status==='pausing')return'Terminal is pausing and its board state is being preserved.';
  return'Terminal is starting; board agent registration is pending.';
}

function agentOrderKey(agent){
  const role=String(agent.role||'').toLowerCase();
  const roleRank=role==='cto'?0:role==='engineering'||role==='development'?1:role==='qa'?2:3;
  return `${roleRank}|${String(agent.task||'').toLowerCase()}|${String(agent.id||'').toLowerCase()}`;
}

function isUsageLimit(session){return String((session||{}).attention_reason||'').includes('usage-limit message');}
function waitingSessions(sessionItems){
  return (sessionItems||[]).filter(session=>session.attention_since&&!isUsageLimit(session)&&['launching','running','stopping','pausing'].includes(session.status));
}
function renderLimitNotice(sessionItems){
  const box=el('#limit-notice'); if(!box)return;
  const held=(sessionItems||[]).filter(session=>isUsageLimit(session)&&session.limit_notice&&['launching','running','stopping','pausing'].includes(session.status));
  if(!held.length){box.hidden=true;writeHtml(box,'');return;}
  box.hidden=false;
  writeHtml(box,held.map(session=>`<p>${esc(session.limit_notice)}</p>`).join(''));
}
function waitingSince(session){
  const started=new Date(session.attention_since); if(Number.isNaN(started.getTime()))return '';
  const minutes=Math.max(0,Math.round((Date.now()-started.getTime())/60000));
  return minutes<1?'just now':minutes===1?'for 1 minute':`for ${minutes} minutes`;
}
function renderWaiting(sessionItems){
  const banner=el('#waiting-banner'); if(!banner)return;
  const waiting=waitingSessions(sessionItems);
  if(!waiting.length){banner.hidden=true;writeHtml(banner,'');return;}
  banner.hidden=false;
  // 2026-09-27 backlog #8: a signed-out agent is not a stray prompt. Say who
  // needs signing in and how, and nothing else, and do not call it a bug.
  const signedOut=waiting.filter(session=>{const reason=String(session.attention_reason||'');return reason.includes('/login')||reason.includes('Gemini needs you to sign in')||reason.includes('Gemini ran out of quota');});
  const prompts=waiting.filter(session=>!signedOut.includes(session));
  const roleName=session=>({'Independent Reviewer':'Reviewer','Delivery Agent':'Delivery agent'})[session.role]||session.role||session.label;
  writeHtml(banner,`<div>${waiting.length===1?'An agent is waiting for you':`${waiting.length} agents are waiting for you`} — nothing moves until you answer in its Terminal window.</div>`+
    signedOut.map(session=>`<p class="sign-in-needed">The ${esc(roleName(session))} ${String(session.attention_reason||'').includes('Gemini ran out of quota')?'is out of Gemini quota — open Settings and choose another provider for it, or upgrade your Google plan':'needs you to sign in again: open its terminal and '+(String(session.attention_reason||'').includes('Gemini')?'follow the sign-in prompt in its window':'run /login')}. Its work is paused, not lost — waiting ${esc(waitingSince(session))}.</p>`).join('')+
    prompts.map(session=>`<p>${esc(session.role||session.label)} (${esc(session.label)}) ${esc(session.attention_reason||'is waiting for you')} — waiting ${esc(waitingSince(session))}.</p>`).join('')+
    (prompts.length?`<small>Switch to that Terminal window and answer the prompt. Managed agents are launched so this should not happen; if it keeps happening, tell your developer which prompt you saw.</small>`:`<small>Signing in is the only thing needed; the harness holds its messages until then and carries on by itself.</small>`));
}
function waitingBadge(session){
  if(isUsageLimit(session))return '<span class="badge tone-limit">WAITING: USAGE LIMIT</span>';
  return session&&session.attention_since?'<span class="badge tone-waiting">WAITING FOR YOU</span>':'';
}
let agentInputQueue=Promise.resolve();
let agentTerminal, agentViewSession='', agentViewTimer, agentViewGeneration=0, terminalAssets;
function viewAgentButton(session){
  const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent='View agent';
  button.disabled=!session||!['launching','running'].includes(session.status)||Boolean(session.read_only);
  button.onclick=()=>viewAgent(session);return button;
}
async function loadTerminalAssets(){
  if(!terminalAssets)terminalAssets=new Promise((resolve,reject)=>{
    const css=document.createElement('link');css.rel='stylesheet';css.href=apiPath('/api/agent-view-assets/xterm.css');document.head.append(css);
    const script=document.createElement('script');script.src=apiPath('/api/agent-view-assets/xterm.js');script.onload=resolve;script.onerror=()=>{terminalAssets=null;reject(new Error('The terminal could not load. Please retry.'));};document.head.append(script);
  });
  return terminalAssets;
}
async function copySelection(text){
  // The helper textarea of the terminal holds the selection, so the browser's own copy works where the async clipboard does not (plain http on a LAN address).
  try{await navigator.clipboard.writeText(text);}catch(error){document.execCommand('copy');}
}
async function viewAgent(session){
  try{
    const opened=await call(`/api/sessions/${encodeURIComponent(session.id)}/view`);
    if(opened.mode==='native'){el('#notice').textContent='Your existing agent session is open in Terminal.';return;}
    await loadTerminalAssets();
    const dialog=el('#agent-view-dialog');
    clearTimeout(agentViewTimer);agentViewGeneration++;const generation=agentViewGeneration;agentViewSession=session.id;
    el('#agent-view-title').textContent=session.role||session.label||'Live agent';el('#agent-view-error').textContent='';paintAgentRole(dialog,agentColorRole(null,session));
    if(agentTerminal)agentTerminal.dispose();el('#agent-terminal').replaceChildren();
    agentTerminal=new Terminal({cols:80,rows:24,fontSize:14,screenReaderMode:true,convertEol:true,theme:{background:'#111827'}});
    // Ctrl+Shift+C copies the selection (the Linux terminal convention; the browser would otherwise open its inspector).
    // Plain Ctrl+C is untouched: it stays the agent's interrupt. Paste (Ctrl+Shift+V) is the browser's own.
    agentTerminal.attachCustomKeyEventHandler(event=>{
      if(event.type!=='keydown'||!event.ctrlKey||!event.shiftKey||event.altKey||event.metaKey||event.key.toLowerCase()!=='c')return true;
      event.preventDefault();
      const text=agentTerminal.getSelection();
      if(text)copySelection(text);
      return false;
    });
    agentTerminal.open(el('#agent-terminal'));agentTerminal.onData(data=>{
      const id=agentViewSession;
      if(id)agentInputQueue=agentInputQueue.then(()=>call(`/api/sessions/${encodeURIComponent(id)}/input`,{text:data})).catch(error=>{el('#agent-view-error').textContent=error.message;});
    });
    if(!dialog.open)dialog.showModal();agentTerminal.focus();
    let previous='';
    async function refreshTerminal(){
      if(generation!==agentViewGeneration||!dialog.open)return;
      try{
        const response=await fetch(apiPath(`/api/agent-view/${encodeURIComponent(session.id)}`),{cache:'no-store'});const value=await response.json();if(!response.ok)throw new Error(value.error||'This session is unavailable.');
        if(generation!==agentViewGeneration||!dialog.open)return;
        const current=JSON.stringify(value);
        if(current!==previous){previous=current;agentTerminal.resize(value.cols,value.rows);agentTerminal.write('\x1b[H\x1b[2J'+value.screen.replace(/\n$/,'').replace(/\n/g,'\r\n')+`\x1b[${value.cursor_y+1};${value.cursor_x+1}H`);}
        agentViewTimer=setTimeout(refreshTerminal,opened.poll_ms);
      }catch(error){if(generation===agentViewGeneration)el('#agent-view-error').textContent=error.message;}
    }
    refreshTerminal();
  }catch(error){el('#notice').textContent=error.message;}
}

function openAgents(state,contracts,sessionItems=[]){commitList(el('#agents'),stage=>openAgentsInto(stage,state,contracts,sessionItems));}
function openAgentsInto(out,state,contracts,sessionItems=[]){
  const attachableSessions=(sessionItems||[]).filter(sessionCanRepresentAgent);
  const visibleSessions=attachableSessions.filter(sessionIsVisibleTerminal);
  const sessionsById=new Map(attachableSessions.map(session=>[session.id,session]));
  const items=Object.values(state.agents||{}).filter(agent=>{
    if(agent.active)return true;
    const session=sessionsById.get(agent.session_id);
    return Boolean(session&&(agent.status==='paused'||(['engineering','development'].includes(agent.role)&&agent.task!=='AWAITING_OWNER_DIRECTION')));
  });
  const representedSessions=new Set();
  out.replaceChildren();
  if(!items.length&&!visibleSessions.length){out.innerHTML='<div class="empty">No active agents or terminals.</div>';return;}
  for(const agent of items.sort((left,right)=>agentOrderKey(left).localeCompare(agentOrderKey(right)))){
    const session=sessionsById.get(agent.session_id); if(session)representedSessions.add(session.id);
    const task=humanTask(agent,state), stage=humanStage(agent,state,contracts), wording=agentStatusSummary(agent,state,contracts);
    const row=document.createElement('div');
    row.className='agent-row';paintAgentRole(row,agentColorRole(agent,session));
    row.dataset.agentId=agent.id; row.dataset.sessionId=session?.id||''; row.dataset.task=task;
    const provider=agent.vendor||session?.vendor||'Provider not recorded', model=session?.model||'Model not recorded', effort=session?.effort?(session.effort==='xhigh'?'extra high':session.effort):'';
    const chosen=session?.launch_choice?' (chosen for this launch)':'';
    const plan=session?.cli_launch_reason?`<small class="agent-meta">Planned: ${esc(/^resuming/i.test(session.cli_launch_reason)?'continue the saved conversation':'fresh conversation — '+session.cli_launch_reason)}</small>`:'';
    row.innerHTML=`<div class="row"><div><strong>${esc(agent.display_name||agent.role)} — ${esc(task)}</strong><small class="agent-meta">Role: ${esc(agent.role)} · Provider: ${esc(provider)} · Model: ${esc(model)}${effort?` · Effort: ${esc(effort)}`:''}${esc(chosen)} · Board stage: ${esc(stage)}</small>${sessionColorHtml(session)}</div>${waitingBadge(session)}${badge(stage)}</div><small class="agent-meta">${esc(wording.summary)}</small>${plan}${agentAttemptsHtml(agent,state)}`;
    const actions=document.createElement('div');actions.className='actions';actions.append(viewAgentButton(session));
    if(agent.role==='engineering'||agent.role==='development'){
      const waiting=agent.task==='AWAITING_OWNER_DIRECTION', directionSent=Boolean((state.owner_directions||{})[agent.session_id]?.text);
      const releaseReady=(state.releases||{})[agent.task]?.status==='VISUAL_TEST_REQUIRED',decision=(state.release_decisions||{})[agent.task];
      if(decision?.decision!=='accepted'&&!deliveryTaskAccepted(agent,state)&&!acceptedByOwner.has(agent.task)){
        const ownerButton=document.createElement('button');ownerButton.className='secondary';ownerButton.type='button';ownerButton.disabled=false;
        if(releaseReady&&!decision){
          ownerButton.textContent='Send feedback';ownerButton.title='Tell Delivery what must change before you accept this task.';ownerButton.onclick=()=>openDecisionDialog(agent.task);
        }else{
          ownerButton.textContent=waiting?(directionSent?'Respond to Delivery':'Give direction'):'Send clarification';ownerButton.title=directionSent?'Reply to the Product Manager, approve the proposed requirements, or request changes.':'Send a complete owner message through the safe composer.';ownerButton.onclick=()=>openOwnerMessageDialog(agent.id,waiting&&!directionSent?'direction':'clarification');
        }
        actions.append(ownerButton);
      }
    }
    if(agent.role==='cto'&&agent.active){
      const message=document.createElement('button');message.className='secondary';message.type='button';message.textContent='Message the CTO';message.title='Send the CTO one complete message from here instead of typing into its terminal.';message.onclick=()=>openOwnerMessageDialog(agent.id,'cto_message');
      actions.append(message);
    }
    const button=document.createElement('button');
    button.className='secondary status-button';button.type='button';button.textContent='View status';button.onclick=()=>showAgentStatus(agent.id);
    actions.append(button);
    if(session){
      const conversation=document.createElement('a');conversation.className='secondary conversation-link';conversation.href=apiPath(`/api/transcripts/${encodeURIComponent(session.id)}`);conversation.target='_blank';conversation.rel='noopener';conversation.textContent='Conversation';conversation.title='The full transcript of this terminal, both sides, kept by the harness';actions.append(conversation);
    }
    if((agent.liveness==='stalled'&&!reviewExecutionActive(agent)&&!(recentOutputActive(agent)&&!agent.stall_exhausted))||agent.status==='blocked'){
      const recover=document.createElement('button');recover.type='button';recover.textContent='Recover agent';recover.onclick=()=>recoverAgent(agent.id,humanTask(agent,state));actions.append(recover);
    }
    if(session){
      const stop=document.createElement('button');stop.className='stop';stop.type='button';stop.textContent='Stop terminal';stop.disabled=session.status==='stopping';stop.onclick=()=>confirmStopSession(session.id,session.label,task,stage,agent.task);actions.append(stop);
    }else{
      const disconnected=document.createElement('small');disconnected.className='agent-meta';disconnected.textContent='Terminal is not currently connected; task memory remains on the board.';actions.append(disconnected);
    }
    row.append(actions);out.append(row);
  }
  for(const session of visibleSessions.sort((left,right)=>String(left.id||'').localeCompare(String(right.id||'')) )){
    if(representedSessions.has(session.id))continue;
    const row=document.createElement('div');row.className='agent-row session-starting';paintAgentRole(row,agentColorRole(null,session));row.dataset.sessionId=session.id;row.dataset.task=session.task||'';
    const superseded=Boolean(session.superseded_by_agent_id||session.read_only);
    const task=objectiveSummary(session.superseded_task||session.task||(superseded?'Recovered task':'Waiting to attach to a board agent'));
    const stage=superseded?'REPLACED, CLOSING':unmatchedSessionStage(session);
    const note=superseded?`A replacement agent (${session.superseded_by_agent_id||'the new Delivery agent'}) has taken over. This earlier agent is now read-only: it can no longer change the task and is closing. Nothing for you to do.`:unmatchedSessionNote(session);
    row.innerHTML=`<div class="row"><div><strong>${esc(session.label)} — ${esc(task)}</strong><small class="agent-meta">${esc(note)}</small>${sessionColorHtml(session)}</div>${waitingBadge(session)}${badge(stage)}</div>`;
    const actions=document.createElement('div');actions.className='actions';actions.append(viewAgentButton(session));
    const conversation=document.createElement('a');conversation.className='secondary conversation-link';conversation.href=apiPath(`/api/transcripts/${encodeURIComponent(session.id)}`);conversation.target='_blank';conversation.rel='noopener';conversation.textContent='Conversation';actions.append(conversation);
    const stop=document.createElement('button');stop.className='stop';stop.type='button';stop.textContent='Stop terminal';stop.disabled=session.status==='stopping';stop.onclick=()=>confirmStopSession(session.id,session.label,task,stage,session.task);actions.append(stop);
    row.append(actions);out.append(row);
  }
}

// Takes `prefix` ('owner-message', the default, or 'launch' for the Start-a-Delivery-Agent dialog's own
// copy - CTO finding, owner release repair 2026-11-26, requirement 1). Returns nothing; the effect is
// showing or hiding that fieldset's iPhone row and disabling it off a Mac. The iPhone choice only shows
// under Yes, and is greyed with an explanation off a Mac (NMHP itself refuses such a direction either
// way; this is only so the owner is not surprised by that).
function updateMobileIphoneRow(prefix){
  prefix=prefix||'owner-message';
  const yes=el('#'+prefix+'-mobile-yes'),row=el('#'+prefix+'-mobile-iphone-row');
  if(!yes||!row)return;
  row.hidden=!yes.checked;
  // Unknown (lastBoard not loaded yet, e.g. the dialog opened the instant the page did) must never greÿ the box:
  // the server refuses a non-Mac iPhone choice regardless (record_owner_message), so this is graying-for-convenience
  // only, and defaulting it to "disabled" on a fresh page could silently swallow a real click meant for it.
  const macKnown=!!(lastBoard&&lastBoard.state&&Object.prototype.hasOwnProperty.call(lastBoard.state,'host_is_mac'));
  const mac=macKnown?!!lastBoard.state.host_is_mac:true;
  const box=el('#'+prefix+'-mobile-iphone'),note=el('#'+prefix+'-mobile-non-mac');
  if(box){box.disabled=!mac; if(!mac)box.checked=false;}
  row.classList.toggle('disabled',!mac);
  if(note)note.hidden=mac;
}
// Takes the agent to message and the message type ('direction'|'clarification'|'cto_message'); shows
// the composer pre-filled for it (direction only: task kind, split, support plan, and the mobile/iPhone
// choice, defaulted from the last sent answer, the project's remembered one, or a Start-a-Delivery-Agent
// launch choice just made, in that order). Returns nothing; the effect is opening the dialog.
function openOwnerMessageDialog(agentId,type){
  requirementsModifyTask='';
  directionLauncher=false; setAttachmentFields(true); setTaskKindField(type==='direction');
  {const split=el('#owner-message-split');if(split){split.hidden=type!=='direction';el('#owner-message-allow-split').checked=false;}}   // off unless the owner ticks it: the app never splits a task on its own (owner 2026-11-04)
  {const supportPlan=el('#owner-message-support-plan');if(supportPlan){supportPlan.hidden=type!=='direction';el('#owner-message-support-plan-check').checked=!!(lastBoard&&lastBoard.state&&lastBoard.state.project_support_plan&&lastBoard.state.project_support_plan.on);}}
  {const mobile=el('#owner-message-mobile');if(mobile){
    mobile.hidden=type!=='direction';
    const saved=lastSentMobile||(lastBoard&&lastBoard.state&&lastBoard.state.project_mobile)||storedLaunchMobile()||{};
    el('#owner-message-mobile-no').checked=!saved.mobile; el('#owner-message-mobile-yes').checked=!!saved.mobile;
    el('#owner-message-mobile-iphone').checked=!!saved.iphone;
    el('#owner-message-mobile-no').onchange=()=>updateMobileIphoneRow('owner-message'); el('#owner-message-mobile-yes').onchange=()=>updateMobileIphoneRow('owner-message');
    updateMobileIphoneRow();
  }}
  ownerMessageAgentId=agentId; ownerMessageType=type;
  el('#owner-message-title').textContent=type==='direction'?'Give direction to Delivery':type==='cto_message'?'Message the CTO':'Send clarification to Delivery';
  el('#owner-message-help').textContent=type==='direction'?'This message will be sent as one complete owner instruction. Delivery will clarify it before asking you to say go ahead.':type==='cto_message'?'Your message reaches the CTO as one complete message in its terminal. It is saved on the board, so nothing is lost if the CTO is busy or restarts.':'This response is appended to the current or pending task and sent to its Delivery Agent. You can approve the proposal or request changes; the original directive is never replaced.';
  el('#owner-message-submit').textContent=type==='direction'?'Send direction':type==='cto_message'?'Send to the CTO':'Send clarification';
  el('#owner-message-text').value=''; el('#owner-message-directive-file').value=''; el('#owner-message-attachments').value=''; syncDirectionAttachments(); el('#owner-message-error').textContent=''; el('#owner-message-file-status').className=''; el('#owner-message-file-status').textContent='You can use a plain text file (.txt or .md). Its text fills the message box; check it before sending.'; el('#owner-message-submit').disabled=false; updateOwnerMessageCount();
  el('#owner-message-dialog').showModal();
}

// Takes the form submit event; validates the text and, for a direction, the mobile/iPhone choice
// (refuses "Choose iPhone." when Yes is chosen without it). Sends the message (or, with no Delivery
// agent yet, starts the agents first) and closes the dialog. Returns false always, so the browser
// never submits the form itself.
async function submitOwnerMessage(event){
  event.preventDefault();
  const error=el('#owner-message-error'),directiveFile=el('#owner-message-directive-file').files?.[0];
  if(ownerDirectiveLoading){error.textContent='Wait for the directive file to finish loading.';return false;}
  let validated;try{validated=validateOwnerMessageText(el('#owner-message-text').value);}catch(failure){error.textContent=failure.message;return false;}
  const mobileYes=el('#owner-message-mobile-yes'),mobileIphoneBox=el('#owner-message-mobile-iphone');
  const mobileChosen=ownerMessageType==='direction'&&mobileYes&&mobileYes.checked;
  const iphoneChosen=mobileChosen&&mobileIphoneBox&&mobileIphoneBox.checked===true;
  if(mobileChosen&&!iphoneChosen){error.textContent='Choose iPhone.';return false;}
  if(directionLauncher){
    // No Delivery agent exists yet: keep the words, start the three agents with the owner's saved launch settings, then send.
    // 2026-11-08: the board reads the words first, so a pasted terminal screen starts no agent at all.
    try{await call('/api/direction-check',{text:validated.text});}catch(failure){error.textContent=failure.message;return false;}
    const launch=pendingDirectionLaunch;pendingDirectionLaunch=null;
    if(launch){const ok=await start(launch.kind,launch.color,launch.choice);if(!ok){error.textContent='Delivery could not be started; your words are kept in this browser.';}}
    pendingDirectionAttachments=Array.from(el('#owner-message-attachments').files||[]);
    // The saved reference to the wish's files must match what the owner left in the list: a file
    // he removed is never fetched back and sent later (advanceDirectionStart), one he kept still is.
    const wishSource=keptWishAttachmentSource(pendingWishAttachmentSource,pendingDirectionAttachments);
    writePendingDirection({text:validated.text,taskKind:selectedTaskKind(),allowSplit:el('#owner-message-allow-split')?.checked===true,mobile:mobileChosen,iphone:iphoneChosen,savedAt:Date.now(),wishAttachmentSource:wishSource});
    pendingWishAttachmentSource=null;
    try{await call('/api/support-plan',{on:el('#owner-message-support-plan-check')?.checked===true});}catch(failure){/* project-level choice only; the direction itself is still sent */}
    el('#owner-message-dialog').close(); directionLauncher=false;
    await advanceDirectionStart(); return false;
  }
  const form=new FormData(); form.append('message_type',ownerMessageType); form.append('text',validated.text); form.append('task_kind',selectedTaskKind()); if(selectedTaskKind()==='spec')form.append('document_only','1'); form.append('allow_split',el('#owner-message-allow-split')?.checked?'1':''); form.append('mobile',mobileChosen?'1':''); form.append('iphone',iphoneChosen?'1':''); form.append('directive_source',directiveFile?'file':'text'); form.append('directive_filename',directiveFile?.name||'');
  for(const file of Array.from(el('#owner-message-attachments').files||[]))form.append('attachments',file,file.name);
  const submit=el('#owner-message-submit'); submit.disabled=true; error.textContent='';
  try{
    if(requirementsModifyTask){
      const task=requirementsModifyTask;
      await call(`/api/tasks/${encodeURIComponent(task)}/requirements-decision`,{decision:'modify',text:el('#owner-message-text').value});
      requirementsModifyTask='';
    }else{
      if(ownerMessageType==='direction')await call('/api/support-plan',{on:el('#owner-message-support-plan-check')?.checked===true});
      await callMultipart('/api/agents/'+encodeURIComponent(ownerMessageAgentId)+'/owner-message',form);
    }
    el('#owner-message-dialog').close(); el('#notice').textContent=ownerMessageType==='direction'?'Your complete direction was sent to Delivery.':ownerMessageType==='cto_message'?'Your message was sent to the CTO.':'Your clarification and attachments were sent to the current Delivery Agent.';
    if(ownerMessageType==='direction'){
      // The choice just sent must be there the instant the dialog is reopened (owner 2026-11-25), never only
      // from lastBoard: that can still be null on a fresh page (its first populate is the page's own first
      // refresh() tick, which the dialog's very first open can race), and even once loaded it only updates on
      // the next 2s poll (refresh() silently skips when one is already in flight). This page-level variable
      // needs neither.
      lastSentMobile={mobile:mobileChosen,iphone:iphoneChosen};
      await startMissingAgents();
    }else await refresh();
  }catch(failure){error.textContent=failure.message;}
  finally{submit.disabled=false;}
  return false;
}

function renderHarnessActions(state){
  // Backlog #7: one plain line for each thing the harness did by itself.
  const section=el('#harness-actions');
  const lines=Array.isArray(state.harness_actions)?state.harness_actions:[];
  if(!lines.length){section.hidden=true;writeHtml(section,'');return;}
  section.hidden=false;
  writeHtml(section,'<h2>What the harness did for you</h2><ul>'+lines.map(item=>`<li class="${item.kind==='self_heal_gave_up'?'gave-up':''}">${esc(item.message)} <small>${esc(relativeUpdate(item.at))}</small></li>`).join('')+'</ul>');
}

function renderClaudeAuthActions(managed){
  const section=el('#claude-auth-actions');
  const actions=(managed.sessions||[]).filter(item=>item.claude_auth_action);
  section.hidden=!actions.length;
  if(actions.length)el('#sign-in-banner').hidden=true;
  const roles={claude_cto:'CTO',claude_reviewer:'Reviewer'},groups=new Map();
  actions.forEach(item=>{
    const card=item.claude_auth_action,key=JSON.stringify([card.title,card.why,card.instructions]);
    if(!groups.has(key))groups.set(key,{card,who:[]});
    const who=roles[item.kind]||'Delivery agent';
    if(!groups.get(key).who.includes(who))groups.get(key).who.push(who);
  });
  writeHtml(section,actions.length?'<h2>Claude needs your attention</h2>'+[...groups.values()].map(({card,who})=>{
    return `<div class="owner-action"><strong>${esc(card.title)}</strong><p>${esc(card.why)}</p><p>Needed by: ${esc(who.sort().join(', '))}</p><pre>${esc(card.instructions)}</pre><p>After setup, retry the agent from Mission Control.</p></div>`;
  }).join(''):'');
}

function renderMachineLink(machine){
  // The header door to the Test machine window (2026-10-21): always there, with the state in words; unknown or unreadable stays plain.
  const link=el('#project-test-machine');if(!link)return;
  const m=machine||{};
  const who=m.connected&&m.user&&m.address?`${m.user}@${m.address}`:'';
  let text='Test machine';
  if(m.state&&m.state!=='unknown'){
    if(m.usable)text=`Test machine: connected${who?' '+who:''}`;
    else if(m.connected&&m.state==='baseline_incomplete')text='Test machine: agents are setting it up';
    else if(m.connected)text='Test machine: needs you';
    else if(m.request&&m.request.reason)text='Test machine: an agent needs it';
    else text='Test machine: not connected';
  }
  link.textContent=text;
}

function renderMachineCard(machine){
  renderMachineLink(machine);
  // The owner's test machine (2026-10-20): the MANAGER owns this card; it shows whenever the machine needs the owner and clears
  // itself the moment it is connected. The form itself lives in the manager's Projects page (one place that handles the password).
  const section=el('#machine-card');if(!section)return;
  const m=machine||{};
  if(m.connected&&m.state==='baseline_incomplete'){section.hidden=true;writeHtml(section,'');return;}   // the agents are installing tools: nothing for the owner (the header says so), and a reconnect would make their results stale
  const asked=m.request&&m.request.reason;
  const needs=!m.usable&&m.state&&m.state!=='unknown'&&(asked||(m.connected&&m.state!=='baseline_incomplete')||m.state==='damaged');
  if(!needs){section.hidden=true;writeHtml(section,'');return;}
  const where=m.connected?`${esc(m.user)}@${esc(m.address)}`:'';
  const head=asked&&!m.connected?'An agent needs the test machine':m.connected?`The test machine ${where} needs you`:'The test machine needs you';
  const why=asked?`${esc(m.request.by||'An agent')} said: ${esc(m.request.reason)}`:esc(m.cause_text||m.message||'');
  const link=machineManagerRoot&&machineProjectId?`<a style="display:inline-block;padding:9px 16px;border-radius:9px;background:#1d4fd8;color:#fff;font-weight:700;text-decoration:none" href="${esc(machineManagerRoot)}/?machine=${encodeURIComponent(machineProjectId)}" data-machine-connect="1">${m.connected?'Enter the password again':'Connect the test machine'}</a>`:'<small>Open this project from the Projects page to connect the machine.</small>';
  const recovering=(m.recovering||[]).length?`<small>Recovering ${(m.recovering||[]).length} request(s) that used the old connection.</small>`:'';
  section.hidden=false;
  writeHtml(section,`<h2>${head}</h2><div class="owner-action"><strong>${m.connected?'Enter the password again':'Enter the machine\u2019s address, account and password once'}</strong><p>${why}</p><p>Everything that does not need the machine keeps going while this waits. The password is used for one connection and forgotten.</p><div class="actions">${link}</div>${recovering}${machineManagerRoot?`<p><small><a href="${esc(machineManagerRoot)}/?page=help#help-windows-vm">How to create the Windows test machine, and why</a></small></p>`:''}</div>`);
}

function renderOwnerActions(state){
  const section=el('#owner-actions');
  const open=Object.values(state.owner_actions||{}).filter(item=>item.status==='open').sort((a,b)=>(b.blocked?1:0)-(a.blocked?1:0)||String(a.recorded_at).localeCompare(String(b.recorded_at)));   // a blocked card first
  if(!open.length){section.hidden=true;writeHtml(section,'');return;}
  section.hidden=false;
  writeHtml(section,`<h2>${open.length===1?'One thing the CTO needs you to do':`${open.length} things the CTO needs you to do`}</h2>`+open.map(item=>{
    const id=esc(JSON.stringify(item.id));
    const command=item.command?`<pre id="command-${esc(item.id)}">${esc(item.command)}</pre><div class="actions"><button type="button" onclick="copyOwnerActionCommand(${id})">Copy</button><small>Paste it into Terminal and press Return.</small></div>`:'';
    const loc=item.location&&Array.isArray(item.location.urls)?item.location:null;const locLine=loc?`<small data-card-location="${esc(item.id)}">Checked by the board ${esc(String(loc.checked_at||'').slice(11,16))} UTC: ${loc.urls.map(u=>`${esc(u.url)} — ${esc(u.verdict==='owner'?'the owner\'s instance':u.reason)}`).join('; ')}${loc.verified_how?`. CTO: ${esc(loc.verified_how)}`:''}</small>`:'';
    const links=Array.isArray(item.links)?item.links:[];const cardLinks=links.length?`<div class="card-links">${links.map(link=>link.available===false?`<span class="unavailable">${esc(link.label)}: cannot be shown (${esc(link.reason||'')})</span>`:`<a href="${esc(apiPath(link.url))}" target="_blank" rel="noopener" data-card-link="${esc(item.id)}">${esc(link.label)}</a>`).join('')}${item.links_note?`<small>${esc(item.links_note)}</small>`:''}</div>`:'';
    // A blocked card (owner 2026-11-05): nobody is left to solve it, so it is red, announced, and shows Problem / What to do on two lines.
    // 2026-11-08: a card may carry the owner's choices (Try once more / Give up on a part the harness stopped repairing).
    const choices=Array.isArray(item.choices)&&item.choices.length?`<div class="actions" data-card-choices="${esc(item.id)}">${item.choices.map(choice=>`<button type="button" onclick="chooseOwnerAction(${id},${esc(JSON.stringify(choice))})">${esc(choice)}</button>`).join('')}</div>`:'';
    // accept-after-repair R8: the open findings of the failed review, each the owner may close ("Does not apply")
    const findings=findingsHtml(item.task,item.findings)+(item.choice_kind==='screen_approval'?screensButtonHtml(item.task,{manifest:item.screens||[]},'approval'):'');
    return `<div class="owner-action${item.blocked?' blocked':''}"${item.blocked?' role="alert"':''} data-action-id="${esc(item.id)}"><strong>${esc(item.title)}</strong>${item.why?`<p>${esc(item.why)}</p>`:''}${locLine}${cardLinks}${command}${findings}${choices}<small>${esc(relativeUpdate(item.recorded_at))}${item.task?` · ${esc(item.task)}`:''}${item.clears_when?`. ${esc(item.clears_when)}`:''}.</small></div>`;
  }).join(''));
}

function findingsHtml(task,findings){
  // the owner's decision on a finding (2026-11-08, "i need a way to impose my will"): one click closes an ordinary finding; a finding the
  // reviewer tagged safety, data-loss or leak asks for his own sentence, recorded verbatim
  if(!task||!Array.isArray(findings)||!findings.length)return '';
  const rows=findings.map(f=>{
    const tag=f.harm_tag?`<span class="mc-pill bad">${esc(f.harm_tag)}</span> `:'';
    const button=f.closable_by_click
      ?`<button type="button" class="secondary" data-finding-close onclick="closeFinding(${esc(JSON.stringify(task))},${esc(JSON.stringify(f.request_id))},${esc(JSON.stringify(f.id))},false)">Does not apply — close it</button>`
      :`<button type="button" class="secondary" data-finding-close onclick="closeFinding(${esc(JSON.stringify(task))},${esc(JSON.stringify(f.request_id))},${esc(JSON.stringify(f.id))},true)">Close it with my own words</button>`;
    return `<li data-finding="${esc(f.id)}">${tag}<strong>${esc(f.id)}</strong> ${esc(f.summary)} ${button}</li>`;
  }).join('');
  return `<div class="mc-findings" data-task-findings="${esc(task)}"><strong>The reviewer's open findings</strong><ul>${rows}</ul></div>`;
}

async function closeFinding(task,requestId,findingId,needsWords){
  let words='';
  if(needsWords){
    words=prompt(`Finding ${findingId} is marked as a safety, data-loss or leak problem. Write your decision in a sentence of your own; it is recorded in your words.`)||'';
    if(!words.trim())return;
  }
  const buttons=document.querySelectorAll('[data-finding-close]');buttons.forEach(b=>{b.disabled=true;});
  try{const result=await call(`/api/tasks/${encodeURIComponent(task)}/findings/${encodeURIComponent(requestId)}/${encodeURIComponent(findingId)}/close`,{words});if(result&&result.message){el('#notice').textContent=result.message;}await refresh();}
  catch(error){buttons.forEach(b=>{b.disabled=false;});alert(error.message||String(error));}
}

async function chooseOwnerAction(actionId,choice){
  const card=document.querySelector(`[data-card-choices="${CSS.escape(actionId)}"]`);
  if(card)card.querySelectorAll('button').forEach(button=>{button.disabled=true;});
  try{const result=await call(`/api/owner-actions/${encodeURIComponent(actionId)}/choose`,{choice});if(result&&result.message){el('#notice').textContent=result.message;}await refresh();}
  catch(error){if(card)card.querySelectorAll('button').forEach(button=>{button.disabled=false;});alert(error.message||String(error));}
}

async function copyOwnerActionCommand(actionId){
  const node=document.getElementById('command-'+actionId),button=node?.parentElement?.querySelector('button');
  if(!node)return;
  const text=node.textContent;
  let copied=false,selected=false;
  try{await navigator.clipboard.writeText(text);copied=true;}
  catch(error){
    // No clipboard permission: select the command so one keystroke copies it.
    try{const range=document.createRange();range.selectNodeContents(node);const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);selected=true;copied=document.execCommand('copy');if(copied)selection.removeAllRanges();}catch(fallbackError){copied=false;}
  }
  if(button){button.textContent=copied?'Copied':selected?'Selected — press ⌘C':'Copy failed; select it by hand';setTimeout(()=>{button.textContent='Copy';},4000);}
}

function agentReachText(agent){
  // What each role's sandbox allows, in the owner's words (defect #16: agents
  // filed findings against each other for limits nobody could see).
  if(agent.role==='cto')return'The project folders, the project data folder and temp space, and the board. Not the rest of your home folder, not the Application Support folder in your home Library, and it reuses checks the app already recorded when it cannot repeat them itself. Anything that needs your help appears above as a card.';
  if(agent.role==='qa')return'A temporary copy of the project for the review, the project data folder and temp space; the workspace\'s node_modules is linked in so builds need no network. Not the rest of your home folder or the Application Support folder in your home Library.';
  return'A separate working copy of the project for this task, the project data folder and temp space. Not the rest of your home folder or your Library folder. A check that needs more is handed to the CTO, who shows it above as a card for you.';
}

function showAgentStatus(agentId){
  const agent=lastBoard?.state?.agents?.[agentId];
  if(!agent)return;
  const state=lastBoard.state||{},contracts=lastBoard.contracts||{},wording=agentStatusSummary(agent,state,contracts),needsOwner=agent.task==='AWAITING_OWNER_DIRECTION',directionSent=Boolean((state.owner_directions||{})[agent.session_id]?.text);
  el('#status-dialog-title').textContent=(agent.display_name||agent.role)+' status';
  const ledger=agentChecklistHtml(lastBoard?.agent_checklists?.[agent.id]);
  const ownerAction=needsOwner?(directionSent?'Use Respond to Delivery to approve the proposal or request changes.':'Use Give direction beside this agent in Mission Control.'):(wording.ownerAction||'None.');
  el('#status-dialog-body').innerHTML=`<dl><dt>Current situation</dt><dd>${esc(wording.summary)}</dd><dt>Task</dt><dd>${esc(humanTask(agent,state))}</dd><dt>Current stage</dt><dd>${esc(humanStage(agent,state,contracts))}</dd><dt>Last update</dt><dd>${esc(relativeUpdate(agent.last_status_at))}</dd><dt>What happens next</dt><dd>${esc(wording.next.replace(/\s*(USER|Your) ACTION:\s*None\.?/i,''))}</dd><dt>Your action</dt><dd>${esc(ownerAction)}</dd><dt>Can reach</dt><dd>${esc(agentReachText(agent))}</dd></dl>${agent.role==='cto'?ctoTaskRowsHtml(state,contracts):ledger}`;
  const dialog=el('#status-dialog'),title=el('#status-dialog-title');
  dialog.showModal();
  title.focus?.({preventScroll:true});
  dialog.scrollTop=0;
}

function queue(state){commitList(el('#queue'),stage=>queueInto(stage,state));}
function queueInto(out,state){
  const items=Object.values(state.qa_requests||{}).filter(item=>['authoring','open','reserved','claimed','suspended'].includes(item.status));
  out.replaceChildren();
  if(!items.length){out.innerHTML='<div class="empty">No review is waiting right now.</div>';return;}
  for(const item of items.sort((left,right)=>String(left.requested_at).localeCompare(String(right.requested_at)))){
    const row=document.createElement('div');row.className='queue';
    const label=item.phase==='final_acceptance'?'Final acceptance':item.phase==='subtask_acceptance'?'Subtask acceptance':'Chunk review';
    const scope=item.subtask?`${objectiveSummary(item.subtask)}${item.phase==='chunk'?' · '+objectiveSummary(item.chunk):''}`:(item.chunk||'Complete task');
    const queueStatus=item.status==='suspended'?'PAUSED — REVIEWER PRESERVED':item.status==='claimed'?'REVIEW EXECUTING':item.status==='reserved'&&item.delivery_state==='executing'?'REVIEWER AUTHORING WHILE DELIVERY TESTS':item.status==='reserved'?'REVIEWER PREPARING CHALLENGE LEDGER':item.status==='authoring'&&item.routed_to?'AUTHORING ROUTED — RESERVE NOW':item.status==='authoring'?'DELIVERY TESTING — REVIEW READY':item.routed_to?'ROUTED — RESERVE NOW':'WAITING FOR REVIEWER';
    row.innerHTML=`<div class="row"><strong>${esc(label+' — '+objectiveSummary(item.task))}</strong>${badge(queueStatus)}</div><small>${esc(scope)}</small>`;
    out.append(row);
  }
}

function terminalDetails(session,state,contracts){
  if(session.superseded_by_agent_id||session.read_only)return{task:objectiveSummary(session.superseded_task||session.task||'Recovered task'),stage:'REPLACED, CLOSING',summary:`Read-only predecessor superseded by ${session.superseded_by_agent_id||'the replacement Delivery Agent'}. It cannot change the task and is being stopped.`};
  const agents=Object.values(state.agents||{});
  const agent=agents.find(item=>item.session_id===session.id);
  if(!agent)return{task:session.task?objectiveSummary(session.task):'Waiting to attach',stage:unmatchedSessionStage(session),summary:session.reason||unmatchedSessionNote(session)};
  const stage=humanStage(agent,state,contracts);
  const summary=agentStatusSummary(agent,state,contracts).summary;
  return{task:humanTask(agent,state),stage,summary};
}

function sessions(items,state,contracts){commitList(el('#sessions'),stage=>sessionsInto(stage,items,state,contracts));}
function sessionsInto(out,items,state,contracts){
  const live=items.filter(sessionIsVisibleTerminal);
  out.replaceChildren();
  if(!live.length){out.innerHTML='<div class="empty">No live CLI sessions.</div>';return;}
  for(const session of live){
    const details=terminalDetails(session,state,contracts);
    const row=document.createElement('div');row.className='session';row.dataset.sessionId=session.id;row.dataset.task=details.task;
    if(session.color_hex){row.style=row.style||{};row.style.borderLeft=`6px solid ${session.color_hex}`;row.style.paddingLeft='10px';}
    const colorNote=sessionColorHtml(session);
    const label=document.createElement('div');label.innerHTML=`<strong>${esc(session.label)} — ${esc(details.task)}</strong>${badge(details.stage)}<small>${esc(details.summary)}</small>${colorNote}`;
    const stop=document.createElement('button');stop.className='stop';stop.textContent='Stop';stop.disabled=session.status==='stopping';stop.dataset.sessionId=session.id;stop.dataset.task=details.task;stop.onclick=()=>confirmStopSession(session.id,session.label,details.task,details.stage);
    const actions=document.createElement("div");actions.className="actions";actions.append(viewAgentButton(session),stop);row.append(label,actions);out.append(row);
  }
}

async function confirmStopSession(id,label,task,stage,taskId){
  // 2026-09-27: an accepted task is finished work in main; stopping its
  // Delivery only closes the terminal and removes nothing. `task` is the
  // display name; the board keys decisions by the task id.
  const boardState=lastBoard?.state||{};
  const boundTask=taskId||Object.values(boardState.agents||{}).find(agent=>agent.session_id===id)?.task||task;
  const acceptedTask=(boardState.accepted_tasks||[]).includes(boundTask)||(boardState.release_decisions||{})[boundTask]?.decision==='accepted';
  const approved=window.confirm(acceptedTask
    ?`Stop ${label} for “${task}”?\n\nThis task is accepted and already in main. Stopping only closes the Delivery terminal; nothing is removed.`
    :`Stop ${label} for “${task}”?\n\nCurrent stage: ${STATUS_WORDS[stage]||stage}\n\nThis closes the agent. The task is kept with all its work — start a new agent to carry on. To abandon the task instead, use Cancel task on the task.`);
  if(!approved)return false;
  try{
    const result=await call('/api/sessions/'+encodeURIComponent(id)+'/stop');
    const accepted=acceptedTask||(result?.cleanup?.accepted_tasks||[]).length>0;
    el('#notice').textContent=accepted?'Task accepted, Dev agent stopped.':(result?.cleanup?.kept_tasks||[]).length?'Agent stopped. The task is kept — start a new agent to carry on.':`Agent stopped — ${label}, ${task}.`;
    await refresh();
    return true;
  }catch(error){el('#notice').textContent='Could not stop session: '+error.message;return false;}
}

async function stopAllAgents(){
  const approved=window.confirm('Stop all agents?\n\nEvery live terminal will stop. Every task is kept with all its work — start new agents to carry on. Nothing is removed.');
  if(!approved)return false;
  try{
    const result=await call('/api/sessions/stop-all',{});
    el('#notice').textContent=`Stopped ${result.stopped_sessions||0} terminals. Every task is kept — start a new agent to carry on.`;
    await refresh();
    return true;
  }catch(error){el('#notice').textContent='Could not stop all agents: '+error.message;return false;}
}

async function recoverAgent(agentId,task){
  try{
    await call('/api/agents/'+encodeURIComponent(agentId)+'/recover');
    el('#notice').textContent=`Recovery requested for ${task}. The task memory and next action were preserved.`;
    await refresh();
  }catch(error){el('#notice').textContent='Could not recover agent: '+error.message;}
}

let helperAgentsSwitchSaving=false;
function renderHelperAgentsSwitch(state){
  const box=el('#helper-agents-switch');
  if(!box||helperAgentsSwitchSaving)return;
  box.checked=(state.project_helper_agents||{}).on!==false;
}
(function initHelperAgentsSwitch(){
  if(typeof document==='undefined')return;   // the page-script tests run these declarations under node without a page
  const box=el('#helper-agents-switch');
  if(!box)return;
  box.addEventListener('change',async()=>{
    const notice=el('#helper-agents-notice'),on=box.checked;
    helperAgentsSwitchSaving=true;
    try{
      const reply=await fetch(apiPath('/api/helper-agents-switch'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({on})});
      if(!reply.ok)throw new Error('not saved');
      if(notice)notice.textContent=on?'Helper agents are on. The agents are told at their next look at the board.':'Helper agents are off. The agents are told at their next look at the board and then work alone.';
    }catch(error){
      box.checked=!on;
      if(notice)notice.textContent='Could not save that change; try again.';
    }finally{
      helperAgentsSwitchSaving=false;
    }
  });
})();
let skillLibrarySwitchSaving=false;
function renderSkillLibrarySwitch(state){
  const box=el('#skill-library-switch');
  if(!box||skillLibrarySwitchSaving)return;
  box.checked=(state.project_skill_library||{}).on!==false;
}
(function initSkillLibrarySwitch(){
  if(typeof document==='undefined')return;   // the page-script tests run these declarations under node without a page
  const box=el('#skill-library-switch');
  if(!box)return;
  box.addEventListener('change',async()=>{
    const notice=el('#skill-library-notice'),on=box.checked;
    skillLibrarySwitchSaving=true;
    try{
      await fetch(apiPath('/api/skill-library-switch'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({on})});
      if(notice)notice.textContent=on?'The skill library is on for your next proposed task.':'The skill library is off for your next proposed task; a task already agreed keeps its list.';
    }catch(error){
      box.checked=!on;
      if(notice)notice.textContent='Could not save that change; try again.';
    }finally{
      skillLibrarySwitchSaving=false;
    }
  });
})();
function render(data,managed){
  lastManaged=managed;
  const pausedNow=['paused','resuming'].includes((data.state||{}).project_pause?.status);
  if(pausedNow!==renderWasPaused){layoutEpoch+=1;renderWasPaused=pausedNow;}   // pausing or resuming re-renders every box once, so controls recover
  const writesBefore=domWrites;
  const state=data.state||{},contracts=data.contracts||{},agents=Object.values(state.agents||{}),reviews=Object.values(state.qa_requests||{});
  applyRoleColors(data.role_colors);
  const projectPaused=['paused','resuming'].includes(state.project_pause?.status);
  state.live_tasks=Array.isArray(data.live_tasks)?[...data.live_tasks]:[];
  state.in_scope_findings=Array.isArray(data.in_scope_findings)?[...data.in_scope_findings]:[];
  lastBoard=data;
  writeText(el('#project'),data.path||'Local project');
  writeText(el('#project-cost'),(state.project_cost||{}).line||'');
  writeText(el('#updated'),'Updated '+new Date(data.updated).toLocaleTimeString());
  writeText(el('#active'),agents.filter(agent=>agent.active).length);
  writeText(el('#open'),reviews.filter(review=>['authoring','open'].includes(review.status)).length);
  writeText(el('#claimed'),reviews.filter(review=>review.status==='claimed').length);
  const liveTasks=new Set(data.live_tasks||[]);
  writeText(el('#passed'),reviews.filter(review=>review.status==='passed'&&liveTasks.has(review.task)).length);
  renderOwnerActions(state);
  renderSkillLibrarySwitch(state);
  renderHelperAgentsSwitch(state);
  maybeOpenSpecQuestions(state);
  renderStory(data.story);
  renderStrip(data.story);
  renderTimeline(data.story);
  renderProof(data.story);
  renderMachineCard(data.test_machine);
  renderWishList(state.project_wishes);
  renderHarnessActions(state);
  const unresponsive=agents.filter(agent=>agent.active&&agent.role==='cto'&&agent.recovery_state==='unresponsive');
  const stalled=agents.filter(agent=>agent.active&&agent.liveness==='stalled'&&!reviewExecutionActive(agent)&&!(recentOutputActive(agent)&&!agent.stall_exhausted)&&agent.recovery_state!=='reset_requested'&&agent.recovery_state!=='unresponsive');
  const attentionHtml=unresponsive.length?`<h2>CTO is not responding - it may need /login</h2><p><strong>Your action:</strong> open the CTO terminal window. If it shows a login prompt, run <code>/login</code> and sign in; the CTO picks up where it left off once it checks the board again. Automatic wake-ups are paused until then.</p>`
  :stalled.length?`<h2>Automation recovery in progress</h2><p><strong>Your action: none.</strong> ${esc(stalled.map(agent=>`${agent.display_name||agent.role} for ${humanTask(agent,state)}`).join(', '))} stopped checking the board. The harness must recover the saved work.</p>`
  :'<h2>What you need to do</h2><p>Nothing while Delivery, independent review, or CTO release checks are in progress. The viewer will explicitly say <strong>READY FOR YOUR TEST</strong> when the exact tested version is clean and pushed to main.</p>';
  writeHtml(el('#attention'),attentionHtml);
  el('#attention').classList.toggle('blocked',unresponsive.length>0);   // a CTO that answers nobody is a red warning (owner 2026-11-05)
  tasks(state,contracts,data.owner_directions||{},data.live_tasks,data.in_scope_findings||[],data.requirement_confirmations||{});
  renderSignInBanner(state);
  renderDecisionBanner(state);
  renderAgentQuestions(state);
  currentHistoryVersion=String(data.history_version||'');
  if(historyLoaded&&historyLoadedAtVersion!==currentHistoryVersion)loadHistory(true);
  renderWaiting(managed.sessions||[]);
  renderLimitNotice(managed.sessions||[]);
  keepAttempts(el('#agents'),()=>openAgents(state,contracts,managed.sessions||[]));
  queue(state);
  if(domWrites!==writesBefore||layoutDirty){fitTaskScroller();layoutDirty=false;}
  const counts=managed.active_counts||{};
  const limits=managed.limits||{codex_delivery:2,claude_reviewer:2,claude_cto:1};
  const configured=managed.agent_settings||{};
  const launchButtons=[
    ['#codex','codex_delivery','CODEX CLI · Delivery Agent'],
    ['#claude','claude_reviewer','CLAUDE CLI · Reviewer'],
    ['#cto','claude_cto','CTO (CLAUDE)'],
  ];
  for(const [selector,kind,label] of launchButtons){
    const button=el(selector), active=Number(counts[kind]||0), limit=Number(limits[kind]||0);
    const role=kind==='codex_delivery'?'delivery':kind==='claude_reviewer'?'reviewer':'cto', setting=configured[role]||{}, provider=(managed.providers&&managed.providers[setting.provider]&&managed.providers[setting.provider].short)||(setting.provider==='claude'?'Claude':setting.provider==='gemini'?'Gemini':'Codex'), model=setting.model||'default model', effort=setting.effort==='xhigh'?'extra high':(setting.effort||'high');
    button.textContent=`${provider} · ${model} · ${role==='reviewer'?'Reviewer':role==='cto'?'CTO':'Delivery'} · ${effort} (${active}/${limit})`;
    button.disabled=active>=limit;
    button.title=active>=limit?`Limit reached: ${active} of ${limit} active. Stop one before starting another.`:`Start a visible ${provider} ${role==='reviewer'?'Reviewer':role==='cto'?'CTO':'Delivery Agent'} session (${active} of ${limit} active).`;
  }
  const staged=(managed.sessions||[]).filter(item=>item.status==='launching'&&!item.resume_launch_requested_at&&item.resume_offer==='relaunch');
  const relaunch=el('#relaunch-preserved');
  if(relaunch){
    relaunch.hidden=staged.length===0;
    relaunch.textContent=`Relaunch ${staged.length} preserved agent${staged.length===1?'':'s'}`;
    relaunch.dataset.sessions=staged.map(item=>item.id).join(',');
  }
  const activeTotal=Object.values(counts).reduce((total,value)=>total+Number(value||0),0);
  el('#stop-all').disabled=activeTotal===0;
  el('#stop-all').title=activeTotal?`Stop ${activeTotal} live terminal${activeTotal===1?'':'s'}. Every task is kept.`:'No live terminals to stop.';
  const giveDirection=el('#give-direction');
  if(giveDirection){giveDirection.hidden=Number(counts.codex_delivery||0)>0&&!readPendingDirection();giveDirection.disabled=false;}
  document.body.classList.toggle('project-paused',projectPaused);
  el('#paused-banner').hidden=!projectPaused;
  if(projectPaused){
    document.querySelectorAll('button').forEach(button=>{
      if((button.dataset&&(button.dataset.copyKey||button.dataset.mcKeep))||button.id==='give-direction'||button.id==='direction-discard'||(directionLauncher&&el('#owner-message-dialog').contains(button)))return;   // saving a direction while paused only keeps the words; nothing starts until Resume
      button.disabled=true;
      button.title='Unavailable while this project is paused. Resume the project to make changes.';
    });
  }
  applyChatAvailability(managed.project_chat,projectPaused);
  advanceDirectionStart();
}


// ---- Write-specs question card (write-specs-technical-chapters): one combined round of
// generic, conditional and app-specific questions Delivery's own propose-spec-questions call
// fills in, shown once per task until the owner presses Continue. ----
let specQuestionsTask='',specQuestionsAnswered=false;
function maybeOpenSpecQuestions(state){
  const proposals=state.spec_questions||{},answers=state.spec_answers||{};
  const task=Object.keys(proposals).find(name=>!answers[name]);
  if(!task){specQuestionsAnswered=false;return;}
  if(task===specQuestionsTask&&specQuestionsAnswered)return;   // this tab already submitted it; wait for the board to catch up
  const dialog=el('#spec-questions-dialog');
  if(!dialog||dialog.open)return;
  specQuestionsTask=task;specQuestionsAnswered=false;
  const proposal=proposals[task]||{};
  const appContainer=el('#spec-questions-app');
  appContainer.innerHTML=(proposal.app_questions||[]).map((question,index)=>
    `<fieldset class="spec-question"><legend>${esc(question.text)}</legend>`+
    question.options.map(option=>`<label><input type="checkbox" name="q${index}" value="${esc(option)}"> ${esc(option)}</label>`).join('')+
    `</fieldset>`,
  ).join('');
  el('#spec-question-existing-data').hidden=!proposal.include_existing_data;
  el('#spec-question-data-loss').hidden=!proposal.include_data_loss;
  el('#spec-question-data-loss-window').hidden=!proposal.include_data_loss;
  el('#spec-question-concurrency').hidden=true;
  // Every answer allows more than one choice (owner 2026-11-10): "not Just me" means any OTHER box is checked
  // too, not merely that "Just me" itself is unchecked. Set on the dialog, not on the page's top level.
  dialog.onchange=event=>{
    if(event.target&&event.target.name==='who_uses'){
      const checked=[...dialog.querySelectorAll('input[name="who_uses"]:checked')].map(input=>input.value);
      el('#spec-question-concurrency').hidden=checked.every(value=>value==='Just me');
    }
  };
  el('#spec-questions-error').textContent='';
  dialog.showModal();
}
async function submitSpecQuestions(event){
  event.preventDefault();
  const form=el('#spec-questions-form'),answers={};
  for(const input of form.querySelectorAll('input[type="checkbox"]:checked')){
    (answers[input.name]||(answers[input.name]=[])).push(input.value);
  }
  const error=el('#spec-questions-error'),submit=el('#spec-questions-continue');
  submit.disabled=true;error.textContent='';
  try{
    await call(`/api/tasks/${encodeURIComponent(specQuestionsTask)}/spec-answers`,answers);
    specQuestionsAnswered=true;
    el('#spec-questions-dialog').close();
  }catch(failure){error.textContent=failure.message;}
  finally{submit.disabled=false;}
  return false;
}


// ---- Mission Control story (2026-10-27): the Now section, the agent strip and the tabs. Every sentence comes from harness/story.py
// through the dashboard's `story`; the page only draws it (escaped) and wires the buttons to the routes that already exist. ----
let mcTab='story',mcStartLinkDone=false;
const mcTabs=['story','advanced','wish'];
function showTab(name,focus){
  mcTab=mcTabs.includes(name)?name:'story';
  for(const id of mcTabs){
    const panel=el('#tab-'+id),button=el('#tab-'+id+'-btn');
    if(panel)panel.hidden=id!==mcTab;
    if(button){button.setAttribute('aria-selected',id===mcTab?'true':'false');button.tabIndex=id===mcTab?0:-1;}
  }
  try{sessionStorage.setItem('nmhp-mc-tab',mcTab);}catch(error){}
  if(focus){const button=el('#tab-'+mcTab+'-btn');if(button)button.focus();}
  layoutDirty=true;
}
function wireTabs(){
  const list=el('#mc-tablist');if(!list)return;
  list.addEventListener('click',event=>{const button=event.target.closest('[data-mc-tab]');if(button)showTab(button.dataset.mcTab,false);});
  list.addEventListener('keydown',event=>{
    const order=mcTabs,at=order.indexOf(mcTab);
    const target=event.key==='ArrowRight'?order[(at+1)%order.length]:event.key==='ArrowLeft'?order[(at+order.length-1)%order.length]:event.key==='Home'?order[0]:event.key==='End'?order[order.length-1]:'';
    if(target){event.preventDefault();showTab(target,true);}
  });
  const proofLink=el('#story-now');
  if(proofLink)proofLink.addEventListener('click',event=>{if(event.target.closest('[data-mc-goto]')){showTab(event.target.closest('[data-mc-goto]').dataset.mcGoto,true);}});
  let remembered='story';try{remembered=sessionStorage.getItem('nmhp-mc-tab')||'story';}catch(error){}
  showTab(['#history','#project-chat','#tasks','#start-direction'].includes(location.hash)?'story':remembered,false);
  if(location.hash==='#history'&&el('#history'))el('#history').open=true;
}
// ---- Wish list (task build-wish-list, SPEC.md): a plain per-project list of the owner's own
// ideas, drawn from state.project_wishes and kept entirely by the existing /api/wishes* routes.
// No client-side state of its own beyond an in-progress drag or edit, which refresh() replaces. ----
function renderWishList(wishes){
  const list=el('#wish-list-items');if(!list)return;
  const items=Array.isArray(wishes)?wishes:[];
  lastWishes=items;
  list.innerHTML=items.map((wish,index)=>{
    // Owner repair 2026-11-11 round 4: "we do not show the attachments [on the collapsed row].
    // only when we press edit we see all" — the row shows only the short title; the full
    // description and the attachment list are in the Edit dialog only (openWishDialog below).
    const id=esc(wish.id),done=Boolean(wish.done);
    const title=esc(wish.title||wish.text.slice(0,80));
    let added='';try{added=new Date(wish.added_at).toLocaleDateString();}catch(error){}
    return `<li class="wish-item${done?' wish-done':''}" draggable="true" data-wish-id="${id}">`+
      `<span class="wish-handle" aria-hidden="true" title="Drag to reorder">&#8942;&#8942;</span>`+
      `<span class="wish-number">${index+1}.</span>`+
      `<span class="wish-text">${title}</span><small class="wish-date">${esc(added)}</small>`+
      `<button type="button" class="secondary wish-edit" data-wish-id="${id}">Edit</button>`+
      `<button type="button" class="secondary wish-done-toggle" data-wish-id="${id}">${done?'Un-done':'Done'}</button>`+
      `<button type="button" class="secondary wish-build" data-wish-id="${id}">Build this</button>`+
      `<button type="button" class="stop wish-remove" data-wish-id="${id}">Remove</button></li>`;
  }).join('');
}
async function buildThisWish(wish){
  // The existing Give direction composer, reused exactly as the owner's own "Give direction"
  // button opens it (R4): a wish never sends anything by itself, only pre-fills the box.
  // Review finding: when no Delivery agent is running yet, openDirectionStart() shows the
  // provider/color launcher first and returns immediately; the composer is only filled in
  // later, when openDirectionStart(true) re-runs after that choice. pendingWishBuildText
  // survives across that gap and is read (then cleared) exactly where the box is filled, in
  // both the immediate and the launcher-deferred case, without touching the launcher's own
  // provider/color choice (writing straight into the persisted-direction storage instead would
  // have skipped that choice, since its own presence is what the launcher checks to decide
  // whether to ask).
  // Owner repair round 10 (Reviewer S-008): a wish attachment that could not be fetched here
  // used to be silently left out, so Send still went out and reported success with only the
  // files that happened to work — exactly the silent partial send the owner's own stop-the-send
  // rule (round 9) forbids. Every attachment is fetched below BEFORE anything is set; on any
  // failure nothing is set and Give direction is never opened, so there is nothing partial to
  // send. pendingWishBuildText is set only once every fetch has already succeeded, so a stale
  // wish is never left pre-filled for some later, unrelated "Give direction" click either.
  const attachments=Array.isArray(wish.attachments)?wish.attachments:[];
  const files=[];
  for(const item of attachments){
    let response;
    try{response=await fetch(apiPath(`/api/wishes/${encodeURIComponent(wish.id)}/attachments/${encodeURIComponent(item.attachment_id)}`));}
    catch(error){response=null;}
    if(!response||!response.ok){
      el('#notice').textContent=`Could not fetch the attachment ${item.display_name}; Build this was not opened and nothing was sent.`;
      return;
    }
    const blob=await response.blob();
    files.push(new File([blob],item.display_name,{type:item.content_type||'application/octet-stream'}));
  }
  pendingWishBuildText=wish.text||'';
  // Owner repair 2026-11-11 round 4: "the attachments are not passed. They should be passed as
  // Separate supporting documents or screenshots" — fetched above (before the launcher's own
  // async gap, same reasoning as the text) and consumed, once, at the same place the text is
  // filled in, purely so the owner sees them in the composer before Send.
  // Owner repair round 8: that in-memory copy alone is not enough — on the no-agent path the
  // owner may wait (or reload) for longer than a live File list survives, while the saved
  // *text* keeps going through writePendingDirection's own localStorage round trip. So this also
  // records a small, JSON-safe reference (the wish and attachment ids, not their bytes) that
  // rides along inside that same persisted direction; the real send re-fetches fresh bytes from
  // it if the in-memory copy is gone (see advanceDirectionStart), the files themselves being
  // already durably stored under this wish regardless of what happens to this tab.
  pendingWishAttachmentSource=attachments.length
    ?{wishId:wish.id,attachments:attachments.map(item=>({id:item.attachment_id,name:item.display_name}))}
    :null;
  pendingWishBuildAttachments=files;
  openDirectionStart();
}
function keptWishAttachmentSource(source,files){
  if(!source)return null;
  const names=files.map(file=>file.name);
  const kept=(source.attachments||[]).filter(item=>{const at=names.indexOf(item.name);if(at<0)return false;names.splice(at,1);return true;});
  return kept.length?{wishId:source.wishId,attachments:kept}:null;
}
async function fetchWishAttachmentFiles(source){
  // Rebuilds the File list from a persisted wishAttachmentSource reference (see buildThisWish),
  // used when the in-memory pendingDirectionAttachments copy did not survive (a reload, or a
  // long wait past this tab's own lifetime) to the moment the direction actually gets sent.
  // Owner repair round 9: a file that cannot be fetched here must stop the send with a plain
  // message, not go out silently without it — advanceDirectionStart's own catch already does
  // that (the direction stays saved, nothing is lost) as long as this throws instead of skipping.
  const files=[];
  if(!source)return files;
  for(const item of source.attachments||[]){
    let response;
    try{response=await fetch(apiPath(`/api/wishes/${encodeURIComponent(source.wishId)}/attachments/${encodeURIComponent(item.id)}`));}
    catch(error){throw new Error(`could not fetch the attachment ${item.name}`);}
    if(!response.ok)throw new Error(`could not fetch the attachment ${item.name}`);
    const blob=await response.blob();
    files.push(new File([blob],item.name,{type:blob.type||'application/octet-stream'}));
  }
  return files;
}
async function wishAction(path,body){
  const error=el('#wish-error');error.textContent='';
  try{await call(path,body||{});await refresh();}
  catch(failure){error.textContent=failure.message;}
}
function updateWishAddCount(){
  const count=el('#wish-add-count');if(!count)return;
  const length=el('#wish-add-text').value.length;
  count.textContent=`${length.toLocaleString()} characters.`;count.className='';
}
function updateWishTitleCount(){
  const count=el('#wish-title-count');if(!count)return;
  const length=el('#wish-title-input').value.length;
  count.textContent=`${length} characters.`;count.className='';
}
// Owner repair 2026-11-11 round 3: "I need to be able to edit similar to create the new item in
// the wish list and be able to remove an attachment or add an attachment" — Edit now opens this
// same dialog, pre-filled with the wish's own text and a removable list of its own attachments,
// instead of a one-line inline box. wishDialogEditId is null while adding, or the wish's id
// while editing; wishAttachmentsToRemove collects ids the owner removed in this dialog session.
// wishPendingFiles holds files picked for upload across more than one use of the file picker —
// owner repair round 4: "any additional upload replaces the original file ... instead of adding
// to it," since a plain <input type=file> always replaces its own selection; this list is kept
// in script instead and is what is actually sent, not the input's own (overwritten) .files.
let wishDialogEditId=null;
const wishAttachmentsToRemove=new Set();
let wishPendingFiles=[];
function renderWishPendingFiles(){
  const list=el('#wish-pending-attachments-list');if(!list)return;
  list.innerHTML=wishPendingFiles.map((file,index)=>
    `<li>${esc(file.name)} <button type="button" class="secondary wish-pending-remove" data-index="${index}">Remove</button></li>`
  ).join('');
}
function openWishDialog(wish){
  wishDialogEditId=wish?wish.id:null;
  wishAttachmentsToRemove.clear();
  wishPendingFiles=[];
  el('#wish-add-title').textContent=wish?'Edit wish':'Add to wish list';
  el('#wish-add-help').textContent=wish
    ?'Change the title, the words, remove an attachment, or add another. Nothing is sent until you press Save.'
    :'Give it a short title, write the wish in your own words, and add a document or a screenshot if that helps explain it. Nothing is sent until you press Add.';
  el('#wish-add-button').textContent=wish?'Save':'Add to wish list';
  el('#wish-title-input').value=wish?(wish.title||''):'';
  el('#wish-add-text').value=wish?wish.text:'';
  el('#wish-add-attachments').value='';
  el('#wish-error').textContent='';
  const existing=el('#wish-existing-attachments'),list=el('#wish-existing-attachments-list');
  const attachments=wish&&Array.isArray(wish.attachments)?wish.attachments:[];
  list.innerHTML=attachments.map(item=>`<li data-attachment-id="${esc(item.attachment_id)}">${esc(item.display_name)} `+
    `<button type="button" class="secondary wish-attachment-remove" data-attachment-id="${esc(item.attachment_id)}">Remove</button></li>`).join('');
  existing.hidden=attachments.length===0;
  renderWishPendingFiles();
  updateWishAddCount();
  updateWishTitleCount();
  el('#wish-add-dialog').showModal();
}
function wireWishList(){
  const openButton=el('#wish-add-open');
  if(openButton)openButton.addEventListener('click',()=>openWishDialog(null));
  const cancelButton=el('#wish-add-cancel');
  if(cancelButton)cancelButton.addEventListener('click',()=>el('#wish-add-dialog').close());
  const textarea=el('#wish-add-text');
  if(textarea)textarea.addEventListener('input',updateWishAddCount);
  const titleInput=el('#wish-title-input');
  if(titleInput)titleInput.addEventListener('input',updateWishTitleCount);
  const existingList=el('#wish-existing-attachments-list');
  if(existingList)existingList.addEventListener('click',event=>{
    const button=event.target.closest('.wish-attachment-remove');if(!button)return;
    wishAttachmentsToRemove.add(button.dataset.attachmentId);
    button.closest('li')?.remove();
  });
  const attachmentsInput=el('#wish-add-attachments');
  if(attachmentsInput)attachmentsInput.addEventListener('change',()=>{
    // Owner repair round 4: choosing files again must add to wishPendingFiles, not replace it
    // (a plain <input type=file> always replaces its own .files, so that list — not the
    // input's — is what is actually kept and sent).
    wishPendingFiles.push(...Array.from(attachmentsInput.files||[]));
    attachmentsInput.value='';
    renderWishPendingFiles();
  });
  const pendingList=el('#wish-pending-attachments-list');
  if(pendingList)pendingList.addEventListener('click',event=>{
    const button=event.target.closest('.wish-pending-remove');if(!button)return;
    wishPendingFiles.splice(Number(button.dataset.index),1);
    renderWishPendingFiles();
  });
  const form=el('#wish-add-form');
  if(form)form.addEventListener('submit',async event=>{
    event.preventDefault();
    const title=el('#wish-title-input').value,text=el('#wish-add-text').value,error=el('#wish-error');
    error.textContent='';
    if(!text.trim()){error.textContent='A wish needs some text; a blank wish is not added.';return;}
    const formData=new FormData();
    formData.append('title',title);
    formData.append('text',text);
    for(const file of wishPendingFiles)formData.append('attachments',file,file.name);
    if(wishDialogEditId)formData.append('remove_attachments',JSON.stringify([...wishAttachmentsToRemove]));
    try{
      const path=wishDialogEditId?`/api/wishes/${encodeURIComponent(wishDialogEditId)}/edit`:'/api/wishes';
      await callMultipart(path,formData);
      el('#wish-add-dialog').close();
      await refresh();
    }catch(failure){error.textContent=failure.message;}
  });
  const list=el('#wish-list-items');if(!list)return;
  list.addEventListener('click',async event=>{
    const button=event.target.closest('button[data-wish-id]');if(!button)return;
    const id=button.dataset.wishId,li=button.closest('li');
    if(button.classList.contains('wish-remove')){
      if(confirm('Are you sure?'))await wishAction(`/api/wishes/${encodeURIComponent(id)}/remove`,{});
    }else if(button.classList.contains('wish-done-toggle')){
      await wishAction(`/api/wishes/${encodeURIComponent(id)}/done`,{done:!li.classList.contains('wish-done')});
    }else if(button.classList.contains('wish-build')){
      await buildThisWish(lastWishes.find(wish=>wish.id===id)||{id,text:'',attachments:[]});
    }else if(button.classList.contains('wish-edit')){
      openWishDialog(lastWishes.find(wish=>wish.id===id)||{id,text:'',attachments:[]});
    }
  });
  let draggedId=null;
  list.addEventListener('dragstart',event=>{
    const li=event.target.closest('li[data-wish-id]');if(li)draggedId=li.dataset.wishId;
  });
  list.addEventListener('dragover',event=>{if(draggedId)event.preventDefault();});
  list.addEventListener('drop',async event=>{
    const target=event.target.closest('li[data-wish-id]');
    if(!target||!draggedId||target.dataset.wishId===draggedId)return;
    event.preventDefault();
    const order=[...list.querySelectorAll('li[data-wish-id]')].map(li=>li.dataset.wishId);
    const from=order.indexOf(draggedId),to=order.indexOf(target.dataset.wishId);
    order.splice(to,0,order.splice(from,1)[0]);
    draggedId=null;
    await wishAction('/api/wishes/reorder',{order});
  });
}
function storyTile(label,value,note){return `<div class="mc-tile"><span>${esc(label)}</span><strong>${esc(value)}</strong>${note?`<small>${esc(note)}</small>`:''}</div>`;}
// The owner must always be able to abandon a task from the first screen (2026-10-28: the button lived only in the Advanced task cards).
function storyCancelButton(task,label){
  return task?`<button type="button" class="stop cancel-task mc-cancel" data-mc-cancel="${esc(task)}" data-mc-keep="1" title="Abandon this task for good. Its records are removed; its work copy is kept for recovery.">${esc(label)}</button>`:'';
}
function renderStory(story){
  const node=el('#story-now');if(!node)return;
  const s=story||{};
  let html;
  if(s.error){
    html=`<div class="mc-now-main"><div class="mc-eyebrow">Now</div><div class="mc-now-text">The summary could not be shown just now. Everything below still works.</div></div>`;
  }else if(!s.current&&s.direction_sent&&!s.exception){
    html=`<div class="mc-now-main"><div class="mc-eyebrow">Now</div><div class="mc-now-text" data-story-now>The builder has your direction and is turning it into a plan.</div><div class="mc-next" data-story-next>Next: it shows you the plan and asks for your Go ahead.</div></div>`;
  }else if(!s.current){
    const problem=s.exception;
    html=`<div class="mc-now-main"><div class="mc-eyebrow">Now</div><div class="mc-now-text" data-story-now>${esc(problem?problem.reason:(s.last_accepted?'Nothing is in progress. Last task accepted: '+s.last_accepted.title+(s.last_accepted.kind?' ('+s.last_accepted.kind+')':'')+'.':'Nothing is in progress.'))}</div><div class="mc-next" data-story-next>${esc(problem?'Next: '+problem.action:'Next: tell the builder what to build.')}</div><button type="button" class="mc-tell" id="story-tell-builder" data-mc-keep="1">Tell the builder what to build</button></div>`;
  }else{
    const c=s.current,others=(s.order||[]).slice(1).map(name=>(s.tasks||{})[name]).filter(Boolean);
    const percent=Math.max(0,Math.min(100,Math.round(100*Number(c.step||0)/Number(c.of||26))));
    // 2026-11-10 (owner): an accepted task that is still on the page is finished: no Cancel, and the way to start the next task is shown.
    const finished=Boolean(c.accepted&&!c.needs_owner&&!c.exception);
    html=`<div class="mc-now-main"><div class="mc-eyebrow">Now${c.kind?` · <span class="mc-kind" data-story-kind>${esc(c.kind)}</span>`:''}${others.length?` · ${esc(c.title)}`:''}</div><div class="mc-now-text" data-story-now>${esc(c.now)}</div><div class="mc-next" data-story-next>${esc(finished?'Next: tell the builder what to build.':c.next)}</div>`
      +(c.needs_owner?`<div class="mc-needs-line" role="status" data-story-needs>Needs you: ${esc(c.owner_action)}</div>`:'')
      +`<div class="mc-step"><span data-story-step>Step ${Number(c.step)} of ${Number(c.of)} · ${esc(c.step_title)}${c.who?` (${esc(c.who)})`:''}</span><span>${esc(c.elapsed||'')}</span></div><div class="mc-bar" role="progressbar" aria-label="Step ${Number(c.step)} of ${Number(c.of)}" aria-valuemin="0" aria-valuemax="${Number(c.of)}" aria-valuenow="${Number(c.step)}"><i style="width:${percent}%"></i></div>${finished?'<button type="button" class="mc-tell" id="story-tell-builder" data-mc-keep="1">Tell the builder what to build</button>':storyCancelButton(c.task,'Cancel this task')}</div>`
      +`<div class="mc-tiles">${storyTile('Cost',String(c.cost||'').replace(/^Cost: /,''),c.codex_window)}${c.requirements&&c.requirements.text?`<div class="mc-tile" data-story-requirements><span>Requirements</span><strong>${esc(c.requirements.text)}</strong></div>`:''}</div>`
      +(others.length?`<ul class="mc-others" aria-label="Other tasks in progress">${others.map(o=>`<li><strong>${esc(o.title)}</strong>${o.kind?` (${esc(o.kind)})`:''}: step ${Number(o.step)} of ${Number(o.of)}, ${esc(o.step_title)}. ${esc(o.now)} ${storyCancelButton(o.task,'Cancel')}</li>`).join('')}</ul>`:'');
  }
  writeHtml(node,html);
  node.classList.toggle('mc-needs',Boolean(s.current&&s.current.needs_owner));
}
function renderStrip(story){
  const node=el('#agent-strip');if(!node)return;
  const rows=(story&&story.agents)||[];
  const html=rows.map(a=>{
    const message=a.message||{},view=a.view||{};
    const messageAttrs=message.mode==='composer'?`data-strip-message="${esc(a.agent_id)}" data-strip-type="${esc(message.type)}"`:message.mode==='screen'?`data-strip-view="${esc(a.session_id)}"`:'disabled';
    const viewAttrs=view.enabled?`data-strip-view="${esc(view.session_id)}"`:'disabled';
    const note=(message.mode==='none'&&message.note)||(!view.enabled&&view.note)||'';
    return `<div class="mc-agent mc-${esc(a.role)}" data-agent-role="${esc(a.role)}"><div class="mc-agent-head"><strong>${esc(a.label)}</strong><span>${esc(a.company)}</span></div>`
      +`<div class="mc-doing">${esc(a.doing)}</div>`
      +(a.detail?`<small>${esc(a.detail)}</small>`:'')+(a.slowed?`<small>${esc(a.slowed)}</small>`:'')+`<small>${esc(a.cost)}</small>`
      +`<div class="actions"><button type="button" class="secondary" data-strip-action="message" ${messageAttrs}>${esc(message.label||'Message')}</button><button type="button" class="secondary" data-strip-action="view" ${viewAttrs}>View its screen</button></div>`
      +(note?`<p class="mc-note" role="status">${esc(note)}</p>`:'')
      +((a.others||[]).length?`<ul class="mc-others" data-strip-others>${a.others.map(o=>`<li>Also here: ${esc(o.agent_id)} — ${esc(o.words)}</li>`).join('')}</ul>`:'')
      +(a.warning?`<p class="mc-note mc-warning" role="alert" data-strip-warning>${esc(a.warning)}</p>`:'')+`</div>`;
  }).join('');
  writeHtml(node,html);
}
const stepMoreTitle={now:'What is happening',next:'What will happen here',skipped:'Why it was skipped',gap:'What is missing',earlier:'What happened (before your feedback)',not_recorded:'What the board knows',done:'What happened'};
function timelineRowHtml(row,task){
  const more=(row.detail||[]).filter(Boolean);
  const body=more.length?`<ul>${more.map(line=>`<li>${esc(line)}</li>`).join('')}</ul>`:'<p>Nothing more is recorded for this step.</p>';
  return `<li class="mc-${esc(row.status)}" data-step="${Number(row.n)}" data-status="${esc(row.status)}"${row.status==='now'?' aria-current="step"':''}><details data-keep="tl-${esc(task)}-${esc(row.key)}"${row.status==='now'?' open':''}><summary><span class="mc-st-head"><span class="mc-st-title">${esc(row.title)}</span><span class="mc-st-who">${esc(row.who)}</span><span class="mc-st-tag">${esc(row.tag)}</span>${row.owner?'<span class="mc-st-owner">Needs you</span>':''}</span><span class="mc-st-text">${esc(row.text)}</span></summary><div class="mc-st-more"><strong>${esc(stepMoreTitle[row.status]||'What happened')}</strong>${body}</div></details></li>`;
}
function timelineListHtml(rows,task){
  let last='',out='';
  for(const row of rows){
    if(row.area&&row.area!==last){out+=`<li class="mc-band">${esc(row.area)}</li>`;}
    last=row.area||'';
    out+=timelineRowHtml(row,task);
  }
  return out;
}
function renderTimeline(story){
  const node=el('#story-timeline');if(!node)return;
  const c=story&&story.current,tl=c&&c.timeline;
  let html;
  if(!c){
    html='<h2 id="story-timeline-title">The story of this task</h2><p class="mc-hint">The step-by-step story appears here once a task starts.</p>';
  }else if(!tl||tl.error||!(tl.steps||[]).length){
    html='<h2 id="story-timeline-title">The story of this task</h2><p class="mc-hint">The step list could not be shown just now. Everything else on this page still works.</p>';
  }else{
    const rows=tl.steps,shown=rows.filter(row=>!row.fold),skipped=rows.filter(row=>row.fold==='skipped'),later=rows.filter(row=>row.fold==='later'),ifNeeded=rows.filter(row=>row.fold==='if_needed');
    // a task split into parts: say what the number is made of, so "N more steps" is never a bare surprise (owner 2026-11-04)
    const partsLeft=Number((tl.counts||{}).parts_left||0);
    const laterLabel=later.length===1?'1 more step to come':partsLeft?`${later.length} more steps to come: ${partsLeft===1?'1 more part':partsLeft+' more parts'} still to build, test and review, then the final steps`:later.length+' more steps to come';
    const ifNeededLabel=ifNeeded.length===1?'1 step only if a review fails':ifNeeded.length+' steps only if a review fails: repair and a second round';
    const problem=c.exception;
    html=`<h2 id="story-timeline-title">The story of this task</h2>`
      +(problem?`<div class="mc-attention" role="alert" data-story-attention><strong>Needs attention first</strong>${esc(problem.reason)} ${esc(problem.action)}</div>`:'')
      +findingsHtml(c.task,c.findings)
      +(c.owner_decision?`<p class="mc-note" data-story-owner-decision>${esc(c.owner_decision)}</p>`:'')
      +`<p class="mc-hint">Select a step to see what happened.</p><ol class="mc-steps" aria-labelledby="story-timeline-title" data-story-steps>${timelineListHtml(shown,c.task)}</ol>`
      +(skipped.length?`<details class="mc-fold" data-keep="tl-${esc(c.task)}-skipped" data-fold="skipped"><summary>${skipped.length===1?'1 step not needed':skipped.length+' steps not needed'}</summary><ol class="mc-steps">${timelineListHtml(skipped,c.task)}</ol></details>`:'')
      +(later.length?`<details class="mc-fold" data-keep="tl-${esc(c.task)}-later" data-fold="later"><summary>${laterLabel}</summary><ol class="mc-steps">${timelineListHtml(later,c.task)}</ol></details>`:'')
      +(ifNeeded.length?`<details class="mc-fold" data-keep="tl-${esc(c.task)}-ifneeded" data-fold="if_needed"><summary>${ifNeededLabel}</summary><ol class="mc-steps">${timelineListHtml(ifNeeded,c.task)}</ol></details>`:'');
  }
  writeHtml(node,html);
}
function proofPill(cell,good){return `<span class="mc-pill ${esc(cell.tone||(good===true?'good':good===false?'bad':''))}">${esc(cell.text)}</span>`;}
function renderProof(story){
  const node=el('#proof-body');if(!node)return;
  const c=story&&story.current,p=c&&c.proof;
  let html;
  if(!c){
    html='<section class="panel"><h2>How we know it works</h2><p>The proof appears here once a task starts.</p></section>';
  }else if(!p||p.error){
    html='<section class="panel"><h2>How we know it works</h2><p>The proof could not be shown just now. Everything else on this page still works.</p></section>';
  }else{
    const rows=(p.rows||[]).map(row=>`<tr data-req="${Number(row.n)}"><td data-label="Requirement"><strong>${esc(row.n)}. ${esc(row.requirement)}</strong><small>${row.quality?'Quality requirement · ':''}${row.tests?'Tests: '+Number(row.tests):'No test yet'}</small></td><td data-label="Covered">${proofPill({text:row.covered.text},row.covered.ok)}</td><td data-label="Before the work">${proofPill(row.before)}</td><td data-label="Now">${proofPill(row.now)}</td></tr>`).join('');
    const questioned=(p.questioned||[]),quality=(p.quality||[]);
    html=`<section class="panel"><h2 id="proof-title">How we know it works</h2><p data-proof-header>${esc(p.header)}</p>${p.earlier_note?`<p class="mc-earlier-note" role="status" data-proof-earlier>${esc(p.earlier_note)}</p>`:''}</section>`
      +`<div class="mc-proof-tiles" data-proof-tiles>${(p.tiles||[]).map(t=>storyTile(t.label,t.value,t.note)).join('')}</div>`
      +(rows?`<div class="mc-table-wrap" role="region" aria-label="Requirements and their tests" tabindex="0"><table class="mc-table" data-proof-table><thead><tr><th scope="col">Requirement</th><th scope="col">Covered</th><th scope="col">Before the work</th><th scope="col">Now</th></tr></thead><tbody>${rows}</tbody></table></div>`:'')
      +(p.untied?`<section class="panel" style="margin-top:18px" data-proof-untied><h2>${esc(p.untied.title)}</h2><p>${esc(p.untied.text)}</p></section>`:'')
      +`<div class="mc-notes-grid"><section class="panel" data-proof-questioned><h2>${questioned.length>1?'The builder questioned '+questioned.length+' tests':'The builder questioned '+(questioned.length?'one test':'no test')}</h2>${questioned.length?`<ul>${questioned.map(line=>`<li>${esc(line)}</li>`).join('')}</ul>`:'<p>Nothing was questioned.</p>'}</section>`
      +`<section class="panel" data-proof-quality><h2>Code quality notes · nothing for you to do</h2>${quality.length?`<ul>${quality.map(line=>`<li>${esc(line)}</li>`).join('')}</ul>`:'<p>The reviewer has not left any code quality notes.</p>'}</section></div>`;
  }
  writeHtml(node,html);
}
function openStartDirection(){
  // "Tell the builder what to build": the builder that is waiting for its task gets the composer; with no builder yet, the same
  // Give direction button the Advanced tab holds starts the three agents with the words (saved while the project is paused).
  const agents=((lastBoard&&lastBoard.story&&lastBoard.story.agents)||[]);
  const builder=agents.find(item=>item.role==='builder'&&item.present&&item.message&&item.message.mode==='composer');
  if(builder){openOwnerMessageDialog(builder.agent_id,'direction');return;}
  const give=el('#give-direction');if(give)give.click();
}
function wireStory(){
  const strip=el('#agent-strip');
  if(strip)strip.addEventListener('click',event=>{
    const button=event.target.closest('button[data-strip-action]');if(!button||button.disabled)return;
    if(button.dataset.stripMessage){openOwnerMessageDialog(button.dataset.stripMessage,button.dataset.stripType||'clarification');return;}
    const id=button.dataset.stripView;
    if(id){const session=((lastManaged&&lastManaged.sessions)||[]).find(item=>item.id===id)||{id,label:'Live agent'};viewAgent(session);}
  });
  const now=el('#story-now');
  if(now)now.addEventListener('click',event=>{if(event.target.closest('#story-tell-builder'))openStartDirection();const cancel=event.target.closest('[data-mc-cancel]');if(cancel)confirmCancelTask(cancel.dataset.mcCancel);});
}

function applyChatAvailability(state,projectPaused){
  const input=el('#project-chat-input');
  if(!input)return;
  if(!state)return;
  const locked=el('#project-chat-locked'),send=el('#project-chat-send');
  const available=Boolean(state.available);
  const reason=state.reason?String(state.reason):'';
  chatAvailable=available;
  input.disabled=projectPaused||!available;
  if(send)send.disabled=projectPaused||!available;
  if(locked){
    locked.hidden=available;
    locked.textContent=available?'':reason;
  }
}

// The Delivery Start dialog (2026-10-17): provider, model and effort for THIS launch, pre-filled from Settings. Settings
// is read, never written. Each opening carries a token so a slow answer for an earlier opening cannot fill a later one.
let launchChoiceToken=0, launchChoiceSettings=null, launchChoiceReady=false, launchChoiceDamaged=false;
const providerShort={codex:'Codex',claude:'Claude',gemini:'Gemini'};
function settingsPageHref(){return document.querySelector('.project-nav a[href*="page=settings"]')?.href||'';}
function connectionSentence(settings,provider,model,effort){
  const result=settings.connectivity?.[provider]; const cat=(settings.provider_models_catalog||{})[provider]||[];
  const custom=!cat.includes(model);
  if(!result){return custom?'Custom model id, not tested with this effort. To test it, open Settings.':'Not tested with this model and effort. To test it, open Settings.';}
  const when=result.tested_at?String(result.tested_at).slice(0,16).replace('T',' '):'';
  const rModel=result.effective_model||result.model||'', rEffort=result.effective_effort||result.effort||'';
  if(result.ok===false)return `Last test FAILED on ${when}: ${result.message||'the provider refused'}. You can still launch; to test again, open Settings.`;
  if(!rModel||!rEffort)return `A connection test exists (${when}) but not for this model and effort. To test this pair, open Settings.`;
  if(rModel!==model||rEffort!==effort)return `Last tested with another model or effort (${when}). To test this pair, open Settings.`;
  const current=settings.provider_availability?.[provider]?.version;
  if(provider==='gemini'&&result.cli_version&&current&&String(current)!==String(result.cli_version))return `Last tested with an older CLI version (${when}). To test again, open Settings.`;
  if(provider==='claude')return `Tested OK on ${when} with this model (the connection test does not exercise the effort)${result.cli_version?`; CLI version at the time of the test: ${result.cli_version}; the current version is not checked here`:''}.`;
  if(provider==='codex')return `Tested OK on ${when} with this model and effort${result.cli_version?` (CLI version at the time of the test: ${result.cli_version}; the current version is not checked here)`:''}.`;
  return `Tested OK on ${when} with this model and effort.`;
}
function launchChoiceProviders(settings){
  const reviewerProvider=settings.agent_settings?.reviewer?.provider||'';
  const activeReviewers=new Set((lastManaged?.sessions||[]).filter(s=>s.kind==='claude_reviewer'&&['launching','running','paused'].includes(s.status)).map(s=>s.provider));
  return Object.keys(settings.providers||providerShort).map(id=>{
    let reason='';
    if(id===reviewerProvider)reason=`${providerShort[id]||id} is your Independent Reviewer's provider, so it cannot write the work it reviews.`;
    else if(activeReviewers.has(id))reason=`An active Independent Reviewer is running on ${providerShort[id]||id}; stop it first or choose another provider.`;
    else if(settings.provider_availability?.[id]&&settings.provider_availability[id].available===false)reason=settings.provider_availability[id].reason||`${providerShort[id]||id} is not available on this machine.`;
    return {id,label:(settings.providers?.[id]?.label)||providerShort[id]||id,reason};
  });
}
function fillLaunchChoice(settings){
  const delivery=settings.agent_settings?.delivery||{};
  const providers=launchChoiceProviders(settings);
  const providerSelect=el('#launch-provider'), modelSelect=el('#launch-model-select'), modelInput=el('#launch-model'), effortSelect=el('#launch-effort');
  providerSelect.innerHTML=providers.map(p=>`<option value="${esc(p.id)}"${p.reason?' disabled':''}${p.id===delivery.provider?' selected':''}>${esc(p.label)}${p.reason?' — unavailable':''}</option>`).join('');
  // The model picker is the Settings page's: a dropdown of the catalog ("id — what it is for") plus "Custom model ID…",
  // which reveals a text box. (The first build used a free-text box with browser suggestions, and the pre-filled text
  // filtered every other model out of sight — the owner saw it "stuck on luna", 2026-10-17.)
  const currentModel=()=>modelSelect.value==='__custom__'?modelInput.value.trim():modelSelect.value;
  const fillModels=(provider,selected)=>{
    const cat=(settings.provider_models_catalog||{})[provider]||[]; const desc=(settings.provider_model_descriptions||{})[provider]||{};
    const current=cat.includes(selected)?selected:'__custom__';
    modelSelect.innerHTML=cat.map(id=>`<option value="${esc(id)}"${current===id?' selected':''}>${esc(id)}${desc[id]?' — '+esc(desc[id]):''}</option>`).join('')
      +`<option value="__custom__"${current==='__custom__'?' selected':''}>Custom model ID…</option>`;
    modelInput.hidden=current!=='__custom__'; if(current==='__custom__')modelInput.value=selected||'';
  };
  const refill=()=>{
    const provider=providerSelect.value;
    const efforts=settings.provider_efforts?.[provider]||{};
    // within ONE opening the owner's effort choice is kept across a provider change; across openings the box is
    // emptied first (below), so each opening starts from Settings (Codex batch review F1, 2026-10-17: saved Low, one
    // launch at Medium, reopen, Launch untouched -> Medium again)
    const keepEffort=effortSelect.value||delivery.effort;
    effortSelect.innerHTML=Object.entries(efforts).map(([id,label])=>`<option value="${esc(id)}"${id===keepEffort?' selected':''}>${esc(label)}</option>`).join('');
    if(!effortSelect.value&&effortSelect.options.length)effortSelect.selectedIndex=0;
    const chosen=providers.find(p=>p.id===provider);
    const note=el('#launch-choice-note'); note.classList.remove('bad');
    if(chosen?.reason){note.textContent=chosen.reason;note.classList.add('bad');}
    else note.textContent=connectionSentence(settings,provider,currentModel(),effortSelect.value);
    el('#color-launch').disabled=Boolean(chosen?.reason)||!currentModel();
  };
  providerSelect.onchange=()=>{const provider=providerSelect.value; const cat=(settings.provider_models_catalog||{})[provider]||[]; fillModels(provider,provider===delivery.provider?(delivery.model||cat[0]||''):(cat[0]||'')); refill();};
  modelSelect.onchange=()=>{modelInput.hidden=modelSelect.value!=='__custom__'; if(!modelInput.hidden){modelInput.value='';modelInput.focus();} refill();};
  modelInput.oninput=refill; effortSelect.onchange=refill;
  effortSelect.innerHTML='';           // a fresh opening: no effort carried over from the last one
  fillModels(delivery.provider||providerSelect.value,delivery.model||''); refill();
  for(const node of [providerSelect,modelSelect,modelInput,effortSelect])node.disabled=false;
}
async function showColorDialog(kind){
  pendingLaunchKind=kind; directionAfterLaunch=false;
  const fromSettings=settingsWindowColor(kind);
  el('#color-options').innerHTML=terminalColors.map((color,index)=>`<label class="color-choice"><input type="radio" name="terminal-color" value="${color.id}"${index===0?' checked':''}><span class="color-swatch" style="background:${color.id==='settings'?fromSettings.hex:color.hex}"></span><span>${color.id==='settings'?`${color.label} (${esc(fromSettings.label.replace(/^Settings colour \(|\)$/g,''))})`:color.label}</span></label>`).join('');
  const choice=el('#launch-choice'), isDelivery=kind==='codex_delivery';
  {const radio=el('#launch-task-kind input[value="'+storedTaskKind()+'"]');if(radio)radio.checked=true;}
  {const saved=storedLaunchMobile()||(lastBoard&&lastBoard.state&&lastBoard.state.project_mobile)||{};el('#launch-mobile-no').checked=!saved.mobile;el('#launch-mobile-yes').checked=!!saved.mobile;el('#launch-mobile-iphone').checked=!!saved.iphone;
   el('#launch-mobile-no').onchange=()=>updateMobileIphoneRow('launch');el('#launch-mobile-yes').onchange=()=>updateMobileIphoneRow('launch');updateMobileIphoneRow('launch');}
  choice.hidden=!isDelivery; launchChoiceReady=false; launchChoiceDamaged=false; launchChoiceSettings=null;
  el('#color-dialog-title').textContent=isDelivery?'Start a Delivery Agent':'Choose terminal color';
  el('#color-cancel').textContent=isDelivery?'Cancel — use Settings':'Cancel — use the Settings colour';
  // A paused project disables EVERY button and rewrites their tooltips (render); a reopened dialog after Resume
  // must give all three of its buttons back, Close included (Codex batch review F2, 2026-10-17: Close stayed disabled).
  for(const [id,title] of [['#color-close','Close this dialog; nothing is launched.'],['#color-cancel',isDelivery?"Launch with Settings' provider, model, effort and this agent's colour.":"Launch with this agent's colour from Settings."],['#color-launch','Launch with the choices above.']]){const b=el(id);b.disabled=false;b.title=title;}
  const link=el('#launch-settings-link'); link.href=settingsPageHref()||'#'; link.hidden=!isDelivery||!settingsPageHref();
  el('#color-dialog').showModal();
  if(!isDelivery)return;
  const token=++launchChoiceToken;
  for(const node of [el('#launch-provider'),el('#launch-model-select'),el('#launch-model'),el('#launch-effort')])node.disabled=true;
  el('#launch-choice-origin').textContent='Loading Settings…'; el('#launch-choice-note').textContent=''; el('#launch-choice-note').classList.remove('bad');
  el('#color-launch').disabled=true;
  try{
    const response=await fetch(apiPath('/api/settings'),{cache:'no-store'}); const settings=await response.json();
    if(token!==launchChoiceToken)return;           // the owner closed and reopened: this answer is stale
    if(!response.ok)throw Error(settings.error||'Settings could not be read');
    if(settings.error){
      launchChoiceDamaged=true;
      el('#launch-choice-origin').textContent='Your saved Settings cannot be read, so there is nothing to launch with: '+settings.error;
      el('#launch-choice-note').textContent='Open Settings to repair them, then come back. Close launches nothing.'; el('#launch-choice-note').classList.add('bad');
      el('#color-cancel').disabled=true; el('#color-launch').disabled=true; return;
    }
    launchChoiceSettings=settings; launchChoiceReady=true;
    el('#launch-choice-origin').textContent='Pre-filled from Settings. Your choice here is for this launch only; Settings is not changed.';
    fillLaunchChoice(settings);
  }catch(error){
    if(token!==launchChoiceToken)return;
    el('#launch-choice-origin').textContent='Could not read Settings: '+error.message;
    el('#launch-choice-note').textContent='Launch is disabled until Settings can be read; Cancel still launches with Settings\' saved values.'; el('#launch-choice-note').classList.add('bad');
    el('#color-launch').disabled=true;
  }
}
function launchChoiceFromDialog(){
  if(!launchChoiceReady)return null;
  const select=el('#launch-model-select'); const model=select.value==='__custom__'?el('#launch-model').value.trim():select.value;
  return {provider:el('#launch-provider').value,model,effort:el('#launch-effort').value};
}

async function start(kind,color='settings',launchSettings=null){
  try{const body={kind,color}; if(launchSettings)body.launch_settings=launchSettings;
    const started=await call('/api/sessions',body); const session=started?.session||{};
    // The notice is built from what the server STORED (the effective provider, model and effort), never from what the page
    // guessed: until 2026-10-17 it read a field the response does not carry and announced the role's default provider.
    const providerName=String(session.provider||(kind==='codex_delivery'?'codex':'claude')).toUpperCase(), role=kind==='claude_cto'?'CTO':`${providerName} ${kind==='codex_delivery'?'Delivery Agent':'Independent Reviewer'}`;const shade=color==='settings'?settingsWindowColor(kind).label:(terminalColors.find(item=>item.id===color)?.label||'standard black');
    const effortLabel=session.effort==='xhigh'?'extra high':(session.effort||''); const withModel=session.model?` with ${session.model}${effortLabel?` at ${effortLabel} effort`:''}`:'';
    const adjust=session.launch_choice_note?` ${session.launch_choice_note}.`:'';
    const memory=kind==='codex_delivery'&&session.cli_session_id&&session.cli_session_provider&&session.cli_session_provider!==session.provider
      ?` Fresh conversation: the previous Delivery conversation was with ${providerShort[session.cli_session_provider]||session.cli_session_provider}; pending messages are carried over and it will read the task record.`
      :(kind==='codex_delivery'&&session.cli_session_id?' Continues the previous Delivery conversation if the CLI still has it.':'');
    // On macOS the window is already in front of the owner and there is nothing
    // to say. On Linux the session runs in tmux with no window at all, so the
    // exact attach command is the ONLY way they can reach their agent - the
    // launch would otherwise look like it did nothing.
    el('#notice').textContent = started && started.attach_hint
      ? `${role} started${withModel} in a ${shade} session.${adjust}${memory} Attach to watch it:  ${started.attach_hint}`
      : `${role} launch requested${withModel} with ${shade} terminal.${adjust}${memory}`;
    await refresh();return true;}
  catch(error){el('#notice').textContent='Could not launch session: '+error.message;await refresh();return false;}
}

// Give direction with no agents running (open-list item B / finding 25): the direction starts Delivery, the Independent
// Reviewer and the CTO through the same launch path as the three Start buttons, then goes to Delivery once it reports in.
const DIRECTION_TRUST_NOTE='Your terminal may ask you to trust this folder; choose the Yes option it shows, once (do not just press Enter: the highlighted choice can be No).';
const DIRECTION_START_WAIT_MS=90000;   // another open window that started the agents this recently is given time to finish
const directionKey='pending-direction:'+apiPrefix;
let pendingDirectionMemory=null, directionAdvancing=false;
// Owner repair 2026-11-11 round 5: Build this's attachments reached #owner-message-attachments
// (round 4), but on the no-agent "first direction" path, Send only ever persisted {text,...} to
// writePendingDirection — these File objects cannot go through that JSON/localStorage round
// trip (no reload survival is promised here either; the same was already true of the files
// themselves before the owner's first direction had any attachments at all), so they are kept
// in memory only, read at Send and consumed at the one later point this task's own deferred
// send actually posts the direction (advanceDirectionStart).
let pendingDirectionAttachments=[];
// Owner 2026-11-12: "fix Give direction so a second pick adds to the first". A plain
// <input type=file> replaces its own selection on every pick, so a second pick silently dropped
// the first file. The input's own .files stays the single source every reader uses; this list
// only remembers what the field held before the pick, so the new files can be added to it.
let directionAttachmentFiles=[];
function renderDirectionAttachmentList(){
  const list=el('#owner-message-attachments-list');if(!list)return;
  list.innerHTML=directionAttachmentFiles.map((file,index)=>
    `<li>${esc(file.name)} <button type="button" class="secondary direction-attachment-remove" data-index="${index}">Remove</button></li>`
  ).join('');
}
function setDirectionAttachmentFiles(files){
  const transfer=new DataTransfer();
  for(const file of files)transfer.items.add(file);
  el('#owner-message-attachments').files=transfer.files;
  syncDirectionAttachments();
}
// Called wherever other code fills or clears the field, so the list never shows stale files.
function syncDirectionAttachments(){
  directionAttachmentFiles=Array.from(el('#owner-message-attachments').files||[]);
  renderDirectionAttachmentList();
}
function setupDirectionAttachments(){
  const input=el('#owner-message-attachments'),list=el('#owner-message-attachments-list');
  if(!input||!list)return;
  input.addEventListener('change',()=>{
    const same=(a,b)=>a.name===b.name&&a.size===b.size&&a.lastModified===b.lastModified;
    const merged=directionAttachmentFiles.slice();
    for(const file of Array.from(input.files||[]))if(!merged.some(kept=>same(kept,file)))merged.push(file);
    setDirectionAttachmentFiles(merged);
  });
  list.addEventListener('click',event=>{
    const button=event.target.closest('.direction-attachment-remove');if(!button)return;
    setDirectionAttachmentFiles(directionAttachmentFiles.filter((_,index)=>index!==Number(button.dataset.index)));
  });
}
let directionStorageBroken=false;   // this browser would not keep the words: they live only in this page until sent
function readPendingDirection(){
  if(directionStorageBroken)return pendingDirectionMemory;
  try{const value=JSON.parse(window.localStorage.getItem(directionKey)||'null');return value&&value.text?value:null;}
  catch(error){return pendingDirectionMemory;}
}
function writePendingDirection(value){
  pendingDirectionMemory=value;
  try{if(value)window.localStorage.setItem(directionKey,JSON.stringify(value));else window.localStorage.removeItem(directionKey);}
  catch(error){directionStorageBroken=true;}
}
const taskKindWords={development:'Write code',analysis:'Analyze code',spec:'Write specs'};
const taskKindKey='task-kind:'+apiPrefix;
let taskKindMemory='';
function storedTaskKind(){
  let kind=taskKindMemory;
  try{kind=window.localStorage.getItem(taskKindKey)||kind;}catch(error){}
  return taskKindWords[kind]?kind:'development';
}
function storeTaskKind(kind){
  if(!taskKindWords[kind])return;
  taskKindMemory=kind;
  try{window.localStorage.setItem(taskKindKey,kind);}catch(error){}
}
function taskKindPicked(){
  let kind=taskKindMemory;
  try{kind=window.localStorage.getItem(taskKindKey)||kind;}catch(error){}
  return !!taskKindWords[kind];
}
function setTaskKindField(visible){
  const note=el('#owner-message-task-kind'),choice=el('#owner-message-kind-choice');
  if(!note||!choice)return;
  const ask=visible&&!taskKindPicked();
  // no kind was picked at launch: offer the same three choices here (a copy of the launch ones)
  if(ask&&!choice.firstChild){const copy=el('#launch-task-kind').cloneNode(true);copy.id='owner-message-kind-fieldset';copy.querySelectorAll('input').forEach(input=>{input.name='owner-message-kind';});choice.appendChild(copy);}
  choice.hidden=!ask;
  note.hidden=!visible||ask;
  note.textContent='Kind of work: '+taskKindWords[storedTaskKind()]+'. You choose it when you start the Delivery agent.';
}
function selectedTaskKind(){
  const choice=el('#owner-message-kind-choice');
  if(choice&&!choice.hidden){const picked=choice.querySelector('input:checked');return picked?picked.value:'development';}
  const note=el('#owner-message-task-kind');
  if(!note||note.hidden)return 'development';
  return storedTaskKind();
}
function launchTaskKind(){
  const picked=el('#launch-task-kind input[name="launch-task-kind"]:checked');
  return picked?picked.value:'development';
}
// CTO finding, owner release repair 2026-11-26 (requirement 1): the mobile question belongs in the
// Start-a-Delivery-Agent dialog too, since it is reachable with no direction yet; remembered the same
// way launchTaskKind is, so a direction given afterwards is pre-filled with it instead of asking again.
const launchMobileKey='launch-mobile:'+apiPrefix;
let launchMobileMemory=null;
// Takes nothing. Returns the mobile/iPhone choice last made in the Start-a-Delivery-Agent dialog, as
// {mobile, iphone}, from localStorage (falling back to this page's own memory if that throws), or null
// if the owner has never chosen there yet.
function storedLaunchMobile(){
  let raw=launchMobileMemory;
  try{const saved=window.localStorage.getItem(launchMobileKey);if(saved)raw=JSON.parse(saved);}catch(error){}
  return raw&&typeof raw==='object'?raw:null;
}
// Takes the mobile/iPhone booleans chosen in the Start-a-Delivery-Agent dialog; returns nothing. The
// effect is saving them (page memory and localStorage) so a direction given afterwards is pre-filled
// with this answer instead of asking again.
function storeLaunchMobile(mobile,iphone){
  const value={mobile:!!mobile,iphone:!!iphone};
  launchMobileMemory=value;
  try{window.localStorage.setItem(launchMobileKey,JSON.stringify(value));}catch(error){}
}
// Takes nothing. Returns the Start-a-Delivery-Agent dialog's own mobile fieldset's current choice, read
// live from its radio/checkbox, as {mobile, iphone}.
function launchMobileChoice(){
  const yes=el('#launch-mobile-yes'),box=el('#launch-mobile-iphone');
  return {mobile:!!(yes&&yes.checked),iphone:!!(yes&&yes.checked&&box&&box.checked)};
}
function setAttachmentFields(visible){
  for(const id of ['owner-message-attachments-label','owner-message-attachments','owner-message-attachments-help','owner-message-attachments-list']){const node=el('#'+id);if(node)node.hidden=!visible;}
}
// Takes `launched` (true once the Start-a-Delivery-Agent dialog's own choices, if any, are already
// made; omitted/falsy on the first call). Returns nothing; the effect is either opening that dialog
// first (with no Delivery agent running yet) or showing the direction composer, pre-filled from any
// saved draft, the stored kind of work and the stored mobile/iPhone launch choice.
function openDirectionStart(launched){
  // Delivery is not running yet: the owner picks the kind of work, provider, model and effort first (the same dialog as the Delivery button)
  const board=lastBoard&&lastBoard.state;
  // the page has not heard from the project yet: do not guess whether Delivery is running (the choices could be skipped)
  if(launched!==true&&!board){el('#notice').textContent='The project is still loading. Press Give direction again in a moment.';return;}
  if(launched!==true&&!['paused','resuming'].includes(board.project_pause?.status)&&!readPendingDirection()&&!developerAgents(board).length){showColorDialog('codex_delivery');directionAfterLaunch=true;return;}
  requirementsModifyTask=''; directionLauncher=true; ownerMessageAgentId=''; ownerMessageType='direction'; setAttachmentFields(false); setTaskKindField(true);
  el('#owner-message-title').textContent='Give direction to Delivery';
  el('#owner-message-help').textContent='Write what you want built. When you press Send, Delivery, the Independent Reviewer and the CTO start by themselves and Delivery receives this. '+DIRECTION_TRUST_NOTE+' The words are kept in this browser until Delivery has them. Documents are not part of this first message: add them with Send clarification once Delivery is running.';
  el('#owner-message-submit').textContent='Send direction and start the agents';
  const saved=readPendingDirection();
  {const kind=saved&&(saved.taskKind||(saved.documentOnly?'spec':''));if(kind)storeTaskKind(kind);setTaskKindField(true);}
  {const split=el('#owner-message-split');if(split){split.hidden=false;el('#owner-message-allow-split').checked=!!(saved&&saved.allowSplit===true);}}   // the first direction may allow a split too (stranger run 2026-11-05: the box was hidden here)
  {const mobile=el('#owner-message-mobile');if(mobile){
    mobile.hidden=false;
    const rememberedMobile=saved&&saved.mobile===true,rememberedIphone=saved&&saved.iphone===true;
    // The owner may have just answered this in the Start-a-Delivery-Agent dialog that preceded this
    // composer (CTO finding, owner release repair 2026-11-26): that choice outranks the project's
    // older remembered answer, so the same answer is not asked for and then silently overridden.
    const launchMobile=storedLaunchMobile();
    const projectMobile=launchMobile||(lastBoard&&lastBoard.state&&lastBoard.state.project_mobile)||{};
    el('#owner-message-mobile-no').checked=!(saved?rememberedMobile:projectMobile.mobile);
    el('#owner-message-mobile-yes').checked=saved?rememberedMobile:!!projectMobile.mobile;
    el('#owner-message-mobile-iphone').checked=saved?rememberedIphone:!!projectMobile.iphone;
    el('#owner-message-mobile-no').onchange=()=>updateMobileIphoneRow('owner-message'); el('#owner-message-mobile-yes').onchange=()=>updateMobileIphoneRow('owner-message');
    updateMobileIphoneRow();
  }}
  el('#owner-message-text').value=pendingWishBuildText!==null?pendingWishBuildText:(saved?saved.text:''); pendingWishBuildText=null; el('#owner-message-directive-file').value=''; el('#owner-message-error').textContent=''; el('#owner-message-file-status').className=''; el('#owner-message-file-status').textContent='You can use a plain text file (.txt or .md). Its text fills the message box; check it before sending.'; el('#owner-message-submit').disabled=false; updateOwnerMessageCount();
  // Owner repair 2026-11-11 round 4: Build this carries the wish's own attachments in as this
  // first message's "Separate supporting documents or screenshots" — the one case this first
  // message's attachments field is shown for, since setAttachmentFields(false) just above still
  // hides it for every other first direction (owner 2026-11-07: "Documents are not part of this
  // first message" for the general case, unchanged).
  if(pendingWishBuildAttachments.length){
    setAttachmentFields(true);
    // The usual help says documents are not part of the first message; with a wish's own files
    // attached below that sentence would be false, so say what really happens.
    el('#owner-message-help').textContent=el('#owner-message-help').textContent.replace('Documents are not part of this first message: add them with Send clarification once Delivery is running.','The files of this wish are attached below and are sent with this message; Delivery gets them in its task folder.');
    const transfer=new DataTransfer();
    for(const file of pendingWishBuildAttachments)transfer.items.add(file);
    el('#owner-message-attachments').files=transfer.files;
  }else{
    el('#owner-message-attachments').value='';
  }
  syncDirectionAttachments();
  pendingWishBuildAttachments=[];
  el('#owner-message-dialog').showModal();
}
function developerAgents(state){return Object.values(state.agents||{}).filter(agent=>agent.active&&['engineering','development'].includes(agent.role));}
function renderDirectionNote(pending){
  const note=el('#direction-start-note'),discard=el('#direction-discard');if(!note)return;
  const state=(lastBoard&&lastBoard.state)||{}, paused=['paused','resuming'].includes(state.project_pause?.status);
  if(!pending){note.hidden=true;note.textContent='';note.classList.remove('bad');discard.hidden=true;discard.disabled=true;return;}
  note.hidden=false;discard.hidden=false;discard.disabled=false;note.classList.toggle('bad',Boolean(pending.failed));
  note.textContent=pending.blocked?'Delivery already has work, so your new direction was not sent. Your words are kept: press Give direction to read them, then use Send clarification beside Delivery to add them to its work, or discard them.'
    :pending.failed?`Your direction is saved, but ${pending.failed} could not start. Fix that (see the message above), then press Give direction again to retry, or discard it.`
    :paused?'Your direction is saved. This project is paused, so nothing starts yet. When you Resume the project and this page opens, Delivery, the Independent Reviewer and the CTO start by themselves and Delivery receives it. '+(directionStorageBroken?'This browser would not keep it: do not close this page.':'')
    :`Starting Delivery, the Independent Reviewer and the CTO, then sending your direction to Delivery. ${DIRECTION_TRUST_NOTE}`;
}
async function startMissingAgents(){
  // Only roles with no live or starting terminal are started, from the fresh count, so nothing is started twice.
  const response=await fetch(apiPath('/api/control'),{cache:'no-store'}), managed=await response.json(), counts=managed.active_counts||{};
  const failed=[], started=[], reasons=[];
  for(const [kind,name] of [['codex_delivery','Delivery'],['claude_reviewer','the Independent Reviewer'],['claude_cto','the CTO']]){
    if(Number(counts[kind]||0)>0)continue;
    if(await start(kind,'settings'))started.push(name);else{failed.push(name);reasons.push(`${name}: ${el('#notice').textContent.replace(/^Could not launch session:\s*/,'')}`);}
  }
  // start() leaves its own notice (on Linux it carries the attach command); keep it and add what the owner must know
  if(failed.length)el('#notice').textContent=`${reasons.join(' ')} Press that role's Start button to try again; nothing else is lost.`;
  else if(started.length)el('#notice').textContent=`${el('#notice').textContent} ${DIRECTION_TRUST_NOTE}`;
  return failed;
}
async function advanceDirectionStart(){
  if(directionAdvancing)return;
  const pending=readPendingDirection(); renderDirectionNote(pending);
  if(!pending||!lastBoard)return;
  const state=lastBoard.state||{};
  if(['paused','resuming'].includes(state.project_pause?.status))return;
  directionAdvancing=true;
  try{
    const sessionHasDirection=agent=>Boolean((state.owner_directions||{})[agent.session_id]?.text);
    const waiting=developerAgents(state).find(agent=>agent.task==='AWAITING_OWNER_DIRECTION'&&!sessionHasDirection(agent));
    if(waiting){
      // Owner repair 2026-11-11 round 5: "Build this" attached documents reach this point too.
      // Round 8: pendingDirectionAttachments is in-memory only and does not survive a reload or
      // a long wait past this tab's own lifetime, unlike pending.text (which already goes
      // through writePendingDirection's own localStorage round trip) — so when that in-memory
      // copy is gone, the files are rebuilt fresh from pending.wishAttachmentSource (the wish and
      // attachment ids, persisted alongside the text), reading them back from this wish's own
      // durable storage rather than from this tab's memory.
      const attachmentFiles=pendingDirectionAttachments.length?pendingDirectionAttachments:await fetchWishAttachmentFiles(pending.wishAttachmentSource);
      if(attachmentFiles.length){
        // Sent as part of this same direction message, the same way the ordinary
        // (agent-already-running) Send path already attaches files to a direction.
        const form=new FormData();
        form.append('message_type','direction'); form.append('text',pending.text);
        form.append('task_kind',pending.taskKind||(pending.documentOnly?'spec':'development'));
        form.append('document_only',(pending.taskKind||(pending.documentOnly?'spec':''))==='spec'?'1':'');
        form.append('allow_split',pending.allowSplit===true?'1':''); form.append('mobile',pending.mobile===true?'1':''); form.append('iphone',pending.iphone===true?'1':'');
        for(const file of attachmentFiles)form.append('attachments',file,file.name);
        await callMultipart('/api/agents/'+encodeURIComponent(waiting.id)+'/owner-message',form);
        pendingDirectionAttachments=[];
      }else{
        await call('/api/agents/'+encodeURIComponent(waiting.id)+'/owner-message',{message_type:'direction',text:pending.text,task_kind:pending.taskKind||(pending.documentOnly?'spec':'development'),document_only:(pending.taskKind||(pending.documentOnly?'spec':''))==='spec',allow_split:pending.allowSplit===true,mobile:pending.mobile===true,iphone:pending.iphone===true});
      }
      writePendingDirection(null); renderDirectionNote(null);
      el('#notice').textContent='Your complete direction was sent to Delivery.';
      await startMissingAgents(); return;
    }
    if(Object.values(state.owner_directions||{}).some(item=>item&&item.text===pending.text)){
      writePendingDirection(null); renderDirectionNote(null); return;   // the board already holds exactly these words (a reply was lost): nothing to send again
    }
    if(developerAgents(state).length){
      writePendingDirection({...pending,blocked:true});   // the words are kept, never deleted
      return;
    }
    if(pending.blocked){writePendingDirection({...pending,blocked:false});}
    if(pending.failed||(pending.startedAt&&Date.now()-pending.startedAt<DIRECTION_START_WAIT_MS))return;   // retried by the owner, or started moments ago (maybe by another window): wait for Delivery to report in
    writePendingDirection({...pending,startedAt:Date.now()});
    const failed=await startMissingAgents();
    if(failed.length)writePendingDirection({...readPendingDirection()||pending,failed:failed.join(' and ')});
  }catch(error){
    el('#notice').textContent='Your direction is saved but could not be sent yet: '+error.message;
  }finally{directionAdvancing=false;renderDirectionNote(readPendingDirection());}
}

const startedAfterWait=new Set();   // 'task:version' already started for an owner who chose to wait
function startAfterWait(){
  // The owner chose "Wait for the review, then start": once the reviewer's check is ready (no questions asked) the Go ahead is pressed for him, once.
  for(const box of document.querySelectorAll('.requirements-proposal')){
    const go=box.querySelector('[data-req-go]');
    if(!go)continue;
    const key=go.dataset.reqGo+':'+(box.dataset.version||1);
    if(!waitingForReview.has(key)||startedAfterWait.has(key)||!box.querySelector('[data-contract-check="ready"]'))continue;
    if(go.disabled)continue;   // paused (or already sending): not pressed and not counted as started, so it is pressed when the button works again
    startedAfterWait.add(key);
    go.dataset.auto='1';
    go.click();
  }
}
let refreshQueued=false;
async function refresh(){
  if(refreshing){refreshQueued=true;return;}   // never drop it: a state change made meanwhile must still be drawn
  refreshing=true;
  try{
    const [dashboard,managed]=await Promise.all(['/api/dashboard','/api/control'].map(async path=>{
      // a request that never answers must not freeze the page: after 15 seconds it fails and the offline notice can appear
      const limit=typeof AbortController==='function'?new AbortController():null,timer=limit?setTimeout(()=>limit.abort(),15000):null;
      let response;
      try{response=await fetch(apiPath(path),{cache:'no-store',...(limit?{signal:limit.signal}:{})});}finally{if(timer)clearTimeout(timer);}
      const value=await response.json();
      if(!response.ok)throw Error(value.error||'Project status is unavailable');
      return value;
    }));
    if(dashboard.viewer_version&&dashboard.viewer_version!==loadedViewerVersion){
      // a new page version replaces this page; not while the owner holds a selection or an unsent answer
      if(ownerHolds(document.body)){el('#notice').textContent='A new version of this page is ready. It will load when you finish what you are doing.';return;}
      window.location.reload();return;
    }
    // the page position as it is right now (after the network wait): a render may not move it
    const pinX=window.scrollX,pinY=window.scrollY;
    render(dashboard,managed);
    startAfterWait();
    if((window.scrollX!==pinX||window.scrollY!==pinY)&&typeof window.scrollTo==='function')window.scrollTo(pinX,pinY);
    renderClaudeAuthActions(managed);
    boardFailures=0;
    if(el('#notice').textContent.startsWith('Board unavailable:'))el('#notice').textContent='';
    el('.top .live').lastChild.textContent='Board connected';
    el('#board-offline')?.classList.remove('show');
  }catch(error){
    renderMachineLink(null);
    el('.top .live').lastChild.textContent='Status unavailable';
    el('#notice').textContent='Board unavailable: '+error.message;
    boardFailures+=1;
    if(boardFailures>=3){
      const overlay=el('#board-offline');
      if(overlay){
        overlay.querySelector('h2').textContent='Project connection unavailable';
        overlay.querySelector('.sub').textContent='The last known work is preserved. Its current status cannot be loaded. Retry or return to Projects.';
        const back=el('#project-nav-projects');
        const link=el('#board-offline-link');
        if(back&&link){link.href=back.href;link.hidden=false;}
        else if(link){link.hidden=true;}
        overlay.classList.add('show');
      }
    }
  }
  finally{refreshing=false;if(refreshQueued){refreshQueued=false;refresh();}}
}

async function loadHistory(force=false){
  if(historyLoading||(!force&&historyLoaded))return;
  historyLoading=true;
  const status=el('#history-search-status');
  if(status)status.textContent='Loading complete task history…';
  try{
    const response=await fetch(apiPath('/api/history'),{cache:'no-store'});
    if(!response.ok)throw Error('history unavailable');
    const data=await response.json();
    historyEntries=Array.isArray(data.task_history)?data.task_history:[];
    historyLoadedAtVersion=currentHistoryVersion;
    historyLoaded=true;
    renderHistory(historyEntries,el('#history-search')?.value||'');
  }catch(error){if(status)status.textContent='Task history could not be loaded: '+error.message;}
  finally{historyLoading=false;}
}

el('#status-dialog-close').onclick=()=>el('#status-dialog').close();
const screensView={task:'',source:'',names:[],index:0};
function showScreen(){
  const total=screensView.names.length;
  el('#screens-dialog-name').textContent=total?screensView.names[screensView.index]:'';
  el('#screens-pos').textContent=total?`${screensView.index+1} of ${total}`:'';
  el('#screens-prev').disabled=screensView.index<=0;el('#screens-next').disabled=screensView.index>=total-1;
  el('#screens-frame').src=total?apiPath(`/api/tasks/${encodeURIComponent(screensView.task)}/screens/${screensView.source}/${screensView.index}`):'about:blank';
}
document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-screens-task]');
  if(!button)return;
  el('#screens-dialog-error').textContent='';
  try{
    const response=await fetch(apiPath(`/api/tasks/${encodeURIComponent(button.dataset.screensTask)}/screens/${button.dataset.screensSource}`),{cache:'no-store'});
    const listing=await response.json();
    if(!response.ok)throw new Error(listing.error||'The screens could not be loaded.');
    Object.assign(screensView,{task:button.dataset.screensTask,source:button.dataset.screensSource,names:listing.names||[],index:0});
    showScreen();el('#screens-dialog').showModal();el('#screens-dialog-title').focus();
  }catch(error){el('#notice').textContent=error.message||'The screens could not be loaded.';}
});
el('#screens-prev').onclick=()=>{if(screensView.index>0){screensView.index-=1;showScreen();}};
el('#screens-next').onclick=()=>{if(screensView.index<screensView.names.length-1){screensView.index+=1;showScreen();}};
el('#screens-close').onclick=()=>{el('#screens-frame').src='about:blank';el('#screens-dialog').close();};
// The question card's Continue and Close wiring (Write specs); after the declarations so the node page tests, which stop at the line above, stay declarations only.
document.addEventListener('DOMContentLoaded',()=>{
  const form=el('#spec-questions-form');
  if(form)form.addEventListener('submit',submitSpecQuestions);
  const cancel=el('#spec-questions-cancel');
  if(cancel)cancel.addEventListener('click',()=>el('#spec-questions-dialog').close());
});
el('#color-close').onclick=()=>{launchChoiceToken++;el('#color-dialog').close();pendingLaunchKind='';directionAfterLaunch=false;};
el('#color-cancel').onclick=()=>{if(launchChoiceDamaged)return;const kind=pendingLaunchKind;if(kind==='codex_delivery'){const mobile=launchMobileChoice();if(mobile.mobile&&!mobile.iphone){el('#launch-choice-note').textContent='Choose iPhone.';return;}storeLaunchMobile(mobile.mobile,mobile.iphone);}launchChoiceToken++;el('#color-dialog').close();pendingLaunchKind='';if(kind==='codex_delivery')storeTaskKind(launchTaskKind());if(kind){const after=kind==='codex_delivery'&&directionAfterLaunch;directionAfterLaunch=false;if(after){pendingDirectionLaunch={kind,color:'settings',choice:null};openDirectionStart(true);return;}start(kind,'settings');}};
el('#color-form').onsubmit=event=>{event.preventDefault();if(el('#color-launch').disabled)return;const kind=pendingLaunchKind;if(kind==='codex_delivery'){const mobile=launchMobileChoice();if(mobile.mobile&&!mobile.iphone){el('#launch-choice-note').textContent='Choose iPhone.';return;}storeLaunchMobile(mobile.mobile,mobile.iphone);}const selected=el('#color-options').querySelector('input[name="terminal-color"]:checked')?.value||'settings';const choice=kind==='codex_delivery'?launchChoiceFromDialog():null;if(kind==='codex_delivery'&&!choice)return;if(kind==='codex_delivery')storeTaskKind(launchTaskKind());pendingLaunchKind='';launchChoiceToken++;el('#color-dialog').close();if(kind){const after=kind==='codex_delivery'&&directionAfterLaunch;directionAfterLaunch=false;if(after){pendingDirectionLaunch={kind,color:selected,choice};openDirectionStart(true);return;}start(kind,selected,choice);}};
el('#decision-cancel').onclick=()=>el('#decision-dialog').close();
el('#decision-form').onsubmit=submitRejection;
el('#push-cancel').onclick=()=>el('#push-dialog').close();
el('#push-form').onsubmit=submitPushInstruction;
el('#owner-message-cancel').onclick=()=>{pendingDirectionLaunch=null;el('#owner-message-dialog').close();};
el('#owner-message-form').onsubmit=submitOwnerMessage;
setupDirectionAttachments();
setupDecisionAttachments();
const closeProjectButton=el('#close-project');
if(closeProjectButton){
  closeProjectButton.onclick=()=>el('#close-project-dialog').showModal();
  el('#close-project-cancel').onclick=()=>el('#close-project-dialog').close();
}
el('#owner-message-text').oninput=editOwnerMessageText;
el('#owner-message-directive-file').onchange=loadOwnerDirectiveFile;
el('#history-search').addEventListener('input',async event=>{if(!historyLoaded||!historyLoading)await loadHistory(true);renderHistory(historyEntries,event.target.value);});
el('#history').addEventListener('toggle',event=>{if(event.target.open)loadHistory(true);});
window.addEventListener('resize',()=>{layoutDirty=true;fitTaskScroller();});
el('#codex').onclick=()=>showColorDialog('codex_delivery');
el('#claude').onclick=()=>showColorDialog('claude_reviewer');
el('#cto').onclick=()=>showColorDialog('claude_cto');
el('#stop-all').onclick=stopAllAgents;
el('#give-direction').onclick=openDirectionStart;
el('#direction-discard').onclick=()=>{writePendingDirection(null);renderDirectionNote(null);el('#notice').textContent='The saved direction was discarded. Nothing was sent.';};
el('#relaunch-preserved').onclick=async()=>{
  const ids=(el('#relaunch-preserved').dataset.sessions||'').split(',').filter(Boolean);
  for(const id of ids){
    try{await call('/api/sessions/'+encodeURIComponent(id)+'/resume-launch',{});}
    catch(error){el('#notice').textContent='Could not relaunch a preserved agent: '+error.message;await refresh();return;}
  }
  el('#notice').textContent=`Relaunch requested for ${ids.length} preserved agent${ids.length===1?'':'s'}.`;
  await refresh();
};
loadAccessPanel();
// The viewer force-reloads whenever its version changes, so an open/closed
// panel must survive a reload or the owner has to re-collapse it every time.
function rememberPanel(id){
  const node=el('#'+id);
  if(!node||typeof node.addEventListener!=='function')return;
  try{const saved=window.localStorage.getItem('panel-open:'+id);if(saved!==null)node.open=saved==='1';}catch(error){}
  node.addEventListener('toggle',()=>{try{window.localStorage.setItem('panel-open:'+id,node.open?'1':'0');}catch(error){}});
}
rememberPanel('settings-details');
rememberPanel('history');
wireTabs();
wireWishList();
wireStory();
refresh().then(()=>{if(location.hash==='#start-direction'&&!mcStartLinkDone){mcStartLinkDone=true;openStartDirection();}});
setInterval(refresh,2000);
</script>
<script>
let chatAvailable=!el('#project-chat-input')?.disabled;
let chatController=null;
let chatRequestId='';
const chatTurns=[];
const chatQuestionMaxBytes=2048;
function renderChat(){
  const history=el('#project-chat-history');
  if(!history)return;
  history.innerHTML=chatTurns.length?chatTurns.map(turn=>`<div class="chat-turn chat-question"><strong>You</strong>\n${esc(turn.question)}</div><div class="chat-turn chat-answer"><strong>Project assistant</strong>\n${esc(turn.answer)}</div>`).join(''):'<div class="chat-empty">Ask anything about this project — what has been finished so far, whether something was already done, status, reviews, blockers, or what you should do next. Answers cover every task this project has recorded. Chat is read-only and cannot make changes.</div>';
  history.scrollTop=history.scrollHeight;
}
function chatToken(){return el('#project-chat')?.dataset.actionToken||'';}
function chatBytes(value){return new TextEncoder().encode(String(value||'')).byteLength;}
function setChatBusy(busy){
  const send=el('#project-chat-send'),cancel=el('#project-chat-cancel'),input=el('#project-chat-input');
  if(!send)return;
  send.disabled=busy;cancel.hidden=!busy;input.setAttribute('aria-busy',busy?'true':'false');
}
async function sendChat(event){
  event?.preventDefault();
  if(chatController)return;
  const input=el('#project-chat-input'),status=el('#project-chat-status'),question=input.value.trim(),bytes=chatBytes(question);
  status.className='project-chat-status';
  if(!chatAvailable){status.className='project-chat-status project-chat-error';status.textContent=el('#project-chat-locked')?.textContent||'Project chat needs your OpenAI API key. Add it in Settings to switch chat on.';return;}
  if(!question){status.textContent='Write a project question first.';input.focus();return;}
  if(bytes>chatQuestionMaxBytes){status.className='project-chat-status project-chat-error';status.textContent=`Question is ${bytes.toLocaleString()} bytes; the limit is ${chatQuestionMaxBytes.toLocaleString()}.`;input.focus();return;}
  chatRequestId=crypto.randomUUID();chatController=new AbortController();setChatBusy(true);status.textContent='Checking current project facts…';
  try{
    const response=await fetch(apiPath('/api/project-chat'),{method:'POST',headers:{'Content-Type':'application/json','X-Harness-Chat-Action':chatToken()},body:JSON.stringify({request_id:chatRequestId,question}),signal:chatController.signal});
    const data=await response.json();
    if(!response.ok)throw Error(data.error||'Project chat failed.');
    chatTurns.push({question,answer:String(data.answer||'')});while(chatTurns.length>20)chatTurns.shift();
    input.value='';renderChat();status.textContent=data.unknown?'No supported project fact was available.':data.moved_on?'Answered from the project as it was when you asked; it has changed since.':'Answered from the current project snapshot.';
  }catch(error){
    status.className='project-chat-status project-chat-error';
    status.textContent=error.name==='AbortError'?'Request cancelled.':`Chat error: ${error.message}`;
  }finally{chatController=null;chatRequestId='';setChatBusy(false);input.focus();}
}
async function cancelChat(){
  const requestId=chatRequestId,controller=chatController;
  if(!requestId||!controller)return;
  controller.abort();
  try{await fetch(apiPath('/api/project-chat/cancel'),{method:'POST',headers:{'Content-Type':'application/json','X-Harness-Chat-Action':chatToken()},body:JSON.stringify({request_id:requestId})});}catch(error){}
}
function clearChat(){
  if(chatController)return;
  chatTurns.splice(0);renderChat();el('#project-chat-status').textContent='Conversation cleared. Project facts were not changed.';el('#project-chat-input').focus();
}
document.addEventListener('click',async event=>{
  const go=event.target.closest('[data-req-go]'),mod=event.target.closest('[data-req-modify]');
  if(!go&&!mod)return;
  const task=(go||mod).dataset.reqGo||(go||mod).dataset.reqModify;
  if(go){
    if(go.dataset.auto!=='1'&&!confirm('Accept these requirements as the task contract? Delivery will record them and begin work.'))return;   // not asked again when the owner already chose to wait and then start
    go.disabled=true;
    const note=el(`#req-decision-note-${CSS.escape(task)}`);
    const box=go.closest('.requirements-proposal');
    try{
      const skills=box?[...box.querySelectorAll('[data-skill-tick]:checked')].map(c=>c.dataset.skillTick):[];
      await call(`/api/tasks/${encodeURIComponent(task)}/requirements-decision`,{decision:'go_ahead',version:box?.dataset.version,token:box?.dataset.token||'',small_change:Boolean(box?.querySelector('[data-small-change]')?.checked),skills});
      if(note)note.textContent='Recorded. Delivery has been told to record the contract and begin.';
      await refresh();
    }catch(error){if(note)note.textContent='Could not record the decision: '+error.message;go.disabled=false;startedAfterWait.delete(task+':'+((box&&box.dataset.version)||1));}   // a failed press may be tried again
    return;
  }
  openRequirementsModify(task);
});
document.addEventListener('click',event=>{
  const wait=event.target.closest('[data-req-wait]');
  if(!wait)return;
  const box=wait.closest('.requirements-proposal');
  waitingForReview.add(wait.dataset.reqWait+':'+((box&&box.dataset.version)||1));   // kept across the card's redraws, so the choice stays visible
  refresh();
});
document.addEventListener('click',async event=>{
  const answer=event.target.closest('[data-cq-answer]');
  if(!answer)return;
  const task=answer.dataset.cqAnswer,box=answer.closest('.requirements-proposal'),note=el(`#req-decision-note-${CSS.escape(task)}`);
  const answers=[];
  for(const field of box.querySelectorAll('[data-cq]')){
    const picked=field.querySelector('input[type=radio]:checked'),other=field.querySelector('[data-cq-other]').value.trim();
    if(picked&&picked.value==='other'&&!other){if(note)note.textContent='Write your own answer in the box next to “Other”, or pick one of the listed answers.';return;}
    answers.push({question:Number(field.dataset.cq),choice:picked&&picked.value!=='other'?Number(picked.value):null,other:picked&&picked.value==='other'?other:''});
  }
  if(!confirm('Send your answers? They are added to the requirements, and you can still go ahead or wait for the reviewer to update its tests.'))return;
  answer.disabled=true;
  try{
    await call(`/api/tasks/${encodeURIComponent(task)}/requirements-decision`,{decision:'answer',version:box.dataset.version,token:box.dataset.token||'',answers});
    if(note)note.textContent='Recorded. Your answers were added to the requirements.';
    await refresh();
  }catch(error){if(note)note.textContent='Could not record the decision: '+error.message;answer.disabled=false;}
});
document.addEventListener('click',async event=>{
  const choice=event.target.closest('[data-aq-choice]'),send=event.target.closest('[data-aq-send]');
  if(!choice&&!send)return;
  const id=(choice||send).dataset.aq||send.dataset.aqSend;
  const note=document.querySelector(`[data-aq-note="${CSS.escape(id)}"]`);
  const text=document.querySelector(`[data-aq-text="${CSS.escape(id)}"]`)?.value.trim()||'';
  if(send&&!text){if(note)note.textContent='Write your answer first, or press one of the listed answers.';return;}
  (choice||send).disabled=true;
  try{
    await call(`/api/agent-questions/${encodeURIComponent(id)}/answer`,choice?{choice:Number(choice.dataset.aqChoice)}:{answer:text});
    await refresh();
  }catch(error){if(note)note.textContent='Could not send the answer: '+error.message;(choice||send).disabled=false;}
});
document.addEventListener('click',async event=>{
  const button=event.target.closest?event.target.closest('[data-copy-key]'):null;
  if(!button)return;
  const text=copyTexts.get(button.dataset.copyKey);
  if(text===undefined)return;
  let done=false;
  try{if(navigator.clipboard&&typeof navigator.clipboard.writeText==='function'){await navigator.clipboard.writeText(text);done=true;}}catch(error){done=false;}
  if(done){button.textContent='Copied';setTimeout(()=>{button.textContent='Copy';},2000);return;}
  // no clipboard (or it refused): the same text is put in a box and selected, one keystroke away from the owner's clipboard
  const parent=button.parentElement;
  parent?.querySelector('.copy-fallback')?.remove();
  const area=document.createElement('textarea');
  area.value=text;area.readOnly=true;area.className='copy-fallback';area.setAttribute('aria-label','The text to copy');area.style.cssText='display:block;width:100%;height:120px;margin-top:6px';
  button.insertAdjacentElement('afterend',area);
  area.focus({preventScroll:true});area.select();
  let ok=false;try{ok=document.execCommand('copy');}catch(error){ok=false;}
  button.textContent=ok?'Copied':(/Mac/i.test(navigator.platform||'')?'The text is selected: press ⌘C':'The text is selected: press Ctrl+C');
});
document.addEventListener('change',async event=>{
  const box=event.target.closest?event.target.closest('[data-security-task]'):null;
  if(!box)return;
  const task=box.dataset.securityTask,enhanced=Boolean(box.checked);
  securityPending[task]=true;securityNotice[task]='';box.disabled=true;
  try{
    const result=await call(`/api/tasks/${encodeURIComponent(task)}/security`,{enhanced});
    securityNotice[task]=result.notified?`Saved: enhanced security ${enhanced?'On':'Off'}. Delivery has been told.`:`Saved: enhanced security ${enhanced?'On':'Off'}. Delivery was not notified; it reads the board before its next step, or restart its agent.`;
  }catch(error){securityNotice[task]='Could not save: '+error.message;}
  delete securityPending[task];
  await refresh();
});
// task build-skill-library, repair (reviewer finding): the "N of 12 chosen" counter was set
// once at render time and never updated when the owner ticked or unticked a skill. Recompute it
// from the real checked boxes on every change, purely client-side (no network call, like the
// small-change tick already next to it).
function refreshSkillCount(block){
  const checked=block.querySelectorAll('[data-skill-tick]:checked').length;
  const counter=block.querySelector('.skills-count');
  if(counter)counter.textContent=`${checked} of ${block.dataset.skillTotal||12} chosen`;
}
document.addEventListener('change',event=>{
  const input=event.target.closest?event.target.closest('[data-skill-tick]'):null;
  if(!input)return;
  const block=input.closest('[data-skills-block]');
  if(!block)return;
  refreshSkillCount(block);
});
let requirementsModifyTask='';
function openRequirementsModify(task){
  requirementsModifyTask=task; directionLauncher=false; setAttachmentFields(true); setTaskKindField(false);
  el('#owner-message-title').textContent='Modify the requirements';
  el('#owner-message-help').textContent='Describe what should change in the proposed requirements. Delivery revises them and files a new proposal for your Go ahead. Sent as one complete message.';
  el('#owner-message-submit').textContent='Send requirements change';
  el('#owner-message-text').value=''; el('#owner-message-directive-file').value=''; el('#owner-message-attachments').value=''; syncDirectionAttachments(); el('#owner-message-error').textContent=''; el('#owner-message-submit').disabled=false; updateOwnerMessageCount();
  el('#owner-message-dialog').showModal();
}
const chatForm=el('#project-chat-form');
el('#agent-view-close').onclick=()=>el('#agent-view-dialog').close();
el('#agent-view-dialog').addEventListener('close',()=>{agentViewGeneration++;agentViewSession='';clearTimeout(agentViewTimer);if(agentTerminal){agentTerminal.dispose();agentTerminal=null;}});
if(chatForm){
  chatForm.onsubmit=sendChat;
  el('#project-chat-cancel').onclick=cancelChat;
  el('#project-chat-clear').onclick=clearChat;
  el('#project-chat-input').addEventListener('keydown',event=>{if((event.metaKey||event.ctrlKey)&&event.key==='Enter'){event.preventDefault();sendChat(event);}});
  renderChat();
}
</script>
</body></html>"""


def content_disposition(kind: str, name: str) -> str:
    """Build a Content-Disposition header value that is safe for any file name.

    HTTP headers carry latin-1 only; a name such as a macOS screenshot's
    ("Screenshot ... 10.37.05\u202fAM.png", with a narrow no-break space) used to
    crash the reply, so the browser got nothing. The plain filename= part is an
    ASCII stand-in; filename*= (RFC 5987) carries the real name, percent-encoded.
    """
    name = str(name or "attachment").replace("\r", " ").replace("\n", " ")
    plain = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in name) or "attachment"
    return f"{kind}; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


def viewer_version() -> str:
    """Version the exact page so an already-open browser reloads after a change."""
    return hashlib.sha256(PAGE.encode("utf-8")).hexdigest()[:12]


def rendered_page(project_name: str = "", project_description: str = "", manager_url: str = "",
                  project_id: str = "", manager_action_token: str = "",
                  chat_action_token: str = "", runtime: dict | None = None,
                  api_prefix: str = "", chat_availability: dict | None = None) -> str:
    """The served page; project identity is shown when a manager opened us.

    Defaults reproduce the historical standalone page exactly, so a viewer
    launched directly (no manager) is unchanged.
    """
    import html as _html
    name = _html.escape(project_name.strip()) if project_name and project_name.strip() else ""
    description = _html.escape(project_description.strip()) if project_description and project_description.strip() else ""
    manager_root = manager_url.strip().rstrip("/") if manager_url and manager_url.strip() else ""
    url = _html.escape(manager_root + "/", quote=True) if manager_root else ""
    close_url = ""
    if (manager_url and manager_url.strip() and project_id and project_id.strip()
            and manager_action_token and manager_action_token.strip()):
        close_url = _html.escape(
            manager_url.strip().rstrip("/") + "/projects/" + quote(project_id.strip(), safe="") + "/close",
            quote=True,
        )
    runtime_commit = str((runtime or {}).get("commit", ""))
    api_prefix = str(api_prefix or "").rstrip("/")
    if api_prefix and (not api_prefix.startswith("/") or not re.fullmatch(r"/[A-Za-z0-9/_-]+", api_prefix)):
        raise ValueError("browser API prefix is invalid")
    page = PAGE.replace("__VIEWER_VERSION__", viewer_version()).replace(
        "__RUNTIME_COMMIT__", _html.escape(runtime_commit, quote=True),
    ).replace("__RUNTIME_MANAGED__", "true" if project_id else "false").replace(
        "__API_PREFIX__", json.dumps(api_prefix),
    ).replace("__MANAGER_ROOT__", json.dumps(manager_root)).replace(
        "__PROJECT_ID__", json.dumps(project_id.strip() if project_id and project_id.strip() else ""),
    )
    chat_panel = ""
    if project_id and chat_action_token:
        token = _html.escape(chat_action_token, quote=True)
        availability = chat_availability or {"available": True, "reason": ""}
        chat_ready = bool(availability.get("available"))
        # Rendered disabled, not styled disabled: a page that loads without a
        # working key must never offer a composer that cannot answer.
        locked = "" if chat_ready else " disabled"
        notice = _html.escape(str(availability.get("reason", "")))
        chat_panel = (
            f'<section class="panel project-chat-panel" id="project-chat" data-action-token="{token}" aria-labelledby="project-chat-title">'
            '<div class="project-chat-head"><div><h2 id="project-chat-title">Ask about this project</h2><p>Answers use verified facts for this opened project only.</p></div><button class="secondary" type="button" id="project-chat-clear">Clear</button></div>'
            '<div class="project-chat-history" id="project-chat-history" role="log" aria-live="polite" aria-label="Project chat conversation"></div>'
            f'<p class="project-chat-locked" id="project-chat-locked" role="status"{"" if not chat_ready else " hidden"}>{notice}</p>'
            f'<form id="project-chat-form"><label for="project-chat-input">Question</label><textarea id="project-chat-input" rows="3" placeholder="What have we finished so far?" aria-describedby="project-chat-status"{locked}></textarea>'
            f'<div class="project-chat-actions"><button type="submit" id="project-chat-send"{locked}>Send</button><button class="secondary" type="button" id="project-chat-cancel" hidden>Cancel</button><span class="project-chat-status" id="project-chat-status" role="status" aria-live="polite"></span></div></form></section>'
        )
    page = page.replace("__PROJECT_CHAT_PANEL__", chat_panel)
    project_nav = ""
    if manager_root and project_id and project_id.strip():
        project_path = (api_prefix or "/project") + "/"
        projects_url = _html.escape(manager_root + "/", quote=True)
        mission_url = _html.escape(manager_root + project_path, quote=True)
        settings_url = _html.escape(manager_root + "/?page=settings", quote=True)
        help_url = _html.escape(manager_root + "/?page=help", quote=True)
        project_nav = (
            '<header class="project-topbar" id="project-navigation">'
            f'<a class="project-brand" href="{projects_url}" aria-label="NoMoreHappyPath projects"><img src="favicon.png?v=2" alt="" aria-hidden="true" style="width:30px;height:30px;border-radius:8px;object-fit:contain"><span>NoMoreHappyPath</span></a>'
            '<nav class="project-nav" aria-label="Primary navigation">'
            f'<a id="project-nav-projects" href="{projects_url}">Projects</a>'
            f'<a href="{mission_url}" aria-current="page">Mission Control</a>'
            f'<a href="{settings_url}">Settings</a>'
            f'<a href="{help_url}">Help</a>'
            '</nav><div class="project-nav-status"><i class="dot" aria-hidden="true"></i><span>Project open</span></div></header>'
        )
    page = page.replace("__PROJECT_NAV__", project_nav)
    if name:
        # Whole-tag substitution keeps the literal defaults inside PAGE itself,
        # so viewer_version() (the PAGE digest that drives browser reload and
        # the launcher's restart contract) still covers the template text.

        page = page.replace("<h1>NoMoreHappyPath Mission Control</h1>", f"<h1>{name}</h1>", 1)
        page = page.replace('<div class="eyebrow">Local delivery system</div>',
                            '<div class="eyebrow">NoMoreHappyPath Mission Control</div>', 1)
    machine_link = ""
    if manager_root and project_id and project_id.strip():
        machine_link = (
            '<a class="machine-link" id="project-test-machine" href="'
            + _html.escape(manager_root + "/?machine=" + quote(project_id.strip(), safe=""), quote=True)
            + '">Test machine</a>'
        )
    if close_url:
        action_token = _html.escape(manager_action_token.strip(), quote=True)
        page = page.replace(
            "__PROJECT_CONTROLS__",
            '<div class="project-controls">' + machine_link + '<button class="stop" id="close-project" type="button">Close project</button></div>',
        )
        page = page.replace(
            "__PROJECT_CLOSE_DIALOG__",
            f'<dialog id="close-project-dialog" aria-labelledby="close-project-title"><form class="modal" method="post" action="{close_url}"><input type="hidden" name="action_token" value="{action_token}"><h2 id="close-project-title">Close project?</h2><p class="sub">Mission Control will stop. Saved tasks, reviews, evidence, and project files remain unchanged.</p><div class="modal-actions"><button class="secondary" id="close-project-cancel" type="button">Cancel</button><button class="stop" type="submit">Close project</button></div></form></dialog>',
        )
    else:
        page = page.replace(
            "__PROJECT_CONTROLS__", f'<div class="project-controls">{machine_link}</div>' if machine_link else "",
        ).replace("__PROJECT_CLOSE_DIALOG__", "")
    page = page.replace("__RESUME_LINK__", url or "#")
    page = page.replace("__PROJECT_DESC__", f'<div class="sub">{description}</div>' if description else "")
    return page


def payload(root: Path) -> dict:
    """Build the JSON payload for root by taking a fresh board snapshot. Return a dict with the current timestamp and state."""
    state = board.snapshot(root)
    return {"updated": board.now(), "state": state}


def _compact_dashboard_state(
    state: dict,
    live_tasks: list[str] | None = None,
    live_session_ids: set[str] | None = None,
    root: Path | None = None,
) -> dict:
    """Project only live UI state; history is served separately on demand."""
    live = set(live_tasks or [])
    connected = set(live_session_ids or [])
    compact = json.loads(json.dumps({
        key: value for key, value in state.items()
        # delivery_attempt_failures: whole request copies the page never read; item 24 sends plain-word summaries instead
        if key not in {"archive", "events", "qa_requests", "qa_request_index", "delivery_attempt_failures"}
    }))
    # item 24: the plain words come from the complete state, before the live-only filtering below, and are redacted
    compact["failure_words"] = state.get("failure_words") or failure_words.failures_for_state(state, live, board._redact_secrets)
    for hold in (compact.get("control_plane_holds") or {}).values():
        if isinstance(hold, dict) and "reason" in hold:
            hold["reason"] = board._redact_secrets(hold["reason"])
    events = list(state.get("events", []))
    latest: dict[str, str] = {}
    for event in events:
        task = event.get("task")
        if task:
            latest[task] = event.get("at", "")
    compact["events"] = events[-50:]
    compact["latest_event_at_by_task"] = latest
    compact["agents"] = {
        key: value for key, value in (state.get("agents") or {}).items()
        if value.get("status") == "paused" or value.get("active") or (
            value.get("role") in board.DEVELOPER_ROLES
            and value.get("task") != board.AWAITING_OWNER_DIRECTION
            and value.get("session_id") in connected
        )
    }
    live_requests: dict[str, dict] = {}
    for task in live:
        candidates = [
            (key, value) for key, value in (state.get("qa_requests") or {}).items()
            if value.get("task") == task
        ]
        candidates.extend(
            (key, value) for key, value in (state.get("qa_request_index") or {}).items()
            if value.get("task") == task and key not in {item[0] for item in candidates}
        )
        candidates.sort(key=lambda item: _ledger_sort_key(item[1]), reverse=True)
        active = [item for item in candidates if item[1].get("status") in {"authoring", "open", "reserved", "claimed", "suspended"}]
        selected = (active + [item for item in candidates if item not in active])[:DASHBOARD_REVIEW_LIMIT_PER_TASK]
        for key, value in selected:
            live_requests[key] = value
    compact["qa_requests"] = json.loads(json.dumps(live_requests))
    compact["qa_request_index"] = {}
    compact["archive"] = []
    for key in (
        "task_chunks", "delivery_plans", "task_briefs", "task_baselines",
        "task_workspaces", "releases", "release_decisions", "release_repairs",
        "requirement_confirmations", "owner_clarifications", "git_reintegration_required",
    ):
        compact[key] = {
            task: value for task, value in (state.get(key) or {}).items()
            if task in live
        }
    # 2026-11-09 (owner): releases of NoMoreHappyPath's own tasks were frozen as "not an app to open" before the app knew its own start
    # script. Only that one case is corrected, for the page; the stored decision is untouched and no other release is recomputed.
    from harness import release_preview as _release_preview  # deferred: release_preview imports this module's neighbours
    for task, release in (compact.get("releases") or {}).items():
        if isinstance(release, dict) and release.get("app_openable") is False and _release_preview.is_harness_checkout(
                (compact.get("task_workspaces") or {}).get(task) or ""):
            compact["releases"][task] = {**release, "app_openable": True}   # a copy: the stored record is shared with the live state
    # an agent's open question to the owner (shown in the banner with its answer box)
    compact["agent_questions"] = {key: value for key, value in (state.get("agent_questions") or {}).items() if value.get("status") == "open"}
    # Owner 2026-10-12: the page shows the COMPUTED enhanced-security record
    # (a task reviewed before this feature is locked even without an entry).
    compact["task_security"] = {task: board.task_security_state(state, task) for task in live}
    # 2026-10-25: one plain line per task of what it has used so far, counted from the board's own records (information only)
    compact["task_usage"] = {task: review_cost.usage(state, task) for task in live}
    # 2026-10-27: what each task and the project cost in agent work, API-equivalent (information only; a yardstick, never a bill)
    if root is not None:
        cost = cost_center.summarize(board.board_dir(root))
        compact["task_cost"] = {task: {"line": cost_center.task_line(cost, task)} for task in live}
        compact["project_cost"] = {"line": cost_center.project_line(cost)}
    # 2026-10-26: the latest difficulty note per role, one plain line per task (information only)
    compact["task_difficulty"] = {task: {"line": difficulty_note.line(state, task)} for task in live}
    compact["task_kinds"] = {task: (state.get("task_kinds") or {}).get(task, "development") for task in live}
    # owner 2026-11-25: whether this computer can even try to build/run an iPhone app, read fresh each
    # time (never persisted) so the "Give direction" dialog greys the iPhone choice correctly.
    compact["host_is_mac"] = board.host_is_macos()
    # 2026-10-26: which changed files no test notices, one plain line per task (information only)
    compact["task_revert_proof"] = {task: {"line": revert_proof.line((state.get("revert_proofs") or {}).get(task))} for task in live}
    # 2026-09-27: an accepted task is no longer live, so its decision is not in
    # the projection above; the Stop prompt still has to know its Delivery is
    # finished. Only tasks whose Delivery agent is still on the page.
    accepted = {
        task for task, decision in (state.get("release_decisions") or {}).items()
        if (decision or {}).get("decision") == "accepted"
    } | set((state.get("git_acceptances") or {}).keys())
    compact["stopped_tasks"] = {task: value for task, value in _stopped_tasks(state).items() if task in live}
    compact["accepted_tasks"] = sorted({
        str(value.get("task")) for value in compact["agents"].values()
        if value.get("task") in accepted
    })
    # Backlog #7: the last few things the harness did by itself, newest first.
    compact["harness_actions"] = _harness_actions(state)
    # Backlog #9: each card says what clears it; an expired card is never
    # shown, even before the watchdog's next sweep marks it done.
    current = datetime.now(timezone.utc)
    compact["owner_actions"] = {}
    for key, value in (state.get("owner_actions") or {}).items():
        if value.get("status") != "open":
            continue
        card = board._classify_owner_action(state, dict(value))
        expires = board.owner_action_expires_at(card)
        if expires is not None and expires <= current:
            continue
        compact["owner_actions"][key] = {**card, "clears_when": board.owner_action_clears_when(card, current)}
    # item 24: a hold recorded before holds raised their own card (or whose card was lost) is still shown, in plain
    # words. Display only: nothing is written to the board.
    concluded = set(state.get("cancelled_tasks") or {}) | {
        str(task) for task, decision in (state.get("release_decisions") or {}).items()
        if isinstance(decision, dict) and decision.get("decision") == "accepted"
    } | {
        str(task) for task, record in (state.get("releases") or {}).items()
        if isinstance(record, dict) and record.get("status") in {"VISUAL_TEST_REQUIRED", "ACCEPTED"}
    }
    carded = {str(card.get("hold_task")) for card in compact["owner_actions"].values() if card.get("hold_task")}
    for held_task, hold in (state.get("control_plane_holds") or {}).items():
        if not isinstance(hold, dict) or hold.get("status") != "open":
            continue
        task = str(hold.get("task") or held_task)
        if task in concluded or task in carded:
            continue
        text = failure_words.hold_card(
            task, hold.get("source"), hold.get("reason"),
            board.hold_clear_command(root, task, str(hold.get("source") or "")) if root is not None else "", board._redact_secrets)
        compact["owner_actions"][f"hold-{task}"] = {
            "id": f"hold-{task}", **text, "task": task, "for_agent": "", "kind": "task", "status": "open",
            "agent_id": "system", "recorded_at": str(hold.get("recorded_at") or ""), "outcome": "", "done_at": "",
            "hold_task": task, "clears_when": board.owner_action_clears_when({"hold_task": task}),
        }
    active_sessions = {value.get("session_id") for value in compact["agents"].values() if value.get("session_id")}
    compact["owner_directions"] = {
        session: value for session, value in (state.get("owner_directions") or {}).items()
        if session in active_sessions
    }
    compact["owner_messages"] = [
        value for value in (state.get("owner_messages") or [])
        if not value.get("task") or value.get("task") in live
    ]
    # 2026-10-15: failures the CTO must route before it may report "waiting" (the CTO row shows them)
    compact["route_obligations"] = [dict(item) for item in (state.get("route_obligations") or []) if isinstance(item, dict)]
    compact["archive"] = []
    compact.pop("qa_request_index", None)
    compact["deferred_findings"] = {}
    return compact


def latest_owner_direction(state: dict) -> str:
    """Return the preserved, owner-authored direction for the current view."""
    for event in reversed(state.get("events", [])):
        if event.get("kind") == "task_begun" and event.get("owner_direction"):
            return contract.normalize_owner_direction(event["owner_direction"])
    for value in reversed(list(state.get("owner_directions", {}).values())):
        if value.get("text"):
            return contract.normalize_owner_direction(value["text"])
    return ""


def owner_directions_by_task(state: dict) -> dict[str, str]:
    """Preserve every in-flight task's own owner direction for the viewer."""
    directions: dict[str, str] = {}
    for agent in state.get("agents", {}).values():
        task = agent.get("task", "")
        if not task or task == board.AWAITING_OWNER_DIRECTION:
            continue
        value = board.owner_direction_for_task(state, agent["id"], task)
        if value:
            directions[task] = value
    for event in state.get("events", []):
        if event.get("kind") != "task_begun" or not event.get("task") or not event.get("owner_direction"):
            continue
        directions.setdefault(event["task"], contract.normalize_owner_direction(event["owner_direction"]))
    return directions


def requirement_confirmations_by_task(state: dict) -> dict[str, dict]:
    """Return the final clarified requirements without altering the original direction."""
    return {
        task: value
        for task, value in (state.get("requirement_confirmations") or {}).items()
        if isinstance(value, dict) and value.get("text")
    }


def _owner_direction_for_history(state: dict, task: str, contract_value: dict) -> str:
    """Return the exact persisted owner direction belonging to one task."""
    task_agent_ids = {
        event.get("agent_id")
        for event in state.get("events", [])
        if event.get("task") == task
        and event.get("kind") in {"task_begun", "task_resumed"}
        and event.get("agent_id")
    }
    task_agent_ids.update(
        agent.get("id")
        for agent in state.get("agents", {}).values()
        if agent.get("task") == task and agent.get("id")
    )
    original = next(
        (
            message.get("text", "")
            for message in state.get("owner_messages", [])
            if message.get("type") == "direction"
            and message.get("agent_id") in task_agent_ids
            and message.get("text")
        ),
        "",
    )
    if original:
        return contract.normalize_owner_direction(original)
    for agent_id in task_agent_ids:
        value = board.owner_direction_for_task(state, agent_id, task)
        if value:
            return value
    for event in reversed(state.get("events", [])):
        if event.get("kind") == "task_begun" and event.get("task") == task and event.get("owner_direction"):
            return contract.normalize_owner_direction(event["owner_direction"])
    # Contracts created before task_begun stored the owner's exact request as
    # their objective. This is the durable fallback for older history records.
    return contract.normalize_owner_direction(contract_value.get("objective", ""))


def _task_names_from_state(state: dict, contracts: dict) -> set[str]:
    """Collect every durable task identity without treating it as live work."""
    names = set((state.get("task_chunks") or {}).keys())
    names.update((state.get("delivery_plans") or {}).keys())
    names.update(item.get("task", "") for item in (state.get("qa_requests") or {}).values())
    names.update(item.get("task", "") for item in (state.get("qa_request_index") or {}).values())
    names.update(
        entry.get("value", {}).get("task", "")
        for entry in (state.get("archive") or [])
        if entry.get("kind") == "qa_request"
    )
    names.update((state.get("task_briefs") or {}).keys())
    names.update((state.get("releases") or {}).keys())
    names.update((state.get("release_decisions") or {}).keys())
    names.update((state.get("release_repairs") or {}).keys())
    names.update((state.get("requirement_confirmations") or {}).keys())
    names.update(value.get("task", "") for value in (state.get("agents") or {}).values())
    names.update(
        event.get("task", "")
        for event in (state.get("events") or [])
        if event.get("kind") in {
            "task_begun", "development_complete", "visual_test_required",
            "owner_release_decision_recorded", "release_repair_claimed",
        }
    )
    names.update(contracts.keys())
    cancelled = set((state.get("cancelled_tasks") or {}).keys())
    cancelled.update(
        event.get("task", "") for event in (state.get("events") or [])
        if event.get("kind") == "task_cancelled"
    )
    return {
        name for name in names
        if name and name not in {board.AWAITING_OWNER_DIRECTION, "GLOBAL_MONITOR", "REVIEW_QUEUE"} and name not in cancelled
    }


def _task_requests(state: dict, task: str) -> list[dict]:
    """Collect every QA request for task found in state's live, archived, and indexed stores. Return the combined list with duplicates by id removed."""
    current = [value for value in (state.get("qa_requests") or {}).values() if value.get("task") == task]
    archived = [
        entry.get("value", {})
        for entry in (state.get("archive") or [])
        if entry.get("kind") == "qa_request" and entry.get("value", {}).get("task") == task
    ]
    current_ids = {value.get("id") for value in current}
    archived_ids = {value.get("id") for value in archived}
    indexed = [
        value for value in (state.get("qa_request_index") or {}).values()
        if value.get("task") == task and value.get("id") not in current_ids | archived_ids
    ]
    return current + archived + indexed


OWNER_DESCRIPTION_FALLBACK = "A recorded check has no plain-language summary."
OWNER_DESCRIPTION_LEGACY_HEADERS = (
    "description", "scenario", "action or induced fault", "dimension",
    "expected system response",
)
OWNER_DESCRIPTION_COMMAND = re.compile(
    r"(?:^|\s)(?:python\d*|pytest|npm|pnpm|yarn|node|curl|git|bash|zsh|sh)\b|`|--[a-z]",
    re.I,
)
OWNER_DESCRIPTION_PATH_OR_HASH = re.compile(
    r"(?:^|\s)(?:\.?\.?/|~?/|[A-Za-z]:[\\/])\S+|\b[0-9a-f]{32,64}\b",
    re.I,
)
OWNER_DESCRIPTION_ID_OR_STATE = re.compile(
    r"^(?:S-[A-Z0-9._:-]+|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|[a-z0-9]+(?:-[a-z0-9]+){2,})$"
)


def _safe_owner_description(value: object) -> str:
    """Return display-safe authored prose, never a technical fallback field."""
    text = " ".join(str(value or "").split())
    if not text or len(text) > contract.OWNER_DESCRIPTION_MAX_LENGTH:
        return ""
    if contract.OWNER_DESCRIPTION_CONTROL.search(str(value or "")):
        return ""
    if OWNER_DESCRIPTION_COMMAND.search(text) or OWNER_DESCRIPTION_PATH_OR_HASH.search(text):
        return ""
    if OWNER_DESCRIPTION_ID_OR_STATE.fullmatch(text):
        return ""
    words = re.findall(r"[A-Za-z][A-Za-z'-]+", text)
    if len(words) < 3 or not any(len(word) >= 5 for word in words):
        return ""
    return text


def _path_within(path: Path, roots: list[Path]) -> bool:
    """Check whether the resolved path falls inside any of the given roots. Return True on the first match, False otherwise."""
    try:
        resolved = path.resolve(strict=False)
    except OSError:
        return False
    for root in roots:
        try:
            resolved.relative_to(root.resolve(strict=False))
            return True
        except (OSError, ValueError):
            continue
    return False


def _task_evidence_roots(root: Path, state: dict, task: str) -> list[Path]:
    """Gather the directories under root where task's evidence may live, including the code and data roots plus any task or subtask workspaces recorded in state. Return the list of candidate paths."""
    context = project_context(root)
    values = [context.code_root, context.data_root]
    workspace = (state.get("task_workspaces") or {}).get(task)
    if workspace:
        values.append(Path(str(workspace)))
    for subtask_workspace in ((state.get("subtask_workspaces") or {}).get(task) or {}).values():
        if subtask_workspace:
            values.append(Path(str(subtask_workspace)))
    return values


def _verified_scenario_outcomes(bundle: object, evidence_root: Path | None = None) -> tuple[dict[str, str], set[str]]:
    """Derive row truth from intact scenario-linked execution output only."""
    if not isinstance(bundle, dict):
        return {}, set()
    scenario_ids = [value for value in bundle.get("scenario_ids", []) if isinstance(value, str)]
    exception_ids = {
        value for value in bundle.get("approved_exception_ids", [])
        if isinstance(value, str) and value in scenario_ids
    }
    if not scenario_ids:
        return {}, set()
    evidence_value = bundle.get("certified_evidence") or bundle.get("evidence")
    expected_digest = bundle.get("certified_evidence_sha256") or bundle.get("evidence_sha256")
    if not evidence_value or not expected_digest:
        return {}, set()
    evidence_path = Path(str(evidence_value))
    if evidence_root is not None and not _path_within(evidence_path, [project_context(evidence_root).data_root]):
        return {}, set()
    try:
        payload = evidence_path.read_bytes()
    except OSError:
        return {}, set()
    if hashlib.sha256(payload).hexdigest() != str(expected_digest):
        return {}, set()
    try:
        evidence_text = payload.decode("utf-8")
    except UnicodeError:
        return {}, set()
    outcomes: dict[str, str] = {}
    current = ""
    allowed = set(scenario_ids) - exception_ids
    for line in evidence_text.splitlines():
        scenario = re.fullmatch(r"\s*scenario:\s*(\S+)\s*", line, re.I)
        if scenario:
            current = scenario.group(1) if scenario.group(1) in allowed else ""
            continue
        result = re.fullmatch(r"\s*result:\s*(PASS(?:ED)?|FAIL(?:ED)?|ERROR)\s*", line, re.I)
        if current and result:
            outcomes[current] = "passed" if result.group(1).upper().startswith("PASS") else "failed"
            current = ""
    if set(outcomes) != allowed:
        return {}, set()
    executed = len(outcomes)
    recorded_count = bundle.get("executed_count")
    if recorded_count not in {executed, sum(value == "passed" for value in outcomes.values())}:
        return {}, set()
    return outcomes, exception_ids


def _verified_delivery_scenario_ids(bundle: object) -> set[str]:
    """Backward-compatible helper used by older callers and tests."""
    outcomes, _ = _verified_scenario_outcomes(bundle)
    return {scenario_id for scenario_id, outcome in outcomes.items() if outcome == "passed"}


def _scenario_rows_for_view(path: Path) -> list[dict[str, str]]:
    """Read only safe owner prose and row identity from a ledger."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return []
    parsed = [contract._ledger_cells(line) for line in lines]
    header = next((cells for cells in parsed if cells and cells[0].casefold() == "id"), None)
    if not header:
        return []
    indexes = {cell.casefold(): index for index, cell in enumerate(header)}
    result_index = indexes.get("qa result")
    if result_index is None:
        return []
    rows = []
    for cells in parsed:
        if not cells or not contract.SCENARIO_ID.fullmatch(cells[0]):
            continue
        if result_index >= len(cells):
            continue
        description = ""
        owner_index = indexes.get(contract.OWNER_DESCRIPTION_HEADER.casefold())
        if owner_index is not None and owner_index < len(cells):
            description = _safe_owner_description(cells[owner_index])
        if not description:
            for name in OWNER_DESCRIPTION_LEGACY_HEADERS:
                index = indexes.get(name)
                if index is not None and index < len(cells):
                    description = _safe_owner_description(cells[index])
                    if description:
                        break
        description = description or OWNER_DESCRIPTION_FALLBACK
        rows.append({
            "id": cells[0],
            "what_was_tested": description,
            # Compatibility alias for older local API consumers. The browser
            # renders only what_was_tested and never exposes the row ID.
            "scenario": description,
            "recorded_result": cells[result_index],
        })
    return rows


def _review_cycle(request: dict) -> int:
    """Read the review cycle number out of request. Return a non-negative int, defaulting to 0 when the value is missing or malformed."""
    try:
        return max(0, int(request.get("cycle", 0)))
    except (TypeError, ValueError):
        return 0


def _read_verified_ledger_rows(path: Path, expected_digest: object = "") -> list[dict[str, str]]:
    """Reject changed certified/reviewed bytes while tolerating unhashed legacy rows."""
    try:
        if expected_digest and hashlib.sha256(path.read_bytes()).hexdigest() != str(expected_digest):
            return []
    except OSError:
        return []
    return _scenario_rows_for_view(path)


def _ledger_sort_key(request):
    """Build the sort key tuple for ordering ledger request entries chronologically. Return a tuple of the request's timestamp, final-acceptance flag, and review cycle."""
    return (
        str(request.get("requested_at") or request.get("completed_at") or ""),
        request.get("phase") == "final_acceptance",
        _review_cycle(request),
    )


def _ledger_rows_for_request(root: Path, state: dict, task: str, request: dict, kind: str) -> tuple[list[dict[str, str]], str, bool]:
    """Read one exact request ledger and report whether its bytes are certified."""
    artifact_name = "challenge_ledger" if kind == "reviewer" else "delivery_ledger"
    field_name = "challenge_ledger" if kind == "reviewer" else "ledger"
    digest_name = "challenge_ledger_sha256" if kind == "reviewer" else "ledger_sha256"
    certified = request.get("certified_artifacts", {}).get(artifact_name, {})
    certified_required = request.get("status") == "passed"
    candidates = [(Path(str(certified.get("path", ""))), certified.get("sha256"), True)] if certified.get("path") else []
    ledger_value = str(request.get(field_name, ""))
    if ledger_value:
        candidates.append((board._task_path_from_state(root, state, task, ledger_value), request.get(digest_name), False))
    allowed_roots = _task_evidence_roots(root, state, task)
    for candidate, expected_digest, is_certified in candidates:
        if not _path_within(candidate, allowed_roots):
            continue
        if candidate.is_file():
            rows = _read_verified_ledger_rows(candidate, expected_digest)
            if rows:
                actual = hashlib.sha256(candidate.read_bytes()).hexdigest()
                intact = bool(expected_digest and actual == str(expected_digest))
                return rows, actual, intact and (is_certified or not certified_required)
    # Never invoke Git (or any process) from a status/history projection. New
    # requests have immutable certified copies; legacy rows with missing bytes
    # fail closed instead of reconstructing a checkout during a refresh.
    return [], "", False


def _checklist_section(rows: list[dict[str, str]], bundle: object, *, evidence_allowed: bool = True, root: Path | None = None) -> dict:
    """Combine the ledger rows with verified outcomes from bundle under root, honoring evidence_allowed to decide whether outcomes may be applied. Return a dict with the section state and the per-scenario status list."""
    outcomes, exception_ids = _verified_scenario_outcomes(bundle, root) if evidence_allowed else ({}, set())
    scenarios: list[dict[str, str]] = []
    for row in rows:
        outcome = outcomes.get(row["id"])
        if outcome == "passed":
            status, label = "passed", "Passed"
        elif outcome == "failed":
            status, label = "failed", "Needs attention"
        elif row["id"] in exception_ids:
            status, label = "exception", "Not required for this change"
        else:
            status, label = "pending", "Not tested yet"
        scenarios.append({
            "id": row["id"],
            "what_was_tested": row["what_was_tested"],
            "scenario": row["what_was_tested"],
            "status": status,
            "label": label,
        })
    return {"state": "available" if rows else "absent", "scenarios": scenarios}


def _request_ledger_view(root: Path, state: dict, task: str, request: dict):
    """Project both independently authored ledgers for one exact request."""
    delivery_rows, delivery_digest, delivery_intact = _ledger_rows_for_request(
        root, state, task, request, "delivery",
    )
    delivery_bundle = request.get("delivery_simulations") or request.get("qa_simulations")
    delivery = _checklist_section(
        delivery_rows,
        delivery_bundle,
        evidence_allowed=delivery_intact or not request.get("ledger_sha256"),
        root=root,
    )
    if request.get("ledger") and not delivery_rows:
        delivery.update({
            "state": "unavailable",
            "message": "The recorded checks are not available, so none are shown as passed.",
        })
    challenge_value = str(request.get("challenge_ledger") or "")
    reviewer_rows, challenge_digest, challenge_intact = _ledger_rows_for_request(
        root, state, task, request, "reviewer",
    ) if challenge_value else ([], "", False)
    execution = request.get("challenge_execution") or {}
    reviewer_bundle = (
        request.get("reviewer_simulations")
        if request.get("status") == "passed"
        else request.get("reviewer_simulations") or execution.get("bundle")
    )
    execution_digest = str(execution.get("ledger_sha256") or request.get("challenge_ledger_sha256") or "")
    reviewer_allowed = bool(
        reviewer_rows and challenge_intact and execution_digest
        and execution_digest == challenge_digest
    )
    reviewer = _checklist_section(reviewer_rows, reviewer_bundle, evidence_allowed=reviewer_allowed, root=root)
    if not challenge_value:
        reviewer.update({"state": "preparing", "message": "The reviewer is preparing independent checks."})
    elif not reviewer_rows:
        reviewer.update({"state": "unavailable", "message": "The recorded checks are not available, so none are shown as passed."})

    phase = str(request.get("phase", "")).replace("_", " ").strip().title() or "Delivery review"
    verdict = str(request.get("status", "")).replace("_", " ").strip().title()
    attempt_status = (
        "This attempt found a problem and was followed by a repair."
        if request.get("status") == "failed"
        else "This attempt was accepted."
        if request.get("status") == "passed"
        else "This attempt is still in progress."
    )
    return {
        "request_id": request.get("id", ""),
        "source": f"{phase} · cycle {_review_cycle(request) or 1}" + (f" · {verdict}" if verdict else ""),
        "requested_at": request.get("requested_at", ""),
        "attempt_status": attempt_status,
        "state": delivery["state"],
        "scenarios": delivery["scenarios"],
        "delivery": delivery,
        "reviewer": reviewer,
    }


def _task_test_ledger(root: Path, state: dict, task: str) -> dict:
    """Project the newest readable Delivery ledger without mutating review state."""
    requests = [request for request in _task_requests(state, task) if request.get("ledger")]
    requests.sort(key=_ledger_sort_key, reverse=True)
    for request in requests:
        return _request_ledger_view(root, state, task, request)
    if requests:
        latest = requests[0]
        phase = str(latest.get("phase", "")).replace("_", " ").strip().title() or "Delivery review"
        newer_exists = any(_review_cycle(value) > _review_cycle(latest) for value in requests)
        return {
            "request_id": latest.get("id", ""),
            "source": f"{phase} · cycle {_review_cycle(latest) or 1}",
            "state": "superseded" if latest.get("status") == "failed" and newer_exists else "unreadable",
            "scenarios": [],
        }
    return {"request_id": "", "source": "", "state": "absent", "scenarios": []}


def _live_task_test_ledger(root: Path, state: dict, task: str) -> dict:
    """Read a bounded newest request set during ordinary dashboard refresh."""
    candidates = [
        value for value in (state.get("qa_requests") or {}).values()
        if value.get("task") == task and value.get("ledger")
    ]
    current_ids = {value.get("id") for value in candidates}
    candidates.extend(
        value for value in (state.get("qa_request_index") or {}).values()
        if value.get("task") == task and value.get("ledger") and value.get("id") not in current_ids
    )
    candidates.sort(key=_ledger_sort_key, reverse=True)
    if candidates:
        return _request_ledger_view(root, state, task, candidates[0])
    return {"request_id": "", "source": "", "state": "absent", "scenarios": []}


def _task_test_ledgers(root: Path, state: dict, task: str) -> list:
    """EVERY readable Delivery ledger for the task, oldest first.

    History must preserve the whole record - each subtask review and every
    final-acceptance cycle, including failed ones - not only the newest ledger.
    """
    requests = [
        request for request in _task_requests(state, task)
        if request.get("ledger") or request.get("challenge_ledger")
    ]
    requests.sort(key=_ledger_sort_key)
    views = []
    for request in requests:
        views.append(_request_ledger_view(root, state, task, request))
    for index, view in enumerate(views):
        view["attempt_label"] = (
            "First recorded attempt" if index == 0
            else "Latest recorded attempt" if index == len(views) - 1
            else "Earlier recorded attempt"
        )
    return views


def _reviewer_request_for_agent(state: dict, agent: dict) -> dict | None:
    """Find the QA request that agent currently owns as reviewer within state, whether claimed, reserved, or routed. Return the most recent eligible request, or None when no request is assigned."""
    eligible = [
        request for request in (state.get("qa_requests") or {}).values()
        if (
            request.get("status") in {"claimed", "suspended"}
            and request.get("claimed_by") == agent.get("id")
        ) or (
            request.get("status") == "reserved"
            and request.get("reserved_by") == agent.get("id")
        ) or (
            request.get("status") in {"authoring", "open"}
            and request.get("routed_to") == agent.get("id")
        )
    ]
    return sorted(eligible, key=_ledger_sort_key)[-1] if eligible else None


def _agent_checklists(root: Path, state: dict, agents: dict) -> dict[str, dict]:
    """Bound live checklists to authoritative agent/request ownership."""
    result: dict[str, dict] = {}
    for agent_id, agent in agents.items():
        if agent.get("role") == "qa":
            request = _reviewer_request_for_agent(state, agent)
            if request is None:
                result[agent_id] = {"role": "reviewer", "state": "idle", "message": "No review is currently assigned."}
                continue
            view = _request_ledger_view(root, state, str(request.get("task", "")), request)
            result[agent_id] = {"role": "reviewer", "state": "assigned", "section": view["reviewer"]}
        elif agent.get("role") in board.DEVELOPER_ROLES:
            requests = [
                request for request in (state.get("qa_requests") or {}).values()
                if request.get("task") == agent.get("task")
                and request.get("developer_id") == agent_id
                and request.get("ledger")
            ]
            request = sorted(requests, key=_ledger_sort_key)[-1] if requests else None
            section = (
                _request_ledger_view(root, state, str(agent.get("task", "")), request)["delivery"]
                if request else {"state": "absent", "scenarios": []}
            )
            result[agent_id] = {"role": "delivery", "state": "assigned", "section": section}
    return result
def _stopped_tasks(state: dict) -> dict[str, dict]:
    """Unfinished tasks whose Delivery the owner stopped and nobody has resumed."""
    cancelled = state.get("cancelled_tasks") or {}
    owned = {
        agent.get("task") for agent in (state.get("agents") or {}).values()
        if agent.get("active") and agent.get("role") in board.DEVELOPER_ROLES
    }
    stopped: dict[str, dict] = {}
    for agent in (state.get("agents") or {}).values():
        task = agent.get("task")
        if (
            agent.get("role") in board.DEVELOPER_ROLES and agent.get("stopped_by_owner_at")
            and not agent.get("active") and not agent.get("superseded_by_agent_id")
            and task and task not in cancelled and task not in owned
            and (state.get("releases") or {}).get(task, {}).get("status") not in board.RELEASED_STATUSES
        ):
            stopped[str(task)] = {"agent_id": agent.get("id"), "stopped_at": agent.get("stopped_by_owner_at")}
    return stopped


# How long a task whose upload has just finished stays in the live area (then it is in Task history, with the same plain line).
UPLOADED_CARD_STAYS_SECONDS = 600


def _seconds_since(stamp: object) -> float:
    """Seconds since an ISO timestamp the board wrote; a missing or unreadable one counts as long ago (infinity)."""
    try:
        moment = datetime.fromisoformat(str(stamp))
    except ValueError:
        return float("inf")
    return max(0.0, ((datetime.now(moment.tzinfo) if moment.tzinfo else datetime.now()) - moment).total_seconds())


def _live_task_names(state: dict, contracts: dict) -> list[str]:
    """Return only work that still belongs in the live Delivery progress area.

    Completed tasks remain in the durable history projection. A release awaiting
    the owner's response or a routed repair is intentionally still live because
    hiding it would hide an action the owner or Delivery must take.
    """
    names = _task_names_from_state(state, contracts)
    live: set[str] = set()
    # An Accept whose fast-forward failed is not finished work: the owner still
    # has to press Accept again once the cause is fixed, so the task stays live
    # (2026-09-25 defects #2/#21: the card vanished into Task history).
    accepted = {
        str(task) for task, decision in (state.get("release_decisions") or {}).items()
        if decision.get("decision") == "accepted"
        and (decision.get("git_acceptance") or {}).get("status") != "failed"
    }
    for task, decision in (state.get("release_decisions") or {}).items():
        if decision.get("decision") == "accepted" and (decision.get("git_acceptance") or {}).get("status") == "failed" and task in names:
            live.add(str(task))
    # An accepted task whose upload is not finished stays live too: its card says "Uploading…" or offers "Upload again". A task
    # whose upload just ended "uploaded" stays a few minutes so the owner sees "Accepted and uploaded" before it moves to history.
    for task, decision in (state.get("release_decisions") or {}).items():
        upload = decision.get("upload") if decision.get("decision") == "accepted" else None
        if isinstance(upload, dict) and task in names and (
            upload.get("status", "pending") != "uploaded" or _seconds_since(upload.get("uploaded_at")) < UPLOADED_CARD_STAYS_SECONDS
        ):
            live.add(str(task))
    for agent in (state.get("agents") or {}).values():
        if (agent.get("active") or agent.get("status") == "paused") and agent.get("role") in board.DEVELOPER_ROLES and agent.get("task") in names and agent.get("task") not in accepted:
            live.add(agent["task"])
    # Backlog #10: a task whose Delivery the owner stopped is kept, not
    # finished; it stays on the board until a new agent carries it on.
    live.update(task for task in _stopped_tasks(state) if task in names and task not in accepted)
    for request in (state.get("qa_requests") or {}).values():
        if request.get("status") in {"authoring", "open", "reserved", "claimed", "suspended"} and request.get("task") in names and request.get("task") not in accepted:
            live.add(request["task"])
    for task in names:
        if task in accepted:
            continue
        latest_by_scope: dict[tuple[str, str, str, int], dict] = {}
        for request in _task_requests(state, task):
            key = (
                str(request.get("phase") or "legacy"),
                str(request.get("subtask") or ""), str(request.get("chunk") or ""),
                int(request.get("structure_revision", 0)),
            )
            previous = latest_by_scope.get(key)
            if previous is None or int(request.get("cycle", 0)) > int(previous.get("cycle", 0)):
                latest_by_scope[key] = request
        if any(request.get("status") == "failed" for request in latest_by_scope.values()):
            live.add(task)
        release = (state.get("releases") or {}).get(task)
        final_passed = any(
            request.get("phase") == "final_acceptance" and request.get("status") == "passed"
            for request in _task_requests(state, task)
        )
        if final_passed and not release:
            live.add(task)
    for task, release in (state.get("releases") or {}).items():
        if release.get("status") == "VISUAL_TEST_REQUIRED" and not (state.get("release_decisions") or {}).get(task):
            live.add(task)
    for task, repair in (state.get("release_repairs") or {}).items():
        if repair.get("status") in {"OWNER_REJECTED_REPAIR_REQUIRED", "DELIVERY_REPAIR_IN_PROGRESS"}:
            live.add(task)
    for task in (state.get("git_reintegration_required") or {}):
        if task in names and task not in accepted:
            live.add(str(task))
    live.update(
        str(finding.get("task") or "")
        for finding in (state.get("deferred_findings") or {}).values()
        if finding.get("status") == "in_scope"
        and str(finding.get("task") or "") in names
        and str(finding.get("task") or "") not in accepted
    )
    return sorted(live)


def _review_notes(requests: list[dict]) -> list[str]:
    """The findings the board kept as notes (plain sentence each), newest review last; the reviewer's own words, never edited."""
    notes: list[str] = []
    for request in sorted(requests, key=lambda value: int(value.get("cycle", 0) or 0)):
        for note in (request.get("board_decision") or {}).get("notes") or []:
            text = " ".join(str(note.get("summary") or "").split())
            if text and text not in notes:
                notes.append(text[:300])
    return notes[:20]


def _upload_kwargs(settings_home: Path | None, project_id: str) -> dict:
    """Extra arguments for board.record_release_decision: the project's upload destination, read from the manager registry now.

    Returns {"upload_destination": {...}} when the project has one, else {} (so a project without a destination calls the
    board exactly as before). Raises ValueError if the registry cannot be read, which refuses the Accept before anything is saved.
    """
    destination = upload_on_accept.destination_for(settings_home, project_id)
    return {"upload_destination": destination} if destination else {}


def _upload_line(decision: dict) -> str:
    """The plain history line for a finished upload ("" when the Accept uploaded nothing or it is not finished).

    Takes the owner's saved decision; returns "Accepted and uploaded to <repository> (<branch>)" once the upload ended "uploaded".
    """
    upload = decision.get("upload") if isinstance(decision, dict) and decision.get("decision") == "accepted" else None
    if isinstance(upload, dict) and upload.get("status") == "uploaded":
        return f"Accepted and uploaded to {upload.get('url', '')} ({upload.get('branch', '')})"
    return ""


def _task_history(state: dict, contracts: dict, live_tasks: list[str], test_ledgers: dict[str, dict] | None = None, test_ledgers_all: dict[str, list] | None = None) -> list[dict]:
    """Build an unbounded, restart-safe history view from persisted board data."""
    live = set(live_tasks)
    history: list[dict] = []
    relevant_events = {
        "task_begun", "development_complete", "visual_test_required",
        "owner_release_decision_recorded", "release_repair_claimed", "agent_offline",
    }
    for task in _task_names_from_state(state, contracts) - live:
        events = [
            event for event in (state.get("events") or [])
            if event.get("task") == task and event.get("kind") in relevant_events
        ]
        contract_value = contracts.get(task, {})
        started_at = next((event.get("at", "") for event in events if event.get("kind") == "task_begun"), "")
        if not started_at:
            started_at = contract_value.get("created_at", "")
        release = (state.get("releases") or {}).get(task, {})
        decision = (state.get("release_decisions") or {}).get(task, {})
        final_reviews = [
            request for request in _task_requests(state, task)
            if request.get("phase") == "final_acceptance" and request.get("status") == "passed"
        ]
        failed_reviews = [request for request in _task_requests(state, task) if request.get("status") == "failed"]
        agent_statuses = [agent.get("status") for agent in (state.get("agents") or {}).values() if agent.get("task") == task]
        if decision.get("decision") == "accepted" and (decision.get("git_acceptance") or {}).get("status") == "failed":
            result = "ACCEPT SAVED, NOT IN MAIN YET"
        elif decision.get("decision") == "accepted":
            result = "OWNER ACCEPTED"
        elif decision.get("decision") == "not_accepted":
            result = "OWNER REJECTED / REPAIR REQUIRED"
        elif release.get("status") == "VISUAL_TEST_REQUIRED":
            result = "READY FOR YOUR TEST"
        elif final_reviews:
            result = "FINAL REVIEW PASSED"
        elif "done" in agent_statuses:
            result = "COMPLETED"
        elif failed_reviews:
            result = "REVIEW FAILED / REPAIR REQUIRED"
        else:
            result = "TASK HISTORY"
        completion_events = [event for event in events if event.get("kind") != "task_begun"]
        completed_at = completion_events[-1].get("at", "") if completion_events else ""
        completed_at = max(completed_at, release.get("recorded_at", ""), decision.get("recorded_at", ""), contract_value.get("updated_at", ""))
        chunks = (state.get("task_chunks") or {}).get(task, {})
        plan = (state.get("delivery_plans") or {}).get(task, {})
        subtasks = plan.get("subtasks", {})
        requests = _task_requests(state, task)
        history.append({
            "task": task,
            "started_at": started_at,
            "completed_at": completed_at or started_at,
            "result": result,
            "chunks_passed": sum(value.get("status") == "passed" for value in chunks.values()),
            "chunks_total": sum(value.get("status") != "retired" for value in chunks.values()),
            "delivery_mode": plan.get("mode") or ("chunked" if chunks else "atomic"),
            "subtasks_passed": sum(value.get("status") == "passed" for value in subtasks.values()),
            "subtasks_total": sum(value.get("status") != "superseded" for value in subtasks.values()),
            "review_passes": sum(request.get("status") == "passed" for request in requests),
            "review_notes": _review_notes(requests),
            "code_quality": code_quality.notes(state, task),
            "usage_line": review_cost.usage(state, task)["line"],
            "difficulty_line": difficulty_note.line(state, task),
            "upload_line": _upload_line(decision),
            "revert_proof_line": revert_proof.line((state.get("revert_proofs") or {}).get(task)),
            "review_outcome": next((e.get("outcome", "") for e in review_rounds.terminal_for(state.get("review_escalations") or {}, task)), ""),
            "release_status": release.get("status", ""),
            "owner_decision": decision.get("decision", ""),
            "requirements_confirmation": (state.get("requirement_confirmations") or {}).get(task, {}),
            "owner_clarifications": (state.get("owner_clarifications") or {}).get(task, []),
            "owner_direction": _owner_direction_for_history(state, task, contract_value),
            "test_ledger": (test_ledgers or {}).get(task, {"request_id": "", "source": "", "state": "absent", "scenarios": []}),
            "test_ledgers": (test_ledgers_all or {}).get(task, []),
        })
    return sorted(history, key=lambda value: (value.get("completed_at", ""), value.get("started_at", ""), value.get("task", "")), reverse=True)


# A freshly launched terminal needs time to register its agent on the board;
# beyond this window an agentless session is an orphan (its task concluded and
# its agent record was archived), not a terminal mid-registration.
ORPHAN_SESSION_GRACE_SECONDS = 900


def _session_age_seconds(session: dict) -> float:
    """Compute how many seconds have elapsed since session was created. Return that age, or 0.0 when the created_at timestamp is missing or unparseable."""
    try:
        created = datetime.fromisoformat(str(session.get("created_at", "")))
    except ValueError:
        return 0.0
    now_value = datetime.now(created.tzinfo) if created.tzinfo else datetime.now()
    return max(0.0, (now_value - created).total_seconds())


def retire_orphan_sessions(root: Path, grace_seconds: float | None = None) -> list[str]:
    """Stop active sessions no board agent references, after the launch grace.

    A finished task's terminal used to sit open forever ("waiting to be
    stopped") once its agent record was archived — and the follow-up
    dispatcher, seeing an active session it did not recognize, waited
    indefinitely for a registration that could never come. The whole approved
    follow-up queue deadlocked behind one ghost terminal (observed live
    2026-08-15 on the governing harness). The controller retires such orphans
    on every poll.
    """
    grace = ORPHAN_SESSION_GRACE_SECONDS if grace_seconds is None else grace_seconds
    state = board.snapshot(root)
    known = {agent.get("session_id") for agent in (state.get("agents") or {}).values()}
    stopped: list[str] = []
    for session in control.snapshot(root)["sessions"]:
        if session.get("status") not in control.ACTIVE_STATUSES:
            continue
        if session.get("id") in known:
            continue
        if _session_age_seconds(session) <= grace:
            continue
        try:
            control.stop(root, session["id"])
        except (ValueError, OSError):
            continue
        stopped.append(session["id"])
    if stopped:
        with board.locked_state(root) as state:
            board._event(state, "orphan_sessions_stopped", None, {
                "sessions": stopped,
                "message": "controller stopped finished terminals no agent references; queued follow-ups can dispatch",
            })
    return stopped


CTO_ROTATION_POLLS = 120


def rotate_reviewer_sessions(root: Path) -> list[str]:
    """Compatibility no-op: board compaction preserves reviewer continuity."""
    return []


def ensure_reviewer_available(root: Path) -> dict[str, object]:
    """Record that the review queue needs a reviewer. NEVER auto-spawns.

    An earlier version launched a terminal from this controller helper. When
    called from dashboard refresh, any registration delay became a terminal-
    spawn loop that overwhelmed the owner's machine on 2026-08-16. Spawning
    belongs to an explicit, rate-limited, owner-visible action.
    """
    state = board.snapshot(root)
    open_reviews = [r for r in (state.get("qa_requests") or {}).values()
                    if r.get("status") in {"authoring", "open"}]
    if not open_reviews:
        return {"status": "no_open_reviews"}
    managed = control.snapshot(root)
    sessions = {s["id"]: s for s in managed["sessions"]
                if s.get("status") in control.ACTIVE_STATUSES}
    live_reviewer = any(
        agent.get("active") and agent.get("role") == "qa"
        and agent.get("session_id") in sessions
        for agent in (state.get("agents") or {}).values())
    if live_reviewer:
        return {"status": "reviewer_present"}
    if any(s.get("kind") == "claude_reviewer" for s in sessions.values()):
        return {"status": "reviewer_registering"}
    # Signal only. The board records the need ONCE (no event spam, no
    # spawning); the owner or an explicit controller action starts the
    # terminal.
    with board.locked_state(root) as mutable:
        if not mutable.get("reviewer_needed"):
            mutable["reviewer_needed"] = {
                "requested_at": board.now(),
                "request_id": open_reviews[0].get("id", ""),
            }
            board._event(mutable, "reviewer_needed", None, {
                "task": open_reviews[0].get("task", ""),
                "request_id": open_reviews[0].get("id", ""),
                "message": "open review queue has no live reviewer; start one from Mission Control",
            })
    return {"status": "reviewer_needed"}


_SPAWN_BUDGET_WINDOW_SECONDS = 900
_SPAWN_BUDGET_MAX = 2


def _spawn_budget_exhausted(root: Path) -> bool:
    """Hard cap on controller-initiated terminal launches per window.

    A backstop independent of any single call site's logic: whatever a
    controller path believes it needs, it cannot exceed this budget.
    """
    state = board.snapshot(root)
    recent = 0
    for event in reversed(state.get("events", [])):
        if event.get("kind") not in {"cto_rotated", "reviewer_spawned", "terminal_launched"}:
            continue
        age = _session_age_seconds({"created_at": event.get("at", "")})
        if age > _SPAWN_BUDGET_WINDOW_SECONDS:
            break
        recent += 1
    return recent >= _SPAWN_BUDGET_MAX


def rotate_cto_session(root: Path) -> dict[str, object]:
    """Compatibility no-op: the CTO is one long-lived global monitor."""
    return {"status": "preserved", "strategy": "board_context_compaction"}


def dispatch_approved_findings(
    root: Path, settings_home: Path | None = None,
) -> dict[str, object]:
    """Start at most one owner-approved follow-up when the project is idle."""
    state = board.snapshot(root)
    findings = list((state.get("deferred_findings") or {}).values())
    if any(finding.get("status") == "fix_in_progress" for finding in findings):
        return {"status": "in_progress"}
    queued = [finding for finding in findings if finding.get("status") == "fix_requested"]
    if not queued:
        return {"status": "empty"}
    contracts: dict[str, dict] = {}
    for path in project_context(root).storage_path("tasks").glob("*.json"):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if value.get("task"):
                contracts[value["task"]] = value
        except (OSError, json.JSONDecodeError):
            continue
    if _live_task_names(state, contracts):
        return {"status": "waiting_for_current_work"}

    managed = control.snapshot(root)
    sessions = {
        session["id"]: session for session in managed["sessions"]
        if session.get("status") in control.ACTIVE_STATUSES
    }
    waiting = sorted(
        (
            agent for agent in state.get("agents", {}).values()
            if agent.get("active")
            and agent.get("role") in board.DEVELOPER_ROLES
            and agent.get("task") == board.AWAITING_OWNER_DIRECTION
            and sessions.get(agent.get("session_id"))
        ),
        key=lambda agent: (agent.get("spawned_at", ""), agent.get("id", "")),
    )
    if waiting:
        try:
            return {"status": "dispatched", **board.dispatch_approved_finding(root, waiting[0]["id"])}
        except ValueError as error:
            return {"status": "waiting", "reason": str(error)}

    known_session_ids = {agent.get("session_id") for agent in state.get("agents", {}).values()}
    # Only a RECENTLY launched unknown session means a terminal is still
    # registering. An old agentless session is an orphan (retired by
    # retire_orphan_sessions) and must never deadlock the queue.
    if any(
        session_id not in known_session_ids
        and _session_age_seconds(session) <= ORPHAN_SESSION_GRACE_SECONDS
        for session_id, session in sessions.items()
    ):
        return {"status": "terminal_registering"}
    if int(managed.get("active_counts", {}).get("codex_delivery", 0)) >= int(managed.get("limits", {}).get("codex_delivery", 2)):
        return {"status": "waiting_for_delivery_capacity"}
    try:
        try:
            settings_override = read_agent_settings_for_launch(settings_home)
        except ValueError as error:
            return {"status": "settings_unreadable", "reason": str(error)}
        session = control.create(
            root, "codex_delivery", settings_override=settings_override,
            availability=_delivery_availability(settings_home),
            finished_predecessor=_finished_delivery_predecessor(root),
        )
        surface = launch_terminal(root, session, manager_home=settings_home)
        started = {"status": "terminal_started", "session_id": session["id"]}
        hint = _attach_hint(surface)
        if hint:
            started["attach_hint"] = hint
        return started
    except Exception as error:
        if "session" in locals():
            control.fail_launch(root, session["id"], f"unable to open Terminal: {error}")
        return {"status": "launch_failed", "reason": str(error)}


def dashboard_payload(
    root: Path, settings_home: Path | None = None, *, expose_path: bool = True,
    runtime: dict | None = None, managed: bool = False,
) -> dict:
    """Build a read-only dashboard projection.

    A browser refresh is never a controller clock. Material board events,
    explicit owner actions, startup recovery, and the watchdog own lifecycle
    work; GET requests must not launch, stop, route, execute, or persist.
    """
    paused = board.pause_state(root).get("status") in {"paused", "resuming"}
    data = payload(root)
    sessions_by_id = {item["id"]: item for item in control.snapshot(root)["sessions"]}
    for agent_id, agent in list(data["state"].get("agents", {}).items()):
        session = sessions_by_id.get(agent.get("session_id"))
        if (
            not paused and agent.get("active") and agent.get("session_id")
            and (not session or session.get("status") not in control.ACTIVE_STATUSES)
        ):
            # Reconcile only the returned copy. The watchdog owns the durable
            # offline transition; a GET must not mutate board state.
            data["state"]["agents"].pop(agent_id, None)
            continue
        if session and session.get("turn_state"):
            # Plumbing Stage 1: the CLI's own hook said whether a turn is running.
            agent["turn_state"] = session["turn_state"]
            agent["turn_state_at"] = session.get("turn_state_at")
        if not session or not session.get("last_output_at"):
            continue
        agent["recent_output_at"] = session["last_output_at"]
        agent["output_bytes"] = session.get("output_bytes", 0)
    contracts = {}
    for path in project_context(root).storage_path("tasks").glob("*.json"):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if value.get("task"):
                contracts[value["task"]] = value
        except (OSError, json.JSONDecodeError):
            continue
    live_tasks = _live_task_names(data["state"], contracts)
    live_contracts = {task: value for task, value in contracts.items() if task in live_tasks}
    all_findings = board.list_findings(root)
    # Owner 2026-10-14: routed-around findings ride in the same list so the task
    # card can show the CTO's "set aside" line; the page filters by status.
    in_scope_findings = [finding for finding in all_findings if finding.get("status") in {"in_scope", "routed_around"}]
    test_ledgers = {task: _live_task_test_ledger(root, data["state"], task) for task in live_tasks}
    visible_agents = {
        key: value for key, value in (data["state"].get("agents") or {}).items()
        if value.get("status") == "paused" or value.get("active") or value.get("session_id") in sessions_by_id
    }
    agent_checklists = _agent_checklists(root, data["state"], visible_agents)
    # Owner 2026-10-15: the document the owner reads, per live task, validated
    # on every read; and every open card's links re-projected (nothing written).
    deliverable_links = {task: board.document_deliverable_links(root, task, data["state"]) for task in live_tasks}
    builds = board.build_cards(root, data["state"], live_tasks)
    for card in (data["state"].get("owner_actions") or {}).values():
        card.update(board.project_owner_card_links(root, data["state"], card))
    result = {
        **data,
        "viewer_version": viewer_version(),
        "deliverable_links": deliverable_links,
        "builds": builds,
        **({"path": str(project_context(root).code_root)} if expose_path else {}),
        "contracts": live_contracts,
        "owner_direction": latest_owner_direction(data["state"]) if live_tasks or any(agent.get("active") for agent in data["state"].get("agents", {}).values()) else "",
        "owner_directions": owner_directions_by_task(data["state"]),
        "requirement_confirmations": {task: value for task, value in requirement_confirmations_by_task(data["state"]).items() if task in live_tasks},
        "owner_clarifications": {task: value for task, value in data["state"].get("owner_clarifications", {}).items() if task in live_tasks},
        "owner_messages": [value for value in data["state"].get("owner_messages", []) if value.get("task") in live_tasks],
        "live_tasks": live_tasks,
        "test_machine": test_machine.public_status(root),
        "test_ledgers": test_ledgers,
        "agent_checklists": agent_checklists,
        "in_scope_findings": in_scope_findings,
        # Cheap change signature for the history panel: an OPEN panel must
        # refresh when a task concludes, not serve yesterday's groups forever
        # (owner report 2026-08-16).
        "history_version": f"{len(data['state'].get('release_decisions', {}))+len(data['state'].get('cancelled_tasks', {}))}:"
                           + max([value.get("recorded_at", "") for value in data["state"].get("release_decisions", {}).values()]
                                 + [value.get("cancelled_at", "") for value in data["state"].get("cancelled_tasks", {}).values()]
                                 + [""])
                           + ":" + _history_documents_signature(root, set(contracts) - set(live_tasks)),
    }
    live_session_ids = {
        session_id for session_id, session in sessions_by_id.items()
        if session.get("status") in control.ACTIVE_STATUSES
    }
    # 2026-10-27 Mission Control story: computed on the FULL state (events, every request) before the compaction below drops them,
    # with the same runtime facts the gate uses, so Ready/Accept is offered only when the ported gate allows it. Display only.
    try:
        global_value = global_settings.load(settings_home) if settings_home is not None else None
        result["role_colors"] = role_color_view(global_value)
    except Exception:   # noqa: BLE001 - colours are a display: a damaged settings file falls back to the defaults, the dashboard keeps working
        global_value = None
        result["role_colors"] = role_color_view(None)
    try:
        full = data["state"]
        story_agents = [
            value for value in (full.get("agents") or {}).values()
            if value.get("status") == "paused" or value.get("active") or (
                value.get("role") in board.DEVELOPER_ROLES and value.get("task") != board.AWAITING_OWNER_DIRECTION
                and value.get("session_id") in live_session_ids)
        ]
        full["failure_words"] = failure_words.failures_for_state(full, set(live_tasks), board._redact_secrets)
        result["story"] = story.for_page(
            full, live_contracts, live_tasks, {"commit": str((runtime or {}).get("commit", "")), "managed": bool(managed)},
            agents=story_agents, sessions=list(sessions_by_id.values()), cost=cost_center.summarize(board.board_dir(root)),
            settings=global_value, redact=board._redact_secrets, ledgers=test_ledgers)
    except Exception as error:   # noqa: BLE001 - the story is a display; the page still works from the old panels without it
        result["story"] = {"error": f"The summary could not be computed ({type(error).__name__}).", "empty": False, "agents": [], "tasks": {}, "order": []}
    result["state"] = _compact_dashboard_state(data["state"], live_tasks, live_session_ids, root=root)
    return result


def role_color_view(settings: dict[str, Any] | None) -> dict[str, dict[str, str]]:
    """Issue #92: the colour each story role (builder, reviewer, cto) wears in Mission Control, as {role: {hex, ink}}.

    Takes the global settings document (None when this board has none: the defaults are used). `terminal` is the
    dark shade the role's CLI window opens in; `label` names the colour.
    """
    chosen = control.validated_role_colors((settings or {}).get("role_colors"), repair=True)
    return {story_role: {key: control.ROLE_COLOR_CHOICES[chosen[role]][key] for key in ("hex", "ink", "terminal", "label")}
            for story_role, role in (("builder", "delivery"), ("reviewer", "reviewer"), ("cto", "cto"))}


def _harness_actions(state: dict[str, Any]) -> list[dict[str, Any]]:
    """The last few things the harness did by itself, newest first, leaving out an action that is already over.

    Takes the board state; returns up to HARNESS_ACTION_LINES dicts with kind, at and message. A "replacing the Delivery Agent" line is dropped
    when a later event for the same task (see REPLACEMENT_ENDED_BY) shows the replacement is finished or the task was passed or accepted,
    so the page does not keep saying a fresh attempt "follows" after the work has been accepted."""
    events = [event for event in state.get("events") or [] if isinstance(event, dict)]
    accepted = {task for task, decision in (state.get("release_decisions") or {}).items() if (decision or {}).get("decision") == "accepted"}
    ended_at: dict[str, str] = {}   # task -> time of its newest "replacement is over" event
    for event in events:
        if event.get("kind") in REPLACEMENT_ENDED_BY and event.get("task"):
            ended_at[str(event["task"])] = max(ended_at.get(str(event["task"]), ""), str(event.get("at") or ""))
    lines = []
    for event in reversed(events):
        if event.get("kind") not in HARNESS_ACTION_EVENTS or not event.get("message"):
            continue
        task = str(event.get("task") or "")
        if event.get("kind") == "agent_replacement_requested" and (task in accepted or ended_at.get(task, "") > str(event.get("at") or "")):
            continue
        lines.append({"kind": event.get("kind"), "at": event.get("at"), "message": event.get("message", "")})
    return lines[:HARNESS_ACTION_LINES]


def _finished_delivery_predecessor(root: Path) -> str:
    """The ended Delivery session a new agent would continue, when the whole project's work is finished ("" otherwise).

    Decided before control.create, holding no lock: control.create must not read the board while it holds the control lock.
    """
    try:
        predecessor = control.inheritable_predecessor(root, "codex_delivery")
        return predecessor if predecessor and board.delivery_work_is_all_finished(board.snapshot(root)) else ""
    except (OSError, ValueError, KeyError, TypeError):
        return ""
FINDINGS_REPORT = "FINDINGS.md"
FINDINGS_REPORT_MAX_BYTES = 2 * 1024 * 1024


def serve_findings_report(root: Path, path: str) -> tuple[int, bytes, str]:
    """GET /api/releases/<task>/findings -> the FINDINGS.md of the delivered work, read from the release's own commit.

    Only a release awaiting the owner, for an Analyze code task, and only that one file: the report is read with `git show`
    from the commit the release names, so nothing in the working folder and no other path can be reached.
    """
    def refuse(status: int, reason: str) -> tuple[int, bytes, str]:
        """Build a plain-text refusal response carrying status and reason. Return the (status, body, media type) tuple for serve_findings_report to give back."""
        return status, reason.encode("utf-8"), "text/plain; charset=utf-8"
    task = unquote(path[len("/api/releases/"):-len("/findings")])
    state = board.snapshot(root)
    release = (state.get("releases") or {}).get(task) or {}
    if (state.get("task_kinds") or {}).get(task) != "analysis" or not release:
        return refuse(404, "There is no analysis report for this task.")
    workspace, commit = str((state.get("task_workspaces") or {}).get(task) or ""), str(release.get("head_commit") or "")
    if not workspace or not Path(workspace).is_dir() or not re.fullmatch(r"[0-9a-f]{7,64}", commit):
        return refuse(404, "The delivered work for this analysis is not available on this computer.")
    shown = git_process.run(["git", "show", f"{commit}:{FINDINGS_REPORT}"], cwd=workspace, capture_output=True)
    if shown.returncode != 0:
        return refuse(404, f"The delivered work has no {FINDINGS_REPORT}.")
    return 200, shown.stdout[:FINDINGS_REPORT_MAX_BYTES], "text/plain; charset=utf-8"


def serve_owner_document(root: Path, path: str) -> tuple[int, bytes, str]:
    """GET /api/deliverables/<project ref>/<task>/<deliverable index>/<evidence index> -> (status, body, media type)."""
    def refuse(reason: str) -> tuple[int, bytes, str]:
        """Build a JSON 404 refusal response carrying reason. Return the (status, body, media type) tuple for serve_owner_document to give back."""
        return 404, json.dumps({"error": reason}).encode("utf-8"), "application/json; charset=utf-8"
    parts = path[len("/api/deliverables/"):].split("/")
    if len(parts) != 4:
        return refuse("not found")
    ref, task, deliverable_index, evidence_index = (unquote(part) for part in parts)
    if ref != board._project_ref(root):
        return refuse("this link belongs to another project: open that project in Mission Control and use its card")
    try:
        deliverable_index, evidence_index = int(deliverable_index), int(evidence_index)
        value = json.loads(project_context(root).storage_path("tasks", f"{task}.json").read_text(encoding="utf-8"))
        item = value["deliverables"][deliverable_index]
        entry = item["evidence"][evidence_index]
    except (ValueError, OSError, KeyError, IndexError, TypeError):
        return refuse("no such document is recorded for this task")
    if not isinstance(entry, dict) or not entry.get("for_owner"):
        return refuse("this file is evidence for the reviewer, not a document marked for the owner")
    roots = board._document_roots(root, board.snapshot(root), task)
    ok, reason, payload = contract.readable_document(entry.get("path"), entry.get("sha256"), roots)
    if not ok:
        return refuse(f"this document cannot be shown: {reason}; {board.DOCUMENT_RECOVERY}")
    return 200, payload, "text/plain; charset=utf-8"


def open_build_download(root: Path, path: str) -> tuple[int, bytes, tuple[int, int, str] | None]:
    """GET /api/builds/<manifest id>/<file name> -> (status, message, (descriptor, size, name) when it may be served).

    The id must be one this project's board recorded; the manifest and the bytes come from the manager-owned store, the
    manifest's digest is checked against the board's record, and the digest of the file is computed on the very
    descriptor that is then streamed.
    """
    from harness import build_collection

    def refuse(status: int, reason: str) -> tuple[int, bytes, None]:
        """Build a JSON refusal response carrying status and reason, with no file descriptor. Return the (status, body, None) tuple for open_build_download to give back."""
        return status, json.dumps({"error": reason}).encode("utf-8"), None
    parts = path[len("/api/builds/"):].split("/")
    if len(parts) != 2:
        return refuse(404, "not found")
    manifest_id, name = (unquote(part) for part in parts)
    entry = (board.snapshot(root).get("build_index") or {}).get(manifest_id)
    if not isinstance(entry, dict) or name not in (entry.get("outputs") or []):
        return refuse(404, "this build is not recorded for this project")
    try:
        manifest = build_collection.read_manifest(root, str(entry["task"]), manifest_id, str(entry.get("manifest_sha256") or ""))
        descriptor, size = build_collection.verified_open(root, str(entry["task"]), manifest, name)
    except build_collection.BuildError as error:
        return refuse(409, f"{error} Ask the CTO to collect it again after a new certified run; no other file is substituted.")
    return 200, b"", (descriptor, size, name)


def history_payload(root: Path) -> dict:
    """Load complete history only when the owner opens or searches History."""
    state = board.historical_snapshot(root)
    contracts = {}
    for path in project_context(root).storage_path("tasks").glob("*.json"):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if value.get("task"):
                contracts[value["task"]] = value
        except (OSError, json.JSONDecodeError):
            continue
    live_tasks = _live_task_names(state, contracts)
    historical_tasks = _task_names_from_state(state, contracts) - set(live_tasks)
    test_ledgers = {task: _task_test_ledger(root, state, task) for task in historical_tasks}
    test_ledgers_all = {task: _task_test_ledgers(root, state, task) for task in historical_tasks}
    rows = _task_history(state, contracts, live_tasks, test_ledgers, test_ledgers_all=test_ledgers_all)
    cost = cost_center.summarize(board.board_dir(root))
    for row in rows:
        row["cost_line"] = cost_center.task_line(cost, str(row.get("task") or ""))
        # Owner 2026-10-15: an accepted report stays one click away in History.
        row["deliverable_links"] = board.document_deliverable_links(root, str(row.get("task") or ""), state)
        row["build"] = board.build_cards(root, state, [str(row.get("task") or "")]).get(str(row.get("task") or ""))
        row["no_download"] = not row["build"] and _view_app_found_nothing_to_start(state, str(row.get("task") or ""))
    return {
        "updated": board.now(),
        "task_history": rows,
    }


def _view_app_found_nothing_to_start(state: dict, task: str) -> bool:
    """A release whose View app found nothing to start and which kept no downloadable build (owner 2026-10-22)."""
    release = (state.get("releases") or {}).get(task) or {}
    preview = release.get("preview") or {}
    return (
        not release.get("build") and preview.get("status") == "failed"
        and "nothing here we know how to start" in str(preview.get("error") or "")
    )


def _history_documents_signature(root: Path, tasks: set[str]) -> str:
    """Cheap change signature of the historical tasks' owner documents: the marks and each file's stat, no hashing."""
    parts: list[str] = []
    for task in sorted(tasks):
        try:
            value = json.loads(project_context(root).storage_path("tasks", f"{task}.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            continue
        for item in contract.owner_document_manifest(value):
            try:
                stat = os.lstat(str(item.get("path") or ""))
                stamp = f"{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}:{stat.st_mode}:{stat.st_nlink}:{stat.st_uid}:{stat.st_gid}"
            except OSError as error:
                stamp = error.__class__.__name__
            parts.append(f"{task}|{item.get('deliverable')}|{item.get('path')}|{item.get('sha256')}|{item.get('marked_at')}|{item.get('title')}|{item.get('latest')}|{stamp}")
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16] if parts else "0"


def settings_payload(root: Path, settings_home: Path | None = None) -> dict:
    """Return one stable settings document for both settings panels."""
    value = workspace_settings.load(root)
    global_value = global_settings.load(settings_home) if settings_home else None
    agent_value = global_value["agent_settings"] if global_value else control.agent_settings(root)
    value["settings"] = agent_value
    value["agent_settings"] = agent_value
    value["providers"] = control.PROVIDERS
    value["efforts"] = control.EFFORTS
    value["provider_efforts"] = control.PROVIDER_EFFORTS
    value["provider_models"] = available_provider_models()
    # The launch dialog shows EXACTLY the Settings page's static catalog (cached ids are unverified suggestions).
    value["provider_models_catalog"] = control.PROVIDER_MODELS
    value["provider_model_descriptions"] = control.PROVIDER_MODEL_DESCRIPTIONS
    if global_value and global_value.get("error"):
        value["error"] = global_value["error"]
    if settings_home:
        value["provider_availability"] = {name: cli_capabilities.provider_availability(settings_home, name) for name in control.PROVIDERS}
    if global_value:
        value["connectivity"] = global_value.get("connectivity", {})
        value["notices"] = global_value.get("notices", [])
        value["settings_scope"] = "global"
    return value


def available_provider_models() -> dict[str, list[str]]:
    """Discover local model choices and retain safe aliases as fallbacks."""
    choices = {provider: list(models) for provider, models in control.PROVIDER_MODELS.items()}
    codex_cache = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "models_cache.json"
    try:
        cached = json.loads(codex_cache.read_text(encoding="utf-8"))
        discovered = [str(item.get("slug", "")).strip() for item in cached.get("models", []) if item.get("slug")]
        if discovered:
            choices["codex"] = list(dict.fromkeys(discovered + choices["codex"]))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    claude_settings = Path.home() / ".claude" / "settings.json"
    try:
        configured = str(json.loads(claude_settings.read_text(encoding="utf-8")).get("model", "")).strip()
        if configured:
            choices["claude"] = list(dict.fromkeys([configured] + choices["claude"]))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    return choices


def test_provider_connection(root: Path, provider: str, effort: str, model: str = "") -> dict[str, str]:
    """Dry-run a provider CLI with its selected model and effort flags.

    This deliberately invokes the parser/help path only: it proves the binary
    is available and accepts the selected flags without spending tokens or
    opening an interactive agent session.
    """
    provider = str(provider).strip().lower()
    if provider not in control.PROVIDERS:
        raise ValueError("choose Codex, Claude or Gemini before testing the connection")
    if provider == "gemini":
        raise ValueError("The Gemini connection test makes a real request on your Google account; run it from Settings in Mission Control.")
    model = control.normalize_provider_model(provider, model)
    effort = control.normalize_provider_effort(provider, effort)
    if effort not in control.PROVIDER_EFFORTS[provider]:
        choices = ", ".join(control.PROVIDER_EFFORTS[provider])
        raise ValueError(f"{provider.title()} does not support '{effort}'. Choose {choices}.")
    configured = os.environ.get(control.PROVIDERS[provider]["binary_env"], provider)
    executable = configured if os.path.isabs(configured) else shutil.which(configured)
    if not executable:
        raise ValueError(f"{provider.title()} CLI was not found ({configured})")
    workspace = project_context(root).code_root
    if not workspace.is_dir():
        raise ValueError("the registered project folder is unavailable")
    command = ([executable, "--model", model, "-c", f"model_reasoning_effort={effort}", "--help"]
               if provider == "codex" else [executable, "--model", model, "--effort", effort, "--help"])
    try:
        result = subprocess.run(
            command, cwd=str(workspace), capture_output=True, text=True, timeout=10,
            env=child_process.environment(git=True, shell=True),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"{provider.title()} CLI could not be started: {error}") from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "the CLI rejected its startup options").strip().splitlines()[-1]
        raise ValueError(f"{provider.title()} CLI rejected model {model} or effort {effort}: {detail}")
    return {
        "provider": provider,
        "model": model,
        "effort": effort,
        "message": f"{provider.title()} is installed and accepts the launch flags for model {model} with effort {effort}. No task was launched or billed.",
    }



def _delivery_availability(settings_home: Path | None) -> "Callable[[str], dict[str, Any]] | None":
    """`provider_availability` bound to the manager home: the gate every NEW Delivery session passes (only Gemini can fail it)."""
    if not settings_home:
        return None
    return lambda provider: cli_capabilities.provider_availability(settings_home, provider)


def read_agent_settings_for_launch(settings_home: Path | None) -> dict[str, dict[str, str]] | None:
    """Settings for a NEW session, read without writing; unreadable Settings refuse the launch instead of launching defaults.

    Before 2026-10-17 every launch path took `load(...)["agent_settings"]`, dropped the `error` an unreadable file
    reports, and `create` then launched the role defaults silently — while the dialog would refuse the same file.
    """
    if not settings_home:
        return None
    value = global_settings.load(settings_home)
    if value.get("error"):
        raise ValueError(f"{value['error']}. Open Settings to repair them; nothing was launched.")
    return value["agent_settings"]


def create_session_request(root: Path, data: dict[str, Any], settings_home: Path | None) -> dict[str, Any]:
    """The one place both `/api/sessions` handlers (the viewer's and the project worker's) create a session.

    Reads Settings read-only, refuses unreadable Settings, accepts the Delivery dialog's `launch_settings`
    (provider/model/effort for this launch only) and lets `control.create` validate it the way Settings is validated.
    Every refusal is a `ValueError` the handlers answer with 400 and the plain sentence; no session exists then.
    """
    settings_override = read_agent_settings_for_launch(settings_home)
    launch_choice = data.get("launch_settings")
    if launch_choice is not None and not isinstance(launch_choice, dict):
        raise ValueError("the launch choice must be an object with provider, model and effort")
    return control.create(
        root, str(data.get("kind", "")), str(data.get("task", "")), str(data.get("color") or control.SETTINGS_COLOR),   # no pick: the role's Settings colour
        settings_override=settings_override, launch_choice=launch_choice,
        availability=_delivery_availability(settings_home),
        finished_predecessor=_finished_delivery_predecessor(root) if str(data.get("kind", "")) == "codex_delivery" else "",
    )


def _attach_hint(surface: Any) -> str:
    """The attach command, or "" when this platform has nothing to say.

    Read defensively: a caller may hold anything a launcher returned, and the
    hint is optional by design — macOS has none because the window is already
    in front of the owner. Reading the attribute directly turned a stubbed
    launcher into an unserialisable payload and errored three suites.
    """
    hint = getattr(surface, "attach_hint", "")
    return hint if isinstance(hint, str) else ""


def notify_cto_of_cancel(root, task: str) -> list[str]:
    """Tell every running CTO that the owner cancelled `task`.

    The task's own agents are stopped by the cancel; the CTO serves the whole
    project and keeps running, so it is told directly instead of finding out on
    its next poll (owner, 2026-10-02: "the CTO did not receive the cancel").
    """
    told = []
    for session in control.snapshot(root).get("sessions", []):
        if session.get("kind") != "claude_cto" or session.get("status") not in control.ACTIVE_STATUSES:
            continue
        try:
            control.enqueue_instruction(
                root, session["id"],
                f"TASK CANCELLED BY THE OWNER: {task}. Its board records are removed (its work copy is kept) and its "
                "agents are stopped. Do not route, review, hold or release it. USER ACTION: None.",
                source="owner-cancel",
            )
            told.append(session["id"])
        except ValueError:
            continue
    return told


def window_color(session: dict[str, Any], manager_home: Path | None) -> dict[str, Any]:
    """The {label, hex, rgb} one agent's CLI window opens in: control.terminal_color with the owner's Settings.

    Takes the session record and the Settings folder (None: the default role colours). Settings are only read; an
    unreadable file falls back to the default role colours, so a colour never stops an agent from starting.
    """
    try:
        settings = global_settings.load(Path(manager_home)) if manager_home else None
    except Exception:   # noqa: BLE001 - a colour is a display; the agent must start whatever the Settings file holds
        settings = None
    return control.terminal_color(session, settings)


def note_window_color(root: Path, session_id: str, color: dict[str, Any], surface: Any) -> None:
    """Record on the session the colour its new window really shows, so its row and View agent never claim another.

    Takes the project root, the session id, the colour asked for and the SessionSurface the terminal gave back: a
    terminal that refused the colour (surface.colored is False) is recorded as not coloured. Never raises.
    """
    shown = color if getattr(surface, "colored", None) is not False else {"label": "Not coloured (the terminal refused the colour)", "hex": ""}
    try:
        control.record_window_color(root, session_id, shown)
    except Exception:   # noqa: BLE001 - a colour note must never turn an opened window into a failed launch
        pass


def launch_terminal(root: Path, session: dict, *, manager_home=None) -> platform_support.SessionSurface:
    """Open exactly one visible macOS Terminal session for a hard-coded agent role."""
    from harness import claude_auth
    auth_socket = claude_auth.prepare_launch(root, session)
    runner = Path(__file__).resolve().parents[1] / "scripts" / "run_managed_agent.sh"
    # This launcher's OWN argv: --close-terminal-on-exit, plus --task only when
    # the session has one. Neither belongs to the worker's launcher.
    arguments = [
        "/usr/bin/env", "-u", "BASH_ENV", "-u", "ENV",
        "/bin/bash", "--noprofile", "--norc", str(runner),
        *context_cli_arguments(root),
        "--python", sys.executable,
        "--session-id", session["id"],
        "--kind", session["kind"],
        "--close-terminal-on-exit",
    ]
    if session["task"]:
        arguments += ["--task", session["task"]]
    if manager_home:
        # The TRUSTED registry location. The write grant is validated against
        # the storage the registry ASSIGNED this project, and a registry found
        # any other way can be planted by whoever supplied the bad path.
        arguments += ["--manager-home", str(manager_home)]
    if auth_socket:
        arguments += ["--claude-auth-bootstrap", auth_socket]
    color = window_color(session, manager_home)   # the role's Settings colour unless this start chose one
    try:
        # The surface is RETURNED, not discarded. On macOS the window is already
        # in front of the owner and there is nothing to say; on Linux the
        # session runs in tmux and the owner has no way to reach it unless
        # Mission Control tells them the command.
        surface = platform_support.terminal_host().open_session(
            session["id"], arguments, color_rgb=color["rgb"],
        )
        note_window_color(root, session["id"], color, surface)
        return surface
    except platform_support.UnsupportedPlatformOperation as error:
        # Surface the PLATFORM'S OWN refusal. This used to hardcode the macOS
        # wording, so a Linux owner whose only problem was a missing tmux was
        # told the app "requires macOS Terminal" — true of nothing, and it
        # points them at the one fix that cannot work.
        raise RuntimeError(str(error)) from error


def parse_release_multipart(raw: bytes, content_type: str) -> tuple[dict[str, str], list[dict[str, object]]]:
    """Parse only the fields needed by the rejection form; files stay bytes."""
    if "\r" in content_type or "\n" in content_type:
        raise ValueError("invalid attachment form")
    envelope = (
        f"Content-Type: {content_type}\r\n"
        "MIME-Version: 1.0\r\n"
        "\r\n"
    ).encode("utf-8") + raw
    message = BytesParser(policy=email_default).parsebytes(envelope)
    if not message.is_multipart():
        raise ValueError("invalid attachment form")
    fields: dict[str, str] = {}
    attachments: list[dict[str, object]] = []
    for part in message.iter_parts():
        disposition = part.get("Content-Disposition", "")
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        data = part.get_payload(decode=True) or b""
        if filename is not None:
            attachments.append({
                "filename": filename,
                "content_type": part.get_content_type(),
                "data": data,
            })
        elif name in {
            "decision", "reason", "text", "message_type",
            "directive_source", "directive_filename", "document_only", "task_kind", "allow_split",
            "remove_attachments", "title", "mobile", "iphone",
        }:
            try:
                fields[name] = data.decode("utf-8", errors="strict")
            except UnicodeDecodeError as error:
                raise ValueError("form text must be valid UTF-8") from error
    return fields, attachments


def normalize_owner_message_text(text: str) -> tuple[str, int]:
    """Normalize line endings and boundary whitespace before durable intake."""
    normalized = str(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise ValueError("a direction or clarification is required")
    if contract.normalize_owner_direction(normalized) != normalized:
        raise ValueError("the message contains unsupported terminal control characters")
    size = len(normalized.encode("utf-8"))
    return normalized, size


def owner_message_input(fields: dict[str, str]) -> tuple[str, dict[str, object]]:
    """Validate and normalize submitted owner-message fields, checking the text content and the optional directive source/filename. Return the normalized text together with a metadata dict describing the input; raise ValueError on any invalid field."""
    text, size = normalize_owner_message_text(fields.get("text", ""))
    source = str(fields.get("directive_source", "text") or "text").strip().lower()
    filename = str(fields.get("directive_filename", "") or "")
    if source not in {"text", "file"}:
        raise ValueError("message source must be text or file")
    if source == "file":
        if (
            not filename or Path(filename).suffix.lower() not in OWNER_DIRECTIVE_EXTENSIONS
            or Path(filename).name != filename or "\\" in filename
        ):
            filename = Path(filename.replace("\\", "/")).name or "direction.txt"
    return text, {
        "source": source,
        "filename": filename if source == "file" else "",
        "normalized_bytes": size,
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "newline_normalization": "CRLF and CR become LF; leading and trailing whitespace is removed",
    }


def make_handler(root: Path, project_name: str = "", project_description: str = "", manager_url: str = "",
                 settings_home: Path | None = None, ready_token: str = "", project_id: str = "",
                 chat_action_token: str = "", runtime: dict | None = None,
                 api_prefix: str = "", worker_health=None):
    """Build the HTTP request handler class bound to root and the given project/runtime settings (project_name, project_description, manager_url, settings_home, ready_token, project_id, chat_action_token, api_prefix, worker_health). Return the Handler class for use by the HTTP server."""
    runtime = runtime or runtime_identity.PROCESS
    class Handler(BaseHTTPRequestHandler):
        def end_headers(self):
            """Add the anti-framing headers before sending the rest of the response headers. Returns nothing; the effect is that every response carries the frame-guard headers."""
            # Never shown inside another site's frame (finding 4). A contract screen design (owner 2026-11-21) is shown in this
            # page's own sandboxed frame: it alone may be framed, and only by this same page.
            if getattr(self, "_frame_same_origin", False):
                self._frame_same_origin = False      # one response only: a kept-alive connection's next reply is guarded again
                self.send_header("X-Frame-Options", "SAMEORIGIN")
            else:
                for name, value in web_guard.FRAME_HEADERS:
                    self.send_header(name, value)
            super().end_headers()

        def refused(self) -> bool:
            """Check the current request against the web guard's refusal rules and send a 403 JSON error if refused. Return True when the request was refused, False otherwise."""
            reason = web_guard.request_refusal(self.command, self.headers, str(self.server.server_address[0]))
            if reason:
                self.send_json(403, {"error": reason})
            return bool(reason)

        def send_json(self, status: int, value: dict):
            """Write value as a JSON response body with status and no-store caching. Returns nothing; the effect is that the response is sent to the client."""
            body = json.dumps(value).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            """Dispatch an incoming GET request to the matching API or page route. Returns nothing; the output is written directly to the response stream."""
            if self.refused():
                return
            path = urlparse(self.path).path
            if path == "/api/ready":
                ready = {
                    "ready": True,
                    "ready_token": ready_token,
                    "project_name": project_name,
                    "project_ref": board_surface.project_id(root),
                    "runtime": runtime_identity.public(runtime),
                    "surface": {"project_chat": bool(project_id and chat_action_token)},
                }
                if worker_health is not None:
                    ready["watchdog"] = worker_health()
                self.send_json(200, ready); return
            walk_match = re.fullmatch(r"/api/tasks/([^/]+)/walks/(\d{1,3}\.\d{1,3})", path)
            if walk_match:
                # the screenshot of a walk's last step, looked up only through the board's own record
                cc = ((board.snapshot(root).get("requirement_confirmations") or {}).get(unquote(walk_match.group(1))) or {}).get("contract_check") or {}
                picture = str(((cc.get("walks") or {}).get(walk_match.group(2)) or {}).get("picture") or "")
                try:
                    body = Path(picture).read_bytes() if picture else b""
                except OSError:
                    body = b""
                if not body:
                    self.send_json(404, {"error": "no screenshot of that walk"}); return
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body); return
            screens_match = re.fullmatch(r"/api/tasks/([^/]+)/screens/(proposal|contract|approval)(?:/(\d{1,3}))?", path)
            if screens_match:
                # owner 2026-11-21: the contract's screen designs, looked up only through the board's own record (never a path
                # from the request), checked against their recorded hash, served inert (no script, nothing from outside)
                from harness import contract_screens
                task_name = unquote(screens_match.group(1))
                state_now = board.snapshot(root)
                source = screens_match.group(2)
                holder = ((state_now.get("requirement_proposals") if source == "proposal" else state_now.get("requirement_confirmations")
                           if source == "contract" else state_now.get("screen_approvals")) or {}).get(task_name) or {}
                manifest = list((holder.get("screens") or {}).get("manifest") or []) if source != "approval" else list(holder.get("manifest") or [])
                if screens_match.group(3) is None:
                    self.send_json(200, {"task": task_name, "names": [item["name"] for item in manifest]}); return
                index = int(screens_match.group(3))
                if index >= len(manifest):
                    self.send_json(404, {"error": "no such screen design"}); return
                try:
                    body = contract_screens.read(board.screens_folder(root, task_name), manifest[index])
                except ValueError as error:
                    self.send_json(409, {"error": str(error)}); return
                self._frame_same_origin = True
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Security-Policy", contract_screens.CONTENT_POLICY)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body); return
            if path == "/favicon.png":
                icon = Path(__file__).resolve().parent / "assets" / "nomorehappypath.png"
                try:
                    body = icon.read_bytes()
                except OSError:
                    body = b"not found\n"
                    self.send_response(404)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            assets = {"/api/agent-view-assets/xterm.js": ("xterm.js", "text/javascript"), "/api/agent-view-assets/xterm.css": ("xterm.css", "text/css")}
            if path in assets:
                name, media = assets[path]
                body = (Path(__file__).parent / "assets" / "xterm" / name).read_bytes()
                self.send_response(200); self.send_header("Content-Type", media); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
            if path.startswith("/api/agent-view/"):
                try:
                    self.send_json(200, agent_view.capture(root, unquote(path[len("/api/agent-view/"):])) )
                except ValueError as error:
                    self.send_json(410, {"error": str(error)})
                return
            if path == "/api/board":
                self.send_json(200, payload(root)); return
            if path == "/api/dashboard":
                # A managed Projects worker is already identified by its
                # worker-derived project context. Its browser has no need for
                # a trusted filesystem path, so do not put one on the wire.
                self.send_json(
                    200, dashboard_payload(root, settings_home, expose_path=not bool(project_id), runtime=runtime_identity.public(runtime), managed=bool(project_id)),
                ); return
            if path == "/api/history":
                self.send_json(200, history_payload(root)); return
            if path.startswith("/api/transcripts/"):
                # The harness's own record of one managed terminal, both
                # directions, served as text so it can be read or handed to
                # another agent. See harness/conversation.py.
                from harness import conversation
                session_id = unquote(path[len("/api/transcripts/"):])
                raw = parse_qs(urlparse(self.path).query).get("raw", ["0"])[0] in {"1", "true", "yes"}
                try:
                    text = conversation.conversation_view(root, session_id, raw=raw)
                except ValueError:
                    text = None
                body = (text if text is not None else "no conversation transcript for this session\n").encode("utf-8")
                self.send_response(200 if text is not None else 404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path.startswith("/api/deliverables/"):
                # Owner 2026-10-15: the document the owner reads, served read-only
                # as text from the project's own record; indexes only, never a
                # path from the browser; the same validator the page used.
                status, body, media = serve_owner_document(root, path)
                self.send_response(status)
                self.send_header("Content-Type", media)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            wish_attachment_match = re.fullmatch(r"/api/wishes/([^/]+)/attachments/([^/]+)", path)
            if wish_attachment_match:
                # Owner repair 2026-11-10: a wish's own attached doc or screenshot, served back
                # to the owner's browser so it can be viewed/downloaded, the same way a build
                # download is served above — never a path from the browser, only a lookup by id.
                found = board.wish_attachment_file(root, unquote(wish_attachment_match.group(1)), unquote(wish_attachment_match.group(2)))
                if found is None:
                    body = json.dumps({"error": "that attachment no longer exists"}).encode("utf-8")
                    self.send_response(404)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                file_path, content_type, display_name = found
                try:
                    data = file_path.read_bytes()
                except OSError:
                    body = json.dumps({"error": "that attachment no longer exists"}).encode("utf-8")
                    self.send_response(404)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Disposition", content_disposition("inline", display_name))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path.startswith("/api/releases/") and path.endswith("/findings"):
                # Stage 6b: the FINDINGS.md of an Analyze code task, read from the release's own commit.
                status, body, media = serve_findings_report(root, path)
                self.send_response(status)
                self.send_header("Content-Type", media)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path.startswith("/api/builds/"):
                status, body, opened = open_build_download(root, path)
                if opened is None:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                descriptor, size, name = opened
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", content_disposition("attachment", name))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Content-Length", str(size))
                    self.end_headers()
                    remaining = size
                    while remaining:
                        chunk = os.read(descriptor, min(1 << 20, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    os.close(descriptor)
                return
            if path.startswith("/api/metrics/"):
                task = path.split("/api/metrics/", 1)[1]
                self.send_json(200, {
                    "metrics": lifecycle_metrics.task_metrics(root, task),
                    "duplicates": lifecycle_metrics.duplicate_execution_count(root, task),
                }); return
            if path == "/api/repairs":
                self.send_json(200, {"repairs": board.release_repairs_for_delivery(root)}); return
            if path == "/api/findings":
                self.send_json(200, {"findings": board.list_findings(root)}); return
            if path == "/api/control":
                value = control.snapshot(root)
                value["project_chat"] = global_settings.chat_availability(settings_home)
                if settings_home:
                    value["agent_settings"] = global_settings.load(settings_home)["agent_settings"]
                self.send_json(200, value); return
            if path == "/api/settings":
                try:
                    self.send_json(200, settings_payload(root, settings_home))
                except ValueError as error:
                    self.send_json(400, {"error": str(error)})
                return
            if path == "/":
                body = rendered_page(
                    project_name, project_description, manager_url, project_id, ready_token,
                    chat_action_token, runtime, api_prefix,
                    global_settings.chat_availability(settings_home),
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
            else:
                body = b"not found\n"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            """Dispatch an incoming POST request to the matching API action route. Returns nothing; the output is written directly to the response stream."""
            if self.refused():
                return
            path = urlparse(self.path).path
            try:
                open_app_suffix = "/open-app"
                if path.startswith("/api/releases/") and path.endswith(open_app_suffix):
                    task = unquote(path[len("/api/releases/"):-len(open_app_suffix)])
                    from harness import release_preview as _release_preview
                    result = _release_preview.open_app_bundle(root, task)
                    self.send_json(200, result); return
                if path == "/api/settings/preview":
                    length = int(self.headers.get("Content-Length", "0"))
                    if length > 8 * 1024:
                        raise ValueError("preview settings are too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    section = dict(workspace_settings.load(root).get("preview") or {})
                    for key in ("command", "url_template", "startup_timeout_seconds"):
                        if key in data:
                            section[key] = data[key]
                    preview = workspace_settings.update_preview(root, section)
                    self.send_json(200, {"preview": preview}); return
                if path == "/api/direction-check":
                    # 2026-11-08: the composer asks, before saving the words or starting any agent, whether they are a direction at
                    # all; it reads nothing of the board and writes nothing, so it also answers while the project is paused
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 128 * 1024:
                        raise ValueError("message is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    if board.looks_like_pasted_screen(str(data.get("text", ""))):
                        raise ValueError(board.PASTED_SCREEN_MESSAGE)
                    self.send_json(200, {"ok": True}); return
                owner_cancel = path.startswith("/api/tasks/") and path.endswith("/cancel")
                pause_status = board.pause_state(root).get("status")
                # the owner's Cancel task still works on a paused project; everything else stays read-only
                if pause_status in {"paused", "resuming"} and not (owner_cancel and pause_status == "paused"):
                    self.send_json(409, {
                        "error": "This project is paused and read-only. Resume it from Projects before making changes."
                    }); return
                release_prefix = "/api/releases/"
                if path.startswith(release_prefix) and path.endswith("/view-app"):
                    # 2026-09-28 backlog #12: the owner's one button. Their click
                    # is the decision to run the reviewed candidate.
                    task = unquote(path[len(release_prefix):-len("/view-app")])
                    from harness import release_preview as _release_preview
                    self.send_json(200, _release_preview.request_view(root, task)); return
                if path.startswith(release_prefix) and path.endswith("/preview-retry"):
                    task = unquote(path[len(release_prefix):-len("/preview-retry")])
                    board.clear_release_preview(root, task)
                    self.send_json(200, {"cleared": task}); return
                if path.startswith(release_prefix) and path.endswith("/preview-skip"):
                    # The owner says there is nothing to run for this release:
                    # the acceptance step proceeds on the delivered files.
                    task = unquote(path[len(release_prefix):-len("/preview-skip")])
                    release = (board.snapshot(root).get("releases") or {}).get(task) or {}
                    recorded = release.get("preview") or {}
                    state_now = board.snapshot(root)
                    workspace = str((state_now.get("task_workspaces") or {}).get(task) or recorded.get("workspace") or "")
                    branch_record = (state_now.get("task_branches") or {}).get(task)
                    branch = (str(branch_record.get("branch") or "") if isinstance(branch_record, dict) else str(branch_record or "")).removeprefix("refs/heads/")
                    value = board.record_release_preview(root, task, {
                        "status": "skipped", "head_commit": str(release.get("head_commit") or ""),
                        "workspace": workspace, "branch": branch, "skipped_at": board.now(),
                    })
                    self.send_json(200, {"preview": value}); return
                if path.startswith(release_prefix) and path.endswith("/push-instruction"):
                    task = unquote(path[len(release_prefix):-len("/push-instruction")])
                    length = int(self.headers.get("Content-Length", "0"))
                    if length > 64 * 1024:
                        raise ValueError("push instruction is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    response = board.record_remote_push_instruction(
                        root, task, str(data.get("remote", "")), str(data.get("branch", "")),
                        str(data.get("expected_remote_tip", "")),
                    )
                    self.send_json(201, response); return
                if path.startswith(release_prefix) and path.endswith("/push-confirm"):
                    task = unquote(path[len(release_prefix):-len("/push-confirm")])
                    length = int(self.headers.get("Content-Length", "0"))
                    if length > 64 * 1024:
                        raise ValueError("push confirmation is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    response = board.confirm_remote_push(root, task, str(data.get("instruction_id", "")))
                    self.send_json(201, response); return
                upload_prefix = "/api/uploads/"
                if path.startswith(upload_prefix) and path.endswith("/retry"):
                    # The owner's "Upload again": same checks as Accept (refused() above, paused projects refused). It appends an
                    # attempt to the same upload; it never creates a second one and has no command-line twin.
                    task = unquote(path[len(upload_prefix):-len("/retry")])
                    self.send_json(200, {"upload": upload_on_accept.retry(root, task)}); return
                if path.startswith(release_prefix) and path.endswith("/decision"):
                    task = unquote(path[len(release_prefix):-len("/decision")])
                    length = int(self.headers.get("Content-Length", "0"))
                    content_type = self.headers.get("Content-Type", "")
                    if length > board.MAX_TOTAL_ATTACHMENT_BYTES + 512 * 1024:
                        raise ValueError("response and attachments are too large")
                    raw = self.rfile.read(length)
                    if content_type.lower().startswith("multipart/form-data"):
                        fields, attachments = parse_release_multipart(raw, content_type)
                        response = board.record_release_decision(
                            root, task, fields.get("decision", ""), fields.get("reason", ""),
                            saved_data_confirmed=fields.get("saved_data_confirmed", ""),
                            **_upload_kwargs(settings_home, project_id))
                        upload_on_accept.wake(root)    # after the response is saved; a no-op when this Accept saved no upload
                        try:
                            response = board.add_release_attachments(root, task, attachments)
                        except ValueError as error:
                            self.send_json(400, {
                                "message": f"Your response was saved, but one or more attachments were not stored. {error}",
                                "decision_recorded": True,
                            }); return
                        except OSError:
                            self.send_json(500, {
                                "message": "Your response was saved, but one or more attachments could not be stored. Please try again without those files.",
                                "decision_recorded": True,
                            }); return
                        self.send_json(201, {"decision": response, "message": "Your response was saved with its attachments."}); return
                    if length > 128 * 1024:
                        raise ValueError("response is too large")
                    data = json.loads(raw or b"{}")
                    response = board.record_release_decision(
                        root, task, str(data.get("decision", "")), str(data.get("reason", "")),
                        saved_data_confirmed=str(data.get("saved_data_confirmed", "")),
                        **_upload_kwargs(settings_home, project_id))
                    upload_on_accept.wake(root)        # after the response is saved; a no-op when this Accept saved no upload
                    self.send_json(201, {"decision": response}); return
                security_prefix, security_suffix = "/api/tasks/", "/security"
                if path.startswith(security_prefix) and path.endswith(security_suffix):
                    # Owner 2026-10-12: the per-task Enhanced security checkbox.
                    task = unquote(path[len(security_prefix):-len(security_suffix)])
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 64 * 1024:
                        raise ValueError("the payload is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(data, dict):
                        raise ValueError('send a JSON object with "enhanced": true or false')
                    result = board.set_task_security(root, task, data.get("enhanced"))
                    self.send_json(201, result); return
                spec_answers_prefix, spec_answers_suffix = "/api/tasks/", "/spec-answers"
                if path.startswith(spec_answers_prefix) and path.endswith(spec_answers_suffix):
                    # write-specs-technical-chapters R2: the owner's one round of answers to the
                    # Write-specs question card (fixed, conditional and Delivery's own app-specific
                    # questions together).
                    task = unquote(path[len(spec_answers_prefix):-len(spec_answers_suffix)])
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 64 * 1024:
                        raise ValueError("the payload is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(data, dict):
                        raise ValueError("send a JSON object of {question key: chosen option text}")
                    result = board.record_spec_answers(root, task, data)
                    self.send_json(201, result); return
                if path == "/api/support-plan":
                    # Owner, 2026-11-07: the project-level "This app gets Support" line in Give direction,
                    # for an existing project that did not tick it at New project time.
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 64 * 1024:
                        raise ValueError("the payload is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(data, dict):
                        raise ValueError('send a JSON object with "on": true or false')
                    result = board.set_project_support_plan(root, data.get("on"))
                    self.send_json(201, result); return
                if path == "/api/helper-agents-switch":
                    # Owner 2026-12-21: the project-level "Let the agents use helper agents" switch; read live by the agents.
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 64 * 1024:
                        raise ValueError("the payload is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(data, dict):
                        raise ValueError('send a JSON object with "on": true or false')
                    result = board.set_project_helper_agents(root, data.get("on"))
                    self.send_json(201, result); return
                if path == "/api/skill-library-switch":
                    # The project-level "Use the skill library" switch (SKILL_LIBRARY_SPEC.md
                    # "Switching and updating"): takes effect for the next proposal; a task
                    # already agreed keeps its list to the end.
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 64 * 1024:
                        raise ValueError("the payload is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(data, dict):
                        raise ValueError('send a JSON object with "on": true or false')
                    result = board.set_project_skill_library(root, data.get("on"))
                    self.send_json(201, result); return
                # task build-wish-list: the Wish list view's own five routes, next to
                # /api/support-plan because they are the same kind of thing — a project-level
                # record kept and written the same way.
                if path == "/api/wishes":
                    # Owner repair 2026-11-10: a wish can now carry attachments too, the same
                    # multipart-or-JSON dual path as /api/agents/<id>/owner-message below.
                    length = int(self.headers.get("Content-Length", "0"))
                    content_type = self.headers.get("Content-Type", "")
                    if length < 0 or length > board.MAX_TOTAL_ATTACHMENT_BYTES + 512 * 1024:
                        raise ValueError("the wish and its attachments are too large")
                    raw = self.rfile.read(length)
                    if len(raw) != length:
                        raise ValueError("wish upload is incomplete")
                    if content_type.lower().startswith("multipart/form-data"):
                        fields, attachments = parse_release_multipart(raw, content_type)
                        result = board.add_project_wish(root, fields.get("title"), fields.get("text"), attachments)
                    else:
                        data = json.loads(raw or b"{}")
                        if not isinstance(data, dict):
                            raise ValueError('send a JSON object with "title" and "text"')
                        result = board.add_project_wish(root, data.get("title"), data.get("text"))
                    self.send_json(201, result); return
                wish_prefix = "/api/wishes/"
                if path.startswith(wish_prefix) and path.endswith("/edit"):
                    # Owner repair 2026-11-11 round 3: the one edit dialog (the same shape as
                    # the add dialog) can also add new attachments and remove existing ones, the
                    # same multipart-or-JSON dual path as /api/wishes itself.
                    wish_id = unquote(path[len(wish_prefix):-len("/edit")])
                    length = int(self.headers.get("Content-Length", "0"))
                    content_type = self.headers.get("Content-Type", "")
                    if length < 0 or length > board.MAX_TOTAL_ATTACHMENT_BYTES + 512 * 1024:
                        raise ValueError("the wish and its attachments are too large")
                    raw = self.rfile.read(length)
                    if len(raw) != length:
                        raise ValueError("wish upload is incomplete")
                    if content_type.lower().startswith("multipart/form-data"):
                        fields, attachments = parse_release_multipart(raw, content_type)
                        try:
                            remove_ids = json.loads(fields.get("remove_attachments") or "[]")
                        except json.JSONDecodeError:
                            raise ValueError('"remove_attachments" must be a JSON array of attachment ids')
                        if not isinstance(remove_ids, list):
                            raise ValueError('"remove_attachments" must be a JSON array of attachment ids')
                        result = board.edit_project_wish(root, wish_id, fields.get("title"), fields.get("text"), attachments, remove_ids)
                    else:
                        data = json.loads(raw or b"{}")
                        if not isinstance(data, dict):
                            raise ValueError('send a JSON object with "title" and "text"')
                        result = board.edit_project_wish(root, wish_id, data.get("title"), data.get("text"))
                    self.send_json(200, {"wishes": result}); return
                if path.startswith(wish_prefix) and path.endswith("/done"):
                    wish_id = unquote(path[len(wish_prefix):-len("/done")])
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 64 * 1024:
                        raise ValueError("the payload is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(data, dict):
                        raise ValueError('send a JSON object with "done": true or false')
                    result = board.set_project_wish_done(root, wish_id, data.get("done"))
                    self.send_json(200, {"wishes": result}); return
                if path.startswith(wish_prefix) and path.endswith("/remove"):
                    wish_id = unquote(path[len(wish_prefix):-len("/remove")])
                    result = board.remove_project_wish(root, wish_id)
                    self.send_json(200, {"wishes": result}); return
                if path == "/api/wishes/reorder":
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 64 * 1024:
                        raise ValueError("the payload is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(data, dict):
                        raise ValueError('send a JSON object with "order": [wish ids]')
                    result = board.reorder_project_wishes(root, data.get("order"))
                    self.send_json(200, {"wishes": result}); return
                req_prefix, req_suffix = "/api/tasks/", "/requirements-decision"
                if path.startswith(req_prefix) and path.endswith(req_suffix):
                    task = unquote(path[len(req_prefix):-len(req_suffix)])
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 64 * 1024:
                        raise ValueError("the decision payload is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    event = board.record_requirements_decision(
                        root, task, str(data.get("decision", "")), str(data.get("text", "")),
                        version=data.get("version"), answers=data.get("answers"), token=str(data.get("token", "")), small_change=data.get("small_change"),
                        skills=data.get("skills"),
                    )
                    self.send_json(201, {"decision": event}); return
                ask_prefix, ask_suffix = "/api/agent-questions/", "/answer"
                if path.startswith(ask_prefix) and path.endswith(ask_suffix):
                    question_id = unquote(path[len(ask_prefix):-len(ask_suffix)])
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 16 * 1024:
                        raise ValueError("the answer is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    event = board.record_agent_question_answer(root, question_id, str(data.get("answer", "")), data.get("choice"))
                    self.send_json(201, {"answer": event}); return
                finding_match = re.fullmatch(r"/api/tasks/([^/]+)/findings/([^/]+)/([^/]+)/close", path)
                if finding_match:
                    # accept-after-repair R8: the owner closes one finding of a failed review ("Does not apply"); a safety, data-loss or
                    # leak finding takes his own words. Owner-only: this route exists on the owner's page, never on an agent's surface.
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 8 * 1024:
                        raise ValueError("the decision is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    self.send_json(200, board.owner_finding_close(
                        root, unquote(finding_match.group(1)), unquote(finding_match.group(2)), unquote(finding_match.group(3)),
                        str(data.get("words", "")))); return
                choose_prefix, choose_suffix = "/api/owner-actions/", "/choose"
                if path.startswith(choose_prefix) and path.endswith(choose_suffix):
                    # 2026-11-08: the owner's choice on a red card (Try once more / Give up); the board records it verbatim
                    action_id = unquote(path[len(choose_prefix):-len(choose_suffix)])
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 4 * 1024:
                        raise ValueError("the choice is too large")
                    data = json.loads(self.rfile.read(length) or b"{}")
                    self.send_json(200, board.owner_action_choose(root, action_id, str(data.get("choice", "")))); return
                owner_prefix, owner_suffix = "/api/agents/", "/owner-message"
                if path.startswith(owner_prefix) and path.endswith(owner_suffix):
                    agent_id = unquote(path[len(owner_prefix):-len(owner_suffix)])
                    length = int(self.headers.get("Content-Length", "0"))
                    content_type = self.headers.get("Content-Type", "")
                    if length < 0 or length > board.MAX_TOTAL_ATTACHMENT_BYTES + 512 * 1024:
                        raise ValueError("message and attachments are too large")
                    raw = self.rfile.read(length)
                    if len(raw) != length:
                        raise ValueError("message upload is incomplete")
                    if content_type.lower().startswith("multipart/form-data"):
                        fields, attachments = parse_release_multipart(raw, content_type)
                        text, input_metadata = owner_message_input(fields)
                        response = board.record_owner_message(
                            root, agent_id, text,
                            fields.get("message_type", "direction"), attachments,
                            document_only=str(fields.get("document_only", "")).strip().lower() in {"1", "true", "on", "yes"},
                            task_kind=str(fields.get("task_kind", "")),
                            allow_split=str(fields.get("allow_split", "")).strip().lower() in {"1", "true", "on", "yes"},
                            mobile=str(fields.get("mobile", "")).strip().lower() in {"1", "true", "on", "yes"},
                            iphone=str(fields.get("iphone", "")).strip().lower() in {"1", "true", "on", "yes"},
                            check_agents=True,
                        )
                    else:
                        if length > 128 * 1024:
                            raise ValueError("message is too large")
                        data = json.loads(raw or b"{}")
                        text, input_metadata = owner_message_input({
                            "text": str(data.get("text", "")),
                            "directive_source": "text",
                        })
                        response = board.record_owner_message(
                            root, agent_id, text,
                            str(data.get("message_type", "direction")), [],
                            document_only=data.get("document_only") is True,
                            task_kind=str(data.get("task_kind", "")),
                            allow_split=data.get("allow_split") is True,
                            mobile=data.get("mobile") is True,
                            iphone=data.get("iphone") is True,
                            check_agents=True,
                        )
                    response["input"] = input_metadata
                    self.send_json(201, response); return
                length = int(self.headers.get("Content-Length", "0"))
                if path.startswith("/api/sessions/") and path.endswith(("/view", "/input")) and (length < 0 or length > 32 * 1024):
                    raise ValueError("terminal request is too large")
                data = json.loads(self.rfile.read(length) or b"{}")
                if path == "/api/settings/connect":
                    result = (
                        global_settings.test_connection(
                            settings_home, data.get("provider", ""), data.get("model", ""),
                            data.get("effort", ""), project_context(root).code_root,
                        )
                        if settings_home else
                        test_provider_connection(root, data.get("provider", ""), data.get("effort", ""), data.get("model", ""))
                    )
                    self.send_json(200, result); return
                if path == "/api/settings":
                    if "workspace_root" in data:
                        raise ValueError("the project folder is managed from Projects and cannot be changed here")
                    selected = data.get("settings", data)
                    if settings_home:
                        global_settings.update_agent_settings(settings_home, selected)
                    else:
                        control.update_agent_settings(root, selected)
                    self.send_json(200, settings_payload(root, settings_home)); return
                session_prefix = "/api/sessions/"
                if path.startswith(session_prefix) and path.endswith(("/view", "/input")):
                    suffix = "/view" if path.endswith("/view") else "/input"
                    session_id = unquote(path[len(session_prefix):-len(suffix)])
                    result = agent_view.open_view(root, session_id) if suffix == "/view" else agent_view.send_input(root, session_id, data.get("text"))
                    self.send_json(200, result); return
                if path == "/api/sessions":
                    session = create_session_request(root, data, settings_home)
                    try:
                        surface = launch_terminal(root, session, manager_home=settings_home)
                    except Exception as error:
                        session = control.fail_launch(root, session["id"], f"unable to open Terminal: {error}")
                        self.send_json(500, {"error": session["reason"], "session": session}); return
                    payload = {"session": session}
                    hint = _attach_hint(surface)
                    if hint:
                        payload["attach_hint"] = hint
                    self.send_json(201, payload); return
                if path == "/api/settings/browse":
                    raise ValueError("the project folder is managed from Projects and cannot be changed here")
                if path == "/api/settings/apply":
                    settings = workspace_settings.load(root)
                    provider = str(data.get("provider", ""))
                    result = workspace_settings.apply_provider_files(settings, provider)
                    self.send_json(200, {"result": result}); return
                if path == "/api/findings":
                    finding = board.record_finding(
                        root,
                        str(data.get("task", "")),
                        str(data.get("title", "")),
                        str(data.get("description", "")),
                        bool(data.get("affects_current_task", False)),
                        str(data.get("evidence", "")),
                    )
                    self.send_json(201, {"finding": finding}); return
                if path == "/api/sessions/stop-all":
                    cleanup = board.stop_all_sessions(root)
                    active = [
                        session for session in control.snapshot(root).get("sessions", [])
                        if session.get("status") in control.ACTIVE_STATUSES
                    ]
                    stopped = [control.stop(root, session["id"]) for session in active]
                    self.send_json(200, {
                        **cleanup,
                        "stopped_sessions": len(stopped),
                        "sessions": stopped,
                    }); return
                prefix, suffix = "/api/sessions/", "/stop"
                if path.startswith(prefix) and path.endswith(suffix):
                    session_id = path[len(prefix):-len(suffix)]
                    cleanup = board.stop_session(root, session_id)
                    stopped = [control.stop(root, value) for value in cleanup.get("related_session_ids", [session_id])]
                    primary = next((value for value in stopped if value.get("id") == session_id), stopped[0] if stopped else {})
                    self.send_json(200, {"session": primary, "stopped_sessions": stopped, "cleanup": cleanup}); return
                task_prefix, cancel_suffix = "/api/tasks/", "/cancel"
                if path.startswith(task_prefix) and path.endswith(cancel_suffix):
                    # Backlog #10: the owner's explicit Cancel task, the only
                    # action that cancels a task; Stop keeps it.
                    cancelled_task = unquote(path[len(task_prefix):-len(cancel_suffix)])
                    cleanup = board.cancel_task(root, cancelled_task)
                    stopped = [control.stop(root, value) for value in cleanup.get("related_session_ids", [])]
                    notify_cto_of_cancel(root, cancelled_task)
                    self.send_json(200, {**cleanup, "stopped_sessions": stopped}); return
                agent_prefix, recovery_suffix = "/api/agents/", "/recover"
                if path.startswith(agent_prefix) and path.endswith(recovery_suffix):
                    agent_id = path[len(agent_prefix):-len(recovery_suffix)]
                    self.send_json(200, {"recovery": board.request_recovery(root, agent_id)}); return
                finding_prefix, decision_suffix = "/api/findings/", "/decision"
                if path.startswith(finding_prefix) and path.endswith(decision_suffix):
                    finding_id = unquote(path[len(finding_prefix):-len(decision_suffix)])
                    finding = board.record_finding_decision(root, finding_id, str(data.get("decision", "")))
                    dispatch = dispatch_approved_findings(root, settings_home) if finding.get("decision") == "fix" else {"status": "not_requested"}
                    self.send_json(200, {"finding": finding, "dispatch": dispatch}); return
                self.send_json(404, {"error": "not found"})
            except (ValueError, json.JSONDecodeError) as error:
                self.send_json(400, {"error": str(error)})
            except Exception as error:
                self.send_json(500, {"error": str(error)})

        def log_message(self, *_):
            """Suppress the base handler's default per-request access logging; the ignored varargs are received as _. Return: nothing, since all logging output is discarded."""
            return

    return Handler


def serve(root: Path, host: str = "127.0.0.1", port: int = 8742,
          project_name: str = "", project_description: str = "", manager_url: str = "",
          settings_home: Path | None = None, ready_token: str = "", project_id: str = "") -> None:
    """Run the live board HTTP server on host and port for root, recovering pending git transactions and ledgers first and wiring project_name, project_description, manager_url, settings_home, ready_token, and project_id into the handler. Returns nothing; the effect is that the process blocks serving requests until interrupted."""
    board.recover_git_transactions(root)
    board.certify_legacy_review_ledgers(root)
    release_coordinator.coordinate(root)
    upload_on_accept.wake(root, include_stopped=True)    # every saved Accept whose upload is not "uploaded" runs once more
    server = ThreadingHTTPServer(
        (host, port), make_handler(
            root, project_name, project_description, manager_url, settings_home, ready_token, project_id,
        ),
    )
    print(f"Live NoMoreHappyPath Board: http://{host}:{server.server_address[1]}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv=None) -> int:
    """Parse argv as the command-line entry point and launch the live board server with the resulting settings. Return the process exit status code."""
    parser = argparse.ArgumentParser(description="Live zero-config NoMoreHappyPath board display")
    add_context_arguments(parser)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8742)
    parser.add_argument("--project-name", default="", help="display name when opened from the projects manager")
    parser.add_argument("--project-description", default="")
    parser.add_argument("--manager-url", default="", help="the projects landing page to link back to")
    parser.add_argument("--project-id", default="", help=argparse.SUPPRESS)
    parser.add_argument("--settings-home", default="", help="manager-owned global settings directory")
    parser.add_argument("--ready-token", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    serve(context_from_args(args), args.host, args.port,
          project_name=args.project_name, project_description=args.project_description,
          manager_url=args.manager_url,
          settings_home=Path(args.settings_home).resolve() if args.settings_home else None,
          ready_token=args.ready_token, project_id=args.project_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
