"""Mode Rock and Roll of the AI assistant (R&R in the chat), without Qt.

Two agents talk in the chat. The AI Assistant is the ordinary one: it does
the calculations, refinements and recipes it is asked for and answers
(Assistant.ask, as for a person). R&R takes the place of the person: it
reads every reply, analyses it, keeps its report (_report_md, its memory;
the assistant never reads it) and sends the next request, or the answer to
a question of the assistant, through the same chat. It stops when the
analysis is done, when nothing more is justified, after RR_MAX_REQUESTS
requests, or when the person presses Stop.

The window (ui_assistant) runs RockAndRoll.next_turn in a thread, shows
its request under "R&R:" and sends it to the assistant; the assistant works
on the object of the file, so History and Undo keep the state before every
request.
"""
import inspect
import re
import time
from typing import Optional

from cryspy_editor.widgets.assistant_complaints import (
    SOURCE_ASSISTANT,
    ComplaintsBook,
    form_complaint_details,
    form_context,
    is_collecting_complaints,
    take_complaint,
)
from cryspy_editor.widgets.assistant_report import (
    RE_DATA_IMAGE,
    RR_LABEL,
    add_model_choice,
    add_model_row,
    form_log_line,
    form_report,
    is_calculated,
    split_report,
    take_log_requests,
    take_next_session,
    take_report_complaints,
    take_report_language,
    take_report_models,
    take_report_plan,
    take_report_state,
)

MODE_NAME = "Rock and Roll"
RR_MAX_REQUESTS = 30  # requests of R&R in one session
N_MAX_MEMORY = 6000  # characters of the analysis of the report given to R&R
N_MAX_LOG_LINES = 15  # the last lines of the log given to R&R
N_MAX_REPLY = 4000  # characters of the reply of the assistant given to R&R
MAX_RR_TOKENS = 3000

