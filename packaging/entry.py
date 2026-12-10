"""PyInstaller entry point: always the Qt backend, no console."""
import multiprocessing
import os
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    os.environ.setdefault("KURSOR_BACKEND", "qt")
    from kursor.__main__ import main
    sys.exit(main(sys.argv[1:] or ["settings"]))
