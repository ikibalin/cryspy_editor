"""Local LLM assistant for CrysPy Editor, without Qt.

The model is any chat model in GGUF format loaded by llama-cpp-python
(optional dependency: pip install cryspy_editor[ai]), or a model of Ollama
or of another server (assistant_models.ServerModel). Nothing is sent to
the internet: the model file is chosen by the user and runs locally.

The structure is the one of the assistant of PyColl5 (assistant.py,
assistant_tools.py, ui_assistant.py): LocalModel talks to the model,
Assistant asks it for actions in JSON and runs them; only the tools differ
(here the tools of CrysPy).
"""
import json
import os
import re
from typing import Callable, Dict, List, Optional

from cryspy.assistant import give_result

from cryspy_editor.widgets.assistant_agent import (
    ASK_ACTION,
    MAX_AGENT_STEPS,
    Agent,
    form_step_result_text,
    form_steps_text,
)
from cryspy_editor.widgets.assistant_commands import (
    GREETING_TEXT,
    RUN_PLAN,
    SAVE_PLAN,
    form_capabilities_text,
    is_capability_question,
    is_greeting,
    parse_command,
    parse_command_arguments,
    take_recipe_names,
)
from cryspy_editor.widgets.assistant_complaints import (
    COMPLAINT_RULE,
    COMPLAINTS_COMMAND,
    SOURCE_ASSISTANT,
    ComplaintsBook,
    form_complaint_note,
    form_context,
    is_collecting_complaints,
    take_complaint,
)
from cryspy_editor.widgets.assistant_dialog import ALL_INFORMATION, Dialog, is_cancel
from cryspy_editor.widgets.assistant_language import translate_to_english
from cryspy_editor.widgets.assistant_tools import (
    D_TOOLS,
    add_request_methods,
    form_approval_dialog,
    form_object_recipes_text,
    form_recipes_text,
    form_tools_text,
    forget_answers,
    is_answer_tool,
    MAX_OPTIONS,
    is_request_tool,
    run_tool,
    take_action_class,
)

try:
    from llama_cpp import Llama
    flag_llama_cpp = True
except ImportError:
    Llama = None
    flag_llama_cpp = False


INSTALL_HINT = (
    "A GGUF model file needs the optional package llama-cpp-python.\n"
    "Install it with:\n    pip install cryspy_editor[ai]\n"
    "or\n    pip install llama-cpp-python\n"
    "pip compiles it, so install a C/C++ compiler first:\n"
    "  Windows: Build Tools for Visual Studio, 'Desktop development with C++'\n"
    "  macOS: xcode-select --install\n"
    "  Linux: gcc, g++ and make (e.g. build-essential)\n"
    "Without a compiler use Ollama (https://ollama.com) instead: choose\n"
    "Ollama in Source of the model settings; llama-cpp-python is not needed."
)

MAX_HISTORY_MESSAGES = 10
TOKENS_PER_MESSAGE = 8
MAX_STEPS = 6  # actions for one request
MAX_RETRIES = 2  # the model corrects the actions with an error in their arguments
N_MAX_RESULT = 3000  # characters of a result of a tool given to the model
N_MAX_HISTORY = 2000  # characters of a reply kept in the chat history
N_MIN_CUT_TOKENS = 64  # messages longer than this are cut before the system message
ANSWER_KEYS = ("answer", "message", "reply", "text")  # the answer in the reply of the model
# actions that start the agent loop (assistant_agent.py): a recipe of CrysPy,
# or a task whose next steps depend on the results
STEP_BY_STEP = "work_step_by_step"
# CrysPy tool that refines parameters one by one and keeps those that improve the fit
ONE_BY_ONE = "refine_one_by_one"
WRITE_RECIPE = "get_recipe_guide"  # a recipe for the CookBook written from the words of the user
AGENT_ACTIONS = ("get_recipe", "use_recipe", STEP_BY_STEP, WRITE_RECIPE, ASK_ACTION)
# Plan mode (button Plan of the window): the model writes the steps as a recipe
# with the reading actions only; the user runs it (@run_plan), changes it in
# words or saves it in the CookBook (@save_plan, assistant_commands)
PLAN_RULE = """Plan mode: change nothing now. Write a plan for the request below as a recipe of
the assistant (the format is at the end). A recipe of the CookBook that does the request or a
part of it is one step of the plan, use_recipe {"name": "<recipe>"}: never copy its steps.
Look at the object with the reading actions when the plan depends on it, check the text with
check_recipe_text and correct it until it is correct; never ask whether to save it. The final
answer is the text of the recipe only, from its line 'Recipe <name>: <title>': the user runs
it or asks to change it."""
PLAN_PREFIX = "plan_"  # the name of a plan that is the name of a recipe gets it
RE_RECIPE_START = re.compile(r"^Recipe\s+[A-Za-z]", re.MULTILINE)
NO_PLAN = "Error: there is no plan: switch on Plan and ask for it."
NO_MODEL = ("No model is loaded (AI assistant -> Load model). Without it type @name to run a recipe "
            "or an action of CrysPy, or ask 'what can you do?'.")
NOTHING_DONE = ("Nothing is done: no action of the assistant was run for this request. Ask in other words, "
                "or do it in the window of CrysPy Editor.")
# the beginning of the result of get_help that found nothing (cryspy.get_help)
NOTHING_IN_HELP = "Nothing is found in CrysPy help"
# a request about the assistant itself (its skills), not about CrysPy
RE_ABOUT_ASSISTANT = re.compile(
    r"\b(you|your|yourself|assistant)\b|\b(ты|тебя|тебе|вы|вас|ассистент\w*)\b|\b(tu|toi|vous|du|dich)\b",
    re.IGNORECASE)
# an answer that reports a change (English, Russian, French, German): without
# an action that made it, it is not shown (claims_done)
RE_DONE = re.compile(
    r"\b(is|are|was|were|has been|have been|has|have|I've|I have|we have)\s+(now\s+|been\s+|successfully\s+)*"
    r"(applied|set|changed|updated|done|refined|reduced|saved|exported|coloured|colored|tagged|selected|"
    r"removed|created|made|corrected|replaced|integrated|opened|started|finished|completed)\b"
    r"|\b(applied|updated|refined|completed|done)\s+(to|for|in|on)\s+(all|the|\d)"
    r"|^\s*(done|applied|completed)\b"
    r"|применен|применён|установлен|изменен|изменён|сделан|выполнен|уточнен|уточнён|сохранен|сохранён"
    r"|выделен|окрашен|удален|удалён|обновлен|обновлён|заменен|заменён|готово"
    r"|\b(appliqu|modifi|effectu|termin|enregistr)é|\b(angewendet|gesetzt|geändert|erledigt)\b",
    re.IGNORECASE)

# an answer that announces the next step of the work ("I will check the
# attributes..."): the request is not finished, the agent loop goes on
RE_MORE = re.compile(
    r"\b(I will|I'll|I am going to|I'm going to|let me|next,? I|now I|I need to|I have to)\s+(?!not\b)\w"
    r"|^\s*(я\s+)?(проверю|посмотрю|добавлю|сделаю|найду|узнаю|определю)\b"
    r"|\bсейчас\s+(я\s+)?(проверю|посмотрю|добавлю|сделаю|найду|узнаю|определю)\b"
    r"|\b(je vais|ich werde)\b",
    re.IGNORECASE)

