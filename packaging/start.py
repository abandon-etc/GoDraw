"""What GoDraw.exe runs (F25)."""

import sys

from godraw.uninstall import DISCARD

if sys.argv[1:] == [DISCARD]:
    # For the uninstaller (F10). GoDraw itself does not start.
    from godraw.uninstall import main
else:
    from godraw.__main__ import main

sys.exit(main())
