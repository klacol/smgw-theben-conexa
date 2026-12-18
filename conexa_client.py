"""Backward-compatible import path for the ``smgw_theben_conexa`` package.

New code should import from :mod:`smgw_theben_conexa`.  This module is installed
as a shim so older scripts using ``from conexa_client import ConexaClient``
continue to work.
"""

from smgw_theben_conexa import *  # noqa: F403
from smgw_theben_conexa import __all__, __version__  # noqa: F401

__all__ = [*__all__, "__version__"]
