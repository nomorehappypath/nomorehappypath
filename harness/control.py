#!/usr/bin/env python3
# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Local, loopback-only lifecycle registry for visible CLI agent sessions."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import signal
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness import redaction
from harness.project_context import ProjectRoot, add_context_arguments, context_from_args, project_context


KINDS = {
    "codex_delivery": {"label": "CODEX CLI", "role": "Delivery Agent", "vendor": "OpenAI"},
    "claude_reviewer": {"label": "CLAUDE CLI", "role": "Independent Reviewer", "vendor": "Anthropic"},
    "claude_cto": {"label": "CTO (CLAUDE)", "role": "CTO", "vendor": "Anthropic"},
}
# Shipped defaults for a NEW install (owner, 2026-11-05: cheaper models). Builder and Reviewer must stay from different AI companies.
# Saved choices are never rewritten when these change.
ROLE_SETTINGS = {
    "delivery": {"label": "Delivery Agent", "default_provider": "claude", "default_model": "sonnet", "default_effort": "medium"},
    "cto": {"label": "CTO", "default_provider": "claude", "default_model": "sonnet", "default_effort": "low"},
    "reviewer": {"label": "Independent Reviewer", "default_provider": "codex", "default_model": "gpt-6.2-sol", "default_effort": "high"},
}
PROVIDERS = {
    "codex": {"label": "Codex", "short": "Codex", "binary_env": "HARNESS_CODEX_BIN", "vendor": "OpenAI"},
    "claude": {"label": "Claude", "short": "Claude", "binary_env": "HARNESS_CLAUDE_BIN", "vendor": "Anthropic"},
    # Antigravity CLI: the executable is `agy`, not the provider id (spec M-1).
    "gemini": {"label": "Gemini (Antigravity CLI)", "short": "Gemini", "binary_env": "HARNESS_AGY_BIN", "executable": "agy",
               "vendor": "Google"},
}
# Gemini sessions may only run Google's models (spec M-3): the Antigravity CLI
# also lists third-party models on some plans, and a Claude model behind the
# Gemini provider would defeat the cross-vendor review rule.
GEMINI_MODEL_PREFIX = "gemini-"
PROVIDER_EFFORTS = {
    # Verified live 2026-09-24: Codex's API accepts low … xhigh, max; its own
    # model catalog adds "ultra" (maximum reasoning with automatic task
    # delegation) on the Sol and Terra tiers.
    "codex": {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high", "max": "Max",
              "ultra": "Ultra (delegates subtasks)"},
    # Claude Code 2.1.281: --effort low, medium, high, xhigh, max.
    "claude": {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high", "max": "Max"},
    # Antigravity CLI 1.3.1: --effort low|medium|high|xhigh|max.
    "gemini": {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high", "max": "Max"},
}
# What each suggested model is for, in the providers' own words where they
# give them (the CLI pickers, 2026-09-24) — shown next to the ID in Settings
# so nobody has to remember which is which.
PROVIDER_MODEL_DESCRIPTIONS = {
    "codex": {
        "gpt-6.3-astra": "Frontier intelligence for the most demanding work (Codex default)",
        "gpt-6.2-sol": "Workhorse model for coding and everyday work",
        "gpt-6.1-terra": "Balanced model for straightforward work",
        "gpt-6-luna": "Fast and affordable model for easier tasks",
        "gpt-6.2-astra": "Previous frontier model",
        "gpt-6-astra": "Earlier frontier model",
        "gpt-6.1-sol": "Previous workhorse model",
        "gpt-6-sol": "Earlier workhorse model",
        "gpt-5.6-sol": "Older coding model for complex work",
        "gpt-5.6-terra": "Older balanced model for straightforward work",
        "gpt-5.6-luna": "Older fast and efficient model",
        "codex-auto-review": "Codex's own code-review model",
    },
    "claude": {
        "claude-opus-5-6[1m]": "Opus 5.6 with 1M context — best for everyday, complex tasks (Claude default)",
        "claude-opus-5-6": "Opus 5.6 — best for everyday, complex tasks",
        "opus[1m]": "Latest Opus with 1M context (alias)",
        "claude-fable-5-2[1m]": "Fable 5.2 with 1M context — most capable for the hardest, longest-running tasks",
        "claude-fable-5-2": "Fable 5.2 — most capable for the hardest, longest-running tasks",
        "fable": "Latest Fable (alias)",
        "claude-sonnet-5-6": "Sonnet 5.6 — efficient for routine tasks",
        "claude-haiku-5-5": "Haiku 5.5 — fastest for quick answers",
        "opus": "Latest Opus (alias)",
        "sonnet": "Latest Sonnet (alias) — efficient for routine tasks",
        "haiku": "Latest Haiku (alias) — fastest for quick answers",
        "claude-opus-5-5[1m]": "Opus 5.5 with 1M context — previous Opus",
        "claude-opus-5-5": "Opus 5.5 — previous Opus",
        "claude-fable-5-1[1m]": "Fable 5.1 with 1M context — previous Fable",
        "claude-fable-5-1": "Fable 5.1 — previous Fable",
        "claude-sonnet-5-5": "Sonnet 5.5 — previous Sonnet",
        "claude-fable-5[1m]": "Fable 5 with 1M context — earlier Fable",
        "claude-fable-5": "Fable 5 — earlier Fable",
        "claude-opus-5": "Opus 5 — earlier Opus",
        "claude-sonnet-5": "Sonnet 5 — earlier Sonnet",
        "claude-haiku-4-5-20251001": "Haiku 4.5 — previous Haiku",
    },
    "gemini": {
        "gemini-3.1-pro-high": "Gemini 3.1 Pro, high thinking — strongest, for complex work (Gemini default)",
        "gemini-3.1-pro-low": "Gemini 3.1 Pro, low thinking — strong and quicker",
        "gemini-3.8-flash-high": "Gemini 3.8 Flash, high thinking — fast and capable",
        "gemini-3.8-flash-medium": "Gemini 3.8 Flash, medium thinking — fast everyday model",
        "gemini-3.8-flash-low": "Gemini 3.8 Flash, low thinking — fastest, for simple tasks",
    },
}
PROVIDER_MODELS = {
    # Suggestions only, newest first. The settings UI also accepts a full
    # model ID so the harness does not become stale when a provider releases
    # another model. Owner 2026-12-24: a model is obsolete ONLY when the
    # provider no longer accepts it ("opus 5.5 is not obsolete"); those move
    # to OBSOLETE_MODELS below. A model that still works stays here, after
    # the newest ones. Every entry answered a real one-word request through
    # the CLI on 2026-12-24 (Claude Code 2.1.356, Codex 0.173.0, ChatGPT
    # sign-in).
    "codex": [
        "gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna",
        "gpt-6.2-astra", "gpt-6-astra", "gpt-6.1-sol", "gpt-6-sol",
        "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna",
        "codex-auto-review",
    ],
    "claude": [
        "claude-opus-5-6[1m]", "claude-opus-5-6", "opus[1m]",
        "claude-fable-5-2[1m]", "claude-fable-5-2", "fable",
        "claude-sonnet-5-6", "claude-haiku-5-5", "opus", "sonnet", "haiku",
        "claude-opus-5-5[1m]", "claude-opus-5-5", "claude-fable-5-1[1m]", "claude-fable-5-1", "claude-sonnet-5-5",
        "claude-fable-5[1m]", "claude-fable-5", "claude-opus-5", "claude-sonnet-5", "claude-haiku-4-5-20251001",
    ],
    # `agy models` on 2026-10-07, filtered to Google's own models (GEMINI_MODEL_PREFIX).
    "gemini": [
        "gemini-3.1-pro-high", "gemini-3.1-pro-low",
        "gemini-3.8-flash-high", "gemini-3.8-flash-medium", "gemini-3.8-flash-low",
    ],
}
# "If repairs keep failing, retry once with": the default of that Settings field for each vendor is the strongest model of the vendor's own list
# above (the lists are suggestions, newest first, so this says which one is strongest). Kept next to the catalog so the two are edited together;
# a test pins every entry to the catalog. Gemini's field exists but is never live-tested.
STRONGEST_MODELS = {"codex": "gpt-6.3-astra", "claude": "claude-fable-5-2[1m]", "gemini": "gemini-3.1-pro-high"}
RECOVERY_EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max", "ultra")
RECOVERY_MIN_EFFORT = "high"
PROVIDER_DEFAULT_MODELS = {"codex": "gpt-6.2-sol", "claude": "opus", "gemini": "gemini-3.1-pro-high"}
# Models the provider no longer accepts (owner 2026-12-24: only these are obsolete; a model that still works is not). Each was refused
# by the Codex CLI on a ChatGPT sign-in on 2026-12-24 and names the current model to use instead. A saved setting or a running agent on
# one of these is never changed by the app: Settings shows a line that says what to change (obsolete_model_uses); no project tile is marked (owner 2026-12-25).
OBSOLETE_MODELS = {
    "codex": {
        "gpt-5.6-sol-wm": "gpt-6.2-sol", "gpt-5.5": "gpt-6.2-sol", "gpt-5.4": "gpt-6.2-sol", "gpt-5.3-codex-spark": "gpt-6.2-sol",
        "gpt-5.4-mini": "gpt-6-luna",
    },
    "claude": {},
    "gemini": {},
}
OBSOLETE_ROLE_NAMES = {"delivery": "Builder", "reviewer": "Reviewer", "cto": "CTO"}


def obsolete_model_uses(agent_settings: Any = None, *, recovery_models: Any = None, reviewer_retry_models: Any = None,
                        app_test_models: Any = None, sessions: Any = ()) -> list[dict[str, str]]:
    """Every place that names an obsolete model: {"where", "model", "replacement"}, in a fixed order, each place once.

    Reads Settings (the three roles, the two retry models, the app-test models) and the agents a project has started (each keeps the
    model it was started with). Anything unreadable or unknown is simply not reported; nothing is changed here.
    """
    uses: list[dict[str, str]] = []

    def add(where: str, provider: Any, model: Any) -> None:
        replacement = OBSOLETE_MODELS.get(str(provider or "").strip().lower(), {}).get(str(model or "").strip())
        if replacement and not any(u["where"] == where and u["model"] == str(model).strip() for u in uses):
            uses.append({"where": where, "model": str(model).strip(), "replacement": replacement})

    settings = agent_settings if isinstance(agent_settings, dict) else {}
    for role, name in OBSOLETE_ROLE_NAMES.items():
        entry = settings.get(role) if isinstance(settings.get(role), dict) else {}
        add(f"{name} (Settings)", entry.get("provider"), entry.get("model"))
    for label, block in (("Retry model for failed repairs", recovery_models), ("Retry model for the reviewer", reviewer_retry_models),
                         ("App test model", app_test_models)):
        for provider, model in (block.items() if isinstance(block, dict) else ()):
            add(f"{label} (Settings)", provider, model)
    for session in sessions or ():
        if isinstance(session, dict):
            try:
                name = OBSOLETE_ROLE_NAMES.get(role_for_kind(str(session.get("kind", ""))), "Agent")
            except (KeyError, ValueError):
                name = "Agent"
            add("Agent already started" if name == "Agent" else f"{name} agent already started", session.get("provider"), session.get("model"))
    return uses

MODEL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/\-\[\]]{0,119}$")
# Backward-compatible union for older callers; validation is provider-specific.
EFFORTS = {key: label for values in PROVIDER_EFFORTS.values() for key, label in values.items()}
KIND_TO_ROLE = {
    "codex_delivery": "delivery",
    "claude_reviewer": "reviewer",
    "claude_cto": "cto",
    "delivery": "delivery",
    "reviewer": "reviewer",
    "cto": "cto",
}
ACTIVE_STATUSES = {"launching", "running", "stopping", "pausing"}


def _attach_seconds(name: str, default: float) -> float:
    """Read a float timeout from the environment variable `name`, falling back to `default`.

    Return `default` when the variable is unset, unparsable, or outside the
    sane window (0, 1e7); otherwise give back the parsed value.
    """
    try:
        value = float(os.environ.get(name, "") or default)
    except ValueError:
        return default
    return value if 0 < value < 1e7 else default


# How long a terminal may take to attach after it is launched: 30 s for a fresh launch.
# A staged resume relaunch waits in line with no clock (see _reconcile) and gets
# RESUME_ATTACH_SECONDS from the moment it is actually launched
# (mark_resume_launch_requested): Open used to expire staged sessions during a slow
# board start (2026-10-15).
LAUNCH_ATTACH_SECONDS = _attach_seconds("HARNESS_LAUNCH_ATTACH_SECONDS", 30.0)
RESUME_ATTACH_SECONDS = _attach_seconds("HARNESS_RESUME_ATTACH_SECONDS", 120.0)
# Hard limits for visible work. A stopping process keeps its slot until the
# registry observes it exited, preventing a fast double-click from exceeding
# capacity.
MAX_ACTIVE_SESSIONS = {
    "codex_delivery": 2,
    "claude_reviewer": 2,
    "claude_cto": 1,
}
SESSION_COLORS = {
    "black": {"label": "Standard black", "hex": "#000000", "rgb": (0, 0, 0)},
    "blue": {"label": "Ocean blue", "hex": "#123B5D", "rgb": (0x12, 0x3B, 0x5D)},
    "purple": {"label": "Plum purple", "hex": "#42275A", "rgb": (0x42, 0x27, 0x5A)},
    "green": {"label": "Forest green", "hex": "#164A35", "rgb": (0x16, 0x4A, 0x35)},
    "red": {"label": "Brick red", "hex": "#5A2525", "rgb": (0x5A, 0x25, 0x25)},
    "amber": {"label": "Dark amber", "hex": "#5A4314", "rgb": (0x5A, 0x43, 0x14)},
}
# Issue #92: the colour each role wears in Mission Control (its name, its row, its screen). `hex` draws bars and
# borders; `ink` is the same colour dark enough for the role's name to keep 4.5:1 on white. Owners choose from this
# list in Settings, so every choice stays readable.
# `terminal` is the same colour dark enough to be the agent's CLI window background under light text (owner 2026-11-17:
# "if i have multiple agents cli open i know by the color who is who").
ROLE_COLOR_CHOICES = {
    "teal": {"label": "Teal", "hex": "#14b8a6", "ink": "#0f766e", "terminal": "#0F3F3B"},
    "coral": {"label": "Coral", "hex": "#f97361", "ink": "#b8392a", "terminal": "#5A2522"},
    "purple": {"label": "Purple", "hex": "#8b7cf6", "ink": "#5b4bc4", "terminal": "#42275A"},
    "blue": {"label": "Blue", "hex": "#3b82f6", "ink": "#1d4ed8", "terminal": "#123B5D"},
    "green": {"label": "Green", "hex": "#22c55e", "ink": "#15803d", "terminal": "#164A35"},
    "amber": {"label": "Amber", "hex": "#f59e0b", "ink": "#b45309", "terminal": "#5A4314"},
    "pink": {"label": "Pink", "hex": "#ec4899", "ink": "#be185d", "terminal": "#5A1F3D"},
}
DEFAULT_ROLE_COLORS = {"delivery": "teal", "reviewer": "coral", "cto": "purple"}
# A session's colour when the owner picked none for this one start: the window takes its role's Settings colour.
SETTINGS_COLOR = "settings"
SETTINGS_COLOR_LABEL = "Settings colour"


def terminal_color(session: dict[str, Any], settings: dict[str, Any] | None) -> dict[str, Any]:
    """The colour one agent's CLI window opens in, as {label, hex, rgb}.

    Takes the session record and the global Settings document (None or a damaged one means the default role colours).
    An explicit SESSION_COLORS choice for this one start wins; SETTINGS_COLOR (or no colour) means the role's Settings
    colour, in its dark `terminal` shade; a session whose kind has no role opens standard black.
    """
    chosen = str(session.get("color") or SETTINGS_COLOR)
    # Before 2026-11-17 every start without a pick stored "black", so an old "black" is not a choice: only a black the
    # owner picked (color_chosen) stays black; any other stored colour could only come from the dialog and is kept.
    if chosen in SESSION_COLORS and (chosen != "black" or session.get("color_chosen")):
        return dict(SESSION_COLORS[chosen])
    role = KIND_TO_ROLE.get(str(session.get("kind") or ""))
    if role not in DEFAULT_ROLE_COLORS:
        return dict(SESSION_COLORS["black"])
    stored = settings.get("role_colors") if isinstance(settings, dict) else None
    choice = ROLE_COLOR_CHOICES[validated_role_colors(stored, repair=True)[role]]
    value = choice["terminal"]
    return {"label": f"{SETTINGS_COLOR_LABEL} ({choice['label']})", "hex": value, "rgb": _rgb(value)}


def _rgb(value: str) -> tuple[int, int, int]:
    """'#RRGGBB' as a (red, green, blue) tuple of 0-255 ints."""
    return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))