# n_threads = 0 means all cores but one; n_gpu_layers = -1 means all layers
# on GPU (Metal on Apple Silicon, CUDA if llama-cpp-python is built with it)
DEFAULT_SETTINGS = {
    "n_ctx": 4096,
    "n_threads": 0,
    "n_gpu_layers": -1,
    "max_tokens": 512,
    "temperature": 0.2,
    "max_steps": MAX_AGENT_STEPS,
    "thinking": False,  # a thinking model (qwen3, deepseek-r1) thinks before each answer
    "max_thinking_tokens": 2048,  # then the thinking is stopped and the model decides
    # classes of the actions done without asking the user (assistant_tools.ACTION_CLASSES)
    "auto_approve": ("read", "change"),
}

# (minimal RAM in GB, models, approximate size of the Q4_K_M file); the
# step-by-step work by recipes needs a general instruct model of 7B or more;
# a thinking model (Qwen3: <think> in its template) plans the steps better
L_RECOMMENDED_MODELS = (
    (0, "Qwen2.5-3B-Instruct (single requests only: too weak for recipes)", "2 GB"),
    (8, "Qwen2.5-7B-Instruct, or the thinking Qwen3-8B (better plans, slower)", "4.7-5 GB"),
    (16, "Qwen3-14B (thinking), or Qwen2.5-14B-Instruct", "9 GB"),
    (32, "Qwen3-30B-A3B (thinking; mixture of experts: as fast as an 8B model)", "18 GB"),
)


def take_settings(settings: Optional[dict] = None) -> dict:
    """Default settings updated by known keys of the given ones."""
    d_out = dict(DEFAULT_SETTINGS)
    if isinstance(settings, dict):
        for key in DEFAULT_SETTINGS:
            if key in settings:
                d_out[key] = type(DEFAULT_SETTINGS[key])(settings[key])
    return d_out


def get_total_memory_gb() -> Optional[float]:
    """Physical memory of the computer in GB, None if unknown."""
    try:
        if os.name == "nt":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong),
                            ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return status.ullTotalPhys / 1024**3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (AttributeError, ValueError, OSError):
        return None


def take_recommended_index(memory_gb: Optional[float]) -> Optional[int]:
    """Index in L_RECOMMENDED_MODELS for the given memory."""
    if memory_gb is None:
        return None
    index = 0
    for ind, (min_memory, _, _) in enumerate(L_RECOMMENDED_MODELS):
        # 8 GB machines report a bit less than 8
        if memory_gb >= 0.9 * min_memory:
            index = ind
    return index


def take_json_object(text: str) -> Optional[dict]:
    """Return the first JSON object found in the text, or None."""
    decoder = json.JSONDecoder()
    idx = text.find("{")
    while idx != -1:
        try:
            obj, _ = decoder.raw_decode(text[idx:])
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
        idx = text.find("{", idx + 1)
    return None


def form_system_prompt(cryspy_object=None) -> str:
    """Instructions for the model: the program, the actions with their
    arguments, the loaded object and the answer format."""
    s_recipe = ""
    if "get_recipe" in D_TOOLS:
        s_recipe = f"""

A task of several steps where the next step depends on the results (e.g. a
step-by-step refinement) is done one action at a time.{form_one_by_one_rule()} When the user describes
the steps or the rule of decisions himself, give the single action "{STEP_BY_STEP}" {{}}:
the steps of the user are followed, never a recipe instead of them. When the
user only names the task (e.g. "refine the structure step by step"), give the
single action "get_recipe" with the name of the recipe that fits. Recipes:
{form_recipes_text()}
When no recipe fits such a task, give the single action "{STEP_BY_STEP}" {{}}.{form_write_recipe_rule()}"""
    s_state = "\nNo file is opened now."
    if cryspy_object is not None:
        # the paths of the blocks (the arguments "path" of the actions), never
        # their data names or classes alone: one name for one block
        l_name = [f"{item.get_name()} (class {type(item).__name__})" if hasattr(item, "get_name")
                  else type(item).__name__ for item in getattr(cryspy_object, "items", [])]
        s_state = (f"\nThe opened file has {len(l_name)} data blocks (path and class; a class name is "
                   f"never a path): {', '.join(l_name)}." if l_name else "\nThe opened file is empty.")
        s_object_recipe = form_object_recipes_text(cryspy_object) if s_recipe else ""
        if s_object_recipe:
            s_recipe += f"\nThe experiments of the opened file and their recipes:\n{s_object_recipe}"
    return f"""You are the assistant of CrysPy Editor, a program for crystallographic
analysis of neutron and X-ray diffraction data with the CrysPy library
(crystal structures, magnetic structures, single crystal, powder and TOF
experiments, refinement RhoChi, MEM). The user works with an rcif file.{s_state}

To do what the user asks, choose the actions of CrysPy, done in their order:
{form_tools_text()}

A request of several parts (e.g. refine the cell and then refine) has one
action for each part. A greeting, a question about you (what you can do) or
about scientific things needs no action: the help of CrysPy ("get_help") is
about CrysPy, not about you. When the user asks how to describe something in rcif or what a
category means (thermal vibrations, multipoles, extinction, twins, ...), use
the action "get_help" and answer from its text only. A question about the
opened file (parameters, cell, chi-square, structure) is answered by an
action, never from the chat: the values in the chat may be old or wrong. In
the answers name the menus and windows of CrysPy Editor, never the actions.
Answer in the language of the user. Never invent results: use the actions.
Nothing is changed without an action: when no action and no method of the
file (call_method; those that fit the request are given after it) does what
the user asks, give no action and say that you cannot do it (and where in CrysPy
Editor it is done); never write that something is done, applied or set.{form_methods_rule()}{form_documents_rule()}{s_recipe}

Respond ONLY with a JSON object:
{{"actions": [{{"action": "<{form_action_name_hint()}>", "arguments": {{...}}}}, ...], "answer": "<short text for the user>"}}{form_complaint_rule()}

Examples (request: actions):
- how to describe thermal vibrations?:
  [{{"action": "get_help", "arguments": {{"query": "thermal vibrations"}}}}]
- which parameters are refined?:
  [{{"action": "list_parameters", "arguments": {{"refined_only": true}}}}]
- refine the cell parameters and run the refinement:
  [{{"action": "refine_parameters", "arguments": {{"pattern": "cell.length"}}}},
  {{"action": "refine", "arguments": {{}}}}]
- set a of crystal_pbso4 to 8.48:
  [{{"action": "set_parameter", "arguments": {{"path": "crystal_pbso4.cell.length_a", "value": 8.48}}}}]
- fix all parameters and refine only atomic positions:
  [{{"action": "fix_parameters", "arguments": {{}}}},
  {{"action": "refine_parameters", "arguments": {{"pattern": "atomic positions"}}}}]
- refine the scale factor:
  [{{"action": "refine_parameters", "arguments": {{"pattern": "scale"}}}}]
- calculate the nuclear structure factor of (5 0 3):
  [{{"action": "calculate_structure_factor", "arguments": {{"hkl": "5 0 3"}}}}]
- download Al from COD and add it:
  [{{"action": "add_crystal_from_cod", "arguments": {{"formula": "Al"}}}}]{form_agent_examples()}"""


def form_complaint_rule() -> str:
    """The rule of the complaints, when the person keeps their book."""
    return f"\n{COMPLAINT_RULE}" if is_collecting_complaints() else ""


def form_documents_rule() -> str:
    """Rule of the search in the documents of the user (assistant_documents)."""
    from cryspy_editor.widgets.assistant_documents import form_documents_rule as form_rule
    return form_rule()


