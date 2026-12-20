"""Agent loop of the AI assistant, without Qt.

For a task of several dependent steps (a recipe of CrysPy such as the
step-by-step refinement) the model works one action at a time: it writes
a short thought and one action in JSON, the program runs the action and
gives the result back (the observation: text, chi_sq/n and R_F2 before and
after, warnings, errors), and the model decides the next action, until it gives
the final answer or the limits are reached.

The algorithms (recipes), the numbers and the checks of the results are
in CrysPy (tools list_recipes, get_recipe, refine, undo_refinement); this
module only runs the loop. The same module is planned for PyColl5: keep
it free of CrysPy Editor specifics (the tools come through run_tool).
"""
import json
from typing import Callable, List, Optional

from cryspy.assistant import give_result, keep_result, shorten_observation

MAX_AGENT_STEPS = 12  # actions for one request by default (setting "max_steps")
MAX_SAME_CALLS = 2  # the same action with the same arguments while the object is not changed by another one
MAX_ERRORS_IN_ROW = 3  # failed actions one after another
N_MAX_OBSERVATION = 1500  # characters of the result of the last actions
N_MAX_OLD_OBSERVATION = 300  # characters of the results of older actions
N_RECENT_OBSERVATIONS = 2  # the last observations given in full
N_MAX_GUIDE = 5000  # characters of a recipe or of the guide of recipes, kept to the end
# actions whose result is a plan the model follows to the end: a recipe (also
# one used inside a recipe) or the guide for writing recipes (tools of CrysPy)
GUIDE_ACTIONS = ("get_recipe", "use_recipe", "get_recipe_guide")
N_MAX_STEP_RESULT = 6  # lines of the result of an action shown to the user
FINAL = "final"
READ_RESULT = "read_result"  # the tool of CrysPy that reads a long result in parts
ASK_ACTION = "ask_user"  # the questions of the model to the user (a tool of CrysPy)

AGENT_RULES = """Work step by step: respond with ONE JSON object for ONE action:
{"thought": "<one short sentence: what the last result shows and why this action>",
 "action": "<name of the action>", "arguments": {...}}
When the task is done, or cannot be done, respond:
{"thought": "...", "action": "final", "answer": "<answer for the user>"}
After each action you get its result. Read it before the next action: when it
is an Error, correct the arguments or choose another way; never repeat a failed
call unchanged. When the user describes the steps, follow exactly them. When a
recipe was taken with get_recipe, follow its steps. Judge each step by the
change of chi_sq/n (R_F2 for single crystals) and the warnings in the results;
undo_refinement returns to the state before a refinement that made it worse. A long result
ends with "[... more lines not shown: read_result ...]": when you need those lines, read them
with read_result (from a line or by words) instead of guessing them. Report only what the
results show, with numbers; never claim a step that was not done."""
# given to the loop when the person keeps the book of complaints (assistant_complaints)
COMPLAINT_RULE = """Add to the final answer "complaint": "<text>" only when the library made the task hard (an
action or a method you could not find or had to try several times, arguments you did not understand):
it goes to its developers."""
ASK_RULE = """When the request is not clear or only the user knows something (which
parameters, a condition, a choice), ask with the action "ask_user" (all the
questions of the moment at once) and go on from the answers. For a choice give
the possible answers in "options": the user clicks one or types another."""


def form_step_schema(l_action: List[str]) -> dict:
    """JSON schema of a reply of the model (grammar of llama.cpp): the
    action is one of the known names, so no other can be written."""
    return {
        "type": "object",
        "properties": {
            "thought": {"type": "string"},
            "action": {"type": "string", "enum": list(l_action) + [FINAL]},
            "arguments": {"type": "object"},
            "answer": {"type": "string"},
            "complaint": {"type": "string"},
        },
        "required": ["thought", "action"],
    }


def form_call_key(action: str, arguments: dict) -> tuple:
    return action, json.dumps(arguments, sort_keys=True, default=str)


