"""The book of complaints and suggestions of the AI Assistant: what made the
work of the agents hard, kept in a file next to the settings for the
developers of CrysPy."""
import json
import os
from urllib.parse import parse_qs, urlparse

import cryspy
import pytest

from cryspy_editor.widgets.assistant import take_decision
from cryspy_editor.widgets.assistant_agent import take_step_reply
from cryspy_editor.settings import take_settings
from cryspy_editor.widgets.assistant_complaints import (
    BOOK_FILE_NAME,
    BOOK_OFF,
    BOOK_HEADING,
    DEVELOPER_EMAIL,
    KEY_COMPLAINTS_BOOK,
    form_attempts,
    form_complaint_details,
    form_data_blocks_text,
    form_mail_url,
    has_book,
    read_book,
    COMPLAINT_LABEL,
    COMPLAINT_RULE,
    EMPTY_BOOK,
    SOURCE_PROGRAM,
    ComplaintsBook,
    take_complaint,
)
from cryspy_editor.widgets.assistant_report import (
    COMPLAINTS_HEADING,
    form_report,
    split_report,
    take_report_complaints,
)
from cryspy_editor.widgets.assistant_rock_and_roll import RockAndRoll

from test_assistant import RCIF, RCIF_CRYSTAL, make_assistant, make_model, reply
from test_assistant_agent import step
from test_assistant_rock_and_roll import turn

COMPLAINT = "I could not find how to change the wavelength: no action names it."


@pytest.fixture
def book_on():
    """The person agreed to keep the book (menu AI assistant)."""
    take_settings()[KEY_COMPLAINTS_BOOK] = True
    yield
    take_settings()[KEY_COMPLAINTS_BOOK] = False


def test_book_is_a_file_next_to_the_settings(settings_dir, book_on):
    book = ComplaintsBook()
    assert book.path == os.path.join(str(settings_dir), BOOK_FILE_NAME)
    assert book.form_text() == EMPTY_BOOK
    book.add("AI Assistant", "set the wavelength", COMPLAINT)
    # the book grows over the chats: a new object reads the same file
    text = ComplaintsBook().run_command("")
    assert book.path in text and "set the wavelength" in text and COMPLAINT in text
    assert ComplaintsBook().run_command("clear").startswith("The book of complaints is empty")
    # only the heading is left
    assert read_book().strip() == BOOK_HEADING and ComplaintsBook().form_text() == EMPTY_BOOK


def test_complaint_of_a_reply():
    assert take_complaint({"complaint": f"  {COMPLAINT}\n"}) == COMPLAINT
    assert take_complaint({"complaint": "none"}) == "" and take_complaint({}) == "" and take_complaint(None) == ""
    # a complaint is never an argument of the action of a single step
    decision = take_decision(json.dumps({"action": "list_parameters", "refined_only": True, "complaint": COMPLAINT}))
    assert decision == {"actions": [("list_parameters", {"refined_only": True})], "answer": "",
                        "complaint": COMPLAINT}
    final = json.dumps({"thought": "done", "action": "final", "answer": "ok", "complaint": COMPLAINT})
    assert take_step_reply(final, json.loads)["complaint"] == COMPLAINT


def test_assistant_complains_with_its_reply(book_on):
    obj = cryspy.str_to_globaln(RCIF)
    raw = json.loads(reply(("list_parameters", {}), answer="The parameters are listed."))
    raw["complaint"] = COMPLAINT
    assistant = make_assistant([json.dumps(raw), json.dumps({"answer": "No parameter is refined."})])
    result = assistant.ask("which parameters are refined?", obj)
    assert COMPLAINT_RULE in assistant.model.llm.l_messages[0][0]["content"]
    assert result["complaint"] == COMPLAINT
    assert result["text"].endswith(f"{COMPLAINT_LABEL}: {COMPLAINT}")
    l_line = assistant.complaints.take_lines()
    assert len(l_line) == 1 and "· AI Assistant (request: \"which parameters" in l_line[0]
    # the heading of the session: the versions, the model and the mode, to reproduce it
    heading = next(line for line in read_book().split("\n") if line.startswith("## "))
    assert f"CrysPy {cryspy.__version__}" in heading and "model fake.gguf · mode Act" in heading


