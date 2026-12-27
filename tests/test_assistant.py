"""Tests of the AI assistant logic without llama-cpp-python, and of its
window."""
import json
import os

import cryspy
import pytest

from cryspy_editor.widgets import assistant as assistant_module
from cryspy_editor.widgets.assistant import (
    Assistant,
    LocalModel,
    take_decision,
    take_json_object,
)
from cryspy_editor.widgets.assistant_tools import ACTION_CLASSES, is_answer_tool


class FakeLlama:
    """Returns prepared replies instead of running a model."""

    def __init__(self, replies, n_ctx=4096):
        self.replies = list(replies)
        self.l_messages = []
        self._n_ctx = n_ctx

    def n_ctx(self):
        return self._n_ctx

    def close(self):
        self.flag_closed = True

    def tokenize(self, text: bytes, add_bos=True):
        # about 4 characters per token, as for real models on English text
        return list(range((len(text) + 3) // 4))

    def create_chat_completion(self, messages, max_tokens=512, **kwargs):
        self.l_messages.append(messages)
        n_prompt = sum(len(self.tokenize(m["content"].encode())) + 8
                       for m in messages)
        if n_prompt + max_tokens > self._n_ctx:
            raise ValueError(
                f"Requested tokens ({n_prompt + max_tokens}) exceed context "
                f"window of {self._n_ctx}")
        return {"choices": [{"message": {"content": self.replies.pop(0)}}]}


def make_model(replies, settings=None):
    """settings None: every action is done without asking (the tests of the
    approval give the settings, e.g. {} for the defaults)."""
    if settings is None:
        settings = {"auto_approve": ACTION_CLASSES}
    model = LocalModel.__new__(LocalModel)
    model.model_path = "fake.gguf"
    model.settings = assistant_module.take_settings(settings)
    model.llm = FakeLlama(replies)
    return model


def make_assistant(replies, settings=None):
    return Assistant(make_model(replies, settings))


RCIF = """
global_

data_cell
_cell_length_a 5.0()
_cell_length_b 5.0
_cell_length_c 5.0
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
"""


def reply(*actions, answer=""):
    """Reply of the model: actions are (name, arguments) pairs."""
    return json.dumps({"actions": [{"action": name, "arguments": arguments}
                                   for name, arguments in actions],
                       "answer": answer})


def test_take_json_object():
    assert take_json_object('Sure! {"action": "none", "answer": "a {b}"} ok') == \
        {"action": "none", "answer": "a {b}"}
    assert take_json_object('{"a": {"b": 1}}') == {"a": {"b": 1}}
    assert take_json_object("{bad} then {\"a\": 1}") == {"a": 1}
    assert take_json_object("no json") is None


def test_take_decision_forms():
    assert take_decision(reply(("refine", {}), answer="ok")) == \
        {"actions": [("refine", {})], "answer": "ok"}
    # a single step, arguments as the other keys, the old "tool" key
    assert take_decision('{"action": "set_parameter", "path": "a", "value": 1}') == \
        {"actions": [("set_parameter", {"path": "a", "value": 1})], "answer": ""}
    assert take_decision('{"tool": "none", "arguments": {}, "answer": "hi"}') == \
        {"actions": [], "answer": "hi"}
    assert take_decision('{"message": "hello"}')["answer"] == "hello"
    assert take_decision("plain text") == {"actions": [], "answer": "plain text"}


def test_answer_without_action():
    assistant = make_assistant([reply(answer="Bragg law")])
    result = assistant.ask("What is Bragg law?", None)
    assert result["text"] == "Bragg law"
    assert result["flag_object_changed"] is False
    assert len(assistant.history) == 2


def test_invalid_json_is_answer():
    assistant = make_assistant(["plain text"])
    result = assistant.ask("hello", None)
    assert result["actions"] == []
    assert result["text"] == "plain text"


def test_unknown_action_is_corrected():
    assistant = make_assistant([reply(("rm_rf", {})),
                                reply(("summarize_object", {})),
                                reply(answer="One data block.")])
    obj = cryspy.str_to_globaln(RCIF)
    result = assistant.ask("what is loaded?", obj)
    # the error went back to the model, which corrected the action
    assert "unknown tool" in assistant.model.llm.l_messages[1][-1]["content"]
    assert [action for action, _, _ in result["actions"]] == ["summarize_object"]
    assert result["text"].endswith("One data block.")


def test_error_stays_after_retries():
    assistant = make_assistant([reply(("show_model", {}))] * 3 + [reply(answer="Open a file.")])
    result = assistant.ask("show", None)
    assert "no CrysPy object" in result["text"]
    assert result["text"].endswith("Open a file.")
    # the first reply, the retries and the answer from the result
    assert len(assistant.model.llm.l_messages) == 1 + assistant_module.MAX_RETRIES + 1


def test_help_from_cryspy():
    # a request in another language is rewritten in English first (one call)
    assistant = make_assistant(["How to describe multipoles?",
                                reply(("get_help", {"query": "multipoles"})),
                                reply(answer="Use atom_rho_multipole.")])
    l_called = []
    result = assistant.ask("как описать мультиполи?", None, on_action=l_called.append)
    assert l_called == ["get_help"]
    # the help page itself is shown to the user, then the answer
    assert "atom_rho_multipole" in result["text"]
    assert result["text"].endswith("Use atom_rho_multipole.")
    assert result["flag_object_changed"] is False
    # the answer is made from the result of get_help
    assert "Result of get_help" in assistant.model.llm.l_messages[-1][-1]["content"]


def test_help_without_query_takes_question():
    assistant = make_assistant([reply(("get_help", {})), reply(answer="ok")])
    result = assistant.ask("thermal vibrations", None)
    assert result["actions"][0][1] == {"query": "thermal vibrations"}


def test_several_actions_in_one_reply():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([
        reply(("fix_parameters", {}), ("refine_parameters", {"pattern": "cell.length_b"}),
              answer="Done.")])
    result = assistant.ask("fix everything and refine b", obj)
    assert [action for action, _, _ in result["actions"]] == \
        ["fix_parameters", "refine_parameters"]
    assert result["flag_object_changed"] is True
    assert len(obj.get_variable_names()) == 1
    # only actions that change the object: no second call for the answer
    assert len(assistant.model.llm.l_messages) == 1
    assert result["text"].endswith("Done.")


def test_list_parameters_and_history():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([
        reply(("list_parameters", {"refined_only": True})),
        reply(answer="length_a is refined."),
        reply(answer="ok"),
    ])
    text = assistant.ask("which parameters are refined?", obj)["text"]
    assert "cell.length_a" in text
    assistant.ask("thanks", obj)
    # history is sent back to the model
    assert len(assistant.model.llm.l_messages[-1]) == 1 + 2 + 1


def test_actions_beyond_the_limit_of_a_request_are_done_by_the_agent():
    """Ten actions at once: those beyond MAX_STEPS were dropped without a
    word, and R&R asked for them again and again. The agent loop does
    them, then the model answers from all the results."""
    obj = cryspy.str_to_globaln(RCIF)
    # ten different patterns, all matching (no match is an error, corrected by the model)
    l_step = [("list_parameters", {"pattern": "cell.length_a"[:ind + 1]}) for ind in range(10)]
    assert len(l_step) > assistant_module.MAX_STEPS
    assistant = make_assistant([reply(*l_step), reply(answer="ok")])
    result = assistant.ask("loop", obj)
    assert [(action, arguments) for action, arguments, _ in result["actions"]] == l_step
    assert result["text"].endswith("ok")


def test_actions_beyond_the_limit_are_told_without_the_agent_loop(monkeypatch):
    """Without the agent loop (no tool get_recipe) the actions beyond
    MAX_STEPS are named in the reply, not dropped without a word."""
    monkeypatch.delitem(assistant_module.D_TOOLS, "get_recipe")
    obj = cryspy.str_to_globaln(RCIF)
    l_step = [("list_parameters", {"pattern": "cell.length_a"[:ind + 1]}) for ind in range(8)]
    assistant = make_assistant([reply(*l_step), reply(answer="ok")])
    result = assistant.ask("loop", obj)
    assert len(result["actions"]) == assistant_module.MAX_STEPS
    assert "Not done (more than" in result["text"]
    for _, arguments in l_step[assistant_module.MAX_STEPS:]:
        assert json.dumps(arguments) in result["text"]


def test_repeated_action_is_done_once():
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(("summarize_object", {}), ("summarize_object", {})),
                                reply(answer="ok")])
    assert len(assistant.ask("twice", obj)["actions"]) == 1