def session_window_color(session: dict[str, Any]) -> dict[str, Any]:
    """The {label, hex, rgb} a reopened window of this session uses: the colour its window opened in (`window_color`),
    else the colour terminal_color gives with the default role colours. Takes the session record."""
    recorded = session.get("window_color") or {}
    value = str(recorded.get("hex") or "") if isinstance(recorded, dict) else ""
    if len(value) == 7 and value.startswith("#"):
        try:
            return {"label": str(recorded.get("label") or ""), "hex": value, "rgb": _rgb(value)}
        except ValueError:
            pass
    return terminal_color(session, None)


def session_window_rgb(session: dict[str, Any]) -> tuple[int, int, int]:
    """The (r, g, b) of session_window_color(session). Takes the session record."""
    return session_window_color(session)["rgb"]


def record_window_color(root: Path, session_id: str, color: dict[str, Any]) -> None:
    """Save on the session the colour its window just opened in ({label, hex}), so View agent and the agent row show
    that window's real colour even after Settings change. Takes the project root, the session id and the colour; a
    session that no longer exists is left alone."""
    with locked_state(root) as state:
        session = (state.get("sessions") or {}).get(session_id)
        if session is not None:
            session["window_color"] = {"label": str(color.get("label") or ""), "hex": str(color.get("hex") or "")}


def validated_role_colors(value: Any, *, repair: bool = False) -> dict[str, str]:
    """Return one colour id from ROLE_COLOR_CHOICES for every role, the role's default where none is given.

    `value` maps role to colour id (None or a missing role means the default). An unknown role or colour raises
    ValueError, unless `repair` is set (a stored document), when that role falls back to its default instead.
    """
    if value is None:
        value = {}
    if not isinstance(value, dict):
        if repair:
            return dict(DEFAULT_ROLE_COLORS)
        raise ValueError("role colors must be an object")
    result = dict(DEFAULT_ROLE_COLORS)
    for role, color in value.items():
        # a colour that is not text (a list, an object) is unknown too, never a crash (PR #96 review)
        if role not in DEFAULT_ROLE_COLORS or not isinstance(color, str) or color not in ROLE_COLOR_CHOICES:
            if repair:
                continue
            raise ValueError("unknown role color; choose one of: " + ", ".join(ROLE_COLOR_CHOICES))
        result[role] = color
    return result


def session_identity(kind: str, provider: str) -> dict[str, str]:
    """The label and vendor a session of `kind` running `provider` shows and declares.

    The role kinds (`codex_delivery`, `claude_reviewer`, `claude_cto`) are role
    identities and stay as they are; what the window says and which vendor the
    board records come from the provider that actually runs (a Claude Delivery
    agent is not "CODEX CLI", and a Gemini reviewer is vendor Google).
    """
    short = {"codex": "CODEX", "claude": "CLAUDE", "gemini": "GEMINI"}[provider]
    label = f"CTO ({short})" if kind == "claude_cto" else f"{short} CLI"
    return {"label": label, "vendor": PROVIDERS[provider]["vendor"]}


def provider_executable_name(provider: str) -> str:
    """The program a provider runs as: its own `executable` key, else its id (Gemini's is `agy`)."""
    return str(PROVIDERS[provider].get("executable", provider))


def claude_launch_budget_seconds() -> float:
    """Worst case of a Claude sign-in check before the terminal opens: three roles in turn, two probes each, plus the usual 30 s."""
    try:
        return 6 * float(os.environ.get("HARNESS_CLAUDE_AUTH_TIMEOUT_SECONDS", "45")) + 30
    except ValueError:
        return 6 * 45 + 30


def now() -> str:
    """Give the current UTC timestamp as an ISO-8601 string. Takes no parameters; the result is the effect."""
    return datetime.now(timezone.utc).isoformat()


def default_agent_settings() -> dict[str, dict[str, str]]:
    """Build the default provider/model/effort block for every role in ROLE_SETTINGS.

    Takes no parameters. The result is a dict keyed by role, each value holding
    that role's default provider, model and effort.
    """
    return {
        role: {
            "provider": values["default_provider"],
            "model": values["default_model"],
            "effort": values["default_effort"],
        }
        for role, values in ROLE_SETTINGS.items()
    }


def role_for_kind(kind: str) -> str:
    """Map a session `kind` (e.g. codex_delivery, claude_reviewer) to its role name.

    Return the role string from KIND_TO_ROLE, or raise ValueError when `kind`
    is not a recognized agent kind.
    """
    try:
        return KIND_TO_ROLE[kind]
    except KeyError as error:
        raise ValueError("unknown agent role") from error


def normalize_provider_effort(provider: str, effort: str) -> str:
    """The CLI spelling of an effort level.

    Both CLIs now accept both "xhigh" and "max" (Claude Code 2.1.281's
    --effort choices; Codex's API enum), so the levels pass through as
    saved. Only the human spellings are folded.
    """
    effort = str(effort).strip().lower().replace("extra-high", "xhigh").replace("extra high", "xhigh")
    return effort


ROLE_NOTICE_NAMES = {"cto": "CTO", "delivery": "Delivery", "reviewer": "Reviewer"}
GEMINI_LEVEL = re.compile(r"^(gemini-.+)-(low|medium|high)$")


def gemini_pair(model: str, effort: str, *, repair: bool) -> tuple[str, str, str]:
    """One consistent (model, effort) for Gemini, and a plain notice when something was changed.

    Antigravity's model ids already carry the thinking level (gemini-3.8-flash-low|medium|high) and the CLI
    rejects a pair where --model and --effort disagree, so the effort the owner chose selects the level of the
    model (the owner's intent wins). A level missing from the catalog is not refused (the catalog is only
    suggestions): the notice says to confirm it with Test connection. xhigh/max cannot exist for a suffixed
    model: refused when the owner saves it, repaired to the model's own level when it is an older stored value.
    Unsuffixed ids and other providers are untouched.
    """
    match = GEMINI_LEVEL.match(model)
    if not match:
        return model, effort, ""
    family, own = match.groups()
    if effort in {"low", "medium", "high"}:
        target = f"{family}-{effort}"
        if target == model:
            return model, effort, ""
        known = target in PROVIDER_MODELS["gemini"]
        notice = (
            f"Gemini's thinking level is part of the model name, so your {effort} effort selects {target} "
            f"(you had {model})"
            + ("" if known else f"; {target} is not in the list this app last saw, so press Test connection to confirm it exists")
        )
        return target, effort, notice
    if repair:
        return model, own, (
            f"Gemini model {model} carries its own thinking level ({own}); the stored effort {effort} was changed to {own}"
        )
    raise ValueError(
        f"Gemini's thinking level is part of the model name: {model} is already {own}. "
        "Choose low, medium or high effort (xhigh and max do not exist for Gemini models)"
    )


def normalize_provider_model(provider: str, model: str) -> str:
    """Return one explicit CLI model, migrating legacy provider-only settings."""
    provider = str(provider).strip().lower()
    model = str(model or "").strip()
    if not model:
        model = PROVIDER_DEFAULT_MODELS.get(provider, "")
    if not MODEL_PATTERN.fullmatch(model):
        raise ValueError("model must be a provider alias or model ID without spaces")
    if provider == "gemini" and not model.startswith(GEMINI_MODEL_PREFIX):
        raise ValueError(f"Gemini sessions run only Google's models (ids starting {GEMINI_MODEL_PREFIX}); {model} is not one")
    return model


def _validated_agent_settings(value: dict | None, *, notices: list[str] | None = None,
                              repair: bool = False) -> dict[str, dict[str, str]]:
    """Validate and normalize an agent-settings block for every role.

    `value` is the candidate settings dict (or None to start from the
    defaults); each role's provider, model and effort are checked and
    normalized, with Gemini's model/effort pair repaired or validated
    depending on `repair`. Human-readable notices about any repair are
    appended to `notices` when given. Return the normalized settings dict,
    or raise ValueError when the input is malformed or delivery/reviewer
    share the same provider.
    """
    candidate = default_agent_settings() if value is None else value
    if not isinstance(candidate, dict):
        raise ValueError("agent settings must be an object")
    result: dict[str, dict[str, str]] = {}
    for role in ROLE_SETTINGS:
        entry = candidate.get(role)
        if not isinstance(entry, dict):
            raise ValueError(f"settings for {role} are required")
        provider = str(entry.get("provider", "")).strip().lower()
        effort = normalize_provider_effort(provider, entry.get("effort", ""))
        if provider not in PROVIDERS:
            raise ValueError(f"unsupported provider for {role}; choose codex, claude or gemini")
        model = normalize_provider_model(provider, entry.get("model", ""))
        if effort not in PROVIDER_EFFORTS[provider]:
            choices = ", ".join(PROVIDER_EFFORTS[provider])
            raise ValueError(f"unsupported effort for {role} with {provider}; choose {choices}")
        if provider == "gemini":
            model, effort, note = gemini_pair(model, effort, repair=repair)
            if note and notices is not None:
                notices.append(f"{ROLE_NOTICE_NAMES.get(role, role)}: {note}")
        result[role] = {"provider": provider, "model": model, "effort": effort}
    if result["delivery"]["provider"] == result["reviewer"]["provider"]:
        raise ValueError("Delivery and Independent Reviewer must use different providers so independent review remains claimable")
    return result


def agent_settings(root: Path) -> dict[str, dict[str, str]]:
    """Return the validated agent settings persisted for the project at `root`.

    Reads the control state under `root` and validates it; if the stored
    block is malformed (e.g. from an older build), the defaults are given
    back instead so the dashboard stays usable. The result is a plain
    JSON-cloned dict, safe for the caller to mutate.
    """
    with locked_state(root) as state:
        try:
            validated = _validated_agent_settings(state.get("agent_settings"))
        except ValueError:
            # A prior build may have persisted a same-vendor or otherwise
            # malformed block. Keep the dashboard and settings dialog usable;
            # the next explicit POST can replace it with a valid configuration.
            validated = default_agent_settings()
        return json.loads(json.dumps(validated))


def update_agent_settings(root: Path, value: dict) -> dict[str, dict[str, str]]:
    """Validate `value` and persist it as the project's agent settings under `root`.

    Raises ValueError (via validation) when `value` is malformed. The
    result is a plain JSON-cloned copy of the stored, normalized settings.
    """
    validated = _validated_agent_settings(value)
    with locked_state(root) as state:
        state["agent_settings"] = validated
        return json.loads(json.dumps(validated))


def launch_settings(
    root: Path,
    kind: str,
    *,
    settings_override: dict[str, dict[str, str]],
) -> dict[str, str]:
    """Resolve a legacy launch only from settings supplied by its caller.

    ``root`` remains in the signature for compatibility with callers that
    identify the project being launched.  It is deliberately not used as a
    settings source: in Projects Layer mode that project's control document
    does not own provider/model/effort settings.
    """
    if settings_override is None:
        raise ValueError("legacy launch requires an explicit settings override or managed session")
    role = role_for_kind(kind)
    settings = _validated_agent_settings(settings_override)[role]
    return {"role": role, **settings, "provider_label": PROVIDERS[settings["provider"]]["label"]}


def session_launch_settings(root: Path, session_id: str, kind: str) -> dict[str, str]:
    """Return the immutable provider/model/effort captured at button click."""
    with locked_state(root) as state:
        _reconcile(state)
        session = state.get("sessions", {}).get(session_id)
        if not session or session.get("kind") != kind:
            raise ValueError("managed session does not match the requested agent role")
        provider = str(session.get("provider", ""))
        model = normalize_provider_model(provider, session.get("model", ""))
        effort = normalize_provider_effort(provider, session.get("effort", ""))
        if provider not in PROVIDERS or effort not in PROVIDER_EFFORTS[provider]:
            raise ValueError("managed session has invalid launch settings")
        if provider == "gemini":
            # A session captured before the pair rule existed (or by another build) may still hold
            # flash-low with effort medium; the CLI rejects that pair, so repair it at launch too.
            model, effort, note = gemini_pair(model, effort, repair=True)
            if note and session.get("setting_repaired") != note:
                session.update({"model": model, "effort": effort, "setting_repaired": note})
        return {
            "role": role_for_kind(kind),
            "provider": provider,
            "model": model,
            "effort": effort,
            "provider_label": PROVIDERS[provider]["label"],
        }


