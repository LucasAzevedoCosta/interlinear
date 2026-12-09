"""Ponto de entrada do aplicativo empacotado (packaging/interlinear.spec)."""

import multiprocessing

from interlinear.desktop import main

if __name__ == "__main__":
    # Exigido pelo PyInstaller no Windows se algo usar multiprocessing.
    multiprocessing.freeze_support()
    raise SystemExit(main())