def forget_calls_before_change(l_call: list, key: tuple):
    """The action of key changed the object: the calls before it may be done
    again (a recipe refines after every change of the marked parameters,
    reads the parameters after a refinement); only the repeats of this
    action itself are still counted, so a loop of it is stopped."""
    l_call[:] = [key_call for key_call in l_call if key_call == key]


def take_step_reply(raw: str, take_json_object: Callable) -> dict:
    """{"thought", "action", "arguments", "answer"} of a reply of the model;
    a reply without an action is the final answer."""
    reply = take_json_object(raw)
    if reply is None:
        return {"thought": "", "action": FINAL, "arguments": {}, "answer": raw.strip()}
    action = str(reply.get("action") or FINAL).strip()
    arguments = reply.get("arguments", {})
    answer = reply.get("answer", reply.get("final", ""))
    out = {"thought": str(reply.get("thought", "") or ""),
           "action": FINAL if action.lower() in ("", "none", FINAL) else action,
           "arguments": arguments if isinstance(arguments, dict) else {},
           "answer": "" if answer is None else str(answer)}
    complaint = " ".join(str(reply.get("complaint") or "").split())
    if complaint:  # what made the task hard, for the developers of the library
        out["complaint"] = complaint
    return out


def cut_text(text: str, n_max: int) -> str:
    return text if len(text) <= n_max else text[:n_max] + "\n[...cut...]"


def shorten_old_observations(messages: list, n_prefix: int, l_keep: tuple = ()):
    """Keep the last observations in full and the start of older ones:
    the context of a small model is short. The messages of l_keep (the
    recipes) are kept in full."""
    l_index = [ind for ind in range(n_prefix, len(messages))
               if messages[ind]["role"] == "user" and ind not in l_keep]
    for ind in l_index[:-N_RECENT_OBSERVATIONS]:
        messages[ind] = dict(messages[ind], content=shorten_observation(messages[ind]["content"],
                                                                        N_MAX_OLD_OBSERVATION))


