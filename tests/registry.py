"""A registry in memory, for tests of what would change the real one."""

import winreg

HKEY_CURRENT_USER = winreg.HKEY_CURRENT_USER
KEY_QUERY_VALUE = winreg.KEY_QUERY_VALUE
KEY_SET_VALUE = winreg.KEY_SET_VALUE
KEY_ENUMERATE_SUB_KEYS = winreg.KEY_ENUMERATE_SUB_KEYS
REG_SZ = winreg.REG_SZ
REG_DWORD = winreg.REG_DWORD
REG_BINARY = winreg.REG_BINARY


class Key:
    def __init__(self, registry, path, access):
        self.values = registry.keys[path]
        # Those in it, but not the ones in these.
        self.names = [
            key.removeprefix(path + "\\")
            for key in registry.keys
            if key.rpartition("\\")[0] == path
        ]
        self.access = access
        self.open = True
        registry.opened.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.open = False

    def check(self, access):
        """Like Windows, which does not allow more than was asked for."""
        if not self.open:
            raise OSError(6, "The handle is invalid")
        if not self.access & access:
            raise PermissionError(5, "Access is denied")


class FakeRegistry:
    """What the app uses of winreg, for one user.

    `keys` has the values of each key as {name: (value, kind)}. `problem`
    is the name of a function that fails, and `calls` lists what was called.
    """

    HKEY_CURRENT_USER = HKEY_CURRENT_USER
    KEY_QUERY_VALUE = KEY_QUERY_VALUE
    KEY_SET_VALUE = KEY_SET_VALUE
    KEY_ENUMERATE_SUB_KEYS = KEY_ENUMERATE_SUB_KEYS
    REG_SZ = REG_SZ

    def __init__(self, keys=None):
        self.keys = keys if keys is not None else {}
        self.opened = []
        self.calls = []
        self.problem = None

    def _called(self, name):
        self.calls.append(name)
        if name == self.problem:
            raise PermissionError(5, "Access is denied")

    def OpenKey(self, root, path, reserved=0, access=winreg.KEY_READ):
        self._called("OpenKey")
        assert (root, reserved) == (HKEY_CURRENT_USER, 0)
        if path not in self.keys:
            raise FileNotFoundError(2, "The system cannot find the file specified")
        return Key(self, path, access)

    def CreateKeyEx(self, root, path, reserved=0, access=winreg.KEY_WRITE):
        self._called("CreateKeyEx")
        assert (root, reserved) == (HKEY_CURRENT_USER, 0)
        self.keys.setdefault(path, {})
        return Key(self, path, access)

    def QueryValueEx(self, key, name):
        self._called("QueryValueEx")
        key.check(KEY_QUERY_VALUE)
        if name not in key.values:
            raise FileNotFoundError(2, "The system cannot find the file specified")
        return key.values[name]

    def QueryInfoKey(self, key):
        self._called("QueryInfoKey")
        key.check(KEY_QUERY_VALUE)
        return len(key.names), len(key.values), 0

    def EnumKey(self, key, index):
        self._called("EnumKey")
        key.check(KEY_ENUMERATE_SUB_KEYS)
        return key.names[index]

    def SetValueEx(self, key, name, reserved, kind, value):
        self._called("SetValueEx")
        key.check(KEY_SET_VALUE)
        assert reserved == 0 and isinstance(value, str)
        key.values[name] = (value, kind)

    def DeleteValue(self, key, name):
        self._called("DeleteValue")
        key.check(KEY_SET_VALUE)
        if name not in key.values:
            raise FileNotFoundError(2, "The system cannot find the file specified")
        del key.values[name]
