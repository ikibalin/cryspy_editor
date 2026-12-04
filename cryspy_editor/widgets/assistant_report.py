"""Report of the mode Rock and Roll (R@R in the chat), without Qt.

The report is the Markdown item _report_md of the rcif file (class
ReportMd of CrysPy): one growing report per file, kept in the object in
memory and saved with the file by the user. It is the memory of R@R, the
agent that plays the person in Rock and Roll; the AI Assistant never reads
it. It has three parts:

- the analysis, written and rewritten by R@R as it wants;
- "## Figures of R@R": the figures of CrysPy at the end of the last session
  that calculated (images inside the file, 20-60 kB each), by the program;
- "## Log of R@R": one line per request of R@R with the actions the
  assistant really did, by the program, so that the report never claims
  an action that was not done;
- "## Book of complaints and suggestions": the complaints of R@R about the
  replies of the assistant and of the assistant about CrysPy, by the
  program from their replies (assistant_complaints), for the developers.

The View tab of CrysPy Editor shows the report as html.
"""
import base64
import io
import re
import time

import cryspy

from cryspy_editor.widgets.assistant_language import is_english

REPORT_NAME = "report_md"  # get_name() of the item _report_md in the object
RR_LABEL = "R@R"  # Rock and Roll in the chat and in the report
FIGURES_HEADING = f"## Figures of {RR_LABEL}"
LOG_HEADING = f"## Log of {RR_LABEL}"
COMPLAINTS_HEADING = "## Book of complaints and suggestions"
L_PART_HEADING = (COMPLAINTS_HEADING, FIGURES_HEADING, LOG_HEADING)  # the parts of the program, in this order
RE_PART_HEADING = re.compile(rf"^(?:{'|'.join(re.escape(heading) for heading in L_PART_HEADING)})[ \t]*$",
                             re.MULTILINE)
RE_DATA_IMAGE = re.compile(r"!\[([^\]]*)\]\(data:[^)]*\)")
RE_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
# "R@R 3.2:" in the log (session 3, request 2) and "## R@R 3" of older reports
RE_SESSION = re.compile(r"(?:^##\s+R@R\s+(\d+)\b|\bR@R (\d+)\.\d+:)", re.MULTILINE)
N_MAX_SAMPLE = 1500  # characters of the report read to find its language
N_MAX_LOG_REQUEST = 200  # characters of a request in the log

FIGURE_DPI = 72  # small images: they are kept inside the rcif file (20-60 kB each in base64)
N_MAX_FIGURES = 4
EXPERIMENT_CLASSES = ("Pd", "Pd2d", "TOF", "Diffrn")  # data blocks of the experiments (cryspy)
# actions after which the object has calculated data worth a figure
CALCULATION_ACTIONS = ("calculate", "refine", "refine_one_by_one", "profile_matching", "undo_refinement")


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


def split_report(text: str) -> tuple:
    """(analysis, figures, log) of the report: the text of R@R and the
    bodies of the parts "## Figures of R@R" and "## Log of R@R" written by
    the program (without their headings); take_report_complaints gives the
    part of the complaints."""
    d_part = split_report_parts(text)
    return tuple(d_part.get(key, "") for key in ("", FIGURES_HEADING, LOG_HEADING))


def take_report_complaints(text: str) -> str:
    """The body of the part "## Book of complaints and suggestions"."""
    return split_report_parts(text).get(COMPLAINTS_HEADING, "")


def split_report_parts(text: str) -> dict:
    """{heading of a part of the program (L_PART_HEADING) or "" for the text
    of R@R: its body}."""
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


def form_report(analysis: str, figures: str, log: str, complaints: str = "") -> str:
    """The report from its parts (split_report, take_report_complaints)."""
    ls_out = [analysis.strip()] if analysis.strip() else []
    if complaints.strip():
        ls_out.append(f"{COMPLAINTS_HEADING}\n\n{complaints.strip()}")
    if figures.strip():
        ls_out.append(f"{FIGURES_HEADING}\n\n{figures.strip()}")
    if log.strip():
        ls_out.append(f"{LOG_HEADING}\n\n{log.strip()}")
    return "\n\n".join(ls_out) + "\n" if ls_out else ""


def take_next_session(text: str) -> int:
    """Number of the next session of R@R: one more than the last one in
    the log ("R@R 3.2:") or in an older report ("## R@R 3")."""
    l_number = [int(first or second) for first, second in RE_SESSION.findall(text)]
    return max(l_number + [0]) + 1


def take_report_language(text: str) -> str:
    """English for a new or an English report; otherwise R@R is asked to
    keep the language of the report."""
    sample = RE_DATA_IMAGE.sub(r"\1", RE_CODE_BLOCK.sub("", text)).strip()[:N_MAX_SAMPLE]
    return "English" if sample == "" or is_english(sample) else "the language of the report"


def form_log_line(session: int, n_request: int, request: str, l_action: list, flag_question: bool) -> str:
    """One line of the log: the request of R@R and the actions the
    assistant did for it (✓ done, ✗ error), from the reply of the
    assistant, not from the words of a model."""
    s_request = " ".join(str(request).split())
    if len(s_request) > N_MAX_LOG_REQUEST:
        s_request = s_request[:N_MAX_LOG_REQUEST - 3] + "..."
    ls_action = [f"`{name}` {'✗' if str(result).startswith('Error') else '✓'}" for name, _, result in l_action]
    if flag_question:
        ls_action.append("asks a question")
    s_action = ", ".join(ls_action) if ls_action else "no action"
    return f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {session}.{n_request}: {s_request} → {s_action}"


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
    """The figures of the object at the end of a session of R@R with the
    line that says so; "" when there is none or matplotlib fails."""
    try:
        s_image = form_figures_markdown(cryspy_object)
    except Exception:  # noqa: BLE001 - the report is kept without the figures
        return ""
    if not s_image:
        return ""
    return f"*Figures of CrysPy at the end of the session {RR_LABEL} {session}.*\n\n{s_image}"
