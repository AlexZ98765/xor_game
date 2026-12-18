# pip install PyInstaller
# pip install --upgrade PyInstaller pyinstaller-hooks-contrib

# pyinstaller --windowed --onefile --name xor main.py
# pyinstaller --windowed --onefile --name xor main.py --icon=add/xor.ico


"""Launch the XOR clone:  python main.py"""

from xorclone.app import main

if __name__ == "__main__":
    raise SystemExit(main())