def test_failed_actions_are_written_whatever_the_model_says(book_on):
    """The model corrects a failed action: the book keeps the failure, a
    part of CrysPy hard to use."""
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([
        reply(("set_parameter", {"path": "nothing", "value": 6}), answer="b is 6."),
        reply(("set_parameter", {"path": "cell.length_b", "value": 6})),
    ])
    result = assistant.ask("set b to 6", obj)
    assert float(obj.items[0].cell.length_b) == 6. and "complaint" not in result["text"].lower()
    l_line = assistant.complaints.take_lines()
    assert len(l_line) == 1 and SOURCE_PROGRAM in l_line[0] and '"nothing"' in l_line[0]
    # the failure with the action that worked after it
    assert "tried `set_parameter`" in l_line[0] and "Error" in l_line[0]
    assert l_line[0].endswith('worked: `set_parameter` {"path": "cell.length_b", "value": 6}')


def test_agent_loop_complains_and_writes_failed_steps(book_on):
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([
        reply(("work_step_by_step", {})),
        step("set_parameter", {"path": "nothing", "value": 1}),
        step("set_parameter", {"path": "cell.length_b", "value": 6}),
        json.dumps({"thought": "done", "action": "final", "answer": "b is 6 Å now.",
                    "complaint": "The path of a parameter had to be guessed."}),
    ])
    result = assistant.ask("set b to 6 and check", obj)
    assert result["complaint"] == "The path of a parameter had to be guessed."
    assert f"{COMPLAINT_LABEL}: The path of a parameter had to be guessed." in result["text"]
    text = assistant.complaints.form_text()
    assert SOURCE_PROGRAM in text and "had to be guessed" in text


def test_command_shows_the_book(book_on):
    assistant = make_assistant([])
    assistant.complaints.add("R@R", "Refine the scale.", "The reply did not refine anything.")
    result = assistant.ask("@complaints", None)
    assert "The reply did not refine anything." in result["text"] and result["actions"] == []
    assert assistant.ask("@complaints clear", None)["text"].startswith("The book of complaints is empty")
    assert assistant.complaints.take_lines() == []


def test_report_keeps_the_part_of_the_complaints():
    report = form_report("# Analysis", "", "- log line", "- an old complaint")
    assert report.index(COMPLAINTS_HEADING) < report.index("## Log of R@R")
    assert take_report_complaints(report) == "- an old complaint"
    assert split_report(report) == ("# Analysis", "", "- log line")


def test_rock_and_roll_complains_about_a_reply(book_on):
    model = make_model([turn("What does the file hold?"),
                        json.dumps({"analysis": "No answer.", "report_add": "",
                                    "request": "Describe the experiments.",
                                    "complaint": "The assistant listed the recipes instead of the data."}),
                        turn("Diagnose the fit.", report=f"# Rewritten\n\n{COMPLAINTS_HEADING}\n\n- invented")])
    rock_and_roll = RockAndRoll(model, form_report("# Old", "", "", "- a complaint of session 1"))
    rock_and_roll.next_turn(None)
    rock_and_roll.add_reply({"text": "The recipes are...", "actions": [],
                             "complaint": "No action describes the data blocks."})
    rock_and_roll.next_turn({"text": "The recipes are..."})
    rock_and_roll.next_turn({"text": "Two experiments."})
    complaints = take_report_complaints(rock_and_roll.report_text())
    l_line = complaints.split("\n")
    assert l_line[0] == "- a complaint of session 1"  # the parts of the program stay its own
    assert "AI Assistant" in l_line[1] and "No action describes the data blocks." in l_line[1]
    assert "R@R 1.1 · R@R" in l_line[2] and "recipes instead of the data" in l_line[2]
    assert "What does the file hold?" in l_line[2] and "invented" not in complaints
    # the complaint of R@R goes to the book of the developers too
    assert "recipes instead of the data" in rock_and_roll.book.form_text()
    assert "complaint" in model.llm.l_messages[0][0]["content"]


