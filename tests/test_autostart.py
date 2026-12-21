import uuid
import winreg

import guard
import pytest
from registry import REG_BINARY, REG_DWORD, REG_SZ, FakeRegistry

from godraw.autostart import (
    APPROVED_KEY,
    MAX_COMMAND,
    NAME,
    RUN_KEY,
    Autostart,
    start_command,
)

PYTHON = r"C:\Tools\Python\pythonw.exe"
COMMAND = rf'{PYTHON} "C:\My apps\GoDraw\GoDraw.pyw"'
OTHER = r"C:\Other\other.exe --hidden"


@pytest.fixture
def registry():
    """One where Windows starts another program, and no key may stay open."""
    registry = FakeRegistry({RUN_KEY: {"Other": (OTHER, REG_SZ)}})
    yield registry
    assert all(not key.open for key in registry.opened)


def started(registry):
    """Return what the registry starts as GoDraw, with its kind."""
    return registry.keys.get(RUN_KEY, {}).get(NAME)


# The command.


def test_installed_program_starts_itself():
    assert start_command(r"C:\Apps\GoDraw\GoDraw.exe", "anything", True) == (
        r"C:\Apps\GoDraw\GoDraw.exe"
    )
    # Windows would otherwise take the first word as the program.
    assert start_command(r"C:\My apps\GoDraw.exe", "", True) == (
        r'"C:\My apps\GoDraw.exe"'
    )


@pytest.mark.parametrize("suffix", [".pyw", ".PYW"])
def test_copy_with_a_launcher_starts_python_with_it(suffix):
    script = rf"C:\My apps\GoDraw\GoDraw{suffix}"
    assert start_command(PYTHON, script, False) == rf'{PYTHON} "{script}"'


