"""A task start that was cut short can be started again under the same name; nothing it left is deleted."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from harness import board, control, git_broker

GIT = "/usr/bin/git"
ACCENTED = "café menu.txt"
# Unsaved edits to tracked files that a text-mode replay would damage or drop.
EDITS = {ACCENTED: "après\n".encode("utf-8"), "windows.txt": b"one\r\ntwo\r\n", "latin1.txt": b"na\xefve\n",
         "plain.txt": b"changed\n"}

CHILD = """
import os, sys
from pathlib import Path
from harness import board, git_broker
root, agent, stop_after = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
if stop_after in ('add', 'drop-registration', 'unlock'):
    real = git_broker.GitBroker._run_git
    def run(broker, arguments, **options):
        result = real(broker, arguments, **options)
        words = list(arguments[:2])
        if words == {'add': ['worktree', 'add'], 'drop-registration': ['worktree', 'remove'],
                     'unlock': ['worktree', 'unlock']}[stop_after]:
            os._exit(9)
        return result
    git_broker.GitBroker._run_git = run
else:
    real_rename = os.rename
    def rename(source, target):
        real_rename(source, target)
        if '.set-aside-' in str(target):
            os._exit(9)
    os.rename = rename
board.begin_task(root, agent, 'hello-app')
"""


class InterruptedStartTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve() / "project"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        for name in EDITS:
            (self.root / name).write_bytes(b"base\n")
        self.git("add", "--", *EDITS)
        self.git("-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "-q", "-m", "start")
        for name, body in EDITS.items():
            (self.root / name).write_bytes(body)
        control.initialize(self.root)
        board.snapshot(self.root)
        session = control.create(self.root, "codex_delivery")
        self.agent = board.register(self.root, "development", board.AWAITING_OWNER_DIRECTION,
                                    vendor="OpenAI", session_id=session["id"])["id"]
        board.record_owner_direction(self.root, session["id"], "OWNER DIRECTION - say hello")

    def git(self, *arguments, cwd=None, check=True):
        return subprocess.run([GIT, *arguments], cwd=cwd or self.root, check=check, capture_output=True, text=True)

    def interrupted(self, stop_after: str = "add"):
        child = subprocess.run([sys.executable, "-c", CHILD, str(self.root), self.agent, stop_after],
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(child.returncode, 9, child.stderr)

    def leftover_folder(self) -> Path:
        listed = self.git("worktree", "list", "--porcelain").stdout
        return next(Path(line[9:]) for line in listed.splitlines()
                    if line.startswith("worktree ") and line.endswith("/hello-app"))

    def set_aside_branches(self) -> list[str]:
        return self.git("branch", "--list", "harness/set-aside/*", "--format=%(refname:short)").stdout.split()

    def start(self) -> Path:
        board.begin_task(self.root, self.agent, "hello-app")
        workspace = Path(board.snapshot(self.root)["task_workspaces"]["hello-app"])
        for name, body in EDITS.items():
            self.assertEqual((workspace / name).read_bytes(), body, name)
        return workspace

    def aside_folders(self, workspace: Path) -> list[Path]:
        return sorted(workspace.parent.glob("hello-app.set-aside-*"))

    def events(self, kind: str) -> list[dict]:
        return [event for event in board.snapshot(self.root)["events"] if event["kind"] == kind]

    def test_unsaved_changes_cross_byte_for_byte(self):
        self.start()

    def test_the_same_name_starts_again_and_the_leftover_is_kept(self):
        self.interrupted()
        leftover = self.leftover_folder()
        (leftover / "half-done.txt").write_text("keep me", encoding="utf-8")
        workspace = self.start()
        kept = self.aside_folders(workspace)
        self.assertEqual(len(kept), 1)
        self.assertEqual((kept[0] / "half-done.txt").read_text(encoding="utf-8"), "keep me")
        self.assertEqual(len(self.set_aside_branches()), 1)
        self.assertFalse((workspace / "half-done.txt").exists())
        self.assertEqual(len(self.events("interrupted_start_set_aside")), 1)

    def test_a_half_made_locked_work_folder_is_set_aside(self):
        self.interrupted()
        leftover = self.leftover_folder()
        (leftover / "plain.txt").unlink()
        self.git("worktree", "lock", "--reason", "initializing", str(leftover))
        workspace = self.start()
        self.assertEqual(len(self.aside_folders(workspace)), 1)

    def test_an_interruption_between_any_two_set_aside_steps_is_picked_up(self):
        for step in ("rename", "unlock", "drop-registration"):
            with self.subTest(step):
                self.setUp()
                self.interrupted()
                (self.leftover_folder() / "half-done.txt").write_text(step, encoding="utf-8")
                self.interrupted(step)
                workspace = self.start()
                kept = [folder for folder in self.aside_folders(workspace) if (folder / "half-done.txt").exists()]
                self.assertEqual([(folder / "half-done.txt").read_text(encoding="utf-8") for folder in kept], [step])

    def test_only_a_registration_left(self):
        self.interrupted()
        import shutil
        shutil.rmtree(self.leftover_folder())
        self.start()

    def test_only_a_branch_left(self):
        self.interrupted()
        self.git("worktree", "remove", "--force", str(self.leftover_folder()))
        self.start()
        self.assertEqual(len(self.set_aside_branches()), 1)

    def test_a_folder_whose_registration_is_gone_is_kept(self):
        self.interrupted()
        leftover = self.leftover_folder()
        marker = (leftover / ".git").read_text(encoding="utf-8").split(":", 1)[1].strip()
        import shutil
        shutil.rmtree(marker)
        workspace = self.start()
        self.assertEqual(len(self.aside_folders(workspace)), 1)

    def test_an_empty_folder_is_used(self):
        self.interrupted()
        leftover = self.leftover_folder()
        self.git("worktree", "remove", "--force", str(leftover))
        leftover.mkdir()
        self.assertEqual(self.start(), leftover)

    def test_a_failed_replay_can_be_started_again(self):
        real = git_broker.GitBroker._run_git

        def refuse_apply(broker, arguments, **options):
            if list(arguments[:1]) == ["apply"]:
                return subprocess.CompletedProcess(arguments, 1, b"", b"no space left on device")
            return real(broker, arguments, **options)

        with mock.patch.object(git_broker.GitBroker, "_run_git", refuse_apply):
            with self.assertRaisesRegex(git_broker.BrokerError, "no space left on device"):
                board.begin_task(self.root, self.agent, "hello-app")
        self.start()

    def test_a_failed_read_of_the_unsaved_changes_refuses_the_start(self):
        real = git_broker.GitBroker._run_git
        for failing in ("--name-only", "--binary"):
            def refuse_diff(broker, arguments, **options):
                if list(arguments[:1]) == ["diff"] and failing in arguments:
                    return subprocess.CompletedProcess(arguments, 128, b"", b"unreadable")
                return real(broker, arguments, **options)

            with self.subTest(failing), mock.patch.object(git_broker.GitBroker, "_run_git", refuse_diff):
                with self.assertRaisesRegex(git_broker.BrokerError, "unreadable"):
                    board.begin_task(self.root, self.agent, "hello-app")
        self.start()

    def assert_refused_untouched(self, reason: str, folder: Path):
        before = (self.git("for-each-ref").stdout, sorted(p.name for p in folder.parent.iterdir()),
                  sorted(p.name for p in folder.iterdir()) if folder.is_dir() else None)
        with self.assertRaisesRegex(git_broker.BrokerError, "already exists: .*" + reason):
            board.begin_task(self.root, self.agent, "hello-app")
        after = (self.git("for-each-ref").stdout, sorted(p.name for p in folder.parent.iterdir()),
                 sorted(p.name for p in folder.iterdir()) if folder.is_dir() else None)
        self.assertEqual(before, after)

    def test_a_branch_with_its_own_commits_is_refused(self):
        self.interrupted()
        leftover = self.leftover_folder()
        self.git("-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "-q", "--allow-empty", "-m", "work", cwd=leftover)
        self.assert_refused_untouched("has commits of its own", leftover)

    def test_a_branch_checked_out_elsewhere_is_refused(self):
        self.interrupted()
        leftover = self.leftover_folder()
        elsewhere = self.root.parent / "elsewhere"
        self.git("worktree", "move", str(leftover), str(elsewhere))
        leftover.mkdir()
        self.assert_refused_untouched("is checked out in", leftover)

    def test_a_folder_that_is_not_a_work_copy_is_refused(self):
        self.interrupted()
        leftover = self.leftover_folder()
        self.git("worktree", "remove", "--force", str(leftover))
        leftover.mkdir()
        (leftover / "mine.txt").write_text("mine", encoding="utf-8")
        self.assert_refused_untouched("not a work copy of this repository", leftover)

    def test_a_work_folder_on_another_branch_is_refused(self):
        self.interrupted()
        leftover = self.leftover_folder()
        self.git("switch", "-q", "-c", "something-else", cwd=leftover)
        self.assert_refused_untouched("work folder for something else", leftover)

    def test_what_the_board_records_is_refused(self):
        self.interrupted()
        leftover = self.leftover_folder()
        with board.locked_state(self.root) as state:
            state.setdefault("task_workspaces", {})["another-task"] = str(leftover)
        self.assert_refused_untouched("the board already records", leftover)


if __name__ == "__main__":
    unittest.main()
