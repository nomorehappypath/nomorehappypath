# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Today's values, moved verbatim from their previous homes.

Nothing here is new. Every value is byte-identical to what the caller
constructed before, because Stage 0's contract is that a macOS owner observes
no change at all — and several of these strings are hashed into recorded
evidence, so "equivalent" is not good enough.

Named `defaults`, not `macos`, and the distinction is load-bearing. These are
not the macOS values: they are the ONLY values this product has ever used, on
every platform it has ever been imported on. Moving them here is therefore a
no-op everywhere, which is what lets the suite still run on a Linux box — and
running it there is how Stage 1 gets verified at all. Stage 1 introduces real
per-platform selection alongside a Linux implementation; until one exists,
selecting anything else would be inventing behaviour nobody chose.

The three discovery policies stay SEPARATE on purpose. They disagree with each
other by design:

* owner tools put owner-writable directories FIRST, because the owner's
  deliberate user-level install of a CLI outranks a system copy;
* trusted tools are restricted to system directories, because the harness runs
  Git itself and must not pick up something the project can write;
* the governed execution path is built from the running interpreter outward,
  so a governed command runs the same way for Delivery, Reviewer and release.

Merging them would change `sanitized_environment_sha256`, which is recorded
evidence.
"""
from __future__ import annotations

import hashlib
import os
import signal
import socket
import struct
import dataclasses
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping

from harness.terminal_titles import role_title, window_title



def keep_out_of_git(store: Path) -> None:
    """Make the app's own `.harness` folder ignore itself when a profile store lies inside one.

    Takes the folder the sandbox profiles are written to. When that folder is inside a `.harness` folder (the app's storage
    kept beside a project), a `.gitignore` holding `*` is written at the top of that `.harness` once, so an agent's
    `git add` in the project never commits generated files such as a sandbox profile (2026-11-05: one was committed during
    a repair and every review capture was then refused). Returns nothing; a folder that cannot be written is left alone."""
    for folder in (store, *store.parents):
        if folder.name == ".harness":
            ignore = folder / ".gitignore"
            try:
                if not ignore.exists():
                    ignore.write_text("*\n", encoding="utf-8")
            except OSError:
                pass
            return


class _Discovery:
    """Where this platform keeps the tools the harness needs."""

    # Moved from harness/global_settings.py. User-level installers first, the
    # way a login shell orders PATH: Claude Code's official installer targets
    # ~/.local/bin, which no launchd PATH and no system prefix contains. The
    # app must find CLIs the way the owner installed them - without a login
    # shell's profile or a process restart - and the owner's deliberate
    # user-level install outranks a system copy.
    OWNER_TOOL_SUFFIX: tuple[str, ...] = (
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    )

    # Moved from harness/git_broker.py. System directories only: the broker
    # runs Git on the owner's behalf and must not resolve a tool the reviewed
    # project could write.
    TRUSTED_TOOL_SEARCH_PATH: str = "/usr/bin:/bin:/usr/sbin:/sbin"

    # Moved from harness/git_broker.py: Xcode's Git is preferred where present,
    # then the system copy, then a last-resort search of the trusted path.
    TRUSTED_GIT_CANDIDATES: tuple[Path, ...] = (
        Path("/Applications/Xcode.app/Contents/Developer/usr/bin/git"),
        Path("/usr/bin/git"),
    )

    # Moved from harness/child_process.py, unchanged including the order.
    GOVERNED_PATH_SUFFIX: tuple[str, ...] = (
        "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
        "/usr/sbin", "/sbin",
    )

    def owner_tool_directories(self) -> tuple[str, ...]:
        """Expanded on every call, deliberately.

        Caching this at import broke `provider_executable` for a CLI in
        ~/.local/bin: tests/test_openai_key_settings.py patches
        os.path.expanduser and RELOADS global_settings to recompute the value,
        and a value cached in this module survived that reload. That is the
        public issue #1 case - the exact behaviour this product already had to
        fix once - so it is resolved when asked, not when imported.
        """
        return (
            os.path.expanduser("~/.local/bin"),
            os.path.expanduser("~/bin"),
            *self.OWNER_TOOL_SUFFIX,
        )

    def trusted_tool_search_path(self) -> str:
        """Return the colon-separated search path used for trusted tool lookups such as git."""
        return self.TRUSTED_TOOL_SEARCH_PATH

    def trusted_git_candidates(self) -> tuple[Path, ...]:
        """Return the ordered candidate paths checked for a trusted git executable."""
        return self.TRUSTED_GIT_CANDIDATES

    def governed_execution_path(self, source: Mapping[str, str]) -> str:
        """One stable tool path independent of an agent's interactive shell."""
        candidates = [str(Path(sys.executable).resolve().parent)]
        for environment_name in ("VIRTUAL_ENV", "CONDA_PREFIX"):
            prefix = str(source.get(environment_name, "")).strip()
            if prefix:
                candidates.append(str(Path(prefix).resolve() / "bin"))
        candidates.extend(self.GOVERNED_PATH_SUFFIX)
        return os.pathsep.join(dict.fromkeys(candidates))


DISCOVERY = _Discovery()


class ProcessTableUnavailable(OSError):
    """The OS process table could not be read at all.

    Deliberately an OSError: callers that already tolerate one from these
    routines - the ownership observer, release_preview's liveness check - must
    keep behaving exactly as they did. Process identity is evidence, so an
    unreadable table is a named refusal and never an empty table, which would
    read as "nothing was running".
    """


def _normal_token(value: str) -> str:
    """One spelling of a start time. `ps` pads single-digit days ("Oct  1");
    the table's column split collapses that, so both routes normalize."""
    return " ".join(str(value or "").split())


