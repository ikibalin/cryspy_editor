"""The modes Act, Plan and R@R of the AI assistant. R@R analyses the opened
file on its own: the actions work on a copy of the model, nobody is asked,
and the report _report_md of the file is continued after every step."""
import copy
import json
import os

import cryspy
import pytest

from cryspy_editor.widgets import assistant as assistant_module
from cryspy_editor.widgets.assistant import NO_FILE, NO_MODEL, RR_NO_REPORT, Assistant
from cryspy_editor.widgets.assistant_dialog import Dialog, Question
from cryspy_editor.widgets.assistant_report import (
    LABELS,
    add_session_figures,
    remove_report,
    set_report_text,
    take_next_session,
    take_report_labels,
    take_report_text,
)

from test_assistant import RCIF, make_assistant
from test_assistant_agent import final, step

pytestmark = pytest.mark.skipif(not hasattr(cryspy, "ReportMd"),
                                reason="CrysPy without the item _report_md (ReportMd)")

F_POWDER = os.path.join(os.path.dirname(__file__), "..", "examples", "Fe3O4_5T_powder_1d", "main.rcif")
D_SIMULATION = os.path.join(os.path.dirname(cryspy.__file__), "procedure_simulation")

REPORT_FR = """# Rapport d'analyse

## R@R 1 · 2026-11-30 10:00

Le facteur d'échelle a été affiné : chi_sq/n passe de 20,1 à 13,7.

### Conclusion

Le décalage en 2θ reste à vérifier."""

LABELS_FR = {"title": "Rapport d'analyse", "step": "Étape", "reason": "Raison", "result": "Résultat",
             "conclusion": "Conclusion", "stop": "Raison de l'arrêt", "in_progress": "en cours",
             "language": "French"}


def load_single_crystal():
    l_text = []
    for name in ("crystal_Ho2Ti2O7.rcif", "diffrn_sc.rcif"):
        with open(os.path.join(D_SIMULATION, name), "r") as fid:
            l_text.append(fid.read())
    return cryspy.str_to_globaln("global_\n" + "\n".join(l_text))


def take_length_a(obj) -> float:
    return obj.data_cell.cell.length_a


def test_first_session_creates_the_report_in_english_and_keeps_the_model():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([
        step("summarize_object", thought="What does the file hold?"),
        step("set_parameter", {"path": "cell.length_a", "value": 5.5}, thought="Try a longer cell."),
        final("## Results\nThe cell was set to 5.5 on the copy.\n\n## Why I stop\nNo data to judge it.")])
    l_report = []
    result = assistant.ask_rock_and_roll(obj, on_report=l_report.append)
    # on_report gets the report; the caller (the window, in its thread) writes it
    assert take_report_text(obj) == ""
    set_report_text(obj, l_report[-1])

    # the model of the file is not changed: the actions worked on a copy
    assert take_length_a(obj) == pytest.approx(5.0)
    assert take_length_a(result["rock_and_roll"]["working_object"]) == pytest.approx(5.5)
    # the report grows after every step and is in the object (in memory)
    assert len(l_report) == 3 and "(in progress)" in l_report[0] and "Step 2" not in l_report[0]
    report = take_report_text(obj)
    assert report.startswith("# Analysis report\n")
    assert "## R@R 1 · " in report and "(in progress)" not in report
    assert "### Step 1: `summarize_object {}`" in report
    assert '### Step 2: `set_parameter {"path": "cell.length_a", "value": 5.5}`' in report
    assert "**Reason:** Try a longer cell." in report
    assert "No data to judge it." in report
    assert "\n#### Results\n" in report and "\n## Why I stop" not in report  # below the session
    assert "**Why the analysis stopped:** The assistant ended the analysis" in report
    assert result["flag_object_changed"] is True  # the report: the window shows it, Undo returns it
    assert result["question"] is False and result["options"] == []
    # the model is told it is the first analysis and that it never asks
    request = assistant.model.llm.l_messages[0][-1]["content"]
    assert RR_NO_REPORT in request and "never ask the" in request and "in English" in request

    # the report survives saving and loading the file
    obj_2 = cryspy.str_to_globaln(obj.to_cif())
    assert take_report_text(obj_2) == report


