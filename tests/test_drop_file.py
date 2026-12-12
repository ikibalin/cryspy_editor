"""A .rcif or .cif file dropped on the main window is opened instead of the
current one."""
import os

from PyQt5 import QtCore, QtGui, QtWidgets

from cryspy_editor.ceditor import take_dropped_file_name

DIR_EXAMPLES = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "examples")
F_EXAMPLE = os.path.join(DIR_EXAMPLES, "Fe3O4_5T_powder_1d", "main.rcif")


def form_mime_data(*l_file_name):
    mime_data = QtCore.QMimeData()
    mime_data.setUrls([QtCore.QUrl.fromLocalFile(f) for f in l_file_name])
    return mime_data


def drop_on(widget, mime_data):
    """Drag the data on the widget and drop it; whether the drag is
    accepted."""
    position = QtCore.QPoint(5, 5)
    enter = QtGui.QDragEnterEvent(
        position, QtCore.Qt.CopyAction, mime_data,
        QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, enter)
    if not enter.isAccepted():
        return False
    drop = QtGui.QDropEvent(
        QtCore.QPointF(position), QtCore.Qt.CopyAction, mime_data,
        QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, drop)
    return drop.isAccepted()


def test_take_dropped_file_name(tmp_path):
    f_cif = tmp_path / "a.CIF"
    f_cif.write_text("data_a\n")
    f_txt = tmp_path / "b.txt"
    f_txt.write_text("")
    assert take_dropped_file_name(form_mime_data(str(f_txt), str(f_cif))) \
        == str(f_cif)
    assert take_dropped_file_name(form_mime_data(str(f_txt))) is None
    assert take_dropped_file_name(
        form_mime_data(str(tmp_path / "missing.rcif"))) is None
    text_data = QtCore.QMimeData()
    text_data.setText("some text")
    assert take_dropped_file_name(text_data) is None


def test_dropped_file_replaces_current(editor_window):
    title_before = editor_window.windowTitle()
    # dropped on the text field: the file is opened, its path not inserted
    text_before = editor_window.text_edit.toPlainText()
    assert drop_on(editor_window.text_edit, form_mime_data(F_EXAMPLE))
    assert editor_window.windowTitle() == "CrysPy Editor: main.rcif"
    assert editor_window.windowTitle() != title_before
    assert editor_window.d_setup["data_file_name"] == F_EXAMPLE
    assert editor_window.cthread.work_dir == os.path.dirname(F_EXAMPLE)
    assert F_EXAMPLE not in editor_window.text_edit.toPlainText().replace(
        text_before, "")


def test_other_files_are_not_opened(editor_window, tmp_path):
    f_txt = tmp_path / "notes.txt"
    f_txt.write_text("notes")
    file_before = editor_window.d_setup["data_file_name"]
    drop_on(editor_window, form_mime_data(str(f_txt)))
    assert editor_window.d_setup["data_file_name"] == file_before


def test_no_drop_while_calculation_runs(editor_window, monkeypatch):
    file_before = editor_window.d_setup["data_file_name"]
    monkeypatch.setattr(editor_window.cthread, "isRunning", lambda: True)
    assert not drop_on(editor_window, form_mime_data(F_EXAMPLE))
    assert editor_window.d_setup["data_file_name"] == file_before
