"""
tests/test_installer.py
=======================
Unit tests for modules/installer.py.

All external calls (subprocess, detect_all_tools, detect_os) are mocked so
the test suite is fully self-contained and reproducible on any machine,
including Windows development machines where Linux package managers do not
exist.

Run with:
    python -m unittest tests.test_installer -v
"""

import sys
import os
import subprocess
import unittest
from unittest.mock import patch, MagicMock, call

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from modules.installer import (          # noqa: E402
    detect_os,
    get_install_command,
    get_install_plan,
    install_tool,
    verify_installation,
    generate_install_report,
    InstallPlanEntry,
    InstallResult,
    OSFamily,
    _INSTALL_DB,
    _WINDOWS_GUIDANCE,
)


# ===========================================================================
# Fixtures / helpers
# ===========================================================================

def _all_missing() -> dict:
    """Fake detect_all_tools result where every tool is NOT installed."""
    return {
        "python":    {"name": "Python",    "installed": True,  "version": "3.11.6", "path": "/usr/bin/python3", "error": None},
        "git":       {"name": "Git",       "installed": False, "version": None,     "path": None,              "error": "not found"},
        "ngspice":   {"name": "Ngspice",   "installed": False, "version": None,     "path": None,              "error": "not found"},
        "kicad":     {"name": "KiCad",     "installed": False, "version": None,     "path": None,              "error": "not found"},
        "verilator": {"name": "Verilator", "installed": False, "version": None,     "path": None,              "error": "not found"},
        "xschem":    {"name": "Xschem",    "installed": False, "version": None,     "path": None,              "error": "not found"},
        "make":      {"name": "Make",      "installed": False, "version": None,     "path": None,              "error": "not found"},
        "gcc":       {"name": "GCC",       "installed": False, "version": None,     "path": None,              "error": "not found"},
    }


def _all_present() -> dict:
    """Fake detect_all_tools result where every tool IS installed."""
    result = _all_missing()
    for key in result:
        result[key]["installed"] = True
        result[key]["version"]   = "1.0.0"
        result[key]["path"]      = f"/usr/bin/{key}"
    return result


def _partial(missing: list) -> dict:
    """All installed except the keys listed in *missing*."""
    result = _all_present()
    for key in missing:
        result[key]["installed"] = False
        result[key]["version"]   = None
        result[key]["path"]      = None
    return result


# ===========================================================================
# detect_os
# ===========================================================================

class TestDetectOS(unittest.TestCase):

    @patch("platform.system", return_value="Windows")
    def test_windows(self, _):
        self.assertEqual(detect_os(), OSFamily.WINDOWS)

    @patch("platform.system", return_value="Linux")
    @patch("builtins.open", unittest.mock.mock_open(read_data="ID=ubuntu\nVERSION_ID=22.04\n"))
    def test_ubuntu(self, _):
        self.assertEqual(detect_os(), OSFamily.UBUNTU)

    @patch("platform.system", return_value="Linux")
    @patch("builtins.open", unittest.mock.mock_open(read_data="ID=debian\nVERSION_ID=12\n"))
    def test_debian(self, _):
        self.assertEqual(detect_os(), OSFamily.DEBIAN)

    @patch("platform.system", return_value="Linux")
    @patch("builtins.open", unittest.mock.mock_open(read_data="ID=fedora\nVERSION_ID=39\n"))
    def test_fedora(self, _):
        self.assertEqual(detect_os(), OSFamily.FEDORA)

    @patch("platform.system", return_value="Linux")
    @patch("builtins.open", side_effect=OSError("no file"))
    def test_linux_no_os_release(self, _mock_open, _mock_sys):
        self.assertEqual(detect_os(), OSFamily.UNKNOWN)

    @patch("platform.system", return_value="Darwin")
    def test_macos_returns_unknown(self, _):
        self.assertEqual(detect_os(), OSFamily.UNKNOWN)


# ===========================================================================
# get_install_command
# ===========================================================================

