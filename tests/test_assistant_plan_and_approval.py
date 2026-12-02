"""The approval of the actions of the model (setting "auto_approve") and the
Plan mode: the model writes the steps as a recipe, the user runs them."""
import os

import cryspy
import pytest

from cryspy_editor.widgets.assistant import NO_PLAN, take_plan_actions
from cryspy_editor.widgets.assistant_tools import take_action_class

from test_assistant import RCIF, make_assistant, reply
from test_assistant_agent import final, step
from test_assistant_recipe_writing import RECIPE, recipe_folder  # noqa: F401 (fixture)

DEFAULTS = {}  # settings of the user who changed nothing: reading and changes without asking


def take_length_a(obj) -> float:
    return obj.data_cell.cell.length_a


def test_classes_of_actions():
    assert take_action_class("list_parameters") == "read"
    assert take_action_class("check_recipe_text") == "read"
    assert take_action_class("set_parameter") == "change"
    assert take_action_class("refine") == "run"
    assert take_action_class("call_method") == "run"


def test_refinement_of_the_model_is_asked_and_refused():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(("work_step_by_step", {})), step("refine"),
                                final("The refinement was not allowed.")], settings=DEFAULTS)
    result = assistant.ask("refine the cell step by step", obj)
    assert result["question"] is True
    assert "Run refine? (yes; always: all run actions of this chat; no)" in result["text"]
    assert [label for label, _ in assistant.dialog.current_options()] == ["yes", "always", "no", "Cancel"]

    result = assistant.ask("no", obj)
    assert result["question"] is False
    assert result["text"].endswith("The refinement was not allowed.")
    assert "the user did not allow refine" in assistant.model.llm.l_messages[-1][-1]["content"]


def test_change_allowed_once_and_always():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([
        reply(("work_step_by_step", {})), step("set_parameter", {"path": "cell.length_a", "value": 5.1}),
        step("set_parameter", {"path": "cell.length_a", "value": 5.2}), final("Set twice."),
        reply(("work_step_by_step", {})), step("set_parameter", {"path": "cell.length_a", "value": 5.3}),
        final("Set again.")], settings={"auto_approve": ["read"]})
    l_called = []
    result = assistant.ask("set a to 5.1, then to 5.2", obj, on_action=l_called.append)
    assert "Run set_parameter" in result["text"]
    result = assistant.ask("yes", obj, on_action=l_called.append)
    assert result["question"] is True  # the second change is asked again
    assert take_length_a(obj) == pytest.approx(5.1)
    result = assistant.ask("always", obj, on_action=l_called.append)
    assert result["question"] is False
    assert result["text"].endswith("Set twice.")
    assert take_length_a(obj) == pytest.approx(5.2)
    # "always" holds for the rest of the chat
    result = assistant.ask("set a to 5.3", obj, on_action=l_called.append)
    assert result["question"] is False
    assert take_length_a(obj) == pytest.approx(5.3)


def test_changes_are_done_without_asking_by_default():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(("set_parameter", {"path": "cell.length_a", "value": 5.5}))],
                               settings=DEFAULTS)
    result = assistant.ask("set a to 5.5", obj)
    assert result["question"] is False
    assert take_length_a(obj) == pytest.approx(5.5)


def test_nothing_without_asking():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(("set_parameter", {"path": "cell.length_a", "value": 5.5}))],
                               settings={"auto_approve": []})
    result = assistant.ask("set a to 5.5", obj)
    assert result["question"] is True
    assert take_length_a(obj) == pytest.approx(5.0)
    result = assistant.ask("да", obj)  # the answer in the language of the user
    assert result["flag_object_changed"] is True
    assert take_length_a(obj) == pytest.approx(5.5)
    # an action typed by the user is never asked
    result = assistant.ask("@set_parameter path=cell.length_a value=5.6", obj)
    assert result["question"] is False
    assert take_length_a(obj) == pytest.approx(5.6)


def test_cancel_stops_the_work():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(("work_step_by_step", {})), step("refine")], settings=DEFAULTS)
    assistant.ask("refine", obj)
    result = assistant.ask("cancel", obj)
    assert result["text"] == "Stopped: refine is not done."
    assert assistant.agent is None and assistant.dialog is None


def test_actions_of_a_plan():
    assert take_plan_actions(RECIPE) == {"fix_parameters", "calculate", "refine_parameters", "refine"}


def make_plan(obj, l_reply_run=()):
    """An assistant in Plan mode that wrote the plan RECIPE."""
    assistant = make_assistant([step("check_recipe_text", {"text": RECIPE}),
                                step("refine", thought="Try it."),  # not a reading action
                                final(f"Here is the plan:\n```\n{RECIPE}```"), *l_reply_run],
                               settings=DEFAULTS)
    assistant.flag_plan_mode = True
    return assistant, assistant.ask("refine the scale, then the positions", obj)


def test_plan_is_written_and_changes_nothing():
    obj = cryspy.str_to_globaln(RCIF)
    assistant, result = make_plan(obj)
    assert result["plan"] is True and result["question"] is False
    assert result["flag_object_changed"] is False
    assert "The plan:\nRecipe scale_then_positions" in result["text"]
    assert "scale_then_positions is correct: 3 steps" in result["text"]
    l_messages = assistant.model.llm.l_messages
    request = l_messages[0][-1]["content"]
    assert request.startswith("Plan mode: change nothing now.")
    assert "The request: refine the scale, then the positions" in request
    assert "the action 'refine' cannot be used here" in l_messages[2][-1]["content"]
    assert assistant.plan["name"] == "scale_then_positions"
    assert take_length_a(obj) == pytest.approx(5.0)