class _Libproc:
    """The macOS process table read through libproc, with no helper program.

    2026-09-28: certified runs could not launch the acceptance browser because
    `/bin/ps` is setuid root and every Seatbelt sandbox (the harness's agent
    profile and Codex's workspace sandbox alike) refuses to execute a setuid
    program. libproc reads the same kernel table in-process and is permitted
    there (measured: ~1000 same-user processes under both sandboxes). Start
    tokens use ps's `lstart` spelling so the two routes agree.
    """

    PROC_PIDTBSDINFO = 3
    CTL_KERN, KERN_ARGMAX, KERN_PROCARGS2 = 1, 8, 49

    def __init__(self) -> None:
        """Initialize the instance with no library loaded yet; the effect is a fresh lazy-load state."""
        self._library = None

    def _load(self):
        """Load and cache the ctypes handles for libproc and libc, raising ProcessTableUnavailable off macOS
        or when loading fails; return the cached tuple of (ctypes, libproc, libc, BsdInfo)."""
        if self._library is None:
            if sys.platform != "darwin":
                raise ProcessTableUnavailable("cannot read the process table: libproc exists only on macOS")
            import ctypes

            class BsdInfo(ctypes.Structure):
                _fields_ = [
                    *((name, ctypes.c_uint32) for name in (
                        "flags", "status", "xstatus", "pid", "ppid", "uid", "gid",
                        "ruid", "rgid", "svuid", "svgid", "rfu_1")),
                    ("comm", ctypes.c_char * 16), ("name", ctypes.c_char * 32),
                    *((name, ctypes.c_uint32) for name in ("nfiles", "pgid", "pjobc", "e_tdev", "e_tpgid")),
                    ("nice", ctypes.c_int32), ("start_tvsec", ctypes.c_uint64), ("start_tvusec", ctypes.c_uint64),
                ]

            if ctypes.sizeof(BsdInfo) != 136:
                raise ProcessTableUnavailable("cannot read the process table: unexpected proc_bsdinfo layout")
            try:
                libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
                libc = ctypes.CDLL(None, use_errno=True)
            except OSError as error:
                raise ProcessTableUnavailable(f"cannot read the process table: libproc could not be loaded ({error})") from error
            self._library = (ctypes, libproc, libc, BsdInfo)
        return self._library

    def _info(self, pid: int):
        """Return the raw proc_bsdinfo structure for pid via libproc, or None if the lookup failed."""
        ctypes, libproc, _libc, BsdInfo = self._load()
        info = BsdInfo()
        size = libproc.proc_pidinfo(int(pid), self.PROC_PIDTBSDINFO, ctypes.c_uint64(0),
                                    ctypes.byref(info), ctypes.sizeof(info))
        return info if size == ctypes.sizeof(info) else None

    @staticmethod
    def _token(info) -> str:
        """Return a normalized start-time token derived from info's start_tvsec field."""
        return _normal_token(time.strftime("%a %b %e %H:%M:%S %Y", time.localtime(int(info.start_tvsec))))

    def _command(self, pid: int, info) -> str:
        """Return the best-effort command line or executable path for pid, falling back to info's comm field."""
        ctypes, libproc, libc, _BsdInfo = self._load()
        argmax, width = ctypes.c_int(0), ctypes.c_size_t(ctypes.sizeof(ctypes.c_int))
        mib = (ctypes.c_int * 2)(self.CTL_KERN, self.KERN_ARGMAX)
        if libc.sysctl(mib, 2, ctypes.byref(argmax), ctypes.byref(width), None, 0) == 0 and argmax.value > 0:
            buffer, size = ctypes.create_string_buffer(argmax.value), ctypes.c_size_t(argmax.value)
            mib = (ctypes.c_int * 3)(self.CTL_KERN, self.KERN_PROCARGS2, int(pid))
            if libc.sysctl(mib, 3, buffer, ctypes.byref(size), None, 0) == 0 and size.value > 4:
                raw = buffer.raw[:size.value]
                argc = struct.unpack("i", raw[:4])[0]
                _executable, _, rest = raw[4:].partition(b"\0")
                arguments = rest.lstrip(b"\0").split(b"\0")[:max(argc, 0)]
                if arguments and arguments[0]:
                    return " ".join(value.decode("utf-8", "replace") for value in arguments)
        path = ctypes.create_string_buffer(4096)
        if libproc.proc_pidpath(int(pid), path, ctypes.sizeof(path)) > 0:
            return path.value.decode("utf-8", "replace")
        return "(" + info.comm.decode("utf-8", "replace") + ")"

    def start_token(self, pid: int) -> str:
        """Return the normalized start token for pid, or an empty string if no matching process info exists."""
        info = self._info(pid)
        return self._token(info) if info is not None and int(info.pid) == int(pid) else ""

    def environment(self, pid: int) -> dict[str, str] | None:
        """The launch environment of a same-user process, read in-process (no ps), or None when it cannot be read.

        Like `ps -E`, nothing is shown for Apple platform programs (/bin/sh, /bin/sleep): their answer is an empty
        mapping. The programs a managed agent leaves behind (claude, codex, node, python) are shown.
        """
        ctypes, _libproc, libc, _BsdInfo = self._load()
        argmax, width = ctypes.c_int(0), ctypes.c_size_t(ctypes.sizeof(ctypes.c_int))
        mib = (ctypes.c_int * 2)(self.CTL_KERN, self.KERN_ARGMAX)
        if libc.sysctl(mib, 2, ctypes.byref(argmax), ctypes.byref(width), None, 0) != 0 or argmax.value <= 0:
            return None
        buffer, size = ctypes.create_string_buffer(argmax.value), ctypes.c_size_t(argmax.value)
        mib = (ctypes.c_int * 3)(self.CTL_KERN, self.KERN_PROCARGS2, int(pid))
        if libc.sysctl(mib, 3, buffer, ctypes.byref(size), None, 0) != 0 or size.value <= 4:
            return None
        raw = buffer.raw[:size.value]
        argc = struct.unpack("i", raw[:4])[0]
        _executable, _, rest = raw[4:].partition(b"\0")
        found: dict[str, str] = {}
        for item in rest.lstrip(b"\0").split(b"\0")[max(argc, 0):]:
            if not item:
                break
            name, _, value = item.partition(b"=")
            found[name.decode("utf-8", "replace")] = value.decode("utf-8", "replace")
        return found

    def process_table(self) -> dict[int, dict[str, Any]]:
        """Return a mapping of pid to process details collected via libproc, raising ProcessTableUnavailable
        when this process itself is not found in the listing."""
        ctypes, libproc, _libc, _BsdInfo = self._load()
        count = libproc.proc_listallpids(None, 0)
        pids = (ctypes.c_int * (max(count, 0) + 256))()
        count = libproc.proc_listallpids(pids, ctypes.sizeof(pids))
        table: dict[int, dict[str, Any]] = {}
        for pid in pids[:max(count, 0)]:
            info = self._info(pid)
            if info is None or int(info.pid) != pid:
                continue
            table[pid] = {
                "pid": pid, "ppid": int(info.ppid), "pgid": int(info.pgid),
                "start_token": self._token(info), "command": self._command(pid, info),
            }
        if os.getpid() not in table:
            # An empty or blind listing must never read as "nothing was running".
            raise ProcessTableUnavailable("cannot read the process table: libproc returned no usable listing")
        return table


LIBPROC = _Libproc()


