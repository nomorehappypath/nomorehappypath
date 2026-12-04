# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Thin authenticated client used by board.py in a managed Projects session."""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import stat
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from harness.board_surface import (
    ENDPOINT_ENV, LONG_BOARD_OPERATIONS, LONG_COMMAND_CLIENT_SECONDS, MAX_ARTIFACT_BYTES, PROTOCOL_ENV, PROTOCOL_VERSION, TOKEN_ENV,
)


ENVIRONMENT_NAMES = (TOKEN_ENV, ENDPOINT_ENV, PROTOCOL_ENV)
POLL_TRANSPORT_ATTEMPTS = 3
POLL_RETRY_DELAYS = (0.2, 0.5)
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


class WorkerTransportError(OSError):
    """The authenticated worker could not be reached before the deadline."""


def environment_state(environment: dict[str, str] | None = None) -> str:
    """Classify the authenticated board environment variables.

    Checks the token, endpoint, and protocol names against the given
    environment mapping (or os.environ when environment is None).
    Return "active" if all are present, "invalid" if only some are
    present, and "legacy" if none are present.
    """
    source = os.environ if environment is None else environment
    present = [bool(source.get(name)) for name in ENVIRONMENT_NAMES]
    if all(present):
        return "active"
    if any(present):
        return "invalid"
    return "legacy"


def _strip_context_arguments(arguments: list[str]) -> list[str]:
    """Drop any leading --root/--data-root/--workspace-root option from arguments.

    Walks arguments from the start, skipping each matched option and its
    value (or its inline "name=value" form), and stops at the first
    argument that is not one of those options. Return the remaining
    arguments starting at that point.
    """
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        matched = next((name for name in ("--root", "--data-root", "--workspace-root") if argument == name), None)
        if matched:
            if index + 1 >= len(arguments):
                raise ValueError(f"{matched} requires a value")
            index += 2
            continue
        if any(argument.startswith(name + "=") for name in ("--root", "--data-root", "--workspace-root")):
            index += 1
            continue
        break
    return arguments[index:]


def _nonce(token: str) -> int:
    """Produce a strictly increasing nonce value for the given token.

    Uses a lock-protected file under the temp directory, named by a hash
    of the token, to persist the last value issued for that token across
    calls and processes. Return the new value, which is the greater of
    the previous stored value plus one and the current nanosecond clock,
    so repeated calls never produce the same output.
    """
    label = hashlib.sha256(token.encode("utf-8")).hexdigest()
    directory = Path(tempfile.gettempdir()) / "harness-board-nonces"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / label
    with path.open("a+", encoding="utf-8") as handle:
        os.chmod(path, 0o600)
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        try:
            previous = int(handle.read().strip() or 0)
        except ValueError:
            previous = 0
        value = max(previous + 1, time.time_ns())
        handle.seek(0)
        handle.truncate()
        handle.write(str(value))
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return value


def _option_value(arguments: list[str], name: str) -> str | None:
    """Find the single value supplied for the option name in arguments.

    Scans arguments for an exact match of name (taking the following
    entry as its value) or a "name=value" entry, collecting every match
    found. Raises ValueError if name is supplied more than once, or if
    an exact match has no following value. Return the one matched
    value, or None if name does not appear at all.
    """
    found: list[str] = []
    for index, argument in enumerate(arguments):
        if argument == name:
            if index + 1 >= len(arguments):
                raise ValueError(f"{name} requires a value")
            found.append(arguments[index + 1])
        elif argument.startswith(name + "="):
            found.append(argument[len(name) + 1:])
    if len(found) > 1:
        raise ValueError(f"{name} may be supplied only once")
    return found[0] if found else None


def _replace_option(arguments: list[str], name: str, value: str) -> list[str]:
    """Replace the first occurrence of option name in arguments with value.

    Walks arguments, substituting the first exact match of name (and its
    following value) or the first "name=value" entry with the pair
    (name, value); any later occurrence of name is dropped entirely
    instead of being kept. Raises ValueError if an exact match has no
    following value. Return the rebuilt argument list, appending (name,
    value) at the end if name was not found at all.
    """
    result: list[str] = []
    index = 0
    replaced = False
    while index < len(arguments):
        argument = arguments[index]
        if argument == name:
            if index + 1 >= len(arguments):
                raise ValueError(f"{name} requires a value")
            if not replaced:
                result.extend((name, value))
                replaced = True
            index += 2
            continue
        if argument.startswith(name + "="):
            if not replaced:
                result.extend((name, value))
                replaced = True
            index += 1
            continue
        result.append(argument)
        index += 1
    if not replaced:
        result.extend((name, value))
    return result