def test_is_answer_tool():
    assert is_answer_tool("get_help")
    assert is_answer_tool("refine")
    assert not is_answer_tool("set_parameter")
    assert not is_answer_tool("unknown")


def test_system_prompt_names_blocks():
    obj = cryspy.str_to_globaln(RCIF)
    prompt = assistant_module.form_system_prompt(obj)
    assert "1 data blocks (path and class; a class name is never a path): data_cell (class DataN)" in prompt
    assert "get_help" in prompt and "refine_parameters" in prompt
    assert "No file is opened" in assistant_module.form_system_prompt(None)


def test_missing_llama_cpp(monkeypatch, tmp_path):
    monkeypatch.setattr(assistant_module, "flag_llama_cpp", False)
    with pytest.raises(ImportError):
        LocalModel(os.path.join(tmp_path, "model.gguf"))


def test_take_settings():
    settings = assistant_module.take_settings({"n_ctx": "8192", "unknown": 1})
    assert settings["n_ctx"] == 8192
    assert "unknown" not in settings
    assert settings["n_gpu_layers"] == assistant_module.DEFAULT_SETTINGS["n_gpu_layers"]
    assert assistant_module.take_settings(None) == assistant_module.DEFAULT_SETTINGS


@pytest.mark.parametrize("memory, index", [
    (None, None), (4, 0), (7.6, 1), (8, 1), (16, 2), (24, 2), (32, 3), (64, 3)])
