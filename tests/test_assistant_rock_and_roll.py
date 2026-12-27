"""Rock and Roll (R&R in the chat): R&R takes the place of the person. It
sends requests to the ordinary AI Assistant through the chat, answers its
questions, analyses the replies and keeps its report _report_md (its
memory); the assistant works on the object of the file."""
import json
import os

import cryspy
import pytest

from cryspy_editor.widgets.assistant_report import (
    FIGURES_HEADING,
    LOG_HEADING,
    MODELS_HEADING,
    PLAN_HEADING,
    STATE_HEADING,
    form_report,
    set_report_text,
    split_report,
    take_report_models,
    take_report_plan,
    take_report_state,
    take_report_text,
)
from cryspy_editor.widgets.assistant_rock_and_roll import (
    RR_ASSISTANT,
    RR_LIMIT,
    RR_LONG_MEMORY,
    RR_MODEL_BY_KEY,
    RR_NO_FORMAT,
    RR_NO_PLAN,
    RR_NO_CANCEL,
    RR_NO_REQUEST,
    RR_NO_STOP_AT_START,
    RR_ANSWER_ONLY,
    RR_QUESTION,
    RR_REPEATED,
    RockAndRoll,
    asks_model_action,
    form_assistant_guide,
    is_cancel,
)

from test_assistant import RCIF, make_assistant, make_model, reply


F_POWDER = os.path.join(os.path.dirname(__file__), "..", "examples", "Fe3O4_5T_powder_1d", "main.rcif")


def turn(request="", report_add="", report="", stop="", analysis="The reply is read.", **d_key):
    """Reply of the model as R&R (other keys: plan, save_model, ...)."""
    d_turn = {"analysis": analysis, "report_add": report_add, "request": request, **d_key}
    if report:
        d_turn["report"] = report
    if stop:
        d_turn["stop"] = stop
    return json.dumps(d_turn)


def take_length_a(obj) -> float:
    return obj.data_cell.cell.length_a


# R&R alone (no Qt, no CrysPy object)

def test_first_request_and_the_report_as_memory():
    model = make_model([turn("What does the file hold?", report_add="# Analysis report\n\nStarted.")])
    rock_and_roll = RockAndRoll(model, remark="look at the background too")
    d_turn = rock_and_roll.next_turn(None)
    assert d_turn == {"request": "What does the file hold?", "stop": None, "analysis": "The reply is read.",
                      "save_model": None, "restore_model": None, "choose_model": None,
                      "flag_restore_chosen": True}
    assert rock_and_roll.analysis == "# Analysis report\n\nStarted."
    messages = model.llm.l_messages[0]
    assert "You are R&R" in messages[0]["content"] and "in English" in messages[0]["content"]
    prompt = messages[1]["content"]
    assert "first analysis of this file" in prompt and "first request" in prompt
    assert "Goal of the person for this session: look at the background too" in prompt
    # the goal stays in the log of the report, the memory of the next sessions
    assert "R&R 1.0: goal of the person: look at the background too" in rock_and_roll.report_text()


def test_rock_and_roll_knows_the_assistant_as_a_person_does():
    obj = cryspy.load_file(F_POWDER)
    guide = form_assistant_guide(obj)
    assert guide.startswith(RR_ASSISTANT) and "What can you do?" in guide
    assert "Requests proposed for this file:" in guide and "@summarize_object" in guide
    assert "@refine_powder: Rietveld refinement of a powder pattern" in guide  # a recipe of the CookBook
    model = make_model([turn("Summarize the data.")])
    RockAndRoll(model, assistant=guide).next_turn(None)
    prompt = model.llm.l_messages[0][0]["content"]
    assert guide in prompt and "Missing information is never a reason to stop" in prompt


def test_request_goes_on_when_the_model_fills_stop_too():
    """A real reply: the model filled every key of the format, "stop" next to its request."""
    model = make_model([json.dumps({
        "analysis": "This is the first session with an empty report.", "report_add": "", "report": "",
        "request": "What does the file hold?",
        "stop": "I stop because this is the mandatory first request to establish context as per the protocol."})])
    d_turn = RockAndRoll(model).next_turn(None)
    assert d_turn["request"] == "What does the file hold?" and d_turn["stop"] is None
    assert len(model.llm.l_messages) == 1  # no correction was needed
    prompt = model.llm.l_messages[0][0]["content"]
    assert '"stop" instead of "request"' in prompt and "@summarize_object" in prompt


