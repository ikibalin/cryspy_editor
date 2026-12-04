"""Window "AI assistant: book of complaints and suggestions": the book of
what made the work of the AI agents hard (assistant_complaints), the
consent of the person to keep it, the correction of its text and the
letter to the developers.

Without the consent (by default) there is no book: the window explains
what it is and proposes to keep it. Taking the consent back deletes the
book from the computer.
"""
import traceback
from typing import Callable, Optional

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import QObject, QThread, pyqtSignal
from cryspy_editor import error_guard

from cryspy_editor.widgets.assistant_complaints import (
    BOOK_HEADING,
    ComplaintsBook,
    DEVELOPER_EMAIL,
    form_issue_url,
    form_mail_url,
    is_book_full,
    is_complaints_book_on,
    read_book,
    set_complaints_book_on,
    summarize_book,
    take_book_path,
    write_book,
)

WINDOW_TITLE = "AI assistant: book of complaints and suggestions"
BOOK_CONSENT = (
    "Keep the book of complaints and suggestions of the AI Assistant?\n\n"
    "What makes the work of the AI agents hard is written on this computer to the file\n{path}:\n"
    "the actions of the assistant that failed (with their arguments), the complaints of the assistant "
    "about CrysPy and of R@R about the assistant, with your requests.\n\n"
    "You read and correct the book in this window. Nothing is sent by itself: \"Send by e-mail...\" "
    "opens a letter in your mail program, \"Open a GitHub issue...\" a page of a new issue in your "
    "browser; you read it and send it or not. Switching the book off deletes it from this computer.")
ISSUE_WARNING = ("A GitHub issue is public: everybody can read it, and you need a GitHub account to send it. "
                 "The paths of files and the e-mail addresses are left out; \"Summarize by AI\" removes the other "
                 "personal information first. Without an account, send the book by e-mail.\n\n"
                 "Open the page of a new issue of CrysPy Editor with the book?")
NO_BROWSER = "No browser could be opened. Send the book by e-mail, please."
BOOK_DELETE = "Delete the book of complaints and suggestions from this computer?"
BOOK_CLEAR = "Delete all complaints of the book? Only its heading is left."
BOOK_NO_MAIL = f"No mail program could be opened. Send the file {{path}} to {DEVELOPER_EMAIL}, please."
NOTHING_TO_SEND = "The book has no complaints yet: there is nothing to send."
HINT_OFF = ("The book is off: nothing is collected. Switch it on to keep what makes the work of the AI agents "
            "hard and to send it to the developers of CrysPy.")
HINT_ON = "The book is the file {path}. Correct it here before sending; it is saved when the window is closed."
HINT_FULL = ("The book is full: nothing more is collected. Send it to the developers and clear it, or switch it "
             "off to delete it. ")
CHECK_TEXT = "Keep the book of complaints and suggestions (on this computer)"
SUMMARY_TIP = ("The loaded model rewrites the book as a short report for debugging CrysPy and CrysPy Editor, "
               "without personal information; Ctrl+Z returns the book before the window is closed.")
NO_MODEL = "Load a model (menu AI assistant) to summarize the book."
SUMMARY_WORKING = "The model summarizes the book..."


class SummaryWorker(QObject):
    """summarize_book in a background thread."""

    finished = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, model, text: str):
        super().__init__()
        self.model, self.text = model, text

    def run(self):
        try:
            self.finished.emit(summarize_book(self.model, self.text))
        except BaseException as e:  # noqa: BLE001 - the thread must end with a signal
            traceback.print_exc()
            self.error.emit(f"{type(e).__name__}: {e}")


