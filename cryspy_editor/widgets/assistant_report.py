"""Report of the mode Rock and Roll (R&R in the chat), without Qt.

The report is the Markdown item _report_md of the rcif file (class
ReportMd of CrysPy): one growing report per file, kept in the object in
memory and saved with the file by the user. It is the memory of R&R, the
agent that plays the person in Rock and Roll; the AI Assistant never reads
it. It has these parts:

- the analysis, written and rewritten by R&R as it wants: the reasoning
  and the conclusions;
- "## Plan of R&R": the steps of the analysis as a checklist ("- [x]" done,
  "- [ ]" to do), written by R&R, marked as the steps are done and
  rewritten when the results change the steps to come; it is given back to
  R&R at every request, so that no step is forgotten;
- "## Models tried by R&R": the models R&R saved to compare them (its name
  and why, the request after which it was saved, chi_sq/n of every
  experiment by the program, cryspy.assistant.form_fit_summary) and the
  model it chose with its motivation; the models themselves are kept in
  History of CrysPy Editor for the session of the program;
- "## State of the model": the experiments with chi_sq/n, the crystals,
  the profile and the parameters marked for refinement at the end of the
  last session, by the program from the object
  (cryspy.assistant.form_model_state), so that the numbers of the report
  are never those a model invented;
- "## Figures of R&R": the figures of CrysPy at the end of the last session
  that calculated (images inside the file, 20-60 kB each), by the program;
- "## Log of R&R": one line per request of R&R with the actions the
  assistant really did, by the program, so that the report never claims
  an action that was not done, and below it why R&R asked, the actions
  with their arguments and results, and the question or the answer of the
  assistant, so that a person can follow the session;
- "## Book of complaints and suggestions": the complaints of R&R about the
  replies of the assistant and of the assistant about CrysPy, by the
  program from their replies (assistant_complaints), for the developers.

The View tab of CrysPy Editor shows the report as html.
"""
import base64
import io
import json
import re
import time

import cryspy

from cryspy_editor.widgets.assistant_language import is_english

REPORT_NAME = "report_md"  # get_name() of the item _report_md in the object
RR_LABEL = "R&R"  # Rock and Roll in the chat and in the report
FIGURES_HEADING = f"## Figures of {RR_LABEL}"
LOG_HEADING = f"## Log of {RR_LABEL}"
COMPLAINTS_HEADING = "## Book of complaints and suggestions"
STATE_HEADING = "## State of the model"
PLAN_HEADING = f"## Plan of {RR_LABEL}"
MODELS_HEADING = f"## Models tried by {RR_LABEL}"
MODELS_TABLE = ("| Model | Saved after | chi_sq/n (by the program) | Why |", "|---|---|---|---|")
# the parts apart from the analysis, in this order (the plan is written by R&R,
# the other ones by the program)
L_PART_HEADING = (PLAN_HEADING, MODELS_HEADING, STATE_HEADING, COMPLAINTS_HEADING, FIGURES_HEADING, LOG_HEADING)
RE_PART_HEADING = re.compile(rf"^(?:{'|'.join(re.escape(heading) for heading in L_PART_HEADING)})[ \t]*$",
                             re.MULTILINE)
RE_DATA_IMAGE = re.compile(r"!\[([^\]]*)\]\(data:[^)]*\)")
RE_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
RE_SESSION = re.compile(r"\bR&R (\d+)\.\d+:")  # "R&R 3.2:" in the log: session 3, request 2
N_MAX_SAMPLE = 1500  # characters of the report read to find its language
N_MAX_LOG_REQUEST = 200  # characters of a request in the log
N_MAX_LOG_DETAIL = 400  # characters of a detail of the log (a result, a question, why)
N_MAX_LOG_ARGUMENTS = 200  # characters of the arguments of an action in the log

FIGURE_DPI = 72  # small images: they are kept inside the rcif file (20-60 kB each in base64)
N_MAX_FIGURES = 4
EXPERIMENT_CLASSES = ("Pd", "Pd2d", "TOF", "Diffrn")  # data blocks of the experiments (cryspy)
# actions after which the object has calculated data worth a figure
CALCULATION_ACTIONS = ("calculate", "refine", "refine_one_by_one", "profile_matching", "undo_refinement")


def take_report_text(cryspy_object) -> str:
    """The Markdown of _report_md of the object; "" when there is none."""
    item = None if cryspy_object is None else cryspy_object[REPORT_NAME]
    if item is None or not item.is_attribute("md") or item.md is None:
        return ""
    return str(item.md)


def set_report_text(cryspy_object, text: str) -> None:
    """Write the report into _report_md of the object (in memory: the file
    is saved by the user)."""
    item = cryspy_object[REPORT_NAME]
    if item is not None:
        item.md = text
        return
    cryspy_object.add_items([cryspy.ReportMd(md=text)])