class TestGetInstallCommand(unittest.TestCase):

    def test_ubuntu_git(self):
        cmd = get_install_command("git", os_family=OSFamily.UBUNTU)
        self.assertEqual(cmd, ["sudo", "apt", "install", "-y", "git"])

    def test_debian_ngspice(self):
        cmd = get_install_command("ngspice", os_family=OSFamily.DEBIAN)
        self.assertEqual(cmd, ["sudo", "apt", "install", "-y", "ngspice"])

    def test_fedora_gcc(self):
        cmd = get_install_command("gcc", os_family=OSFamily.FEDORA)
        self.assertEqual(cmd, ["sudo", "dnf", "install", "-y", "gcc"])

    def test_windows_returns_none(self):
        cmd = get_install_command("git", os_family=OSFamily.WINDOWS)
        self.assertIsNone(cmd)

    def test_unknown_os_returns_none(self):
        cmd = get_install_command("make", os_family=OSFamily.UNKNOWN)
        self.assertIsNone(cmd)

    def test_unknown_tool_returns_none(self):
        cmd = get_install_command("nonexistent_tool_xyz", os_family=OSFamily.UBUNTU)
        self.assertIsNone(cmd)

    def test_case_insensitive_tool_name(self):
        cmd = get_install_command("GIT", os_family=OSFamily.UBUNTU)
        self.assertEqual(cmd, ["sudo", "apt", "install", "-y", "git"])

    def test_all_known_tools_have_ubuntu_command(self):
        for tool_key in _INSTALL_DB:
            with self.subTest(tool=tool_key):
                cmd = get_install_command(tool_key, os_family=OSFamily.UBUNTU)
                self.assertIsNotNone(cmd)
                self.assertIsInstance(cmd, list)
                self.assertGreater(len(cmd), 0)

    def test_all_known_tools_have_fedora_command(self):
        for tool_key in _INSTALL_DB:
            with self.subTest(tool=tool_key):
                cmd = get_install_command(tool_key, os_family=OSFamily.FEDORA)
                self.assertIsNotNone(cmd)

    def test_all_known_tools_return_none_on_windows(self):
        for tool_key in _INSTALL_DB:
            with self.subTest(tool=tool_key):
                cmd = get_install_command(tool_key, os_family=OSFamily.WINDOWS)
                self.assertIsNone(cmd)


# ===========================================================================
# get_install_plan
# ===========================================================================

class TestGetInstallPlan(unittest.TestCase):

    @patch("modules.installer.detect_all_tools", return_value=_all_present())
    def test_empty_plan_when_all_installed(self, _):
        plan = get_install_plan(os_family=OSFamily.UBUNTU)
        self.assertEqual(plan, [])

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_plan_contains_all_missing_tools(self, _):
        plan = get_install_plan(os_family=OSFamily.UBUNTU)
        # python is never queued (not in _INSTALL_DB); all others are missing
        expected_keys = set(_INSTALL_DB.keys())
        plan_keys = {e.tool_key for e in plan}
        self.assertEqual(plan_keys, expected_keys)

    @patch("modules.installer.detect_all_tools", return_value=_partial(["ngspice", "kicad"]))
    def test_plan_contains_only_missing_tools(self, _):
        plan = get_install_plan(os_family=OSFamily.UBUNTU)
        plan_keys = {e.tool_key for e in plan}
        self.assertIn("ngspice", plan_keys)
        self.assertIn("kicad", plan_keys)
        self.assertNotIn("git", plan_keys)

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_ubuntu_plan_has_commands(self, _):
        plan = get_install_plan(os_family=OSFamily.UBUNTU)
        for entry in plan:
            with self.subTest(tool=entry.tool_key):
                self.assertIsNotNone(entry.command)
                self.assertIsInstance(entry.command, list)

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_windows_plan_has_guidance(self, _):
        plan = get_install_plan(os_family=OSFamily.WINDOWS)
        for entry in plan:
            with self.subTest(tool=entry.tool_key):
                self.assertIsNone(entry.command)
                self.assertIsNotNone(entry.guidance)

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_plan_entries_are_InstallPlanEntry(self, _):
        plan = get_install_plan(os_family=OSFamily.UBUNTU)
        for entry in plan:
            self.assertIsInstance(entry, InstallPlanEntry)

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_plan_entries_not_installed(self, _):
        plan = get_install_plan(os_family=OSFamily.UBUNTU)
        for entry in plan:
            self.assertFalse(entry.installed)


