# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""The Help disclosure must match what the code actually does.

The reviewer proved by execution that the previous wording — "Changes are held
to your project folder. Writing is what the harness confines today." — was
FALSE: the managed Codex agent launches with sandbox_mode=danger-full-access and
wrote to a sibling directory outside the project root.

That claim predated the move into Help; the move carried it forward and gave it
a more prominent home. A false safety claim in user-facing copy is the exact
failure this product is named after, so it is pinned here rather than trusted to
stay true.

It happened again: the owner's 2026-11-27 rule gave every agent the whole home folder (`environment_folders`) and this
file went on pinning "cannot change files outside your project". The claim is now tied to the grant itself.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from harness import agent_confinement
from harness.project_manager_page import PAGE

ROOT = Path(__file__).resolve().parent.parent
RUNNER = (ROOT / "scripts" / "run_managed_agent.sh").read_text(encoding="utf-8")


def help_text() -> str:
    block = PAGE[PAGE.index("help-reach-title"):]
    block = block[:block.index("</section>")]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", block))


class ClaimTruthTests(unittest.TestCase):
    def test_writes_really_are_confined_at_the_launch_site(self):
        """The premise of the Help copy, pinned to the code that provides it."""
        self.assertIn("sandbox_mode=workspace-write", RUNNER)
        self.assertNotIn("danger-full-access", RUNNER,
                         "the sandbox is switched off again; the Help copy now "
                         "claims protection that does not exist")

    def test_the_harness_own_paths_are_granted_through_a_VALIDATED_list(self):
        """workspace-write alone blocks the sibling task workspace.

        The roots used to be interpolated raw. A reviewer showed that an adopted
        project can name a broad ancestor, or a symlink resolving to one, so they
        are now validated first and the launch refuses a grant that is too wide.
        """
        self.assertIn("sandbox_workspace_write.writable_roots", RUNNER)
        self.assertIn("agent_writable_roots", RUNNER,
                      "the roots must be validated, not interpolated raw")
        self.assertIn("writable_roots=${writable_roots_json}", RUNNER)
        self.assertNotIn('writable_roots=[\\"${data_root}\\"', RUNNER,
                         "the raw owner-supplied roots must not reach the sandbox flag")

    def test_the_sandbox_keeps_network_on_so_the_board_client_can_reach_the_worker(self):
        """2026-09-23: every Delivery poll was refused at the socket.

        workspace-write disables network for the agent's shell by default, and
        the board client is a shell command talking HTTP to 127.0.0.1. Proven
        with `codex exec` under the runner's exact settings: curl exit 7
        without the setting, 403 (reached) with it. Both launch lines — fresh
        and resume — must carry it, and write confinement must stay.
        """
        codex_lines = [line for line in RUNNER.splitlines() if "HARNESS_CODEX_BIN" in line and "launch_visible_cli" in line]
        self.assertEqual(len(codex_lines), 2, "a fresh launch and a resume launch")
        for line in codex_lines:
            # Both lines take the access flags from ONE array, so they cannot drift.
            self.assertIn('"${codex_access[@]}"', line, line)
        access = [line.strip() for line in RUNNER.splitlines() if line.strip().startswith("codex_access=(")]
        self.assertEqual(len(access), 2, "workspace-write by default; a permission profile when the board store sits inside the grant (F-1)")
        default, profile = access
        self.assertIn("sandbox_workspace_write.network_access=true", default)
        self.assertIn("sandbox_mode=workspace-write", default)
        self.assertIn("sandbox_workspace_write.writable_roots=${writable_roots_json}", default)
        # The profile form confines writes too, and keeps network on.
        self.assertIn('default_permissions="harness_agent"', profile)
        self.assertIn("permissions.harness_agent.filesystem=${codex_profile_table}", profile)
        self.assertIn("permissions.harness_agent.network.enabled=true", profile)

    def test_help_says_agents_can_write_the_home_folder_because_the_code_grants_it(self):
        self.assertIn(str(Path.home().resolve()), agent_confinement.environment_folders())
        self.assertIn("environment_folders()", RUNNER, "every agent launch takes that grant")
        text = help_text().lower()
        self.assertIn("can change files outside your project", text)
        self.assertIn("anywhere in your home folder", text)
        self.assertIn("the sandbox does not protect your files", text)
        self.assertNotIn("cannot change files outside your project", text)
        readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split()).lower()
        self.assertIn("they are not held to that folder", readme.replace("*", ""))
        self.assertNotIn("not to your other files", readme)
        self.assertNotIn("can write only to the project", readme)

    def test_the_safety_notice_does_not_say_agents_stay_in_the_chosen_folders(self):
        for text in (PAGE, (ROOT / "DISCLAIMER.md").read_text(encoding="utf-8")):
            flat = " ".join(text.split()).lower()
            self.assertIn("they are not limited to the folders you designate", flat)
            self.assertIn("including in your home folder", flat)
            self.assertNotIn("inside the folders you designate", flat)

    def test_help_names_what_the_operating_system_still_refuses(self):
        text = help_text().lower()
        self.assertIn("what the operating system still refuses", text)
        self.assertIn("own records", text)

    def test_help_STILL_says_reads_are_not_confined(self):
        """The half that is not fixed must not quietly disappear from the copy.

        Enforcing writes makes it tempting to write reassuring text. Codex has
        no read-scoping mode, so a reader who takes 'confined' to mean 'private'
        would be misled in the other direction.
        """
        text = help_text().lower()
        self.assertIn("can still read anything you can", text)
        self.assertIn("on macos, and for codex agents on any system", text)
        self.assertIn("claude and gemini agents on linux", text)
        self.assertNotIn("your home folder, other projects, ssh keys and tokens are not there", text)

    def test_help_still_credits_the_protection_that_DOES_exist(self):
        """Honest means accurate in both directions, not merely alarming."""
        text = help_text().lower()
        self.assertIn("own git work is sandboxed", text)
        self.assertIn("sandbox", text)

    def test_help_does_not_invite_discounting_the_present_risk(self):
        text = help_text().lower()
        self.assertIn("treat every agent as able to read, change and delete what you can", text)


class NoStaleNoticeTests(unittest.TestCase):
    def test_nothing_still_describes_a_mandatory_project_view_warning(self):
        """The reviewer's non-blocking finding: docs outliving the thing."""
        offenders = []
        for path in list(ROOT.glob("harness/*.py")) + list(ROOT.glob("docs/**/*.md")):
            body = path.read_text(encoding="utf-8", errors="ignore")
            if "disclosed on every" in body and "project view" in body:
                offenders.append(path.relative_to(ROOT).as_posix())
        self.assertEqual(offenders, [], f"stale description of the removed notice: {offenders}")


if __name__ == "__main__":
    unittest.main()