def test_launcher_is_started_from_anywhere(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    command = start_command(PYTHON, "GoDraw.pyw", False)
    assert command.split(" ", 1)[1].strip('"') == str(tmp_path.resolve() / "GoDraw.pyw")


@pytest.mark.parametrize(
    "script",
    [
        # The source code itself, as with python -m.
        r"C:\Projects\GoDraw\src\godraw\start.py",
        # The script that is installed with the source code.
        r"C:\Projects\GoDraw\.venv\Scripts\godraw.exe",
        r"C:\Projects\GoDraw\.venv\Scripts\godraw",
        "-c",
        "",
    ],
)
def test_source_code_is_not_started_with_windows(script):
    assert start_command(PYTHON, script, False) is None


def test_command_that_is_too_long_for_windows_is_not_used():
    assert MAX_COMMAND == 260
    start = "C:\\"
    longest = start + "a" * (MAX_COMMAND - len(start) - len(".exe")) + ".exe"
    assert len(longest) == MAX_COMMAND
    assert start_command(longest, "", True) == longest
    assert start_command(longest.replace("a.exe", "aa.exe"), "", True) is None
    # The quotes count too.
    spaced = longest.replace("aaa.exe", "a a.exe")[2:]
    assert len(spaced) == MAX_COMMAND - 2
    assert start_command(spaced, "", True) == f'"{spaced}"'
    assert start_command(spaced.replace("a.exe", "aa.exe"), "", True) is None


# The registry.


def test_nothing_is_started_at_first(registry):
    autostart = Autostart(COMMAND, registry)
    assert not autostart.enabled()
    assert registry.calls == ["OpenKey", "QueryValueEx"]
    # Not even when Windows starts nothing else.
    assert not Autostart(COMMAND, FakeRegistry()).enabled()


def test_turning_it_on_lets_windows_start_this_copy(registry):
    autostart = Autostart(COMMAND, registry)
    autostart.set_enabled(True)
    assert registry.keys == {
        r"Software\Microsoft\Windows\CurrentVersion\Run": {
            "GoDraw": (COMMAND, winreg.REG_SZ),
            "Other": (OTHER, REG_SZ),
        }
    }
    assert autostart.enabled()
    # Another one sees it too.
    assert Autostart(None, registry).enabled()
    # Again changes nothing.
    autostart.set_enabled(True)
    assert started(registry) == (COMMAND, REG_SZ)
    assert len(registry.keys[RUN_KEY]) == 2


def test_turning_it_on_works_without_anything_else_that_is_started():
    registry = FakeRegistry()
    Autostart(COMMAND, registry).set_enabled(True)
    assert registry.keys == {RUN_KEY: {NAME: (COMMAND, REG_SZ)}}
    assert all(not key.open for key in registry.opened)


def test_turning_it_off_only_removes_what_starts_godraw(registry):
    autostart = Autostart(COMMAND, registry)
    autostart.set_enabled(True)
    autostart.set_enabled(False)
    assert registry.keys == {RUN_KEY: {"Other": (OTHER, REG_SZ)}}
    assert not autostart.enabled()
    # Again is no error, with or without the key.
    autostart.set_enabled(False)
    assert registry.keys == {RUN_KEY: {"Other": (OTHER, REG_SZ)}}
    empty = FakeRegistry()
    Autostart(COMMAND, empty).set_enabled(False)
    assert empty.keys == {}
    assert all(not key.open for key in empty.opened)


def test_copy_without_a_command_cannot_be_turned_on_but_off(registry):
    autostart = Autostart(None, registry)
    with pytest.raises(ValueError):
        autostart.set_enabled(True)
    assert started(registry) is None
    assert registry.calls == []
    Autostart(COMMAND, registry).set_enabled(True)
    autostart.set_enabled(False)
    assert started(registry) is None


def test_other_name_is_another_program(registry):
    other = Autostart(COMMAND, registry, "Other")
    assert other.enabled()
    assert not Autostart(COMMAND, registry).enabled()
    other.update()
    assert registry.keys == {RUN_KEY: {"Other": (COMMAND, REG_SZ)}}
    other.set_enabled(False)
    assert registry.keys == {RUN_KEY: {}}
    other.set_enabled(True)
    assert registry.keys == {RUN_KEY: {"Other": (COMMAND, REG_SZ)}}
    assert not Autostart(COMMAND, registry).enabled()


@pytest.mark.parametrize(
    ("before", "command", "after"),
    [
        # It was moved, or is installed in another way now.
        ((OTHER, REG_SZ), COMMAND, (COMMAND, REG_SZ)),
        ((COMMAND.lower(), REG_SZ), COMMAND, (COMMAND, REG_SZ)),
        ((7, REG_DWORD), COMMAND, (COMMAND, REG_SZ)),
        # Nothing to change.
        ((COMMAND, REG_SZ), COMMAND, (COMMAND, REG_SZ)),
        # The user has not turned it on.
        (None, COMMAND, None),
        # This copy is not started with Windows, but another one may be.
        ((OTHER, REG_SZ), None, (OTHER, REG_SZ)),
        (None, None, None),
    ],
)
def test_updating_starts_this_copy_only_if_another_one_was_started(
    registry, before, command, after
):
    if before:
        registry.keys[RUN_KEY][NAME] = before
    autostart = Autostart(command, registry)
    autostart.update()
    assert started(registry) == after
    assert registry.keys[RUN_KEY]["Other"] == (OTHER, REG_SZ)
    # Nothing is written without a reason.
    written = "SetValueEx" in registry.calls
    assert written == (before != after)
    assert "DeleteValue" not in registry.calls
    assert autostart.enabled() == (after is not None)


@pytest.mark.parametrize("value", [(7, REG_DWORD), (0, REG_DWORD), ("", REG_SZ)])
def test_any_value_counts_as_turned_on(registry, value):
    # Windows would try to start it, and the user can only see that here.
    # Only a value without any bytes is read as None by winreg, like none.
    registry.keys[RUN_KEY][NAME] = value
    autostart = Autostart(COMMAND, registry)
    assert autostart.enabled()
    autostart.update()
    assert started(registry) == (COMMAND, REG_SZ)


@pytest.mark.parametrize(
    ("problem", "action"),
    [
        ("OpenKey", lambda autostart: autostart.enabled()),
        ("QueryValueEx", lambda autostart: autostart.enabled()),
        ("CreateKeyEx", lambda autostart: autostart.set_enabled(True)),
        ("SetValueEx", lambda autostart: autostart.set_enabled(True)),
        ("OpenKey", lambda autostart: autostart.set_enabled(False)),
        ("DeleteValue", lambda autostart: autostart.set_enabled(False)),
        ("OpenKey", lambda autostart: autostart.update()),
        ("SetValueEx", lambda autostart: autostart.update()),
    ],
)
def test_problems_with_the_registry_are_passed_on(registry, problem, action):
    registry.keys[RUN_KEY][NAME] = (OTHER, REG_SZ)
    before = {path: dict(values) for path, values in registry.keys.items()}
    registry.problem = problem
    with pytest.raises(PermissionError):
        action(Autostart(COMMAND, registry))
    assert registry.calls[-1] == problem
    assert registry.keys == before
    # And it works again afterwards.
    registry.problem = None
    autostart = Autostart(COMMAND, registry)
    autostart.set_enabled(False)
    assert not autostart.enabled()


def test_keys_are_only_opened_for_what_is_done_with_them(registry):
    autostart = Autostart(COMMAND, registry)
    autostart.enabled()
    autostart.set_enabled(True)
    autostart.set_enabled(False)
    accesses = [key.access for key in registry.opened]
    query, change = winreg.KEY_QUERY_VALUE, winreg.KEY_SET_VALUE
    assert accesses == [query, change, change]


# What the user turned off in the settings of Windows.

ON = bytes([2]) + bytes(11)
# With the time when it was turned off.
OFF = bytes([3, 0, 0, 0, 0x10, 0x5E, 0x7A, 0x21, 0x6C, 0x9B, 0xDC, 0x01])


def approve(registry, value, kind=REG_BINARY, name=NAME):
    """Let Windows have this for GoDraw where it keeps what was turned off."""
    registry.keys.setdefault(APPROVED_KEY, {})[name] = (value, kind)


def test_windows_keeps_it_next_to_what_it_starts():
    assert APPROVED_KEY == (
        r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
    )


@pytest.mark.parametrize(
    ("value", "kind", "blocked"),
    [
        (ON, REG_BINARY, False),
        (OFF, REG_BINARY, True),
        # Only whether the first byte is odd counts.
        (bytes([1]) + OFF[1:], REG_BINARY, True),
        (bytes([7]) + bytes(11), REG_BINARY, True),
        (bytes([6]) + OFF[1:], REG_BINARY, False),
        (bytes([0]) + bytes([3] * 11), REG_BINARY, False),
        # Not what Windows is known to write, so it is not relied on.
        (OFF[:11], REG_BINARY, False),
        (OFF + bytes(1), REG_BINARY, False),
        (bytes([3]), REG_BINARY, False),
        (b"", REG_BINARY, False),
        # winreg returns this for a value without bytes.
        (None, REG_BINARY, False),
        (3, REG_DWORD, False),
        ("\x03" + "\0" * 11, REG_SZ, False),
        (bytearray(OFF), REG_BINARY, False),
    ],
)
def test_only_what_windows_is_known_to_write_counts_as_turned_off_there(
    registry, value, kind, blocked
):
    autostart = Autostart(COMMAND, registry)
    autostart.set_enabled(True)
    approve(registry, value, kind)
    registry.calls.clear()
    assert autostart.blocked() == blocked
    # It is still turned on here, and nothing was written.
    assert autostart.enabled()
    assert set(registry.calls) == {"OpenKey", "QueryValueEx"}
    assert registry.keys[APPROVED_KEY] == {NAME: (value, kind)}
    assert all(key.access == winreg.KEY_QUERY_VALUE for key in registry.opened[1:])


def test_nothing_is_turned_off_in_windows_at_first(registry):
    autostart = Autostart(COMMAND, registry)
    assert not autostart.blocked()
    autostart.set_enabled(True)
    # Windows has no key for it, or nothing for GoDraw in it.
    assert APPROVED_KEY not in registry.keys
    assert not autostart.blocked()
    approve(registry, OFF, name="Other")
    assert not autostart.blocked()
    assert Autostart(OTHER, registry, "Other").blocked()


def test_what_is_not_turned_on_here_is_not_blocked(registry):
    # Left from before. Windows does not list GoDraw then, so the user could
    # not turn it on there.
    approve(registry, OFF)
    autostart = Autostart(COMMAND, registry)
    assert not autostart.enabled()
    assert not autostart.blocked()
    autostart.set_enabled(True)
    assert autostart.blocked()
    autostart.set_enabled(False)
    assert not autostart.blocked()


@pytest.mark.parametrize("command", [COMMAND, None])
def test_what_windows_keeps_is_never_changed(registry, command):
    approve(registry, OFF)
    approve(registry, ON, name="Other")
    registry.keys[RUN_KEY][NAME] = (OTHER, REG_SZ)
    before = dict(registry.keys[APPROVED_KEY])
    autostart = Autostart(command, registry)
    autostart.update()
    autostart.blocked()
    autostart.set_enabled(False)
    if command:
        autostart.set_enabled(True)
        autostart.update()
    assert registry.keys[APPROVED_KEY] == before
    writing = [key for key in registry.opened if key.access != winreg.KEY_QUERY_VALUE]
    assert writing and all(key.values is registry.keys[RUN_KEY] for key in writing)


@pytest.mark.parametrize("problem", ["OpenKey", "QueryValueEx"])
def test_problems_with_reading_what_windows_keeps_are_passed_on(registry, problem):
    approve(registry, OFF)
    registry.keys[RUN_KEY][NAME] = (COMMAND, REG_SZ)
    registry.problem = problem
    with pytest.raises(PermissionError):
        Autostart(COMMAND, registry).blocked()


# The real registry.


@pytest.fixture
def guarded():
    """Fail before anything is tried, if it could really be written."""
    for name in guard.REGISTRY:
        assert isinstance(getattr(winreg, name), guard.Blocked)


def test_real_registry_can_be_read(guarded):
    # A name that nothing uses, so that it does not matter what the user has.
    name = f"GoDraw test {uuid.uuid4()}"
    autostart = Autostart(COMMAND, name=name)
    assert autostart._registry is winreg
    assert not autostart.enabled()
    assert not autostart.blocked()
    assert autostart._value(APPROVED_KEY) is None
    autostart.update()
    assert guard.blocked == []


@pytest.mark.parametrize("enabled", [True, False])
def test_tests_cannot_change_what_windows_starts(guarded, enabled):
    name = f"GoDraw test {uuid.uuid4()}"
    autostart = Autostart(COMMAND, name=name)
    with pytest.raises(guard.ReadError, match="would change the registry"):
        autostart.set_enabled(enabled)
    assert guard.blocked == ["CreateKeyEx" if enabled else "DeleteValue"]
    guard.blocked.clear()
    assert not autostart.enabled()
