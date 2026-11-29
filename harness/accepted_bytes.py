# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Exact Git tree-entry manifests for independently accepted changes."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
from typing import Any, Iterable

from harness import git_process


MANIFEST_VERSION = 1


# One rename rule for every path manifest. Git pairs a deleted file with a
# similar added file as a "rename", but only where rename detection is on, so
# on 2026-09-24 a rebuilt hashed asset (index-OLD.css -> index-NEW.css) listed
# two paths on the request side and one in the fold guard, and the harness
# refused its own correct candidate. Every manifest or patch the harness
# compares is built from these arguments, so no site can disagree again.
RENAME_RULE = ("--no-ext-diff", "--no-renames")


def name_only_arguments(*revisions: str, cached: bool = False, nul: bool = False) -> list[str]:
    """Arguments after ``git`` that list changed paths under the one rename rule."""
    arguments = ["diff", *RENAME_RULE, "--name-only"]
    if cached:
        arguments.append("--cached")
    if nul:
        arguments.append("-z")
    return [*arguments, *revisions, "--"]


def binary_patch_arguments(*revisions: str, paths: Iterable[str] = ()) -> list[str]:
    """Arguments after ``git`` for a binary patch under the one rename rule."""
    return ["diff", *RENAME_RULE, "--binary", *revisions, "--", *paths]


def numstat_arguments(*revisions: str) -> list[str]:
    """Arguments after ``git`` for per-path changed-line counts under the one rename rule (NUL-separated, no text conversion)."""
    return ["diff", *RENAME_RULE, "--no-textconv", "--numstat", "-z", *revisions]


def commit_manifest_arguments(commit: str, nul: bool = False) -> list[str]:
    """Arguments after ``git`` that list the paths one commit changed."""
    return ["diff-tree", "--no-commit-id", "--no-renames", "--name-only", *(["-z"] if nul else []), "-r", commit, "--"]


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """Run git with a clean, hook-free environment against repo and the given args.

    Return: the completed process with its captured stdout and stderr, after
    raising ValueError if git is missing from PATH or the command exits nonzero.
    """
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull})
    executable = shutil.which("git", path=environment.get("PATH"))
    if not executable:
        raise ValueError("git executable is unavailable")
    try:
        result = git_process.bounded(
            [str(Path(executable).resolve()), "-c", "core.hooksPath=/dev/null", *args],
            cwd=repo, env=environment, capture_output=True, timeout=git_process.GIT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        raise git_process.GitTimeout(git_process.stopped_message(args, git_process.GIT_TIMEOUT_SECONDS)) from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).decode("utf-8", errors="replace").strip()
        raise ValueError(f"git {' '.join(args)} failed: {detail}")
    return result


def _safe_path(value: str) -> str:
    """Reject an empty, absolute, or parent-escaping value and return its normalized form.

    Return: the str(path) form of value, or raise ValueError when value is unsafe.
    """
    path = PurePosixPath(str(value))
    if not value or path.is_absolute() or ".." in path.parts or str(path) in {"", "."}:
        raise ValueError(f"accepted-byte path is unsafe: {value!r}")
    return str(path)


def _tree(repo: Path, revision: str) -> str:
    """Resolve revision inside repo to the object id of its root tree.

    Return: the tree object id as a stripped string.
    """
    return _git(repo, "rev-parse", f"{revision}^{{tree}}").stdout.decode().strip()


def _changed_paths(repo: Path, base: str, reviewed: str) -> list[str]:
    """List the paths that differ between base and reviewed in repo under the rename rule.

    Return: a sorted list of unique, safety-checked path strings.
    """
    output = _git(repo, *name_only_arguments(base, reviewed, nul=True)).stdout
    return sorted({_safe_path(value.decode("utf-8", errors="strict")) for value in output.split(b"\0") if value})


def tree_entry(repo: Path, revision: str, path: str) -> dict[str, str]:
    """Look up the mode, type, and object id of path inside revision's tree in repo.

    Return: a dict describing the entry as present (with mode/type/oid) or
    deleted, after validating path and raising ValueError on ambiguous results.
    """
    safe = _safe_path(path)
    output = _git(repo, "ls-tree", "-z", revision, "--", safe).stdout
    rows = [row for row in output.split(b"\0") if row]
    if not rows:
        return {"path": safe, "state": "deleted"}
    if len(rows) != 1:
        raise ValueError(f"Git returned ambiguous tree entries for {safe}")
    metadata, raw_path = rows[0].split(b"\t", 1)
    mode, object_type, oid = metadata.decode("ascii").split()
    actual_path = raw_path.decode("utf-8", errors="strict")
    if actual_path != safe:
        raise ValueError(f"Git tree entry path mismatch for {safe}")
    return {
        "path": safe, "state": "present", "mode": mode,
        "type": object_type, "oid": oid,
    }


