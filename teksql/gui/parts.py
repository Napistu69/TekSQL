"""Small TekSQL building blocks on top of the glass kit: wrapping rows, a labelled switch, text helpers."""
from __future__ import annotations

import html

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from .theme.flowlayout import FlowLayout
from .theme.layout import px
from .theme.manager import css_color, manager
from .theme.widgets import ToggleSwitch, label

ZWSP = "\u200b"


class FlowBox(QWidget):
    """A row that wraps. It asks for room for everything on one line (so it stays one line when there is room),
    but needs only its widest item (so it wraps instead of pushing the page wider). Same as TekPad's."""

    def sizeHint(self) -> QSize:
        lay = self.layout()
        items = [lay.itemAt(i) for i in range(lay.count())]
        items = [it for it in items if it.widget() is None or not it.widget().isHidden()]
        if not items:
            return super().sizeHint()
        m = lay.contentsMargins()
        w = sum(it.sizeHint().width() for it in items) + lay.spacing() * (len(items) - 1) + m.left() + m.right()
        h = max(it.sizeHint().height() for it in items) + m.top() + m.bottom()
        return QSize(w, h)


def flow_box(spacing: int = 8) -> tuple[QWidget, FlowLayout]:
    w = FlowBox()
    f = FlowLayout(w, spacing=spacing)
    f.setContentsMargins(0, 0, 0, 0)
    sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    sp.setHeightForWidth(True)
    w.setSizePolicy(sp)
    return w, f


class LabeledToggle(QWidget):
    """A switch with its words beside it. Clicking the words flips it too."""
    toggled = Signal(bool)

    def __init__(self, text: str, on: bool, tip: str = ""):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(px(8))
        self.switch = ToggleSwitch(on)
        self.text = label(text)
        h.addWidget(self.switch, 0, Qt.AlignVCenter)
        h.addWidget(self.text, 0, Qt.AlignVCenter)
        self.switch.toggled.connect(self.toggled.emit)
        self.setToolTip(tip)
        self.setAccessibleName(text)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def isChecked(self) -> bool:
        return self.switch.isChecked()

    def setChecked(self, on: bool):
        self.switch.setChecked(on)

    def mousePressEvent(self, e):
        self.switch.toggle()


def breakable(path: str) -> str:
    """A path that a wrapping label may break after each folder separator (long paths have no spaces)."""
    return (path or "").replace("\\", "\\" + ZWSP).replace("/", "/" + ZWSP)


def solid(value: str) -> str:
    """'#rrggbb' for any theme colour (rich text in Qt does not read rgba())."""
    return css_color(value).name()


def esc(text: str) -> str:
    return html.escape(text or "", quote=False)


def marked(text: str, spans) -> str:
    """HTML for `text` with the (start, end) spans highlighted in the theme's gold, line breaks kept."""
    t = manager().theme
    on, fg = solid(t.action), solid(t.action_text)
    out, pos = [], 0
    for s, e in spans:
        if s < pos:
            continue
        out.append(esc(text[pos:s]))
        out.append(f'<span style="background-color:{on}; color:{fg};">{esc(text[s:e])}</span>')
        pos = e
    out.append(esc(text[pos:]))
    return "".join(out)          # put it in a white-space: pre-wrap block so line breaks and spaces stay


def dim_colour() -> QColor:
    return QColor(solid(manager().theme.text_dim))