def control_dir(root: ProjectRoot) -> Path:
    """Return the path to the control storage directory for the project at `root`."""
    return project_context(root).storage_path("control")


def _state_path(root: Path) -> Path:
    """Return the path of the sessions.json state file for the project at `root`."""
    return control_dir(root) / "sessions.json"


def _initial_state() -> dict[str, Any]:
    """Build an empty control state for a project that has no sessions.json yet.

    Takes no parameters. The result is a dict with empty sessions, inbox and
    instruction_receipts sections.
    """
    # Provider/model/effort are manager-global in Projects Layer mode.  The
    # field remains readable when an older standalone harness explicitly saved
    # it, but new project control documents never create a second copy.
    return {"sessions": {}, "inbox": {}, "instruction_receipts": {}}


MAX_INSTRUCTION_RECEIPTS = 1000


def _prune_instruction_receipts(state: dict[str, Any]) -> None:
    """Bound JSON rewrite cost without deleting queued or in-flight receipts."""
    receipts = state.setdefault("instruction_receipts", {})
    overflow = len(receipts) - MAX_INSTRUCTION_RECEIPTS
    if overflow <= 0:
        return
    terminal = sorted(
        (
            receipt for receipt in receipts.values()
            if receipt.get("status") in {"delivered", "discarded", "withdrawn"}
        ),
        key=lambda receipt: (receipt.get("delivered_at") or receipt.get("discarded_at")
                             or receipt.get("queued_at") or "", receipt.get("id") or ""),
    )
    for receipt in terminal[:overflow]:
        receipts.pop(receipt["id"], None)


def initialize(root: ProjectRoot) -> dict[str, Any]:
    """Create the project control document without local settings copies."""
    with locked_state(root) as state:
        _reconcile(state)
        return json.loads(json.dumps(state))


@contextmanager
def locked_state(root: Path) -> Iterator[dict[str, Any]]:
    """Yield the project's control state for `root` under an exclusive file lock.

    Loads sessions.json (or builds the initial state if it is missing),
    holds an OS-level flock around the directory's `.lock` file for the
    duration of the `with` block so other processes cannot race the read,
    and after the caller's edits writes the state back atomically only if
    it actually changed. The yielded dict is mutated in place by the
    caller; there is no separate return value.
    """
    directory = control_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        path = _state_path(root)
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else _initial_state()
        before = json.dumps(state, sort_keys=True)
        try:
            yield state
            serialized = json.dumps(state, indent=2, sort_keys=True) + "\n"
            if json.dumps(state, sort_keys=True) == before and path.exists():
                return
            temp = path.with_suffix(".tmp")
            temp.write_text(serialized, encoding="utf-8")
            os.replace(temp, path)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _pid_is_alive(pid: int | None) -> bool:
    """Check whether process `pid` is still running.

    Return False when `pid` is falsy or the process is gone, True when a
    signal probe finds it alive or forbidden to signal (still alive, just
    not ours to kill).
    """
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


MANAGED_SESSION_ENV = "HARNESS_MANAGED_SESSION"
SESSION_SWEEP_GRACE_SECONDS = 0.5


def _processes_carrying(marker: str) -> list[int]:
    """PIDs whose environment holds exactly `marker`; the platform decides how to look."""
    from harness import platform_support
    return platform_support.process_identity().processes_with_environment_entry(marker)


def _sweep_session_descendants(session_id: str) -> list[int]:
    """Stop every process a managed session left behind; return their PIDs.

    Matching is by the inherited marker only, never by folder or program name,
    so the owner's own CLI sessions in the same project are never touched.
    A platform shell wrapping one of those CLIs exits once the CLI is
    stopped (see `processes_with_environment_entry` for what each platform
    can see).
    """
    marker = f"{MANAGED_SESSION_ENV}={session_id}"
    pids = _processes_carrying(marker)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    if pids:
        time.sleep(SESSION_SWEEP_GRACE_SECONDS)
        for pid in _processes_carrying(marker):
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
    return pids


# 2026-10-01: a supervisor blocked on a CLI stuck in kernel exit kept its
# session "stopping" for ever after Stop all. A stop or pause requested longer
# ago than this is recorded as done; the OS clears the stuck process itself.
STOP_RECONCILE_SECONDS = 30.0
STUCK_STOP_REASON = (
    "stopped from control panel; the agent's process did not finish exiting, "
    "and the operating system will clear it"
)
STUCK_PAUSE_REASON = (
    "terminal intentionally paused with its saved session pointer; the agent's process did not "
    "finish exiting, and the operating system will clear it"
)


def _stop_overdue(session: dict[str, Any]) -> bool:
    """Check whether `session`'s pending stop or pause has waited past STOP_RECONCILE_SECONDS.

    Return False when the session is not stopping/pausing, has no recorded
    request time, or the timestamp cannot be parsed; otherwise give back
    whether the elapsed wait has reached the threshold.
    """
    requested = session.get("pause_requested_at") or session.get("stop_requested_at")
    if session["status"] not in {"stopping", "pausing"} or not requested:
        return False
    try:
        waited = (datetime.now(timezone.utc) - datetime.fromisoformat(str(requested))).total_seconds()
    except ValueError:
        return False
    return waited >= STOP_RECONCILE_SECONDS


def _reconcile(state: dict[str, Any]) -> None:
    """Bring `state`'s sessions up to date and close out any stale attention/limit holds.

    Delegates to _reconcile_sessions to update statuses, then for every
    session that is no longer active but still carries a limit hold, clears
    the hold and ends it. Mutates `state` in place; the effect is the
    update, there is no return value.
    """
    from harness import attention      # not at module level: attention imports conversation, which imports this module
    try:
        _reconcile_sessions(state)
    finally:
        # A hold belongs to a live terminal: one that ended while held (in this pass or an earlier one) must reach relaunch and
        # recovery as an ordinary exit, so the hold ends with it.
        for session in state["sessions"].values():
            if session["status"] not in ACTIVE_STATUSES and (
                    session.get("limit_seen_at") or attention.is_limit_reason(session.get("attention_reason"))):
                session["attention_since"] = None
                session["attention_reason"] = None
                _end_limit_hold(session, session.get("ended_at"))


FORCE_KILL_WAIT_SECONDS = 1.0


def _force_kill(pid: int, expected_start_token: str) -> bool:
    """SIGKILL one overdue-to-stop process and say whether it is still there afterwards.

    Signals the single pid, never a group addressed by that number, and only when the process still has the
    start time recorded when the session attached: a number reused by another program after the agent exited
    is not the agent. With no recorded start time nothing is killed and the process is reported as still
    there, which is the honest answer. An already-gone process is the outcome the caller wanted.
    """
    if not expected_start_token:
        return _pid_is_alive(pid)
    from harness import platform_support
    try:
        current = platform_support.process_identity().start_token(pid)
    except OSError:
        return _pid_is_alive(pid)
    if current != expected_start_token:
        return False                      # the number now belongs to something else; the agent itself is gone
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    deadline = time.monotonic() + FORCE_KILL_WAIT_SECONDS
    while time.monotonic() < deadline:
        if not _pid_is_alive(pid):
            return False
        time.sleep(0.05)
    return _pid_is_alive(pid)


def _reconcile_sessions(state: dict[str, Any]) -> None:
    """Advance every active session in `state` to its true current status.

    For each session still in an active status, checks whether its process
    pid is alive, force-kills one stuck past its stop/pause deadline,
    sweeps leftover descendant processes, and marks the session stopped,
    paused or exited with a reason. A session with no pid yet that has
    missed its launch deadline is marked failed. Mutates `state` in place;
    there is no return value.
    """
    for session in state["sessions"].values():
        if session["status"] not in ACTIVE_STATUSES:
            continue
        if session["pid"]:
            alive = _pid_is_alive(session["pid"])
            if alive and _stop_overdue(session):
                # P13: the first SIGTERM was ignored. Force the process down before the card says it stopped;
                # only a process that survives even SIGKILL is reported as "did not finish exiting".
                alive = _force_kill(int(session["pid"]), str(session.get("pid_start_token") or ""))
            if alive and _stop_overdue(session):
                paused = bool(session.get("pause_requested_at"))
                session.update({
                    "status": "paused" if paused else "stopped", "ended_at": now(),
                    "reason": STUCK_PAUSE_REASON if paused else STUCK_STOP_REASON,
                    "exit_unconfirmed": True,
                })
                continue
            if alive:
                continue
            swept = _sweep_session_descendants(str(session["id"]))
            if swept:
                session["swept_descendants"] = swept
            if session.get("pause_requested_at"):
                session["status"] = "paused"
            else:
                session["status"] = "stopped" if session.get("stop_requested_at") else "exited"
            session["ended_at"] = now()
            session["reason"] = (
                "terminal intentionally paused with its saved session pointer"
                if session.get("pause_requested_at") else
                "stopped from control panel" if session.get("stop_requested_at") else
                _ended_without_launch_reason(session)
                or "terminal session ended outside the viewer"
            )
            continue
        if session.get("resume_offer") == "relaunch" and not session.get("resume_launch_requested_at") and not session.get("pid"):
            # Staged for a relaunch that has not started: its attachment clock begins at
            # the actual launch (mark_resume_launch_requested), never while it waits in
            # line behind a slow board start or another session's launch.
            continue
        deadline = datetime.fromisoformat(session["launch_deadline"])
        if datetime.now(timezone.utc) >= deadline:
            session["status"] = "failed"
            session["ended_at"] = now()
            reported = session.get("launch_failure")
            if isinstance(reported, dict) and reported.get("reason"):
                session["reason"] = str(reported["reason"])      # the runner said why it never attached
            else:
                session["reason"] = "terminal session did not attach within its launch window"
                role = _launch_role_label(session)
                session["launch_failure"] = {
                    "pid": None, "code": None, "step": "attaching", "diagnostic": "", "signal": "", "setup_problem": False,
                    "reason": (f"The {role} terminal did not attach within its launch window and said nothing. Press Start for the "
                               f"{role} in Mission Control; the new terminal continues the role's latest conversation."),
                    "at": now(), "recorded_by": "reconcile",
                }


LAUNCH_STEP_PLAIN = "starting up"
MAX_LAUNCH_DIAGNOSTIC = 300
_LONG_OPAQUE_RUN = re.compile(r"[A-Za-z0-9_\-.]{32,}")


def sanitize_launch_diagnostic(text: Any) -> str:
    """The runner's last words, made safe to keep and show: no control characters, no token-like strings, bounded.

    RF1: the labelled/shaped-credential removal is now the one shared `harness.redaction.redact`, also
    used by the board's status/event/transcript free text. A launch diagnostic additionally redacts any
    long opaque run regardless of character mix (not just letters-and-digits), since a CLI's own failure
    output can quote a token made of one repeated character or letters only."""
    cleaned = "".join(character if character.isprintable() else " " for character in str(text or ""))
    cleaned = redaction.redact(cleaned)
    cleaned = _LONG_OPAQUE_RUN.sub(redaction.MARKER, cleaned)
    cleaned = " ".join(cleaned.split())
    return cleaned[-MAX_LAUNCH_DIAGNOSTIC:]


def _launch_role_label(session: dict[str, Any]) -> str:
    """Return the human-facing role label for `session` (its own role, the kind's role, or "agent")."""
    return str(session.get("role") or KINDS.get(str(session.get("kind")), {}).get("role") or "agent")


def launch_failure_text(session: dict[str, Any], step: str, code: Any, diagnostic: str = "", signal_name: str = "") -> tuple[str, bool]:
    """The plain sentence for a terminal that stopped before its CLI started, and whether it is a setup problem."""
    role = _launch_role_label(session)
    step = " ".join(str(step or "").split()) or LAUNCH_STEP_PLAIN
    setup = "REFUSED" in diagnostic or code == 3
    if signal_name:
        sentence = f"The {role} terminal was closed by {signal_name} while it was {step}, before the CLI started."
    elif code in (126, 127) and step.startswith("starting the CLI"):
        sentence = f"The {role} terminal could not run the CLI program (exit code {code}): it is missing or not executable."
        setup = True
    else:
        sentence = f"The {role} terminal stopped while it was {step} (exit code {code}), before the CLI started."
    if diagnostic:
        sentence += f" The terminal said: {diagnostic}"
    if setup:
        if session.get("launch_choice"):
            sentence += (" This is a setup problem; pressing Start again will not fix it. Press the Delivery button in Mission Control"
                         " and correct the provider, model or effort for this launch; if the CLI itself is missing or signed out,"
                         " fix that in Settings.")
        else:
            sentence += " This is a setup problem; pressing Start again will not fix it. Check the role's provider, model and sign-in in Settings, then press Start."
    else:
        sentence += f" Press Start for the {role} in Mission Control; the new terminal continues the role's latest conversation."
    return sentence, setup


def _ended_without_launch_reason(session: dict[str, Any]) -> str:
    """A tracked attempt whose runner died before noting the CLI launch, with no report: say so honestly."""
    failure = session.get("launch_failure")
    if isinstance(failure, dict) and failure.get("pid") == session.get("pid") and failure.get("reason"):
        return str(failure["reason"])
    if not session.get("launch_tracked") or session.get("launch_exec_at") or session.get("superseded_by_session_id"):
        return ""
    role = _launch_role_label(session)
    reason = (
        f"The {role} terminal ended before the CLI started and the cause was not recorded "
        f"(it may have been killed or the computer shut down). Press Start for the {role} in Mission Control; "
        "the new terminal continues the role's latest conversation."
    )
    session["launch_failure"] = {
        "pid": session.get("pid"), "code": None, "step": "unknown", "diagnostic": "", "signal": "",
        "setup_problem": False, "reason": reason, "at": now(), "recorded_by": "reconcile",
    }
    return reason


def record_launch_failure(root: Path, session_id: str, pid: int, code: int, step: str,
                          diagnostic: str = "", signal_name: str = "") -> dict[str, Any]:
    """The runner reports that it is ending before it started the CLI.

    Accepted only from the pid recorded for the CURRENT attempt, and ignored when
    the owner stopped or paused the session or it was superseded: those are
    legitimate endings, not failures.
    """
    with locked_state(root) as state:
        session = state.get("sessions", {}).get(session_id)
        if not session:
            raise ValueError(f"unknown managed session: {session_id}")
        before_attach = session.get("pid") is None and session.get("status") == "launching"
        if session.get("pid") != pid and not before_attach:
            return {"recorded": False, "why": "a report from an earlier attempt"}
        if session.get("stop_requested_at") or session.get("pause_requested_at") or session.get("superseded_by_session_id"):
            return {"recorded": False, "why": "the session was stopped, paused or replaced"}
        diagnostic = sanitize_launch_diagnostic(diagnostic)
        reason, setup = launch_failure_text(session, step, code, diagnostic, signal_name)
        session["launch_failure"] = {
            "pid": session.get("pid"), "code": code, "step": step[:120], "diagnostic": diagnostic, "signal": signal_name[:12],
            "setup_problem": setup, "reason": reason, "at": now(), "recorded_by": "runner",
        }
        session["reason"] = reason
        return {"recorded": True, "reason": reason}