def test_take_recommended_index(memory, index):
    assert assistant_module.take_recommended_index(memory) == index


def test_total_memory():
    memory = assistant_module.get_total_memory_gb()
    assert memory is None or memory > 0.1


def test_settings_reach_model():
    model = make_model([], {"max_tokens": 100, "temperature": 0.5})
    calls = []
    model.llm.create_chat_completion = lambda messages, **kw: (
        calls.append(kw) or {"choices": [{"message": {"content": "{}"}}]})
    Assistant(model).ask("hi", None)
    assert calls[0]["max_tokens"] == 100
    assert calls[0]["temperature"] == 0.5
    assert calls[0]["response_format"] == {"type": "json_object"}


def test_long_result_fits_context():
    """A message much longer than the context is cut, not sent whole."""
    model = make_model(["The fit is good."], {"max_tokens": 512})
    long_result = "chi_sq = 1.2\n" + "x" * 40000
    assert model.chat([{"role": "system", "content": "s"},
                       {"role": "user", "content": long_result}]) == "The fit is good."
    sent = model.llm.l_messages[-1]
    assert "[...cut...]" in sent[-1]["content"]
    assert sent[-1]["content"].startswith("chi_sq = 1.2")


def test_long_history_is_dropped():
    assistant = make_assistant([reply(answer="ok")])
    assistant.history = [{"role": "user", "content": "y" * 3000},
                         {"role": "assistant", "content": "z" * 3000}] * 5
    assert assistant.ask("hi", None)["text"] == "ok"
    sent = assistant.model.llm.l_messages[-1]
    assert sent[0]["role"] == "system"
    assert sent[-1]["content"] == "hi"


def test_answer_length_larger_than_context():
    model = make_model(["unused"], {"max_tokens": 5000})
    with pytest.raises(ValueError, match="Increase the context"):
        model.chat([{"role": "user", "content": "hi"}])


def test_assistant_is_a_window_of_its_own(qapp):
    from PyQt5 import QtCore, QtWidgets
    from cryspy_editor.widgets.ui_assistant import AssistantController
    main_window = QtWidgets.QMainWindow()
    d_setup = {}
    controller = AssistantController(main_window, d_setup, lambda: True, lambda: None, lambda: None)
    try:
        menu = controller.init_menu(main_window.menuBar())
        assert [action.text() for action in menu.actions() if not action.isSeparator()] == \
            ["Load model (GGUF file or Ollama)...", "Show assistant", "Unload model", "CookBook...", "Documents...",
             "Book of complaints and suggestions..."]
        window = controller.window
        assert window.windowTitle() == "AI Assistant / CrysPy Editor"
        assert window.windowFlags() & QtCore.Qt.Window
        assert window.parent() is main_window
        controller.show_window()
        window.resize(321, 234)
        window.close()
        assert not window.isVisible()
        controller.show_window()
        # the same window comes back with its size
        assert controller.window is window and window.isVisible()
        assert (window.width(), window.height()) == (321, 234)
        controller.save_window_state()
        assert d_setup["assistant_window_visible"] is True
    finally:
        controller.window.close()
        main_window.close()


