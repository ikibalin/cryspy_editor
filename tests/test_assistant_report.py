"""The report of Rock and Roll: its parts (the analysis of R&R, the figures
and the log of the program) and its view (functions without the item
_report_md of CrysPy, so they run with any CrysPy)."""
import base64

import cryspy

from cryspy_editor.widgets.assistant_report import (
    FIGURES_HEADING,
    LOG_HEADING,
    STATE_HEADING,
    form_log_line,
    form_report,
    is_calculated,
    split_report,
    take_log_requests,
    take_next_session,
    take_report_language,
    take_report_state,
)

ANALYSIS = "# Analysis of Fe3O4\n\nThe scale is refined: chi_sq/n 20.1 -> 13.7.\n\n## Next steps\n\nCheck the zero shift."
FIGURES = "*Figures of CrysPy at the end of the session R&R 1.*\n\n![pnd: fit](data:image/png;base64,AAAA)"
LOG = ("- 2026-12-03 10:00 · R&R 1.1: What does the file hold? → `summarize_object` ✓\n"
       "- 2026-12-03 10:01 · R&R 1.2: Refine the scale. → `refine` ✓")


def test_parts_of_the_report():
    report = form_report(ANALYSIS, FIGURES, LOG)
    assert report.index(ANALYSIS) < report.index(FIGURES_HEADING) < report.index(LOG_HEADING)
    assert split_report(report) == (ANALYSIS, FIGURES, LOG)
    # the parts are found in any order, the text of R&R is all the rest
    report_2 = f"{LOG_HEADING}\n\n{LOG}\n\n{FIGURES_HEADING}\n\n{FIGURES}"
    assert split_report(ANALYSIS + "\n\n" + report_2) == (ANALYSIS, FIGURES, LOG)
    assert split_report("") == ("", "", "")
    assert form_report("", "", "") == ""
    assert form_report(ANALYSIS, "", "") == ANALYSIS + "\n"
    # "## Log of R&R" inside a line is not a heading
    assert split_report(f"The {LOG_HEADING} is kept.") == (f"The {LOG_HEADING} is kept.", "", "")


def test_sessions_are_counted_in_the_log_and_in_older_reports():
    assert take_next_session("") == 1
    assert take_next_session(form_report(ANALYSIS, "", LOG)) == 2


def test_log_line_has_the_actions_really_done():
    l_action = [("calculate", {}, "chi_sq/n = 2.3"), ("refine", {"a": 1}, "Error: no parameter")]
    line = form_log_line(2, 3, "Calculate\nand refine.", l_action, False)
    assert line.split("\n")[0].endswith("R&R 2.3: Calculate and refine. → `calculate` ✓, `refine` ✗")
    assert form_log_line(1, 1, "Hi", [], False).endswith("→ no action")
    assert form_log_line(1, 1, "Hi", [], True).endswith("→ asks a question")
    assert "..." in form_log_line(1, 1, "x" * 500, [], False)
    assert is_calculated(l_action) and not is_calculated(l_action[1:])


def test_log_entry_lets_a_person_follow_the_session():
    """Below the line of a request: why R&R asked, every action with its
    arguments and result (a question of an action is its result), the
    answer or the question of the assistant when it did no action; R&R
    itself reads only the lines of the requests."""
    l_action = [("call_method", {"method": "adapt_background_points"}, "pd_pnpd: 17 background points")]
    entry = form_log_line(1, 2, "Define the background.", l_action, False, reason="No background yet.",
                          reply_text="pd_pnpd: 17 background points")
    l_line = entry.split("\n")
    assert l_line[0].endswith("R&R 1.2: Define the background. → `call_method` ✓")
    assert l_line[1:] == ["  - why: No background yet.",
                          '  - `call_method` {"method": "adapt_background_points"}: pd_pnpd: 17 background points']
    entry = form_log_line(1, 3, "Is it done?", [], False, reply_text="Yes.")
    assert entry.split("\n")[1:] == ["  - answer: Yes."]
    entry = form_log_line(1, 4, "Define it.", [], True, reply_text="Which least distance?\n(5 by default)")
    assert entry.split("\n")[1:] == ["  - question: Which least distance? (5 by default)"]
    assert "..." in form_log_line(1, 1, "Hi", [("show_item", {}, "x" * 1000)], False)
    assert take_log_requests(entry + "\n" + form_log_line(1, 4, "Hi", [], False)) == \
        [entry.split("\n")[0], form_log_line(1, 4, "Hi", [], False)]


def test_report_language():
    assert take_report_language("") == "English"
    assert take_report_language(ANALYSIS) == "English"
    assert take_report_language("Le facteur d'échelle a été affiné, le décalage reste à vérifier.") != "English"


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


def test_state_of_the_model_is_a_part_of_the_program():
    """The state written by the program follows the analysis of R&R and is
    read apart from it."""
    state = "| Experiment | Calculation | chi_sq/n | Points |\n|---|---|---|---|\n| pnd | model | 13.7 | 120 |"
    report = form_report(ANALYSIS, FIGURES, LOG, state=state)
    assert report.index(ANALYSIS) < report.index(STATE_HEADING) < report.index(FIGURES_HEADING)
    assert split_report(report) == (ANALYSIS, FIGURES, LOG)
    assert take_report_state(report) == state
    assert take_report_state(form_report(ANALYSIS, FIGURES, LOG)) == ""