LAUNCH_CHOICE_ROLE_SENTENCE = "the Independent Reviewer and the CTO always use their Settings values"


def validated_launch_choice(settings: dict[str, dict[str, str]], role: str, choice: Any,
                            availability: "Callable[[str], dict[str, Any]] | None" = None) -> dict[str, str]:
    """The owner's per-launch provider/model/effort for one Delivery launch, validated the way Settings is.

    Task 2026-10-17_launch-model-choice §3.3. `settings` are the validated agent settings of the moment (the Reviewer's
    provider comes from them); `choice` is what the page sent. Refusals are the sentences Settings would use. Gemini's
    effort may ADJUST the model (the level is part of the name): the adjustment comes back as `note`, with launch
    wording (this dialog has no Test button). `availability` is `cli_capabilities.provider_availability` bound to the
    manager home; only Gemini can fail it.
    """
    if role != "delivery":
        raise ValueError(LAUNCH_CHOICE_ROLE_SENTENCE)
    if not isinstance(choice, dict):
        raise ValueError("the launch choice must be an object with provider, model and effort")
    provider = str(choice.get("provider", "")).strip().lower()
    if provider not in PROVIDERS:
        raise ValueError("unsupported provider for this launch; choose codex, claude or gemini")
    effort = normalize_provider_effort(provider, choice.get("effort", ""))
    model = normalize_provider_model(provider, choice.get("model", ""))
    if effort not in PROVIDER_EFFORTS[provider]:
        raise ValueError(f"unsupported effort for {provider}; choose " + ", ".join(PROVIDER_EFFORTS[provider]))
    note = ""
    if provider == "gemini":
        model, effort, note = gemini_pair(model, effort, repair=False)
        note = note.replace("press Test connection to confirm it exists", "to test it, open Settings")
    reviewer_provider = str((settings.get("reviewer") or {}).get("provider") or "")
    if provider == reviewer_provider:
        raise ValueError(
            f"{PROVIDERS[provider]['short']} is your Independent Reviewer's provider, so it cannot write the work it reviews; "
            "choose another provider for this launch or change the Reviewer in Settings"
        )
    if availability is not None:
        ready = availability(provider)
        if not ready.get("available", True):
            raise ValueError(str(ready.get("reason") or f"{PROVIDERS[provider]['label']} is not available on this machine"))
    return {"provider": provider, "model": model, "effort": effort, "note": note}


def validated_recovery_models(value: Any) -> dict[str, str]:
    """The saved "retry once with" model of each vendor; blank or missing means the vendor's default."""
    if value is None or value == "":
        value = {}
    if not isinstance(value, dict):
        raise ValueError("the repair-retry models must be an object with one entry per vendor")
    result: dict[str, str] = {}
    for provider in PROVIDERS:
        model = str(value.get(provider) or "").strip()
        result[provider] = normalize_provider_model(provider, model) if model else ""
    return result


def recovery_launch_choice(settings: dict[str, dict[str, str]], recovery_models: Any = None, role: str = "delivery") -> dict[str, str]:
    """The one retry's provider, model and effort, chosen silently from Settings (the owner is never asked at that moment).

    `role="delivery"` (the one fresh attempt after repeated failed reviews) or `"reviewer"` (the one fresh Reviewer when a review cannot be completed).
    Vendor: that role's vendor in Settings (so the Reviewer stays another vendor than Delivery). Model: the owner's saved field for that vendor, else the
    vendor's default (`STRONGEST_MODELS`). Effort: the role's own effort, raised to at least high."""
    provider = str(settings[role]["provider"])
    saved = validated_recovery_models(recovery_models).get(provider, "")
    model = saved or STRONGEST_MODELS[provider]
    effort = str(settings[role].get("effort") or RECOVERY_MIN_EFFORT)
    order = RECOVERY_EFFORT_ORDER
    if provider == "gemini" or effort not in order or order.index(effort) < order.index(RECOVERY_MIN_EFFORT):
        effort = RECOVERY_MIN_EFFORT
    if provider == "gemini":
        model, effort, _ = gemini_pair(model, effort, repair=False)    # the saved model and the raised effort must agree before launch
    return {"provider": provider, "model": model, "effort": effort}


def reviewer_retry_settings(settings: dict[str, dict[str, str]], reviewer_retry_models: Any = None) -> dict[str, dict[str, str]]:
    """Settings for the one fresh Reviewer of a review that could not be completed: the Reviewer's own vendor and the owner's saved model for it."""
    return {**settings, "reviewer": {**settings["reviewer"], **recovery_launch_choice(settings, reviewer_retry_models, role="reviewer")}}


def create(root: Path, kind: str, task: str = "", color: str = SETTINGS_COLOR,
           settings_override: dict[str, dict[str, str]] | None = None, continues: str = "",
           launch_choice: dict[str, Any] | None = None,
           availability: "Callable[[str], dict[str, Any]] | None" = None, fresh: bool = False,
           finished_predecessor: str = "") -> dict[str, Any]:
    """`fresh=True` (the one review-recovery attempt, 2026-10-25): a blank conversation. The newest ended session's CLI conversation and its undelivered
    messages are NOT inherited; the task is bound by the caller (`board.bind_replacement`) and the brief arrives through the board.
    `finished_predecessor` (2026-11-02, cost): the id of the ended session whose work the caller found entirely finished; the new
    terminal starts a fresh conversation instead of re-reading that old one on every reply, but only if it is exactly the session the
    inheritance would pick and that session has no undelivered message."""
    if kind not in KINDS:
        raise ValueError("unknown session kind")
    task = task.strip()
    color = str(color or SETTINGS_COLOR).strip().lower()   # no choice for this start: the role's Settings colour
    if task:
        raise ValueError("start an agent role only; give your direction later inside its CLI")
    if color != SETTINGS_COLOR and color not in SESSION_COLORS:
        raise ValueError("unknown terminal color; choose one of: " + ", ".join([SETTINGS_COLOR, *SESSION_COLORS]))
    role = role_for_kind(kind)
    if launch_choice is not None and role != "delivery":
        raise ValueError(LAUNCH_CHOICE_ROLE_SENTENCE)
    with locked_state(root) as state:
        _reconcile(state)
        try:
            all_settings = _validated_agent_settings(
                settings_override if settings_override is not None else state.get("agent_settings")
            )
        except ValueError:
            all_settings = default_agent_settings()
        selected = dict(all_settings[role])
        chosen = False
        choice_note = ""
        predecessor = state["sessions"].get(continues) if continues else None
        if launch_choice is not None:
            # The owner's explicit choice for THIS launch (2026-10-17): validated OUTSIDE the defaults fallback above,
            # so a refused choice is refused, never silently replaced by another configuration.
            picked = validated_launch_choice(all_settings, role, launch_choice, availability)
            choice_note = picked.pop("note")
            selected, chosen = picked, True
        elif predecessor and predecessor.get("launch_choice") and role == "delivery":
            # A self-heal replacement continues the owner's launch choice, not today's Settings (§3.5).
            picked = validated_launch_choice(all_settings, role, {
                "provider": predecessor.get("provider"), "model": predecessor.get("model"), "effort": predecessor.get("effort"),
            }, availability)
            picked.pop("note")
            selected, chosen = picked, True
        elif availability is not None and role == "delivery":
            # Settings' own value (the dialog's Cancel, the queue, self-heal) passes the same availability gate: a
            # Gemini default whose CLI update made its gates unproven must not launch because nothing asked (§3.2).
            ready = availability(selected["provider"])
            if not ready.get("available", True):
                raise ValueError(str(ready.get("reason") or f"{PROVIDERS[selected['provider']]['label']} is not available on this machine"))
        counterpart = {"delivery": "reviewer", "reviewer": "delivery"}.get(role)
        collision = next((
            entry for entry in state["sessions"].values()
            if counterpart
            and entry.get("status") in ACTIVE_STATUSES
            # A damaged or legacy record must never make every valid launch
            # fail. Unknown kinds have no safe counterpart role, so ignore
            # them for this collision check and let normal reconciliation or
            # later repair handle the bad historical record.
            and KIND_TO_ROLE.get(str(entry.get("kind", ""))) == counterpart
            and entry.get("provider") == selected["provider"]
        ), None)
        if collision:
            provider_label = PROVIDERS[selected["provider"]]["label"]
            raise ValueError(
                f"cannot start {ROLE_SETTINGS[role]['label']} with {provider_label} while an active "
                f"{ROLE_SETTINGS[counterpart]['label']} is already using {provider_label}; stop that session "
                "or choose a different provider so independent review remains available"
            )
        active_count = sum(
            entry["kind"] == kind and entry["status"] in ACTIVE_STATUSES
            for entry in state["sessions"].values()
        )
        capacity = MAX_ACTIVE_SESSIONS[kind]
        if active_count >= capacity:
            label = KINDS[kind]["label"]
            if kind == "claude_cto":
                raise ValueError("the CTO session is already active (limit 1)")
            raise ValueError(f"maximum {capacity} active {label} sessions reached; stop one before starting another")
        session_id = f"{kind}-{secrets.token_hex(5)}"
        session = {
            "id": session_id, "kind": kind, "task": task,
            "status": "launching", "pid": None, "created_at": now(),
            # The board-surface verifier is bound to this epoch.  Every
            # terminal-ending lifecycle transition advances it so a stale
            # environment credential can never become valid again on resume.
            "auth_epoch": 1,
            "attached_at": None, "ended_at": None, "stop_requested_at": None,
            "pause_requested_at": None,
            "resume_launch_requested_at": None,
            "reason": "waiting for the Terminal session to attach",
            "color": color,
            "color_chosen": color != SETTINGS_COLOR,   # the owner picked this colour for this start (black included)
            # a Settings-colour session carries no hex: the window and the page resolve it from Settings (terminal_color)
            "color_hex": SESSION_COLORS[color]["hex"] if color in SESSION_COLORS else "",
            "color_label": SESSION_COLORS[color]["label"] if color in SESSION_COLORS else SETTINGS_COLOR_LABEL,
            "last_output_at": None, "output_bytes": 0, "last_status_request_at": None,
            "attention_since": None, "attention_reason": None,
            **_cli_memory_fields(),
            "launch_deadline": (datetime.now(timezone.utc) + timedelta(seconds=LAUNCH_ATTACH_SECONDS)).isoformat(),
            **KINDS[kind],
            **session_identity(kind, selected["provider"]),
            "provider": selected["provider"],
            "model": selected["model"],
            "effort": selected["effort"],
            "provider_label": PROVIDERS[selected["provider"]]["label"],
            # The owner chose provider/model/effort for this launch (or a replacement continues such a choice): a
            # replacement must not revert to Settings, and the failure sentence points to the Delivery button.
            "launch_choice": chosen,
            "launch_choice_note": choice_note,
            # The runner's plan for the CLI conversation (continue / fresh and why), shown on the agent card.
            "cli_launch_reason": None,
        }
        if not fresh:
            _inherit_cli_memory(state, session, continues, finished_predecessor)
        state["sessions"][session_id] = session
        return dict(session)


FINISHED_WORK_REASON = "Started a new conversation: the previous Delivery agent's task is finished."


def _predecessor_candidate(state: dict[str, Any], kind: Any, own_id: Any, only: str = "") -> dict[str, Any] | None:
    """The newest ended session of this kind whose CLI conversation a new session would continue (None when there is none)."""
    live_ids = {
        str(item.get("cli_session_id"))
        for item in state.get("sessions", {}).values()
        if item.get("kind") == kind and item.get("status") in ACTIVE_STATUSES and item.get("cli_session_id")
    }
    candidates = [
        item for item in state.get("sessions", {}).values()
        if item.get("kind") == kind and item.get("id") != own_id
        and item.get("status") not in ACTIVE_STATUSES
        and item.get("cli_session_id") and str(item.get("cli_session_id")) not in live_ids
        and (not only or item.get("id") == only)
    ]
    return max(candidates, key=lambda item: str(item.get("ended_at") or item.get("created_at") or "")) if candidates else None


def inheritable_predecessor(root: Path, kind: str) -> str:
    """The id of the session a new session of this kind would continue, or "". Read-only; the caller judges whether its work is finished."""
    with locked_state(root) as state:
        _reconcile(state)
        found = _predecessor_candidate(state, kind, "")
        return str(found["id"]) if found else ""


def _has_undelivered(state: dict[str, Any], session_id: str) -> bool:
    """Check whether `session_id` still has inbox messages or queued/taken/posted instruction receipts pending.

    Return True when the session's inbox entry in `state` is non-empty or
    any instruction receipt for it is not yet in a terminal status;
    otherwise False.
    """
    if state.get("inbox", {}).get(session_id):
        return True
    return any(receipt.get("session_id") == session_id and receipt.get("status") in {"queued", "taken", "posted"}
               for receipt in state.get("instruction_receipts", {}).values())