def tree_delta(repo: Path, base_commit: str, reviewed_commit: str) -> dict[str, Any]:
    """Return a mode/type/OID-aware changed-path projection between two commits."""
    repository = Path(repo).resolve()
    base = _git(repository, "rev-parse", f"{base_commit}^{{commit}}").stdout.decode().strip()
    reviewed = _git(repository, "rev-parse", f"{reviewed_commit}^{{commit}}").stdout.decode().strip()
    paths = _changed_paths(repository, base, reviewed)
    result: dict[str, Any] = {
        "version": MANIFEST_VERSION,
        "base_commit": base,
        "reviewed_commit": reviewed,
        "reviewed_tree": _tree(repository, reviewed),
        "paths": paths,
        "entries": [tree_entry(repository, reviewed, path) for path in paths],
    }
    result["sha256"] = _payload_digest(result)
    return result


def _payload_digest(value: dict[str, Any]) -> str:
    """Hash value as canonical JSON, excluding any existing "sha256" key, so the digest covers only the payload.

    Return: the hex sha256 digest string.
    """
    payload = {key: item for key, item in value.items() if key != "sha256"}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def build_manifest(
    repo: Path, base_commit: str, reviewed_commit: str,
    expected_paths: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Build a signed manifest of the exact tree entries changed between base_commit and reviewed_commit in repo.

    If expected_paths is given, the changed paths must match it exactly or a
    ValueError listing the missing and unexpected paths is raised.
    Return: the manifest dict (version, commits, tree, paths, entries, sha256).
    """
    repository = Path(repo).resolve()
    base = _git(repository, "rev-parse", f"{base_commit}^{{commit}}").stdout.decode().strip()
    reviewed = _git(repository, "rev-parse", f"{reviewed_commit}^{{commit}}").stdout.decode().strip()
    changed = _changed_paths(repository, base, reviewed)
    if expected_paths is not None:
        expected = sorted({_safe_path(value) for value in expected_paths})
        if expected != changed:
            missing = sorted(set(changed) - set(expected))
            extra = sorted(set(expected) - set(changed))
            raise ValueError(
                "accepted-byte path manifest differs from the reviewed change"
                f"; missing={missing}; unexpected={extra}"
            )
    if not changed:
        raise ValueError("accepted-byte manifest requires at least one reviewed path")
    manifest: dict[str, Any] = {
        "version": MANIFEST_VERSION,
        "base_commit": base,
        "reviewed_commit": reviewed,
        "reviewed_tree": _tree(repository, reviewed),
        "paths": changed,
        "entries": [tree_entry(repository, reviewed, path) for path in changed],
    }
    manifest["sha256"] = _payload_digest(manifest)
    return manifest


def verify_manifest(repo: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """Check that manifest is well-formed, its digest matches, and it rebuilds identically against repo.

    Return: the rebuilt manifest, after raising ValueError on any version,
    digest, structure, or rebuild mismatch.
    """
    if not isinstance(manifest, dict) or manifest.get("version") != MANIFEST_VERSION:
        raise ValueError("accepted-byte manifest is missing or uses an unsupported version")
    if manifest.get("sha256") != _payload_digest(manifest):
        raise ValueError("accepted-byte manifest digest is missing or corrupt")
    repository = Path(repo).resolve()
    expected_paths = sorted({_safe_path(value) for value in manifest.get("paths", [])})
    entries = manifest.get("entries")
    if not expected_paths or not isinstance(entries, list):
        raise ValueError("accepted-byte manifest has no complete path entries")
    if [entry.get("path") for entry in entries if isinstance(entry, dict)] != expected_paths:
        raise ValueError("accepted-byte entries are incomplete, duplicated, or out of order")
    rebuilt = build_manifest(
        repository, str(manifest.get("base_commit", "")),
        str(manifest.get("reviewed_commit", "")), expected_paths,
    )
    if rebuilt != manifest:
        raise ValueError("accepted-byte manifest differs from the reviewed candidate")
    return rebuilt


def verify_entries(repo: Path, revision: str, manifest: dict[str, Any]) -> dict[str, Any]:
    """Confirm that revision in repo contains every tree entry listed in manifest, unchanged.

    Return: a status dict with the verified tree and manifest digest, after
    raising ValueError naming any path whose actual entry no longer matches.
    """
    verify_manifest(repo, manifest)
    repository = Path(repo).resolve()
    mismatches = []
    for expected in manifest["entries"]:
        actual = tree_entry(repository, revision, expected["path"])
        if actual != expected:
            mismatches.append({"path": expected["path"], "expected": expected, "actual": actual})
    if mismatches:
        raise ValueError(
            "integrated tree does not contain every exact accepted entry: "
            + ", ".join(item["path"] for item in mismatches)
        )
    return {
        "status": "verified", "revision": revision,
        "tree": _tree(repository, revision), "manifest_sha256": manifest["sha256"],
        "paths": list(manifest["paths"]),
    }


def verify_planned_tree(repo: Path, revision: str, planned_tree: str) -> str:
    """Confirm that revision's root tree in repo matches the expected planned_tree id.

    Return: the actual tree id, after raising ValueError if planned_tree is
    empty or does not equal the actual tree.
    """
    actual = _tree(Path(repo).resolve(), revision)
    if not planned_tree or actual != planned_tree:
        raise ValueError(
            f"integrated full tree differs from the planned tree; expected={planned_tree or 'missing'} actual={actual}"
        )
    return actual
