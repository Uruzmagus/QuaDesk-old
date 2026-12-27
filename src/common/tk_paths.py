# -*- coding: utf-8 -*-
"""Tcl не находит свои файлы в папке с кириллицей, если язык системы не русский: даём ему короткий путь."""

import ctypes
import os


def fix_tk_paths() -> None:
    for name in ("TCL_LIBRARY", "TK_LIBRARY"):
        path = os.environ.get(name)
        if not path or all(ord(c) < 128 for c in path):
            continue
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(ctypes.c_wchar_p(path), buf, 1024):
            os.environ[name] = buf.value
