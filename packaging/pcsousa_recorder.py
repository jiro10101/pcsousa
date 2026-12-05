"""PyInstaller の入口（pcsousa-recorder.exe）。中身は recorder.launcher。"""
import sys

from recorder.launcher import main

if __name__ == "__main__":
    sys.exit(main())