def test_existing_report_is_read_kept_and_continued_in_its_language():
    obj = cryspy.str_to_globaln(RCIF)
    obj.add_items([cryspy.ReportMd(md=REPORT_FR)])
    assistant = make_assistant([json.dumps(LABELS_FR), step("list_parameters", thought="Paramètres affinés ?"),
                                final("Rien de plus n'est justifié par les résultats.")])
    assistant.ask_rock_and_roll(obj)
    report = take_report_text(obj)
    assert report.startswith(REPORT_FR + "\n\n")  # the old text is not changed
    new_part = report[len(REPORT_FR):]
    assert "## R@R 2 · " in new_part
    assert "### Étape 1: `list_parameters {}`" in new_part and "**Raison:** Paramètres affinés ?" in new_part
    assert "**Raison de l'arrêt:**" in new_part
    # the old report is given to the model before it chooses the steps
    request = assistant.model.llm.l_messages[1][-1]["content"]
    assert "Le décalage en 2θ reste à vérifier." in request and "in French" in request


def test_report_labels():
    assert take_report_labels(None, "") == (LABELS, "English")
    assert take_report_labels(None, "# Analysis report\n\nThe scale is refined.")[1] == "English"
    assert take_next_session(REPORT_FR) == 2 and take_next_session("") == 1


def test_questions_are_never_asked(monkeypatch):
    obj = cryspy.str_to_globaln(RCIF)

    def run_tool_asking(name, cryspy_object, arguments, flag_user=False):
        return Dialog(name, [Question("value", "Which value?", str)], lambda values: "done"), False
    monkeypatch.setattr(assistant_module, "run_tool", run_tool_asking)
    assistant = make_assistant([step("ask_user", {"questions": ["Which phase?"]}), step("set_parameter"),
                                final("Stopped: the value of the parameter is not known.")])
    result = assistant.ask_rock_and_roll(obj)
    assert result["question"] is False and not assistant.is_asking()
    l_result = [result for _, _, result in result["actions"]]
    assert l_result[0].startswith("Error: the action 'ask_user' cannot be used here")
    assert l_result[1].startswith("Error: set_parameter needs values only the user knows")
    assert "Which value?" in l_result[1] and "nobody is asked" in l_result[1]
    report = take_report_text(obj)
    assert "Stopped: the value of the parameter is not known." in report


def test_no_claim_without_a_done_action_and_the_reason_of_the_stop():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([step("fix_parameters", {"pattern": "no_such_parameter_*"}),
                                step("refine_parameters", {"pattern": "no_such_parameter_*"}),
                                step("set_parameter", {"path": "no.such", "value": 1}),
                                final("All parameters are refined.")], settings={"auto_approve": ["read"]})
    assistant.model.settings["max_steps"] = 3
    result = assistant.ask_rock_and_roll(obj)
    report = take_report_text(obj)
    assert "All parameters are refined." not in report
    assert "actions failed one after another" in report or "The limit of 3 actions" in report
    assert all(str(result).startswith("Error") for _, _, result in result["actions"])


def test_without_model_or_file():
    assert Assistant(None).ask_rock_and_roll(cryspy.str_to_globaln(RCIF))["text"] == NO_MODEL
    assistant = make_assistant([])
    assert assistant.ask_rock_and_roll(None)["text"] == NO_FILE


@pytest.mark.parametrize("load", [lambda: cryspy.load_file(F_POWDER), load_single_crystal],
                         ids=["powder", "single_crystal"])
def test_figures_of_the_calculated_copy_stay_in_the_saved_file(qapp, load, tmp_path):
    obj = load()
    text_before = obj.to_cif()
    assistant = make_assistant([step("calculate"), step("diagnose_fit"), final("The fit is described above.")])
    result = assistant.ask_rock_and_roll(obj)
    l_action = [action for action, _, result in result["actions"] if not result.startswith("Error")]
    assert l_action == ["calculate", "diagnose_fit"]
    assert add_session_figures(result["rock_and_roll"]) is True
    report = take_report_text(obj)
    assert report.count("](data:image/png;base64,") == 1
    # the model and the data of the file are not changed: only the report is new
    obj_without_report = copy.deepcopy(obj)
    remove_report(obj_without_report)
    assert obj_without_report.to_cif() == text_before

    f_name = tmp_path / "analysed.rcif"
    f_name.write_text(obj.to_cif())
    obj_2 = cryspy.load_file(str(f_name))
    assert take_report_text(obj_2) == report
    assert "<img alt=" in obj_2["report_md"].report_html()
    assert "src='data:image/png;base64," in obj_2["report_md"].report_html()


