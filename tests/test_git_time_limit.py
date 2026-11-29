"""A Git command that never answers is stopped, says so, and leaves the board usable."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from harness import accepted_bytes, board, control, git_broker, git_process, platform_support, project_memory
from harness.project_context import ProjectContext

GIT = "/usr/bin/git"


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A killed process whose parent is gone may linger as a zombie for a moment.
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


class _Fixture(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve() / "project"
        self.root.mkdir()
        for arguments in (["init", "-q", "-b", "main"],
                          ["-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "-q", "--allow-empty", "-m", "start"]):
            subprocess.run([GIT, *arguments], cwd=self.root, check=True)
        limit = mock.patch.object(git_process, "GIT_TIMEOUT_SECONDS", 3)
        limit.start()
        self.addCleanup(limit.stop)

    def hanging_git(self) -> Path:
        """A ``git`` that hangs while a helper of its own holds the output open."""
        folder = self.root / ".git" / "hanging"
        folder.mkdir(exist_ok=True)
        self.helper_pid = self.root / ".git" / "helper.pid"
        script = folder / "git"
        # The helper leaves the command's process group, as Git does under bubblewrap.
        helper = (f"import os, time; os.setsid(); open({str(self.helper_pid)!r}, 'w').write(str(os.getpid())); "
                  "time.sleep(60)")
        script.write_text(f'#!/bin/sh\n"{sys.executable}" -c "{helper}" &\nsleep 60\n', encoding="utf-8")
        script.chmod(0o755)
        return script

    def make_real_git_hang(self) -> None:
        """Make the real Git wait for ever, confined or not: its settings include a pipe nobody writes to."""
        pipe = self.root / ".git" / "never-written"
        os.mkfifo(pipe)
        config = self.root / ".git" / "config"
        before = config.read_bytes()
        config.write_bytes(before + f"[include]\n\tpath = {pipe}\n".encode())
        self.answer_again = lambda: config.write_bytes(before)
        self.addCleanup(self.answer_again)

    def running_commands(self) -> list[str]:
        listed = subprocess.run(["ps", "-axww", "-o", "stat=,command="], capture_output=True, text=True).stdout
        return [line for line in listed.splitlines()
                if self.temporary.name.split("/")[-1] in line and not line.lstrip().startswith("Z")]

    def assert_stopped_in_time(self, started: float):
        self.assertLess(time.monotonic() - started, 3 + git_process.GIT_DRAIN_SECONDS + 5)


class RunnerTests(_Fixture):
    def test_the_whole_command_tree_is_stopped_even_when_a_helper_holds_the_output(self):
        script = self.hanging_git()
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            git_process.bounded([str(script), "status"], cwd=self.root, capture_output=True, timeout=3)
        self.assert_stopped_in_time(started)
        pid = int(self.helper_pid.read_text())
        for _ in range(50):
            if not alive(pid):
                break
            time.sleep(0.1)
        self.assertFalse(alive(pid), "the helper outlived the stopped command")

    def test_the_standard_runner_names_the_command(self):
        script = self.hanging_git()
        environment = {**os.environ, "PATH": f"{script.parent}{os.pathsep}{os.environ['PATH']}"}
        started = time.monotonic()
        with self.assertRaisesRegex(git_process.GitTimeout, r"git rev-parse HEAD did not finish within 3 seconds"):
            git_process.run(["git", "rev-parse", "HEAD"], cwd=self.root, env=environment, capture_output=True, text=True)
        self.assert_stopped_in_time(started)

    def test_a_caller_with_its_own_limit_still_gets_the_usual_error(self):
        script = self.hanging_git()
        environment = {**os.environ, "PATH": f"{script.parent}{os.pathsep}{os.environ['PATH']}"}
        with self.assertRaises(subprocess.TimeoutExpired):
            git_process.run(["git", "status"], cwd=self.root, env=environment, capture_output=True, timeout=1)

    def test_the_accepted_bytes_runner_is_bounded(self):
        script = self.hanging_git()
        with mock.patch.dict(os.environ, {"PATH": f"{script.parent}{os.pathsep}{os.environ['PATH']}"}):
            started = time.monotonic()
            with self.assertRaises(git_process.GitTimeout):
                accepted_bytes.tree_entry(self.root, "HEAD", "a.txt")
        self.assert_stopped_in_time(started)

    def test_a_timeout_while_folding_or_resuming_is_not_a_verdict(self):
        manifest = {"entries": []}
        request = {"integrated_commit": "a" * 40, "accepted_byte_manifest": manifest,
                   "task": "T", "evidence_reuse_identity": {"version": 1}}
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(board, "_git_review_artifact", return_value={"base_commit": "b" * 40}), \
                mock.patch.object(git_process, "run", return_value=done), \
                mock.patch.object(accepted_bytes, "verify_entries", side_effect=git_process.GitTimeout("stopped")):
            with self.assertRaises(git_process.GitTimeout):
                board._evidence_reuse_checks(self.root, {"task_workspaces": {}}, request)


class TaskStartTests(_Fixture):
    def setUp(self):
        super().setUp()
        # The project-memory refresh after a board write has its own, already existing, Git limit.
        brief = mock.patch.object(project_memory, "BRIEF_MAP_SECONDS", 1)
        brief.start()
        self.addCleanup(brief.stop)
        control.initialize(self.root)
        board.snapshot(self.root)
        session = control.create(self.root, "codex_delivery")
        self.agent = board.register(self.root, "development", board.AWAITING_OWNER_DIRECTION,
                                    vendor="OpenAI", session_id=session["id"])["id"]
        board.record_owner_direction(self.root, session["id"], "OWNER DIRECTION - say hello")

    def board_answers(self):
        probe = ("import sys; from pathlib import Path; from harness import board\n"
                 "root = Path(sys.argv[1]); board.snapshot(root)\n"
                 "with board.locked_state(root) as state: pass")
        subprocess.run([sys.executable, "-c", probe, str(self.root)], check=True, timeout=30)

    def assert_nothing_left_running(self):
        for _ in range(50):
            if not self.running_commands():
                return
            time.sleep(0.1)
        self.assertEqual(self.running_commands(), [])

    def test_a_hung_start_fails_by_name_and_the_board_stays_usable(self):
        self.make_real_git_hang()
        started = time.monotonic()
        with self.assertRaisesRegex(git_process.GitTimeout, "did not finish within 3 seconds"):
            board.begin_task(self.root, self.agent, "hello-app")
        self.assert_stopped_in_time(started)
        self.assert_nothing_left_running()
        self.board_answers()
        state = board.snapshot(self.root)
        events = [event for event in state["events"] if event["kind"] == "git_timed_out"]
        self.assertEqual(len(events), 1)
        self.assertIn("did not finish", events[0]["message"])
        self.assertNotIn("broker_refusal", state["agents"][self.agent])
        self.answer_again()
        board.begin_task(self.root, self.agent, "hello-app")
        self.assertIn("hello-app", board.snapshot(self.root)["task_workspaces"])

    def test_the_confined_broker_git_is_stopped_too(self):
        self.make_real_git_hang()
        context = ProjectContext(self.root, self.root.parent / "data", self.root.parent / "workspaces")
        broker = git_broker.GitBroker(context, state_loader=dict)
        started = time.monotonic()
        with self.assertRaisesRegex(git_broker.BrokerTimeout, "git rev-parse --show-toplevel did not finish"):
            broker._run_git(["rev-parse", "--show-toplevel"], cwd=self.root, writable=[self.root])
        self.assert_stopped_in_time(started)
        self.assert_nothing_left_running()

    def test_a_start_stopped_after_the_branch_was_made_starts_again(self):
        real = git_broker.GitBroker._run_git

        def add_then_stop(broker, arguments, **options):
            result = real(broker, arguments, **options)
            if list(arguments[:2]) == ["worktree", "add"]:
                raise git_broker.BrokerTimeout("git worktree add did not finish within 3 seconds")
            return result

        with mock.patch.object(git_broker.GitBroker, "_run_git", add_then_stop):
            with self.assertRaises(git_process.GitTimeout):
                board.begin_task(self.root, self.agent, "hello-app")
        board.begin_task(self.root, self.agent, "hello-app")
        self.assertIn("hello-app", board.snapshot(self.root)["task_workspaces"])


if __name__ == "__main__":
    unittest.main()