def test_model_is_freed_before_exit(qapp):
    """A model left to the interpreter shutdown makes the Metal backend of
    llama.cpp abort; unload and shutdown free it at once."""
    from PyQt5 import QtWidgets

    from cryspy_editor.widgets.ui_assistant import AssistantController, LoadWorker
    main_window = QtWidgets.QMainWindow()
    controller = AssistantController(main_window, {}, lambda: True, lambda: None, lambda: None)
    try:
        window = controller.window
        assistant = make_assistant([])
        llm = assistant.model.llm
        window.on_model_loaded(assistant)
        window.unload_model()
        assert llm.flag_closed and assistant.model.llm is None
        assert window.assistant is None

        assistant = make_assistant([])
        llm = assistant.model.llm
        window.on_model_loaded(assistant)
        controller.shutdown()
        assert llm.flag_closed and window.assistant is None

        # a load that finished, but whose result never reached the window
        worker = LoadWorker("fake.gguf")
        worker.assistant = make_assistant([])
        llm = worker.assistant.model.llm
        window._start_thread(worker, lambda result: None, lambda msg: None)
        controller.shutdown()
        assert llm.flag_closed and not window.is_busy()
        # the signals of the finished thread are not delivered afterwards
        qapp.processEvents()
        controller.shutdown()  # twice: on close and on aboutToQuit
    finally:
        controller.window.close()
        main_window.close()


@pytest.mark.parametrize("answer", ["The cell parameters are refined.", "Done.", "Готово, параметры уточнены.",
                                    "Refinement completed for all parameters."])
def test_answer_without_action_never_reports_a_change(answer):
    """Small models answer "refined" with no action: the user is told that
    nothing is done (as in PyColl5)."""
    result = make_assistant([reply(answer=answer)]).ask("refine the cell", None)
    assert result["text"] == assistant_module.NOTHING_DONE


def test_answer_from_the_results_not_from_the_chat():
    assistant = make_assistant([reply(("summarize_object", {}), answer="It is refined."), reply(answer="")])
    result = assistant.ask("what is loaded?", cryspy.str_to_globaln(RCIF))
    assert "only from these results" in assistant.model.llm.l_messages[1][-1]["content"]
    assert "refined" not in result["text"]
    assert "never write that something is done" in assistant_module.form_system_prompt()


def test_failed_action_is_never_reported_as_done():
    """The TbTe3 session: 'refine scale factor' matched nothing, the model
    wrote 'Scale factor marked for refinement.'"""
    assistant = make_assistant(
        [reply(("refine_parameters", {"pattern": "scale_factor"}),
               answer="Scale factor marked for refinement.")] * 3)
    result = assistant.ask("Refine scale factor", cryspy.str_to_globaln(RCIF))
    assert "Error: no parameters match" in result["text"]
    assert "marked for refinement." not in result["text"]


def test_new_tools_of_cryspy():
    assistant = make_assistant(
        [reply(("calculate_structure_factor", {"hkl": "1 1 1"})),
         reply(answer="F_N = 1.38")])
    obj = cryspy.str_to_globaln("""global_
data_al
_cell_length_a 4.05
_cell_length_b 4.05
_cell_length_c 4.05
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_name_H-M_alt "F m -3 m"
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_adp_type
_atom_site_B_iso_or_equiv
Al Al 0 0 0 Biso 0.0
""")
    result = assistant.ask("Calculate nuclear structure factor for (1 1 1)", obj)
    name, _, text = result["actions"][0]
    assert name == "calculate_structure_factor"
    assert "|F_N| = 1.379" in text  # 4 b(Al)
    assert "add_crystal_from_cod" in assistant_module.form_system_prompt()


