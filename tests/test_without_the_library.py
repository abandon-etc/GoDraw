"""The app works without the library of Fluent widgets."""

import pkgutil
import subprocess
import sys

import godraw

SCRIPT = """
import importlib, sys
for name in sys.argv[1:]:
    importlib.import_module(name)
print(sorted(name for name in sys.modules if name.split(".")[0] == "qfluentwidgets"))
"""


def test_modules_of_the_app_do_not_load_the_library():
    names = [
        f"godraw.{module.name}"
        for module in pkgutil.iter_modules(godraw.__path__)
        # Not what starts the app, which only the tests of starting it may
        # load. They check it.
        if not module.name.startswith("_")
    ]
    assert "godraw.theme" in names and "godraw.icons" in names
    found = subprocess.run(
        [sys.executable, "-c", SCRIPT, *names],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    assert found.stdout.strip() == "[]", found.stdout
