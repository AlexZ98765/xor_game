"""Launch the XOR clone:  python main.py

Build a standalone Windows executable (all levels are embedded, no data files
needed next to the EXE):

    pip install pyinstaller
    pyinstaller --windowed --onefile --name XOR^2 main.py --icon=add/xor.ico
"""

from xorclone.app import main

if __name__ == "__main__":
    raise SystemExit(main())
