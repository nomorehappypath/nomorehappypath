# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""A long certified run is not a stuck agent (task 2026-12-03_long-test-not-a-stall).

The owner's project, 2026-12-03: the Reviewer's command stopped waiting six minutes into its own hour-long run and was told
"busy"; its resent run queued behind itself; the CTO could not write a note to it; the harness paused the project.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock
from urllib.error import URLError

from harness import board, board_client, board_surface, certified_execution, control
from harness.board_surface import (
    ENDPOINT_ENV, PROTOCOL_ENV, PROTOCOL_VERSION, TOKEN_ENV, CommandGateway, SessionTokenAuthority, SurfaceProtocolError,
)
from harness.project_context import ProjectContext
from tests.environment_support import require_loopback


def command(gateway, token, nonce, arguments):
    return gateway.execute(token, {"protocol": PROTOCOL_VERSION, "nonce": nonce, "operation": arguments[0],
                                   "arguments": arguments, "artifacts": {}})


class LongRunOnTheBoardTests(unittest.TestCase):
    def setUp(self):
        require_loopback()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        code = base / "code"; code.mkdir()
        self.context = ProjectContext(code, base / "private-data", base / "workspaces")
        control.initialize(self.context)

    def session(self, kind, role, task):
        session = control.create(self.context, kind)
        authority = SessionTokenAuthority(self.context)
        authority.prepare(session["id"])
        control.attach(self.context, session["id"], os.getpid())
        agent = board.register(self.context, role, task, session_id=session["id"])
        token = authority.claim(session["id"], os.getpid())
        return session, agent, token, CommandGateway(self.context, authority)

    def inbox(self, session_id):
        return [item["text"] for item in control._read_state(self.context).get("inbox", {}).get(session_id, [])]

    def test_a_run_sent_again_is_answered_at_once_and_its_agent_is_told_when_it_ends(self):
        session, reviewer, token, gateway = self.session("claude_reviewer", "qa", "REVIEW_QUEUE")
        started, release, runs = threading.Event(), threading.Event(), []

        def fake_main(arguments):
            runs.append(arguments)
            started.set()
            self.assertTrue(release.wait(timeout=5))
            print(json.dumps({"operation": "execute-challenge"}))
            return 0

        first = []
        arguments = ["execute-challenge", "--agent", reviewer["id"], "--request", "review-1"]
        with mock.patch.object(board, "main", side_effect=fake_main):
            thread = threading.Thread(target=lambda: first.append(command(gateway, token, 1, arguments)))
            thread.start()
            self.assertTrue(started.wait(timeout=2))
            try:
                with self.assertRaises(SurfaceProtocolError) as refused:
                    command(gateway, token, 2, arguments)       # the agent stopped waiting and sent it again
            finally:
                release.set()
                thread.join(timeout=3)
        said = str(refused.exception)
        self.assertIn("still running on the board", said)
        self.assertIn("do not report blocked", said)
        self.assertNotIn("busy", said)
        self.assertEqual(len(runs), 1, "the resent command must not run the tests a second time behind the first")
        self.assertEqual(first[0]["result"]["operation"], "execute-challenge")
        told = self.inbox(session["id"])
        self.assertEqual(len(told), 1, told)
        self.assertIn("has ended on the board", told[0])
        self.assertIn("execute-challenge", told[0])
        with mock.patch.object(board, "main", side_effect=lambda a: (print(json.dumps({"operation": "again"})), 0)[1]):
            self.assertEqual(command(gateway, token, 3, arguments)["result"]["operation"], "again", "after the run ended the command is accepted again")

    def test_a_run_whose_agent_kept_waiting_ends_without_a_message(self):
        session, reviewer, token, gateway = self.session("claude_reviewer", "qa", "REVIEW_QUEUE")
        with mock.patch.object(board, "main", side_effect=lambda a: (print(json.dumps({"operation": "execute-challenge"})), 0)[1]):
            command(gateway, token, 1, ["execute-challenge", "--agent", reviewer["id"], "--request", "review-1"])
        self.assertEqual(self.inbox(session["id"]), [])

    def test_the_cto_writes_its_judgment_while_a_long_run_holds_the_queue(self):
        _, reviewer, reviewer_token, reviewer_gateway = self.session("claude_reviewer", "qa", "REVIEW_QUEUE")
        _, cto, cto_token, cto_gateway = self.session("claude_cto", "cto", "GLOBAL_MONITOR")
        started, release = threading.Event(), threading.Event()

        def fake_main(arguments):
            operation = next(name for name in ("execute-challenge", "cto-disposition", "owner-action", "deliverable-waived") if name in arguments)
            if operation == "execute-challenge":
                started.set()
                self.assertTrue(release.wait(timeout=5))
            print(json.dumps({"operation": operation}))
            return 0

        with mock.patch.object(board, "main", side_effect=fake_main):
            thread = threading.Thread(target=lambda: command(
                reviewer_gateway, reviewer_token, 1, ["execute-challenge", "--agent", reviewer["id"], "--request", "review-1"]))
            thread.start()
            self.assertTrue(started.wait(timeout=2))
            try:
                answered = []
                for nonce, arguments in enumerate((
                        ["cto-disposition", "--agent", cto["id"], "--item", "all", "--outcome", "route", "--note", "Reviewer: your run is still going"],
                        ["owner-action", "--agent", cto["id"], "--title", "t", "--command", "c", "--why", "w"],
                        ["deliverable-waived", "--agent", cto["id"], "--task", "T", "--deliverable", "d", "--owner-message", "m", "--owner-words", "w"]), 10):
                    writer = threading.Thread(target=lambda a=arguments, n=nonce: answered.append(command(cto_gateway, cto_token, n, a)["result"]["operation"]))
                    writer.start()
                    writer.join(timeout=2)
                    self.assertFalse(writer.is_alive(), f"{arguments[0]} waited behind the Reviewer's run")
            finally:
                release.set()
                thread.join(timeout=3)
        self.assertEqual(answered, ["cto-disposition", "owner-action", "deliverable-waived"])