def test_plan_is_run_without_asking_its_actions():
    obj = cryspy.str_to_globaln(RCIF)
    assistant, _ = make_plan(obj, [step("fix_parameters"), step("calculate"), step("call_method", {"method": "x"})])
    assistant.flag_plan_mode = False  # the window sends what the button says
    assistant.model.settings["auto_approve"] = ()  # nothing without asking but the plan
    l_called = []
    result = assistant.ask("@run_plan", obj, on_action=l_called.append)
    assert l_called[:2] == ["fix_parameters", "calculate"]  # the actions of the plan without a question
    assert result["question"] is True  # call_method is not in the plan
    assert "Run call_method" in result["text"]
    l_messages = assistant.model.llm.l_messages
    l_text = [message["content"] for message in l_messages[3]]
    assert "Follow the plan for: refine the scale, then the positions" in l_text[-3]
    assert l_text[-1].startswith("Result of get_recipe:\nRecipe scale_then_positions")


def test_plan_is_changed_by_the_next_request():
    obj = cryspy.str_to_globaln(RCIF)
    assistant, _ = make_plan(obj, [final(RECIPE.replace("atomic positions", "adp"))])
    result = assistant.ask("refine adp instead of the positions", obj)
    assert result["plan"] is True
    assert any("The current plan (change it as asked):\nRecipe scale_then_positions" in message["content"]
               for message in assistant.model.llm.l_messages[-1])
    assert '{"pattern": "adp"}' in assistant.plan["text"]
    assert assistant.plan["request"] == "refine the scale, then the positions"


def test_wrong_plan_is_not_kept():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([final("Recipe bad: no steps")], settings=DEFAULTS)
    assistant.flag_plan_mode = True
    result = assistant.ask("make a plan", obj)
    assert result["plan"] is False
    assert "Error" in result["text"]
    assert assistant.ask("@run_plan", obj)["text"] == NO_PLAN


def test_plan_is_saved_as_a_recipe(recipe_folder):  # noqa: F811 (fixture)
    obj = cryspy.str_to_globaln(RCIF)
    assistant, _ = make_plan(obj)
    result = assistant.ask("@save_plan", obj)
    assert not result["text"].startswith("Error"), result["text"]
    assert os.path.isfile(os.path.join(str(recipe_folder), "scale_then_positions.txt"))


def test_auto_approve_in_model_settings(qapp):
    from cryspy_editor.widgets.ui_assistant import ModelSettingsDialog
    dialog = ModelSettingsDialog("model.gguf", {"auto_approve": ["read"]})
    try:
        assert dialog.settings()["auto_approve"] == ["read"]
        dialog.d_check_approve["run"].setChecked(True)
        assert dialog.settings()["auto_approve"] == ["read", "run"]
        dialog.set_defaults()
        assert dialog.settings()["auto_approve"] == ["read", "change"]
    finally:
        dialog.close()


def test_plan_mode_is_kept_and_its_buttons_are_shown(qapp):
    from PyQt5 import QtWidgets

    from cryspy_editor.widgets.ui_assistant import MODE_ACT, MODE_PLAN, AssistantController
    main_window = QtWidgets.QMainWindow()
    d_setup = {"assistant_mode": MODE_PLAN}
    controller = AssistantController(main_window, d_setup, lambda: True, lambda: None, lambda: None)
    window = controller.window
    try:
        assert window.mode() == MODE_PLAN
        window.on_reply({"text": "The plan: ...", "plan": True, "question": False})
        assert [label for _, label, _ in window.l_link] == ["Run the plan", "Save as recipe"]
        window.set_mode(MODE_ACT)
        controller.save_window_state()
        assert d_setup["assistant_mode"] == MODE_ACT
    finally:
        controller.shutdown()
        main_window.deleteLater()


def test_request_after_a_run_plan_is_a_new_plan():
    obj = cryspy.str_to_globaln(RCIF)
    assistant, _ = make_plan(obj, [step("fix_parameters"), final("Done."), final(RECIPE)])
    assistant.ask("@run_plan", obj)
    result = assistant.ask("calculate the model", obj)
    assert result["plan"] is True
    assert not any("The current plan" in message["content"] for message in assistant.model.llm.l_messages[-1])
    assert assistant.plan["request"] == "calculate the model"


PLAN_USING_RECIPE = """Recipe refine_atoms: Positions and ADP of TbTe3
Requests: refine positions and ADP
For: single_crystal

1. start: Calculate the start model.
   Actions: calculate
2. atoms: The recipe of the CookBook.
   Actions: use_recipe {"name": "refine_atoms"}

Final answer: chi_sq/n at the start and at the end.
"""


def test_plan_named_as_a_recipe_is_renamed():
    """A plan named refine_atoms would replace the recipe of CrysPy when
    saved and would use itself in its step use_recipe refine_atoms."""
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([final(PLAN_USING_RECIPE)], settings=DEFAULTS)
    assistant.flag_plan_mode = True
    result = assistant.ask("refine positions and ADP", obj)
    assert result["plan"] is True, result["text"]
    assert assistant.plan["name"] == "plan_refine_atoms"
    assert assistant.plan["text"].startswith("Recipe plan_refine_atoms: Positions and ADP of TbTe3")
    assert 'use_recipe {"name": "refine_atoms"}' in assistant.plan["text"]
    assert "replaces it" not in result["text"]
    assert "never copy its steps" in assistant.model.llm.l_messages[0][-1]["content"]


def test_actions_of_the_recipes_used_by_the_plan_are_allowed():
    l_action = take_plan_actions(PLAN_USING_RECIPE.replace("Recipe refine_atoms", "Recipe plan_x"))
    assert {"calculate", "use_recipe", "refine_parameters", "refine"} <= l_action