def _inherit_cli_memory(state: dict[str, Any], session: dict[str, Any], only: str = "", finished_predecessor: str = "") -> None:
    """A new session of a role continues the last conversation of that role.

    Conversation memory used to follow the terminal session only, so stopping
    a Delivery agent and launching the role again started a blank agent while
    the previous afternoon's discussion sat readable in the old session's
    view (2026-09-23). The newest ENDED session of the same kind that carries
    a CLI session id hands it on, with its launch count, so the runner's plan
    resumes it. A session that is still active never hands its conversation
    to a second live terminal: two Delivery agents may run at once, and each
    must own its own CLI session.
    """
    predecessor = _predecessor_candidate(state, session.get("kind"), session.get("id"), only)
    if not predecessor:
        return
    if finished_predecessor and predecessor["id"] == finished_predecessor and not _has_undelivered(state, predecessor["id"]):
        session["cli_fresh_reason"] = FINISHED_WORK_REASON   # a fresh conversation: the old one is not re-read on every reply
        return
    session["cli_session_id"] = predecessor["cli_session_id"]
    session["cli_session_provider"] = predecessor.get("cli_session_provider")
    session["cli_session_store"] = predecessor.get("cli_session_store")
    session["cli_launches"] = max(int(predecessor.get("cli_launches") or 1), 1)
    session["continues_session"] = predecessor["id"]
    # Plumbing Stage 3: messages the predecessor's channel POSTED into its CLI
    # but never saw arrive go to the session that continues it, under the SAME
    # id. Its channel checks the conversation for that id before posting, so a
    # message the old CLI did consume is acknowledged, not sent twice; one it
    # did not is delivered exactly once (review r2 design check).
    # Every message the ended session had not DELIVERED - still queued, taken
    # but unsent, or posted but unseen - moves to the successor (review r2 audit:
    # a supervisor that ended with messages taken or in flight left them
    # "taken" for ever). `carried_from` makes the successor check the
    # conversation before sending, so nothing arrives twice.
    texts = {entry.get("id"): entry for entry in state.get("inbox", {}).pop(predecessor["id"], [])}
    carried: list[dict[str, Any]] = []
    for receipt in state.get("instruction_receipts", {}).values():
        if receipt.get("session_id") != predecessor["id"] or receipt.get("status") not in {"queued", "taken", "posted"}:
            continue
        original = texts.get(receipt.get("id"), {})
        text = receipt.get("text") or original.get("text")
        if not text:
            continue
        receipt.update({"session_id": session["id"], "status": "queued", "carried_from": predecessor["id"],
                        "taken_at": None})
        carried.append({"id": receipt["id"], "session_id": session["id"], "text": text,
                        "source": receipt.get("source") or original.get("source") or "controller",
                        "queued_at": receipt.get("queued_at") or original.get("queued_at") or now(),
                        "carried_from": predecessor["id"]})
    if carried:
        state.setdefault("inbox", {}).setdefault(session["id"], [])[:0] = carried


def _validated_session_capture(capture: dict[str, Any]) -> dict[str, str]:
    """A captured provider/model/effort, valid on its own (not against today's other roles)."""
    provider = str(capture.get("provider", "")).strip().lower()
    if provider not in PROVIDERS:
        raise ValueError("captured provider is not supported")
    effort = normalize_provider_effort(provider, capture.get("effort", ""))
    model = normalize_provider_model(provider, capture.get("model", ""))
    if effort not in PROVIDER_EFFORTS[provider]:
        raise ValueError("captured effort is not supported")
    if provider == "gemini":
        model, effort, _note = gemini_pair(model, effort, repair=False)
    return {"provider": provider, "model": model, "effort": effort}


def _paused_session_capture(root: Path, session_id: str, kind: str) -> dict[str, Any]:
    """The identity the project pause saved for this session, or {} for an older pause."""
    from harness import board
    try:
        agents = board.pause_state(root).get("agents") or {}
    except (OSError, ValueError):
        return {}
    for saved in agents.values():
        if isinstance(saved, dict) and saved.get("session_id") == session_id:
            capture = saved.get("session_capture")
            if isinstance(capture, dict) and capture.get("kind", kind) == kind:
                return dict(capture)
    return {}


