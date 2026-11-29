"""The board's history keeps its numbers after a crash, a lost state file or a cut-off line."""
import collections
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from harness import board, control, project_memory

CRASH = """
import os, sys
from pathlib import Path
from harness import board
real = os.replace
def die(source, target):
    if str(target).endswith('state.json'):
        os._exit(9)
    return real(source, target)
os.replace = die
with board.locked_state(Path(sys.argv[1])) as state:
    board._event(state, 'status_update', None, {'task': '', 'message': 'written just before the crash'})
"""


class BoardHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve() / "project"
        self.root.mkdir()
        control.initialize(self.root)
        board.snapshot(self.root)
        failures = mock.patch.object(project_memory, "log_sync_failure")
        self.memory_failures = failures.start()
        self.addCleanup(failures.stop)

    def write(self, message: str) -> int:
        with board.locked_state(self.root) as state:
            return board._event(state, "status_update", None, {"task": "", "message": message})["sequence"]

    def log(self) -> list[dict]:
        text = (board.board_dir(self.root) / "events.jsonl").read_text(encoding="utf-8")
        events = []
        for line in text.splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return events

    def assert_numbers_unique(self):
        counts = collections.Counter(event["sequence"] for event in self.log())
        self.assertEqual([number for number, count in counts.items() if count > 1], [])

    def notices(self) -> list[dict]:
        return [event for event in self.log() if event["kind"] == "board_state_behind_history"]

    def test_a_crash_between_the_history_and_the_state_repeats_no_number(self):
        self.write("before")
        crashed = subprocess.run([sys.executable, "-c", CRASH, str(self.root)], capture_output=True, text=True)
        self.assertEqual(crashed.returncode, 9, crashed.stderr)
        self.write("after restart")
        self.assert_numbers_unique()
        messages = [event.get("message") for event in self.log()]
        self.assertIn("written just before the crash", messages)
        self.assertIn("after restart", messages)
        self.assertEqual(len(self.notices()), 1)
        self.assertIn("were not recovered", self.notices()[0]["message"])
        self.write("and again")
        self.assertEqual(len(self.notices()), 1, "the notice is written once, not on every write")
        self.assert_numbers_unique()

    def test_a_lost_state_with_an_older_backup_continues_past_the_history(self):
        for index in range(70):
            self.write(f"event {index}")
        last = self.log()[-1]["sequence"]
        (board.board_dir(self.root) / "state.json").unlink()
        self.memory_failures.reset_mock()
        number = self.write("after losing state.json")
        self.assertGreater(number, last)
        self.write("one more")
        self.assert_numbers_unique()
        self.memory_failures.assert_not_called()

    def test_a_damaged_state_with_an_older_backup_continues_past_the_history(self):
        for index in range(70):
            self.write(f"event {index}")
        last = self.log()[-1]["sequence"]
        (board.board_dir(self.root) / "state.json").write_text("{cut", encoding="utf-8")
        self.assertGreater(self.write("after damage"), last)
        self.assert_numbers_unique()

    def test_a_reader_sees_the_corrected_numbers_and_writes_nothing(self):
        self.write("before")
        subprocess.run([sys.executable, "-c", CRASH, str(self.root)], capture_output=True)
        history = (board.board_dir(self.root) / "events.jsonl").read_bytes()
        seen = board.snapshot(self.root)
        self.assertNotIn("behind_history", seen)
        self.assertGreater(seen["next_event"], self.log()[-1]["sequence"])
        self.assertEqual((board.board_dir(self.root) / "events.jsonl").read_bytes(), history)

    def test_a_half_written_last_line_does_not_swallow_the_next_event(self):
        self.write("before")
        log = board.board_dir(self.root) / "events.jsonl"
        with log.open("ab") as stream:
            stream.write(b'{"sequence": 999, "kind": "cut')
        number = self.write("after the cut")
        self.assertEqual([event["message"] for event in self.log() if event["sequence"] == number], ["after the cut"])
        self.assert_numbers_unique()

    def test_the_last_number_is_found_when_one_line_is_longer_than_a_read(self):
        number = self.write("x" * (board.LOG_TAIL_BYTES * 2))
        self.assertEqual(board._log_last_sequence(board.board_dir(self.root) / "events.jsonl"), number)

    def _flushed_files(self, action) -> set:
        flushed = set()
        real = os.fsync

        def record(descriptor):
            flushed.add(os.fstat(descriptor).st_ino)
            real(descriptor)

        with mock.patch.object(os, "fsync", record):
            action()
        directory = board.board_dir(self.root)
        return {name for name in ("state.json", "events.jsonl") if (directory / name).stat().st_ino in flushed}

    def test_state_and_history_are_flushed_to_disk(self):
        self.assertEqual(self._flushed_files(lambda: self.write("flush")), {"state.json", "events.jsonl"})

    def test_a_write_refused_while_paused_is_flushed_too(self):
        with board.locked_state(self.root) as state:
            state["project_pause"] = {"status": "paused", "pause_id": "pause-1"}

        def refused():
            with self.assertRaises(board.ProjectPausedError):
                self.write("late")

        self.assertEqual(self._flushed_files(refused), {"state.json", "events.jsonl"})
        self.assert_numbers_unique()


if __name__ == "__main__":
    unittest.main()
