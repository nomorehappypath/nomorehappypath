# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Run harness-owned Git commands without inherited Git routing state.

Git gives variables such as ``GIT_DIR`` and ``GIT_WORK_TREE`` precedence over
the caller's working directory.  Harness repository identity and evidence must
therefore cross one explicit boundary that removes every ``GIT_*`` variable,
resolves the Git executable once, and retains the selected ``cwd``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import os
from pathlib import Path
import shutil
import signal
import subprocess
from typing import Any

from harness import child_process


SAFE_CONFIG_ARGUMENTS = [
    "-c", "core.hooksPath=/dev/null",
    "-c", "commit.gpgSign=false",
    "-c", "tag.gpgSign=false",
    "-c", "core.fsmonitor=false",
    "-c", "credential.helper=",
    "-c", "core.pager=cat",
    "-c", "pager.branch=false",
    "-c", "interactive.diffFilter=",
    "-c", "diff.external=",
    "-c", "merge.tool=",
    "-c", "mergetool.prompt=false",
    "-c", "core.sshCommand=/usr/bin/ssh",
    "-c", "http.proxy=",
    "-c", "protocol.ext.allow=never",
]


# A Git command that never returns holds the board's write lock for ever, so every harness-owned one is bounded.
GIT_TIMEOUT_SECONDS = 300
# After a stopped command, how long its output is still collected before the pipes are dropped.
GIT_DRAIN_SECONDS = 5


class GitTimeout(ValueError):
    """A Git command did not finish within its time limit and was stopped; it gave no answer, good or bad."""


def stopped_message(arguments: Sequence[str], seconds: float) -> str:
    """The plain sentence for a Git command (its arguments after ``git``) stopped at its time limit."""
    words = [str(item) for item in arguments]
    while len(words) > 1 and words[0] == "-c":
        words = words[2:]
    named = " ".join(words[:2]) or "command"
    return f"git {named} did not finish within {seconds:g} seconds and was stopped; try the same step again"


def _started_by(pid: int) -> list[int]:
    """Every process started, directly or further down, by pid; empty when the process list cannot be read."""
    from harness import platform_support  # local: keeps this module importable by everything below the platform layer
    try:
        table = platform_support.process_identity().process_table()
    except OSError:
        return []
    found = [pid]
    for parent in found:
        found.extend(child for child, row in table.items() if row.get("ppid") == parent and child not in found)
    return found[1:]


def _kill_tree(process: subprocess.Popen) -> None:
    """Stop a command started in its own process group, and whatever it started that left that group."""
    # Listed first, while the links to the parent still exist. On Linux the confined Git runs in a session of its
    # own under bubblewrap and outlives it (--die-with-parent did not end it on Ubuntu 24.04).
    started = _started_by(process.pid)
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        pass
    process.kill()
    for pid in started:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def bounded(
    argv: Sequence[str], *, timeout: float, input: Any = None,
    capture_output: bool = False, check: bool = False, **kwargs: Any,
) -> subprocess.CompletedProcess:
    """``subprocess.run`` that always ends: at the limit the command and everything it started are killed.

    ``subprocess.run`` stops only the direct child, and a helper still holding an output pipe keeps the caller
    waiting. Raises subprocess.TimeoutExpired at the limit.
    """
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    if capture_output:
        kwargs["stdout"] = kwargs["stderr"] = subprocess.PIPE
    with subprocess.Popen(list(argv), start_new_session=True, **kwargs) as process:
        try:
            stdout, stderr = process.communicate(input, timeout=timeout)
        except BaseException:
            _kill_tree(process)
            try:
                process.communicate(timeout=GIT_DRAIN_SECONDS)
            except (subprocess.TimeoutExpired, OSError, ValueError):
                pass
            raise
        code = process.poll()
    if check and code:
        raise subprocess.CalledProcessError(code, process.args, output=stdout, stderr=stderr)
    return subprocess.CompletedProcess(process.args, code, stdout, stderr)


def sanitized_environment(environment: Mapping[str, str] | None = None) -> dict[str, str]:
    """Copy an environment with Git routing and config sources pinned safe."""
    return child_process.environment(environment, git=True, python=True, shell=True)


def run(command: Sequence[str], *, cwd: str | os.PathLike[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """Run one Git command against an explicit working directory.

    The command deliberately retains the familiar ``["git", ...]`` shape at
    call sites, while this boundary replaces the executable with its resolved
    absolute path and strips all inherited Git routing/configuration variables.
    """
    if not command or Path(command[0]).name != "git":
        raise ValueError("git_process.run accepts only a git command")
    base_environment = kwargs.pop("env", None)
    environment = sanitized_environment(base_environment)
    executable = shutil.which("git", path=environment.get("PATH"))
    if not executable:
        raise FileNotFoundError("git executable was not found")
    resolved = str(Path(executable).resolve())
    # A caller that sets its own limit keeps receiving subprocess.TimeoutExpired; every other call gets the
    # standard limit and GitTimeout, so an unanswered command is never read as "no repository" or "differs".
    standard = kwargs.get("timeout") is None
    if standard:
        kwargs["timeout"] = GIT_TIMEOUT_SECONDS
    try:
        return bounded(
            [resolved, *SAFE_CONFIG_ARGUMENTS, *command[1:]],
            cwd=Path(cwd), env=environment, **kwargs,
        )
    except subprocess.TimeoutExpired as error:
        if standard:
            raise GitTimeout(stopped_message(command[1:], GIT_TIMEOUT_SECONDS)) from error
        raise