RR_PROMPT = """You are R&R, a scientist who analyses the data and the model of the opened rcif
file in CrysPy Editor (Rock and Roll mode). You do not run calculations yourself: you work with the
AI Assistant of CrysPy Editor as a person does in its chat. It does what you ask (calculations,
refinements, recipes of its CookBook, information about the object and the methods) and replies; its
replies are your only source of facts. Nobody else answers you.

The person may give a goal for the session (write a report of the current analysis, find the
magnetic structure from the data, check the extinction, ...). Then the goal decides what you analyse
and in which order, your report is written for it, and you stop when it is reached or cannot be.
Without a goal, analyse the data and the model as far as the results justify.
A goal that is a text (a report, a text for a publication, a summary of the analysis) is written by you
in your report (key "report"), from the facts and numbers the assistant gives: ask it only for them
(the model, the experiments, the agreement factors, the magnetic structure), never to write the text.

You know nothing about the file until the assistant tells you, and you never need to: the assistant
reads the file for you. Missing information is never a reason to stop, it is the next request: ask
the assistant what the file holds, what the fit shows, which recipe fits, what a parameter means.

{assistant}

After every reply:
1. Analyse it: what it shows about the data and the model, what is uncertain, what to check next.
2. Keep your report: it is your memory between the requests and the sessions, and the person reads
   it. Add only what is new: results with their numbers (from the replies only), interpretation,
   uncertainties, decisions; "" when the reply brings nothing new. Never repeat the status or the
   next step at every request: rewrite the report instead. The program keeps the log of your
   requests and the figures itself.
3. Keep your plan (key "plan", the whole plan): the steps of the analysis as a Markdown checklist,
   "- [x] <step done> (<its result>)" and "- [ ] <step to do>". Write it with your first request, mark a
   step done when its reply came, and rewrite the steps to come when the results change them (a model
   that fails, a check that is needed). The plan is given back to you at every request and the person
   reads it in the report: follow it, so that no step is forgotten; leave the key out when it does not
   change.
4. Ask the assistant the next request, or answer its question.

Ask one clear request at a time, as a person types it, in plain words ("What does the file hold?",
"Calculate the model and diagnose the fit.", "Find the propagation vectors.", "Refine the scale
factor."). A command with '@' is only one of the requests proposed for the file or a recipe of the
lists below, written exactly so and alone ("@summarize_object", "@magnetic_structure_k"); a
procedure, a method or an action you read about is asked in plain words, never as '@name', and a
question never follows a command.

Work as a crystallographer does:
1. Know the data before the model: ask what every experiment measured (kinds, reflections, fractional
   indices of satellites, temperature, field) and which crystal (phase) describes it.
2. Calculate the model and diagnose the fit of every experiment separately. Judge it by chi_sq/n and
   R_F2 together (R_F2 is of single crystals: a powder pattern has chi_sq/n only, do not ask for it): chi_sq/n depends on the sigmas of the data, so a high chi_sq/n with a low R_F2 (SIGMA)
   means sigmas too small after the data reduction (check the integration of the worst reflections),
   not a wrong model. An experiment the
   model gives no intensity (R_F2 = 1, NO_INTENSITY: e.g. magnetic satellites without a magnetic
   structure) cannot be refined: find and add what the model lacks before refining anything there.
3. Refine step by step what the results justify, and judge every step by chi_sq/n (and R_F2 of single
   crystals) of every experiment; a step that changes nothing is undone and not repeated. A parameter given a start value
   (a guess, as an extinction radius) is refined first, alone or with the scale, before other ones. When a refinement of several
   parameters improves the fit but gives high correlations or unphysical values, do not just undo it:
   ask to refine them one by one (refine_one_by_one) and keep what improves the fit. An unphysical
   value with a good fit is a finding to judge (a negative B_iso may point to an absorption or an
   extinction not corrected), not only an error. Numbers of a table of tested
   models (a ranking) belong to refined copies: the model of the file has them only when its own
   calculation gives them, so judge it by diagnose_fit after the model is added.
4. A reply that names steps of a recipe not done means the work stopped before them: ask for them.
5. When the data allow more than one model, try them and choose by the results (the polarized signal of
   a paramagnet: a susceptibility tensor first when all the data were measured at one temperature and
   field, a g-tensor or crystal field parameters when at several; two magnetic structures; with and
   without an extinction; with and without the magnetic part of an atom in doubt, as one with a negative
   susceptibility or an ion without a moment by the charge balance: keep the model without it when its
   chi_sq/n is not significantly worse, otherwise keep both atoms and say why). Write the models to try
   in your plan. Save the model of the file when the
   steps of one model are done: "save_model": {{"name": "<short name>", "why": "<what the model is>"}}
   (the program keeps it in History with chi_sq/n of every experiment, also save the start to try the
   next model from it); "restore_model": "<name>" brings a model saved in this session back before your
   request. At the end choose: "choose_model": {{"name": "<name>", "why": "<your motivation: chi_sq/n
   of the experiments, the number of parameters, the physical sense>"}}; the program brings it back and
   writes the models tried and your choice into the report.
A recipe runs many steps on all the experiments it is for: use it only when its goal is yours and
the model can describe these experiments; otherwise ask for the single steps.
When a reply does not answer your request, do not repeat it: name the action ("Calculate the model.",
"Diagnose the fit.") or ask in other words. When the assistant asks a question or asks to approve
an action, answer it. Never invent numbers and never claim what the replies do not show: a parameter
is refined only when a reply lists it under "Refined parameters" (the others kept their values), and
chi_sq/n belongs to the calculation that gave it (a profile matching or a Rietveld model). At the end of
the session the program writes the state of the model into the report (the experiments with chi_sq/n,
the crystals, the profile, the parameters marked for refinement): write the reasoning and the
conclusions, not tables of these numbers. Stop when
the analysis is done, when data or actions are missing for the next step, or when no further step
is justified.

Respond with one JSON object only, in one of two forms. To go on (almost always):
{{"analysis": "<what the last reply shows, a few sentences>",
 "report_add": "<Markdown added at the end of your report, or "">",
 "request": "<the next request to the assistant, or the answer to its question>"}}
To end the analysis, "stop" instead of "request" (then nothing is asked):
{{"analysis": "...", "report_add": "...", "stop": "<why the analysis ends>"}}
Add "report": "<the whole new report>" only when you rewrite your report, "plan": "<the whole plan>"
when it changes, and "save_model", "restore_model" or "choose_model" (point 5 of the work) only to keep,
bring back or choose a model.{complaint}
Write the analysis, the report and the requests in {language}."""

