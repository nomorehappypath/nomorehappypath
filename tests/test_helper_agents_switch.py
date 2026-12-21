# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""The project's "Let the agents use helper agents" switch (owner 2026-12-21).

What is checked: the switch is on until the owner turns it off; the builder's poll and the reviewer's brief say so
with the rule to follow; the page's own route saves it; and the two cards point at a chapter that holds the rules.
"""
from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from harness import board, board_viewer, reference_chapters, review_brief
from tests.environment_support import require_loopback
from tests.test_requirements_contract import context, delivery_with_direction


class WhatTheAgentsAreToldTests(unittest.TestCase):
    def setUp(self):
        """A plain board with one builder on one task."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = context(Path(self._tmp.name))
        self.agent = delivery_with_direction(self.root, "HELPERS-TASK")
        with board.locked_state(self.root) as state:   # a brief is only built for a task whose requirements were confirmed
            state["requirement_confirmations"]["HELPERS-TASK"] = {"text": "Final agreed requirements: build the thing.",
                                                                  "confirmed_at": board.now(), "version": 1}

    def _builder_is_told(self):
        """What the builder's own poll carries for its task."""
        polled = board.poll(self.root, self.agent["id"])
        tasks = {entry["task"]: entry for entry in polled["context_bundle"]["tasks"]}
        return tasks["HELPERS-TASK"]["helper_agents"]

    def _reviewer_is_told(self):
        """What a review brief for this task carries."""
        state = board.snapshot(self.root)
        return review_brief.build(self.root, state, {"id": "review-1", "task": "HELPERS-TASK", "test_scope": "full"})["helper_agents"]

    def test_helpers_are_on_until_the_owner_turns_them_off_and_both_agents_are_told_each_way(self):
        for told in (self._builder_is_told(), self._reviewer_is_told()):
            self.assertIs(told["on"], True)
            self.assertIn("helper-agents", told["open_reference"])
            self.assertIn("ON", told["rule"])
        board.set_project_helper_agents(self.root, False)
        for told in (self._builder_is_told(), self._reviewer_is_told()):
            self.assertIs(told["on"], False)
            self.assertIn("start no helper agent", told["rule"])
            self.assertNotIn("open_reference", told)
        board.set_project_helper_agents(self.root, True)
        self.assertIs(self._builder_is_told()["on"], True)

    def test_the_cto_is_never_handed_the_helper_rule(self):
        state = board.snapshot(self.root)
        bundle = board._agent_context_bundle(state, {"id": "cto-1", "role": "cto", "task": "HELPERS-TASK"})
        self.assertTrue(bundle["tasks"])
        self.assertTrue(all("helper_agents" not in entry for entry in bundle["tasks"]))

    def test_only_true_or_false_is_stored(self):
        with self.assertRaises(ValueError):
            board.set_project_helper_agents(self.root, "off")
        self.assertIs(board.project_helper_agents_state(board.snapshot(self.root))["on"], True)


class TheOwnersSwitchOnThePageTests(unittest.TestCase):
    def setUp(self):
        """The real page server on a free local port, over an empty project folder."""
        require_loopback()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), board_viewer.make_handler(self.root))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def _post(self, body):
        """Send the switch's own request; returns (status, answer)."""
        request = Request(f"{self.base}/api/helper-agents-switch", data=json.dumps(body).encode(), method="POST",
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())

    def test_the_page_route_saves_off_and_the_page_gets_it_back(self):
        status, stored = self._post({"on": False})
        self.assertEqual(status, 201)
        self.assertIs(stored["on"], False)
        self.assertIs(board.project_helper_agents_state(board.snapshot(self.root))["on"], False)
        with urlopen(f"{self.base}/api/board", timeout=5) as response:
            shown = json.loads(response.read())
        self.assertIs(shown["state"]["project_helper_agents"]["on"], False, "the page needs it to draw the box unticked after a reload")
        with self.assertRaises(HTTPError):
            self._post({"on": "no"})

    def test_the_page_draws_the_switch_and_says_what_it_costs(self):
        self.assertIn('id="helper-agents-switch"', board_viewer.PAGE)
        self.assertIn("usage limit", board_viewer.PAGE)
        self.assertIn("renderHelperAgentsSwitch(state);", board_viewer.PAGE)


class TheRulesTheAgentsReadTests(unittest.TestCase):
    def test_both_cards_point_at_a_chapter_that_holds_the_rules(self):
        for role in ("engineering", "qa"):
            self.assertEqual(reference_chapters.card_problems(role), [])
            pointers = [targets for _, text, targets in reference_chapters.card_rules(role) if "helper_agents.on" in text]
            self.assertEqual(pointers, [["helper-agents"]], role)
        chapter = reference_chapters.role_chapters("engineering")["helper-agents"]
        for needed in ("Helpers read and test; one agent writes", "When it is off", "start no helper agent",
                       "Helper check:", "Helpers:", "You stay answerable", "never a reason to refuse"):
            self.assertIn(needed, chapter)
        self.assertNotIn("helper-agents", reference_chapters.role_chapters("cto"), "the CTO builds and reviews nothing")


if __name__ == "__main__":
    unittest.main()