def test_window_text_as_in_pycoll5(qapp):
    """The window of PyColl5 and of CrysPy Editor look the same: examples
    in the empty chat, one-line placeholder, "You" for the user."""
    from cryspy_editor.widgets import ui_assistant
    window = ui_assistant.AssistantWindow()
    try:
        assert window.input_line.placeholderText() == "Ask the question or request an action"
        assert window.history_view.placeholderText().startswith("Examples of requests:")
        window.assistant = make_assistant([])
        window._start_thread = lambda worker, on_finished, on_error: None  # no model run
        window.input_line.setText("What is Bragg law?")
        window.on_send()
        assert window.history_view.toPlainText().startswith("You:")
    finally:
        window.close()


def test_no_answer_that_it_is_done_after_an_error():
    """A part of the request failed: the answer written from the results
    that everything is done is not shown (the results say what is done)."""
    bad = ("set_parameter", {"name": "no_such_parameter", "value": 1})
    assistant = make_assistant([reply(bad, ("summarize_object", {})), reply(bad), reply(bad),
                                reply(answer="The parameter is set and the structure is refined.")])
    result = assistant.ask("set no_such_parameter to 1 and say what is loaded", cryspy.str_to_globaln(RCIF))
    assert any(text.startswith("Error") for _, _, text in result["actions"]), result["text"]
    assert "refined" not in result["text"]


def test_prompt_tells_how_to_call_methods_of_objects():
    from cryspy_editor.widgets.assistant import form_system_prompt
    prompt = form_system_prompt(None)
    assert '"list_methods" {"pattern"' in prompt and '"action": "call_method"' in prompt


def test_prompt_sends_one_by_one_requests_to_the_tool_of_cryspy():
    """'Refine X one by one, keep it if chi_sq is reduced' is one action of
    CrysPy (refine_one_by_one) when CrysPy has it, else the agent loop."""
    from cryspy_editor.widgets import assistant as module
    prompt = module.form_system_prompt(None)
    if module.ONE_BY_ONE in module.D_TOOLS:
        assert f'"action": "{module.ONE_BY_ONE}"' in prompt
        assert "'*' for all parameters" in prompt
        from cryspy_editor.widgets.assistant_tools import ACTION_CLASSES, is_answer_tool
        assert is_answer_tool(module.ONE_BY_ONE)
    else:
        assert module.form_one_by_one_rule() == ""


def test_answer_announcing_the_next_step_goes_on_step_by_step():
    """'I will check the attributes and add...' after the first action is not
    the end: the agent loop goes on from its result."""
    assistant = make_assistant([
        reply(("summarize_object", {}), answer="I will check the attributes of the cell and then set it."),
        json.dumps({"thought": "see the cell", "action": "describe_category", "arguments": {"name": "cell"}}),
        json.dumps({"thought": "done", "action": "final", "answer": "The cell has length_a, length_b, ..."})])
    l_step = []
    result = assistant.ask("show what the cell needs", cryspy.str_to_globaln(RCIF), on_step=l_step.append)
    assert [action for action, _, _ in result["actions"]] == ["summarize_object", "describe_category"]
    assert result["text"] == "The cell has length_a, length_b, ..."
    # the model goes on from the result of the first action, which is not done again
    messages = assistant.model.llm.l_messages[1]
    assert messages[-1]["content"].startswith("Result of summarize_object")  # [r1] when it is long
    assert l_step[0].startswith("Step 1") and "summarize_object" in l_step[0]


@pytest.mark.parametrize("answer, flag_more", [
    ("I will check the attributes required for adding multipoles.", True),
    ("Let me look at the atoms first.", True),
    ("Сейчас проверю атомы и добавлю мультиполи.", True),
    ("I will not change the file.", False),
    ("The cell is cubic, a = 5 Å.", False),
])
def test_announces_more(answer, flag_more):
    assert assistant_module.announces_more(answer) is flag_more


RCIF_CRYSTAL = """
global_

data_mn
_space_group_name_H-M_alt 'P n m a'
_cell_length_a 5.5
_cell_length_b 7.6
_cell_length_c 5.4
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
Mn Mn 0 0 0.5
"""