class _ProcessIdentity:
    """Who is running, and proof that it is still the same process.

    Split by COST and FAILURE POLICY, not by platform, and the split is
    load-bearing. `parent_process_id` is a bounded single-pid probe used inside
    an authentication walk; deriving it from `process_table()` would turn a
    16-hop walk into sixteen system-wide scans.
    """

    def run_ps(self, arguments: list[str], *, check: bool) -> subprocess.CompletedProcess:
        """Run ps with arguments, honoring check, and raise ProcessTableUnavailable if ps cannot be executed
        or fails; return the completed process result."""
        try:
            return subprocess.run(
                ["ps", *arguments], capture_output=True, text=True, check=check,
            )
        except OSError as error:
            raise ProcessTableUnavailable(
                f"cannot read the process table: 'ps' could not be executed ({error})"
            ) from error
        except subprocess.CalledProcessError as error:
            detail = (error.stderr or "").strip() or f"exit status {error.returncode}"
            raise ProcessTableUnavailable(
                f"cannot read the process table: 'ps' failed ({detail})"
            ) from error

    @staticmethod
    def _without_ps(refusal: ProcessTableUnavailable, read):
        """`ps` could not run (a sandbox refuses setuid programs): read libproc instead.

        Both routes failing stays the named refusal, carrying both reasons.
        """
        try:
            return read()
        except (ProcessTableUnavailable, OSError) as fallback:
            raise ProcessTableUnavailable(f"{refusal}; {fallback}") from refusal

    def environment_value(self, pid: int, name: str) -> str | None:
        """One variable of a process's launch environment: its value, "" when it is not set, None when it cannot be read."""
        try:
            found = LIBPROC.environment(pid)
        except (ProcessTableUnavailable, OSError):
            return None
        return None if found is None else found.get(name, "")

    def start_token(self, pid: int) -> str:
        """Return the normalized ps-derived start token for pid, falling back to libproc when ps cannot run."""
        # A non-zero exit means that pid is gone, which is an ANSWER, not a
        # failure - it stays an empty token exactly as before.
        try:
            result = self.run_ps(["-p", str(pid), "-o", "lstart="], check=False)
        except ProcessTableUnavailable as refusal:
            return self._without_ps(refusal, lambda: LIBPROC.start_token(pid))
        return _normal_token(result.stdout) if result.returncode == 0 else ""

    def process_table(self) -> dict[int, dict[str, Any]]:
        """A plain mapping of plain dicts.

        Three consumers duck-type this today (`_record_owned`,
        `_app_processes`, `_observe_owned`). A record type would be tidier and
        would break all three, so Stage 0 keeps the shape and leaves that to a
        stage that can migrate the consumers with it.
        """
        try:
            result = self.run_ps(["-axo", "pid=,ppid=,pgid=,lstart=,command="], check=True)
        except ProcessTableUnavailable as refusal:
            return self._without_ps(refusal, LIBPROC.process_table)
        table: dict[int, dict[str, Any]] = {}
        for raw in result.stdout.splitlines():
            parts = raw.strip().split(None, 8)
            if len(parts) != 9:
                continue
            try:
                pid, ppid, pgid = (int(parts[index]) for index in range(3))
            except ValueError:
                continue
            table[pid] = {
                "pid": pid, "ppid": ppid, "pgid": pgid,
                "start_token": " ".join(parts[3:8]), "command": parts[8],
            }
        return table

    def parent_process_id(self, pid: int, *, timeout_seconds: float = 2.0) -> int:
        """One bounded probe, used inside an authentication walk.

        Absolute /bin/ps, `check=True`, and a short timeout - all three matter:
        the caller treats ANY failure as an authentication refusal, so this must
        fail rather than guess.
        """
        result = subprocess.run(
            ["/bin/ps", "-o", "ppid=", "-p", str(pid)],
            check=True, capture_output=True, text=True, timeout=timeout_seconds,
        )
        return int(result.stdout.strip())

    def processes_with_environment_entry(self, entry: str) -> list[int]:
        """PIDs whose environment holds exactly `entry` (KEY=VALUE), excluding this process.

        macOS: `ps -E` shows a same-user process's launch environment. It does
        not show it for Apple platform binaries (/bin/sh, /bin/zsh, /bin/sleep);
        the CLIs a managed agent leaves behind (claude, codex, node, python)
        are not platform binaries and are found (measured 2026-09-26).
        """
        own = os.getpid()
        try:
            listing = subprocess.run(
                ["ps", "-Eww", "-A", "-o", "pid=,command="], capture_output=True, text=True, timeout=10,
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            return []
        found: list[int] = []
        for line in listing.splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) != own and entry in parts[1].split():
                found.append(int(parts[0]))
        return found

    def listening_urls(self, pids: list[int]) -> list[str]:
        """Loopback http URLs the given processes listen on (TCP), best effort.

        View app asks this when a started app ignores the port it was given:
        the app is opened where it really listens. Only loopback and wildcard
        listeners count - an address on another interface is never a preview.
        An `lsof` that cannot run answers "none found", not an error.
        """
        if not pids:
            return []
        try:
            result = subprocess.run(
                ["lsof", "-nP", "-a", "-iTCP", "-sTCP:LISTEN", "-p", ",".join(str(pid) for pid in pids), "-Fn"],
                capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        urls: list[str] = []
        for line in result.stdout.splitlines():
            if not line.startswith("n") or ":" not in line:
                continue
            host, _, port = line[1:].rpartition(":")
            url = _loopback_url(host, port)
            if url and url not in urls:
                urls.append(url)
        return urls

    def terminate_group(self, process: "subprocess.Popen", sig: int) -> bool:
        """Signal a live child's OWN process group, or refuse.

        Three conditions, all required, and each one earned:

        1. The child must still be running. Signalling a group derived from a
           pid that has exited is a PID-reuse race - the number is recycled and
           the signal lands on whoever holds it now. Linux recycles pids far
           faster than macOS, which is why this was invisible here for years and
           immediate there: it killed the test runner, and twice killed the
           operator's SSH session.
        2. The child must BE the group leader (`getpgid(pid) == pid`). A leading
           minus tells `kill` to address a group by number; if the child is not
           that group's leader, the number names somebody else's group.
        3. The signal goes through `os.killpg`, not a shelled-out `kill`, so
           there is no PATH lookup and no argument that can be misread.

        Returns True if the signal was delivered, False if it was refused. A
        refusal is not an error: the child being gone is the outcome the caller
        wanted.
        """
        if process is None or process.poll() is not None:
            return False                      # already exited - nothing to signal
        pid = process.pid
        try:
            if os.getpgid(pid) != pid:
                return False                  # not a leader; -pid is not its group
            os.killpg(pid, sig)
            return True
        except (ProcessLookupError, PermissionError, OSError):
            return False

    def peer_process_id(self, connection: socket.socket) -> int:
        """The pid on the other end of a local socket, from the OS.

        The one place this codebase already branched correctly. Darwin's
        LOCAL_PEERCRED (option 0x002) returns a single int; SO_PEERCRED returns
        pid, uid, gid. Both are moved verbatim.
        """
        if sys.platform == "darwin":
            return struct.unpack("i", connection.getsockopt(0, 0x002, 4))[0]
        if hasattr(socket, "SO_PEERCRED"):
            return struct.unpack(
                "3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
            )[0]
        raise UnsupportedPlatformOperation("no peer-credential mechanism on this platform")


class UnsupportedPlatformOperation(RuntimeError):
    """An operation with no implementation here. Callers translate it."""


class Grant:
    """What a confined command is permitted to do.

    Named for what the CALLER knows, not for what one platform's sandbox
    language happens to call it. `starts_helper_programs` replaced an earlier
    `allow_shell`, which was named after the two `process-exec` entries macOS
    emits — an implementation detail the caller has no opinion about.
    """

    __slots__ = ("readable", "writable", "network", "starts_helper_programs")

    def __init__(self, *, readable, writable, network: bool, starts_helper_programs: bool):
        """Store the readable and writable path lists plus the network and starts_helper_programs flags
        that define this grant; the effect is to initialize the instance's state, with no return value."""
        self.readable = list(readable)
        self.writable = list(writable)
        self.network = bool(network)
        self.starts_helper_programs = bool(starts_helper_programs)


class Confined:
    """The command to run, and whether confinement is actually in force.

    `enforced` exists because today the caller CANNOT tell. `git_broker` builds
    `["/usr/bin/sandbox-exec", ...] if profile else fixed` and nothing
    downstream records which branch ran, so an unconfined run is
    indistinguishable from a confined one. Stage 0 makes the fact available; it
    deliberately does not change what anyone does with it, because acting on it
    would be a behaviour change.
    """

    __slots__ = ("argv", "enforced", "profile")

    def __init__(self, argv, *, enforced: bool, profile=None):
        """Store the argv to run along with whether it is enforced and its sandbox profile; the effect is
        to initialize the instance, with no return value."""
        self.argv = list(argv)
        self.enforced = bool(enforced)
        self.profile = profile


class _Confinement:
    """OS-level confinement for a command the harness runs on the owner's behalf."""

    def available(self) -> bool:
        """Return whether OS-level sandboxing is available on this platform (darwin with sandbox-exec present)."""
        return sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file()

    def wrap(self, argv, grant: Grant, *, store: Path, enabled: bool = True) -> Confined:
        """Return the command to run, and say whether it is confined.

        `store` is required, not optional: the profile filename is
        content-addressed (`sandbox-<sha256[:16]>.sb`) and written under the
        broker's journal root. Without the store the macOS implementation could
        not reproduce its own filename, and Stage 0's byte-equality obligation
        would fail.
        """
        if not enabled or not self.available():
            return Confined(argv, enforced=False)
        profile = self._profile(grant, store=Path(store))
        return Confined(
            ["/usr/bin/sandbox-exec", "-f", str(profile), *argv],
            enforced=True, profile=profile,
        )

    def _profile(self, grant: Grant, *, store: Path) -> Path:
        """Copied VERBATIM from git_broker._sandbox_profile.

        The filename is content-addressed — `sandbox-<sha256[:16]>.sb` — so a
        single reordered or reworded line renames every profile the broker has
        ever written. An earlier attempt at this move reconstructed the rules
        from reading rather than copying them, and produced a different digest
        immediately; the bytes are grafted from the original for that reason.
        """
        def literal(path: Path) -> str:
            """Resolve path and escape it for use inside a sandbox profile's quoted literal string.

            Args:
                path: the filesystem path to resolve and escape.

            Return: the resolved path string with backslashes and double quotes escaped.
            """
            return str(path.resolve()).replace("\\", "\\\\").replace('"', '\\"')
        # Deny by default, then allow immutable OS/runtime reads plus the exact
        # board-derived operation paths.  This keeps repository-controlled
        # helpers from reading arbitrary owner files while still allowing the
        # signed Apple Git runtime and locale/security databases to load.
        lines = [
            "(version 1)", "(allow default)",
            "(deny file-read*)", "(deny file-write*)", "(deny network*)", "(deny process-exec*)",
            "(allow file-read-metadata)",
            '(allow file-read-data (literal "/"))',
        ]
        for executable_path in (
            Path("/Applications/Xcode.app/Contents/Developer/usr/bin/git"),
            Path("/Applications/Xcode.app/Contents/Developer/usr/libexec/git-core"),
            Path("/usr/bin/git"), Path("/usr/bin/ssh"),
        ):
            operation = "subpath" if executable_path.is_dir() else "literal"
            lines.append(f'(allow process-exec ({operation} "{literal(executable_path)}"))')
        if grant.starts_helper_programs:
            lines.append('(allow process-exec (literal "/bin/sh"))')
            lines.append('(allow process-exec (literal "/bin/bash"))')
        for system_path in (
            Path("/System"), Path("/usr"), Path("/bin"), Path("/sbin"),
            Path("/Library/Apple"), Path("/private/etc"),
            Path("/private/var/db/timezone"), Path("/dev"),
            Path("/Applications/Xcode.app"),
        ):
            lines.append(f'(allow file-read* (subpath "{literal(system_path)}"))')
        for path in sorted({Path(item) for item in grant.readable}, key=str):
            lines.append(f'(allow file-read* (subpath "{literal(path)}"))')
        if grant.network:
            lines.append("(allow network*)")
        lines.append('(allow file-write* (literal "/dev/null"))')
        for path in sorted({Path(item) for item in grant.writable}, key=str):
            lines.append(f'(allow file-write* (subpath "{literal(path)}"))')
        digest = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]
        profile = store / f"sandbox-{digest}.sb"
        if not profile.exists():
            profile.write_text("\n".join(lines) + "\n", encoding="utf-8")
            profile.chmod(0o600)
        return profile