def test_nothing_is_collected_without_the_consent():
    """The book is off by default: the models are not asked to complain and
    nothing is written."""
    assert take_settings().get(KEY_COMPLAINTS_BOOK, False) is False
    obj = cryspy.str_to_globaln(RCIF)
    raw = json.loads(reply(("set_parameter", {"path": "nothing", "value": 6}), answer="b is 6."))
    raw["complaint"] = COMPLAINT
    assistant = make_assistant([json.dumps(raw), reply(("set_parameter", {"path": "cell.length_b", "value": 6}))])
    result = assistant.ask("set b to 6", obj)
    assert COMPLAINT_RULE not in assistant.model.llm.l_messages[0][0]["content"]
    assert result["complaint"] == "" and COMPLAINT_LABEL not in result["text"]
    assert not os.path.isfile(assistant.complaints.path) and assistant.complaints.l_entry == []
    assert assistant.ask("@complaints", None)["text"] == BOOK_OFF
    rock_and_roll = RockAndRoll(make_model([turn("What does the file hold?")]))
    rock_and_roll.next_turn(None)
    assert '"complaint"' not in rock_and_roll.model.llm.l_messages[0][0]["content"]
    rock_and_roll.add_reply({"text": "...", "actions": [], "complaint": COMPLAINT})
    assert COMPLAINTS_HEADING not in rock_and_roll.report_text()


def test_letter_to_the_developers(book_on):
    book = ComplaintsBook()
    for number in range(40):
        book.add("failed action", f"request {number}", f"`refine` {{}}: Error number {number} " + "x" * 60)
    url = urlparse(form_mail_url(read_book(), book.path))
    assert url.scheme == "mailto" and url.path == DEVELOPER_EMAIL
    d_query = parse_qs(url.query)
    body = d_query["body"][0]
    assert "book of complaints" in d_query["subject"][0]
    # the end of the book from the start of a line, and the file of the whole book
    assert "Error number 39" in body and "Error number 0 " not in body and book.path in body
    assert "(its end)" in body and "\n- " in body and len(body) < 2500
    short = parse_qs(urlparse(form_mail_url(f"{BOOK_HEADING}\n\n- one complaint\n", book.path)).query)["body"][0]
    assert short.endswith("- one complaint") and "(its end)" not in short and BOOK_HEADING not in short


def make_dialog(qapp, monkeypatch, answer):
    """The window of the book; answer: the reply of the person to the
    questions (Yes or No)."""
    from PyQt5 import QtWidgets
    from cryspy_editor.widgets.complaints_dialog import ComplaintsDialog
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *args: answer)
    d_setup = {}
    return ComplaintsDialog(d_setup, lambda: True), d_setup


def test_window_proposes_the_book_without_one(qapp, monkeypatch):
    from PyQt5 import QtWidgets
    dialog, d_setup = make_dialog(qapp, monkeypatch, QtWidgets.QMessageBox.No)
    dialog.propose_book()  # shown over the window when it opens without a book
    assert not dialog.check_book.isChecked() and not dialog.text_book.isEnabled()
    assert not has_book() and not take_settings().get(KEY_COMPLAINTS_BOOK)
    dialog.check_book.setChecked(True)  # the check box asks the consent too
    assert not dialog.check_book.isChecked() and not has_book()
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *args: QtWidgets.QMessageBox.Yes)
    dialog.propose_book()
    assert dialog.check_book.isChecked() and has_book() and dialog.text_book.isEnabled()
    assert d_setup[KEY_COMPLAINTS_BOOK] is True and take_settings()[KEY_COMPLAINTS_BOOK] is True
    dialog.close()