class ArtifactError(ValueError):
    """A problem with a file the agent asked to upload, on the agent's own computer. Its text is the reason, printed as it is."""


TRUSTED_REFERENCE_PREFIX = "trusted://"


def _read_artifact(path_value: str, field: str) -> dict[str, Any]:
    """Read one regular single-link file entirely inside the agent process."""
    try:
        return _read_artifact_checked(path_value, field)
    except ArtifactError:
        raise
    except OSError as error:
        raise ArtifactError(f"artifact could not be read: {error.strerror or 'file error'}") from error


def _read_artifact_checked(path_value: str, field: str) -> dict[str, Any]:
    """Validate and read the artifact file at path_value, refusing anything that is not a plain,
    single-link, size-bounded regular file, and label any refusal with field.

    Opens the file with O_NOFOLLOW to refuse a symlink race, re-checks identity after opening, and
    reads its bytes. Return: a dict describing the artifact's field, path and content.
    """
    path = Path(path_value)
    try:
        before = os.lstat(path)
    except OSError as error:
        if "\n" in path_value or path_value.count("|") >= 3:
            raise ArtifactError("this argument must be the PATH of a file, but it holds the file's text. Write the table to a file and pass that file's path") from error
        raise ArtifactError(f"artifact file is unavailable: {path_value}") from error
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ArtifactError("artifact must be a regular single-link file")
    if before.st_size < 0 or before.st_size > MAX_ARTIFACT_BYTES:
        raise ArtifactError(f"artifact exceeds the {MAX_ARTIFACT_BYTES}-byte limit")
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise ArtifactError("artifact file could not be opened safely") from error
    try:
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
            or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)
            or opened.st_size != before.st_size
            or opened.st_mtime_ns != before.st_mtime_ns
            or opened.st_ctime_ns != before.st_ctime_ns
        ):
            raise ArtifactError("artifact changed while it was being opened")
        chunks: list[bytes] = []
        remaining = MAX_ARTIFACT_BYTES + 1
        while remaining:
            chunk = os.read(descriptor, min(64 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        payload = b"".join(chunks)
        # Read it AGAIN from the same descriptor and compare the bytes.
        #
        # The fstat comparisons below cannot carry this alone. A same-size
        # rewrite is only detectable through the timestamps, and Linux stamps
        # inode times from a coarse kernel clock: measured on the target host, a
        # same-size rewrite left BOTH mtime and ctime unchanged in 173 of 200
        # attempts. macOS timestamps are fine enough to catch it, which is why
        # this guard looked sound for as long as there was only one platform.
        #
        # A modification during the first read makes `payload` a mix of old and
        # new; the second read returns the settled content and differs. A
        # modification between the reads differs too. Neither depends on a clock.
        os.lseek(descriptor, 0, os.SEEK_SET)
        verify: list[bytes] = []
        remaining = MAX_ARTIFACT_BYTES + 1
        while remaining:
            chunk = os.read(descriptor, min(64 * 1024, remaining))
            if not chunk:
                break
            verify.append(chunk)
            remaining -= len(chunk)
        if b"".join(verify) != payload:
            raise ArtifactError("artifact changed while it was being read")
        # DECLARED LIMIT, so nobody mistakes this guard for more than it is:
        # a same-LENGTH rewrite in place, completing inside the filesystem's
        # timestamp granularity, is NOT detectable here. dev, ino and size are
        # unchanged by a truncate-and-rewrite, and on Linux both mtime and ctime
        # come from a coarse kernel clock - measured on the target host, they
        # stayed identical in 173 of 200 same-size rewrites. macOS timestamps
        # are fine enough to catch it, which is why this looked sound while
        # there was only one platform. There is no evidence left to check.
        #
        # What IS detected on both platforms: replacement (ino), truncation and
        # any length change (size), extra links, a non-regular file, and a
        # modification landing between the two reads above.
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if len(payload) != before.st_size or len(payload) > MAX_ARTIFACT_BYTES:
        raise ArtifactError("artifact changed while it was being read")
    if (
        not stat.S_ISREG(after.st_mode) or after.st_nlink != 1
        or (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
        != (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns, opened.st_ctime_ns)
    ):
        raise ArtifactError("artifact changed while it was being read")
    try:
        payload.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ArtifactError("artifact must be valid UTF-8") from error
    digest = hashlib.sha256(payload).hexdigest()
    return {
        "content": base64.b64encode(payload).decode("ascii"),
        "length": len(payload),
        "sha256": digest,
        "media_type": "text/markdown" if "ledger" in field else "text/plain",
    }


def _prepare_artifacts(operation: str, arguments: list[str]) -> tuple[list[str], dict[str, Any]]:
    """Swap a local file path argument for an uploaded artifact, for operation.

    Looks up operation in UPLOAD_ARGUMENTS to find which option carries a
    file path and whether it is required; if operation has no such
    specification, arguments pass through unchanged. When the option's
    value is a trusted:// board reference rather than a real local path,
    raises ArtifactError. Otherwise reads the file at that path and
    replaces its value with an "upload:<field>" placeholder. Return the
    rewritten arguments together with a dict mapping the field name to
    the read artifact (empty when nothing was uploaded).
    """
    specification = UPLOAD_ARGUMENTS.get(operation)
    if not specification:
        return arguments, {}
    option, field, required = specification
    try:
        path = _option_value(arguments, option)
    except ValueError as error:
        raise ArtifactError(str(error)) from error
    if path is None:
        if required:
            raise ArtifactError(f"{option} is required")
        return arguments, {}
    if path.startswith(TRUSTED_REFERENCE_PREFIX):
        raise ArtifactError(
            f"{option} {path[:60]} is how the board names a file in its own private folder, not a path on this computer. "
            + ("Omit --evidence to use the certified evidence of your execute-challenge, or pass " if option == "--evidence" else "Pass ")
            + "the real path of a file you wrote.")
    artifact = _read_artifact(path, field)
    return _replace_option(arguments, option, f"upload:{field}"), {field: artifact}


def _error_message(error: HTTPError) -> str:
    """Extract a human-readable message from a failed board HTTPError.

    Attempts to parse error's response body as JSON and pull out its
    "error" string field. Return that string when it is found; give the
    generic fallback "authenticated board command failed" otherwise,
    including when the body cannot be read or is not valid JSON.
    """
    try:
        value: Any = json.loads(error.read())
        if isinstance(value, dict) and isinstance(value.get("error"), str):
            return value["error"]
    except (OSError, json.JSONDecodeError):
        pass
    return "authenticated board command failed"


def _loopback_endpoint(value: str) -> str:
    """Validate that value is a bare loopback HTTP endpoint and normalize it.

    Parses value as a URL and raises ValueError if it cannot be parsed,
    or if it is not a plain "http://127.0.0.1:<port>" address: any
    scheme other than http, any host other than 127.0.0.1, a missing
    port, embedded credentials, or a non-empty path, query, or fragment
    all fail the check. Return value with any trailing slash removed.
    """
    try:
        parsed = urlparse(value.rstrip("/"))
        port = parsed.port
    except ValueError as error:
        raise ValueError("board endpoint is invalid") from error
    if (
        parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not port
        or parsed.username is not None or parsed.password is not None
        or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
    ):
        raise ValueError("board endpoint is invalid")
    return value.rstrip("/")


def call(arguments: list[str], *, timeout: float, uploads: bool = False) -> dict:
    """One authenticated board call, returning its result; raises on any failure.

    For harness-owned callers inside an agent's process (the Stage 1 hook gate)
    that need a hard deadline and a value, not a printed CLI response.
    """
    if environment_state() != "active":
        raise WorkerTransportError("authenticated board environment is incomplete")
    token = os.environ[TOKEN_ENV]
    endpoint = _loopback_endpoint(os.environ[ENDPOINT_ENV])
    protocol = os.environ[PROTOCOL_ENV]
    if protocol != PROTOCOL_VERSION:
        raise ValueError("board protocol version is incompatible")
    artifacts: dict = {}
    if uploads:
        # Same client-side file ingestion as the CLI: the agent's file bytes,
        # never its path, reach the worker (board_surface ingestion rules).
        arguments, artifacts = _prepare_artifacts(arguments[0], list(arguments))
    payload = json.dumps({"protocol": protocol, "nonce": _nonce(token), "operation": arguments[0],
                          "arguments": list(arguments), "artifacts": artifacts}, separators=(",", ":")).encode("utf-8")
    request = Request(endpoint + "/api/board/command", data=payload, method="POST",
                      headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
    try:
        with urlopen(request, timeout=timeout) as response:
            value = json.loads(response.read())
    except HTTPError:
        raise
    except (OSError, URLError) as error:
        raise WorkerTransportError(str(error)) from error
    if not isinstance(value, dict) or "result" not in value:
        raise ValueError("worker returned an invalid board response")
    return value["result"]


def invoke(argv: list[str]) -> int:
    """Run one authenticated board CLI command described by argv and print its result.

    Validates the authenticated board environment, strips any leading
    context arguments from argv, resolves the operation's upload option
    (if any) into an artifact payload, and posts the request to the
    loopback board worker, retrying a few times only for the "poll"
    operation and using a longer timeout for the operations known to run
    long. On success, prints the JSON result and gives an exit code of
    0. On any HTTPError, transport failure, artifact problem, or invalid
    response, prints an "error:" message to stderr and gives an exit
    code of 2 instead.
    """
    state = environment_state()
    if state != "active":
        print("error: authenticated board environment is incomplete", file=sys.stderr)
        return 2
    arguments: list[str] = []
    try:
        arguments = _strip_context_arguments(list(argv))
        if not arguments or arguments[0].startswith("-"):
            print("error: a board operation is required (run with --help to see them)", file=sys.stderr)
            return 2
        token = os.environ[TOKEN_ENV]
        endpoint = _loopback_endpoint(os.environ[ENDPOINT_ENV])
        protocol = os.environ[PROTOCOL_ENV]
        if protocol != PROTOCOL_VERSION:
            raise ValueError("board protocol version is incompatible")
        arguments, artifacts = _prepare_artifacts(arguments[0], arguments)
        # A screen script has its own 90 second run budget plus bounded browser start and clean-up waits; the
        # agent must not give up (and rerun clicks) while it is still running.
        # A command that runs the project's tests is waited for as long as those tests may run (2026-12-03: 360 seconds for
        # execute-challenge told a Reviewer "busy" six minutes into its own hour-long run).
        timeout = (LONG_COMMAND_CLIENT_SECONDS if arguments[0] in LONG_BOARD_OPERATIONS else 3600 if arguments[0] == "run-walk"
                   else 360 if arguments[0] in {"record-release", "collect-build"} else 240 if arguments[0] == "screen-script" else 30)
        attempts = POLL_TRANSPORT_ATTEMPTS if arguments[0] == "poll" else 1
        value = None
        for attempt in range(attempts):
            payload = json.dumps({
                "protocol": protocol,
                "nonce": _nonce(token),
                "operation": arguments[0],
                "arguments": arguments,
                "artifacts": artifacts,
            }, separators=(",", ":")).encode("utf-8")
            request = Request(
                endpoint + "/api/board/command", data=payload, method="POST",
                headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
            )
            try:
                with urlopen(request, timeout=timeout) as response:
                    value = json.loads(response.read())
                break
            except HTTPError:
                raise
            except (OSError, URLError) as error:
                if attempt + 1 < attempts:
                    time.sleep(POLL_RETRY_DELAYS[attempt])
                    continue
                raise WorkerTransportError from error
        if not isinstance(value, dict) or "result" not in value:
            raise ValueError("worker returned an invalid board response")
        print(json.dumps(value["result"], indent=2, sort_keys=True))
        return 0
    except HTTPError as error:
        print(f"error: {_error_message(error)}", file=sys.stderr)
    except WorkerTransportError:
        if arguments and arguments[0] in LONG_BOARD_OPERATIONS:
            # the wait ended, not the run: saying "busy" here made an agent resend its run and report itself blocked
            print(f"error: no answer yet from the board for {arguments[0]}. If the board accepted it, it is still running there and is "
                  "not lost: do not report blocked. Send the same command once more to learn whether it is still running.", file=sys.stderr)
        else:
            print("error: authenticated board worker is unavailable or temporarily busy", file=sys.stderr)
    except ArtifactError as error:
        print(f"error: {error}", file=sys.stderr)
    except (ValueError, json.JSONDecodeError):
        print("error: authenticated board worker response is invalid or incompatible", file=sys.stderr)
    return 2
