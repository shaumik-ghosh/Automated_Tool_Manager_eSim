import sys
import importlib
import compileall
import subprocess
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

results = []

def report(name, passed, details=""):
    status = "PASS" if passed else "FAIL"
    results.append((name, passed))
    print(f"[{status}] {name}")
    if details:
        print(f"       {details}")


def check_compilation():
    print("\n========== 1. CODE COMPILATION ==========")
    try:
        passed = compileall.compile_dir(
            str(ROOT),
            quiet=1,
            force=False,
        )
        report("Python compilation", passed)
    except Exception as exc:
        report("Python compilation", False, str(exc))


def check_tests():
    print("\n========== 2. AUTOMATED TESTS ==========")
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests"
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=300
        )

        output = result.stdout + result.stderr

        for line in output.splitlines():
            if "Ran " in line or line.strip() == "OK":
                print(line)

        report(
            "Automated unittest suite",
            result.returncode == 0,
            "See test output above."
        )

    except Exception as exc:
        report("Automated unittest suite", False, str(exc))


def check_imports():
    print("\n========== 3. MODULE IMPORTS ==========")

    modules = [
        "main",
        "gui.app",
        "gui.components",
        "gui.dashboard",
        "modules.compatibility",
        "modules.configuration",
        "modules.installer",
        "modules.logger",
        "modules.report_generator",
        "modules.tool_detector",
        "modules.updater",
    ]

    for module in modules:
        try:
            importlib.import_module(module)
            report(f"Import: {module}", True)
        except Exception as exc:
            report(f"Import: {module}", False, str(exc))


def check_gui():
    print("\n========== 4. GUI STARTUP AND NAVIGATION ==========")

    app = None
    original_run_detection = None

    try:
        from gui.dashboard import ToolManagerApp

        # Prevent background detection during this smoke test.
        original_run_detection = ToolManagerApp.run_detection

        ToolManagerApp.run_detection = (
            lambda self, callback=None, source="": None
        )

        app = ToolManagerApp()

        report("GUI startup", True)

        expected_sections = [
            "dashboard",
            "detect",
            "install",
            "update",
            "compat",
            "config",
            "logs",
            "about",
        ]

        missing = [
            key for key in expected_sections
            if key not in app._sections
        ]

        report(
            "All 8 GUI sections created",
            not missing,
            f"Missing sections: {missing}" if missing else
            "All expected sections are present."
        )

        navigation_ok = True

        for key in expected_sections:
            try:
                app._switch_section(key)
                app.update_idletasks()

                if app._current_key != key:
                    navigation_ok = False
                    print(f"       Navigation failed: {key}")

            except Exception as exc:
                navigation_ok = False
                print(f"       {key}: {exc}")

        report(
            "GUI section navigation",
            navigation_ok
        )

    except tk.TclError as exc:
        report(
            "GUI startup and navigation",
            False,
            f"Tkinter display error: {exc}"
        )

    except Exception as exc:
        report(
            "GUI startup and navigation",
            False,
            str(exc)
        )

    finally:
        if original_run_detection is not None:
            from gui.dashboard import ToolManagerApp
            ToolManagerApp.run_detection = original_run_detection

        if app is not None:
            try:
                app.destroy()
            except Exception:
                pass


def main():
    print("=" * 55)
    print(" AUTOMATED TOOL MANAGER - FULL HEALTH CHECK")
    print("=" * 55)

    check_compilation()
    check_tests()
    check_imports()
    check_gui()

    print("\n========== FINAL HEALTH REPORT ==========")

    passed = sum(1 for _, ok in results if ok)
    failed = sum(1 for _, ok in results if not ok)

    for name, ok in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")

    print("-" * 55)
    print(f"Total checks : {len(results)}")
    print(f"Passed       : {passed}")
    print(f"Failed       : {failed}")

    if failed == 0:
        print("\nOVERALL RESULT: ALL CHECKS PASSED")
    else:
        print("\nOVERALL RESULT: SOME CHECKS FAILED")

    print("=" * 55)


if __name__ == "__main__":
    main()