# when the person keeps the book of complaints (assistant_complaints)
RR_COMPLAINT = """
Add "complaint": "<text>" only when the last reply of the AI Assistant did not serve your request: it did
not answer it, did something else, gave an error, needed the request again or in other words, or its
reply was unclear. Say what you asked, what it did and what you expected; the program adds the actions that
failed with their errors, the question of the assistant your request answered and the data blocks with
their classes, so name the cause you see rather than repeat them. The complaints go to the book of
complaints and suggestions of your report and to the developers of CrysPy; leave the key out when the
reply was good. A complaint of the assistant itself about CrysPy is in its reply ("Complaint to the
developers of CrysPy") and is kept by the program."""
RR_START = ("A new session of {mode} starts. Give your first request to the AI Assistant: with an empty "
            "report, learn first what the experiments of the file measured and what the model holds.")
RR_NO_MODEL = ("The program: no model \"{name}\" was saved in this session, so it is not brought back; "
               "saved: {names}.")
RR_MODEL_FAILED = "The program: the model \"{name}\" could not be {action}: {reason}."
RR_NO_PLAN = ("You have no plan yet: write it with this request (key \"plan\"), the steps you see now; you "
              "will rewrite it when the replies show more.")
RR_NO_STOP_AT_START = (f"You stopped before your first request. {RR_LABEL} never stops before it asks the "
                       "assistant: what you do not know about the file is your first request. Give it now.")
# what the person sees of the assistant before the first request (form_assistant_guide)
RR_ASSISTANT = """What the AI Assistant can do, as the person sees it in the chat:
- It reads the opened file and CrysPy: it describes the data blocks and the experiments, calculates the
  model, diagnoses the fit, lists, sets and refines parameters, shows items, adds atoms and items, and
  answers questions about the methods (help of CrysPy, knowledge base, documents of the person).
- '@<recipe>' runs a recipe of its CookBook step by step; 'What can you do?' lists all its actions."""
RR_LONG_MEMORY = ("Your report is longer than {n} characters, only its end is shown: rewrite it shorter "
                  "(key \"report\"), keeping the results and the conclusions.")
RR_QUESTION = ("The AI Assistant asks you this question in the middle of its work on your request "
               "\"{task}\" and waits for the answer: give the answer itself in \"request\" (yes, no, a "
               "value or one of the possible answers), never a new request; the work then goes on. The "
               "assistant asks again for every action that needs the value, so a question you have answered "
               "before is answered again. A question with a proposal of CrysPy (\"Am I right that ... is X?\": "
               "a value found from the data or the knowledge base, as k from the satellites or the magnetic "
               "atoms of the magnetic element) is answered \"yes\" unless the replies show another value. "
               "A value or a fact the replies do not give and you cannot know (the size of the crystal, a "
               "condition of the experiment, a resolution measured on a standard) is never guessed: say so "
               "in the answer, \"not known\" or \"not sure\", or pick the possible answer that says it "
               "(\"No\" to \"Is ... known?\"), so that the assistant goes on without it. Never answer "
               "\"cancel\": it stops the work on your request, it does not tell that a value is not known.")
RR_ANSWER_ONLY = ("A command (@...) is not an answer to the question of the assistant: it is still working on "
                  "your request. Answer the question itself in \"request\" (\"not known\" when you do not "
                  "know the answer).")
RR_NO_CANCEL = ("\"cancel\" stops the work on your request: it is not an answer to the question of the "
                "assistant. Answer the question itself: the value, one of the possible answers, or \"not "
                "known\" / \"not sure\" (or the possible answer that says it) when the replies do not give it.")
ANSWERS_CANCEL = ("cancel", "stop", "отмена")  # answers of R&R to a question that stop the work (once refused)
RR_REPEATED = ("You sent this request before in this session and the reply is above: do not send it "
               "again. Use what the replies gave, ask for something else (another action, another "
               "experiment) or stop.")