# ===========================================================================
# InstallPlanEntry
# ===========================================================================

class TestInstallPlanEntry(unittest.TestCase):

    def _make_entry(self, **kwargs):
        defaults = dict(
            tool_key="git", tool_name="Git", installed=False,
            command=["sudo", "apt", "install", "-y", "git"],
            guidance=None, os_family=OSFamily.UBUNTU
        )
        defaults.update(kwargs)
        return InstallPlanEntry(**defaults)

    def test_command_string(self):
        entry = self._make_entry()
        self.assertEqual(entry.command_string(), "sudo apt install -y git")

    def test_command_string_empty_when_no_command(self):
        entry = self._make_entry(command=None)
        self.assertEqual(entry.command_string(), "")

    def test_supported_true_with_command(self):
        entry = self._make_entry()
        self.assertTrue(entry.supported)

    def test_supported_true_with_guidance_only(self):
        entry = self._make_entry(command=None, guidance="Install from website")
        self.assertTrue(entry.supported)

    def test_supported_false_with_neither(self):
        entry = self._make_entry(command=None, guidance=None)
        self.assertFalse(entry.supported)


# ===========================================================================
# install_tool — dry run
# ===========================================================================

class TestInstallToolDryRun(unittest.TestCase):

    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["ngspice"]))
    def test_dry_run_does_not_call_subprocess(self, _mock_det, _mock_os):
        with patch("subprocess.run") as mock_proc:
            result = install_tool("ngspice", dry_run=True, os_family=OSFamily.UBUNTU)
            mock_proc.assert_not_called()
            self.assertTrue(result.dry_run)

    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["ngspice"]))
    def test_dry_run_stdout_contains_command(self, _mock_det, _mock_os):
        result = install_tool("ngspice", dry_run=True, os_family=OSFamily.UBUNTU)
        self.assertIn("DRY RUN", result.stdout)
        self.assertIn("ngspice", result.stdout)

    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["ngspice"]))
    def test_dry_run_success_is_false(self, _mock_det, _mock_os):
        """Dry run never claims success — it only previews."""
        result = install_tool("ngspice", dry_run=True, os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertTrue(result.dry_run)


# ===========================================================================
# install_tool — user cancellation
# ===========================================================================

class TestInstallToolCancellation(unittest.TestCase):

    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["gcc"]))
    def test_cancel_with_n(self, _mock_det, _mock_os):
        with patch("subprocess.run") as mock_proc:
            result = install_tool("gcc", confirm_callback=lambda _: "n",
                                  os_family=OSFamily.UBUNTU)
            mock_proc.assert_not_called()
            self.assertTrue(result.cancelled)
            self.assertFalse(result.success)

    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["gcc"]))
    def test_cancel_with_no(self, _mock_det, _mock_os):
        result = install_tool("gcc", confirm_callback=lambda _: "no",
                              os_family=OSFamily.UBUNTU)
        self.assertTrue(result.cancelled)

    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["gcc"]))
    def test_cancel_with_empty_string(self, _mock_det, _mock_os):
        result = install_tool("gcc", confirm_callback=lambda _: "",
                              os_family=OSFamily.UBUNTU)
        self.assertTrue(result.cancelled)

    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["gcc"]))
    def test_keyboard_interrupt_treated_as_cancel(self, _mock_det, _mock_os):
        def raise_interrupt(_):
            raise KeyboardInterrupt

        result = install_tool("gcc", confirm_callback=raise_interrupt,
                              os_family=OSFamily.UBUNTU)
        self.assertTrue(result.cancelled)