def split_report(text: str) -> tuple:
    """(analysis, figures, log) of the report: the text of R&R and the
    bodies of the parts "## Figures of R&R" and "## Log of R&R" written by
    the program (without their headings); take_report_complaints gives the
    part of the complaints."""
    d_part = split_report_parts(text)
    return tuple(d_part.get(key, "") for key in ("", FIGURES_HEADING, LOG_HEADING))


def take_report_state(text: str) -> str:
    """The body of the part "## State of the model"."""
    return split_report_parts(text).get(STATE_HEADING, "")


def form_fit_line(cryspy_object) -> str:
    """chi_sq/n of every experiment of the object in one line, by the
    program (cryspy.assistant.form_fit_summary: one calculation); "" with
    an older CrysPy or when the calculation cannot be made."""
    try:
        from cryspy.assistant import form_fit_summary
    except ImportError:
        return ""
    try:
        return form_fit_summary(cryspy_object)
    except Exception:  # noqa: BLE001 - the model is kept without the numbers
        return ""


def form_state_markdown(cryspy_object, session: int) -> str:
    """The state of the model at the end of a session of R&R, written by
    the program from the object (cryspy.assistant.form_model_state: one
    calculation at the present parameters), not by R&R."""
    from cryspy.assistant import form_model_state
    state = form_model_state(cryspy_object)
    if not state:
        return ""
    return (f"*Written by the program at the end of the session {RR_LABEL} {session} "
            f"({time.strftime('%Y-%m-%d %H:%M')}) from the model of the file, calculated once at its "
            f"present parameters.*\n\n{state}")


def take_report_plan(text: str) -> str:
    """The body of the part "## Plan of R&R"."""
    return split_report_parts(text).get(PLAN_HEADING, "")


def take_report_models(text: str) -> str:
    """The body of the part "## Models tried by R&R"."""
    return split_report_parts(text).get(MODELS_HEADING, "")


def form_table_cell(text) -> str:
    """A text in one cell of a Markdown table: one line, no '|'."""
    return " ".join(str(text).split()).replace("|", "/")


def add_model_row(models: str, name: str, saved_after: str, fit: str, why: str) -> str:
    """The part of the models with the row of a saved model at the end of
    its table (the lines of the choices stay below it)."""
    row = f"| {' | '.join(form_table_cell(text) or '-' for text in (name, saved_after, fit, why))} |"
    l_line = models.strip().split("\n") if models.strip() else []
    l_index = [index for index, line in enumerate(l_line) if line.startswith("|")]
    if not l_index:
        return "\n".join([*MODELS_TABLE, row, *([""] if l_line else []), *l_line])
    return "\n".join([*l_line[:l_index[-1] + 1], row, *l_line[l_index[-1] + 1:]])


def add_model_choice(models: str, line: str) -> str:
    """The part of the models with the line of a choice at its end."""
    return f"{models.strip()}\n\n{line}".strip()


def take_report_complaints(text: str) -> str:
    """The body of the part "## Book of complaints and suggestions"."""
    return split_report_parts(text).get(COMPLAINTS_HEADING, "")


def split_report_parts(text: str) -> dict:
    """{heading of a part of the program (L_PART_HEADING) or "" for the text
    of R&R: its body}."""
    d_part = {"": []}
    key = ""
    position = 0
    for match in RE_PART_HEADING.finditer(text):
        d_part[key].append(text[position:match.start()])
        key = match.group(0).strip()
        d_part.setdefault(key, [])
        position = match.end()
    d_part[key].append(text[position:])
    return {key: "".join(l_text).strip() for key, l_text in d_part.items()}


def form_report(analysis: str, figures: str, log: str, complaints: str = "", state: str = "",
                plan: str = "", models: str = "") -> str:
    """The report from its parts (split_report, take_report_complaints,
    take_report_state, take_report_plan, take_report_models)."""
    ls_out = [analysis.strip()] if analysis.strip() else []
    if plan.strip():
        ls_out.append(f"{PLAN_HEADING}\n\n{plan.strip()}")
    if models.strip():
        ls_out.append(f"{MODELS_HEADING}\n\n{models.strip()}")
    if state.strip():
        ls_out.append(f"{STATE_HEADING}\n\n{state.strip()}")
    if complaints.strip():
        ls_out.append(f"{COMPLAINTS_HEADING}\n\n{complaints.strip()}")
    if figures.strip():
        ls_out.append(f"{FIGURES_HEADING}\n\n{figures.strip()}")
    if log.strip():
        ls_out.append(f"{LOG_HEADING}\n\n{log.strip()}")
    return "\n\n".join(ls_out) + "\n" if ls_out else ""


def take_next_session(text: str) -> int:
    """Number of the next session of R&R: one more than the last one in
    the log ("R&R 3.2:")."""
    l_number = [int(number) for number in RE_SESSION.findall(text)]
    return max(l_number + [0]) + 1