N_MAX_REPEATED = 5  # the last requests of R&R compared with a new one
MODEL_KEYS = ("save_model", "restore_model", "choose_model")
# a request that asks the assistant to keep the model under a name, or to bring back or choose a
# model of the session by its name: the program does it from the keys of the turn (once refused)
RE_SAVE_MODEL_REQUEST = re.compile(r"\b(save|keep|store)\b[^.;]*?\bmodel\b[^.;]*?\b(as|named|called)\b")
RE_RESTORE_MODEL_REQUEST = re.compile(r"\b(restore|bring back|go back to|return to|choose|select|switch to)\b")
RR_MODEL_BY_KEY = ("The AI Assistant cannot save, bring back or choose the models of your session: the program "
                   "does it from your keys \"save_model\", \"restore_model\" and \"choose_model\" of this turn. "
                   "Give the key, and in \"request\" only the work of the assistant.")
RR_NO_REQUEST = f"{RR_LABEL} gave neither a request nor a reason to stop."
# once in a turn: an answer that is not the JSON object of the format (cut at the
# limit of the tokens, or text) does not end the session
RR_NO_FORMAT = ("Your answer is not one JSON object with \"request\" or \"stop\": it may have been cut. Answer "
                "again in the format, with a short \"analysis\" and \"report_add\" (\"\" when nothing is new).")
RR_LIMIT = f"The limit of {{n}} requests of {RR_LABEL} in one session is reached."


def asks_model_action(request: str, l_model: list) -> bool:
    """The request asks the AI Assistant to save the model under a name
    ("Save the current model as 'chi11_iso'"), or to bring back or choose
    a model saved in the session (l_model) by its name."""
    text = " ".join(request.lower().split())
    if RE_SAVE_MODEL_REQUEST.search(text):
        return True
    return RE_RESTORE_MODEL_REQUEST.search(text) is not None and any(
        name.lower() in text for name in l_model if name)


def is_cancel(answer: str) -> bool:
    """An answer to a question of the assistant that stops its work
    ("cancel", "Cancel."), not one that says a value is not known."""
    return " ".join(answer.lower().split()).strip(" .!\"'") in ANSWERS_CANCEL


def take_json_object(text: str) -> Optional[dict]:
    from cryspy_editor.widgets.assistant import take_json_object as take
    return take(text)



def form_assistant_guide(cryspy_object) -> str:
    """What R&R knows of the assistant before its first request, as the
    person sees it in the chat: what the assistant does, the requests
    proposed for this file (the buttons of an empty chat) and the recipes
    of the CookBook (the start of the answer to 'What can you do?')."""
    from cryspy_editor.widgets.assistant_commands import take_recipes
    from cryspy_editor.widgets.assistant_tools import suggest_requests
    ls_out = [RR_ASSISTANT]
    l_request = suggest_requests(cryspy_object)
    if l_request:
        ls_out.append("Requests proposed for this file:\n" + "\n".join(
            f"- {request}" if request == label else f"- {request} ({label})" for label, request in l_request))
    l_recipe = take_recipes()
    if l_recipe:
        ls_out.append("Recipes of the CookBook:\n" + "\n".join(
            f"- @{recipe.name}: {recipe.title}" + (f" [for: {', '.join(recipe.kinds)}]" if recipe.kinds else "")
            for recipe in l_recipe))
    return "\n\n".join(ls_out)