# ===========================================================================
# install_tool — Windows guidance
# ===========================================================================

class TestInstallToolWindows(unittest.TestCase):

    @patch("modules.installer.detect_all_tools", return_value=_partial(["ngspice"]))
    def test_windows_no_subprocess(self, _mock_det):
        with patch("subprocess.run") as mock_proc:
            result = install_tool("ngspice", os_family=OSFamily.WINDOWS)
            mock_proc.assert_not_called()

    @patch("modules.installer.detect_all_tools", return_value=_partial(["ngspice"]))
    def test_windows_error_contains_guidance(self, _mock_det):
        result = install_tool("ngspice", os_family=OSFamily.WINDOWS)
        self.assertIsNotNone(result.error)
        self.assertIn("Windows", result.error)
        self.assertFalse(result.success)
        self.assertFalse(result.cancelled)
        self.assertFalse(result.dry_run)

    @patch("modules.installer.detect_all_tools", return_value=_partial(["kicad"]))
    def test_windows_guidance_in_error_for_all_tools(self, _mock_det):
        for tool_key in _INSTALL_DB:
            with self.subTest(tool=tool_key):
                # Build a detection result with only this tool missing
                det = _all_present()
                det[tool_key]["installed"] = False
                with patch("modules.installer.detect_all_tools", return_value=det):
                    result = install_tool(tool_key, os_family=OSFamily.WINDOWS)
                self.assertFalse(result.success)
                self.assertIsNotNone(result.error)


# ===========================================================================
# install_tool — unsupported OS
# ===========================================================================

class TestInstallToolUnsupportedOS(unittest.TestCase):

    @patch("modules.installer.detect_all_tools", return_value=_partial(["make"]))
    def test_unsupported_os_returns_error(self, _mock_det):
        result = install_tool("make", os_family=OSFamily.UNKNOWN)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)
        self.assertIn("No installation command is available", result.error)

    @patch("modules.installer.detect_all_tools", return_value=_partial(["make"]))
    def test_unsupported_os_no_subprocess(self, _mock_det):
        with patch("subprocess.run") as mock_proc:
            install_tool("make", os_family=OSFamily.UNKNOWN)
            mock_proc.assert_not_called()


# ===========================================================================
# install_tool — unknown tool
# ===========================================================================

class TestInstallToolUnknown(unittest.TestCase):

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_unknown_tool_returns_error(self, _mock_det):
        result = install_tool("totally_fake_tool_xyz", os_family=OSFamily.UBUNTU)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)
        self.assertIn("recognised", result.error)


# ===========================================================================
# install_tool — already installed
# ===========================================================================

class TestInstallToolAlreadyInstalled(unittest.TestCase):

    @patch("modules.installer.detect_all_tools", return_value=_all_present())
    def test_already_installed_returns_success(self, _mock_det):
        result = install_tool("git", os_family=OSFamily.UBUNTU)
        self.assertTrue(result.success)
        self.assertTrue(result.verified)

    @patch("modules.installer.detect_all_tools", return_value=_all_present())
    def test_already_installed_no_subprocess(self, _mock_det):
        with patch("subprocess.run") as mock_proc:
            install_tool("git", os_family=OSFamily.UBUNTU)
            mock_proc.assert_not_called()


# ===========================================================================
# install_tool — successful installation (mocked subprocess)
# ===========================================================================