def form_methods_rule() -> str:
    """The rule for the methods of the objects (CrysPy tools list_methods,
    call_method): an operation the user names that is not an action."""
    if "call_method" not in D_TOOLS:
        return ""
    return """
The data blocks, loops and items of the file have methods (e.g.
define_background_points of a powder experiment): an operation the user names
that is not an action is looked up with "list_methods" {"pattern": "<a word of
it>"} and done with "call_method" {"method": "<name>", <its arguments>}."""


def form_one_by_one_rule() -> str:
    """The rule for a selection of parameters one by one (CrysPy tool
    refine_one_by_one, newer than 0.17): the tool runs the whole loop."""
    if ONE_BY_ONE not in D_TOOLS:
        return ""
    return f"""
When the user asks to refine parameters one by one (in turn) and keep each one
only if chi_sq gets better (and/or no high correlation appears), otherwise fix
it, give the single action "{ONE_BY_ONE}" with the pattern of the parameters
('*' for all parameters; rejected_value 0 only for magnetic moments, whose
rejected values should be zero); it does the whole loop and reports every decision."""


def form_write_recipe_rule() -> str:
    """The rule of the first reply for a request to write a recipe."""
    if WRITE_RECIPE not in D_TOOLS:
        return ""
    return f"""
When the user asks to write (compose, make) a recipe for the CookBook from an
algorithm described in words, give the single action "{WRITE_RECIPE}" {{}}: the
recipe is written step by step, with questions to the user when needed."""


def form_action_name_hint() -> str:
    """What the "action" of the answer is: the names are listed with the
    actions above, repeating them costs the context of small models."""
    l_extra = [name for name in take_action_names() if name not in D_TOOLS]
    if l_extra:
        return f"name of an action above, or {', '.join(l_extra)}"
    return "name of an action above"


def take_action_names() -> list:
    """Names of the actions of the first reply of the model."""
    l_name = list(D_TOOLS)
    if "get_recipe" in D_TOOLS:
        l_name.append(STEP_BY_STEP)
    return l_name


def form_one_by_one_example() -> str:
    if ONE_BY_ONE in D_TOOLS:
        return (f'[{{"action": "{ONE_BY_ONE}", "arguments": '
                '{"pattern": "atom_site_moment", "rejected_value": 0}}]')
    return f'[{{"action": "{STEP_BY_STEP}", "arguments": {{}}}}]'


def form_agent_examples() -> str:
    if "get_recipe" not in D_TOOLS:
        return ""
    s_out = f"""
- refine the structure step by step:
  [{{"action": "get_recipe", "arguments": {{"name": "refine_structure"}}}}]
- go through the parameters one by one, refine each and keep it only if chi_sq gets better:
  {form_one_by_one_example()}"""
    if "suggest_recipes" in D_TOOLS:
        s_out += """
- analyse all the data of the file by the recipes:
  [{"action": "get_recipe", "arguments": {"name": "choose_recipes"}}]"""
    if "call_method" in D_TOOLS:
        s_out += """
- define the background points of the powder experiments:
  [{"action": "call_method", "arguments": {"method": "define_background_points"}}]"""
    if WRITE_RECIPE in D_TOOLS:
        s_out += f"""
- write a recipe: fix all, refine the scale, then the positions, undo when R_F2 is worse:
  [{{"action": "{WRITE_RECIPE}", "arguments": {{}}}}]"""
    return s_out


