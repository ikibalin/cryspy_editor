"""Mode Rock and Roll of the AI assistant (R@R in the chat), without Qt.

Two agents talk in the chat. The AI Assistant is the ordinary one: it does
the calculations, refinements and recipes it is asked for and answers
(Assistant.ask, as for a person). R@R takes the place of the person: it
reads every reply, analyses it, keeps its report (_report_md, its memory;
the assistant never reads it) and sends the next request, or the answer to
a question of the assistant, through the same chat. It stops when the
analysis is done, when nothing more is justified, after RR_MAX_REQUESTS
requests, or when the person presses Stop.

The window (ui_assistant) runs RockAndRoll.next_turn in a thread, shows
its request under "R@R:" and sends it to the assistant; the assistant works
on the object of the file, so History and Undo keep the state before every
request.
"""
import inspect
import time
from typing import Optional

from cryspy_editor.widgets.assistant_report import (
    RE_DATA_IMAGE,
    RR_LABEL,
    form_log_line,
    form_report,
    is_calculated,
    split_report,
    take_next_session,
    take_report_language,
)

MODE_NAME = "Rock and Roll"
RR_MAX_REQUESTS = 30  # requests of R@R in one session
N_MAX_MEMORY = 6000  # characters of the analysis of the report given to R@R
N_MAX_LOG_LINES = 15  # the last lines of the log given to R@R
N_MAX_REPLY = 4000  # characters of the reply of the assistant given to R@R
MAX_RR_TOKENS = 3000

RR_PROMPT = """You are R@R, a scientist who analyses the data and the model of the opened rcif
file in CrysPy Editor (Rock and Roll mode). You do not run calculations yourself: you work with the
AI Assistant of CrysPy Editor as a person does in its chat. It does what you ask (calculations,
refinements, recipes of its CookBook, information about the object and the methods) and replies; its
replies are your only source of facts. Nobody else answers you.

After every reply:
1. Analyse it: what it shows about the data and the model, what is uncertain, what to check next.
2. Keep your report: it is your memory between the requests and the sessions, and the person reads
   it. Add to it or rewrite it: results with their numbers (from the replies only), interpretation,
   uncertainties, next steps. The program keeps the log of your requests and the figures itself.
3. Ask the assistant the next request, or answer its question.

Ask one clear request at a time, in plain words, as a person types it (e.g. "What does the file
hold?", "Calculate the model and diagnose the fit.", "Refine the scale factor."). Look at the
object first, calculate it, judge the fit, then follow a recipe for the experiments or the steps
the results justify. When the assistant asks a question or asks to approve an action, answer it.
Never invent numbers and never claim what the replies do not show. Stop when the analysis is done,
when data or actions are missing for the next step, or when no further step is justified.

Respond with a JSON object only:
{{"analysis": "<what the last reply shows, a few sentences>",
 "report_add": "<Markdown added at the end of your report, or "">",
 "report": "<the whole new report, only when you rewrite it>",
 "request": "<the next request to the assistant, or the answer to its question>",
 "stop": "<why you stop; only when you stop>"}}
Write the analysis, the report and the requests in {language}."""

RR_START = "A new session of {mode} starts. Give your first request to the AI Assistant."
RR_LONG_MEMORY = ("Your report is longer than {n} characters, only its end is shown: rewrite it shorter "
                  "(key \"report\"), keeping the results and the conclusions.")
RR_QUESTION = ("The AI Assistant asks you a question and waits for the answer: give the answer in "
               "\"request\".")
RR_NO_REQUEST = f"{RR_LABEL} gave neither a request nor a reason to stop."
RR_LIMIT = f"The limit of {{n}} requests of {RR_LABEL} in one session is reached."


def take_json_object(text: str) -> Optional[dict]:
    from cryspy_editor.widgets.assistant import take_json_object as take
    return take(text)