def restore_missing_resume_session(
    root: Path, session_id: str, kind: str,
    settings_override: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Recreate one missing control transport named by a paused board owner.

    The board's saved session pointer remains the identity authority.  Reusing
    that exact ID lets the relaunched runner reattach to the existing agent
    rather than registering a second Delivery owner.
    """
    session_id = str(session_id or "").strip()
    if kind not in KINDS or not session_id.startswith(f"{kind}-"):
        raise ValueError("saved resume session identity does not match its role")
    capture = _paused_session_capture(root, session_id, kind)
    with locked_state(root) as state:
        _reconcile(state)
        existing = state.get("sessions", {}).get(session_id)
        if existing:
            if existing.get("kind") != kind:
                raise ValueError("saved resume session has a conflicting role")
            return dict(existing)
        role = role_for_kind(kind)
        try:
            selected = _validated_agent_settings(
                settings_override if settings_override is not None else state.get("agent_settings")
            )[role]
        except ValueError:
            selected = default_agent_settings()[role]
        memory = _cli_memory_fields()
        if capture:
            # The pause recorded what this session ran as; restore that, not
            # whatever the settings say today (P2d). An unusable capture
            # falls back to the settings, as an older pause always did.
            try:
                selected = _validated_session_capture(capture)
                if capture.get("cli_session_id"):
                    memory.update({
                        "cli_session_id": capture["cli_session_id"],
                        "cli_session_provider": capture.get("cli_session_provider") or selected["provider"],
                        "cli_launches": max(int(capture.get("cli_launches") or 0), 1),
                    })
                if capture.get("continues_session"):
                    memory["continues_session"] = str(capture["continues_session"])
                memory["launch_choice"] = bool(capture.get("launch_choice"))
            except (ValueError, TypeError):
                memory = _cli_memory_fields()
        active_count = sum(
            entry.get("kind") == kind and entry.get("status") in ACTIVE_STATUSES
            for entry in state.get("sessions", {}).values()
        )
        if active_count >= MAX_ACTIVE_SESSIONS[kind]:
            raise ValueError("cannot restore the saved terminal because its role is at capacity")
        created_at = now()
        session = {
            "id": session_id, "kind": kind, "task": "",
            "status": "launching", "pid": None, "created_at": created_at,
            "auth_epoch": 1,
            "attached_at": None, "ended_at": None, "stop_requested_at": None,
            "pause_requested_at": None, "resume_launch_requested_at": None,
            "reason": "missing saved terminal transport reconstructed for project resume",
            "color": SETTINGS_COLOR, "color_hex": "", "color_label": SETTINGS_COLOR_LABEL,
            "last_output_at": None, "output_bytes": 0, "last_status_request_at": None,
            "attention_since": None, "attention_reason": None,
            **memory,
            "launch_deadline": (
                datetime.now(timezone.utc) + timedelta(seconds=30)
            ).isoformat(),
            **KINDS[kind],
            **session_identity(kind, selected["provider"]),
            "provider": selected["provider"], "model": selected["model"],
            "effort": selected["effort"],
            "provider_label": PROVIDERS[selected["provider"]]["label"],
            "launch_choice": bool(memory.pop("launch_choice", False)),
            "launch_choice_note": "",
            "cli_launch_reason": None,
        }
        state.setdefault("sessions", {})[session_id] = session
        return dict(session)


def _cli_memory_fields() -> dict[str, Any]:
    """The CLI's own conversation identity, kept so a relaunch can resume it.

    `cli_session_id` is the vendor's session id (minted by the harness for
    Claude Code, discovered from the rollout for Codex). `cli_launches` counts
    how many times a CLI was started for this managed session; the first
    launch is fresh, every later one tries to resume. Both survive pause,
    resume and harness restarts because the session record does.
    """
    return {
        "cli_session_id": None, "cli_session_provider": None,
        # The program home the id was recorded under (cost center: usage is read from the home the session was launched with).
        "cli_session_store": None,
        "cli_launches": 0, "cli_last_launch_at": None, "cli_last_launch_resumed": False,
        "continues_session": None,
    }


def _read_state(root: Path) -> dict[str, Any]:
    """A read-only snapshot of the control document, without the write lock.

    Every write replaces the file atomically (`locked_state`: temp file then
    `os.replace`), so a reader always sees one whole version. A managed agent
    may read here but may not take the lock: the control directory is
    harness-owned storage it cannot write (F-1), and opening `.lock` for
    append is a write.
    """
    path = _state_path(root)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else _initial_state()


def live_session_ids(root: Path) -> set[str]:
    """Sessions whose terminal process is still running - read WITHOUT the lock.

    The board calls this while holding ITS lock (cold-state cleanup), so it
    must not take this module's lock: a lock-order inversion with a control
    writer that touches the board would deadlock. A stale "running" record
    whose process has gone is not live.
    """
    live: set[str] = set()
    for session_id, session in (_read_state(root).get("sessions") or {}).items():
        pid = session.get("pid")
        if session.get("status") in ACTIVE_STATUSES and pid and _pid_is_alive(pid):
            live.add(session_id)
    return live


BUSY_WINDOW_MINUTES = 90
BUSY_CPU_PERCENT = 1.0


def _child_cpu_busy(pid: Any) -> bool:
    """True when a command is running under the window's process and is using CPU (a test run, a build). Works for every
    provider, because it asks the machine, not the agent. Any failure means "not known busy"."""
    try:
        import subprocess
        rows = subprocess.run(["ps", "-axo", "pid=,ppid=,pcpu="], capture_output=True, text=True, timeout=5).stdout.splitlines()
        tree: dict[int, list[tuple[int, float]]] = {}
        for row in rows:
            parts = row.split()
            if len(parts) == 3:
                tree.setdefault(int(parts[1]), []).append((int(parts[0]), float(parts[2])))
        pending, total = [int(pid)], 0.0
        seen: set[int] = set()
        while pending:
            parent = pending.pop()
            for child, cpu in tree.get(parent, []):
                if child not in seen:
                    seen.add(child)
                    total += cpu
                    pending.append(child)
        return total >= BUSY_CPU_PERCENT
    except Exception:  # noqa: BLE001
        return False


def session_busy(root: Path, session_id: str, current: datetime | None = None, minutes: int = BUSY_WINDOW_MINUTES) -> bool:
    """True when the window is still running and is doing work: its own hook says "working" (Claude, Gemini), or a command under
    it is using CPU (any provider, for example Codex running the whole test suite), seen within `minutes` of its last sign of
    life. Read without the lock, like live_session_ids. A silent long run is work, not abandonment (owner, 2026-11-11)."""
    session = (_read_state(root).get("sessions") or {}).get(session_id) or {}
    pid = session.get("pid")
    if session.get("status") not in ACTIVE_STATUSES or not pid or not _pid_is_alive(pid):
        return False
    if session.get("turn_state") == "working":
        stamps = []
        for key in ("turn_state_at", "last_output_at"):
            try:
                stamps.append(datetime.fromisoformat(str(session.get(key))))
            except (TypeError, ValueError):
                pass
        current = current or datetime.now(timezone.utc)
        if stamps and current - max(stamps) < timedelta(minutes=minutes):
            return True
    return _child_cpu_busy(pid)


def cli_session(root: Path, session_id: str) -> dict[str, Any]:
    """Return the CLI session bookkeeping (cli_session_id, provider, launch counts) for `session_id` under `root`.

    Raises ValueError when `session_id` does not name a known managed
    session. The result is a plain dict summarizing the session's CLI
    continuity fields.
    """
    session = _read_state(root).get("sessions", {}).get(session_id)
    if not session:
        raise ValueError(f"unknown managed session: {session_id}")
    return {
        "session_id": session_id,
        "cli_session_id": session.get("cli_session_id"),
        "cli_session_provider": session.get("cli_session_provider"),
        "cli_launches": int(session.get("cli_launches") or 0),
        "cli_last_launch_at": session.get("cli_last_launch_at"),
        "cli_last_launch_resumed": bool(session.get("cli_last_launch_resumed")),
        "continues_session": session.get("continues_session"),
        "resumed_after_pause_at": session.get("resumed_after_pause_at"),
    }


def _launch_store(provider: str) -> str | None:
    """Return the default cost-center store name for `provider`, or None when it has none."""
    from harness import cost_center
    return cost_center.default_store(provider) or None


def record_cli_session(root: Path, session_id: str, cli_session_id: str, provider: str) -> dict[str, Any]:
    """Persist the CLI's own `cli_session_id` and `provider` against the managed `session_id` under `root`.

    Raises ValueError when `cli_session_id` is blank or `session_id` is
    unknown. The result is a small dict confirming what was recorded.
    """
    cli_session_id = str(cli_session_id or "").strip()
    if not cli_session_id:
        raise ValueError("a CLI session id is required")
    with locked_state(root) as state:
        session = state.get("sessions", {}).get(session_id)
        if not session:
            raise ValueError(f"unknown managed session: {session_id}")
        session["cli_session_id"] = cli_session_id
        session["cli_session_provider"] = str(provider or "")
        # Every caller runs inside the session's own launch environment, so these are the homes the CLI writes its files to.
        session["cli_session_store"] = _launch_store(session["cli_session_provider"])
        return {"session_id": session_id, "cli_session_id": cli_session_id, "provider": session["cli_session_provider"]}


def clear_cli_session(root: Path, session_id: str, reason: str = "") -> dict[str, Any]:
    """Forget a CLI session id that can no longer be resumed.

    A stale id is worse than none: the supervisor only discovers a new Codex
    rollout while the record has NO id, so a fallback that left the old id in
    place made every later relaunch start fresh forever (round-2 finding).
    """
    with locked_state(root) as state:
        session = state.get("sessions", {}).get(session_id)
        if not session:
            raise ValueError(f"unknown managed session: {session_id}")
        previous = session.get("cli_session_id")
        session["cli_session_id"] = None
        session["cli_session_provider"] = None
        session["cli_session_cleared_reason"] = str(reason or "")
        return {"session_id": session_id, "cleared": previous, "reason": session["cli_session_cleared_reason"]}


def note_cli_launch(root: Path, session_id: str, resumed: bool, reason: str = "") -> dict[str, Any]:
    """Record that `session_id` under `root` just launched its CLI, whether `resumed` or fresh.

    Bumps the launch counter, stamps the launch time, stores `resumed` and
    the plan's `reason` text, and clears any pending resumed-after-pause
    marker. Raises ValueError when `session_id` is unknown; the result
    (via the return below) reports the launch's updated bookkeeping.
    """
    with locked_state(root) as state:
        session = state.get("sessions", {}).get(session_id)
        if not session:
            raise ValueError(f"unknown managed session: {session_id}")
        session["cli_launches"] = int(session.get("cli_launches") or 0) + 1
        session["cli_last_launch_at"] = now()
        session["cli_last_launch_resumed"] = bool(resumed)
        # The plan's own words (continue / fresh and why), for the agent card. It is the PLAN, written before the CLI
        # has started; the card's liveness says whether the CLI runs (2026-10-17).
        session["cli_launch_reason"] = " ".join(str(reason or "").split())[:200] or None
        if session.get("cli_fresh_reason") and not resumed:
            session["cli_launch_reason"] = session["cli_fresh_reason"]   # the runner's "first launch" wording must not hide why it is fresh
        # The launch that follows a pause has now been planned with the pause
        # in its prompt; a later relaunch (a crash, say) is an ordinary one.
        # (Not cleared on attach: the runner attaches BEFORE it plans.)
        session["resumed_after_pause_at"] = None
        session["launch_noted_at"] = now()
        return {"session_id": session_id, "cli_launches": session["cli_launches"], "resumed": bool(resumed)}


def note_cli_exec(root: Path, session_id: str) -> dict[str, Any]:
    """The runner is about to replace itself with the CLI: from here a death is the CLI's, not the launch's."""
    with locked_state(root) as state:
        session = state.get("sessions", {}).get(session_id)
        if not session:
            raise ValueError(f"unknown managed session: {session_id}")
        session["launch_exec_at"] = now()
        return {"session_id": session_id, "launch_exec_at": session["launch_exec_at"]}


MAX_INSTRUCTION_RECORDS = 50


def instruction_record(file: str, text: bytes, carrier: str, launch_mode: str) -> dict[str, Any]:
    """What the harness delivered to an agent at one launch: the file, its size as delivered, its hash, how it rode and which kind of launch."""
    if carrier not in {"system_layer", "first_message"}:
        raise ValueError("the carrier is system_layer or first_message")
    return {"file": file, "bytes": len(text), "sha256": hashlib.sha256(text).hexdigest(), "carrier": carrier, "launch_mode": launch_mode}


def note_instruction(root: Path, session_id: str, record: dict[str, Any]) -> dict[str, Any]:
    """One entry per actual launch (the newest also stays as `instruction_delivery`), so the sum over a session is those entries."""
    with locked_state(root) as state:
        session = state.get("sessions", {}).get(session_id)
        if not session:
            raise ValueError(f"unknown managed session: {session_id}")
        entry = {"launch": int(session.get("cli_launches") or 0), "at": now(), **record}
        session["instruction_delivery"] = entry
        session["instruction_deliveries"] = (list(session.get("instruction_deliveries") or []) + [entry])[-MAX_INSTRUCTION_RECORDS:]
        return entry


def attach(root: Path, session_id: str, pid: int) -> dict[str, Any]:
    """Mark the launching session `session_id` under `root` as now running under terminal process `pid`.

    Reconciles state first, raises ValueError when `pid` is not positive,
    `session_id` is unknown, or the session was cancelled before attaching.
    Clears stale launch-failure bookkeeping (moving the previous one to
    history) and records the tty and pid start token. Return a copy of the
    updated session.
    """
    if pid <= 0:
        raise ValueError("pid must be positive")
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session:
            raise ValueError("unknown session")
        if session["status"] != "launching":
            raise ValueError("session was cancelled before it attached")
        try:
            terminal_tty = os.ttyname(0)
        except OSError:
            terminal_tty = ""
        earlier = session.get("launch_failure")
        if earlier:
            history = list(session.get("launch_failures") or [])
            history.append(earlier)
            session["launch_failures"] = history[-5:]
        try:
            from harness import platform_support
            pid_start_token = platform_support.process_identity().start_token(pid)
        except OSError:
            pid_start_token = ""
        session.update({
            "status": "running", "pid": pid, "pid_start_token": pid_start_token, "terminal_tty": terminal_tty, "attached_at": now(),
            "reason": "interactive CLI session is running",
            # A new attempt: the CLI is not launched yet, and no failure is current.
            "launch_tracked": True, "launch_noted_at": None, "launch_exec_at": None, "launch_failure": None,
            "cli_launch_reason": None,
        })
        return dict(session)


def enqueue_instruction(root: Path, session_id: str, text: str, source: str = "controller") -> dict[str, Any]:
    """Queue a visible control message for the terminal supervisor to type."""
    text = text.strip()
    if not text:
        raise ValueError("instruction text is required")
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session or session["status"] not in ACTIVE_STATUSES:
            raise ValueError("cannot route to an inactive managed session")
        if session.get("read_only") or session.get("superseded_by_session_id"):
            raise ValueError("cannot route to a superseded read-only managed session")
        entry = {
            "id": secrets.token_hex(6),
            "session_id": session_id,
            "text": text,
            "source": source[:80],
            "queued_at": now(),
        }
        # The receipt keeps the message, so a continuing session can be given
        # exactly this message under exactly this id.
        state.setdefault("inbox", {}).setdefault(session_id, []).append(entry)
        state.setdefault("instruction_receipts", {})[entry["id"]] = {
            "id": entry["id"],
            "session_id": session_id,
            "text": entry["text"],
            "source": entry["source"],
            "status": "queued",
            "queued_at": entry["queued_at"],
            "taken_at": None,
            "delivered_at": None,
        }
        _prune_instruction_receipts(state)
        return dict(entry)


def record_output(root: Path, session_id: str, byte_count: int) -> dict[str, Any]:
    """Record recent child output as activity evidence, never as a board poll."""
    if byte_count <= 0:
        raise ValueError("output byte count must be positive")
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session or session["status"] not in ACTIVE_STATUSES:
            raise ValueError("cannot record output for an inactive managed session")
        session["last_output_at"] = now()
        session["output_bytes"] = int(session.get("output_bytes", 0)) + byte_count
        return {"session_id": session_id, "last_output_at": session["last_output_at"], "output_bytes": session["output_bytes"]}


TURN_STATES = {"session_started", "working", "idle_at_prompt", "session_ended"}


def record_turn_state(root: Path, session_id: str, turn_state: str) -> dict[str, Any]:
    """The CLI's own lifecycle signal, delivered by its hooks (plumbing Stage 1).

    `idle_at_prompt` means the CLI reported the turn finished; `working` that a
    prompt was submitted. Unlike byte activity, this is never a guess.
    """
    if turn_state not in TURN_STATES:
        raise ValueError(f"unknown turn state: {turn_state}")
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session:
            raise ValueError("unknown managed session")
        session["turn_state"] = turn_state
        session["turn_state_at"] = now()
        return {"session_id": session_id, "turn_state": turn_state, "turn_state_at": session["turn_state_at"]}


def record_observed_model(root: Path, session_id: str, model: str) -> bool:
    """The model a Gemini turn actually used (its hook reports it); True when it is not a Google model.

    The owner can switch models inside the CLI's own window. A Gemini session on a third-party model is
    no longer vendor Google, so it must not take a review assignment (spec M-3, cross-vendor rule).
    """
    model = str(model or "").strip()
    with locked_state(root) as state:
        session = state["sessions"].get(session_id)
        if not session or session.get("provider") != "gemini" or not model:
            return False
        mismatch = not model.startswith(GEMINI_MODEL_PREFIX)
        changed = bool(session.get("model_mismatch")) != mismatch
        requested = str(session.get("model") or "")
        # Any Google model other than the one the app asked for (another thinking level, another family)
        # is recorded, not only a switch to a non-Google model.
        session["selection_differs"] = (
            f"asked for {requested}, the window reports {model[:120]}"
            if not mismatch and requested.startswith(GEMINI_MODEL_PREFIX) and model.startswith(GEMINI_MODEL_PREFIX) and model != requested
            else ""
        )
        session["observed_model"] = model[:120]
        session["model_mismatch"] = model[:120] if mismatch else ""
        return mismatch and changed


LIMIT_ROLE_LABELS = {"delivery": "Delivery agent", "reviewer": "Reviewer", "cto": "CTO"}
LIMIT_FIELDS = ("limit_seen_at", "limit_resets_at", "limit_kind", "limit_when_text", "limit_nudged_at", "limit_nudge_note")


def _end_limit_hold(session: dict[str, Any], cleared_at: str | None = None) -> None:
    """The usage-limit hold of a session ends: keep what was seen as history (`last_limit_*`), clear what holds the terminal."""
    if session.get("limit_seen_at"):
        session["last_limit_seen_at"] = session.get("limit_seen_at")
        session["last_limit_resets_at"] = session.get("limit_resets_at")
        session["limit_cleared_at"] = cleared_at or now()
    for field in LIMIT_FIELDS:
        session.pop(field, None)


def record_attention(root: Path, session_id: str, reason: str, limit: dict[str, Any] | None = None) -> dict[str, Any]:
    """The terminal stopped to wait for the owner; say so on the session record.

    Set once per wait: a redraw that repeats the same prompt keeps the original
    time, so the banner can say how long the owner has been needed.

    A usage-limit message also carries its `limit` incident (when it was seen, the instant it announced, announced or estimated):
    a new incident resets the nudge bookkeeping, a repeat of the same one changes nothing.
    """
    from harness import attention
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("an attention reason is required")
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session or session["status"] not in ACTIVE_STATUSES:
            raise ValueError("cannot record attention for an inactive managed session")
        if not session.get("attention_since"):
            session["attention_since"] = now()
        was_sign_in = attention.needs_sign_in(session)
        session["attention_reason"] = reason[:200]
        if attention.needs_sign_in(session):
            if not was_sign_in or not session.get("sign_in_since"):
                # 2026-11-21: when THIS sign-in reading began (attention_since stays from an earlier reason)
                session["sign_in_since"] = now()
                session.pop("sign_in_checked_at", None)
        else:
            session.pop("sign_in_since", None)
            session.pop("sign_in_checked_at", None)
        if limit:
            if session.get("limit_seen_at") != limit.get("seen_at"):
                for field in ("limit_nudged_at", "limit_nudge_note", "limit_cleared_at"):
                    session.pop(field, None)
            session["limit_seen_at"] = limit.get("seen_at")
            session["limit_resets_at"] = limit.get("resets_at")
            session["limit_kind"] = limit.get("kind")
            session["limit_when_text"] = str(limit.get("when_text") or "")[:80]
        elif not attention.is_limit_reason(reason) and session.get("limit_seen_at"):
            _end_limit_hold(session)    # another prompt replaced the limit line on screen
        return {"session_id": session_id, "attention_since": session["attention_since"], "attention_reason": session["attention_reason"]}


def clear_attention(root: Path, session_id: str) -> dict[str, Any]:
    """The owner answered, or the terminal moved on: nothing is waiting any more."""
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session:
            raise ValueError("unknown managed session")
        session["attention_since"] = None
        session["attention_reason"] = None
        session.pop("sign_in_since", None)
        session.pop("sign_in_checked_at", None)
        if (session.get("claude_auth_action") or {}).get("source") == "screen":
            session.pop("claude_auth_action", None)    # the screen reading that made it is gone (Codex review r2-1)
        _end_limit_hold(session)
        return {"session_id": session_id, "attention_since": None, "attention_reason": None}


def clear_sign_in_after_board_call(root: Path, session_id: str, started_at: str) -> bool:
    """A board command this session STARTED after its screen was read as signed out has just succeeded: it is signed in.

    2026-11-21 (Lease): the CTO and Delivery were marked signed out by a quoted "Not logged in" while both kept running board
    commands; the board stopped routing to them and the owner was told to sign in. The agent's model answered and ran a command
    after the reading began, so live board activity outranks the screen. A command already running when the reading began
    proves nothing (`sign_in_since`, not `attention_since`, which an earlier reason may have set). Only a sign-in reading is
    cleared, with the Claude sign-in card the SCREEN made (source "screen"); a card from a real token check stays. One
    lock-free read first, so a normal command takes no lock; the lock re-checks everything. Return: True when cleared."""
    from harness import attention

    def disproved(session: dict[str, Any] | None) -> bool:
        if session and not attention.needs_sign_in(session) and (session.get("claude_auth_action") or {}).get("source") == "screen":
            return bool(started_at)       # a screen card left behind after its reading cleared (Codex review r2-1)
        since = str((session or {}).get("sign_in_since") or (session or {}).get("attention_since") or "")
        return bool(session) and attention.needs_sign_in(session) and bool(started_at) and bool(since) and since <= started_at

    if not disproved(_read_state(root).get("sessions", {}).get(session_id)):
        return False
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not disproved(session):
            return False
        if attention.needs_sign_in(session):      # an orphaned card alone leaves any other waiting reason as it is
            session["attention_since"] = None
            session["attention_reason"] = None
            session.pop("sign_in_since", None)
            session.pop("sign_in_checked_at", None)
        if (session.get("claude_auth_action") or {}).get("source") == "screen":
            session.pop("claude_auth_action", None)
        session["sign_in_disproved_at"] = now()
        return True


def record_sign_in_check(root: Path, session_id: str) -> bool:
    """The supervisor is about to type its one check-in line into a terminal read as signed out: claim it once per reading.
    Return: True when this reading had not been checked yet (the caller may type), False otherwise."""
    from harness import attention
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session or session.get("status") not in ACTIVE_STATUSES or not attention.needs_sign_in(session) \
                or session.get("sign_in_checked_at"):
            return False
        session["sign_in_checked_at"] = now()
        return True


def limit_state(root: Path, session_id: str) -> dict[str, Any]:
    """What the supervisor needs to decide a nudge: the session's role, status and its usage-limit fields."""
    session = _read_state(root).get("sessions", {}).get(session_id)
    if not session:
        raise ValueError(f"unknown managed session: {session_id}")
    return {"role": KIND_TO_ROLE.get(str(session.get("kind", "")), ""), "status": session.get("status"),
            "attention_reason": session.get("attention_reason"),
            **{field: session.get(field) for field in LIMIT_FIELDS}}


def record_limit_nudge(root: Path, session_id: str, *, sent: bool, note: str = "") -> dict[str, Any]:
    """The supervisor's one nudge into a held terminal: `limit_nudged_at` is set only when the write was confirmed."""
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session or session["status"] not in ACTIVE_STATUSES or not session.get("limit_seen_at"):
            raise ValueError("no usage-limit hold on this session")
        if sent:
            session["limit_nudged_at"] = now()
            session.pop("limit_nudge_note", None)
        else:
            session["limit_nudge_note"] = str(note or "not sent")[:120]
        return {"session_id": session_id, "limit_nudged_at": session.get("limit_nudged_at"), "limit_nudge_note": session.get("limit_nudge_note")}


def waiting_sessions(root: Path) -> list[dict[str, Any]]:
    """Active sessions whose terminal is waiting for the owner, oldest wait first."""
    from harness import attention
    waiting = [
        item for item in snapshot(root).get("sessions", [])
        # A terminal waiting out a usage limit does not need the owner (it continues by itself): it is not an alarm.
        if item.get("status") in ACTIVE_STATUSES and item.get("attention_since") and not attention.is_limit_reason(item.get("attention_reason"))
    ]
    return sorted(waiting, key=lambda item: str(item.get("attention_since")))


def limit_notices(root: Path) -> list[dict[str, Any]]:
    """Plain one-line notices for live terminals that show their provider's usage-limit message, oldest first."""
    held = [item for item in snapshot(root).get("sessions", []) if item.get("limit_notice")]
    return [{"id": str(item.get("id", "")), "label": str(item.get("label", "")), "role": str(item.get("role", "")), "notice": item["limit_notice"]}
            for item in sorted(held, key=lambda item: str(item.get("attention_since")))]


