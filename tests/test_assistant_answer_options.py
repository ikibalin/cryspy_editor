"""Possible answers of a question written by the model in its answer are
shown as buttons; the user clicks one or types another answer."""
import json

import cryspy
import pytest

from cryspy_editor.widgets.assistant import take_answer_options
from cryspy_editor.widgets.assistant_agent import ASK_RULE

from test_assistant import RCIF, make_assistant, reply
from test_assistant_agent import final, step


@pytest.mark.parametrize("answer, l_option", [
    ("chi_sq/n is 3.2. What next?\n1. Refine the scale.\n2. Refine **atomic positions**\n3) `adp`",
     ["Refine the scale", "Refine atomic positions", "adp"]),
    ("The fit is good.\n- extinction\n- absorption correction\nWhich one should I add?",
     ["extinction", "absorption correction"]),
    ("Что уточнять дальше?\n\na) масштаб\nb) положения атомов", ["масштаб", "положения атомов"]),
    ("Which model?\n• gauss\n• lorentz", ["gauss", "lorentz"]),
])
def test_options_of_a_question(answer, l_option):
    assert take_answer_options(answer) == l_option


@pytest.mark.parametrize("answer", [
    "",
    "Shall I refine the scale?",  # no list: typed or yes/no
    "Refined:\n1. scale 1.02\n2. a 5.43\nchi_sq/n is 1.1.",  # a list of results, no question
    "Which next?\n1. scale",  # one item is no choice
    "Which next?\n" + "\n".join(f"{number}. option {number}" for number in range(1, 8)),  # too many
    "Which next?\n1. " + "x" * 200 + "\n2. y",  # a long item is a text, not an answer
    "Refined:\n1. scale\n2. cell\nThe scale is usual.\nThe cell is rarely needed.\nAnything else?",
])
def test_no_options(answer):
    assert take_answer_options(answer) == []


def test_rule_asks_for_options():
    assert '"options"' in ASK_RULE


def test_options_of_an_answer_of_the_model():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(answer="Which parameters?\n1. scale\n2. cell")])
    result = assistant.ask("refine something", obj)
    assert result["options"] == ["scale", "cell"]
    assert result["question"] is False  # the next request is free: a click or a typed answer


def test_options_of_the_final_answer_of_the_agent():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(("work_step_by_step", {})), step("list_parameters"),
                                final("Nothing is refined. What should I refine?\n- scale\n- cell")])
    result = assistant.ask("look at the parameters", obj)
    assert result["options"] == ["scale", "cell"]


def test_no_options_while_a_question_of_an_action_is_asked():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(("ask_user", {"question": "Which one?", "options": ["a", "b"]}),
                                      answer="Which one?\n1. a\n2. b")])
    result = assistant.ask("do it", obj)
    assert result["question"] is True and result["options"] == []


def test_buttons_of_the_options(qapp):
    from cryspy_editor.widgets.ui_assistant import AssistantWindow
    window = AssistantWindow()
    try:
        option = "Refine the atomic positions and the atomic displacement parameters together"
        window.on_reply({"text": "...", "question": False, "options": ["scale", option]})
        assert window.l_link[0] == ("request", "scale", "scale")
        kind, label, value = window.l_link[1]
        assert kind == "request" and value == option and len(label) <= 60
    finally:
        window.close()
