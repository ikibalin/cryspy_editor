"""The report of Rock and Roll: its parts (the analysis of R@R, the figures
and the log of the program) and its view (functions without the item
_report_md of CrysPy, so they run with any CrysPy)."""
import base64

import cryspy
import pytest

from cryspy_editor.widgets.assistant_report import (
    FIGURES_HEADING,
    LOG_HEADING,
    form_log_line,
    form_report,
    is_calculated,
    split_report,
    take_next_session,
    take_report_language,
)

ANALYSIS = "# Analysis of Fe3O4\n\nThe scale is refined: chi_sq/n 20.1 -> 13.7.\n\n## Next steps\n\nCheck the zero shift."
FIGURES = "*Figures of CrysPy at the end of the session R@R 1.*\n\n![pnd: fit](data:image/png;base64,AAAA)"
LOG = ("- 2026-12-03 10:00 · R@R 1.1: What does the file hold? → `summarize_object` ✓\n"
       "- 2026-12-03 10:01 · R@R 1.2: Refine the scale. → `refine` ✓")


def test_parts_of_the_report():
    report = form_report(ANALYSIS, FIGURES, LOG)
    assert report.index(ANALYSIS) < report.index(FIGURES_HEADING) < report.index(LOG_HEADING)
    assert split_report(report) == (ANALYSIS, FIGURES, LOG)
    # the parts are found in any order, the text of R@R is all the rest
    report_2 = f"{LOG_HEADING}\n\n{LOG}\n\n{FIGURES_HEADING}\n\n{FIGURES}"
    assert split_report(ANALYSIS + "\n\n" + report_2) == (ANALYSIS, FIGURES, LOG)
    assert split_report("") == ("", "", "")
    assert form_report("", "", "") == ""
    assert form_report(ANALYSIS, "", "") == ANALYSIS + "\n"
    # "## Log of R@R" inside a line is not a heading
    assert split_report(f"The {LOG_HEADING} is kept.") == (f"The {LOG_HEADING} is kept.", "", "")


def test_sessions_are_counted_in_the_log_and_in_older_reports():
    assert take_next_session("") == 1
    assert take_next_session(form_report(ANALYSIS, "", LOG)) == 2
    assert take_next_session("# Report\n\n## R@R 3 · 2026-11-30 10:00\n\nText.") == 4  # the report of 0.21.x


def test_log_line_has_the_actions_really_done():
    l_action = [("calculate", {}, "chi_sq/n = 2.3"), ("refine", {"a": 1}, "Error: no parameter")]
    line = form_log_line(2, 3, "Calculate\nand refine.", l_action, False)
    assert line.endswith("R@R 2.3: Calculate and refine. → `calculate` ✓, `refine` ✗")
    assert form_log_line(1, 1, "Hi", [], False).endswith("→ no action")
    assert form_log_line(1, 1, "Hi", [], True).endswith("→ asks a question")
    assert "..." in form_log_line(1, 1, "x" * 500, [], False)
    assert is_calculated(l_action) and not is_calculated(l_action[1:])


def test_report_language():
    assert take_report_language("") == "English"
    assert take_report_language(ANALYSIS) == "English"
    assert take_report_language("Le facteur d'échelle a été affiné, le décalage reste à vérifier.") != "English"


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
