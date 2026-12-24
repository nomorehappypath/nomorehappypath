# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Owner 2026-12-24: a project that uses an obsolete model turns its tile red and says which model to change to.

The Projects list and Settings are read through the real manager; the tile is read in a real headless browser.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from harness import global_settings, project_manager, project_registry as registry
from tests.mission_control_support import RenderedCase, empty_project_state

OLD = {"delivery": {"provider": "claude", "model": "claude-opus-5-5[1m]", "effort": "high"},
       "reviewer": {"provider": "codex", "model": "gpt-6-sol", "effort": "high"},
       "cto": {"provider": "claude", "model": "sonnet", "effort": "low"}}
CURRENT = {"delivery": {"provider": "claude", "model": "claude-opus-5-6[1m]", "effort": "high"},
           "reviewer": {"provider": "codex", "model": "gpt-6.2-sol", "effort": "high"},
           "cto": {"provider": "claude", "model": "sonnet", "effort": "low"}}


class TheProjectsListSaysWhichModelIsObsoleteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name) / "home"
        self.manager = project_manager.ProjectManager(self.home, board_port=0)
        self.entries = {}
        for name in ("Open one", "Closed one"):
            code = Path(self._tmp.name) / name.replace(" ", "-")
            code.mkdir()
            self.entries[name] = registry.register(self.home, name, code, kind="scaffold")
        registry.activate(self.home, self.entries["Open one"]["id"])

    def rows(self):
        return {row["name"]: row for row in self.manager.projects_payload()["projects"]}

    def test_old_models_in_settings_mark_the_open_project_only_and_current_ones_mark_nothing(self):
        global_settings.initialize(self.home)
        global_settings.update_agent_settings(self.home, OLD)
        rows = self.rows()
        self.assertEqual(rows["Open one"]["obsolete_models"], [
            {"where": "Builder (Settings)", "model": "claude-opus-5-5[1m]", "replacement": "claude-opus-5-6[1m]"},
            {"where": "Reviewer (Settings)", "model": "gpt-6-sol", "replacement": "gpt-6.2-sol"}])
        self.assertEqual(rows["Closed one"]["obsolete_models"], [], "a project that is not open is not read and not marked")
        self.assertTrue(rows["Open one"]["health"]["ok"], "an obsolete model is a notice, not a broken project")
        settings = self.manager.settings_payload()
        self.assertIn("Builder: claude-opus-5-5[1m] is no longer current. Choose claude-opus-5-6[1m] instead.", settings["notices"])
        self.assertEqual(global_settings.load(self.home)["agent_settings"], OLD, "the app never changes the saved choice itself")
        global_settings.update_agent_settings(self.home, CURRENT)
        self.assertEqual(self.rows()["Open one"]["obsolete_models"], [])
        self.assertEqual(self.manager.settings_payload()["obsolete_models"], [])

    def test_a_new_install_marks_nothing(self):
        global_settings.initialize(self.home)
        self.assertEqual(self.rows()["Open one"]["obsolete_models"], [])


BODY = r"""
await until(() => document.querySelectorAll('article.project').length >= 2);
const text = node => node ? node.textContent.replace(/\s+/g, ' ').trim() : '';
const tile = name => [...document.querySelectorAll('article.project')].find(a => text(a.querySelector('h3')) === name);
const read = name => { const a = tile(name); const n = a.querySelector('[data-obsolete-notice]');
  return {red: a.classList.contains('obsolete-model'), border: getComputedStyle(a).borderTopColor, badge: text(a.querySelector('[data-obsolete-badge]')),
          notice: text(n), shown: !!n && n.getBoundingClientRect().height > 0, items: n ? [...n.querySelectorAll('li')].map(text) : []}; };
out.open = read('Open one'); out.closed = read('Closed one');
out.lowContrast = lowContrast(['.obsolete-notice', '.obsolete-notice strong', '.obsolete-notice li']);
tile('Open one').querySelector('[data-obsolete-settings]').click();
await until(() => !document.querySelector('#settings-page').hidden && document.querySelector('#settings-notices') && !document.querySelector('#settings-notices').hidden);
out.settings = {shown: !document.querySelector('#settings-page').hidden, notices: text(document.querySelector('#settings-notices'))};
"""


class TheTileTurnsRedInARealBrowserTests(RenderedCase):
    def page(self, settings):
        home = self.base / "home"
        url = self.manager_url(home)
        entries = {name: self.project(home, name, empty_project_state()) for name in ("Open one", "Closed one")}
        registry.activate(home, entries["Open one"]["id"])
        global_settings.initialize(home)
        global_settings.update_agent_settings(home, settings)
        return self.run_probe(url, BODY)

    def test_old_models_turn_the_open_tile_red_with_a_notice_that_names_the_change_and_opens_settings(self):
        result = self.page(OLD)
        self.assertTrue(result["open"]["red"]); self.assertTrue(result["open"]["shown"])
        self.assertEqual(result["open"]["border"], "rgb(224, 100, 87)")
        self.assertEqual(result["open"]["badge"], "Obsolete model")
        self.assertIn("This project uses models that are no longer current.", result["open"]["notice"])
        self.assertEqual(result["open"]["items"], ["Builder (Settings): claude-opus-5-5[1m] — use claude-opus-5-6[1m] instead.",
                                                   "Reviewer (Settings): gpt-6-sol — use gpt-6.2-sol instead."])
        self.assertFalse(result["closed"]["red"]); self.assertEqual(result["closed"]["notice"], "")
        self.assertEqual(result["lowContrast"], [])
        self.assertTrue(result["settings"]["shown"])
        self.assertIn("Reviewer: gpt-6-sol is no longer current. Choose gpt-6.2-sol instead.", result["settings"]["notices"])


class TheTileStaysAsItWasWithCurrentModelsTests(RenderedCase):
    def test_current_models_show_no_red_tile_and_no_notice(self):
        home = self.base / "home"
        url = self.manager_url(home)
        entries = {name: self.project(home, name, empty_project_state()) for name in ("Open one", "Closed one")}
        registry.activate(home, entries["Open one"]["id"])
        global_settings.initialize(home)
        global_settings.update_agent_settings(home, CURRENT)
        result = self.run_probe(url, BODY.split("tile('Open one').querySelector('[data-obsolete-settings]')")[0])
        self.assertFalse(result["open"]["red"]); self.assertEqual(result["open"]["notice"], ""); self.assertEqual(result["open"]["badge"], "")


if __name__ == "__main__":
    unittest.main()
