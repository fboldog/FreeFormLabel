"""Main window: toolbars, file handling and startup."""

import json
import sys
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QAction, QActionGroup, QFont, QIcon, QKeySequence, QTextCharFormat
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFontComboBox, QLabel,
    QMainWindow, QMessageBox, QToolBar,
)

from . import printing, update
from .editor import BOTTOM, DEFAULT_MARGINS, MAX_PT, MIDDLE, MIN_PT, TOP, LabelView, Margins
from .labels import DEFAULT_CODE, LABELS
from .markdown import to_html, to_markdown
from .paste import insert_html
from .printdialog import PrintDialog
from .settings import saved_margins

FILTER = "Labels (*.label)"
MARKDOWN = (".md", ".markdown")
OPEN_FILTER = "Labels and Markdown (*.label *.md *.markdown);;Labels (*.label);;Markdown (*.md *.markdown)"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.path: Path | None = None  # the .label file that Save writes to
        self.imported: Path | None = None  # Markdown source: names new files, never overwritten
        self.view = LabelView()
        self.setCentralWidget(self.view)
        self.doc = self.view.text.document()

        self._build_file_menu()
        self._build_label_bar()
        self.addToolBarBreak()
        self._build_margin_bar()
        self.addToolBarBreak()
        self._build_format_bar()

        self.view.changed.connect(self._update_status)
        self.view.text.cursorMoved.connect(self._show_format)
        self.doc.contentsChanged.connect(self._show_format)
        self.doc.modificationChanged.connect(self.setWindowModified)

        self.size_combo.setCurrentIndex(self.size_combo.findData(DEFAULT_CODE))
        self._pick_label()
        self._show_format()
        self.doc.setModified(False)
        self._update_title()
        self.resize(1040, 700)
        self.toolbars_fitted = False
        self.view.focus_text()

    # --- construction -----------------------------------------------------

    def _action(self, text, slot, shortcut=None, tip=None, checkable=False):
        action = QAction(text, self)
        action.setCheckable(checkable)
        action.triggered.connect(slot)
        if shortcut:
            action.setShortcut(shortcut)
        if tip:
            hint = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            action.setToolTip(f"{tip} ({hint})" if hint else tip)
        return action

    def _build_file_menu(self):
        keys = QKeySequence.StandardKey
        menu = self.menuBar().addMenu("&File")
        menu.addAction(self._action("&New", lambda: self.new(), keys.New))
        menu.addAction(self._action("&Open…", lambda: self.open(), keys.Open))
        menu.addAction(self._action("&Save", lambda: self.save(), keys.Save))
        menu.addAction(self._action("Save &as…", lambda: self.save_as(), "Ctrl+Shift+S"))
        menu.addSeparator()
        self.export_action = self._action("&Export PDF…", lambda: self.export(), "Ctrl+E",
                                          "Export the label as a PDF")
        menu.addAction(self.export_action)
        self.print_action = None
        if printing.available():
            self.print_action = self._action("&Print…", lambda: self.print(), keys.Print,
                                             "Print on a label printer")
            menu.addAction(self.print_action)
        menu.addAction(self._action("Export &Markdown…", lambda: self.export_markdown()))
        menu.addSeparator()
        menu.addAction(self._action("&Quit", self.close, "Ctrl+Q"))

        edit = self.menuBar().addMenu("&Edit")
        edit.addAction(self._action("&Paste", lambda: self.view.text.paste(), keys.Paste))
        edit.addAction(self._action("Paste &without formatting",
                                    lambda: self.view.text.paste(formatted=False),
                                    "Ctrl+Shift+V"))
        self.updater = None
        if update.supported():
            self.updater = update.Updater(self)
            helping = self.menuBar().addMenu("&Help")
            helping.addAction(self._action("&Check for updates…", lambda: self.updater.check()))
            daily = self._action("Check &automatically", self.updater.set_automatic,
                                 checkable=True)
            daily.setChecked(self.updater.automatic())
            helping.addAction(daily)

    def _mm_spin(self, low, high, step):
        spin = QDoubleSpinBox(minimum=low, maximum=high, singleStep=step, decimals=1)
        spin.setSuffix(" mm")
        spin.setKeyboardTracking(False)
        return spin

    def _build_label_bar(self):
        bar = QToolBar("Label", movable=False)
        self.addToolBar(bar)
        self.size_combo = QComboBox()
        self.size_combo.setMaxVisibleItems(30)
        for label in LABELS:
            self.size_combo.addItem(label.title, label.code)
        self.size_combo.addItem("Custom size", None)
        self.size_combo.activated.connect(self._pick_label)

        self.width_spin = self._mm_spin(5, 300, 1)
        self.height_spin = self._mm_spin(5, 300, 1)
        self.auto_fit = QCheckBox("Auto-fit")
        self.auto_fit.setChecked(True)
        self.auto_fit.setToolTip("Rescale the text whenever the label size changes")
        for spin in (self.width_spin, self.height_spin):
            spin.valueChanged.connect(self._geometry_edited)

        bar.addWidget(QLabel(" Label: "))
        bar.addWidget(self.size_combo)
        bar.addWidget(QLabel("  Width: "))
        bar.addWidget(self.width_spin)
        bar.addWidget(QLabel("  Height: "))
        bar.addWidget(self.height_spin)
        bar.addAction(self._action("⟳ Rotate", self._rotate, tip="Swap width and height"))
        bar.addSeparator()
        bar.addWidget(self.auto_fit)

    def _build_margin_bar(self):
        bar = QToolBar("Margins", movable=False)
        self.addToolBar(bar)
        bar.addWidget(QLabel(" Margins: "))
        self.margin_spins = {}
        for side, value in self.view.margins._asdict().items():
            spin = self._mm_spin(0, 20, 0.5)
            spin.setValue(value)
            spin.valueChanged.connect(self._margin_edited)
            self.margin_spins[side] = spin
            bar.addWidget(QLabel(f"  {side.capitalize()}: "))
            bar.addWidget(spin)
        self.link_margins = QCheckBox("Same on all sides")
        self.link_margins.setChecked(True)
        self.link_margins.setToolTip("Changing one margin changes all four")
        self.link_margins.toggled.connect(self._link_toggled)
        bar.addSeparator()
        bar.addWidget(self.link_margins)

    def _show_margins(self, margins):
        for spin, value in zip(self.margin_spins.values(), margins):
            with QSignalBlocker(spin):
                spin.setValue(value)

    def _margin_edited(self, value):
        if self.link_margins.isChecked():
            self._show_margins([value] * 4)
        self._geometry_edited()

    def _link_toggled(self, linked):
        if linked:
            self._margin_edited(self.margin_spins["left"].value())

    def _build_format_bar(self):
        bar = QToolBar("Format", movable=False)
        self.addToolBar(bar)
        self.font_combo = QFontComboBox()
        self.font_combo.textActivated.connect(self._set_family)
        self.pt_spin = QDoubleSpinBox(minimum=MIN_PT, maximum=MAX_PT, decimals=1)
        self.pt_spin.setSuffix(" pt")
        self.pt_spin.setKeyboardTracking(False)
        self.pt_spin.valueChanged.connect(self._set_points)
        bar.addWidget(self.font_combo)
        bar.addWidget(self.pt_spin)
        bar.addSeparator()

        self.bold = self._action("B", self._set_bold, "Ctrl+B", "Bold", True)
        self.italic = self._action("I", self._set_italic, "Ctrl+I", "Italic", True)
        self.underline = self._action("U", self._set_underline, "Ctrl+U", "Underline", True)
        for action, setter in ((self.bold, QFont.setBold), (self.italic, QFont.setItalic),
                               (self.underline, QFont.setUnderline)):
            font = QFont()
            setter(font, True)
            action.setFont(font)
            bar.addAction(action)
        bar.addSeparator()

        flags = Qt.AlignmentFlag
        self.halign = self._choices(bar, self.view.set_alignment, (
            ("Left", flags.AlignLeft, "Ctrl+L"),
            ("Center", flags.AlignHCenter, "Ctrl+Shift+C"),
            ("Right", flags.AlignRight, "Ctrl+R"),
            ("Justify", flags.AlignJustify, "Ctrl+J")))
        bar.addSeparator()
        self.valign = self._choices(bar, self._set_valign, (
            ("Top", TOP, None), ("Middle", MIDDLE, None), ("Bottom", BOTTOM, None)))
        bar.addSeparator()
        bar.addAction(self._action("Fit text", self._fit, "Ctrl+T",
                                   "Make the text as large as the label allows"))
        bar.addSeparator()
        bar.addAction(self.export_action)
        if self.print_action:
            bar.addAction(self.print_action)

    def _choices(self, bar, slot, entries):
        group, actions = QActionGroup(self), {}
        for text, value, shortcut in entries:
            action = self._action(text, lambda _=False, v=value: slot(v), shortcut,
                                  "Make lines equally wide" if text == "Justify"
                                  else f"Align {text.lower()}", True)
            group.addAction(action)
            bar.addAction(action)
            actions[value] = action
        return actions

    # --- label geometry ---------------------------------------------------

    def _pick_label(self, _index=None):
        code = self.size_combo.currentData()
        label = next((item for item in LABELS if item.code == code), None)
        if label:
            self._recall_margins(label.width, label.height)
            self._set_size(label.width, label.height)
        else:
            self.width_spin.setFocus()

    def _set_size(self, width, height):
        with QSignalBlocker(self.width_spin), QSignalBlocker(self.height_spin):
            self.width_spin.setValue(width)
            self.height_spin.setValue(height)
        self._geometry_edited()

    def _rotate(self):
        width, height = self.height_spin.value(), self.width_spin.value()
        self._recall_margins(width, height)
        self._set_size(width, height)

    def _recall_margins(self, width, height):
        """Use this size's calibrated margins, and never those of another size."""
        margins = saved_margins(width, height)
        if margins is None and not self.link_margins.isChecked():
            margins = DEFAULT_MARGINS
        if margins:
            self._show_margins(margins)
            self._show_link(margins)

    def _use_margins(self, margins):
        self._show_margins(margins)
        self._show_link(margins)
        self._geometry_edited()

    def _show_link(self, margins):
        with QSignalBlocker(self.link_margins):
            self.link_margins.setChecked(len(set(margins)) == 1)

    def _geometry_edited(self, _value=None):
        lines = self.view.line_count()  # before a narrower label wraps the text
        self.view.set_geometry(self.width_spin.value(), self.height_spin.value(),
                               Margins(*(s.value() for s in self.margin_spins.values())))
        if self.auto_fit.isChecked():
            self.view.fit_text(lines)
        self._match_combo()
        self.doc.setModified(True)

    def _match_combo(self):
        """Show the label type for the current size, in either orientation."""
        size = {self.width_spin.value(), self.height_spin.value()}
        current = self.size_combo.currentData()
        matches = [item.code for item in LABELS if {item.width, item.height} == size]
        code = current if current in matches else (matches[0] if matches else None)
        self.size_combo.setCurrentIndex(
            self.size_combo.findData(code) if code else self.size_combo.count() - 1)

    def _set_valign(self, value):
        self.view.set_valign(value)
        self.doc.setModified(True)

    def _fit(self):
        self.view.fit_text()
        self.view.focus_text()

    # --- text formatting --------------------------------------------------

    def _format(self, setter, value):
        fmt = QTextCharFormat()
        setter(fmt, value)
        self.view.merge_format(fmt)

    def _set_family(self, family):
        self._format(QTextCharFormat.setFontFamilies, [family])

    def _set_points(self, size):
        self._format(QTextCharFormat.setFontPointSize, size)

    def _set_bold(self, on):
        self._format(QTextCharFormat.setFontWeight, QFont.Weight.Bold if on else QFont.Weight.Normal)

    def _set_italic(self, on):
        self._format(QTextCharFormat.setFontItalic, on)

    def _set_underline(self, on):
        self._format(QTextCharFormat.setFontUnderline, on)

    def _show_format(self):
        """Make the toolbar reflect the text at the cursor."""
        cursor = self.view.text.textCursor()
        fmt = cursor.charFormat()
        default = self.doc.defaultFont()
        with QSignalBlocker(self.font_combo), QSignalBlocker(self.pt_spin):
            self.font_combo.setCurrentFont(QFont(fmt.fontFamilies() or default.families()))
            self.pt_spin.setValue(fmt.fontPointSize() or default.pointSizeF())
        self.bold.setChecked(fmt.fontWeight() >= QFont.Weight.Bold)
        self.italic.setChecked(fmt.fontItalic())
        self.underline.setChecked(fmt.fontUnderline())
        alignment = cursor.blockFormat().alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask
        self.halign.get(alignment, self.halign[Qt.AlignmentFlag.AlignLeft]).setChecked(True)
        self.valign[self.view.valign].setChecked(True)

    def _update_status(self):
        size = f"{self.view.width_mm:g} × {self.view.height_mm:g} mm"
        if self.view.overflows():
            size += "  —  ⚠ Text does not fit: it will be cut off. Use “Fit text”."
        self.statusBar().showMessage(size)

    # --- files ------------------------------------------------------------

    def _update_title(self):
        self.setWindowTitle(f"{self.path.name if self.path else 'Untitled'}[*] – FreeformLabel")
        self.setWindowModified(self.doc.isModified())

    def _error(self, title, error):
        QMessageBox.critical(self, title, str(error))

    def may_close(self) -> bool:
        if not self.doc.isModified() or self.doc.isEmpty():
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(self, "Unsaved label", "Save changes to this label?",
                                      buttons.Save | buttons.Discard | buttons.Cancel)
        if answer == buttons.Save:
            return self.save()
        return answer == buttons.Discard

    def new(self):
        if self.may_close():
            self.doc.clear()
            self.path = self.imported = None
            self.doc.setModified(False)
            self._update_title()

    def open(self):
        if not self.may_close():
            return
        name, _ = QFileDialog.getOpenFileName(self, "Open label", self._folder(), OPEN_FILTER)
        if name:
            self.load(Path(name))

    def load(self, path: Path):
        if path.suffix.lower() in MARKDOWN:
            self._load_markdown(path)
        else:
            self._load_label(path)

    def _load_markdown(self, path: Path):
        """Replace the text, keeping the current label size."""
        try:
            html = to_html(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            self._error("Cannot open Markdown", f"{path}\n\n{error}")
            return
        self.doc.clear()
        insert_html(self.view.text.textCursor(), html, self.doc.defaultFont().pointSizeF())
        if self.auto_fit.isChecked():
            self.view.fit_text()
        self._show_format()
        self.path, self.imported = None, path
        self.doc.clearUndoRedoStacks()
        self.doc.setModified(False)
        self._update_title()

    def _load_label(self, path: Path):
        try:
            self.view.load_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError) as error:
            self._error("Cannot open label", f"{path}\n\n{error}")
            return
        self._show_margins(self.view.margins)
        self._show_link(self.view.margins)
        for spin, value in ((self.width_spin, self.view.width_mm),
                            (self.height_spin, self.view.height_mm)):
            with QSignalBlocker(spin):
                spin.setValue(value)
        self._match_combo()
        self._show_format()
        self.path, self.imported = path, None
        self.doc.setModified(False)
        self._update_title()

    def save(self) -> bool:
        return self._write(self.path) if self.path else self.save_as()

    def save_as(self) -> bool:
        name = self._ask_save("Save label", ".label", FILTER)
        return self._write(name) if name else False

    def _write(self, path: Path) -> bool:
        try:
            path.write_text(json.dumps(self.view.to_dict(), indent=2, ensure_ascii=False),
                            encoding="utf-8")
        except OSError as error:
            self._error("Cannot save label", error)
            return False
        self.path = path
        self.doc.setModified(False)
        self._update_title()
        return True

    def export(self):
        path = self._ask_save("Export PDF", ".pdf", "PDF (*.pdf)")
        if not path:
            return
        try:
            self.view.export_pdf(str(path))
        except OSError as error:
            self._error("Cannot export PDF", error)
        else:
            self.statusBar().showMessage(f"Exported {path}")

    def print(self):
        dialog = PrintDialog(self, self.view, self.size_combo.currentData())
        dialog.calibrated.connect(self._use_margins)
        if not dialog.exec():
            return
        name = dialog.printer.currentText()
        try:
            message = dialog.print()
        except OSError as error:
            self._error("Cannot print", error)
        else:
            self.statusBar().showMessage(f"Sent to {name}: {message}")

    def export_markdown(self):
        path = self._ask_save("Export Markdown", ".md", "Markdown (*.md)")
        if not path:
            return
        try:
            path.write_text(to_markdown(self.doc), encoding="utf-8")
        except OSError as error:
            self._error("Cannot export Markdown", error)
        else:
            self.statusBar().showMessage(f"Exported {path}")

    def _folder(self) -> str:
        source = self.path or self.imported
        return str(source.parent if source else Path.home())

    def _ask_save(self, title, suffix, file_filter) -> Path | None:
        # The dialog adds the suffix itself, so its overwrite check sees the real name.
        source = self.path or self.imported
        stem = source.stem if source else "label"
        dialog = QFileDialog(self, title, self._folder(), file_filter)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix(suffix.lstrip("."))
        dialog.selectFile(stem + suffix)
        return Path(dialog.selectedFiles()[0]) if dialog.exec() else None

    def showEvent(self, event):
        super().showEvent(event)
        if not self.toolbars_fitted:  # the first time only: the fonts are known now
            self.toolbars_fitted = True
            needed = max(bar.sizeHint().width() for bar in self.findChildren(QToolBar))
            screen = self.screen().availableGeometry().width()
            self.resize(max(self.width(), min(needed + 10, screen)), self.height())

    def closeEvent(self, event):
        event.setAccepted(self.may_close())


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("FreeformLabel")
    app.setDesktopFileName("freeformlabel")  # Linux desktops find the icon through this
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.png"))))
    arguments = sys.argv[1:]
    if arguments[:1] == [update.FINISH] and getattr(sys, "frozen", False):
        update.finish(arguments[1:])
        return
    window = MainWindow()
    if arguments[:1] == [update.UPDATED] and getattr(sys, "frozen", False):
        arguments = arguments[1:]
        update.clean_up_soon(window)
    if arguments:
        window.load(Path(arguments[0]))
    window.show()
    if window.updater:
        window.updater.check_daily()
    sys.exit(app.exec())
