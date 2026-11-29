"""A system that is neither macOS nor Linux is told so, and nothing crashes."""
import json
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from harness import platform_support, project_manager
from harness.platform_support import defaults
from tests.environment_support import require_loopback


class UnsupportedPlatformTests(unittest.TestCase):
    def test_readiness_says_no_by_name(self):
        for name in ("win32", "cygwin", "freebsd14"):
            with self.subTest(name), mock.patch("sys.platform", name):
                problem = platform_support.launch_problem()
                self.assertIn("macOS and Linux only", problem)
                self.assertIn(name, problem)

    def test_macos_is_still_ready(self):
        with mock.patch("sys.platform", "darwin"):
            self.assertEqual(platform_support.launch_problem(), "")

    def test_the_folder_picker_refuses_without_crashing(self):
        with mock.patch.object(defaults, "os", types.SimpleNamespace()):
            with self.assertRaises(defaults.UnsupportedPlatformOperation):
                defaults.FOLDER_CHOOSER.choose("x")

    def test_the_projects_page_data_and_browse_answer_without_uname(self):
        require_loopback()
        with tempfile.TemporaryDirectory() as temporary:
            manager = project_manager.ProjectManager(Path(temporary))
            with mock.patch.object(project_manager, "os", _WithoutUname()):
                self.assertFalse(project_manager.native_folder_selection_available())
                self.assertFalse(manager.projects_payload()["native_folder_picker"])
                server = ThreadingHTTPServer(("127.0.0.1", 0), project_manager.make_handler(manager))
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    request = Request(f"http://127.0.0.1:{server.server_address[1]}/api/folders/browse", method="POST",
                                      data=b'{"purpose": "project_root"}', headers={"Content-Type": "application/json"})
                    with self.assertRaises(HTTPError) as caught:
                        urlopen(request, timeout=5)
                    self.assertEqual(caught.exception.code, 400)
                    self.assertIn("type the full path", json.loads(caught.exception.read())["error"])
                finally:
                    server.shutdown()
                    server.server_close()


class _WithoutUname:
    """The os module as a system without os.uname has it."""

    def __getattr__(self, name):
        if name == "uname":
            raise AttributeError(name)
        import os
        return getattr(os, name)


if __name__ == "__main__":
    unittest.main()
