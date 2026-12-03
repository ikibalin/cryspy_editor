"""Report of the mode R@R of the AI assistant, without Qt.

The report is the Markdown item _report_md of the rcif file (class
ReportMd of CrysPy): one growing report per file, kept in the object in
memory and saved with the file by the user. Every session of R@R adds a
section "## R@R <number>"; the facts (actions, arguments, results) are
written by the program from the results of CrysPy, the interpretation by
the model. The View tab of CrysPy Editor shows the report as html.

The labels of the report are in the language of the report found in the
file (one short call of the model translates them); a new report is in
English. The old text of the report is never changed, except its images:
when a session adds figures, those of the earlier sessions are replaced
by their titles, so the file keeps the images of the last one only.
"""
import base64
import inspect
import io
import json
import re
import time
from typing import Callable, Optional

import cryspy

from cryspy_editor.widgets.assistant_language import is_english

REPORT_NAME = "report_md"  # get_name() of the item _report_md in the object
RR_LABEL = "R@R"
RE_SESSION = re.compile(r"^##\s+R@R\s+(\d+)\b", re.MULTILINE)
RE_DATA_IMAGE = re.compile(r"!\[([^\]]*)\]\(data:[^)]*\)")
RE_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
RE_HEADING = re.compile(r"^(#{1,6})(?=\s)", re.MULTILINE)
# "### Step 3: `action {...}`" in any language of the labels (SessionReport.add_step)
RE_STEP_HEADING = re.compile(r"^###\s.*\d+:\s`")

# the words of the report written by the program; a report in another
# language gets them translated by the model (take_report_labels)
LABELS = {
    "title": "Analysis report",
    "intro": "Written by the AI assistant of CrysPy Editor in the mode R@R.",
    "copy": ("The actions were done on a copy of the model: the model of the file is not changed by them. "
             "The report is saved with the file."),
    "remark": "Remark of the user",
    "step": "Step",
    "reason": "Reason",
    "result": "Result",
    "conclusion": "Conclusion",
    "stop": "Why the analysis stopped",
    "in_progress": "in progress",
    "figures": "Figures",
    "figures_note": "Figures of CrysPy for the working copy of the model at the end of this session.",
}
N_MAX_RESULT_LINES = 15  # lines of the result of an action in the report
N_MAX_RESULT = 1500  # characters of the result of an action in the report
N_MAX_SAMPLE = 1500  # characters of the report read to find its language
# characters of the report given to the model: the earlier sessions without
# their steps, the last one in full; a local model has a small context
N_MAX_REPORT_CONTEXT = 8000
STEPS_LEFT_OUT = "*({n} steps of this session are left out here.)*"
CONTEXT_CUT = "*(The start of the report is left out here.)*"

FIGURE_DPI = 72  # small images: they are kept inside the rcif file (20-60 kB each in base64)
FIGURE_DROPPED = r"*[\1]*"  # an image of an earlier session: its title only
N_MAX_FIGURES = 4
EXPERIMENT_CLASSES = ("Pd", "Pd2d", "TOF", "Diffrn")  # data blocks of the experiments (cryspy)
# actions after which the working copy has calculated data worth a figure
CALCULATION_ACTIONS = ("calculate", "refine", "refine_one_by_one", "profile_matching", "undo_refinement")

LABELS_PROMPT = """The JSON object below has the labels of a report. Translate its values into
the language of the report text after it (keep them unchanged when the report is in English)
and add the key "language" with the English name of that language. Reply with the JSON object only."""
MAX_LABELS_TOKENS = 600


def is_report_supported() -> bool:
    """CrysPy knows the item _report_md (ReportMd, newer than 0.21)."""
    try:
        return isinstance(cryspy.ReportMd, type)
    except AttributeError:
        return False


def take_report_text(cryspy_object) -> str:
    """The Markdown of _report_md of the object; "" when there is none."""
    item = None if cryspy_object is None else cryspy_object[REPORT_NAME]
    if item is None or not item.is_attribute("md") or item.md is None:
        return ""
    return str(item.md)


def set_report_text(cryspy_object, text: str) -> bool:
    """Write the report into _report_md of the object (in memory: the file
    is saved by the user); False when CrysPy has no ReportMd."""
    item = cryspy_object[REPORT_NAME]
    if item is not None:
        item.md = text
        return True
    if not is_report_supported():
        return False
    cryspy_object.add_items([cryspy.ReportMd(md=text)])
    return True