def test_modes_in_the_window(qapp, monkeypatch):
    from PyQt5 import QtCore, QtWidgets

    from cryspy_editor.widgets.ui_assistant import MODE_ACT, MODE_PLAN, MODE_RR, AssistantController
    main_window = QtWidgets.QMainWindow()
    d_setup = {"assistant_plan_mode": True}  # the setting of older versions
    controller = AssistantController(main_window, d_setup, lambda: True, lambda: None, lambda: None)
    window = controller.window
    l_request = []
    monkeypatch.setattr(window, "_start_request",
                        lambda question, flag_rock_and_roll=False: l_request.append((question, flag_rock_and_roll)))
    try:
        assert window.mode() == MODE_PLAN
        assert [window.combo_mode.itemText(i) for i in range(window.combo_mode.count())] == ["Act", "Plan", "R@R"]
        # choosing R@R starts nothing: it offers the button that starts the analysis,
        # whose automatic request is shown under "R@R:"
        window.combo_mode.setCurrentIndex(window.combo_mode.findData(MODE_RR))
        window.on_mode_chosen(window.combo_mode.currentIndex())
        assert l_request == [] and window.l_link == [("rr", "Rock and Roll", "")]
        window.on_link(QtCore.QUrl(f"act:{window.link_token}:0"))
        assert l_request == [("", True)]
        assert "R@R:" in window.history_view.toPlainText()
        assert "You:" not in window.history_view.toPlainText()
        # words typed by the user stay under "You:" and start R@R again with them
        window.input_line.setText("look at the background too")
        window.on_send()
        assert l_request[-1] == ("look at the background too", True)
        assert "You:\nlook at the background too" in window.history_view.toPlainText()
        # R@R is not taken again at the next start; Act and Plan are
        controller.save_window_state()
        assert d_setup["assistant_mode"] == MODE_RR and "assistant_plan_mode" not in d_setup
        # after the analysis the mode is Act: the next request does not start R@R
        window.rr_object = cryspy.str_to_globaln(RCIF)
        window.on_reply({"text": "The analysis is done.", "flag_object_changed": False, "question": False})
        assert window.mode() == MODE_ACT
        window.input_line.setText("calculate")
        window.on_send()
        assert l_request[-1] == ("calculate", False)
    finally:
        controller.shutdown()
        main_window.deleteLater()

    from cryspy_editor.widgets.ui_assistant import take_saved_mode
    assert take_saved_mode({"assistant_mode": MODE_RR}) == MODE_ACT
    assert take_saved_mode({"assistant_mode": MODE_PLAN}) == MODE_PLAN
    assert take_saved_mode({}) == MODE_ACT


def test_window_writes_the_report_and_renews_its_view_at_most_once_in_an_interval(qapp):
    from cryspy_editor.widgets.ui_assistant import AssistantWindow
    window = AssistantWindow()
    l_renew = []
    window.signal_report_changed.connect(l_renew.append)
    obj = cryspy.str_to_globaln(RCIF)
    window.rr_object = obj
    try:
        # the first text adds the item _report_md: the tree is made again at once
        assert window.write_report("# Analysis report\n\nStep 1") is True
        assert take_report_text(obj).endswith("Step 1") and l_renew == [True]
        # the next texts are written at once, shown after the interval only
        window.write_report("# Analysis report\n\nStep 2")
        window.write_report("# Analysis report\n\nStep 3")
        assert take_report_text(obj).endswith("Step 3") and l_renew == [True]
        window.on_report_timer()
        assert l_renew == [True, False]
        window.on_report_timer()  # nothing new: nothing is renewed
        assert l_renew == [True, False]
        # the end of R@R shows the last text and lets the object go
        window.write_report("# Analysis report\n\nStep 4")
        window.finish_report()
        assert l_renew == [True, False, False] and window.rr_object is None
        assert window.write_report("late text") is False and take_report_text(obj).endswith("Step 4")
    finally:
        window.deleteLater()