class TheAgentsOwnWaitTests(unittest.TestCase):
    environment = {TOKEN_ENV: "token", ENDPOINT_ENV: "http://127.0.0.1:9876", PROTOCOL_ENV: PROTOCOL_VERSION}

    def invoke(self, arguments):
        waits, errors = [], io.StringIO()

        def no_answer(request, timeout):
            waits.append(timeout)
            raise URLError("timed out")

        with mock.patch.dict(os.environ, self.environment, clear=False), mock.patch.object(board_client, "urlopen", side_effect=no_answer), \
                mock.patch.object(board_client.time, "sleep"), redirect_stdout(io.StringIO()), redirect_stderr(errors):
            code = board_client.invoke(arguments)
        return code, waits, errors.getvalue()

    def test_a_command_that_runs_tests_is_waited_for_as_long_as_the_tests_may_run(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = Path(folder) / "ledger.md"
            ledger.write_text("# ledger\n", encoding="utf-8")
            calls = {"execute-challenge": ["execute-challenge", "--agent", "a", "--request", "r"],
                     "request-review": ["request-review", "--agent", "a", "--ledger", str(ledger), "--summary", "s", "--unit-test-command", "python3 -m unittest"]}
            results = {operation: self.invoke(arguments) for operation, arguments in calls.items()}
        for operation, (code, waits, said) in results.items():
            self.assertEqual(code, 2)
            self.assertEqual(waits, [board_surface.LONG_COMMAND_CLIENT_SECONDS], operation)
            self.assertGreaterEqual(waits[0], certified_execution.TEST_COMMAND_SECONDS, "the wait is shorter than one allowed test command")
            self.assertIn("not lost", said)
            self.assertIn("do not report blocked", said)
            self.assertNotIn("busy", said, "a run in flight was called a busy board")

    def test_a_short_command_keeps_its_short_wait_and_its_words(self):
        code, waits, said = self.invoke(["status", "--agent", "a", "--note", "n"])
        self.assertEqual((code, waits), (2, [30]))
        self.assertIn("unavailable or temporarily busy", said)


if __name__ == "__main__":
    unittest.main()