def take_report_language(text: str) -> str:
    """English for a new or an English report; otherwise R&R is asked to
    keep the language of the report."""
    sample = RE_DATA_IMAGE.sub(r"\1", RE_CODE_BLOCK.sub("", text)).strip()[:N_MAX_SAMPLE]
    return "English" if sample == "" or is_english(sample) else "the language of the report"


def shorten_text(text, n_max: int) -> str:
    """The text in one line, cut at n_max characters."""
    s_text = " ".join(str(text).split())
    return s_text if len(s_text) <= n_max else s_text[:n_max - 3] + "..."


def form_log_line(session: int, n_request: int, request: str, l_action: list, flag_question: bool,
                  reason: str = "", reply_text: str = "") -> str:
    """The entry of the log for one request: its line with the actions the
    assistant did for it (✓ done, ✗ error), from the reply of the
    assistant, not from the words of a model, and below it the details a
    person needs to follow the session: why R&R asked (its analysis), every
    action with its arguments and the start of its result, the question of
    the assistant, or its answer when it did nothing."""
    s_request = shorten_text(request, N_MAX_LOG_REQUEST)
    ls_action = [f"`{name}` {'✗' if str(result).startswith('Error') else '✓'}" for name, _, result in l_action]
    if flag_question:
        ls_action.append("asks a question")
    s_action = ", ".join(ls_action) if ls_action else "no action"
    ls_out = [f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {session}.{n_request}: {s_request} → {s_action}"]
    if reason.strip():
        ls_out.append(f"  - why: {shorten_text(reason, N_MAX_LOG_DETAIL)}")
    for name, arguments, result in l_action:
        s_arguments = shorten_text(json.dumps(arguments, ensure_ascii=False, default=str), N_MAX_LOG_ARGUMENTS) \
            if arguments else ""
        ls_out.append(f"  - `{name}` {s_arguments}".rstrip() + f": {shorten_text(result, N_MAX_LOG_DETAIL)}")
    if reply_text.strip() and not l_action:  # a question of an action is its result above
        word = "question" if flag_question else "answer"
        ls_out.append(f"  - {word}: {shorten_text(reply_text, N_MAX_LOG_DETAIL)}")
    return "\n".join(ls_out)


def take_log_requests(log: str) -> list:
    """The lines of the requests of the log, without their details."""
    return [line for line in log.split("\n") if line.startswith("- ")]


def is_calculated(l_action: list) -> bool:
    """A calculation of the object succeeded."""
    return any(name in CALCULATION_ACTIONS and not str(result).startswith("Error") for name, _, result in l_action)


def form_figure_image(fig, alt: str) -> str:
    """Markdown image of a matplotlib figure inside the text (base64 PNG):
    the rcif file keeps it, no other file is needed."""
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=FIGURE_DPI, bbox_inches="tight")
    s_data = base64.b64encode(buffer.getvalue()).decode("ascii")
    alt = re.sub(r"[\[\]\n]", " ", alt).strip()
    return f"![{alt}](data:image/png;base64,{s_data})"


def take_experiments(cryspy_object) -> list:
    l_class = tuple(cls for cls in (getattr(cryspy, name, None) for name in EXPERIMENT_CLASSES)
                    if isinstance(cls, type))
    return [item for item in getattr(cryspy_object, "items", []) if isinstance(item, l_class)]


def form_figures_markdown(cryspy_object, n_max: int = N_MAX_FIGURES) -> str:
    """The first figure of CrysPy (plots()) of every experiment of the
    object as Markdown images; "" when there is none. Matplotlib makes
    them: call it in the thread of the window."""
    import matplotlib.pyplot as plt
    ls_image = []
    for item in take_experiments(cryspy_object):
        if len(ls_image) >= n_max:
            break
        try:
            l_fig_ax = [fig_ax for fig_ax in item.plots() if fig_ax is not None]
        except Exception:  # noqa: BLE001 - a figure that cannot be made is not shown
            continue
        if l_fig_ax:
            fig, ax = l_fig_ax[0]
            ax = ax[0] if isinstance(ax, (tuple, list)) else ax
            title = ax.get_title() if hasattr(ax, "get_title") else ""
            ls_image.append(form_figure_image(fig, f"{item.get_name()}: {title}".rstrip(": ")))
        for fig, _ in l_fig_ax:
            plt.close(fig)
    return "\n\n".join(ls_image)


def take_session_figures(cryspy_object, session: int) -> str:
    """The figures of the object at the end of a session of R&R with the
    line that says so; "" when there is none or matplotlib fails."""
    try:
        s_image = form_figures_markdown(cryspy_object)
    except Exception:  # noqa: BLE001 - the report is kept without the figures
        return ""
    if not s_image:
        return ""
    return f"*Figures of CrysPy at the end of the session {RR_LABEL} {session}.*\n\n{s_image}"
