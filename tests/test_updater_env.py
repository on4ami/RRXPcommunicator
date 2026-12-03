"""Regression: the in-app updater must start the new rrxp_gui.exe as a fresh
PyInstaller app (1.4.3 -> 1.4.4 failed with "Failed to load Python DLL")."""
import ast
import os
import unittest
from pathlib import Path
from unittest import mock

SRC = (Path(__file__).resolve().parent.parent / "rrxp_gui.py").read_text(encoding="utf-8-sig")


def _load_clean_child_env():
    tree = ast.parse(SRC)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_clean_child_env")
    ns = {"os": os}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "rrxp_gui.py", "exec"), ns)
    return ns["_clean_child_env"]


class UpdaterEnvironmentTests(unittest.TestCase):
    def test_pyinstaller_variables_removed(self):
        clean = _load_clean_child_env()
        fake = {"PATH": "C:/Windows", "_MEIPASS2": "C:/Temp/_MEI1", "_PYI_APPLICATION_HOME_DIR": "x",
                "_PYI_PARENT_PROCESS_LEVEL": "1", "USERPROFILE": "C:/Users/u"}
        with mock.patch.dict(os.environ, fake, clear=True):
            env = clean()
        self.assertEqual(env["PATH"], "C:/Windows")
        self.assertEqual(env["USERPROFILE"], "C:/Users/u")
        self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertFalse([k for k in env if k.startswith("_PYI_") or k.startswith("_MEIPASS")])

    def test_helper_started_with_clean_env(self):
        self.assertIn("env=_clean_child_env()", SRC)

    def test_applier_script_resets_environment_before_restart(self):
        script = SRC.split('_UPDATE_APPLIER = r"""', 1)[1].split('"""', 1)[0]
        reset = script.index("PYINSTALLER_RESET_ENVIRONMENT")
        self.assertIn("_PYI_*", script)
        self.assertLess(reset, script.index("Start-Process -FilePath (Join-Path $GuiTarget 'rrxp_gui.exe')"))


class UpdaterOneClickTests(unittest.TestCase):
    """1.4.7: one click installs and restarts; the old GUI cannot block the update."""

    def test_download_installs_automatically(self):
        self.assertIn("def download_update(self, auto_install=True):", SRC)
        self.assertIn("result = self.apply_update()", SRC)

    def test_old_gui_always_exits(self):
        self.assertIn("os._exit(0)", SRC)
        self.assertIn("target=self._exit_for_update", SRC)

    def test_applier_waits_for_old_processes(self):
        script = SRC.split('_UPDATE_APPLIER = r"""', 1)[1].split('"""', 1)[0]
        start = script.index("Start-Process -FilePath (Join-Path $GuiTarget 'rrxp_gui.exe')")
        self.assertLess(script.index("Wait-Process -Id $ParentPid -Timeout"), start)
        self.assertLess(script.index("msedgewebview2.exe"), start)

    def test_no_confirm_dialogs_for_update(self):
        html = (Path(__file__).resolve().parent.parent / "rrxp_gui.html").read_text(encoding="utf-8-sig")
        body = html.split("async function downloadUpdate()", 1)[1].split("async function chooseConsoleUpdatePath", 1)[0]
        self.assertNotIn("confirm(", body)


class EngineAfterUpdateTests(unittest.TestCase):
    """1.4.13: after an in-app update the engine stayed stopped, so the browser
    script install page (port 8765) could not be opened."""

    def test_applier_restarts_with_autostart(self):
        script = SRC.split('_UPDATE_APPLIER = r"""', 1)[1].split('"""', 1)[0]
        self.assertIn("[switch]$Autostart", script)
        self.assertIn("-ArgumentList '--autostart'", script)

    def test_autostart_passed_when_engine_runs(self):
        body = SRC.split("def apply_update(self):", 1)[1].split("def _exit_for_update", 1)[0]
        self.assertRegex(body, r'if self\.engine\.running\(\):\s+args\.append\("-Autostart"\)')

    def test_engine_pages_start_the_engine(self):
        self.assertIn("def open_engine_page(self, path=\"/\"):", SRC)
        html = (Path(__file__).resolve().parent.parent / "rrxp_gui.html").read_text(encoding="utf-8-sig")
        self.assertIn("API.open_engine_page(path)", html)


class UpdateCheckRetryTests(unittest.TestCase):
    """1.4.14: a failed check at start (no internet yet, rate limit) is retried."""

    def test_failed_check_is_retried(self):
        loop = SRC.split("def _update_check_loop(self):", 1)[1].split("def check_updates_now", 1)[0]
        self.assertIn('if self._update_state != "error":', loop)
        self.assertIn("self._closing.wait(", loop)

    def test_manual_check_in_tools(self):
        html = (Path(__file__).resolve().parent.parent / "rrxp_gui.html").read_text(encoding="utf-8-sig")
        self.assertIn("API.check_updates_now()", html)
        self.assertIn("def check_updates_now(self):", SRC)


if __name__ == "__main__":
    unittest.main()