def test_methods_fitting_the_request_go_with_it():
    """A model answered "cannot convert to superspace" without looking the
    methods up: the methods of the file that fit the request are given
    with it (CrysPy form_matching_methods_text)."""
    obj = cryspy.str_to_globaln(RCIF_CRYSTAL)
    assistant = make_assistant([reply(("call_method", {"method": "convert_to_superspace"}),
                                      answer="Converted."), "The crystal is converted."])
    result = assistant.ask("Convert the structure to superspace", obj)
    first = assistant.model.llm.l_messages[0][-1]["content"]
    assert first.startswith("Convert the structure to superspace")
    assert "convert_to_superspace" in first
    assert obj.crystal_mn.is_attribute("space_group_symop_magn_ssg_operation")
    assert result["flag_object_changed"]
    # the history keeps the words of the user only
    assert all("call_method {" not in message["content"]
               for message in assistant.history if message["role"] == "user")


def test_system_prompt_leaves_room_for_the_history_in_4096_tokens():
    """The default context of small models: the system prompt (actions and
    recipes of CrysPy, rules, examples) with the answer (512 tokens) must
    leave room for the request and the history, else fit_messages cuts it."""
    from cryspy_editor.widgets.assistant import form_system_prompt
    n_token = (len(form_system_prompt(cryspy.str_to_globaln(RCIF))) + 3) // 4
    assert n_token < 4096 - 512 - 300, n_token


def test_short_descriptions_of_actions():
    from cryspy_editor.widgets.assistant_tools import shorten_description
    assert shorten_description("Set a value, e.g. 'a' to 5. More words.") == "Set a value, e.g. 'a' to 5"
    assert shorten_description("Refine; then more.") == "Refine"
    text = shorten_description("word " * 50)
    assert len(text) <= 115 and text.endswith(" ...")


def test_special_actions_are_described_with_the_request():
    """The prompt describes the general actions; the special ones (e.g.
    estimate_absorption) are named, and described with a request they fit,
    so the prompt does not grow with every new tool of CrysPy."""
    from cryspy_editor.widgets.assistant_tools import add_request_methods, form_tools_text
    text = form_tools_text()
    assert "- refine(" in text and "special actions" in text
    assert "estimate_absorption" in text and "- estimate_absorption(" not in text
    question = add_request_methods("Is an absorption correction needed?", None)
    assert question.startswith("Is an absorption correction needed?")
    assert "- estimate_absorption(" in question
    assert add_request_methods("refine the cell", None) == "refine the cell"


def test_request_goes_on_when_the_method_hints_fail(monkeypatch):
    """cryspy 0.21.0 failed to find the categories of a data block of no
    known type (AttributeError): the hints only help the model, so the
    request is asked without them."""
    from cryspy_editor.widgets import assistant_tools

    def fail(*args, **kwargs):
        raise AttributeError("type object 'DataN' has no attribute 'CLASSES'")

    monkeypatch.setattr(assistant_tools, "form_matching_methods_text", fail)
    assistant = make_assistant([reply(answer="One data block.")])
    obj = cryspy.str_to_globaln(RCIF)
    assert assistant.ask("what is loaded?", obj)["text"] == "One data block."


def test_unknown_command_is_asked_as_words():
    """R&R typed '@find_propagation_vectors' (a procedure, not an action) and
    other names; they gave no action. With a model the name is asked as a
    request in words, so the model finds the procedure or the method."""
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(answer="The propagation vectors are found by run_procedure.")])
    result = assistant.ask("@find_propagation_vectors", obj)
    assert result["text"].startswith("'@find_propagation_vectors' is neither a recipe nor an action")
    assert result["text"].endswith("The propagation vectors are found by run_procedure.")
    assert "find propagation vectors" in assistant.model.llm.l_messages[0][-1]["content"]
    assert Assistant(None).ask("@find_propagation_vectors", obj)["text"].startswith("Error: ")


def test_command_with_a_question_is_asked_as_words():
    """'@summarize_object | What magnetic data exists?' gave only an error:
    the words are no arguments, so the request goes to the model with the
    action named."""
    obj = cryspy.str_to_globaln(RCIF)
    assistant = make_assistant([reply(answer="The file has no magnetic data.")])
    result = assistant.ask("@summarize_object | What magnetic data exists?", obj)
    assert result["text"].startswith("The words after '@summarize_object' are not its arguments")
    assert result["text"].endswith("The file has no magnetic data.")
    assert "summarize object What magnetic data exists?" in assistant.model.llm.l_messages[0][-1]["content"]
