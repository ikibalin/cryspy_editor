"""The report of R@R given to the model and shown in the View tab (functions
without the item _report_md of CrysPy, so they run with any CrysPy)."""
import base64

import cryspy
import pytest

from cryspy_editor.widgets.assistant_report import (
    CONTEXT_CUT,
    LABELS,
    SessionReport,
    form_report_context,
)


def form_report(n_session: int, n_step: int, labels: dict = LABELS) -> str:
    l_text = [""]

    def write(text: str) -> bool:
        l_text[0] = text
        return True
    for i_session in range(n_session):
        session = SessionReport(l_text[0], labels, write)
        for i_step in range(n_step):
            # a result line looking like a heading stays inside its code block
            session.add_step(f"reason {i_session}.{i_step}", "calculate", {},
                             f"chi_sq/n = {i_step}\n### not a heading {i_session}.{i_step}")
        session.finish(f"Conclusion of session {i_session}.", f"stop {i_session}")
    return l_text[0]


def test_context_has_the_conclusions_of_earlier_sessions_and_the_last_one_in_full():
    report = form_report(3, 2)
    context = form_report_context(report)
    for i_session in range(3):
        assert f"## R@R {i_session + 1} · " in context
        assert f"Conclusion of session {i_session}." in context and f"stop {i_session}" in context
    # the steps of the earlier sessions are left out, those of the last one kept
    assert "reason 0.0" not in context and "not a heading 1.1" not in context
    assert context.count("(2 steps of this session are left out here.)") == 2
    assert "reason 2.0" in context and "### not a heading 2.1" in context


def test_context_steps_are_found_in_any_language_of_the_labels():
    labels = dict(LABELS, step="Étape", conclusion="Conclusion", stop="Raison de l'arrêt")
    context = form_report_context(form_report(2, 1, labels))
    assert "### Étape 1:" in context and context.count("### Étape 1:") == 1


def test_context_is_limited():
    report = form_report(30, 10)
    context = form_report_context(report, n_max=3000)
    assert len(report) > 30000
    assert len(context) <= 3000 + len(CONTEXT_CUT) + 2
    assert context.startswith(CONTEXT_CUT) and "Conclusion of session 29." in context
    # a long last session loses its steps before the start of the report is cut
    context = form_report_context(form_report(1, 40), n_max=3000)
    assert "reason 0.0" not in context and "Conclusion of session 0." in context
    assert not context.startswith(CONTEXT_CUT)
    assert form_report_context("") == ""


def test_context_without_images():
    s_data = base64.b64encode(b"\x89PNG not really").decode("ascii")
    context = form_report_context(f"# Analysis report\n\n![pnd: fit](data:image/png;base64,{s_data})")
    assert "![pnd: fit](image)" in context and s_data not in context


@pytest.mark.skipif(not hasattr(cryspy, "md_to_html"), reason="CrysPy without md_to_html")
def test_view_shows_images_of_the_report(qapp):
    """The View tab is a QLabel with the html of md_to_html: Qt decodes the
    data:image/png;base64 images itself (QtGui, the same on every platform)."""
    from PyQt5 import QtCore, QtGui, QtWidgets
    image = QtGui.QImage(40, 30, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor("red"))
    byte_array = QtCore.QByteArray()
    buffer = QtCore.QBuffer(byte_array)
    buffer.open(QtCore.QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    s_data = base64.b64encode(bytes(byte_array)).decode("ascii")
    label = QtWidgets.QLabel()
    label.setText(cryspy.md_to_html(f"![fit](data:image/png;base64,{s_data})"))
    assert label.sizeHint().width() >= 40 and label.sizeHint().height() >= 30
    label.setText(cryspy.md_to_html("![fit](data:image/png;base64,AAAA)"))  # not an image
    assert label.sizeHint().width() < 40


def test_file_keeps_the_images_of_the_last_session_only():
    l_text = [""]

    def write(text: str) -> bool:
        l_text[0] = text
        return True
    for i_session in range(3):
        session = SessionReport(l_text[0], LABELS, write)
        session.finish(f"Conclusion {i_session}.", "stop")
        session.add_figures(f"### Figures\n\n![pnd {i_session}: fit](data:image/png;base64,AAAA{i_session})")
    report = l_text[0]
    assert report.count("](data:image/png;base64,") == 1 and "AAAA2" in report
    assert "*[pnd 0: fit]*" in report and "*[pnd 1: fit]*" in report
    # a session without figures keeps the images of the one before
    session = SessionReport(report, LABELS, write)
    session.finish("No calculation.", "stop")
    assert "AAAA2" in l_text[0]