class RockAndRoll:
    """One session of R@R: its report and its requests.

    model: the chat model (the same one as of the assistant); report_text:
    the report found in the file; remark: words of the person given to R@R
    for the whole session."""

    def __init__(self, model, report_text: str = "", remark: str = "", max_requests: int = RR_MAX_REQUESTS):
        self.model = model
        self.analysis, self.figures, self.log = split_report(report_text)
        self.session = take_next_session(report_text)
        self.language = take_report_language(self.analysis)
        self.remark = remark.strip()
        self.max_requests = max_requests
        self.n_request = 0
        self.request = ""
        self.flag_calculated = False

    def report_text(self) -> str:
        return form_report(self.analysis, self.figures, self.log)

    def add_log_line(self, line: str):
        self.log = f"{self.log}\n{line}".strip()

    def form_messages(self, reply: Optional[dict]) -> list:
        """The prompt of R@R: its report (without the data of images), the
        end of the log, the remark of the person and the last reply."""
        memory = RE_DATA_IMAGE.sub(r"![\1](image)", self.analysis).strip()
        ls_out = []
        if len(memory) > N_MAX_MEMORY:
            ls_out.append(RR_LONG_MEMORY.format(n=N_MAX_MEMORY))
            memory = "..." + memory[len(memory) - N_MAX_MEMORY:]
        ls_out.append(f"Your report:\n{memory or '(empty: this is the first analysis of this file)'}")
        l_log = self.log.split("\n")[-N_MAX_LOG_LINES:] if self.log else []
        ls_out.append("The log of your requests:\n" + ("\n".join(l_log) if l_log else "(empty)"))
        if self.remark:
            ls_out.append(f"Remark of the person for this session: {self.remark}")
        if reply is None:
            ls_out.append(RR_START.format(mode=MODE_NAME))
        else:
            s_reply = str(reply.get("text", "")).strip()
            if len(s_reply) > N_MAX_REPLY:
                s_reply = s_reply[:N_MAX_REPLY] + "\n..."
            ls_out.append(f"Your request: {self.request}\n\nReply of the AI Assistant:\n{s_reply}")
            if reply.get("question"):
                l_option = reply.get("answer_options") or []
                s_option = f" Possible answers: {', '.join(l_option)}." if l_option else ""
                ls_out.append(f"{RR_QUESTION}{s_option}")
        ls_out.append(f"Request {self.n_request + 1} of at most {self.max_requests} in this session.")
        return [{"role": "system", "content": RR_PROMPT.format(language=self.language)},
                {"role": "user", "content": "\n\n".join(ls_out)}]

    def chat(self, messages: list) -> str:
        kwargs = {"flag_json": True}
        try:
            l_parameter = inspect.signature(self.model.chat).parameters
        except (TypeError, ValueError):
            l_parameter = {}
        if "max_tokens" in l_parameter:
            kwargs["max_tokens"] = MAX_RR_TOKENS
        return str(self.model.chat(messages, **kwargs))

    def next_turn(self, reply: Optional[dict] = None) -> dict:
        """R@R reads the reply of the assistant (None at the start of the
        session), changes its report and gives {"request": the next request
        or the answer to the question of the assistant, "stop": the reason
        to stop (then "request" is None), "analysis": its analysis}."""
        if self.n_request >= self.max_requests:
            return {"request": None, "stop": RR_LIMIT.format(n=self.max_requests), "analysis": ""}
        d_turn = take_json_object(self.chat(self.form_messages(reply))) or {}
        report = str(d_turn.get("report") or "").strip()
        if report:
            self.analysis = split_report(report)[0]  # the parts of the program stay its own
        report_add = str(d_turn.get("report_add") or "").strip()
        if report_add:
            self.analysis = f"{self.analysis}\n\n{split_report(report_add)[0]}".strip()
        analysis = str(d_turn.get("analysis") or "").strip()
        stop = str(d_turn.get("stop") or "").strip()
        request = str(d_turn.get("request") or "").strip()
        if not stop and not request:
            stop = RR_NO_REQUEST
        if stop:
            return {"request": None, "stop": stop, "analysis": analysis}
        self.n_request += 1
        self.request = request
        return {"request": request, "stop": None, "analysis": analysis}

    def add_reply(self, reply: dict):
        """The log line of the last request, from the actions in the reply
        of the assistant (Assistant.ask)."""
        l_action = list(reply.get("actions", []))
        self.flag_calculated = self.flag_calculated or is_calculated(l_action)
        self.add_log_line(form_log_line(self.session, self.n_request, self.request, l_action,
                                        bool(reply.get("question"))))

    def set_figures(self, figures: str):
        """The figures of the end of this session replace those of an
        earlier one (the file keeps the images of the last session only)."""
        if figures:
            self.figures = figures

    def finish(self, reason: str):
        self.add_log_line(f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {self.session}.{self.n_request}: "
                          f"stopped: {' '.join(reason.split())}")
