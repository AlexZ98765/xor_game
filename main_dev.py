"""Development launcher: new objects and all levels are always unlocked.

Build a separate development executable:

    pyinstaller --windowed --onefile --name XOR^2_dev main_dev.py --icon=add/xor.ico
"""

from xorclone import config

# Force development flags regardless of the values in xorclone/config.py.
config.SHOW_NEW_OBJECTS = True
config.SHOW_ALL_LEVELS = True

from xorclone.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