def request_status_update(root: Path, session_id: str) -> dict[str, Any] | None:
    """Route one concise update request for an active output-producing session."""
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session or session["status"] not in ACTIVE_STATUSES:
            return None
        previous = session.get("last_status_request_at")
        if previous:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(previous)).total_seconds()
            if age < 60:
                return None
        entry = {
            "id": secrets.token_hex(6),
            "session_id": session_id,
            "text": "Post a short board status update now. Your terminal output shows active work, but the board heartbeat is overdue. This is an internal reminder; owner action is not required.",
            "source": "liveness",
            "queued_at": now(),
        }
        state.setdefault("inbox", {}).setdefault(session_id, []).append(entry)
        state.setdefault("instruction_receipts", {})[entry["id"]] = {
            "id": entry["id"],
            "session_id": session_id,
            "text": entry["text"],
            "source": entry["source"],
            "status": "queued",
            "queued_at": entry["queued_at"],
            "taken_at": None,
            "delivered_at": None,
        }
        _prune_instruction_receipts(state)
        session["last_status_request_at"] = now()
        return dict(entry)


def take_instructions(root: Path, session_id: str) -> list[dict[str, Any]]:
    """Atomically deliver all pending control messages to one terminal."""
    with locked_state(root) as state:
        _reconcile(state)
        session = state.get("sessions", {}).get(session_id, {})
        if session.get("read_only") or session.get("superseded_by_session_id"):
            discarded = state.setdefault("inbox", {}).pop(session_id, [])
            for entry in discarded:
                receipt = state.setdefault("instruction_receipts", {}).get(entry.get("id"), {})
                receipt.update({"status": "discarded", "discarded_at": now()})
            return []
        entries = state.setdefault("inbox", {}).pop(session_id, [])
        taken_at = now()
        for entry in entries:
            receipt = state.setdefault("instruction_receipts", {}).get(entry.get("id"), {})
            receipt.update({"status": "taken", "taken_at": taken_at})
        return json.loads(json.dumps(entries))


def return_instructions(root: Path, session_id: str, entries: list[dict[str, Any]]) -> int:
    """Put taken-but-untyped messages back at the head of a terminal's queue.

    Backlog #8, review round 1: a terminal that needs sign-in must not hold
    messages the board can no longer withdraw. When its supervisor sees the
    sign-in prompt it returns what it had taken but not typed, so a review
    moved to another reviewer takes its old assignment back cleanly.
    Entries that are no longer "taken" (withdrawn, delivered) are dropped.
    """
    returned: list[dict[str, Any]] = []
    with locked_state(root) as state:
        receipts = state.setdefault("instruction_receipts", {})
        for entry in entries:
            receipt = receipts.get(entry.get("id"), {})
            if receipt.get("status") != "taken":
                continue
            receipt.update({"status": "queued", "taken_at": None})
            returned.append(dict(entry))
        if returned:
            inbox = state.setdefault("inbox", {})
            inbox[session_id] = returned + list(inbox.get(session_id, []))
    return len(returned)


def withdraw_instruction(root: Path, instruction_id: str) -> dict[str, Any]:
    """Remove a queued instruction before the supervisor takes it.

    2026-09-25 defect #10: a reviewer wake stayed queued after its review was
    cancelled, so the reviewer woke to "no open QA request". Returns the
    receipt; ``status`` is ``withdrawn`` when the message never reached the
    terminal, otherwise the caller must tell the terminal itself.
    """
    with locked_state(root) as state:
        receipt = state.setdefault("instruction_receipts", {}).get(instruction_id)
        if not receipt:
            raise ValueError("unknown instruction receipt")
        if receipt.get("status") == "queued":
            session_id = str(receipt.get("session_id") or "")
            inbox = state.setdefault("inbox", {})
            inbox[session_id] = [entry for entry in inbox.get(session_id, []) if entry.get("id") != instruction_id]
            if not inbox[session_id]:
                inbox.pop(session_id, None)
            receipt.update({"status": "withdrawn", "withdrawn_at": now()})
        return dict(receipt)


def discard_instruction(root: Path, session_id: str, instruction_id: str, reason: str) -> dict[str, Any]:
    """A message the supervisor holds (taken, or returned to its queue) turned out to be obsolete: it is never typed.

    `withdraw_instruction` can only take back what is still queued; this closes a message that was already taken.
    """
    with locked_state(root) as state:
        receipt = state.setdefault("instruction_receipts", {}).get(instruction_id)
        if not receipt:
            raise ValueError("unknown instruction receipt")
        if receipt.get("status") in {"queued", "taken"}:
            # Only what has not been typed yet: a posted or delivered message is already in the CLI and cannot be recalled here.
            receipt.update({"status": "discarded", "discarded_at": now(), "reason": str(reason)[:160]})
        inbox = state.setdefault("inbox", {})
        if session_id in inbox:
            inbox[session_id] = [entry for entry in inbox[session_id] if entry.get("id") != instruction_id]
            if not inbox[session_id]:
                inbox.pop(session_id, None)
        return dict(receipt)


REVIEW_WAKE_SOURCES = ("review-assignment", "review-delivery-succeeded")


def invalidate_review_wakes(root: Path, session_id: str, request_id: str, reason: str) -> int:
    """Close every review wake about `request_id` that this terminal has not typed yet (queued or taken).

    A review wake announces one request to one reviewer. When that reviewer's reservation expires or the request is routed again,
    every wake about it that is still waiting - the assignment and the "Delivery succeeded" message alike - is obsolete, however
    long its terminal waits (a usage limit, a sign-in) before it would type them.
    """
    closed = 0
    with locked_state(root) as state:
        inbox = state.setdefault("inbox", {})
        for receipt in state.setdefault("instruction_receipts", {}).values():
            if (receipt.get("session_id") == session_id and receipt.get("source") in REVIEW_WAKE_SOURCES
                    and receipt.get("status") in {"queued", "taken"} and request_id and request_id in str(receipt.get("text") or "")):
                receipt.update({"status": "discarded", "discarded_at": now(), "reason": str(reason)[:160]})
                closed += 1
        if closed and session_id in inbox:
            alive = {receipt.get("id") for receipt in state["instruction_receipts"].values() if receipt.get("status") == "queued"}
            inbox[session_id] = [entry for entry in inbox[session_id] if entry.get("id") in alive]
            if not inbox[session_id]:
                inbox.pop(session_id, None)
    return closed


def reclaim_stranded(root: Path, session_id: str) -> int:
    """A relaunched terminal takes back what its previous run left in flight.

    Stage 3 review r3b (2026-10-03): a pause force-stops a terminal after its
    bounded wait, and a killed supervisor never runs its own clean-up - the
    owner's direction, the Go ahead and the pause notice stayed "taken" for
    ever. A terminal starts with nothing in hand, so anything of THIS session
    still "taken" or "posted" belongs to a run that ended. It goes back to the
    head of the queue under the same id, marked `carried_from`, so it is
    checked against the conversation before it is sent (it may have arrived).
    """
    with locked_state(root) as state:
        receipts = state.setdefault("instruction_receipts", {})
        inbox = state.setdefault("inbox", {}).setdefault(session_id, [])
        waiting = {entry.get("id") for entry in inbox}
        reclaimed = []
        for receipt in sorted(receipts.values(), key=lambda value: value.get("queued_at") or ""):
            if receipt.get("session_id") != session_id or receipt.get("status") not in {"taken", "posted"}:
                continue
            if receipt.get("id") in waiting or not receipt.get("text"):
                continue
            receipt.update({"status": "queued", "taken_at": None, "carried_from": session_id})
            reclaimed.append({"id": receipt["id"], "session_id": session_id, "text": receipt["text"],
                              "source": receipt.get("source") or "controller",
                              "queued_at": receipt.get("queued_at") or now(), "carried_from": session_id})
        inbox[:0] = reclaimed
        return len(reclaimed)


def mark_posted(root: Path, session_id: str, instruction_id: str, entry: dict[str, Any] | None = None) -> dict[str, Any]:
    """Plumbing Stage 3: the message is in the CLI's own queue, its arrival not yet seen.

    Never typed or posted again by this session; acknowledged when its
    receipt appears; carried to a continuing session if this one ends first.
    """
    with locked_state(root) as state:
        receipt = state.setdefault("instruction_receipts", {}).get(instruction_id)
        if not receipt:
            raise ValueError("unknown instruction receipt")
        if receipt.get("session_id") != session_id:
            raise ValueError("instruction receipt belongs to another managed session")
        if receipt.get("status") == "taken":
            # The message itself is kept with it, so a continuing session can be
            # given exactly this message under exactly this id.
            receipt.update({"status": "posted", "posted_at": now(),
                            "text": str((entry or {}).get("text") or receipt.get("text") or ""),
                            "source": str((entry or {}).get("source") or receipt.get("source") or "controller")})
        return dict(receipt)


def acknowledge_instruction(root: Path, session_id: str, instruction_id: str) -> dict[str, Any]:
    """Record that the supervisor submitted one queued message to the child PTY."""
    with locked_state(root) as state:
        receipt = state.setdefault("instruction_receipts", {}).get(instruction_id)
        if not receipt:
            raise ValueError("unknown instruction receipt")
        if receipt.get("session_id") != session_id:
            raise ValueError("instruction receipt belongs to another managed session")
        if receipt.get("status") == "delivered":
            return dict(receipt)
        if receipt.get("status") == "discarded":
            # The message was discarded (its request was cancelled) while the supervisor was already typing it: it is in the CLI and
            # cannot be recalled. The discard stays on record, the late-acknowledgment time is added, and the supervisor carries on; the
            # cancellation that made it obsolete is still queued for the terminal.
            receipt.setdefault("acknowledged_after_discard_at", now())   # a late acknowledgment: it says nothing about how the message travelled
            return dict(receipt)
        if receipt.get("status") not in {"taken", "posted"}:
            raise ValueError("instruction must be taken by its supervisor before delivery is acknowledged")
        receipt.update({"status": "delivered", "delivered_at": now()})
        _prune_instruction_receipts(state)
        return dict(receipt)


def find_instruction_receipt(root: Path, source: str, marker: str) -> dict[str, Any] | None:
    """The live receipt of an instruction queued with this source whose text carries the marker, if any.

    Used by the board to make a dispatch idempotent across a crash (owner
    defaults, 2026-10-15): a withdrawn or discarded receipt does not count.
    """
    with locked_state(root) as state:
        for receipt in state.setdefault("instruction_receipts", {}).values():
            if (
                receipt.get("source") == source and marker in str(receipt.get("text") or "")
                and receipt.get("status") not in {"withdrawn", "discarded", "failed"}
            ):
                return json.loads(json.dumps(receipt))
    return None


def instruction_receipt(root: Path, instruction_id: str) -> dict[str, Any]:
    """Return the durable transport state for one event-driven instruction."""
    with locked_state(root) as state:
        receipt = state.setdefault("instruction_receipts", {}).get(instruction_id)
        if not receipt:
            raise ValueError("unknown instruction receipt")
        return json.loads(json.dumps(receipt))


def supersede(
    root: Path,
    source_session_id: str,
    replacement_session_id: str,
    replacement_agent_id: str,
    task: str,
) -> dict[str, Any]:
    """Make a predecessor terminal read-only and stop it after durable recovery.

    The board performs the authoritative task transfer first. This operation
    then closes the obsolete transport so late terminal input cannot compete
    with the replacement owner.
    """
    if not source_session_id or not replacement_session_id or source_session_id == replacement_session_id:
        raise ValueError("distinct source and replacement sessions are required")
    with locked_state(root) as state:
        _reconcile(state)
        source = state.get("sessions", {}).get(source_session_id)
        replacement = state.get("sessions", {}).get(replacement_session_id)
        if not source:
            raise ValueError("unknown source session")
        if not replacement or replacement.get("status") not in ACTIVE_STATUSES:
            raise ValueError("replacement session is not active")
        changed_at = now()
        source.update({
            "read_only": True,
            "superseded_by_session_id": replacement_session_id,
            "superseded_by_agent_id": replacement_agent_id,
            "superseded_task": task,
            "superseded_at": changed_at,
            "stop_requested_at": changed_at,
            "reason": f"superseded by {replacement_agent_id}; read-only terminal is stopping",
        })
        state.setdefault("inbox", {}).pop(source_session_id, None)
        if source.get("pid") and _pid_is_alive(source["pid"]):
            os.kill(source["pid"], signal.SIGTERM)
            source["status"] = "stopping"
        else:
            source.update({"status": "stopped", "ended_at": changed_at})
        return dict(source)


def fail_launch(root: Path, session_id: str, reason: str) -> dict[str, Any]:
    """Mark `session_id` under `root` as failed to launch, recording `reason` (truncated to a max length).

    Only a session still in "launching" status is changed; a session that
    already attached or moved on is left untouched. Raises ValueError when
    `session_id` is unknown. Return a copy of the session afterward.
    """
    with locked_state(root) as state:
        session = state["sessions"].get(session_id)
        if not session:
            raise ValueError("unknown session")
        if session["status"] == "launching":
            # Keep the actionable diagnostic, including sandbox setup commands.
            limit = int(os.environ.get("HARNESS_LAUNCH_ERROR_MAX_CHARS", "4096"))
            session.update({"status": "failed", "ended_at": now(), "reason": reason[:limit]})
        return dict(session)


def stop(root: Path, session_id: str) -> dict[str, Any]:
    """Request that the active session `session_id` under `root` stop.

    Raises ValueError when `session_id` is unknown. A session that is not
    currently active is given back unchanged. Otherwise bumps the auth
    epoch, stamps the stop request, and either signals the live pid
    (SIGTERM, moving the session to "stopping") or, if there is no live
    pid, marks it stopped immediately. Return a copy of the session.
    """
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session:
            raise ValueError("unknown session")
        if session["status"] not in ACTIVE_STATUSES:
            return dict(session)
        session["auth_epoch"] = int(session.get("auth_epoch", 1)) + 1
        session["stop_requested_at"] = now()
        session["reason"] = "stop requested from control panel"
        if session["pid"] and _pid_is_alive(session["pid"]):
            try:
                os.kill(session["pid"], signal.SIGTERM)
            except ProcessLookupError:
                # P20: it exited between the check and the signal, the same race pause() handles below.
                session.update({"status": "stopped", "ended_at": now(), "reason": "terminal exited while the stop signal was sent"})
            else:
                session["status"] = "stopping"
        else:
            session.update({"status": "stopped", "ended_at": now(), "reason": "stopped before terminal session attached"})
        return dict(session)


