"""Frozen-app entry point.

``aura/__main__.py`` uses a relative import, which only works when the
package is run with ``-m``. PyInstaller executes the entry script as
top-level ``__main__`` with no package context, so it needs an absolute
import instead.
"""
from aura.app import main

if __name__ == "__main__":
    raise SystemExit(main())