def remove_report(cryspy_object):
    """The working copy has no report: the model does not read or change
    it through the actions (the report is given in the request)."""
    cryspy_object.items[:] = [item for item in cryspy_object.items if item.get_name() != REPORT_NAME]


def take_next_session(text: str) -> int:
    """Number of the next session: one more than the last '## R@R <n>'."""
    return max([int(number) for number in RE_SESSION.findall(text)] + [0]) + 1


def take_report_sample(text: str) -> str:
    """The words of the report without code blocks and images (results of
    CrysPy in English, data of images) to find its language."""
    text = RE_DATA_IMAGE.sub(r"\1", RE_CODE_BLOCK.sub("", text))
    return text.strip()[:N_MAX_SAMPLE]


def take_report_labels(model, text: str) -> tuple:
    """(labels, language) of the report: English for a new or an English
    report, otherwise translated by the model in one short call (English
    when the model fails)."""
    sample = take_report_sample(text)
    if sample == "" or is_english(sample) or model is None:
        return dict(LABELS), "English"
    messages = [{"role": "system", "content": LABELS_PROMPT},
                {"role": "user", "content": f"{json.dumps(LABELS, ensure_ascii=False)}\n\nReport:\n{sample}"}]
    kwargs = {"flag_json": True}
    try:
        l_parameter = inspect.signature(model.chat).parameters
    except (TypeError, ValueError):
        l_parameter = {}
    if "flag_think" in l_parameter:
        kwargs["flag_think"] = False
    if "max_tokens" in l_parameter:
        kwargs["max_tokens"] = MAX_LABELS_TOKENS
    try:
        reply = str(model.chat(messages, **kwargs))
    except Exception:  # noqa: BLE001 - any failure of the model: English labels
        return dict(LABELS), "English"
    from cryspy_editor.widgets.assistant import take_json_object
    d_reply = take_json_object(reply) or {}
    labels = {key: str(d_reply[key]) if isinstance(d_reply.get(key), str) and d_reply[key].strip() else value
              for key, value in LABELS.items()}
    language = str(d_reply.get("language", "") or "").strip() or "the language of the report"
    return labels, language


def drop_steps(text: str) -> str:
    """The section of a session without its steps (heading, reason and
    result of every action): what stays is the remark, the conclusion and
    the reason of the stop."""
    ls_out, n_step = [], 0
    flag_step, flag_code = False, False
    for line in text.split("\n"):
        if flag_step and line.startswith("```"):
            flag_code = not flag_code
        if flag_code:
            continue
        if RE_STEP_HEADING.match(line):
            flag_step, n_step = True, n_step + 1
            continue
        if flag_step and line.startswith(("## ", "### ")):
            flag_step = False
            ls_out.extend([STEPS_LEFT_OUT.format(n=n_step), ""])
        if not flag_step:
            ls_out.append(line)
    if flag_step:
        ls_out.extend(["", STEPS_LEFT_OUT.format(n=n_step)])
    return "\n".join(ls_out)


def form_report_context(text: str, n_max: int = N_MAX_REPORT_CONTEXT) -> str:
    """The report for the model, without the data of its images; "" for no
    report. The earlier sessions are given without their steps, the last
    one in full; when it is still longer than n_max characters, the last
    session loses its steps too, and then the start of the report."""
    text = RE_DATA_IMAGE.sub(r"![\1](image)", text).strip()
    l_start = [match.start() for match in RE_SESSION.finditer(text)]
    if not l_start:
        l_part = [text]
    else:
        l_part = [text[:l_start[0]]] + [text[start:stop] for start, stop in zip(l_start, l_start[1:] + [len(text)])]
        l_part = [l_part[0]] + [drop_steps(part) for part in l_part[1:-1]] + [l_part[-1]]
    context = "".join(l_part).strip()
    if len(context) > n_max and len(l_part) > 1:
        context = "".join(l_part[:-1] + [drop_steps(l_part[-1])]).strip()
    if len(context) > n_max:
        context = f"{CONTEXT_CUT}\n\n{context[len(context) - n_max:]}"
    return context


def demote_headings(text: str, n_level: int = 2) -> str:
    """Headings of a text of the model put n_level levels lower (at most
    '######'): its '## Results' must not look like a session '## R@R'."""
    return RE_HEADING.sub(lambda match: "#" * min(6, len(match.group(1)) + n_level), text)


