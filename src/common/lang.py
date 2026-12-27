# -*- coding: utf-8 -*-
"""Язык программы: русский на русской Windows, иначе английский. QUADESK_LANG=ru|en задаёт его явно."""

from __future__ import annotations

import ctypes
import os


def _detect() -> str:
    forced = os.environ.get("QUADESK_LANG", "").lower()
    if forced in ("ru", "en"):
        return forced
    # Младшие 10 бит - сам язык: 0x19 русский, 0x23 белорусский
    return "ru" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF in (0x19, 0x23) else "en"


LANG = _detect()
if LANG == "en":
    from src.common.lang_en import TEXTS
else:
    TEXTS = {}


def tr(text: str) -> str:
    """Перевод русского текста. Подстановки (%s, {0}) делаются после перевода."""
    return TEXTS.get(text, text)