class RockAndRoll:
    """One session of R&R: its report and its requests.

    model: the chat model (the same one as of the assistant); report_text:
    the report found in the file; remark: the goal of the person for the
    whole session (the words typed before Rock and Roll starts), also kept
    in the log of the report."""

    def __init__(self, model, report_text: str = "", remark: str = "", max_requests: int = RR_MAX_REQUESTS,
                 assistant: str = RR_ASSISTANT):
        self.model = model
        self.assistant = assistant  # what R&R knows of the assistant (form_assistant_guide)
        self.analysis, self.figures, self.log = split_report(report_text)
        self.complaints = take_report_complaints(report_text)  # of the sessions before, kept
        self.state = take_report_state(report_text)  # the state of the model of the last session
        self.plan = take_report_plan(report_text)  # the checklist of R&R, kept between the sessions
        self.models = take_report_models(report_text)  # the table of the models tried and the choices
        self.d_model_text = {}  # name: rcif text of the models saved in this session (brought back by name)
        self.l_note = []  # what the program tells R&R with the next reply (a model not brought back)
        self.book = ComplaintsBook()  # the file of the complaints for the developers
        self.session = take_next_session(report_text)
        self.language = take_report_language(self.analysis)
        self.remark = " ".join(remark.split())
        if self.remark:
            self.add_log_line(f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {self.session}.0: "
                              f"goal of the person: {self.remark}")
        self.max_requests = max_requests
        self.n_request = 0
        self.n_answered = 0  # the request whose reply R&R read last (the models saved after it)
        self.request = ""
        self.task = ""  # the request the assistant works on; the answers to its questions go on with it
        self.l_task = []  # the requests of this session (not the answers), the last ones compared with a new one
        self.flag_question = False
        self.question = ""  # the question of the assistant that self.request answers ("" for a new task)
        self.reason = ""  # the analysis of R&R that led to self.request (in the log)
        self.flag_calculated = False

    def report_text(self) -> str:
        return form_report(self.analysis, self.figures, self.log, self.complaints, self.state, self.plan,
                           self.models)

    def add_log_line(self, line: str):
        self.log = f"{self.log}\n{line}".strip()

    def add_complaint(self, source: str, complaint: str, details: str = ""):
        """A complaint about the reply to the last request: in the part of
        the report and, for R&R, in the book of the complaints (the
        assistant writes its own there) with the details of the reply for
        the developers (form_complaint_details)."""
        if not complaint or not is_collecting_complaints():
            return
        line = (f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {self.session}.{self.n_request} · {source} "
                f"(request: \"{' '.join(self.request.split())}\"): {complaint}")
        self.complaints = f"{self.complaints}\n{line}".strip()
        if source == RR_LABEL:
            text = f"{complaint} (details: {details})" if details else complaint
            self.book.add(RR_LABEL, self.request, text,
                          form_context(getattr(self.model, "model_name", "model"), MODE_NAME))

    def form_messages(self, reply: Optional[dict]) -> list:
        """The prompt of R&R: its report (without the data of images), the
        end of the log, the remark of the person and the last reply."""
        memory = RE_DATA_IMAGE.sub(r"![\1](image)", self.analysis).strip()
        ls_out = []
        if len(memory) > N_MAX_MEMORY:
            ls_out.append(RR_LONG_MEMORY.format(n=N_MAX_MEMORY))
            memory = "..." + memory[len(memory) - N_MAX_MEMORY:]
        ls_out.append(f"Your report:\n{memory or '(empty: this is the first analysis of this file)'}")
        ls_out.append(f"Your plan:\n{self.plan}" if self.plan else RR_NO_PLAN)
        if self.models:
            s_saved = ", ".join(self.d_model_text) or "none yet"
            ls_out.append(f"The models you tried (by the program):\n{self.models}\n"
                          f"Saved in this session, can be brought back: {s_saved}.")
        if self.state:
            ls_out.append(f"The state of the model at the end of the last session (by the program):\n{self.state}")
        l_log = take_log_requests(self.log)[-N_MAX_LOG_LINES:]  # without the details
        ls_out.append("The log of your requests:\n" + ("\n".join(l_log) if l_log else "(empty)"))
        if self.remark:
            ls_out.append(f"Goal of the person for this session: {self.remark}")
        if reply is None:
            ls_out.append(RR_START.format(mode=MODE_NAME))
        else:
            # with the results of the steps (the chat shows them one by one);
            # the start and the end (the answer, the question) of a long reply
            s_reply = str(reply.get("text_all") or reply.get("text", "")).strip()
            if len(s_reply) > N_MAX_REPLY:
                n_start = N_MAX_REPLY // 3
                s_reply = f"{s_reply[:n_start]}\n...\n{s_reply[n_start - N_MAX_REPLY:]}"
            ls_out.append(f"Your request: {self.request}\n\nReply of the AI Assistant:\n{s_reply}")
        ls_out.extend(self.l_note)
        if reply is not None and reply.get("question"):
            l_option = reply.get("answer_options") or []
            s_option = f" Possible answers: {', '.join(l_option)}." if l_option else ""
            ls_out.append(f"{RR_QUESTION.format(task=self.task)}{s_option}")
        ls_out.append(f"Request {self.n_request + 1} of at most {self.max_requests} in this session.")
        return [{"role": "system", "content": RR_PROMPT.format(language=self.language, assistant=self.assistant,
                                                         complaint=RR_COMPLAINT if is_collecting_complaints() else "")},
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
        """R&R reads the reply of the assistant (None at the start of the
        session), changes its report and gives {"request": the next request
        or the answer to the question of the assistant, "stop": the reason
        to stop (then "request" is None), "analysis": its analysis}."""
        if self.n_request >= self.max_requests:
            return {"request": None, "stop": RR_LIMIT.format(n=self.max_requests), "analysis": ""}
        self.flag_question = bool(reply and reply.get("question"))
        messages = self.form_messages(reply)
        self.l_note = []  # told once
        d_turn = take_json_object(self.chat(messages)) or {}
        if self.n_request == 0 and not str(d_turn.get("request") or "").strip():  # once: ask the assistant first
            messages.append({"role": "user", "content": RR_NO_STOP_AT_START})
            d_turn = take_json_object(self.chat(messages)) or {}
        elif self.flag_question and str(d_turn.get("request") or "").strip().startswith("@"):  # once
            messages.append({"role": "user", "content": RR_ANSWER_ONLY})
            d_turn = take_json_object(self.chat(messages)) or {}
        elif self.flag_question and is_cancel(str(d_turn.get("request") or "")):  # once
            messages.append({"role": "user", "content": RR_NO_CANCEL})
            d_turn = take_json_object(self.chat(messages)) or {}
        elif not self.flag_question and self.is_repeated(str(d_turn.get("request") or "")):  # once
            messages.append({"role": "user", "content": RR_REPEATED})
            d_turn = take_json_object(self.chat(messages)) or {}
        elif not self.flag_question and not any(d_turn.get(key) for key in MODEL_KEYS) and asks_model_action(
                str(d_turn.get("request") or ""), list(self.d_model_text)):  # once
            messages.append({"role": "user", "content": RR_MODEL_BY_KEY})
            d_turn = take_json_object(self.chat(messages)) or {}
        if not str(d_turn.get("request") or "").strip() and not str(d_turn.get("stop") or "").strip():  # once
            messages.append({"role": "user", "content": RR_NO_FORMAT})
            d_turn = take_json_object(self.chat(messages)) or {}
        if reply is not None:  # about the reply to the last request
            details = form_complaint_details(self.task, self.request, self.question,
                                             list(reply.get("tried") or reply.get("actions") or []),
                                             str(reply.get("data_blocks") or ""))
            self.add_complaint(RR_LABEL, take_complaint(d_turn), details)
        report = str(d_turn.get("report") or "").strip()
        if report:
            self.analysis = split_report(report)[0]  # the parts of the program stay its own
            self.take_plan(take_report_plan(report))
        report_add = str(d_turn.get("report_add") or "").strip()
        if report_add:
            self.analysis = f"{self.analysis}\n\n{split_report(report_add)[0]}".strip()
            self.take_plan(take_report_plan(report_add))
        self.take_plan(d_turn.get("plan"))
        analysis = str(d_turn.get("analysis") or "").strip()
        d_model = self.take_model_actions(d_turn)
        # a request goes on: "stop" counts only without one (a model fills every
        # key of the format, also "stop" next to its first request)
        request = str(d_turn.get("request") or "").strip()
        if not request:
            return {"request": None, "stop": str(d_turn.get("stop") or "").strip() or RR_NO_REQUEST,
                    "analysis": analysis, **d_model}
        self.n_request += 1
        self.request = request
        self.reason = analysis
        self.question = str(reply.get("text") or "") if self.flag_question else ""
        if not self.flag_question:
            self.task = request
            self.l_task.append(request)
        return {"request": request, "stop": None, "analysis": analysis, **d_model}

    def take_model_actions(self, d_turn: dict) -> dict:
        """The models R&R asks to save, bring back and choose, for the window
        (it keeps the model of the file in History and brings one back):
        {"save_model": (name, why) or None, "restore_model": name or None,
        "choose_model": (name, why) or None}. A model not saved in this
        session is not brought back, and R&R is told so."""
        def take_name_why(value) -> tuple:
            if isinstance(value, dict):
                return " ".join(str(value.get("name") or "").split()), " ".join(str(value.get("why") or "").split())
            return " ".join(str(value or "").split()), ""

        self.n_answered = self.n_request  # the models are those after the reply to this request
        name_save, why_save = take_name_why(d_turn.get("save_model"))
        name_restore = take_name_why(d_turn.get("restore_model"))[0]
        name_choose, why_choose = take_name_why(d_turn.get("choose_model"))
        if name_restore and self.flag_question:  # the work of the assistant goes on with the object it has
            self.add_note(RR_MODEL_FAILED.format(name=name_restore, action="brought back",
                                                 reason="the assistant waits for your answer: bring it back after"))
            name_restore = ""
        if name_restore and name_restore not in self.d_model_text:
            self.add_note(RR_NO_MODEL.format(name=name_restore, names=", ".join(self.d_model_text) or "none"))
            name_restore = ""
        return {"save_model": (name_save, why_save) if name_save else None,
                "restore_model": name_restore or None,
                "choose_model": (name_choose, why_choose) if name_choose else None,
                "flag_restore_chosen": not self.flag_question}

    def add_note(self, note: str):
        """What the program tells R&R with the next reply."""
        self.l_note.append(note)

    def add_model(self, name: str, why: str, text: str, fit: str):
        """A model saved by R&R: its rcif text (brought back by name in this
        session), its row in the part of the models and a line of the log."""
        self.d_model_text[name] = text
        saved_after = f"{RR_LABEL} {self.session}.{self.n_answered}"
        self.models = add_model_row(self.models, name, saved_after, fit, why)
        self.add_log_line(f"- {time.strftime('%Y-%m-%d %H:%M')} · {saved_after}: model \"{name}\" saved"
                          + (f" (chi_sq/n: {fit})" if fit else ""))

    def take_model_text(self, name: str) -> str:
        """The rcif text of a model saved in this session; "" for another."""
        return self.d_model_text.get(name, "")

    def add_restored(self, name: str):
        self.add_log_line(f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {self.session}.{self.n_answered}: "
                          f"model \"{name}\" brought back")

    def add_choice(self, name: str, why: str, fit: str, flag_restored: bool, reason: str = ""):
        """The model R&R chose with its motivation, below the table of the
        models, and whether the file has it now (reason: why not)."""
        s_fit = f" chi_sq/n: {fit}." if fit else ""
        s_file = "" if flag_restored else f" (not brought back: {reason or 'not saved in this session'})"
        self.models = add_model_choice(
            self.models, f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {self.session}: chosen "
                         f"**{name}**{s_file}: {why or 'no motivation given'}.{s_fit}")
        self.add_log_line(f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {self.session}.{self.n_answered}: "
                          f"model \"{name}\" chosen")

    def take_plan(self, plan):
        """The whole new plan of R&R (key "plan": a text or a list of the
        steps; the part "## Plan of R&R" of its report) replaces the old
        one; nothing changes without one."""
        if isinstance(plan, (list, tuple)):
            plan = "\n".join(str(step).strip() for step in plan if str(step).strip())
        plan = split_report(str(plan or ""))[0].strip()
        if plan:
            self.plan = plan

    def is_repeated(self, request: str) -> bool:
        """The same request (up to case and spaces) as one of the last ones."""
        key = " ".join(request.lower().split())
        return key != "" and key in (" ".join(task.lower().split()) for task in self.l_task[-N_MAX_REPEATED:])

    def add_reply(self, reply: dict):
        """The log line of the last request, from the actions in the reply
        of the assistant (Assistant.ask)."""
        l_action = list(reply.get("actions", []))
        self.flag_calculated = self.flag_calculated or is_calculated(l_action)
        self.add_complaint(SOURCE_ASSISTANT, take_complaint(reply))
        self.add_log_line(form_log_line(self.session, self.n_request, self.request, l_action,
                                        bool(reply.get("question")), reason=self.reason,
                                        reply_text=str(reply.get("text") or "")))

    def set_state(self, state: str):
        """The state of the model of the end of this session replaces that
        of an earlier one."""
        if state:
            self.state = state

    def set_figures(self, figures: str):
        """The figures of the end of this session replace those of an
        earlier one (the file keeps the images of the last session only)."""
        if figures:
            self.figures = figures

    def finish(self, reason: str):
        self.add_log_line(f"- {time.strftime('%Y-%m-%d %H:%M')} · {RR_LABEL} {self.session}.{self.n_request}: "
                          f"stopped: {' '.join(reason.split())}")