def test_window_corrects_and_deletes_the_book(qapp, monkeypatch, book_on):
    from PyQt5 import QtWidgets
    ComplaintsBook().add("R@R", "Refine the scale.", "The reply did not refine anything.")
    dialog, d_setup = make_dialog(qapp, monkeypatch, QtWidgets.QMessageBox.Yes)
    assert dialog.check_book.isChecked() and "did not refine anything" in dialog.text_book.toPlainText()
    dialog.show()
    # the person corrects the book: saved when the window is closed
    dialog.text_book.setPlainText(dialog.text_book.toPlainText().replace("anything", "the scale"))
    ComplaintsBook().add("AI Assistant", "Refine.", "A complaint written while the window is open.")
    dialog.close()
    assert "did not refine the scale" in read_book() and "did not refine anything" not in read_book()
    assert "written while the window is open" in read_book()
    dialog.show()
    # Clear: only the heading is left
    dialog.clear_book()
    assert read_book().strip() == BOOK_HEADING and dialog.text_book.toPlainText().strip() == BOOK_HEADING
    ComplaintsBook().add("R@R", "Refine the scale.", "The reply did not refine the scale.")
    dialog.load_book()
    l_url = []
    monkeypatch.setattr("PyQt5.QtGui.QDesktopServices.openUrl", lambda url: l_url.append(url.toString()) or True)
    dialog.send_book()
    assert l_url and l_url[0].startswith(f"mailto:{DEVELOPER_EMAIL}")
    # switched off: the book is deleted and all is as by default
    dialog.check_book.setChecked(False)
    assert not has_book() and d_setup[KEY_COMPLAINTS_BOOK] is False
    assert take_settings()[KEY_COMPLAINTS_BOOK] is False and dialog.text_book.toPlainText() == ""


def test_attempts_of_a_request():
    l_action = [("refine_parameters", {"pattern": "wavelength"}, "Error: nothing matches"),
                ("set_parameter", {"path": "lambda"}, "Error: no parameter lambda"),
                ("list_parameters", {}, "pd.setup.wavelength 0.84"),
                ("refine", {}, "Error: no refined parameter")]
    l_text = form_attempts(l_action)
    assert l_text[0].startswith("tried `refine_parameters` {\"pattern\": \"wavelength\"}: Error: nothing matches; "
                                "`set_parameter`")
    assert l_text[0].endswith("worked: `list_parameters` {}")
    assert l_text[1] == "tried `refine` {}: Error: no refined parameter; nothing worked"
    assert form_attempts([("calculate", {}, "chi_sq/n = 2.1")]) == []


def test_session_heading_and_repeated_complaints(book_on):
    book = ComplaintsBook()
    for _ in range(3):
        book.add("AI Assistant", "refine", "The action refine_one_by_one was not found.", "model a · mode Act")
    book.add("AI Assistant", "refine", "Another complaint.", "model a · mode Act")
    book.add("AI Assistant", "refine", "The action refine_one_by_one was not found.", "model b · mode Rock and Roll")
    l_text = read_book().split("\n")
    l_heading = [line for line in l_text if line.startswith("## ")]
    assert len(l_heading) == 2 and l_heading[0].endswith("model a · mode Act")
    assert l_heading[1].endswith("model b · mode Rock and Roll")
    l_line = book.take_lines()
    # counted in its session, written again in another one
    assert len(l_line) == 3 and l_line[0].endswith("was not found. (×3)") and not l_line[2].endswith(")")


def test_full_book_stops_the_collection(qapp, monkeypatch, book_on):
    """A full book: nothing more is collected, the models are not asked to
    complain, and the person is told once to send it now or to delete it."""
    from PyQt5 import QtWidgets
    from cryspy_editor.widgets import assistant_complaints
    from cryspy_editor.widgets.ui_assistant import AssistantController
    monkeypatch.setattr(assistant_complaints, "N_MAX_COMPLAINTS", 3)
    book = ComplaintsBook()
    for number in range(5):
        book.add("AI Assistant", "refine", f"Complaint {number}.")
    assert book.take_lines()[-1].endswith("Complaint 2.") and len(book.take_lines()) == 3
    assert assistant_complaints.is_book_full() and not assistant_complaints.is_collecting_complaints()
    assistant = make_assistant([reply(answer="Hi.")])
    assistant.ask("hello there, how are you doing?", None)
    assert COMPLAINT_RULE not in assistant.model.llm.l_messages[0][0]["content"]

    main_window = QtWidgets.QMainWindow()
    d_setup = {KEY_COMPLAINTS_BOOK: True}
    controller = AssistantController(main_window, d_setup, lambda: True, lambda: None, lambda: None)
    try:
        l_told = []
        monkeypatch.setattr(controller, "ask_book_full", lambda: "")  # the message closed
        controller.window.signal_book_full.connect(lambda: l_told.append(1))
        controller.window.check_book_full()
        controller.window.check_book_full()
        qapp.processEvents()  # the message is shown after the reply
        assert l_told == [1]  # once
        monkeypatch.setattr(controller, "ask_book_full", lambda: "send")
        controller.on_book_full()
        assert controller.complaints_dialog.isVisible() and has_book()
        controller.complaints_dialog.close()
        monkeypatch.setattr(controller, "ask_book_full", lambda: "delete")
        controller.on_book_full()
        assert not has_book() and d_setup[KEY_COMPLAINTS_BOOK] is False
        assert not controller.complaints_dialog.check_book.isChecked()
    finally:
        controller.shutdown()