class TestInstallToolSuccess(unittest.TestCase):

    def _mock_proc(self, returncode=0, output=b"Installation complete.\n"):
        proc = MagicMock()
        proc.returncode = returncode
        proc.stdout     = output
        return proc

    @patch("modules.installer.verify_installation", return_value=True)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["verilator"]))
    def test_successful_install(self, _mock_det, _mock_verify):
        with patch("subprocess.run", return_value=self._mock_proc(0)) as mock_proc:
            result = install_tool(
                "verilator",
                confirm_callback=lambda _: "y",
                os_family=OSFamily.UBUNTU,
            )
        self.assertTrue(result.success)
        self.assertTrue(result.verified)
        self.assertIsNone(result.error)
        self.assertEqual(result.return_code, 0)
        mock_proc.assert_called_once()

    @patch("modules.installer.verify_installation", return_value=True)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["verilator"]))
    def test_stdout_captured(self, _mock_det, _mock_verify):
        with patch("subprocess.run", return_value=self._mock_proc(0, b"All done.\n")):
            result = install_tool(
                "verilator",
                confirm_callback=lambda _: "y",
                os_family=OSFamily.UBUNTU,
            )
        self.assertIn("All done", result.stdout)


# ===========================================================================
# install_tool — failed installation
# ===========================================================================

class TestInstallToolFailure(unittest.TestCase):

    def _mock_proc_fail(self):
        proc = MagicMock()
        proc.returncode = 1
        proc.stdout     = b"E: Unable to locate package verilator\n"
        return proc

    @patch("modules.installer.detect_all_tools", return_value=_partial(["verilator"]))
    def test_nonzero_exit_code_is_failure(self, _mock_det):
        with patch("subprocess.run", return_value=self._mock_proc_fail()):
            result = install_tool(
                "verilator",
                confirm_callback=lambda _: "y",
                os_family=OSFamily.UBUNTU,
            )
        self.assertFalse(result.success)
        self.assertEqual(result.return_code, 1)
        self.assertIsNotNone(result.error)
        self.assertIn("exit", result.error.lower())

    @patch("modules.installer.detect_all_tools", return_value=_partial(["gcc"]))
    def test_file_not_found_error(self, _mock_det):
        with patch("subprocess.run", side_effect=FileNotFoundError("apt not found")):
            result = install_tool(
                "gcc",
                confirm_callback=lambda _: "y",
                os_family=OSFamily.UBUNTU,
            )
        self.assertFalse(result.success)
        self.assertIn("not found", result.error.lower())

    @patch("modules.installer.detect_all_tools", return_value=_partial(["gcc"]))
    def test_permission_error(self, _mock_det):
        with patch("subprocess.run", side_effect=PermissionError("permission denied")):
            result = install_tool(
                "gcc",
                confirm_callback=lambda _: "y",
                os_family=OSFamily.UBUNTU,
            )
        self.assertFalse(result.success)
        self.assertIn("Permission denied", result.error)

    @patch("modules.installer.detect_all_tools", return_value=_partial(["gcc"]))
    def test_timeout_error(self, _mock_det):
        with patch("subprocess.run",
                   side_effect=subprocess.TimeoutExpired(cmd="apt", timeout=300)):
            result = install_tool(
                "gcc",
                confirm_callback=lambda _: "y",
                os_family=OSFamily.UBUNTU,
            )
        self.assertFalse(result.success)
        self.assertIn("timed out", result.error.lower())

    @patch("modules.installer.detect_all_tools", return_value=_partial(["gcc"]))
    def test_subprocess_error(self, _mock_det):
        with patch("subprocess.run",
                   side_effect=subprocess.SubprocessError("boom")):
            result = install_tool(
                "gcc",
                confirm_callback=lambda _: "y",
                os_family=OSFamily.UBUNTU,
            )
        self.assertFalse(result.success)
        self.assertIn("Subprocess error", result.error)


# ===========================================================================
# install_tool — post-installation verification failure
# ===========================================================================

class TestInstallToolVerificationFailure(unittest.TestCase):

    @patch("modules.installer.verify_installation", return_value=False)
    @patch("modules.installer.detect_all_tools", return_value=_partial(["xschem"]))
    def test_not_on_path_after_install(self, _mock_det, _mock_verify):
        proc = MagicMock()
        proc.returncode = 0
        proc.stdout     = b"Installed OK\n"
        with patch("subprocess.run", return_value=proc):
            result = install_tool(
                "xschem",
                confirm_callback=lambda _: "y",
                os_family=OSFamily.UBUNTU,
            )
        self.assertFalse(result.success)
        self.assertFalse(result.verified)
        self.assertIsNotNone(result.error)
        self.assertIn("PATH", result.error)