def form_result_block(result: str) -> str:
    """The start of the result of an action as a code block (the text of
    CrysPy as it is; a fence in it would end the block)."""
    l_line = str(result).replace("```", "'''").strip().split("\n")
    s_result = "\n".join(l_line[:N_MAX_RESULT_LINES])
    if len(s_result) > N_MAX_RESULT:
        s_result = s_result[:N_MAX_RESULT]
    if len(l_line) > N_MAX_RESULT_LINES or len(s_result) == N_MAX_RESULT:
        s_result += "\n..."
    return f"```text\n{s_result}\n```"


class SessionReport:
    """The section of one session of R@R, added to the report found in the
    file; write(text) puts the whole report into the object after every
    step, so the report grows as the work goes."""

    def __init__(self, text_before: str, labels: dict, write: Callable[[str], bool], remark: str = ""):
        self.labels = labels
        self.write = write
        self.number = take_next_session(text_before)
        text_before = text_before.rstrip()
        if text_before == "":  # a new report, in English
            text_before = f"# {labels['title']}\n\n*{labels['intro']}*"
        self.text_before = text_before
        self.date = time.strftime("%Y-%m-%d %H:%M")
        self.remark = remark.strip()
        self.l_entry = []
        self.n_step = 0
        self.conclusion = None
        self.stop = None
        self.figures = ""

    def form_text(self) -> str:
        labels = self.labels
        s_state = "" if self.stop is not None else f" ({labels['in_progress']})"
        ls_out = [self.text_before, "", f"## {RR_LABEL} {self.number} · {self.date}{s_state}", "",
                  f"*{labels['copy']}*"]
        if self.remark:
            ls_out.extend(["", f"**{labels['remark']}:** {self.remark}"])
        ls_out.extend(self.l_entry)
        if self.conclusion is not None:
            ls_out.extend(["", f"### {labels['conclusion']}", "", demote_headings(self.conclusion.strip())])
        if self.stop is not None:
            ls_out.extend(["", f"**{labels['stop']}:** {self.stop.strip()}"])
        if self.figures:
            ls_out.extend(["", self.figures])
        return "\n".join(ls_out).rstrip() + "\n"

    def add_step(self, thought: str, action: str, arguments: dict, result: str) -> bool:
        """One action with its arguments and result; the report is written."""
        labels = self.labels
        self.n_step += 1
        s_argument = json.dumps(arguments, ensure_ascii=False, default=str) if arguments else "{}"
        s_reason = f"**{labels['reason']}:** {thought.strip()}\n\n" if thought.strip() else ""
        self.l_entry.append(f"\n### {labels['step']} {self.n_step}: `{action} {s_argument}`\n\n"
                            f"{s_reason}**{labels['result']}:**\n\n{form_result_block(result)}")
        return self.write(self.form_text())

    def finish(self, conclusion: str, stop: str) -> bool:
        self.conclusion = conclusion
        self.stop = stop
        return self.write(self.form_text())

    def add_figures(self, figures: str) -> bool:
        """The images of the figures made at the end of the session; the
        images of the earlier sessions are replaced by their titles (the
        rcif file keeps the images of the last session only)."""
        self.figures = figures
        self.text_before = drop_images(self.text_before)
        return self.write(self.form_text())


def drop_images(text: str) -> str:
    """Markdown images with data in the text replaced by their titles."""
    return RE_DATA_IMAGE.sub(FIGURE_DROPPED, text)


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


def form_figures_markdown(cryspy_object, labels: dict, n_max: int = N_MAX_FIGURES) -> str:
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
    if not ls_image:
        return ""
    return "\n\n".join([f"### {labels['figures']}", f"*{labels['figures_note']}*"] + ls_image)


def is_calculated(l_step: list) -> bool:
    """A calculation of the working copy succeeded in the session."""
    return any(action in CALCULATION_ACTIONS and not str(result).startswith("Error")
               for _, action, _, result in l_step)


def take_session_figures(cryspy_object, labels: dict) -> Optional[str]:
    """form_figures_markdown, or None when matplotlib fails."""
    try:
        return form_figures_markdown(cryspy_object, labels)
    except Exception:  # noqa: BLE001 - the report is kept without the figures
        return None


def add_session_figures(d_rock_and_roll: dict) -> bool:
    """The figures of the working copy at the end of a session of R@R
    (d_rock_and_roll: "rock_and_roll" of the reply of
    Assistant.ask_rock_and_roll) added to its section of the report; only
    when the copy was calculated in the session. Call it in the thread of
    the window (matplotlib). True when figures were added."""
    if not d_rock_and_roll.get("flag_calculated", False):
        return False
    session = d_rock_and_roll["session"]
    figures = take_session_figures(d_rock_and_roll["working_object"], session.labels)
    if not figures:
        return False
    return session.add_figures(figures)