def test_summary_by_ai_without_personal_information(book_on):
    from cryspy_editor.widgets.assistant_complaints import SUMMARY_TITLE, form_summary_messages, summarize_book
    ComplaintsBook().add("AI Assistant", "refine /Users/someone/data/TbTe3.rcif, ask me at a.b@ess.eu",
                         "The action for the extinction was not found.", "model m · mode Act")
    messages = form_summary_messages(read_book())
    assert "personal" in messages[0]["content"] and "/Users/someone" not in messages[1]["content"]
    assert "<path>" in messages[1]["content"] and "<e-mail>" in messages[1]["content"]
    assert "model m · mode Act" in messages[1]["content"] and BOOK_HEADING not in messages[1]["content"]

    class Model:
        def chat(self, messages):
            return "## extinction\n- not found (1), see /home/x/y.rcif"
    summary = summarize_book(Model(), read_book())
    assert summary.startswith(SUMMARY_TITLE) and "not found (1)" in summary and "/home/x" not in summary


def test_window_summarizes_the_book(qapp, monkeypatch, book_on):
    import time
    from PyQt5 import QtWidgets
    from cryspy_editor.widgets.complaints_dialog import ComplaintsDialog
    ComplaintsBook().add("AI Assistant", "refine", "The action for the extinction was not found.")

    class Model:
        def chat(self, messages):
            return "## extinction\n- not found (1)"
    l_running = []
    dialog = ComplaintsDialog({}, lambda: True, take_model=lambda: (Model(), ""))
    dialog.summary_running.connect(l_running.append)
    dialog.show()
    dialog.summarize()
    for _ in range(200):
        qapp.processEvents()
        if dialog.thread is None:
            break
        time.sleep(0.01)
    assert l_running == [True, False]
    assert dialog.text_book.toPlainText().startswith(f"{BOOK_HEADING} (summary by AI)")
    dialog.text_book.undo()  # Ctrl+Z returns the book
    assert "was not found" in dialog.text_book.toPlainText()
    dialog.text_book.redo()
    dialog.close()
    assert "not found (1)" in read_book()
    # without a model: the reason, nothing changes
    l_info = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *args: l_info.append(args[2]))
    ComplaintsDialog({}, lambda: True, take_model=lambda: (None, "Load a model.")).summarize()
    assert l_info == ["Load a model."]


def test_github_issue_of_the_book(qapp, monkeypatch, book_on):
    from PyQt5 import QtWidgets
    from cryspy_editor.widgets.assistant_complaints import GITHUB_NEW_ISSUE, form_issue_url
    from cryspy_editor.widgets.complaints_dialog import ComplaintsDialog
    ComplaintsBook().add("AI Assistant", "refine /Users/someone/TbTe3.rcif", "The extinction was not found.")
    url = form_issue_url(read_book())
    assert url.startswith(f"{GITHUB_NEW_ISSUE}?title=")
    body = parse_qs(urlparse(url).query)["body"][0]
    # public: no paths of files
    assert "The extinction was not found." in body and "/Users/someone" not in body and "<path>" in body
    l_url = []
    monkeypatch.setattr("PyQt5.QtGui.QDesktopServices.openUrl", lambda url: l_url.append(url.toString()) or True)
    dialog = ComplaintsDialog({}, lambda: True)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *args: QtWidgets.QMessageBox.No)
    dialog.open_issue()  # the warning that an issue is public: not opened
    assert l_url == []
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *args: QtWidgets.QMessageBox.Yes)
    dialog.open_issue()
    assert len(l_url) == 1 and l_url[0].startswith(GITHUB_NEW_ISSUE)