class _BrowserHost:
    """Where this platform keeps a headless browser, and how it may be used.

    The cache glob was macOS-only, so on Linux no browser was ever found — and
    the rendered tests SKIPPED while their modules reported OK. A green result
    proving nothing is worse than a red one: eight suites whose whole purpose is
    proving the owner sees what we claim were proving nothing on Linux.

    Both platform caches are searched on both platforms. That is deliberate and
    is not "Linux code" in the Stage 0 sense: a directory that does not exist
    contributes no candidates, so macOS resolution is unchanged, and the
    platform-native location stays first.
    """

    # ONE layout per platform, selected — not both searched everywhere.
    #
    # An earlier version searched both on both, reasoning that a directory which
    # does not exist contributes nothing. The reviewer built the case that
    # breaks it: a Mac carrying a Linux Playwright cache. There, main raises the
    # named refusal and the both-layouts version returned a Linux binary — a
    # behaviour change on macOS, which Stage 0 forbids. "Probably absent" is not
    # the same guarantee as "not consulted".
    MACOS_LAYOUT = (("Library", "Caches", "ms-playwright"),
                    "chromium_headless_shell-*/chrome-headless-shell-mac-*/chrome-headless-shell")
    LINUX_LAYOUT = ((".cache", "ms-playwright"),
                    "chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell")

    def cache_layout(self):
        """Return this platform's headless browser cache layout, selecting the macOS or Linux location."""
        return self.MACOS_LAYOUT if sys.platform == "darwin" else self.LINUX_LAYOUT

    CONFINED_MARKER = "HARNESS_OS_SANDBOX"

    def confined_by_harness(self) -> bool:
        """True when the browser runs inside the harness's own OS confinement, so Chrome's inner sandbox
        cannot initialise and must be left off (the outer boundary is the confinement).

        This selects Chrome flags and a failure note ONLY. It is deliberately not what `confine_agent_command`
        asks (that stays `inside_os_sandbox`): nothing security-relevant may read an environment variable.
        macOS: exactly `inside_os_sandbox()`. Linux: the marker the bubblewrap builder sets AND the kernel's own
        NoNewPrivs flag, so a variable forged in an unconfined process changes nothing but Chrome's flags.
        """
        if self.inside_os_sandbox():
            return True
        if sys.platform.startswith("linux") and os.environ.get(self.CONFINED_MARKER) == "1":
            try:
                no_new_privs = any(
                    line.split(":", 1)[1].strip() == "1"
                    for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines()
                    if line.startswith("NoNewPrivs:")
                )
                # Chrome's own sandbox fails exactly when the process is inside an unprivileged user namespace,
                # as bubblewrap makes it. The initial namespace maps every id to itself.
                first_map = Path("/proc/self/uid_map").read_text(encoding="utf-8").split("\n", 1)[0].split()
                in_user_namespace = first_map[:3] != ["0", "0", "4294967295"]
                return no_new_privs and in_user_namespace
            except (OSError, IndexError):
                return False
        return False

    def confined_browser_args(self) -> list[str]:
        """Return the browser command-line flags to use when launched under this platform's own confinement."""
        return ["--no-sandbox", "--single-process"] if sys.platform == "darwin" else ["--no-sandbox"]

    def inside_os_sandbox(self) -> bool:
        """True when this process already runs inside a Seatbelt sandbox.

        2026-09-28: there, Chrome's own inner sandbox cannot initialize
        ("sandbox initialization failed: Operation not permitted", then the GPU
        process is fatal) and no page ever renders. The outer sandbox is then
        the browser's confinement. Outside one, Chrome keeps its own sandbox.
        """
        if sys.platform != "darwin":
            return False
        import ctypes
        try:
            check = ctypes.CDLL("/usr/lib/libSystem.B.dylib").sandbox_check
        except (OSError, AttributeError):
            return False
        check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        check.restype = ctypes.c_int
        return check(os.getpid(), None, 0) == 1

    PATH_NAMES: tuple[str, ...] = ("chrome-headless-shell", "chromium", "chromium-browser")

    def headless_cache_candidates(self) -> list[Path]:
        """Resolved on every CALL, never frozen at import.

        A cache root captured at import time ignores a test that sets HOME, so
        discovery reaches into the owner's REAL cache: the test then proves
        nothing and passes only because a real browser happens to be installed.
        The same call-time rule already governs the owner tool directories.
        """
        home = Path.home()
        parts, pattern = self.cache_layout()
        return sorted(home.joinpath(*parts).glob(pattern), reverse=True)

    def path_candidate_names(self) -> tuple[str, ...]:
        """Return the candidate executable names to search the PATH for a headless browser."""
        return self.PATH_NAMES

    def rejects_resolved(self, resolved: Path) -> bool:
        """A macOS SAFETY rule, applied on every platform.

        A binary inside a `.app` bundle can relaunch the owner's own browser,
        which is exactly what the certified-execution evidence exists to catch.
        Dropping it off Darwin would silently weaken the check on the platform
        being added.
        """
        parts = [part.lower() for part in Path(resolved).parts]
        if any(part.endswith(".app") for part in parts):
            return True
        # Ubuntu's `chromium` is /snap/bin/chromium, a symlink to the snap
        # launcher (/usr/bin/snap), and /usr/bin/chromium-browser is a stub that
        # asks for that snap: neither is a browser a governed command can start
        # headless with an isolated profile. Taking one made every screen check
        # on that host fail with "did not open its page in time" (2026-10-15).
        return parts[-1:] == ["snap"] or "snap" in parts[:-1] and "bin" in parts[:-1]

    def is_snap_stub_script(self, path: Path) -> bool:
        """Return whether path is a shell stub script that only asks the owner to install chromium via snap."""
        try:
            head = Path(path).read_bytes()[:4096]
        except OSError:
            return False
        return head.startswith(b"#!") and b"snap install chromium" in head