# ===========================================================================
# verify_installation
# ===========================================================================

class TestVerifyInstallation(unittest.TestCase):

    @patch("modules.installer.detect_all_tools", return_value=_all_present())
    def test_returns_true_when_installed(self, _):
        self.assertTrue(verify_installation("git"))

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_returns_false_when_not_installed(self, _):
        self.assertFalse(verify_installation("git"))

    @patch("modules.installer.detect_all_tools", return_value=_all_present())
    def test_unknown_tool_returns_false(self, _):
        self.assertFalse(verify_installation("totally_fake_tool_xyz"))

    @patch("modules.installer.detect_all_tools", return_value=_all_present())
    def test_case_insensitive(self, _):
        self.assertTrue(verify_installation("GIT"))


# ===========================================================================
# generate_install_report
# ===========================================================================

class TestGenerateInstallReport(unittest.TestCase):

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    def test_report_is_string(self, _os, _det):
        report = generate_install_report(os_family=OSFamily.UBUNTU)
        self.assertIsInstance(report, str)

    @patch("modules.installer.detect_all_tools", return_value=_all_present())
    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    def test_report_says_all_installed(self, _os, _det):
        report = generate_install_report(os_family=OSFamily.UBUNTU)
        self.assertIn("All required tools are already installed", report)

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    @patch("modules.installer.detect_os", return_value=OSFamily.UBUNTU)
    def test_report_contains_header(self, _os, _det):
        report = generate_install_report(os_family=OSFamily.UBUNTU)
        self.assertIn("Installation Plan", report)

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_report_accepts_prebuilt_plan(self, _mock_det):
        plan = get_install_plan(detection_results=_all_missing(),
                                os_family=OSFamily.UBUNTU)
        report = generate_install_report(plan=plan, os_family=OSFamily.UBUNTU)
        self.assertIn("Ngspice", report)

    @patch("modules.installer.detect_all_tools", return_value=_all_missing())
    def test_windows_report_shows_guidance(self, _mock_det):
        plan = get_install_plan(detection_results=_all_missing(),
                                os_family=OSFamily.WINDOWS)
        report = generate_install_report(plan=plan, os_family=OSFamily.WINDOWS)
        # At least one tool should have guidance text in the report
        self.assertIn("Guidance", report)


# ===========================================================================
# Windows guidance coverage
# ===========================================================================

class TestWindowsGuidance(unittest.TestCase):

    def test_all_db_tools_have_windows_guidance(self):
        """Every tool in _INSTALL_DB must have a Windows guidance entry."""
        for tool_key in _INSTALL_DB:
            with self.subTest(tool=tool_key):
                self.assertIn(tool_key, _WINDOWS_GUIDANCE,
                              msg=f"Missing Windows guidance for '{tool_key}'")

    def test_guidance_strings_are_non_empty(self):
        for tool_key, guidance in _WINDOWS_GUIDANCE.items():
            with self.subTest(tool=tool_key):
                self.assertIsInstance(guidance, str)
                self.assertGreater(len(guidance.strip()), 0)


# ===========================================================================
# InstallResult shape
# ===========================================================================

class TestInstallResultShape(unittest.TestCase):

    def test_default_values(self):
        r = InstallResult("gcc", "GCC")
        self.assertEqual(r.tool_key, "gcc")
        self.assertEqual(r.tool_name, "GCC")
        self.assertFalse(r.success)
        self.assertFalse(r.dry_run)
        self.assertFalse(r.cancelled)
        self.assertEqual(r.stdout, "")
        self.assertIsNone(r.error)
        self.assertFalse(r.verified)
        self.assertIsNone(r.return_code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