def test_main_window_renews_only_the_view_that_shows_the_report(editor_window, monkeypatch):
    from cryspy_editor.ceditor import take_item
    main_window = editor_window
    obj = main_window.rcif_object
    l_call = []
    monkeypatch.setattr(main_window, "renew_w_object_panel", lambda: l_call.append("tree"))
    monkeypatch.setattr(main_window, "renew_w_item_tabs", lambda way: l_call.append(("tabs", way)))
    set_report_text(obj, "# Analysis report")
    main_window.renew_report_view(True)  # a new item: the tree
    assert l_call == ["tree"]
    # another item is shown (and maybe edited): it is not made again
    way_crystal = (obj.items[0].get_name(), )
    assert take_item(obj, way_crystal) is obj.items[0]
    main_window.w_item_tabs.item_way_in_w_item_tabs = way_crystal
    main_window.renew_report_view(False)
    assert l_call == ["tree"]
    # the report or the whole object is shown: its tabs are made again
    for way in [("report_md", ), None]:
        main_window.w_item_tabs.item_way_in_w_item_tabs = way
        main_window.renew_report_view(False)
        assert l_call[-1] == ("tabs", way)


def test_actions_outside_the_object_are_left_out_by_their_flag(monkeypatch):
    from cryspy.procedure_assistant.tools import AssistantTool

    from cryspy_editor.widgets.assistant import take_rock_and_roll_actions
    from cryspy_editor.widgets.assistant_agent import ASK_ACTION
    l_action = take_rock_and_roll_actions()
    assert ASK_ACTION not in l_action
    assert {"calculate", "refine", "diagnose_fit", "summarize_object"} <= set(l_action)
    assert not {"add_crystal_from_cod", "save_fullprof_files", "save_recipe", "index_documents"} & set(l_action)
    # a new tool is left out by its flag, without a list of names
    d_tools = dict(assistant_module.D_TOOLS)
    d_tools["upload_results"] = AssistantTool("upload_results", "Upload.", lambda obj: "", flag_outside_object=True)
    d_tools["show_more"] = AssistantTool("show_more", "Show.", lambda obj: "")
    monkeypatch.setattr(assistant_module, "D_TOOLS", d_tools)
    l_action = take_rock_and_roll_actions()
    assert "upload_results" not in l_action and "show_more" in l_action


def test_model_of_rock_and_roll_is_taken_on_request_and_undone(editor_window):
    from types import SimpleNamespace

    from PyQt5 import QtCore

    from cryspy_editor.widgets.ui_assistant import RR_TAKE
    main_window = editor_window
    window = main_window.assistant_controller.window
    obj = main_window.take_rcif_object()  # the state before R@R is kept for Undo
    set_report_text(obj, "# Analysis report\n\n## R@R 1 · 2026-12-03 10:00")
    crystal_name = obj.items[0].get_name()
    length_a = obj.items[0].cell.length_a
    working_object = copy.deepcopy(obj)
    remove_report(working_object)
    working_object.items[0].cell.length_a = length_a + 0.1  # a better model found by R@R
    session = SimpleNamespace(write=None)
    window.on_reply({"text": "The fit is better.", "flag_object_changed": True, "question": False,
                     "rock_and_roll": {"working_object": working_object, "session": session,
                                       "flag_calculated": False}})
    assert [link[0] for link in window.l_link] == ["undo", "take_rr"]
    assert main_window.rcif_object is obj  # nothing is taken without the click
    window.on_link(QtCore.QUrl(f"act:{window.link_token}:1"))
    assert main_window.rcif_object is working_object
    assert main_window.rcif_object[crystal_name].cell.length_a == pytest.approx(length_a + 0.1)
    assert take_report_text(main_window.rcif_object).startswith("# Analysis report")  # the report is kept
    assert f"You:\n{RR_TAKE}" in window.history_view.toPlainText()
    # Undo gives the model before
    assert [link[0] for link in window.l_link] == ["undo"]
    window.on_link(QtCore.QUrl(f"act:{window.link_token}:0"))
    assert main_window.rcif_object[crystal_name].cell.length_a == pytest.approx(length_a)
    assert take_report_text(main_window.rcif_object).startswith("# Analysis report")