BROWSER_HOST = _BrowserHost()


CONFINEMENT = _Confinement()


PROCESS_IDENTITY = _ProcessIdentity()


class FolderSelectionTimeout(Exception):
    """The owner never answered the picker.

    Named rather than raw, so the application can keep its own wording without
    the platform layer owning owner-facing copy.
    """


class _FolderChooser:
    """The native folder picker.

    Deliberately preserved wart (spec 4.5): a CANCEL and a genuine FAILURE both
    return "". The page cannot tell them apart. That is wrong for the product
    and correct for Stage 0, and it is recorded for its own task rather than
    quietly fixed here — changing it would change what the page does.

    The prompt arrives already validated against a closed set. That check is the
    only thing keeping arbitrary text out of the AppleScript below, so it stays
    on the application side where the purpose table lives.
    """

    TIMEOUT_SECONDS = 120

    def choose(self, prompt: str) -> str:
        """Show a native macOS folder picker with prompt as its message and return the chosen path.

        Args:
            prompt: the message text shown in the folder-choosing dialog.

        Return: the POSIX path of the folder the person picked. Raises UnsupportedPlatformOperation
        off macOS, or FolderSelectionTimeout if the dialog is not answered within TIMEOUT_SECONDS.
        """
        # Stage 0 selects this module on EVERY platform (see the selector), so
        # the macOS-only refusal has to live here. Routing it through the
        # selector alone would have turned a named refusal into a
        # FileNotFoundError from a missing /usr/bin/osascript.
        if not hasattr(os, "uname") or os.uname().sysname != "Darwin":
            raise UnsupportedPlatformOperation("native folder selection")
        script = f'POSIX path of (choose folder with prompt "{prompt}")'
        try:
            result = subprocess.run(
                ["/usr/bin/osascript", "-e", script], capture_output=True, text=True,
                check=False, timeout=self.TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as error:
            raise FolderSelectionTimeout from error
        if result.returncode != 0 or not result.stdout.strip():
            return ""
        return str(Path(result.stdout.strip()).resolve())


FOLDER_CHOOSER = _FolderChooser()


@dataclasses.dataclass(frozen=True)
class SessionSurface:
    """What the host gives back after opening a visible session.

    `attach_hint` is DATA on this value, not a keyed accessor, because the macOS
    host does not remember sessions — there is nothing to look one up in. A
    keyed `attach_hint(session_id)` would promise a registry that does not exist.
    """

    session_id: str
    attach_hint: str = ""
    # Whether the window took its colour: True/False when the terminal said so, None when no window was opened.
    colored: bool | None = None


# Private test walks set this to 1 in the app's environment: agents run in their screen sessions and
# no Terminal window is raised on the owner's Mac (REVIEWER_DIRECTIVE).
HEADLESS_ENVIRONMENT = 'HARNESS_HEADLESS_AGENTS'


class _TerminalHost:
    """The visible agent terminal.

    Two operations, not four. `is_alive` is already answered portably by
    control.py via os.kill(pid, 0); `close(session_id)` does not exist because
    sessions are stopped by signalling the pid and the surface disappears only
    when its occupant dismisses itself.
    """

    def _colour_literal(self, color_rgb) -> str:
        """0-255 to AppleScript's 0-65535. Preserved exactly, rounding included."""
        return "{" + ", ".join(str(round(channel * 65535 / 255)) for channel in color_rgb) + "}"

    def _open_script(self, color_rgb, title: str = "") -> str:
        """Build and return the AppleScript source that opens a new Terminal tab colored with color_rgb and
        titled with title."""
        rgb = self._colour_literal(color_rgb)
        # The colour lines sit in their own `try`: a refused colour leaves a plain window that still opens, and the
        # script returns "uncolored" so the owner's page never claims a colour the window does not have.
        return f'''on run argv
 set colourResult to "colored"
 tell application "Terminal"
 activate
 set newTab to do script (item 1 of argv)
 tell newTab
  try
   if "{title}" is not "" then set custom title to "{title}"
  end try
  try
   set background color to {rgb}
   set normal text color to {{65535, 65535, 65535}}
  on error
   set colourResult to "uncolored"
  end try
 end tell
 end tell
 return colourResult
end run'''

    def open_session(self, session_id: str, argv, *, color_rgb) -> SessionSurface:
        """Open a visible terminal session running argv under session_id with the given color_rgb; return
        the resulting SessionSurface."""
        if sys.platform != "darwin":
            raise UnsupportedPlatformOperation(
                "central CLI launch currently requires macOS Terminal"
            )
        title = role_title(session_id)
        argv = [str(item) for item in argv]
        if '--data-root' in argv:
            directory = Path(argv[argv.index('--data-root') + 1]) / 'control' / 'terminal-sockets'
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            name = self._screen_name(session_id)
            # GNU screen resets HOME to the account's real home folder, so an app started with
            # another HOME (a private test copy, a second profile) would launch its agents in the
            # real one. Every other variable survives, so HOME travels under another name and the
            # runner (scripts/run_managed_agent.sh) puts it back before anything else.
            carried = {'HARNESS_AGENT_HOME': os.environ['HOME']} if os.environ.get('HOME') else {}
            subprocess.run([
                '/usr/bin/screen', '-c', '/dev/null', '-dmS', name, *argv,
            ], env={**{k: v for k, v in os.environ.items() if k != 'CLAUDE_CODE_OAUTH_TOKEN'}, **carried, 'SCREENDIR': str(directory)}, check=True, capture_output=True, text=True, timeout=60)
            if os.environ.get(HEADLESS_ENVIRONMENT) == '1':
                # Private test walks: the agent runs in its screen session and no window is raised on the
                # owner's Mac. View agent then shows the read-only screen in Mission Control (uses_browser_view) and opens no window.
                return SessionSurface(session_id=session_id)
            try:
                colored = self._open_screen_view(directory, session_id, color_rgb)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as error:
                # The agent is already running. Failing the launch here made a running agent look like a
                # failed start and invited a second one; the owner can open the window with View agent.
                self._note_viewer_failure(directory, session_id, error)
                return SessionSurface(
                    session_id=session_id,
                    attach_hint='The agent is running, but its Terminal window could not be opened. Use View agent.',
                )
            return SessionSurface(session_id=session_id, colored=colored)
        command = "exec " + shlex.join(list(argv))
        opened = subprocess.run(
            ["/usr/bin/osascript", "-e", self._open_script(color_rgb, title), command],
            check=True, capture_output=True, text=True, timeout=60,
        )
        return SessionSurface(session_id=session_id, colored=(opened.stdout or "").strip() != "uncolored")

    @staticmethod
    def _screen_name(session_id):
        """Validate session_id and return the GNU screen session name for a new session: nmhp-<role>-<unique part>.

        macOS Terminal shows the running command in its title bar, so the name is role-based ("nmhp-reviewer-4a21ad3f0a"), never
        the old slot name that named a vendor ("nmhp-claude_reviewer-…"; owner 2026-11-05). Role words: developer, reviewer, cto.
        """
        if not session_id or any(not (character.isalnum() or character in '_-') for character in session_id):
            raise ValueError('Invalid managed session identity.')
        role = role_title(session_id).lower()
        return 'nmhp-' + (role + '-' + session_id.split('-', 1)[-1] if role and '-' in session_id else session_id)

    @classmethod
    def _screen_names(cls, session_id):
        """Every name this session's screen may have: the role-based one, then the pre-change one (nmhp-<session id>)."""
        new = cls._screen_name(session_id)
        legacy = 'nmhp-' + session_id
        return [new] if new == legacy else [new, legacy]

    @classmethod
    def _live_screen_name(cls, directory, session_id):
        """The name of this session's existing screen socket under directory, or None when none is live."""
        if not directory.is_dir():
            return None
        for name in cls._screen_names(session_id):
            if list(directory.glob('*.' + name)):
                return name
        return None

    @staticmethod
    def _note_viewer_failure(directory, session_id, error):
        """Best-effort log of a failed Terminal viewer open for session_id under directory, recording error;
        the effect is none when the logging itself fails."""
        try:
            from harness.platform_support import agent_window
            agent_window._log(str(Path(directory).parent / 'terminal-close.log'), window_title(session_id),
                              '', f'the Terminal window could not be opened: {error}')
        except Exception:
            pass

    def _open_screen_view(self, directory, session_id, color_rgb):
        """Open a Terminal window that reattaches to the screen session for session_id stored under directory,
        colored with color_rgb; return True when the window took the colour, False when Terminal refused it."""
        title = window_title(session_id)
        # Not `exec screen -r`: when screen returns, the window runs harness/agent_window.py, which closes
        # THIS window (see that file). /bin/sh keeps the command independent of the owner's login shell.
        script = ('env "SCREENDIR=$1" /usr/bin/screen -c /dev/null -r "$2"; code=$?; '
                  'exec "$3" "$4" --log "$5" --title "$6" --exit-code "$code"')
        helper = Path(__file__).resolve().parent / 'agent_window.py'
        command = 'exec ' + shlex.join([
            '/bin/sh', '-c', script, 'nmhp-view', str(directory), self._live_screen_name(directory, session_id) or self._screen_name(session_id),
            sys.executable, str(helper), str(Path(directory).parent / 'terminal-close.log'), title,
        ])
        opened = subprocess.run(['/usr/bin/osascript', '-e', self._open_script(color_rgb, title), command],
                                check=True, capture_output=True, text=True, timeout=30)
        return (opened.stdout or '').strip() != 'uncolored'

    FOCUS_SCRIPT = r'''on run argv
 tell application "Terminal"
  repeat with terminalWindow in windows
   try
    repeat with terminalTab in tabs of terminalWindow
     if tty of terminalTab is item 1 of argv then
      set selected tab of terminalWindow to terminalTab
      set index of terminalWindow to 1
      activate
      return "focused"
     end if
    end repeat
   end try
  end repeat
 end tell
 return "not found"
end run'''

    def view_session(self, session: dict, *, root=None) -> dict:
        """Focus or reopen the Terminal window for session, using root to locate its screen socket when the
        session is screen-backed; return a dict describing the focused session."""
        if root is not None:
            from harness.project_context import project_context
            directory = project_context(root).storage_path('control', 'terminal-sockets')
            name = self._live_screen_name(directory, session['id'])
            if name:
                title = window_title(session['id'])
                # A live attachment only: its tab still runs `screen -r`. Not `busy`: Terminal never counts
                # sh or screen as busy, so a live view read as not busy and View agent opened a duplicate
                # (owner 2026-11-04). A finished window no longer runs screen, and a closing one is renamed.
                # Item 2 is the title windows had before 2026-11-04 (role + full session id): a window opened
                # before an update keeps it, and must still be found rather than duplicated.
                script = self.FOCUS_SCRIPT.replace('if tty of terminalTab is item 1 of argv then',
                                                   'if ((custom title of terminalTab is item 1 of argv) or (custom title of terminalTab is item 2 of argv)) and ((processes of terminalTab) contains "screen") then')
                legacy = role_title(session['id']) + ' [' + session['id'] + ']'
                focused = subprocess.run(['/usr/bin/osascript', '-e', script, title, legacy],
                                         check=True, capture_output=True, text=True, timeout=30)
                if focused.stdout.strip() != 'focused':
                    from harness import control
                    color = control.session_window_color(session)   # its own window colour
                    colored = self._open_screen_view(directory, session['id'], color['rgb'])
                    # the new window's real colour, for the caller to record (agent_view.open_view)
                    shown = color if colored is not False else {'label': 'Not coloured (the terminal refused the colour)', 'hex': ''}
                    return {'mode': 'native', 'session_id': session['id'], 'window_color': {'label': shown['label'], 'hex': shown['hex']}}
                return {'mode': 'native', 'session_id': session['id']}
        terminal_tty = session.get("terminal_tty", "")
        if not terminal_tty and session.get("pid"):
            result = subprocess.run(["/bin/ps", "-p", str(int(session["pid"])), "-o", "tty="], capture_output=True, text=True, check=False)
            named = result.stdout.strip()
            if named and named != "??":
                terminal_tty = "/dev/" + named
        if not terminal_tty:
            raise ValueError("This agent's Terminal is unavailable. Its saved task remains on the board.")
        result = subprocess.run(["/usr/bin/osascript", "-e", self.FOCUS_SCRIPT, terminal_tty], capture_output=True, text=True, check=True)
        if result.stdout.strip() != "focused":
            raise ValueError("This agent's existing Terminal window is no longer open.")
        return {"mode": "native", "session_id": session["id"]}

    # Typing and the read-only screen from Mission Control (agent_view). The agent lives in a GNU screen
    # session whose socket folder belongs to the PROJECT, so these two calls need the project root; the
    # tmux host on Linux finds its sessions by name alone. agent_view passes `root` only to a host that
    # sets this flag.
    session_scoped_to_project = True

    def uses_browser_view(self) -> bool:
        """View agent shows the read-only screen in Mission Control instead of raising a Terminal window
        when the app runs headless (private test walks); otherwise the Terminal window stays as it was."""
        return os.environ.get(HEADLESS_ENVIRONMENT) == '1'

    _SCREEN_GONE = "This agent's live terminal is unavailable. Input was not sent."

    def _screen_command(self, session_id, root, *command, timeout=10):
        """Run one screen command against a live managed session; ValueError (plain words) when it cannot be."""
        if root is None:
            raise ValueError(self._SCREEN_GONE)
        from harness.project_context import project_context
        directory = project_context(root).storage_path('control', 'terminal-sockets')
        name = self._live_screen_name(directory, session_id)
        if not name:
            raise ValueError(self._SCREEN_GONE)
        try:
            # -p 0: a detached session has no current window, so -X needs the window named.
            result = subprocess.run(['/usr/bin/screen', '-S', name, '-p', '0', '-X', *command],
                                    env={**os.environ, 'SCREENDIR': str(directory)},
                                    capture_output=True, timeout=timeout, check=False)
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            raise ValueError(self._SCREEN_GONE) from error
        if result.returncode:
            raise ValueError(self._SCREEN_GONE)
        return directory

    def input_session(self, session_id: str, data: bytes, *, root=None) -> None:
        """Send data as raw keystrokes to the live screen session for session_id located under root; the
        effect is none returned."""
        # `stuff` takes its argument as raw bytes (no escape processing), so arrow keys, paste, Enter and
        # Ctrl+C arrive exactly as typed. A NUL byte cannot travel in a command line and is refused.
        if b'\x00' in data:
            raise ValueError("This key cannot be sent to the agent from here. Input was not sent.")
        self._screen_command(session_id, root, 'stuff', data)

    def capture_session(self, session_id: str, *, root=None) -> dict:
        """Capture the current screen contents of the live session for session_id under root; return a dict
        with the screen text, size and cursor position."""
        import tempfile
        if root is None:
            raise ValueError("This agent's live terminal is unavailable.")
        from harness.project_context import project_context
        directory = project_context(root).storage_path('control', 'terminal-sockets')
        if not directory.is_dir():
            raise ValueError("This agent's live terminal is unavailable.")
        descriptor, temporary = tempfile.mkstemp(prefix='view-', suffix='.txt', dir=str(directory))
        os.close(descriptor)
        path = Path(temporary)
        try:
            path.unlink()
            self._screen_command(session_id, root, 'hardcopy', temporary)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not (path.exists() and path.stat().st_size):
                time.sleep(0.05)
            if not path.exists():
                raise ValueError("This agent's live terminal is unavailable.")
            time.sleep(0.05)
            screen = path.read_text(encoding='utf-8', errors='replace')
        finally:
            try:
                path.unlink()
            except OSError:
                pass
        lines = screen.split('\n')
        if lines and lines[-1] == '':
            lines.pop()
        last = max((index for index, line in enumerate(lines) if line.strip()), default=0)
        return {'screen': screen, 'cols': max([80] + [len(line) for line in lines]),
                'rows': max(24, len(lines)), 'cursor_x': len(lines[last]) if lines else 0, 'cursor_y': last}

    DISMISS_SCRIPT = r'''on run argv
 set targetTTY to item 1 of argv
 tell application "Terminal"
  set targetId to missing value
  repeat with terminalWindow in windows
   repeat with terminalTab in tabs of terminalWindow
    try
     if tty of terminalTab is targetTTY then set targetId to id of terminalWindow
    end try
   end repeat
  end repeat
  if targetId is missing value then return "no matching window"
  repeat 40 times
   if not (exists window id targetId) then return "already closed"
   set readyToClose to false
   try
    set readyToClose to not (busy of tab 1 of window id targetId)
   on error
    -- No tab left. When the shell exits, Terminal keeps the window but empties
    -- its tab collection, so every `busy` query errors from then on. The old
    -- code swallowed that error in a bare `try` and waited forever. No tab
    -- means nothing is running, which is exactly when closing is safe.
    set readyToClose to true
   end try
   if readyToClose then
    close window id targetId
    return "closed"
   end if
   delay 0.25
  end repeat
 end tell
 return "still busy; window left open"
end run'''

    def dismiss_current_session(self, stdin_fd: int = 0) -> None:
        """The occupant dismisses ITSELF; there is no session argument.

        The fd is how this platform names the surface it is sitting in, not a
        session identity — which is why it is a defaulted implementation detail
        and not part of the operation's shape. A required `stdin_fd` would
        encode "a session is a tty", true only on macOS.
        """
        if sys.platform != "darwin":
            return
        try:
            terminal_tty = os.ttyname(stdin_fd)
        except OSError:
            return
        try:
            subprocess.Popen(
                ["/usr/bin/osascript", "-e", self.DISMISS_SCRIPT, terminal_tty],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            pass


TERMINAL_HOST = _TerminalHost()


class AgentConfinementUnavailable(RuntimeError):
    """This platform cannot draw a write boundary around a managed agent; the launch must refuse."""


class _AgentConfinement:
    """OS write confinement around a WHOLE managed CLI process (macOS Seatbelt).

    Codex confines its own writes; Claude Code cannot be asked to (its
    prompts are its boundary, and an unattended agent must not stop at
    prompts; its built-in sandbox has no network-only off switch, and inside
    it the board worker on 127.0.0.1 and ssh to the test host are
    unreachable — proven live 2026-09-23). So the harness draws the boundary
    with the primitive the git broker already uses: everything allowed except
    writes, writes allowed only inside the granted roots plus what the CLI
    itself needs to function. Reads and network are not confined, exactly as
    for Codex, and the Help text says so.
    """

    def cli_state_paths(self, home, claude_config_dir=None) -> list[str]:
        """What Claude Code writes to run at all, independent of any project."""
        home = Path(home).expanduser()
        config_dir = Path(claude_config_dir).expanduser() if claude_config_dir else home / ".claude"
        return [
            str(config_dir), str(home / ".claude.json"), str(home / ".cache"), str(home / ".npm"),
            str(home / "Library" / "Caches"), str(home / "Library" / "Logs"),
        ]

    def temp_paths(self) -> list[str]:
        """Temp space the CLI and its tools use. `TMPDIR` is added by the facade, validated."""
        return ["/private/tmp", "/private/var/folders"]

    def available(self) -> bool:
        """Return whether sandbox-exec is present on this machine so agent confinement can be enforced."""
        return Path("/usr/bin/sandbox-exec").is_file()

    @staticmethod
    def _real(path) -> str:
        """Return the fully expanded and resolved absolute form of path."""
        return str(Path(path).expanduser().resolve())

    @staticmethod
    def _quote(path: str) -> str:
        """Return path with backslashes and double quotes escaped for embedding in a Seatbelt profile literal."""
        return path.replace("\\", "\\\\").replace('"', '\\"')

    def login_file_paths(self, home, claude_config_dir=None) -> list[str]:
        """The owner's Claude login files: the default config folder's, and any relocated one's."""
        home = Path(home).expanduser()
        paths = [str(home / ".claude" / ".credentials.json")]
        if claude_config_dir:
            paths.append(str(Path(claude_config_dir).expanduser() / ".credentials.json"))
        return list(dict.fromkeys(paths))

    def read_guard(self, argv, protected: list[str], *, store) -> list[str]:
        """Run `argv` with every read and write it had before, except the protected files.

        For commands the harness itself runs outside any agent sandbox (ledger
        simulations in the worker). Writes are NOT confined here: this guard
        takes nothing away from the command except the owner's login.
        """
        if not self.available():
            raise AgentConfinementUnavailable("macOS sandbox-exec is missing; refusing to run the command without the login guard")
        lines = ["(version 1)", "(allow default)"]
        for path in protected:
            real = self._quote(self._real(path))
            lines.append(f'(deny file-read* (literal "{real}"))')
        profile = "\n".join(lines) + "\n"
        store = Path(store)
        store.mkdir(parents=True, exist_ok=True)
        keep_out_of_git(store)
        path = store / f"read-guard-{hashlib.sha256(profile.encode('utf-8')).hexdigest()[:16]}.sb"
        if not path.is_file() or path.read_text(encoding="utf-8") != profile:
            path.write_text(profile, encoding="utf-8")
        return ["/usr/bin/sandbox-exec", "-f", str(path), *list(argv)]

    def protected_read_paths(self, home, claude_config_dir=None) -> list[str]:
        """Managed agents authenticate with setup-tokens, never shared login."""
        return self.login_file_paths(home, claude_config_dir) + [str(Path(home).expanduser() / "Library" / "Keychains")]

    def profile(self, writable: list[str], protected_reads: list[str] | None = None,
                protected_writes: list[str] | None = None,
                denied_executables: list[str] | None = None) -> str:
        """Seatbelt: allow default, deny file-write*, allow file-write* only inside the grant;
        deny file-read* on the owner's login material; deny file-write* again on
        harness-owned storage inside the grant (F-1).

        Files the CLI writes NEXT TO its config (`~/.claude.json.backup`,
        `.lock` …) are matched by prefix. Seatbelt applies the LAST matching
        rule, so the protected-write denies come after every allow (proven
        live 2026-10-01: write, mkdir and rename inside the denied subpath of
        a granted root all refused).
        """
        lines = ["(version 1)", "(allow default)", "(deny file-write*)"]
        for path in protected_reads or []:
            real = self._real(path)
            lines.append(f'(deny file-read* (literal "{self._quote(real)}") (subpath "{self._quote(real)}"))')
        for path in writable:
            real = self._real(path)
            if Path(real).is_file() or real.endswith(".claude.json"):
                lines.append(f'(allow file-write* (literal "{self._quote(real)}") (regex #"^{self._quote(real)}[.]"))')
            else:
                lines.append(f'(allow file-write* (subpath "{self._quote(real)}"))')
        lines.append('(allow file-write* (subpath "/dev"))')
        for path in protected_writes or []:
            lines.append(f'(deny file-write* (subpath "{self._quote(self._real(path))}"))')
        for path in protected_reads or []:
            lines.append(f'(deny file-write* (literal "{self._quote(self._real(path))}") (subpath "{self._quote(self._real(path))}"))')
        if any(Path(path).name == "Keychains" for path in protected_reads or []):
            lines.append('(deny mach-lookup (global-name "com.apple.securityd") (global-name "com.apple.securityd.xpc") (global-name "com.apple.secd"))')
        for path in denied_executables or []:
            # The program cannot start at all: a refusal in milliseconds, not a hang.
            lines.append(f'(deny process-exec (literal "{self._quote(self._real(path))}"))')
        return "\n".join(lines) + "\n"

    confines_reads = False  # Seatbelt here confines writes and the login files only; a read of other files is not denied

    def wrap(self, argv, writable: list[str], *, store, protected_reads: list[str] | None = None,
             protected_writes: list[str] | None = None,
             denied_executables: list[str] | None = None, confine_reads: bool = False,
             read_roots: list[str] | None = None) -> list[str]:
        """The command to run so that `argv` can write only inside `writable` and never reads the protected paths.

        `confine_reads` / `read_roots` are accepted and ignored: read confinement is Linux-only (the Help says so)."""
        if not self.available():
            raise AgentConfinementUnavailable("macOS sandbox-exec is missing; refusing to launch the agent unconfined")
        profile = self.profile(writable, protected_reads, protected_writes, denied_executables)
        store = Path(store)
        store.mkdir(parents=True, exist_ok=True)
        keep_out_of_git(store)
        path = store / f"agent-sandbox-{hashlib.sha256(profile.encode('utf-8')).hexdigest()[:16]}.sb"
        if not path.is_file() or path.read_text(encoding="utf-8") != profile:
            path.write_text(profile, encoding="utf-8")
        return ["/usr/bin/sandbox-exec", "-f", str(path), *list(argv)]


AGENT_CONFINEMENT = _AgentConfinement()


def _loopback_url(host: str, port: str) -> str:
    """The URL a loopback or wildcard listener answers on; "" for anything else."""
    if not port.isdigit():
        return ""
    if host in ("127.0.0.1", "localhost", "*", "0.0.0.0", "[::]", "::"):
        return f"http://127.0.0.1:{int(port)}/"
    if host in ("[::1]", "::1"):
        return f"http://[::1]:{int(port)}/"
    return ""


class _ClaudeCredentials:
    uses_keychain = True

    def read_token(self, environment) -> str:
        """Return the Claude OAuth token from environment, falling back to the macOS Keychain when
        environment does not provide one directly."""
        token = environment.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip()
        if environment.get("HARNESS_CLAUDE_TOKEN_SOURCE") == "keychain":
            token = ""
        service = environment.get("HARNESS_CLAUDE_KEYCHAIN_SERVICE", "claude-cli-oauth")
        # An explicitly empty source disables Keychain access, including in tests.
        if not token and service and sys.platform == "darwin":
            try:
                result = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", service, "-w"],
                                        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
                                        timeout=float(environment.get("HARNESS_CLAUDE_AUTH_TIMEOUT_SECONDS", "45")))
                token = result.stdout.strip() if result.returncode == 0 else ""
            except (OSError, subprocess.SubprocessError):
                token = ""
        return token

    def instructions(self) -> str:
        """Return the plain-words instructions for the owner to create a new Claude setup token when login fails."""
        return ("Run claude setup-token in your own Terminal. Save the new token in the login Keychain item "
                "claude-cli-oauth using Keychain Access, then retry the agent. Unlock your login Keychain if needed. "
                "Do not run /login inside a harness agent.")


CLAUDE_CREDENTIALS = _ClaudeCredentials()
