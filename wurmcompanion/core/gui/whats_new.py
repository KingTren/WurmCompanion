"""What's new page: shows the bundled CHANGELOG.md (newest version first) in a dialog.

Opened from the "What's new" button in the header, and once on its own after the app was updated to a new version.
Read-only: it shows a text file that ships with the app."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QTextBrowser, QVBoxLayout

from .. import changelog
from ... import TITLE, __version__

MISSING_TEXT = ("The changelog file could not be found in this copy of Wurm Companion.\n\n"
                "All release notes are on the project GitHub releases page.")


def escape_angle_brackets(md: str) -> str:
    """Show '<date>'-style placeholders as text: Markdown would otherwise read them as HTML tags and drop them (and
    whatever follows). Code spans keep their text as written, so they are left alone."""
    import re
    parts = re.split("(" + chr(96) + "[^" + chr(96) + "]*" + chr(96) + ")", md)
    return "".join(p if p.startswith(chr(96)) else p.replace("<", "&lt;").replace(">", "&gt;") for p in parts)


class WhatsNewDialog(QDialog):
    def __init__(self, ctl, parent=None, after_update: bool = False, text: Optional[str] = None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("%s - What's new" % TITLE)
        self.resize(820, 620)
        v = QVBoxLayout(self)
        head = QHBoxLayout()
        title = QLabel("What's new in %s %s" % (TITLE, __version__) if after_update else "What's new")
        f = title.font(); f.setPointSizeF(max(12.0, f.pointSizeF() + 3)); f.setBold(True); title.setFont(f)
        head.addWidget(title)
        head.addStretch(1)
        ver = QLabel("Installed: v%s" % __version__); ver.setObjectName("muted")
        head.addWidget(ver)
        v.addLayout(head)
        if after_update:
            note = QLabel("%s was updated. Here is what changed, newest version first." % TITLE)
            note.setWordWrap(True); note.setObjectName("muted")
            v.addWidget(note)
        self.view = QTextBrowser()
        self.view.setObjectName("whatsnew")
        self.view.setOpenExternalLinks(True)
        self.view.setReadOnly(True)
        raw = changelog.load_changelog() if text is None else text
        self.markdown = changelog.ordered_markdown(raw) if raw else ""
        if self.markdown:
            self.view.document().setDefaultStyleSheet(
                "h1 { font-size: 20px; } h2 { font-size: 17px; margin-top: 14px; } li { margin-bottom: 4px; }")
            self.view.setMarkdown(escape_angle_brackets(self.markdown))
        else:
            self.view.setPlainText(MISSING_TEXT)
        self.view.moveCursor(QTextCursor.Start)
        v.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.c_auto = QCheckBox("Show this page automatically after an update")
        self.c_auto.setChecked(bool(getattr(ctl.settings, "whats_new_auto", True)))
        self.c_auto.toggled.connect(self._auto_toggled)
        row.addWidget(self.c_auto)
        row.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        row.addWidget(bb)
        v.addLayout(row)

    def _auto_toggled(self, on: bool):
        s = self.ctl.settings
        if bool(getattr(s, "whats_new_auto", True)) != bool(on):
            s.whats_new_auto = bool(on)
            try:
                self.ctl.save()
            except Exception:
                pass

    def shown_text(self) -> str:
        return self.view.toPlainText()