def fit_messages(messages: list, max_tokens: int, n_ctx: int, count_tokens: Callable) -> list:
    """Shorten the messages so that the prompt and the answer fit the
    context of n_ctx tokens: first the oldest history is dropped (the
    system message and the last message stay), then the longest message is
    cut from its end; the system message (the actions and the rules of the
    answer) only when the others are short, and in its middle, so that the
    rules at its end stay."""
    budget = n_ctx - max_tokens - TOKENS_PER_MESSAGE * len(messages) - 16  # the chat template adds a few
    if budget <= 0:
        raise ValueError(
            f"The maximal answer length ({max_tokens} tokens) leaves no room for the question in the context "
            f"of {n_ctx} tokens. Increase the context or decrease the answer length in "
            "AI assistant -> Load model.")
    messages = [dict(message) for message in messages]
    l_tokens = [count_tokens(message["content"]) for message in messages]
    while sum(l_tokens) > budget and len(messages) > 2:
        del messages[1], l_tokens[1]
    while sum(l_tokens) > budget:
        l_index = [i for i in range(1, len(messages)) if l_tokens[i] > N_MIN_CUT_TOKENS] or range(len(messages))
        ind = max(l_index, key=lambda i: l_tokens[i])
        excess = sum(l_tokens) - budget
        content = messages[ind]["content"]
        n_keep = max(0, int(len(content) * (1 - (excess + 8) / l_tokens[ind])) - 1)
        if n_keep == 0 or n_keep >= len(content):
            n_keep = len(content) // 2
        if ind == 0:  # the rules of the answer are at the end of the system message: the middle is cut
            n_tail = min(len(content) // 4, n_keep // 2)
            messages[0]["content"] = content[:n_keep - n_tail] + "\n[...cut...]\n" + content[len(content) - n_tail:]
        else:
            messages[ind]["content"] = content[:n_keep] + "\n[...cut...]"
        l_tokens[ind] = count_tokens(messages[ind]["content"])
        if len(content) < 16:
            break
    return messages


def rename_plan_as_new(text: str) -> str:
    """The plan (a recipe) under a name no recipe has: a plan named as a
    recipe of the CookBook would replace it when saved, and would use
    itself when one of its steps is use_recipe of that recipe."""
    from cryspy.assistant import parse_recipe
    try:
        name = parse_recipe(text).name
    except ValueError:  # check_recipe_text tells what is wrong
        return text
    l_name = take_recipe_names()
    if name not in l_name:
        return text
    name_new, number = f"{PLAN_PREFIX}{name}", 1
    while name_new in l_name:
        number += 1
        name_new = f"{PLAN_PREFIX}{name}_{number}"
    return re.sub(rf"^(Recipe\s+){re.escape(name)}(\s*:)", rf"\g<1>{name_new}\g<2>", text, count=1,
                  flags=re.MULTILINE)


def take_plan_actions(text: str) -> set:
    """Names of the actions of the plan (a recipe), also of the recipes it
    uses (use_recipe), MAX_RECIPE_DEPTH deep."""
    from cryspy.assistant import MAX_RECIPE_DEPTH, parse_recipe, take_recipe
    set_action, l_recipe = set(), [parse_recipe(text)]
    for _ in range(MAX_RECIPE_DEPTH + 1):
        l_used = []
        for recipe in l_recipe:
            for step in recipe.steps:
                for name, arguments in step.actions:
                    set_action.add(name)
                    if name == "use_recipe":
                        l_used.append(take_recipe(str(arguments.get("name", ""))))
        l_recipe = [recipe for recipe in l_used if recipe is not None]
        if not l_recipe:
            break
    return set_action


def take_step(step: dict) -> Optional[tuple]:
    """(action, arguments) of a step of the reply of the model; None for no
    action. Without "arguments", the other keys of the step are the
    arguments (models write {"action": "set_parameter", "path": ...}).
    "tool" is the key of the first version of the prompt. An unknown action
    is kept: CrysPy answers it with the list of known tools."""
    action = str(step.get("action", step.get("tool", "none")) or "none").strip()
    if action.lower() in ("none", ""):
        return None
    if "arguments" in step:
        arguments = step["arguments"]
    else:
        arguments = {key: value for key, value in step.items()
                     if key not in ("action", "tool", "complaint") + ANSWER_KEYS}
    return action, arguments if isinstance(arguments, dict) else {}


def take_decision(raw: str) -> dict:
    """{"actions": [(action, arguments), ...], "answer"} of the reply of the
    model: {"actions": [{"action", "arguments"}, ...], "answer"} or a single
    {"action", "arguments", "answer"}; a reply that is not JSON is the
    answer."""
    decision = take_json_object(raw)
    if decision is None:
        return {"actions": [], "answer": raw.strip()}
    l_step = decision.get("actions")
    if not isinstance(l_step, list):
        l_step = [decision]
    l_action = [step for step in (take_step(step) for step in l_step if isinstance(step, dict)) if step]
    answer = next((decision[key] for key in ANSWER_KEYS if key in decision), "")
    out = {"actions": l_action, "answer": "" if answer is None else str(answer)}
    complaint = take_complaint(decision)
    if complaint:  # what made the request hard (assistant_complaints)
        out["complaint"] = complaint
    return out


def claims_done(answer: str) -> bool:
    """The answer reports a change (applied, set, done...): shown only when
    an action made it (small models write "parameters refined" with no
    action)."""
    return bool(RE_DONE.search(answer or ""))


def announces_more(answer: str) -> bool:
    """The answer says what the assistant will do next instead of the
    result ("I will check the attributes and add..."): small models answer
    so after the first actions of a request that needs several."""
    return bool(RE_MORE.search(answer or ""))


# an item of a list in an answer: "1. ...", "2) ...", "a) ...", "- ...", "* ...", "• ..."
RE_LIST_ITEM = re.compile(r"^\s*(?:\d{1,2}[.)]|[a-eA-E][.)]|[-*\u2022])\s+(.+?)\s*$")
N_MAX_OPTION = 100  # characters of an item taken as a possible answer (longer: a result, not a choice)


def take_answer_options(answer: str) -> List[str]:
    """Possible answers of a question at the end of an answer of the model
    written as text ("Which next?\n1. scale\n2. positions"), shown as
    buttons; the user may type another answer. The last list of the answer
    is taken when the line before it is a question, or when one of at most
    two lines after it is (a longer text after a list is not about it);
    [] for anything else."""
    l_line = [line for line in (answer or "").strip().split("\n") if line.strip() != ""]
    l_index = [index for index, line in enumerate(l_line) if RE_LIST_ITEM.match(line)]
    if len(l_index) == 0:
        return []
    i_end = l_index[-1]
    i_start = i_end
    while i_start - 1 in l_index:
        i_start -= 1
    l_tail = l_line[i_end + 1:]
    s_intro = l_line[i_start - 1] if i_start > 0 else ""
    flag_question = s_intro.rstrip().endswith("?") or (len(l_tail) <= 2 and any("?" in line for line in l_tail))
    l_option = [RE_LIST_ITEM.match(line).group(1).replace("**", "").replace("`", "").strip().rstrip(".;,")
                for line in l_line[i_start:i_end + 1]]
    if not flag_question or not 2 <= len(l_option) <= MAX_OPTIONS or \
            any(option == "" or len(option) > N_MAX_OPTION for option in l_option):
        return []
    return l_option


class LocalModel:
    """A local GGUF chat model loaded by llama-cpp-python."""

    def __init__(self, model_path: str, settings: Optional[dict] = None):
        if not flag_llama_cpp:
            raise ImportError(INSTALL_HINT)
        if not os.path.isfile(model_path):
            raise FileNotFoundError(f"Model file '{model_path}' is not found.")
        self.settings = take_settings(settings)
        n_threads = self.settings["n_threads"]
        if n_threads <= 0:
            n_threads = max(1, (os.cpu_count() or 2) - 1)
        self.model_path = model_path
        from cryspy_editor.widgets.assistant_models import load_gguf_model, take_gguf_thinking
        self.flag_thinking_model = take_gguf_thinking(model_path)
        self.on_thinking = None  # set by the window: see ServerModel
        self.llm = load_gguf_model(
            model_path, n_ctx=self.settings["n_ctx"],
            n_threads=n_threads, n_gpu_layers=self.settings["n_gpu_layers"])

    @property
    def model_name(self) -> str:
        return os.path.basename(self.model_path)

    def close(self):
        """Free the model and its context now. Called before the program
        exits: a model left to the interpreter shutdown makes the Metal
        backend of llama.cpp abort (GGML_ASSERT in ggml_metal_device_free)."""
        llm = getattr(self, "llm", None)
        self.llm = None
        if llm is not None and hasattr(llm, "close"):
            llm.close()

    def count_tokens(self, text: str) -> int:
        return len(self.llm.tokenize(text.encode("utf-8"), add_bos=False))

    @property
    def flag_thinking(self) -> bool:
        """The model thinks before each answer: its thinking is shown."""
        return getattr(self, "flag_thinking_model", False) and self.settings.get("thinking", False)

    def chat(self, messages: List[Dict[str, str]], flag_json: bool = False,
             schema: Optional[dict] = None, flag_think: Optional[bool] = None) -> str:
        """Reply of the model; with flag_json it is a JSON object, with
        schema it follows the JSON schema (grammar of llama.cpp). A grammar
        lets the model write only JSON, so a thinking model gets none: its
        <think> block goes to on_thinking as it comes and the JSON is found
        after it. A thinking longer than max_thinking_tokens is stopped and
        the model answers from it (flag_think False: that answer)."""
        from cryspy_editor.widgets.assistant_models import (
            add_thinking_rule,
            form_cut_text,
            form_decide_messages,
            form_stop_text,
            split_thinking,
        )
        flag_thinking = self.flag_thinking if flag_think is None else flag_think
        kwargs = {}
        if flag_json and not flag_thinking:
            kwargs["response_format"] = {"type": "json_object"}
            if schema is not None:
                kwargs["response_format"]["schema"] = schema
        max_tokens = self.settings["max_tokens"]
        messages = fit_messages(messages, max_tokens, self.llm.n_ctx(), self.count_tokens)
        if not flag_thinking:
            result = self.llm.create_chat_completion(
                messages=messages, max_tokens=max_tokens,
                temperature=self.settings["temperature"], **kwargs)
            text = result["choices"][0]["message"]["content"] or ""
            if flag_think is False:  # a <think> block written in spite of the request
                text = split_thinking(text)[1]
            return text.strip()
        max_thinking_tokens = self.settings["max_thinking_tokens"]
        on_thinking = getattr(self, "on_thinking", None) or (lambda text: None)
        on_thinking("")
        chunks = self.llm.create_chat_completion(
            messages=add_thinking_rule(messages, max_thinking_tokens), max_tokens=max_tokens,
            temperature=self.settings["temperature"], stream=True)
        text, n_thinking, finish_reason, flag_stopped = "", 0, None, False
        try:
            for chunk in chunks:
                d_choice = chunk["choices"][0]
                finish_reason = d_choice.get("finish_reason") or finish_reason
                delta = d_choice.get("delta", {}).get("content") or ""
                if "</think>" in text:  # the answer
                    text += delta
                    continue
                text += delta
                if "</think>" in text:
                    on_thinking(delta.split("</think>", 1)[0])
                    continue
                on_thinking(delta.replace("<think>", ""))
                n_thinking += 1  # a chunk is a token
                if n_thinking > max_thinking_tokens:
                    flag_stopped = True
                    break
        finally:
            if hasattr(chunks, "close"):
                chunks.close()
        if flag_stopped:
            on_thinking(form_stop_text(max_thinking_tokens))
            thinking = text.replace("<think>", "", 1)
            return self.chat(form_decide_messages(messages, thinking), flag_json, schema, flag_think=False)
        thinking, answer = split_thinking(text)
        if "</think>" not in text and "<think>" in text:  # cut inside the thinking
            answer = ""
        if answer == "" and finish_reason == "length":
            raise ValueError(form_cut_text(max_tokens))
        return answer


NOT_A_COMMAND = "'@{name}' is neither a recipe nor an action: it is asked as a request in words."
NOT_ARGUMENTS = "The words after '@{name}' are not its arguments: they are asked as a request in words."
STEPS_NOT_DONE = "Steps of the recipe {recipe} not done: {steps}."
STEPS_NOT_DONE_WHEN = "Steps of the recipe {recipe} not done, needed when their 'When' holds: {steps}."


def form_steps_not_done(l_step: list, cryspy_object=None) -> list:
    """Lines that name the steps of the recipes followed in the work (by
    get_recipe or use_recipe) none of whose actions was done, so that the
    end of the work before the last step is seen and not claimed as done;
    the conditions written with kinds of experiments are checked on the
    object."""
    from cryspy.assistant import find_steps_not_done, take_recipe
    l_done = [(action, arguments) for _, action, arguments, _ in l_step]
    l_name = dict.fromkeys(str(arguments.get("name", "")) for _, action, arguments, result in l_step
                           if action in ("get_recipe", "use_recipe") and not str(result).startswith("Error"))
    ls_out = []
    for name in l_name:
        recipe = take_recipe(name) if name else None
        if recipe is None:
            continue
        l_always, l_condition = find_steps_not_done(recipe, l_done, cryspy_object)
        if l_always:
            ls_out.append(STEPS_NOT_DONE.format(recipe=name, steps=", ".join(l_always)))
        if l_condition:
            ls_out.append(STEPS_NOT_DONE_WHEN.format(recipe=name, steps=", ".join(l_condition)))
    return ls_out


class Assistant:
    """Chat with a model (an object with chat(messages, flag_json) -> str,
    such as LocalModel) that chooses the actions of CrysPy."""

    def __init__(self, model):
        self.model = model
        self.history: List[Dict[str, str]] = []
        forget_answers()  # the answers to the proposed values are of one chat
        self.dialog: Optional[Dialog] = None  # questions of an action to the user
        self.flag_dialog_changed = False  # the action of the dialog changes the CrysPy object
        self.flag_stop = False  # set from the window (request_stop): the agent loop stops
        self.agent: Optional[Agent] = None  # the agent loop that waits for the answers of the dialog
        self.set_allowed_session = set()  # classes of actions the user allowed 'always' in this chat
        self.set_allowed_plan = set()  # actions of the plan the user runs: done without asking
        self.flag_plan_mode = False  # set by the window (button Plan): the model writes a plan first
        self.plan: Optional[dict] = None  # {"request", "name", "text", "flag_run"} of the last correct plan
        # set by the window in Rock and Roll: the tools that act outside the object
        # (files, the CookBook, the internet) are not used
        self.flag_rock_and_roll = False
        # what made the work hard: the file of the book next to the settings
        self.complaints = ComplaintsBook()

    @property
    def model_name(self) -> str:
        return getattr(self.model, "model_name", "model")

    @property
    def model_path(self) -> str:
        return getattr(self.model, "model_path", "")

    def clear_history(self):
        self.history = []
        forget_answers()  # a new chat asks the proposed values again
        self.dialog = None
        self.agent = None
        self.set_allowed_session = set()
        self.set_allowed_plan = set()
        self.plan = None

    def is_allowed(self, name: str) -> bool:
        """True when the action chosen by the model is done without asking
        the user: its class is in the setting "auto_approve" or was allowed
        'always' in this chat, or it is an action of the plan being run."""
        if name in self.set_allowed_plan:
            return True
        action_class = take_action_class(name)
        l_auto = getattr(self.model, "settings", {}).get("auto_approve", DEFAULT_SETTINGS["auto_approve"])
        return action_class in l_auto or action_class in self.set_allowed_session

    def run_tool_checked(self, name: str, cryspy_object, arguments: dict) -> tuple:
        """run_tool for an action chosen by the model: the question whether
        to do it (a Dialog) when it is not allowed without asking. In Rock
        and Roll a tool with flag_outside_object (CrysPy) is an error."""
        if self.flag_rock_and_roll and getattr(D_TOOLS.get(name), "flag_outside_object", False):
            return (f"Error: {name} acts outside the model (files, the CookBook, the internet) and is not "
                    "used in Rock and Roll."), False
        if self.is_allowed(name):
            return run_tool(name, cryspy_object, arguments)
        return form_approval_dialog(name, cryspy_object, arguments, self.set_allowed_session.add), False

    def request_stop(self):
        """Stop the step-by-step work after the running action (called
        from another thread)."""
        self.flag_stop = True

    def is_asking(self) -> bool:
        """True while the assistant waits for the answer to its question."""
        return self.dialog is not None

    def _remember(self, question: str, text: str):
        self.history.append({"role": "user", "content": question})
        self.history.append({"role": "assistant", "content": text[:N_MAX_HISTORY]})

    def _finish_dialog(self, on_action: Optional[Callable] = None):
        """Result of the action of the dialog with all its values: text, or
        the next Dialog when the action needs more values."""
        dialog, self.dialog = self.dialog, None
        if on_action is not None:
            on_action(dialog.name)
        try:
            result = dialog.finish()
        except (ValueError, TypeError, KeyError) as e:
            return f"Error: {e}"
        return result if isinstance(result, Dialog) else str(result)

    def answer_dialog(self, answer: str, on_action: Optional[Callable] = None,
                      on_step: Optional[Callable] = None) -> dict:
        """The answer of the user to the question of the dialog: read without
        the model; the action is done when all values are known. When the
        dialog was asked by the agent loop (e.g. ask_user in the middle of
        writing a recipe), the loop goes on with the result of the action."""
        dialog = self.dialog
        name, l_action = dialog.name, []
        if is_cancel(answer):
            self.dialog, self.agent = None, None
            text = f"Stopped: {name} is not done."
        else:
            flag_taken, message = self.dialog.answer(answer)
            if not flag_taken:
                text = f"{message}\n{self.dialog.prompt()}"
            elif self.dialog.is_done():
                result = self._finish_dialog(on_action)
                if isinstance(result, Dialog):  # the action asks more: the numbers of questions go on
                    self.dialog, result.n_asked = result, dialog.n_asked
                    message = message.replace(f"\n{ALL_INFORMATION}", "")
                    s_intro = f"{result.intro}\n" if result.intro else ""
                    text = f"{message}\n{s_intro}{result.prompt()}"
                elif self.agent is not None:
                    return self.resume_agent(answer, message, result, on_action, on_step)
                else:
                    l_action.append((name, dict(dialog.values), result))
                    text = f"{message}\n\n[{name}] {result}"
            else:
                text = f"{message}\n{self.dialog.prompt()}"
        self._remember(answer, text)
        flag_object_changed = bool(l_action) and self.flag_dialog_changed and not l_action[0][2].startswith("Error")
        return {"text": text, "actions": l_action, "flag_object_changed": flag_object_changed,
                "question": self.is_asking()}

    def close(self):
        """Free the model (see LocalModel.close)."""
        if hasattr(self.model, "close"):
            self.model.close()

    def ask(self, question: str, cryspy_object=None, on_action: Optional[Callable] = None,
            on_step: Optional[Callable] = None) -> dict:
        """Process a request: the model chooses the actions (at most
        MAX_STEPS) and the answer at once; after the actions of a question
        (assistant_tools.is_answer_tool) it answers from their results.
        on_action(name): called before each action; on_step(text): the steps
        of the work by a recipe as they go (see ask_step_by_step).

        Returns {"text": reply for the user, "actions": [(name, arguments,
        result), ...], "flag_object_changed": the CrysPy object was
        modified, "question": the assistant asks a question (a tool returned
        an assistant_dialog.Dialog); the next request is its answer}."""
        self.flag_stop = False  # a Stop of an earlier request does not stop this one
        if self.dialog is not None:
            return self.answer_dialog(question, on_action, on_step)
        self.set_allowed_plan = set()  # the plan is allowed while it runs (with its questions)
        if is_capability_question(question):
            text = form_capabilities_text()
            self._remember(question, text)
            return {"text": text, "actions": [], "flag_object_changed": False, "question": False}
        command = parse_command(question)
        if command is not None:
            return self.run_command(command[0], command[1], question, cryspy_object, on_action, on_step)
        if self.model is None:
            text = f"{GREETING_TEXT}\n{NO_MODEL}" if is_greeting(question) else NO_MODEL
            return {"text": text, "actions": [], "flag_object_changed": False, "question": False}
        if self.flag_plan_mode:
            return self.ask_plan(question, cryspy_object, on_action, on_step)
        # the methods, procedures and the help are found by English words: a request
        # in another language is rewritten in English, the history keeps the user's words
        request_en = translate_to_english(self.model, question)
        messages = [{"role": "system", "content": form_system_prompt(cryspy_object)}]
        messages.extend(self.history[-MAX_HISTORY_MESSAGES:])
        messages.append({"role": "user", "content": add_request_methods(question, cryspy_object, request_en)})
        raw = self.model.chat(messages, flag_json=True)
        decision = take_decision(raw)
        if any(action in AGENT_ACTIONS for action, _ in decision["actions"]) and "get_recipe" in D_TOOLS:
            return self.ask_step_by_step(question, cryspy_object, decision["actions"], on_action, on_step,
                                         request_en=request_en)
        answer = decision["answer"]
        l_action, l_done = [], []
        l_tried = []  # every action done, also the failed ones corrected after, in order (book of complaints)
        flag_object_changed = False
        l_todo = decision["actions"]
        l_left = []  # chosen beyond the limit MAX_STEPS: done after by the agent loop, or told
        for i_retry in range(MAX_RETRIES + 1):
            l_error = []
            for action, arguments in l_todo:
                key = (action, json.dumps(arguments, sort_keys=True, default=str))
                if key in l_done:
                    continue
                if len(l_done) >= MAX_STEPS:
                    if (action, arguments) not in l_left:
                        l_left.append((action, arguments))
                    continue
                if (action, arguments) in l_left:  # sent again with the corrected actions
                    l_left.remove((action, arguments))
                l_done.append(key)
                if action == "get_help" and not arguments.get("query"):
                    arguments = dict(arguments, query=request_en)
                if is_request_tool(action):
                    arguments = dict(arguments, request=question)
                if on_action is not None:
                    on_action(action)
                result, flag_changed = self.run_tool_checked(action, cryspy_object, arguments)
                if isinstance(result, Dialog):  # the next requests are the answers to its questions
                    tool = D_TOOLS.get(action)
                    self.dialog = result
                    self.flag_dialog_changed = bool(getattr(tool, "flag_object_changed", flag_changed))
                    l_action.append((action, arguments, result.start()))
                    break
                flag_object_changed = flag_object_changed or flag_changed
                l_tried.append((action, arguments, result))
                if result.startswith("Error") and i_retry < MAX_RETRIES:  # corrected below
                    # the model may send the same call again: it is tried again
                    l_done.remove(key)
                    l_error.append((action, arguments, result))
                else:
                    l_action.append((action, arguments, result))
            if not l_error or self.dialog is not None:
                break
            s_error = "\n".join(f"{action} {json.dumps(arguments, default=str)}: {result}"
                                for action, arguments, result in l_error)
            s_left = (f", except {len(l_left)} left out by the limit of {MAX_STEPS} actions of a request (they are "
                      "done after the corrected ones)" if l_left else "")
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": (
                f"These actions were not done:\n{s_error}\nThe other actions are done{s_left}. Respond with the "
                'corrected actions only: {"actions": [...]}.')})
            raw = self.model.chat(messages, flag_json=True)
            l_todo = take_decision(raw)["actions"]
        if l_left and self.dialog is None and "get_recipe" in D_TOOLS:
            # the actions beyond the limit are done by the agent loop, which goes on from all the results
            return self.ask_step_by_step(question, cryspy_object, [], on_action, on_step,
                                         l_done=l_action, flag_changed=flag_object_changed,
                                         request_en=request_en, l_next=l_left)
        # "hi" or "what else do you know?" sent to 'get_help' by the model: the help is about
        # CrysPy, not about the assistant, which describes itself
        if self.dialog is None and l_action and all(action == "get_help" for action, _, _ in l_action):
            text = None
            if is_greeting(question) or is_greeting(request_en):
                text = GREETING_TEXT
            elif (RE_ABOUT_ASSISTANT.search(question) or RE_ABOUT_ASSISTANT.search(request_en)) and all(
                    result.startswith(NOTHING_IN_HELP) for _, _, result in l_action):
                text = form_capabilities_text()
            if text is not None:
                self._remember(question, text)
                return {"text": text, "actions": [], "flag_object_changed": False, "question": False}
        # the answer was written before the results: not when an action failed
        flag_failed = any(result.startswith("Error") for _, _, result in l_action)
        if self.dialog is None and not flag_failed and announces_more(answer) and "get_recipe" in D_TOOLS:
            # "I will check ... and add ...": the work goes on step by step from these results
            return self.ask_step_by_step(question, cryspy_object, [], on_action, on_step,
                                         l_done=l_action, flag_changed=flag_object_changed,
                                         request_en=request_en)
        if flag_failed or self.dialog is not None:  # the questions are the answer
            answer = ""
        # a change is never reported without an action that made it
        if not l_action and claims_done(answer):
            answer = NOTHING_DONE
        # the answer to a question is made from the results (no more actions)
        if self.dialog is None and any(is_answer_tool(action) for action, _, _ in l_action):
            s_result = "\n\n".join(f"Result of {action}:\n{give_result(action, result, N_MAX_RESULT)}"
                                   for action, _, result in l_action)
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": (
                f"{s_result}\n\nThe actions are done. Answer the request \"{question}\" only from these results, "
                "not from the chat (its values may be old); when the results do not answer it, say so. "
                'Respond with {"answer": "<short text for the user>"}.')})
            decision_answer = take_decision(self.model.chat(messages, flag_json=True))
            reply = decision_answer["answer"]
            decision["complaint"] = decision_answer.get("complaint") or decision.get("complaint", "")
            if flag_failed and claims_done(reply):  # "set and refined" after an error: the results say it
                reply = ""
            answer = reply or ("" if claims_done(answer) else answer)
        text = "\n\n".join(f"[{action}] {result}" for action, _, result in l_action)
        if answer:
            text = answer if text == "" else f"{text}\n\n{answer}"
        if text == "":
            text = "No answer: try to ask in other words."
        if l_left:  # beyond the limit and not done by the agent loop: never dropped without a word
            text += (f"\n\nNot done (more than {MAX_STEPS} actions in one request): "
                     + "; ".join(f"{action} {json.dumps(arguments, default=str)}" for action, arguments in l_left)
                     + ". Ask for them again.")
        complaint = self.take_complaints(question, l_tried, decision.get("complaint", ""))
        if complaint:
            text = f"{text}\n\n{form_complaint_note(complaint)}"
        self._remember(question, text)
        # tried: also the failed actions corrected after (for a complaint of R&R)
        return {"text": text, "actions": l_action, "tried": l_tried, "flag_object_changed": flag_object_changed,
                "question": self.is_asking(), "options": [] if self.is_asking() else take_answer_options(answer),
                "complaint": complaint}

    def take_complaints(self, request: str, l_action: list, complaint: str) -> str:
        """Write the failed actions of a request (l_action: all actions in
        their order, with the one that worked after the failed ones) and the
        complaint of the model into the book; the complaint shown with the
        reply ("" when the person does not keep the book)."""
        if not is_collecting_complaints():
            return ""
        if self.flag_rock_and_roll:
            mode = "Rock and Roll"
        else:
            mode = "Plan" if self.flag_plan_mode else "Act"
        context = form_context(self.model_name, mode)
        self.complaints.add_attempts(request, l_action, context)
        if complaint:
            self.complaints.add(SOURCE_ASSISTANT, request, complaint, context)
        return complaint

    def run_command(self, name: str, text: str, question: str, cryspy_object,
                    on_action: Optional[Callable] = None, on_step: Optional[Callable] = None) -> dict:
        """'@name text' (assistant_commands): a recipe or an action without
        the model choosing it; a recipe runs literally without a model."""
        if name == RUN_PLAN:
            return self.run_plan(cryspy_object, on_action, on_step)
        if name == COMPLAINTS_COMMAND:
            return {"text": self.complaints.run_command(text), "actions": [], "flag_object_changed": False,
                    "question": False}
        if name == SAVE_PLAN:
            if self.plan is None:
                return {"text": NO_PLAN, "actions": [], "flag_object_changed": False, "question": False}
            return self.run_user_action("save_recipe", {"text": self.plan["text"]}, question, cryspy_object,
                                        on_action)
        if name in take_recipe_names():
            if self.model is not None:
                request = text or f"Follow the recipe {name} for the opened file."
                return self.ask_step_by_step(request, cryspy_object, [("get_recipe", {"name": name})],
                                             on_action, on_step)
            return self.run_recipe_without_model(name, question, cryspy_object, on_step)
        if name not in D_TOOLS:
            if self.model is not None:
                # a name that is no command (a procedure, a method, words joined by '_'):
                # the model finds the action by its words, as for a request in words
                return self.ask_command_in_words(name, text, NOT_A_COMMAND.format(name=name), cryspy_object,
                                                 on_action, on_step)
            text = (f"Error: '@{name}' is neither a recipe nor an action. Type @ to see the names, "
                    "or ask 'what can you do?'.")
            return {"text": text, "actions": [], "flag_object_changed": False, "question": False}
        try:
            arguments = parse_command_arguments(name, text)
        except ValueError as error:
            if self.model is not None:
                # '@name | a question in words': not arguments, a request with the action named
                return self.ask_command_in_words(name, text, NOT_ARGUMENTS.format(name=name), cryspy_object,
                                                 on_action, on_step)
            return {"text": f"Error: {error}.", "actions": [], "flag_object_changed": False,
                    "question": False}
        return self.run_user_action(name, arguments, question, cryspy_object, on_action)

    def ask_command_in_words(self, name: str, text: str, note: str, cryspy_object,
                             on_action: Optional[Callable] = None, on_step: Optional[Callable] = None) -> dict:
        """'@name text' the commands cannot run, asked as a request in words
        (the name with spaces and the text); the reply says so."""
        request = f"{name.replace('_', ' ')} {text.lstrip('|:- ').strip()}".strip()
        reply = self.ask(request, cryspy_object, on_action, on_step)
        return dict(reply, text=f"{note}\n\n{reply['text']}")

    def run_user_action(self, name: str, arguments: dict, question: str, cryspy_object,
                        on_action: Optional[Callable] = None) -> dict:
        """The action typed by the user ('@name'): done without asking
        whether to do it; its missing arguments are asked."""
        if on_action is not None:
            on_action(name)
        result, flag_changed = run_tool(name, cryspy_object, arguments, flag_user=True)
        if isinstance(result, Dialog):  # the next requests are the answers to its questions
            self.dialog = result
            self.flag_dialog_changed = bool(getattr(D_TOOLS.get(name), "flag_object_changed", flag_changed))
            result = result.start()
            flag_changed = False
        text = f"[{name}] {result}"
        self._remember(question, text)
        return {"text": text, "actions": [(name, arguments, result)],
                "flag_object_changed": flag_changed and not result.startswith("Error"),
                "question": self.is_asking()}

    def run_recipe_without_model(self, name: str, question: str, cryspy_object,
                                 on_step: Optional[Callable] = None) -> dict:
        """The recipe as it is written (cryspy.run_recipe): every step is
        shown when it is done."""
        from cryspy import run_recipe
        if cryspy_object is None:
            return {"text": "Error: no file is opened.", "actions": [], "flag_object_changed": False,
                    "question": False}
        self.flag_stop = False

        def show_step(step_name, status, text):
            if on_step is not None:
                on_step(f"Step {step_name}: {status}\n{form_step_result_text(step_name, text)}")

        result = run_recipe(cryspy_object, name, callback=show_step)
        text = f"No model is loaded: the recipe {name} was run as it is written.\n{result['text']}"
        self._remember(question, text)
        return {"text": text, "actions": [(name, {}, result["text"])], "flag_object_changed": True,
                "question": False}

    def ask_step_by_step(self, question: str, cryspy_object, l_first: list,
                         on_action: Optional[Callable] = None,
                         on_step: Optional[Callable] = None, l_done: Optional[list] = None,
                         flag_changed: bool = False, request_en: Optional[str] = None,
                         l_next: Optional[list] = None) -> dict:
        """The request is done by the agent loop (assistant_agent.Agent):
        one action at a time, each chosen after the result of the previous
        one. l_first: the actions chosen already (get_recipe); l_done:
        [(name, arguments, result)] of the actions done already for this
        request (flag_changed: they changed the object); l_next: [(name,
        arguments)] chosen already and not done (beyond the limit of ask),
        done first. The actions done already do not take the steps of the
        loop (setting max_steps). on_step(text): the steps are shown to the
        user as they go; the reply then has only the end (its "text"), the
        history of the chat keeps all. request_en: the request in English
        when it was translated already."""
        self.flag_stop = False
        if request_en is None:
            request_en = translate_to_english(self.model, question)
        l_first = [(action, arguments) for action, arguments in l_first
                   if action in AGENT_ACTIONS and action != STEP_BY_STEP][:1]
        max_steps = getattr(self.model, "settings", {}).get("max_steps", MAX_AGENT_STEPS)
        l_action = list(D_TOOLS)
        if len(l_first) == 0:  # the steps of the user, not a recipe: no recipe in the middle of them
            l_action = [action for action in l_action if action != "get_recipe"]
        elif l_first[0][0] == WRITE_RECIPE:  # writing a recipe changes nothing in the file
            l_action = [action for action in l_action if not D_TOOLS[action].flag_object_changed]
        agent = Agent(self.model, self.run_tool_checked, l_action, take_json_object,
                      max_steps=max_steps + len(l_done or []), flag_complaint=is_collecting_complaints())
        out = agent.run(form_system_prompt(cryspy_object), self.history[-MAX_HISTORY_MESSAGES:],
                        add_request_methods(question, cryspy_object, request_en),
                        cryspy_object, on_action=on_action, should_stop=lambda: self.flag_stop,
                        l_first=l_first + list(l_next or []), on_step=on_step, l_done=l_done)
        out["flag_object_changed"] = out["flag_object_changed"] or flag_changed
        return self.form_agent_reply(agent, question, out, on_step)

    def ask_plan(self, question: str, cryspy_object, on_action: Optional[Callable] = None,
                 on_step: Optional[Callable] = None) -> dict:
        """Plan mode: the agent loop with the reading actions writes the
        steps for the request as a recipe and checks it; nothing is changed.
        A request after a plan that was not run changes it. The reply has "plan": True when
        the plan is correct: the user runs it (@run_plan) or saves it
        (@save_plan).

        The rule and the request come first and the format of a recipe
        last: a message too long for the context is cut from its end
        (fit_messages), and the rule and the request must stay."""
        from cryspy.assistant import S_RECIPE_FORMAT
        self.flag_stop = False
        request_en = translate_to_english(self.model, question)
        l_action = [name for name in D_TOOLS if take_action_class(name) == "read" and name != "save_recipe"]
        max_steps = getattr(self.model, "settings", {}).get("max_steps", MAX_AGENT_STEPS)
        agent = Agent(self.model, self.run_tool_checked, l_action, take_json_object, max_steps=max_steps,
                      flag_complaint=is_collecting_complaints())
        plan = self.plan if self.plan is not None and not self.plan["flag_run"] else None
        agent.plan_request = plan["request"] if plan is not None else question  # see form_agent_reply
        s_plan = f"\n\nThe current plan (change it as asked):\n{plan['text']}" if plan is not None else ""
        s_request = add_request_methods(question, cryspy_object, request_en)
        out = agent.run(form_system_prompt(cryspy_object), self.history[-MAX_HISTORY_MESSAGES:],
                        f"{PLAN_RULE}\n\nThe request: {s_request}{s_plan}\n\n{S_RECIPE_FORMAT}",
                        cryspy_object, on_action=on_action, should_stop=lambda: self.flag_stop,
                        on_step=on_step)
        return self.form_agent_reply(agent, question, out, on_step)

    def take_plan(self, request: str, answer: str) -> tuple:
        """(text for the user, flag_plan) of the final answer of the agent
        of the plan: the recipe in it is checked (check_recipe_text) and kept
        as self.plan when it is correct."""
        from cryspy.assistant import check_recipe_text, parse_recipe
        match = RE_RECIPE_START.search(answer)
        if match is None:
            return f"Error: the answer has no plan in the format of a recipe.\n{answer}".rstrip(), False
        text = rename_plan_as_new(answer[match.start():].replace("```", "").strip())
        s_check = check_recipe_text(text)
        if s_check.startswith("Error"):
            return f"{text}\n\n{s_check} Ask to correct the plan.", False
        self.plan = {"request": request, "name": parse_recipe(text).name, "text": text, "flag_run": False}
        return (f"The plan:\n{text}\n\n{s_check}\nRun it, write what to change in it, "
                "or save it as a recipe."), True

    def run_plan(self, cryspy_object, on_action: Optional[Callable] = None,
                 on_step: Optional[Callable] = None) -> dict:
        """@run_plan: the agent loop follows the plan as a recipe; the
        actions named in it are done without asking the user."""
        if self.plan is None:
            return {"text": NO_PLAN, "actions": [], "flag_object_changed": False, "question": False}
        if self.model is None:
            return {"text": NO_MODEL, "actions": [], "flag_object_changed": False, "question": False}
        plan = self.plan
        plan["flag_run"] = True  # the next request in Plan mode is a new plan, not a change of this one
        self.set_allowed_plan = take_plan_actions(plan["text"])
        return self.ask_step_by_step(f"Follow the plan for: {plan['request']}", cryspy_object, [],
                                     on_action, on_step,
                                     l_done=[("get_recipe", {"name": plan["name"]}, plan["text"])])

    def resume_agent(self, answer: str, message: str, result: str, on_action: Optional[Callable] = None,
                     on_step: Optional[Callable] = None) -> dict:
        """The agent loop goes on after the user answered all questions of
        its dialog: result is the text of the action done with the answers."""
        agent, self.agent = self.agent, None
        self.flag_stop = False
        message = message.replace(f"\n{ALL_INFORMATION}", "")
        if on_step is not None:
            on_step(message)
        # the steps before the answer were in the replies before: the waiting
        # action, done now with the answers, is the first one of this reply
        n_done_before = len(agent.state["l_step"]) - 1
        out = agent.resume(result, flag_changed=self.flag_dialog_changed, on_action=on_action,
                           should_stop=lambda: self.flag_stop, on_step=on_step)
        reply = self.form_agent_reply(agent, answer, out, on_step, n_first_step=n_done_before)
        if on_step is None:
            reply["text"] = f"{message}\n\n{reply['text']}"
        return reply

    def form_agent_reply(self, agent: Agent, question: str, out: dict,
                         on_step: Optional[Callable] = None, n_first_step: int = 0) -> dict:
        """The reply of the agent loop (Agent.run or resume); a loop that
        asks the user waits in self.agent for the answers. n_first_step:
        the steps before it were given in the replies before (resume)."""
        l_step = out["steps"][n_first_step:]
        l_action = [(action, arguments, result) for _, action, arguments, result in l_step]
        answer = out["answer"]
        flag_plan = False
        if out["dialog"] is not None:
            self.dialog, self.agent = out["dialog"], agent
            self.flag_dialog_changed = bool(getattr(D_TOOLS.get(self.dialog.name), "flag_object_changed", True))
            answer = ""
        elif getattr(agent, "plan_request", None) is not None and answer:
            answer, flag_plan = self.take_plan(agent.plan_request, answer)
        elif not any(not str(result).startswith("Error") for _, _, result in l_action) and claims_done(answer):
            answer = NOTHING_DONE
        ls_out = []
        if out["stopped"]:
            ls_out.append(f"{out['stopped']} The results above are those of the actions done.")
        if answer:
            ls_out.append(answer)
        complaint = self.take_complaints(question, l_action, take_complaint(out))
        if complaint:
            ls_out.append(form_complaint_note(complaint))
        if out["dialog"] is None:  # the work has ended: the steps of its recipes not done are told
            ls_out.extend(form_steps_not_done(out["steps"], agent.state.get("cryspy_object")))
        s_steps = form_steps_text(l_step) if l_step else ""
        text_all = "\n\n".join([s_steps] + ls_out if s_steps else ls_out) or "No answer: try to ask in other words."
        self._remember(question, text_all)
        text = text_all
        if self.agent is not None:  # the questions of the dialog are the reply
            text = self.dialog.start() if on_step is not None else text_all
        elif on_step is not None:  # the steps are shown already
            text = "\n\n".join(ls_out) or ("Done." if l_step else text_all)
        l_option = [] if self.is_asking() or flag_plan else take_answer_options(answer)
        # text_all: with the results of the steps, for a reader that did not
        # see them shown one by one (R&R)
        return {"text": text, "text_all": text_all, "actions": l_action,
                "flag_object_changed": out["flag_object_changed"],
                "question": self.is_asking(), "plan": flag_plan, "options": l_option, "complaint": complaint}