class ComplaintsDialog(QtWidgets.QDialog):
    summary_running = pyqtSignal(bool)  # the model is used by the summary: the chat waits

    """d_setup and save_settings: the settings of the program; take_model()
    -> (the loaded model or None, the reason why there is none) for
    "Summarize by AI"."""

    def __init__(self, d_setup: dict, save_settings, parent=None, take_model: Optional[Callable] = None):
        super().__init__(parent)
        self.take_model = take_model
        self.thread, self.worker = None, None
        self.setWindowTitle(WINDOW_TITLE)
        self.d_setup = d_setup
        self.save_settings = save_settings
        self.check_book = QtWidgets.QCheckBox(CHECK_TEXT)
        self.check_book.setChecked(is_complaints_book_on())  # the setting read by the assistant
        self.check_book.toggled.connect(self.set_book)
        self.label_hint = QtWidgets.QLabel()
        self.label_hint.setWordWrap(True)
        self.text_book = QtWidgets.QPlainTextEdit()
        self.button_send = QtWidgets.QPushButton("Send by e-mail...")
        self.button_send.setToolTip(f"A letter to {DEVELOPER_EMAIL} with the book, opened in your mail program "
                                    "(private, for everybody)")
        self.button_send.clicked.connect(self.send_book)
        self.button_issue = QtWidgets.QPushButton("Open a GitHub issue...")
        self.button_issue.setToolTip("The page of a new issue of CrysPy Editor with the book, in your browser "
                                     "(public, needs a GitHub account)")
        self.button_issue.clicked.connect(self.open_issue)
        self.button_summary = QtWidgets.QPushButton("Summarize by AI")
        self.button_summary.setToolTip(SUMMARY_TIP)
        self.button_summary.clicked.connect(self.summarize)
        self.button_clear = QtWidgets.QPushButton("Clear")
        self.button_clear.setToolTip("Delete all complaints, only the heading of the book is left")
        self.button_clear.clicked.connect(self.clear_book)
        button_close = QtWidgets.QPushButton("Close")
        button_close.clicked.connect(self.close)
        layout_buttons = QtWidgets.QHBoxLayout()
        layout_buttons.addWidget(self.button_send)
        layout_buttons.addWidget(self.button_issue)
        layout_buttons.addWidget(self.button_summary)
        layout_buttons.addWidget(self.button_clear)
        layout_buttons.addStretch(1)
        layout_buttons.addWidget(button_close)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.check_book)
        layout.addWidget(self.label_hint)
        layout.addWidget(self.text_book, 1)
        layout.addLayout(layout_buttons)
        self.resize(760, 520)
        self.load_book()

    def is_on(self) -> bool:
        return self.check_book.isChecked()

    def load_book(self):
        """The text of the book and the state of the window by the consent."""
        flag_on = self.is_on()
        self.text_loaded = read_book() if flag_on else ""  # the corrections of the person are the difference
        self.text_book.setPlainText(self.text_loaded)
        self.text_book.setEnabled(flag_on)
        self.button_send.setEnabled(flag_on)
        self.button_issue.setEnabled(flag_on)
        self.button_clear.setEnabled(flag_on)
        self.button_summary.setEnabled(flag_on and self.thread is None)
        self.load_hint()

    def show_book(self):
        """Show the window; without a book, the explanation and the proposal
        to keep it come over it."""
        self.load_book()
        self.show()
        self.raise_()
        if not self.is_on():
            QtCore.QTimer.singleShot(0, self.propose_book)

    def propose_book(self):
        if not self.is_on() and self.ask_consent():
            self.set_check(True)
            self.apply_consent(True)

    def ask_consent(self) -> bool:
        answer = QtWidgets.QMessageBox.question(
            self, WINDOW_TITLE, BOOK_CONSENT.format(path=take_book_path()),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        return answer == QtWidgets.QMessageBox.Yes

    def set_check(self, flag: bool):
        self.check_book.blockSignals(True)
        self.check_book.setChecked(flag)
        self.check_book.blockSignals(False)

    def set_book(self, flag: bool):
        """The consent given (the book is created) or taken back (the book
        is deleted and the program is as by default)."""
        if flag and not self.ask_consent():
            self.set_check(False)
            return
        if not flag and self.has_complaints() and QtWidgets.QMessageBox.question(
                self, WINDOW_TITLE, BOOK_DELETE, QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            self.set_check(True)
            return
        self.apply_consent(flag)

    def apply_consent(self, flag: bool):
        set_complaints_book_on(flag, self.d_setup)
        self.save_settings()
        self.load_book()

    def clear_book(self):
        """All complaints deleted (a model wrote many useless ones): only the
        heading is left."""
        if QtWidgets.QMessageBox.question(
                self, WINDOW_TITLE, BOOK_CLEAR, QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        ComplaintsBook().clear()
        self.load_book()

    def summarize(self):
        """The book rewritten by the loaded model, in the text field (the
        person reads it, Ctrl+Z returns the book; it is saved on closing)."""
        model, reason = self.take_model() if self.take_model is not None else (None, NO_MODEL)
        if model is None:
            QtWidgets.QMessageBox.information(self, WINDOW_TITLE, reason or NO_MODEL)
            return
        if not self.has_complaints():
            QtWidgets.QMessageBox.information(self, WINDOW_TITLE, NOTHING_TO_SEND)
            return
        self.button_summary.setEnabled(False)
        self.text_book.setReadOnly(True)
        self.label_hint.setText(SUMMARY_WORKING)
        self.worker = SummaryWorker(model, self.text_book.toPlainText())
        self.thread = QThread()
        error_guard.prepare_thread(self.thread)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.on_summary)
        self.worker.error.connect(self.on_summary_error)
        self.summary_running.emit(True)
        self.thread.start()

    def _end_thread(self):
        self.thread.quit()
        self.thread.wait()
        self.thread, self.worker = None, None
        self.summary_running.emit(False)
        self.text_book.setReadOnly(False)
        self.button_summary.setEnabled(self.is_on())

    def on_summary(self, text: str):
        self._end_thread()
        cursor = self.text_book.textCursor()  # as an edit: Ctrl+Z returns the book
        cursor.select(QtGui.QTextCursor.Document)
        cursor.insertText(text)
        self.label_hint.setText(HINT_ON.format(path=take_book_path()))
        if not self.isVisible():  # closed while the model worked
            self.save_edits()

    def on_summary_error(self, msg: str):
        self._end_thread()
        self.load_hint()
        QtWidgets.QMessageBox.warning(self, WINDOW_TITLE, f"The summary failed: {msg}")

    def load_hint(self):
        s_full = HINT_FULL if self.is_on() and is_book_full() else ""
        self.label_hint.setText(s_full + HINT_ON.format(path=take_book_path()) if self.is_on() else HINT_OFF)

    def has_complaints(self) -> bool:
        return self.text_book.toPlainText().replace(BOOK_HEADING, "").strip() != ""

    def save_edits(self):
        """The corrections of the person are written to the book, with the
        complaints the agents added meanwhile (the window may stay open
        during a chat)."""
        text = self.text_book.toPlainText()
        if not self.is_on() or text.strip() == self.text_loaded.strip():
            return
        l_loaded = self.text_loaded.split("\n")
        l_new = [line for line in read_book().split("\n") if line.strip() and line not in l_loaded]
        if l_new:
            text = "\n".join([text.rstrip("\n")] + l_new)
        write_book(text)
        self.text_loaded = read_book()

    def send_book(self):
        """A letter to the developers with the book (or its end) in the mail
        program of the person, who sends it."""
        self.save_edits()
        if not self.has_complaints():
            QtWidgets.QMessageBox.information(self, WINDOW_TITLE, NOTHING_TO_SEND)
            return
        url = form_mail_url(self.text_book.toPlainText(), take_book_path())
        if not QtGui.QDesktopServices.openUrl(QtCore.QUrl(url)):
            QtWidgets.QMessageBox.information(self, WINDOW_TITLE, BOOK_NO_MAIL.format(path=take_book_path()))

    def open_issue(self):
        """The page of a new issue of CrysPy Editor with the book, in the
        browser of the person, who sends it or not (public: asked first)."""
        self.save_edits()
        if not self.has_complaints():
            QtWidgets.QMessageBox.information(self, WINDOW_TITLE, NOTHING_TO_SEND)
            return
        if QtWidgets.QMessageBox.question(
                self, WINDOW_TITLE, ISSUE_WARNING, QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        if not QtGui.QDesktopServices.openUrl(QtCore.QUrl(form_issue_url(self.text_book.toPlainText()))):
            QtWidgets.QMessageBox.information(self, WINDOW_TITLE, NO_BROWSER)

    def hideEvent(self, event):
        """Saved however the window is closed (Close, the cross, Escape)."""
        self.save_edits()
        super().hideEvent(event)
