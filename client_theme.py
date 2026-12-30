"""Shared colors for the desktop client's widgets and custom painters."""

import json
import re
from pathlib import Path
from string import Template


TOKENS = json.loads((Path(__file__).resolve().parent / 'design/tokens.json').read_text(encoding='utf-8'))
RADIUS = TOKENS['radius']
TYPE = TOKENS['typography']
LIGHT_COLORS = {**TOKENS['colors'], 'link':'#2453A6'}
DARK_COLORS = {**LIGHT_COLORS, **TOKENS['darkColors']}
COLORS = LIGHT_COLORS.copy()


def resolve_theme(name):
    if name != 'system':
        return name
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance()
    return 'dark' if app and app.styleHints().colorScheme() == Qt.ColorScheme.Dark else 'light'


def set_theme(name):
    name = resolve_theme(name)
    palette = {'light': LIGHT_COLORS, 'dark': DARK_COLORS}[name]
    COLORS.clear()
    COLORS.update(palette)


def recolor_style(style, source, target):
    """Translate theme colors in a generated Qt stylesheet in one pass."""
    mapping = {}
    for key, color in source.items():
        if key in target:
            mapping.setdefault(color.lower(), target[key])
    return re.sub(r'#[0-9a-fA-F]{6}\b', lambda match: mapping.get(match.group().lower(), match.group()), style)


def themed(style):
    return Template(style).substitute(COLORS)