def test_no_stop_before_the_first_request():
    """The model wanted to 'verify the file first': it is told to ask the assistant."""
    model = make_model([turn(stop="Need to verify file contents before calculating."),
                        turn("What does the file hold?")])
    rock_and_roll = RockAndRoll(model)
    assert rock_and_roll.next_turn(None)["request"] == "What does the file hold?"
    assert model.llm.l_messages[1][-1]["content"] == RR_NO_STOP_AT_START
    # asked once: a second stop is taken
    model = make_model([turn(stop="No data."), turn(stop="No data at all.")])
    assert RockAndRoll(model).next_turn(None)["stop"] == "No data at all."
    # after the first request it may stop at once
    model = make_model([turn("Hi"), turn(stop="Done.")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    assert rock_and_roll.next_turn({"text": "Hello"})["stop"] == "Done." and len(model.llm.l_messages) == 2


def test_reply_of_the_assistant_is_analysed_and_logged():
    report = form_report("# Analysis report\n\nOld text.", "", "- 2026-11-30 10:00 · R&R 1.1: Hi → no action")
    model = make_model([turn("Calculate the model."), turn(report="# Analysis report\n\nchi_sq/n = 2.3",
                                                           stop="The fit is good.")])
    rock_and_roll = RockAndRoll(model, report)
    assert rock_and_roll.session == 2
    rock_and_roll.next_turn(None)
    rock_and_roll.add_reply({"text": "[calculate] chi_sq/n = 2.3", "actions": [("calculate", {}, "chi_sq/n = 2.3")],
                             "question": False})
    d_turn = rock_and_roll.next_turn({"text": "[calculate] chi_sq/n = 2.3", "question": False})
    assert d_turn["request"] is None and d_turn["stop"] == "The fit is good."
    prompt = model.llm.l_messages[1][1]["content"]
    assert "Your request: Calculate the model." in prompt and "[calculate] chi_sq/n = 2.3" in prompt
    assert "Old text." in prompt and "R&R 1.1: Hi" in prompt  # the report and the log are its memory
    rock_and_roll.finish(d_turn["stop"])
    analysis, figures, log = split_report(rock_and_roll.report_text())
    assert analysis == "# Analysis report\n\nchi_sq/n = 2.3"  # rewritten by R&R
    assert "R&R 1.1: Hi" in log and "R&R 2.1: Calculate the model. → `calculate` ✓" in log
    assert log.endswith("R&R 2.1: stopped: The fit is good.")
    assert rock_and_roll.flag_calculated is True


def test_plan_of_rock_and_roll_is_its_memory_in_the_report():
    """R&R writes its plan with the first request, marks the steps done and
    rewrites the steps to come; the plan is given back at every request,
    is a part of the report and is kept for the next session."""
    plan_1 = "- [ ] Learn the experiments\n- [ ] Profile matching"
    plan_2 = "- [x] Learn the experiments (one powder, 5 T)\n- [ ] Define the background\n- [ ] Profile matching"
    model = make_model([turn("What does the file hold?", plan=plan_1), turn("Define the background.", plan=plan_2),
                        turn(stop="Done.")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    assert RR_NO_PLAN in model.llm.l_messages[0][1]["content"]
    rock_and_roll.next_turn({"text": "One powder pattern at 5 T."})
    assert f"Your plan:\n{plan_1}" in model.llm.l_messages[1][1]["content"]
    rock_and_roll.next_turn({"text": "Done."})
    assert f"Your plan:\n{plan_2}" in model.llm.l_messages[2][1]["content"]
    text = rock_and_roll.report_text()
    assert take_report_plan(text) == plan_2 and f"{PLAN_HEADING}\n\n{plan_2}" in text
    assert split_report(text)[0] == ""  # not in the analysis
    # the next session reads it; a list of steps or the part of a new report is a plan too
    model = make_model([turn("Next.", plan=["- [x] a", "- [ ] b"]),
                        turn("And next.", report=f"# New\n\n{PLAN_HEADING}\n\n- [x] a\n- [x] b")])
    rock_and_roll = RockAndRoll(model, text)
    rock_and_roll.next_turn(None)
    assert f"Your plan:\n{plan_2}" in model.llm.l_messages[0][1]["content"]
    assert rock_and_roll.plan == "- [x] a\n- [ ] b"
    rock_and_roll.next_turn({"text": "Done."})
    assert rock_and_roll.plan == "- [x] a\n- [x] b" and split_report(rock_and_roll.report_text())[0] == "# New"


def test_models_saved_and_chosen_by_rock_and_roll():
    """R&R saves models by name and chooses one with its motivation: the
    window gets the actions; the report has the table of the models with
    chi_sq/n by the program and the choice, kept for the next session; a
    model not saved in this session is not brought back, and R&R is told."""
    model = make_model([
        turn("Refine the susceptibility.", plan="- [ ] chi\n- [ ] g-tensor"),
        turn("Add a g-tensor.", save_model={"name": "chi", "why": "susceptibility tensor of Ho"},
             restore_model="start"),
        turn(stop="g-tensor is not better.", choose_model={"name": "chi", "why": "same chi_sq/n, fewer parameters"})])
    rock_and_roll = RockAndRoll(model)
    d_turn = rock_and_roll.next_turn(None)
    assert d_turn["save_model"] is None and d_turn["restore_model"] is None and d_turn["choose_model"] is None
    d_turn = rock_and_roll.next_turn({"text": "Refined."})
    assert d_turn["save_model"] == ("chi", "susceptibility tensor of Ho") and d_turn["restore_model"] is None
    rock_and_roll.add_model("chi", "susceptibility tensor of Ho", "data_chi", "pd_h 2.1 (model)")
    assert rock_and_roll.take_model_text("chi") == "data_chi" and rock_and_roll.take_model_text("g") == ""
    d_turn = rock_and_roll.next_turn({"text": "Added."})
    prompt = model.llm.l_messages[2][1]["content"]
    assert 'no model "start" was saved' in prompt and "can be brought back: chi." in prompt
    assert "| chi | R&R 1.1 | pd_h 2.1 (model) | susceptibility tensor of Ho |" in prompt
    assert d_turn["stop"] == "g-tensor is not better."
    assert d_turn["choose_model"] == ("chi", "same chi_sq/n, fewer parameters")
    rock_and_roll.add_choice("chi", "same chi_sq/n, fewer parameters", "pd_h 2.1 (model)", True)
    text = rock_and_roll.report_text()
    models = take_report_models(text)
    assert models.split("\n")[:3] == ["| Model | Saved after | chi_sq/n (by the program) | Why |", "|---|---|---|---|",
                                      "| chi | R&R 1.1 | pd_h 2.1 (model) | susceptibility tensor of Ho |"]
    assert "chosen **chi**: same chi_sq/n, fewer parameters. chi_sq/n: pd_h 2.1 (model)." in models
    assert text.index(PLAN_HEADING) < text.index(MODELS_HEADING) < text.index(LOG_HEADING)
    assert 'R&R 1.1: model "chi" saved' in split_report(text)[2]
    # the next session: the table stays, a new row goes into it, above the choices
    rock_and_roll = RockAndRoll(make_model([]), text)
    rock_and_roll.add_model("g", "g-tensor | anisotropic", "data_g", "")
    models = take_report_models(rock_and_roll.report_text())
    assert models.split("\n")[3] == "| g | R&R 2.0 | - | g-tensor / anisotropic |"
    assert models.rstrip().endswith("chi_sq/n: pd_h 2.1 (model).")
    assert rock_and_roll.session == 2


def test_the_parts_of_the_program_stay_its_own():
    """R&R rewrites its analysis; the log, the figures and the state of the
    model it writes are not taken; it reads the state of the program."""
    model = make_model([turn("Next.", report=f"# New\n\n{LOG_HEADING}\n\n- invented line\n\n"
                                              f"{STATE_HEADING}\n\n| invented |")])
    rock_and_roll = RockAndRoll(model, form_report("# Old", "", "- real line", state="| real state |"))
    rock_and_roll.next_turn(None)
    assert split_report(rock_and_roll.report_text()) == ("# New", "", "- real line")
    assert take_report_state(rock_and_roll.report_text()) == "| real state |"
    assert "| real state |" in model.llm.l_messages[0][1]["content"]


def test_question_of_the_assistant_is_given_to_rock_and_roll():
    model = make_model([turn("Refine the scale."), turn("yes")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    d_turn = rock_and_roll.next_turn({"text": "May I refine? (yes, always, no)", "question": True,
                                      "answer_options": ["yes", "always", "no"]})
    assert d_turn["request"] == "yes"
    prompt = model.llm.l_messages[1][1]["content"]
    assert RR_QUESTION.format(task="Refine the scale.") in prompt and "Possible answers: yes, always, no." in prompt


def test_a_command_is_not_an_answer_to_a_question():
    """In a real run R&R answered a question of a running recipe with the
    recipe itself ('@magnetic_structure_k'): it is asked once more to answer;
    the request the assistant works on stays the one before the answers."""
    model = make_model([turn("@magnetic_structure_k"), turn("@magnetic_structure_k"), turn("yes"),
                        turn("Tb"), turn("Calculate the model.")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    question = {"text": "Q1: Am I right that k is (1/2, 1/2, 0)?", "question": True}
    assert rock_and_roll.next_turn(question)["request"] == "yes"
    assert RR_ANSWER_ONLY in model.llm.l_messages[2][-1]["content"]
    rock_and_roll.next_turn(question)
    assert 'your request "@magnetic_structure_k"' in model.llm.l_messages[3][1]["content"]
    assert rock_and_roll.next_turn({"text": "Done."})["request"] == "Calculate the model."
    assert rock_and_roll.task == "Calculate the model."


def test_a_value_not_known_is_answered_not_known_never_cancel():
    """In a real run R&R answered "cancel" to "Is the instrument resolution
    known from a standard? (Yes, No)" of a profile matching, and the
    refinement of U, V, W was stopped: an unknown value is answered "No" or
    "not known" and the work goes on; "cancel" is refused once."""
    assert RR_QUESTION.count('"cancel"') == 1 and 'Never answer "cancel"' in RR_QUESTION
    assert "not known" in RR_QUESTION and "not sure" in RR_QUESTION
    assert is_cancel("Cancel.") and is_cancel(" cancel ") and not is_cancel("not known")
    model = make_model([turn("Run the profile matching."), turn("cancel"), turn("No")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    question = {"text": "Q1: Is the instrument resolution known from a standard?", "question": True,
                "answer_options": ["Yes", "No"]}
    d_turn = rock_and_roll.next_turn(question)
    assert d_turn["request"] == "No"
    assert RR_NO_CANCEL in model.llm.l_messages[2][-1]["content"]
    assert rock_and_roll.task == "Run the profile matching."


def test_rock_and_roll_reads_the_results_of_the_steps_and_does_not_repeat():
    """The chat shows the steps one by one and the reply was 'Done.': R&R
    gets the reply with the results of the steps (text_all), the end of a
    long one too; a request sent before is not sent again."""
    model = make_model([turn("@summarize_object"), turn("@summarize_object"), turn("What is the temperature?")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    s_steps = "[summarize_object] setup: temperature 1.8" + " x" * 3000 + " the end of the steps"
    d_turn = rock_and_roll.next_turn({"text": "Done.", "text_all": s_steps})
    prompt = model.llm.l_messages[1][1]["content"]
    assert "[summarize_object] setup: temperature 1.8" in prompt and "the end of the steps" in prompt
    assert RR_REPEATED in model.llm.l_messages[2][-1]["content"]
    assert d_turn["request"] == "What is the temperature?"


def test_a_request_to_save_a_model_is_given_as_the_key():
    """In a run R&R asked the assistant "Save the current model as
    'chi11_iso' ...", and the assistant spent its steps looking for a way to
    do it: R&R is told once that the program saves the models from its keys."""
    request = "Save the current model as 'chi11_iso' (chi_sq/n = 976). Then set the type Cani and refine."
    assert asks_model_action(request, [])
    assert asks_model_action("Restore the model ciso and refine kappa.", ["ciso"])
    assert not asks_model_action("Restore the parameters before the last refinement.", ["ciso"])
    assert not asks_model_action("Refine the scale and save nothing.", [])
    model = make_model([turn("Calculate the model."), turn(request),
                        turn("Set the type Cani and refine.", save_model={"name": "chi11_iso", "why": "Ciso"})])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    d_turn = rock_and_roll.next_turn({"text": "chi_sq/n = 976"})
    assert model.llm.l_messages[2][-1]["content"] == RR_MODEL_BY_KEY
    assert d_turn["request"] == "Set the type Cani and refine."
    assert d_turn["save_model"] == ("chi11_iso", "Ciso")
    # with the key the request is taken as it is
    model = make_model([turn("Calculate the model."), turn(request, save_model="chi11_iso")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    assert rock_and_roll.next_turn({"text": "chi_sq/n = 976"})["request"] == request


def test_an_answer_out_of_the_format_is_asked_again():
    """A reply of R&R cut at the limit of the tokens (not a JSON object) does
    not end the session: R&R is asked once again for the format."""
    model = make_model([turn("Hi"), '{"analysis": "The fit is bad", "report_add": "## Fit\n\nchi_sq/n is',
                        turn("Calculate the model.")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    d_turn = rock_and_roll.next_turn({"text": "Hello"})
    assert d_turn["request"] == "Calculate the model." and d_turn["stop"] is None
    assert model.llm.l_messages[2][-1]["content"] == RR_NO_FORMAT
    # a stop with a reason is taken at once
    model = make_model([turn("Hi"), turn(stop="Done.")])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    assert rock_and_roll.next_turn({"text": "Hello"})["stop"] == "Done." and len(model.llm.l_messages) == 2


def test_stop_without_a_request_after_the_limit_and_a_long_memory():
    rock_and_roll = RockAndRoll(make_model(["not json", "still not json", "never json"]))
    assert rock_and_roll.next_turn(None)["stop"] == RR_NO_REQUEST
    rock_and_roll = RockAndRoll(make_model([turn("a"), turn("b")]), max_requests=1)
    rock_and_roll.next_turn(None)
    assert rock_and_roll.next_turn({"text": "done"})["stop"] == RR_LIMIT.format(n=1)
    model = make_model([turn("a")])
    RockAndRoll(model, "x" * 10000).next_turn(None)
    prompt = model.llm.l_messages[0][1]["content"]
    assert RR_LONG_MEMORY.format(n=6000) in prompt and len(prompt) < 9000


def test_tools_outside_the_object_are_errors_in_rock_and_roll():
    assistant = make_assistant([])
    obj = cryspy.str_to_globaln(RCIF)
    assistant.flag_rock_and_roll = True
    result, flag_changed = assistant.run_tool_checked("save_fullprof_files", obj, {"file_pcr": "x.pcr"})
    assert result.startswith("Error: save_fullprof_files acts outside the model") and flag_changed is False
    assert not assistant.run_tool_checked("summarize_object", obj, {})[0].startswith("Error")


# R&R and the assistant in the window

@pytest.fixture
def chat(qapp, monkeypatch):
    """The window of the assistant on an object; the threads run at once."""
    from cryspy_editor.widgets.ui_assistant import AssistantWindow

    def make(replies, obj=None, settings=None):
        obj = cryspy.str_to_globaln(RCIF) if obj is None else obj
        window = AssistantWindow(take_cryspy_object=lambda: obj, peek_cryspy_object=lambda: obj)
        window.assistant = make_assistant(replies, settings=settings)

        def start_thread(worker, on_finished, on_error):
            window.l_worker.append(worker)
            worker.finished.connect(on_finished)
            worker.error.connect(on_error)
            if not window.flag_hold:
                worker.run()
        window.l_worker, window.flag_hold = [], False
        monkeypatch.setattr(window, "_start_thread", start_thread)
        l_window.append(window)
        return window, obj
    l_window = []
    yield make
    for window in l_window:
        window.deleteLater()


def test_rock_and_roll_asks_the_assistant_like_a_person(chat):
    window, obj = chat([
        turn("Set the cell length a to 5.5.", report_add="# Analysis report\n\nThe cell is checked."),
        reply(("set_parameter", {"path": "cell.length_a", "value": 5.5}), answer="The cell is set."),
        turn(report_add="a = 5.5 Å now.", stop="Nothing more to check.")])
    window.start_rock_and_roll()
    text = window.history_view.toPlainText()
    assert "R&R:\nSet the cell length a to 5.5." in text and "AI:\n" in text and "You:" not in text
    assert "Rock and Roll ended: Nothing more to check." in text
    # the assistant worked on the object of the file
    assert take_length_a(obj) == pytest.approx(5.5)
    analysis, _, log = split_report(take_report_text(obj))
    assert analysis == "# Analysis report\n\nThe cell is checked.\n\na = 5.5 Å now."
    assert "R&R 1.1: Set the cell length a to 5.5. → `set_parameter` ✓" in log
    assert "stopped: Nothing more to check." in log
    # the assistant never reads the report: it is not in its prompt
    prompt_assistant = json.dumps(window.assistant.model.llm.l_messages[1])
    assert "The cell is checked." not in prompt_assistant
    # R&R read the reply of the assistant
    assert "The cell is set." in window.assistant.model.llm.l_messages[2][1]["content"]
    from cryspy_editor.widgets.ui_assistant import MODE_ACT
    assert window.mode() == MODE_ACT and window.rock_and_roll is None
    assert window.assistant.flag_rock_and_roll is False and not window.button_stop.isEnabled()


def test_rock_and_roll_answers_the_questions_of_the_assistant(chat):
    window, obj = chat([
        turn("Set the cell length a to 5.5."),
        reply(("set_parameter", {"path": "cell.length_a", "value": 5.5})),
        turn("yes"),
        turn(stop="Done.")], settings={"auto_approve": ["read"]})  # a change needs approval
    window.start_rock_and_roll()
    text = window.history_view.toPlainText()
    assert "R&R:\nyes" in text
    prompt = window.assistant.model.llm.l_messages[2][1]["content"]
    assert RR_QUESTION.format(task="Set the cell length a to 5.5.") in prompt and "Possible answers:" in prompt
    assert take_length_a(obj) == pytest.approx(5.5)
    assert "asks a question" in take_report_text(obj)


def test_stop_of_the_person_ends_rock_and_roll_after_the_running_step(chat):
    window, obj = chat([turn("Calculate the model.")])
    window.flag_hold = True
    window.start_rock_and_roll()
    assert window.button_stop.isEnabled()
    window.on_stop()
    window.flag_hold = False
    window.l_worker[-1].run()
    text = window.history_view.toPlainText()
    assert "Rock and Roll ended: Stopped by the person." in text
    assert "R&R:\nCalculate the model." not in text  # the request is not sent
    assert window.assistant.model.llm.replies == []
    assert "stopped: Stopped by the person." in take_report_text(obj)


def test_figures_of_the_calculated_object_stay_in_the_saved_file(chat, tmp_path):
    window, obj = chat([turn("Calculate the model."), reply(("calculate", {})),
                        turn(report_add="# Analysis report\n\nCalculated.", stop="Done.")],
                       obj=cryspy.load_file(F_POWDER))
    window.start_rock_and_roll()
    report = take_report_text(obj)
    assert FIGURES_HEADING in report and report.count("](data:image/png;base64,") == 1
    # the program writes the state of the model: chi_sq/n of one calculation
    state = take_report_state(report)
    assert "at the end of the session R&R 1" in state and "| pd_pnd | model | 13.75 | 658 |" in state
    f_name = tmp_path / "analysed.rcif"
    f_name.write_text(obj.to_cif())
    obj_2 = cryspy.load_file(str(f_name))
    assert take_report_text(obj_2) == report
    assert "src='data:image/png;base64," in obj_2["report_md"].report_html()


def test_no_model_is_brought_back_while_the_assistant_waits_for_an_answer():
    """A pending question of the assistant belongs to the object it works
    on: R&R is told that the model is not brought back, and a choice made
    then is recorded without bringing the model back."""
    model = make_model([turn("Run the recipe."),
                        turn("not known", save_model="chi", restore_model="chi"),
                        turn(stop="Done.", choose_model={"name": "chi", "why": "better"})])
    rock_and_roll = RockAndRoll(model)
    rock_and_roll.next_turn(None)
    question = {"text": "Q1: Is the resolution known?", "question": True}
    d_turn = rock_and_roll.next_turn(question)
    assert d_turn["save_model"] == ("chi", "") and d_turn["restore_model"] is None
    rock_and_roll.add_model("chi", "", "data_chi", "")
    d_turn = rock_and_roll.next_turn(question)
    assert "the assistant waits for your answer" in model.llm.l_messages[2][1]["content"]
    assert d_turn["choose_model"] == ("chi", "better") and d_turn["flag_restore_chosen"] is False


def test_rock_and_roll_brings_back_the_model_it_chose(qapp, monkeypatch):
    """The window keeps the models R&R saves (in History of the main window)
    and brings back the chosen one; the report of R&R stays the last one."""
    from cryspy_editor.widgets.ui_assistant import AssistantWindow
    d_file = {"obj": cryspy.str_to_globaln(RCIF)}
    l_kept = []

    def keep_model(name):
        l_kept.append(name)
        return d_file["obj"].to_cif()

    def restore_model(name, text):
        d_file["obj"] = cryspy.str_to_globaln(text)
        return True

    window = AssistantWindow(take_cryspy_object=lambda: d_file["obj"], peek_cryspy_object=lambda: d_file["obj"],
                             keep_model=keep_model, restore_model=restore_model)
    window.assistant = make_assistant([
        turn("Set the cell length a to 5.5.", report_add="# Analysis"),
        reply(("set_parameter", {"path": "cell.length_a", "value": 5.5}), answer="Set."),
        turn("Set the cell length a to 6.", save_model={"name": "a 5.5", "why": "first model"}),
        reply(("set_parameter", {"path": "cell.length_a", "value": 6.0}), answer="Set."),
        turn(stop="Done.", choose_model={"name": "a 5.5", "why": "the better one"})])

    def start_thread(worker, on_finished, on_error):
        worker.finished.connect(on_finished)
        worker.error.connect(on_error)
        worker.run()
    monkeypatch.setattr(window, "_start_thread", start_thread)
    try:
        window.start_rock_and_roll()
        assert l_kept == ["a 5.5"]
        assert take_length_a(d_file["obj"]) == pytest.approx(5.5)
        text = take_report_text(d_file["obj"])
        assert "| a 5.5 | R&R 1.1 |" in take_report_models(text) and "chosen **a 5.5**: the better one." in text
        assert 'model "a 5.5" brought back' in text and "stopped: Done." in text
    finally:
        window.deleteLater()


def test_without_model_or_file(chat):
    window, _ = chat([], obj=cryspy.str_to_globaln("global_"))
    window.assistant = None
    window.start_rock_and_roll()
    assert "No model is loaded" in window.history_view.toPlainText()
    window.assistant = make_assistant([])
    window.start_rock_and_roll()
    assert "No file is opened" in window.history_view.toPlainText() and window.rock_and_roll is None


def test_modes_in_the_window(qapp, monkeypatch):
    from PyQt5 import QtWidgets

    from cryspy_editor.widgets.ui_assistant import (
        MODE_ACT,
        MODE_PLAN,
        MODE_RR,
        AssistantController,
        take_saved_mode,
    )
    main_window = QtWidgets.QMainWindow()
    d_setup = {"assistant_plan_mode": True}  # the setting of older versions
    controller = AssistantController(main_window, d_setup, lambda: True, lambda: None, lambda: None)
    window = controller.window
    l_start, l_request = [], []
    monkeypatch.setattr(window, "start_rock_and_roll", lambda remark="": l_start.append(remark))
    monkeypatch.setattr(window, "_start_request", lambda question: l_request.append(question))
    try:
        assert window.mode() == MODE_PLAN
        l_label = [window.combo_mode.itemText(i) for i in range(window.combo_mode.count())]
        assert l_label == ["Act", "Plan", "Rock and Roll"]
        # choosing Rock and Roll starts it at once
        window.combo_mode.setCurrentIndex(window.combo_mode.findData(MODE_RR))
        window.on_mode_chosen(window.combo_mode.currentIndex())
        assert l_start == [""]
        # words typed before are the remark for R&R
        window.input_line.setText("look at the background too")
        window.on_mode_chosen(window.combo_mode.currentIndex())
        assert l_start[-1] == "look at the background too" and window.input_line.text() == ""
        # words sent in this mode start it again with them
        window.input_line.setText("and the zero shift")
        window.on_send()
        assert l_start[-1] == "and the zero shift" and l_request == []
        controller.save_window_state()
        assert d_setup["assistant_mode"] == MODE_RR and "assistant_plan_mode" not in d_setup
        window.set_mode(MODE_ACT)
        window.input_line.setText("calculate")
        window.on_send()
        assert l_request == ["calculate"]
    finally:
        controller.shutdown()
        main_window.deleteLater()
    # Rock and Roll is not taken again at the next start; Act and Plan are
    assert take_saved_mode({"assistant_mode": MODE_RR}) == MODE_ACT
    assert take_saved_mode({"assistant_mode": MODE_PLAN}) == MODE_PLAN
    assert take_saved_mode({}) == MODE_ACT


def test_window_writes_the_report_and_renews_its_view_at_most_once_in_an_interval(qapp):
    from cryspy_editor.widgets.ui_assistant import AssistantWindow
    obj = cryspy.str_to_globaln(RCIF)
    window = AssistantWindow(peek_cryspy_object=lambda: obj)
    l_renew = []
    window.signal_report_changed.connect(l_renew.append)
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


def test_rock_and_roll_in_real_threads(qapp):
    """Every step starts a thread from the result of the step before: the
    old thread ends first, only the current one makes the window free."""
    import time

    from cryspy_editor.widgets.ui_assistant import AssistantWindow
    obj = cryspy.str_to_globaln(RCIF)
    window = AssistantWindow(take_cryspy_object=lambda: obj, peek_cryspy_object=lambda: obj)
    window.assistant = make_assistant([
        turn("Set the cell length a to 5.5."),
        reply(("set_parameter", {"path": "cell.length_a", "value": 5.5})),
        turn("What is the cell now?"),
        reply(answer="a = 5.5"),
        turn(stop="Done.")])
    try:
        window.start_rock_and_roll()
        time_end = time.monotonic() + 20
        while (window.rock_and_roll is not None or window.is_busy()) and time.monotonic() < time_end:
            qapp.processEvents()
            time.sleep(0.01)
        assert window.rock_and_roll is None and not window.is_busy()
        text = window.history_view.toPlainText()
        assert text.count("R&R:\n") == 3 and "Rock and Roll ended: Done." in text
        assert take_length_a(obj) == pytest.approx(5.5)
    finally:
        window.shutdown()
        window.deleteLater()


def test_rock_and_roll_does_not_ask_r_f2_of_a_powder():
    """R&R asked the assistant again and again for R_F2 of a powder pattern,
    which has chi_sq/n only."""
    from cryspy_editor.widgets.assistant_rock_and_roll import RR_PROMPT
    assert "a powder pattern has chi_sq/n only" in RR_PROMPT


def test_rock_and_roll_compares_models_with_and_without_an_atom_in_doubt():
    """Ti of Ho2Ti2O7 (Ti4+ by the charge balance) got a negative
    susceptibility: R&R compares the models with and without it and says
    why it keeps one."""
    from cryspy_editor.widgets.assistant_rock_and_roll import RR_PROMPT
    assert "with and without the magnetic part of an atom in doubt" in RR_PROMPT
    assert "keep both atoms and say why" in RR_PROMPT
