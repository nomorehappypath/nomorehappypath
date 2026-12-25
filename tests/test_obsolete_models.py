# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Owner 2026-12-24/25: obsolete means the provider no longer accepts the model; Settings names the replacement; no project tile is marked.

"opus 5.5 is not obsolete" and "remove the red tiles completely": a model that still works is never named, and the Projects page
carries no obsolete marking at all. Settings is read through the real manager; the tile is read in a real headless browser.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from harness import global_settings, project_manager, project_registry as registry
from tests.mission_control_support import RenderedCase, empty_project_state

WORKING = {"delivery": {"provider": "claude", "model": "claude-opus-5-5[1m]", "effort": "high"},
           "reviewer": {"provider": "codex", "model": "gpt-6-sol", "effort": "high"},
           "cto": {"provider": "claude", "model": "sonnet", "effort": "low"}}
REFUSED = {**WORKING, "reviewer": {"provider": "codex", "model": "gpt-5.5", "effort": "high"}}


class SettingsNamesOnlyARefusedModelTests(unittest.TestCase):
    def test_settings_names_a_refused_model_and_never_one_that_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            manager = project_manager.ProjectManager(home, board_port=0)
            code = Path(tmp) / "code"
            code.mkdir()
            registry.activate(home, registry.register(home, "Open one", code, kind="scaffold")["id"])
            global_settings.initialize(home)
            self.assertEqual(manager.settings_payload()["obsolete_models"], [], "a new install names nothing")
            global_settings.update_agent_settings(home, WORKING)
            self.assertEqual(manager.settings_payload()["obsolete_models"], [], "Opus 5.5 and gpt-6-sol still work")
            global_settings.update_agent_settings(home, REFUSED)
            settings = manager.settings_payload()
            self.assertEqual([n for n in settings["notices"] if "no longer current" in n],
                             ["Reviewer: gpt-5.5 is no longer current. Choose gpt-6.2-sol instead."])
            self.assertEqual(global_settings.load(home)["agent_settings"], REFUSED, "the app never changes the saved choice itself")
            for row in manager.projects_payload()["projects"]:
                self.assertNotIn("obsolete_models", row, "the Projects list carries no obsolete marking")


BODY = r"""
await until(() => document.querySelectorAll('article.project').length >= 1);
const a = document.querySelector('article.project');
out.tile = {cls: a.className, marks: a.querySelectorAll('[data-obsolete-badge], [data-obsolete-notice]').length, text: a.textContent};
"""

SAVE = r"""
const box = () => { const n = document.querySelector('#settings-notices'); return n.hidden ? '' : n.textContent; };
const open = [...document.querySelectorAll('[data-page="settings"]')][0]; open.click();
await until(() => !document.querySelector('#settings-page').hidden && box().includes('gpt-5.5'));
out.before = box();
const saved = () => new Promise(done => { const seen = box(); document.querySelector('#settings-save').click();
  let n = 0; const t = setInterval(() => { if (++n > 20) { clearInterval(t); done(); } }, 100); });
await saved(); out.afterSave = box();
const res = await fetch('/api/settings').then(r => r.json());
const settings = res.agent_settings; settings.reviewer.model = 'gpt-6-sol';
const input = [...document.querySelectorAll('#settings-form input, #settings-form select')].find(e => e.value === 'gpt-5.5');
input.value = 'gpt-6-sol'; input.dispatchEvent(new Event('input', {bubbles: true})); input.dispatchEvent(new Event('change', {bubbles: true}));
await saved(); out.afterWorking = box();
"""


class NoTileIsMarkedInARealBrowserTests(RenderedCase):
    def test_a_refused_model_in_settings_leaves_the_project_tile_as_it_was(self):
        home = self.base / "home"
        url = self.manager_url(home)
        registry.activate(home, self.project(home, "Open one", empty_project_state())["id"])
        global_settings.initialize(home)
        global_settings.update_agent_settings(home, REFUSED)
        tile = self.run_probe(url, BODY)["tile"]
        self.assertNotIn("obsolete", tile["cls"]); self.assertEqual(tile["marks"], 0)
        self.assertNotIn("Obsolete", tile["text"]); self.assertNotIn("no longer current", tile["text"])

    def test_saving_settings_keeps_the_line_while_the_refused_model_stays_and_clears_it_after_a_working_one(self):
        """Review R1-1: the save answer dropped the line, so the page hid the only warning right after Save."""
        home = self.base / "home"
        url = self.manager_url(home)
        registry.activate(home, self.project(home, "Open one", empty_project_state())["id"])
        global_settings.initialize(home)
        global_settings.update_agent_settings(home, REFUSED)
        result = self.run_probe(url, SAVE)
        line = "Reviewer: gpt-5.5 is no longer current. Choose gpt-6.2-sol instead."
        self.assertIn(line, result["before"]); self.assertIn(line, result["afterSave"], "Save must not hide the line")
        self.assertEqual(global_settings.load(home)["agent_settings"]["reviewer"]["model"], "gpt-6-sol")
        self.assertNotIn("no longer current", result["afterWorking"])


if __name__ == "__main__":
    unittest.main()
