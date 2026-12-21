"""Starts GoDraw when the user signs in to Windows (F11).

Windows runs the commands in one key of the registry for the user who signs
in. GoDraw only has a command there after the user has turned this on.
"""

import subprocess
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Where Windows keeps what the user turned off in its settings or in the
# Task Manager. This is not documented. It is only read here.
APPROVED_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
)
NAME = "GoDraw"
# Windows does not accept longer ones.
MAX_COMMAND = 260


def start_command(executable: str, script: str, frozen: bool) -> str | None:
    """Return the command that starts this copy of GoDraw again.

    None if there is none that should be started with Windows: from the
    source code, it would start whatever is being developed then. And
    Windows could not use one that is too long.
    """
    if frozen:
        parts = [executable]
    elif Path(script).suffix.lower() == ".pyw":
        # The launcher of a copy that is used.
        parts = [executable, str(Path(script).resolve())]
    else:
        return None
    command = subprocess.list2cmdline(parts)
    return command if len(command) <= MAX_COMMAND else None


class Autostart:
    """Whether Windows starts GoDraw for this user.

    Everything raises OSError if the registry cannot be read or changed.
    """

    def __init__(self, command: str | None, registry=winreg, name: str = NAME):
        # What starts this copy, if it can be started with Windows.
        self.command = command
        self._registry = registry
        self._name = name

    def _value(self, path: str) -> object:
        """Return what this key has for GoDraw, or None.

        Also None for a value without any bytes, which winreg reads as that.
        """
        registry = self._registry
        try:
            root, access = registry.HKEY_CURRENT_USER, registry.KEY_QUERY_VALUE
            with registry.OpenKey(root, path, 0, access) as key:
                return registry.QueryValueEx(key, self._name)[0]
        except FileNotFoundError:
            return None

    def _started(self) -> object:
        """Return what Windows starts so far, or None."""
        return self._value(RUN_KEY)

    def enabled(self) -> bool:
        return self._started() is not None

    def blocked(self) -> bool:
        """Return whether it is turned on here, but off in Windows itself.

        Windows then has 12 bytes for it, of which the first is odd. With
        anything else, it counts as not turned off there.
        """
        value = self._value(APPROVED_KEY)
        off = isinstance(value, bytes) and len(value) == 12 and value[0] % 2 == 1
        return off and self.enabled()

    def set_enabled(self, enabled: bool) -> None:
        """Let Windows start this copy, or no copy at all."""
        registry = self._registry
        root, access = registry.HKEY_CURRENT_USER, registry.KEY_SET_VALUE
        if enabled:
            if not self.command:
                raise ValueError("This copy cannot be started with Windows.")
            with registry.CreateKeyEx(root, RUN_KEY, 0, access) as key:
                kind = registry.REG_SZ
                registry.SetValueEx(key, self._name, 0, kind, self.command)
            return
        try:
            with registry.OpenKey(root, RUN_KEY, 0, access) as key:
                registry.DeleteValue(key, self._name)
        except FileNotFoundError:
            # It was not started with Windows.
            pass

    def update(self) -> None:
        """Let Windows start this copy, if it starts another one so far.

        For when GoDraw was moved or installed in another way. Nothing is
        written while this is turned off.
        """
        started = self._started()
        if self.command and started is not None and started != self.command:
            self.set_enabled(True)