class Agent:
    """The loop plan -> action -> observation -> decision.

    model: an object with chat(messages, flag_json, schema) -> str;
    run_tool(name, obj, arguments) -> (result, flag_object_changed): the
    result is text (an error starts with "Error") or a Dialog (questions to
    the user: the loop waits, the assistant asks them, and resume goes on
    with the result of the action done with the answers, so the model may
    ask in the middle of its work, e.g. with the action ask_user);
    l_action: names of the actions the model may call;
    take_json_object(text) -> dict or None;
    max_steps: the most actions for one request."""

    def __init__(self, model, run_tool: Callable, l_action: List[str], take_json_object: Callable,
                 max_steps: int = MAX_AGENT_STEPS, flag_complaint: bool = False):
        self.model = model
        self.flag_complaint = flag_complaint  # the model may complain about the library in its final answer
        self.max_steps = max(1, int(max_steps))
        self.run_tool = run_tool
        self.l_action = list(l_action)
        self.take_json_object = take_json_object

    def run(self, system_prompt: str, history: list, question: str, cryspy_object=None,
            on_action: Optional[Callable] = None, should_stop: Optional[Callable] = None,
            l_first: Optional[list] = None, on_step: Optional[Callable] = None,
            l_done: Optional[list] = None) -> dict:
        """Run the loop for the request.

        l_first: actions [(name, arguments)] already chosen by the model
        (e.g. get_recipe), done before the first call of the loop.
        l_done: actions [(name, arguments, result)] done already for the
        request; the model gets their results and goes on from them.
        on_step(text): called with the text of each step for the user when
        the step starts (its number, thought and action) and when its result
        comes, so that the user sees the course of the work and can stop it.

        Returns {"steps": [(thought, action, arguments, result)], "answer",
        "flag_object_changed", "dialog": a Dialog when an action asks the
        user (the loop waits: resume goes on after the answers), "stopped":
        the reason the loop ended without an answer}."""
        s_rules = f"{AGENT_RULES}\n{ASK_RULE}" if ASK_ACTION in self.l_action else AGENT_RULES
        if self.flag_complaint:
            s_rules = f"{s_rules}\n{COMPLAINT_RULE}"
        messages = [{"role": "system", "content": f"{system_prompt}\n\n{s_rules}"}]
        messages.extend(history)
        messages.append({"role": "user", "content": question})
        self.state = {
            "messages": messages, "n_prefix": len(messages), "l_keep": [], "l_step": [], "l_call": [],
            "flag_object_changed": False, "n_error": 0, "cryspy_object": cryspy_object,
            "l_todo": [{"thought": "", "action": name, "arguments": arguments, "answer": ""}
                       for name, arguments in (l_first or [])]}
        for action, arguments, result in (l_done or []):
            messages.append({"role": "assistant", "content": json.dumps(
                {"thought": "", "action": action, "arguments": arguments})})
            self.state["l_call"].append(form_call_key(action, arguments))
            if on_step is not None:
                on_step(form_step_start_text(len(self.state["l_step"]) + 1, "", action))
            self._observe("", action, arguments, result, on_step)
        return self._loop(on_action, should_stop, on_step)

    def is_waiting(self) -> bool:
        """True when an action asked the user and the loop waits for resume."""
        return getattr(self, "state", None) is not None and self.state.get("waiting", False)

    def resume(self, result: str, flag_changed: bool = False, on_action: Optional[Callable] = None,
               should_stop: Optional[Callable] = None, on_step: Optional[Callable] = None) -> dict:
        """Go on after the user answered the questions of an action: result
        is the text of the action done with the answers (an Error when the
        user stopped it). The model gets it as the observation of the action
        and decides the next one, as in run (the same return)."""
        state = self.state
        state["waiting"] = False
        thought, action, arguments, _ = state["l_step"].pop()
        flag_changed = flag_changed and not result.startswith("Error")
        state["flag_object_changed"] = state["flag_object_changed"] or flag_changed
        if flag_changed:
            forget_calls_before_change(state["l_call"], form_call_key(action, arguments))
        self._observe(thought, action, arguments, result, on_step)
        if state["n_error"] >= MAX_ERRORS_IN_ROW:
            return self._out("", f"{MAX_ERRORS_IN_ROW} actions failed one after another.", None)
        return self._loop(on_action, should_stop, on_step)

    def _observe(self, thought: str, action: str, arguments: dict, result: str,
                 on_step: Optional[Callable] = None):
        """The result of an action: to the user, to the steps and to the model.

        The result of a GUIDE_ACTIONS action (a recipe, also one used
        inside the recipe, or the guide of recipes) is followed to the end,
        so it is given in full and never shortened. Another long result
        is kept whole (keep_result of CrysPy) and given up to a line with
        the notice of the lines left, read with the tool read_result."""
        state = self.state
        if on_step is not None:
            on_step(form_step_result_text(action, result))
        state["l_step"].append((thought, action, arguments, result))
        state["n_error"] = state["n_error"] + 1 if result.startswith("Error") else 0
        flag_guide = action in GUIDE_ACTIONS and not str(result).startswith("Error")
        result_id = ""
        if flag_guide:
            s_result = cut_text(result, N_MAX_GUIDE)
        else:
            # a result that will be shortened (now or as an older one) is kept
            # whole and read again with read_result
            if len(result) > N_MAX_OLD_OBSERVATION and action != READ_RESULT:
                result_id = keep_result(action, result)
            s_result = give_result(action, result, N_MAX_OBSERVATION, result_id=result_id)
        s_id = f" [{result_id}]" if result_id else ""
        state["messages"].append({"role": "user", "content": (
            f"Result of {action}{s_id}:\n{s_result}\n\n"
            "Next action, or the final answer (JSON).")})
        if flag_guide:
            state["l_keep"].append(len(state["messages"]) - 1)

    def _out(self, answer: str, stopped: str, dialog, complaint: str = "") -> dict:
        state = self.state
        return {"steps": list(state["l_step"]), "answer": answer, "complaint": complaint,
                "flag_object_changed": state["flag_object_changed"], "dialog": dialog, "stopped": stopped}

    def _loop(self, on_action: Optional[Callable] = None, should_stop: Optional[Callable] = None,
              on_step: Optional[Callable] = None) -> dict:
        state = self.state
        messages, l_step, l_call, l_todo = state["messages"], state["l_step"], state["l_call"], state["l_todo"]
        schema = form_step_schema(self.l_action)
        while True:
            if should_stop is not None and should_stop():
                return self._out("", f"Stopped by the user after {len(l_step)} actions.", None)
            if l_todo:
                step = l_todo.pop(0)
                messages.append({"role": "assistant", "content": json.dumps(
                    {"thought": step["thought"], "action": step["action"], "arguments": step["arguments"]})})
            else:
                if len(l_step) >= self.max_steps:
                    return self._out("", (f"The limit of {self.max_steps} actions is reached (Maximal number "
                                          "of steps of the agent in the model settings)."), None)
                shorten_old_observations(messages, state["n_prefix"], tuple(state["l_keep"]))
                raw = self.model.chat(messages, flag_json=True, schema=schema)
                messages.append({"role": "assistant", "content": raw})
                step = take_step_reply(raw, self.take_json_object)
            if step["action"] == FINAL:
                return self._out(step["answer"], "", None, step.get("complaint", ""))
            action, arguments = step["action"], step["arguments"]
            if on_step is not None:
                on_step(form_step_start_text(len(l_step) + 1, step["thought"], action))
            key = form_call_key(action, arguments)
            if action not in self.l_action:  # a model without the JSON schema of the step
                result = (f"Error: the action '{action}' cannot be used here; choose one of: "
                          f"{', '.join(self.l_action)}, or give the final answer.")
            elif l_call.count(key) >= MAX_SAME_CALLS:
                result = ("Error: this action with these arguments was already done "
                          f"{MAX_SAME_CALLS} times and nothing changed the object since; choose another "
                          "action or give the final answer.")
            else:
                l_call.append(key)
                if on_action is not None:
                    on_action(action)
                result, flag_changed = self.run_tool(action, state["cryspy_object"], arguments)
                if not isinstance(result, str):  # a Dialog: the user answers, then resume
                    # its questions are the reply to the user, not a step result
                    l_step.append((step["thought"], action, arguments, result.start()))
                    state["waiting"] = True
                    return self._out("", "", result)
                flag_changed = flag_changed and not result.startswith("Error")
                state["flag_object_changed"] = state["flag_object_changed"] or flag_changed
                if flag_changed:
                    forget_calls_before_change(l_call, key)
            self._observe(step["thought"], action, arguments, result, on_step)
            if state["n_error"] >= MAX_ERRORS_IN_ROW:
                return self._out("", f"{MAX_ERRORS_IN_ROW} actions failed one after another.", None)


def form_step_start_text(number: int, thought: str, action: str) -> str:
    s_thought = f" {thought}" if thought else ""
    return f"Step {number}:{s_thought}\n[{action}] ..."


def form_step_result_text(action: str, result) -> str:
    """The start of the result of an action for the user."""
    l_line = str(result).split("\n")
    s_result = "\n".join(l_line[:N_MAX_STEP_RESULT])
    if len(l_line) > N_MAX_STEP_RESULT:
        s_result += "\n..."
    return f"[{action}] {s_result}"


def form_steps_text(l_step: list) -> str:
    """The course of the work for the user: the thought and the start of
    the result of each action."""
    ls_out = []
    for number, (thought, action, _, result) in enumerate(l_step, start=1):
        s_thought = f" {thought}" if thought else ""
        ls_out.append(f"Step {number}:{s_thought}\n{form_step_result_text(action, result)}")
    return "\n\n".join(ls_out)