MEASURED_ALONE = """global_

data_pnpd
loop_
_pd_meas_2theta
_pd_meas_intensity_plus
_pd_meas_intensity_plus_sigma
_pd_meas_intensity_minus
_pd_meas_intensity_minus_sigma
10.0 100.0 10.0 90.0 9.5
10.2 120.0 11.0 95.0 9.7
"""


def test_data_blocks_of_a_complaint_have_paths_and_classes():
    obj = cryspy.str_to_globaln(RCIF_CRYSTAL)
    assert form_data_blocks_text(obj) == f"{obj.items[0].get_name()} (class Crystal)"
    assert form_data_blocks_text(None) == ""
    text = form_data_blocks_text(cryspy.str_to_globaln(MEASURED_ALONE))
    assert text.startswith("data_pnpd (class DataN")
    try:  # a CrysPy that says why a block is of no known type
        from cryspy.B_parent_classes.attributes import explain_unknown_data_block  # noqa: F401
    except ImportError:
        return
    assert "as Pd it lacks setup" in text


def test_details_of_a_complaint():
    l_action = [("show_item", {"path": "ReportMd"}, "Error: 'ReportMd' is not found."),
                ("show_item", {"path": "report_md"}, "_report_md ...")]
    details = form_complaint_details("Index the peaks of pnpd.", "yes", "Should I index the data block pnpd?",
                                     l_action, "data_pnpd (class DataN)")
    assert details == ('task: "Index the peaks of pnpd."; the request answered the question: '
                       '"Should I index the data block pnpd?"; tried `show_item` {"path": "ReportMd"}: '
                       "Error: 'ReportMd' is not found.; worked: `show_item` {\"path\": \"report_md\"}; "
                       "data blocks: data_pnpd (class DataN)")
    # a new task: the request is the task and no question is named
    assert form_complaint_details("Refine.", "Refine.", "", [], "") == ""


def test_rock_and_roll_complaint_has_the_details_of_the_reply(book_on):
    """A complaint after "yes" says what was asked, what failed and which
    data blocks the procedures saw: the developers reproduce the cause."""
    model = make_model([turn("Index the peaks of pnpd."),
                        turn("yes"),
                        json.dumps({"analysis": "It failed.", "report_add": "", "request": "Stop indexing.",
                                    "complaint": "Indexing did not run."})])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    rock_and_roll.next_turn({"text": "Should I index the data block pnpd?", "question": True})
    error = "Error: indexing needs a 1D powder experiment (pd)."
    rock_and_roll.next_turn({"text": error, "tried": [("run_procedure", {"name": "index_powder_pattern"}, error)],
                             "data_blocks": "data_pnpd (class DataN: as Pd it lacks setup)"})
    line = next(line for line in rock_and_roll.book.take_lines() if "Indexing did not run." in line)
    assert '(request: "yes")' in line
    assert 'task: "Index the peaks of pnpd."' in line
    assert 'the request answered the question: "Should I index the data block pnpd?"' in line
    assert f'tried `run_procedure` {{"name": "index_powder_pattern"}}: {error}; nothing worked' in line
    assert "data blocks: data_pnpd (class DataN: as Pd it lacks setup)" in line
    # the report of the person keeps the complaint itself
    assert "details" not in take_report_complaints(rock_and_roll.report_text())


def test_reply_of_the_assistant_keeps_the_corrected_failures():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([
        reply(("set_parameter", {"path": "nothing", "value": 6})),
        reply(("set_parameter", {"path": "cell.length_b", "value": 6})),
    ])
    result = assistant.ask("set b to 6", obj)
    assert [arguments["path"] for _, arguments, _ in result["tried"]] == ["nothing", "cell.length_b"]
    assert [arguments["path"] for _, arguments, _ in result["actions"]] == ["cell.length_b"]