def pause(root: Path, session_id: str) -> dict[str, Any]:
    """Stop one live terminal while durably distinguishing intentional pause."""
    with locked_state(root) as state:
        _reconcile(state)
        session = state["sessions"].get(session_id)
        if not session:
            raise ValueError("unknown session")
        if session.get("status") == "paused":
            return dict(session)
        if session.get("status") not in ACTIVE_STATUSES:
            return dict(session)
        session["auth_epoch"] = int(session.get("auth_epoch", 1)) + 1
        requested_at = now()
        session["pause_requested_at"] = requested_at
        session["reason"] = "project pause requested; preserving saved session pointer"
        if session.get("pid") and _pid_is_alive(session["pid"]):
            try:
                os.kill(session["pid"], signal.SIGTERM)
            except ProcessLookupError:
                session.update({
                    "status": "paused", "ended_at": requested_at,
                    "reason": "terminal exited while the project pause signal was sent",
                })
            else:
                session["status"] = "pausing"
        else:
            session.update({
                "status": "paused", "ended_at": requested_at,
                "reason": "terminal intentionally paused before attachment",
            })
        return dict(session)


def pause_sessions(
    root: Path, session_ids: list[str], *, timeout: float = 3.0,
) -> list[dict[str, Any]]:
    """Pause sessions together, bounding termination and marking every target."""
    unique = list(dict.fromkeys(str(value) for value in session_ids if str(value)))
    for session_id in unique:
        pause(root, session_id)
    deadline = time.monotonic() + max(0.0, float(timeout))
    while time.monotonic() < deadline:
        with locked_state(root) as state:
            _reconcile(state)
            if all(
                state["sessions"].get(session_id, {}).get("status") == "paused"
                for session_id in unique
            ):
                return [dict(state["sessions"][session_id]) for session_id in unique]
        time.sleep(0.02)
    with locked_state(root) as state:
        _reconcile(state)
        for session_id in unique:
            session = state["sessions"].get(session_id)
            if not session or session.get("status") == "paused":
                continue
            pid = session.get("pid")
            if pid and _pid_is_alive(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            session.update({
                "status": "paused", "ended_at": now(),
                "reason": "terminal force-stopped after the bounded pause timeout",
            })
        return [dict(state["sessions"][session_id]) for session_id in unique]


PAUSE_NOTICE_SOURCE = "project-pause"
RESUME_COMPLETE_SOURCE = "project-resumed"


def _withdraw_pause_notices(state: dict[str, Any], session_id: str) -> None:
    """A resumed terminal is never told the project is pausing.

    Stage 3 review r4 audit: the pause notice is often still in flight when the
    pause stops the terminal, and the relaunch takes back what its previous run
    held - so the resumed agent was told "Project pause requested ... the
    terminal will stop" after the owner had resumed. Undelivered pause notices
    end with the pause.
    """
    inbox = state.setdefault("inbox", {})
    withdrawn = set()
    for receipt in state.setdefault("instruction_receipts", {}).values():
        if (receipt.get("session_id") == session_id and receipt.get("source") == PAUSE_NOTICE_SOURCE
                and receipt.get("status") in {"queued", "taken", "posted"}):
            receipt.update({"status": "withdrawn", "withdrawn_at": now(), "reason": "the project was resumed"})
            withdrawn.add(receipt.get("id"))
    if withdrawn and session_id in inbox:
        inbox[session_id] = [entry for entry in inbox[session_id] if entry.get("id") not in withdrawn]
        if not inbox[session_id]:
            inbox.pop(session_id, None)


def prepare_resume_sessions(root: Path, session_ids: list[str]) -> list[dict[str, Any]]:
    """Re-adopt surviving PIDs and stage each dead terminal for one relaunch."""
    unique = list(dict.fromkeys(str(value) for value in session_ids if str(value)))
    prepared: list[dict[str, Any]] = []
    with locked_state(root) as state:
        _reconcile(state)
        # A replacement reviewer continues the conversation of the one it
        # replaced; relaunching both would put two terminals on one
        # conversation (P2e).
        sessions_now = state.get("sessions", {})
        successors = {
            str(entry.get("continues_session"))
            for entry in sessions_now.values()
            if entry.get("continues_session") and entry.get("id") in unique
            and entry.get("status") != "failed"
            and entry.get("id") != entry.get("continues_session")
            and (sessions_now.get(str(entry.get("continues_session"))) or {}).get("kind") == entry.get("kind")
            and (sessions_now.get(str(entry.get("continues_session"))) or {}).get("provider") == entry.get("provider")
        }
        for session_id in unique:
            session = state.get("sessions", {}).get(session_id)
            if not session:
                prepared.append({"id": session_id, "action": "missing"})
                continue
            if session_id in successors:
                prepared.append({**dict(session), "action": "superseded_by_continuation"})
                continue
            _withdraw_pause_notices(state, session_id)
            pid = session.get("pid")
            if pid and _pid_is_alive(pid):
                session.pop("resume_offer", None)
                session.update({
                    "status": "running", "ended_at": None,
                    "pause_requested_at": None, "resume_launch_requested_at": None,
                    "reason": "surviving terminal re-adopted during project resume",
                })
                prepared.append({**dict(session), "action": "re_adopted"})
                continue
            if (
                session.get("status") == "launching"
                and session.get("resume_launch_requested_at")
            ):
                prepared.append({**dict(session), "action": "awaiting_attachment"})
                continue
            was_paused = bool(session.get("pause_requested_at")) or session.get("status") == "paused"
            session.update({
                "status": "launching", "pid": None, "ended_at": None,
                "auth_epoch": int(session.get("auth_epoch", 1)) + 1,
                "pause_requested_at": None, "stop_requested_at": None,
                "resume_launch_requested_at": None,
                # Remembered until the CLI is back: the relaunch tells the
                # agent the owner paused and resumed, and to continue its task.
                "resumed_after_pause_at": now() if was_paused else session.get("resumed_after_pause_at"),
                # The offer is the owner-consent boundary: only sessions the
                # resume selected for relaunch may be launched by the owner's
                # button; a retired terminal is never offered.
                "resume_offer": "relaunch",
                # Roles are launched one after another, and a Claude role's sign-in check can take minutes: every staged role
                # waits that long for its turn; the usual 30 seconds start when its own launch is claimed.
                "launch_deadline": (
                    datetime.now(timezone.utc) + timedelta(seconds=claude_launch_budget_seconds())
                ).isoformat(),
                "reason": "terminal ready to relaunch from its saved next action",
            })
            prepared.append({**dict(session), "action": "relaunch"})
    return prepared


def restage_resume_launch(root: Path, session_id: str) -> dict[str, Any]:
    """A relaunch the resume attempted did not open a Terminal: offer it again.

    The board's relaunch button is the fallback for exactly this session, so
    the request claim is released and the offer restored, with a fresh
    attachment deadline.
    """
    with locked_state(root) as state:
        session = state["sessions"].get(session_id)
        if not session:
            raise ValueError("unknown session")
        if session.get("status") != "launching" or session.get("pid"):
            return dict(session)
        session.update({
            "resume_launch_requested_at": None, "resume_offer": "relaunch",
            "launch_deadline": (datetime.now(timezone.utc) + timedelta(seconds=LAUNCH_ATTACH_SECONDS)).isoformat(),
            "reason": "relaunch attempted by the resume did not open a Terminal; ready to relaunch from the board",
        })
        return dict(session)


def mark_resume_launch_requested(root: Path, session_id: str) -> dict[str, Any]:
    """Claim one staged relaunch before opening Terminal, preventing duplicates."""
    with locked_state(root) as state:
        staged = state.get("sessions", {}).get(session_id)
        if (staged and staged.get("status") == "launching" and not staged.get("pid")
                and staged.get("resume_offer") == "relaunch" and not staged.get("resume_launch_requested_at")):
            # The attachment clock starts at the actual launch, not at staging.
            staged["launch_deadline"] = (
                datetime.now(timezone.utc) + timedelta(seconds=RESUME_ATTACH_SECONDS)).isoformat()
        _reconcile(state)
        session = state.get("sessions", {}).get(session_id)
        if not session or session.get("status") != "launching":
            raise ValueError("resume terminal is not staged for launch")
        if session.get("resume_launch_requested_at"):
            return dict(session)
        if session.get("resume_offer") != "relaunch":
            raise ValueError("this terminal was not offered for relaunch")
        session["resume_launch_requested_at"] = now()
        session["launch_deadline"] = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()
        session["reason"] = "resume terminal launch requested; waiting for attachment"
        session["cli_launch_reason"] = None
        return dict(session)


def queued_instructions(root: Path) -> dict[str, Any]:
    """Read-only copy of undelivered controller messages, for the self-restart (backlog #7)."""
    with locked_state(root) as state:
        _reconcile(state)
        return json.loads(json.dumps({
            "inbox": state.get("inbox") or {},
            "receipts": state.get("instruction_receipts") or {},
        }))


def snapshot(root: Path) -> dict[str, Any]:
    """Reconcile and return the full dashboard view of the project's sessions under `root`.

    Reconciles state, then builds the result: every session (newest
    first), per-kind active counts, the configured limits, any limit
    notice for a session currently under attention, and the project's
    agent settings. Return that combined dict.
    """
    with locked_state(root) as state:
        _reconcile(state)
        sessions = sorted(state["sessions"].values(), key=lambda value: value["created_at"], reverse=True)
        active_counts = {
            kind: sum(item["kind"] == kind and item["status"] in ACTIVE_STATUSES for item in sessions)
            for kind in KINDS
        }
        result = {
            "sessions": json.loads(json.dumps(sessions)),
            "active_counts": active_counts,
            "limits": dict(MAX_ACTIVE_SESSIONS),
        }
    from harness import attention
    for item in result["sessions"]:
        if item.get("status") in ACTIVE_STATUSES and attention.is_limit_reason(item.get("attention_reason")):
            # One wording, in Python: the dashboard shows this line as is (what is observed, the time, the way out).
            item["limit_notice"] = attention.limit_sentence(LIMIT_ROLE_LABELS.get(KIND_TO_ROLE.get(str(item.get("kind", "")), ""), "agent"), item)
    result["agent_settings"] = agent_settings(root)
    return result


def main(argv: list[str] | None = None) -> int:
    """Run this module's command-line interface, parsing `argv` (or sys.argv when None).

    Builds subcommands for attach, resolve, plan-cli-launch,
    record-cli-session, note-cli-launch, note-cli-exec, note-instruction,
    launch-failed and conversation, dispatches to the matching function,
    and prints its JSON result. The result is the process exit code (0 on
    success); some subcommands may raise on invalid input.
    """
    parser = argparse.ArgumentParser(description="Harness local CLI-session lifecycle registry")
    add_context_arguments(parser)
    subparsers = parser.add_subparsers(dest="command", required=True)
    attach_parser = subparsers.add_parser("attach")
    attach_parser.add_argument("--id", required=True)
    attach_parser.add_argument("--pid", required=True, type=int)
    resolve_parser = subparsers.add_parser("resolve")
    resolve_parser.add_argument("--kind", required=True)
    resolve_parser.add_argument("--session-id", required=True)
    plan_parser = subparsers.add_parser("plan-cli-launch")
    plan_parser.add_argument("--session-id", required=True)
    plan_parser.add_argument("--provider", required=True)
    record_parser = subparsers.add_parser("record-cli-session")
    record_parser.add_argument("--session-id", required=True)
    record_parser.add_argument("--cli-session-id", required=True)
    record_parser.add_argument("--provider", required=True)
    launch_parser = subparsers.add_parser("note-cli-launch")
    launch_parser.add_argument("--session-id", required=True)
    launch_parser.add_argument("--resumed", action="store_true")
    launch_parser.add_argument("--reason", default="", help="the launch plan's reason, shown on the agent card")
    exec_marker_parser = subparsers.add_parser("note-cli-exec")
    exec_marker_parser.add_argument("--session-id", required=True)
    instruction_parser = subparsers.add_parser("note-instruction", help="record what rules text was delivered at this launch (the text arrives on standard input)")
    instruction_parser.add_argument("--session-id", required=True)
    instruction_parser.add_argument("--file", required=True)
    instruction_parser.add_argument("--carrier", required=True)
    instruction_parser.add_argument("--launch-mode", default="fresh")
    failed_parser = subparsers.add_parser("launch-failed")
    failed_parser.add_argument("--session-id", required=True)
    failed_parser.add_argument("--pid", required=True, type=int)
    failed_parser.add_argument("--code", required=True, type=int)
    failed_parser.add_argument("--step", default="")
    failed_parser.add_argument("--signal", default="")
    failed_parser.add_argument("--diagnostic", default="")
    conversation_parser = subparsers.add_parser(
        "conversation", help="print the readable conversation of one managed terminal (any agent may read another's)",
    )
    conversation_parser.add_argument("--session-id", required=True)
    conversation_parser.add_argument("--raw", action="store_true", help="the raw terminal record instead")
    args = parser.parse_args(argv)
    if args.command == "attach":
        result = attach(context_from_args(args), args.id, args.pid)
        print(json.dumps(result, sort_keys=True))
        return 0
    if args.command == "resolve":
        root = context_from_args(args)
        value = session_launch_settings(root, args.session_id, args.kind)
        print(json.dumps(value, sort_keys=True))
        return 0
    if args.command == "plan-cli-launch":
        from harness import conversation
        print(json.dumps(conversation.plan_cli_launch(context_from_args(args), args.session_id, args.provider), sort_keys=True))
        return 0
    if args.command == "record-cli-session":
        print(json.dumps(record_cli_session(context_from_args(args), args.session_id, args.cli_session_id, args.provider), sort_keys=True))
        return 0
    if args.command == "note-cli-launch":
        print(json.dumps(note_cli_launch(context_from_args(args), args.session_id, args.resumed, args.reason), sort_keys=True))
        return 0
    if args.command == "note-cli-exec":
        print(json.dumps(note_cli_exec(context_from_args(args), args.session_id), sort_keys=True))
        return 0
    if args.command == "note-instruction":
        record = instruction_record(args.file, sys.stdin.buffer.read(), args.carrier, args.launch_mode)
        print(json.dumps(note_instruction(context_from_args(args), args.session_id, record), sort_keys=True))
        return 0
    if args.command == "launch-failed":
        # The shell is waiting for this report while it closes: never let a stalled lock or disk hold it.
        signal.alarm(8)
        print(json.dumps(record_launch_failure(
            context_from_args(args), args.session_id, args.pid, args.code, args.step, args.diagnostic, args.signal),
            sort_keys=True))
        return 0
    if args.command == "conversation":
        from harness import conversation
        text = conversation.conversation_view(context_from_args(args), args.session_id, raw=args.raw)
        if text is None:
            print(f"no conversation is recorded for managed session {args.session_id}", file=sys.stderr)
            return 1
        sys.stdout.write(text)
        return 0
    raise AssertionError("unreachable")


if __name__ == "__main__":
    raise SystemExit(main())
