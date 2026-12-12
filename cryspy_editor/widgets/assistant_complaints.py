"""The book of complaints and suggestions of the AI Assistant, without Qt.

What made the work hard for an agent is written to the file
book_of_complaints_and_suggestions.md
next to the settings of CrysPy Editor (settings.take_config_dir), so that
the person can send it to the developers of CrysPy and CrysPy Editor:

- the AI Assistant complains (key "complaint" of its reply) when CrysPy
  made a request hard: an action or a method it could not find, arguments
  or a syntax it did not understand, a result it could not use;
- the program writes the actions that ended with an error, whatever the
  model says about them, with the action that worked after them ("tried
  `a`, `b`; worked: `c`": the name or the description a model did not
  find at once);
- R@R complains (key "complaint" of its turn) about the replies of the AI
  Assistant that did not answer its request.

The book is a collection of information about the work of the person:
it is kept only with the consent of the person, the setting
"complaints_book" (off by default), given in the window of the menu AI
assistant > Book of complaints and suggestions (complaints_dialog), where
the person reads and corrects the book. While it is off, the models are not
asked to complain, nothing is written and there is no file: switching it
off deletes the book. "Send by e-mail..." opens a letter in the mail
program of the person, "Open a GitHub issue..." the page of a new issue of
CrysPy Editor (public, for a GitHub account) with the book; the person
sends it or not.

The complaints of one session of the program with one model and one mode
are under a heading with the versions of CrysPy and CrysPy Editor, the
model and the mode, so that the developers can reproduce them; a complaint
repeated in a session is counted ("(×3)") instead of written again. A book
of N_MAX_COMPLAINTS complaints is full: nothing more is collected until the
person sends and clears it, or deletes it (the window of the assistant asks
once, signal_book_full). "Summarize by AI" (summarize_book) rewrites the
book with the loaded model as a short report for debugging, without
personal information.

The book grows over the chats and the sessions of the program. The
complaint of the assistant is shown with its reply (to the person, or to
R@R in Rock and Roll); the command @complaints shows the book and where
its file is, "@complaints clear" empties it; the report of R@R keeps the
complaints of its session in its part "Complaints and suggestions".
"""
import json
import os
import re
import time
from typing import List, Optional

from urllib.parse import quote

from cryspy_editor.settings import take_config_dir, take_settings

BOOK_FILE_NAME = "book_of_complaints_and_suggestions.md"
KEY_COMPLAINTS_BOOK = "complaints_book"  # the setting: the person agreed to keep the book (off by default)
DEVELOPER_EMAIL = "iurii.kibalin@ess.eu"
MAIL_SUBJECT = "CrysPy Editor: book of complaints and suggestions of the AI Assistant"
N_MAX_MAIL_BODY = 1800  # characters of the book in the letter (mail programs cut longer links)
GITHUB_NEW_ISSUE = "https://github.com/ikibalin/cryspy_editor/issues/new"
ISSUE_TITLE = "Book of complaints and suggestions of the AI Assistant"
N_MAX_ISSUE_BODY = 6000  # characters of the book in the link of a new issue (browsers and GitHub cut longer ones)
ISSUE_INTRO = "The book of complaints and suggestions of the AI Assistant of CrysPy Editor{s_cut}."
SOURCE_ASSISTANT = "AI Assistant"
SOURCE_PROGRAM = "failed action"
RE_COUNT = re.compile(r" \(×(\d+)\)$")  # a complaint repeated in a session
# the heading of the session written last by this process into each book: a new
# session, model or mode starts a new heading
_D_SESSION_HEADING = {}
COMPLAINTS_COMMAND = "complaints"
CLEAR_WORDS = ("clear", "очистить")
N_MAX_COMPLAINT = 500  # characters of one complaint
N_MAX_ARGUMENTS = 150  # characters of the arguments of a failed action
N_MAX_ERROR = 300  # characters of the error of a failed action
N_MAX_SHOWN = 60  # the last entries of the book shown by @complaints
N_MAX_QUESTION = 300  # characters of the question of the assistant that R@R answered, in a complaint
N_MAX_BLOCKS = 10  # data blocks named in a complaint
N_MAX_COMPLAINTS = 300  # a full book: the collection stops until it is sent and cleared or deleted

COMPLAINT_RULE = ("Add \"complaint\": \"<text>\" only when CrysPy made this request hard for you: an action or "
                  "a method you could not find or had to try several times, arguments or a syntax you did not "
                  "understand, a result you could not use; say what you looked for and what would have helped. "
                  "It is sent to the developers of CrysPy; leave it out when all went well.")
COMPLAINT_LABEL = "Complaint to the developers of CrysPy"
BOOK_HEADING = "# Book of complaints and suggestions of the AI Assistant"
EMPTY_BOOK = "The book of complaints is empty: no action failed and no agent complained."
BOOK_INTRO = ("The book of complaints and suggestions of the AI Assistant (the last {n} of {n_all}). Send the file "
              "{path} to the developers of CrysPy: it helps them to make the library and the assistant clearer. "
              "\"@complaints clear\" empties it.")
BOOK_CLEARED = "The book of complaints is empty now: only its heading is left ({path})."
BOOK_OFF = ("The book of complaints and suggestions is off: switch it on in the menu AI assistant > Book of "
            "complaints and suggestions to keep what makes the work of the AI agents hard and send it to the "
            "developers.")
MAIL_INTRO = ("Hello! Here is the book of complaints and suggestions of the AI Assistant of CrysPy Editor{s_cut}. "
              "The whole book is the file {path}.")
MAIL_CUT = " (its end)"


def is_complaints_book_on() -> bool:
    """The person agreed to keep the book (the setting KEY_COMPLAINTS_BOOK)."""
    return bool(take_settings().get(KEY_COMPLAINTS_BOOK, False))


def form_mail_url(book_text: str, path: str) -> str:
    """mailto: link of a letter to the developers with the book as the
    person corrected it, or its end from the start of a line (a link is cut
    by the mail programs; the whole book is the file)."""
    text = book_text.replace(BOOK_HEADING, "", 1).strip()
    s_cut = ""
    if len(text) > N_MAX_MAIL_BODY:
        text = text[-N_MAX_MAIL_BODY:]
        text = text[text.find("\n") + 1:] if "\n" in text else text
        s_cut = MAIL_CUT
    body = f"{MAIL_INTRO.format(s_cut=s_cut, path=path)}\n\n{text}"
    return f"mailto:{DEVELOPER_EMAIL}?subject={quote(MAIL_SUBJECT)}&body={quote(body)}"


def take_end_of_text(text: str, n_max: int) -> tuple:
    """(text, True) or its end from the start of a line, (end, False)."""
    if len(text) <= n_max:
        return text, True
    text = text[-n_max:]
    return (text[text.find("\n") + 1:] if "\n" in text else text), False


def form_issue_url(book_text: str) -> str:
    """Link of the page of a new issue of CrysPy Editor on GitHub with the
    book (or its end): an issue is public, so the paths of files and the
    e-mail addresses are left out."""
    text, flag_all = take_end_of_text(hide_personal(book_text.replace(BOOK_HEADING, "", 1)).strip(),
                                      N_MAX_ISSUE_BODY)
    body = f"{ISSUE_INTRO.format(s_cut='' if flag_all else MAIL_CUT)}\n\n{text}"
    return f"{GITHUB_NEW_ISSUE}?title={quote(ISSUE_TITLE)}&body={quote(body)}"


def has_book() -> bool:
    """The file of the book exists (the person agreed to keep it)."""
    return os.path.isfile(take_book_path())


def read_book() -> str:
    """The text of the book; "" without its file."""
    try:
        with open(take_book_path(), encoding="utf-8") as fid:
            return fid.read()
    except OSError:
        return ""


def write_book(text: str):
    """Write the book as the person corrected it."""
    path = take_book_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fid:
        fid.write(text if text.endswith("\n") or text == "" else text + "\n")


def set_complaints_book_on(flag: bool, d_setup: Optional[dict] = None):
    """The consent of the person: on creates the book; off deletes it and
    the program is as by default. d_setup: the settings of the window when
    they are another dictionary."""
    for d_settings in (take_settings(), d_setup):
        if d_settings is not None:
            d_settings[KEY_COMPLAINTS_BOOK] = bool(flag)
    if flag:
        if not has_book():
            write_book(f"{BOOK_HEADING}\n\n")
    else:
        try:
            os.remove(take_book_path())
        except OSError:
            pass


N_MAX_SUMMARY_INPUT = 12000  # characters of the book given to the model (its end), for small contexts
SUMMARY_TITLE = f"{BOOK_HEADING} (summary by AI)"
SUMMARY_PROMPT = """You prepare a book of complaints of the AI agents of CrysPy Editor (a program for
crystallographic analysis with the library CrysPy) for its developers. Rewrite it as a short report in
Markdown that helps them to debug and improve CrysPy and CrysPy Editor:
- keep the headings of the sessions as they are (versions of CrysPy and CrysPy Editor, model, mode);
- group the complaints by the action, method or part of the program they concern; for each group give
  what the agent looked for, what failed (the names of the actions, the arguments and the errors as they
  are written), what worked after it, how often it happened, and a suggestion (a clearer name or
  description, a missing action, a better error);
- drop the complaints that are only a weak model being wrong, and the repeats;
- remove everything personal or not needed for debugging: the words of the requests beyond what the
  action needs, names of files, folders, samples and data blocks, numbers of the data of the person,
  names of people, places, addresses.
Respond with the report only, without a heading of the whole book."""
RE_PATH = re.compile(r"(?:[A-Za-z]:\\|/(?:Users|home|private|tmp|var|mnt|Volumes)/)[^\s\"'`)]*")
RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def hide_personal(text: str) -> str:
    """Paths of files and e-mail addresses replaced by <path>, <e-mail>
    (before the model sees the book: a small model may keep them)."""
    return RE_EMAIL.sub("<e-mail>", RE_PATH.sub("<path>", text))


def form_summary_messages(book_text: str) -> list:
    text = hide_personal(book_text.replace(BOOK_HEADING, "", 1)).strip()
    if len(text) > N_MAX_SUMMARY_INPUT:  # the end of the book, from the start of a line
        text = text[-N_MAX_SUMMARY_INPUT:]
        text = text[text.find("\n") + 1:]
    return [{"role": "system", "content": SUMMARY_PROMPT},
            {"role": "user", "content": f"The book of complaints:\n\n{text}"}]


def summarize_book(model, book_text: str) -> str:
    """The book rewritten by the model (an object with chat(messages)) as
    a short report for the developers, without personal information."""
    summary = hide_personal(str(model.chat(form_summary_messages(book_text))).strip())
    return f"{SUMMARY_TITLE}\n\n{summary}\n"


def count_complaints() -> int:
    """The complaints in the book (lines "- ...")."""
    return sum(1 for line in read_book().split("\n") if line.startswith("- "))


def is_book_full() -> bool:
    """The book kept by the person has N_MAX_COMPLAINTS complaints."""
    return is_complaints_book_on() and count_complaints() >= N_MAX_COMPLAINTS


def is_collecting_complaints() -> bool:
    """The complaints are collected: the person keeps the book and it is
    not full (then the models are not asked to complain either)."""
    return is_complaints_book_on() and count_complaints() < N_MAX_COMPLAINTS


def take_book_path() -> str:
    return os.path.join(take_config_dir(), BOOK_FILE_NAME)


def take_complaint(reply: Optional[dict]) -> str:
    """The complaint of a reply of a model (key "complaint"), one line."""
    if not isinstance(reply, dict):
        return ""
    text = " ".join(str(reply.get("complaint") or "").split())
    if text.lower().strip(".") in ("", "none", "no", "-", "n/a", "null", "нет"):
        return ""
    return text if len(text) <= N_MAX_COMPLAINT else text[:N_MAX_COMPLAINT - 3] + "..."


def form_failed_action_text(action: str, arguments: dict, result: str) -> str:
    """One failed action: its name, arguments and the start of the error."""
    s_error = " ".join(str(result).split())
    if len(s_error) > N_MAX_ERROR:
        s_error = s_error[:N_MAX_ERROR - 3] + "..."
    return f"{form_call_text(action, arguments)}: {s_error}"


def form_call_text(action: str, arguments: dict) -> str:
    s_arguments = json.dumps(arguments, default=str, ensure_ascii=False)
    if len(s_arguments) > N_MAX_ARGUMENTS:
        s_arguments = s_arguments[:N_MAX_ARGUMENTS - 3] + "..."
    return f"`{action}` {s_arguments}"


def form_attempts(l_action: list) -> List[str]:
    """The failed actions of a request in their order, each group with the
    action that worked after it: "tried `a` {...}: Error ...; worked: `b`
    {...}" ("nothing worked" when no action did)."""
    l_out, l_failed = [], []
    for action, arguments, result in l_action:
        if str(result).startswith("Error"):
            l_failed.append(form_failed_action_text(action, arguments, result))
        elif l_failed:
            l_out.append(f"tried {'; '.join(l_failed)}; worked: {form_call_text(action, arguments)}")
            l_failed = []
    if l_failed:
        l_out.append(f"tried {'; '.join(l_failed)}; nothing worked")
    return l_out


def form_data_blocks_text(cryspy_object) -> str:
    """The data blocks of the object for a complaint: their paths and
    classes, and why a block is of no known type (a plain DataN: CrysPy
    explain_unknown_data_block, when the version has it), so that the
    developers see what the procedures saw."""
    try:
        from cryspy import L_DATA_CLASS
        from cryspy.B_parent_classes.attributes import explain_unknown_data_block
    except ImportError:  # older CrysPy
        L_DATA_CLASS, explain_unknown_data_block = [], None
    l_out = []
    for data in getattr(cryspy_object, "items", []):
        if not hasattr(data, "data_name") or not hasattr(data, "get_name"):
            continue
        s_reason = explain_unknown_data_block(data, L_DATA_CLASS) if explain_unknown_data_block else ""
        l_out.append(f"{data.get_name()} (class {type(data).__name__}{': ' + s_reason if s_reason else ''})")
    if len(l_out) > N_MAX_BLOCKS:
        l_out = l_out[:N_MAX_BLOCKS] + [f"... ({len(l_out)} blocks)"]
    return ", ".join(l_out)


def form_complaint_details(task: str, request: str, question: str, l_action: list, data_blocks: str) -> str:
    """What a complaint of R@R is about, for the developers: the request
    being worked on, the question of the assistant that the last request
    answered ("yes" says nothing alone), the failed actions of the reply
    (form_attempts) and the data blocks with their classes."""
    l_out = []
    if task and " ".join(task.split()) != " ".join(request.split()):
        l_out.append(f"task: \"{' '.join(task.split())}\"")
    if question:
        s_question = " ".join(str(question).split())
        if len(s_question) > N_MAX_QUESTION:
            s_question = s_question[:N_MAX_QUESTION - 3] + "..."
        l_out.append(f"the request answered the question: \"{s_question}\"")
    l_out.extend(form_attempts(l_action))
    if data_blocks:
        l_out.append(f"data blocks: {data_blocks}")
    return "; ".join(l_out)


def form_context(model_name: str, mode: str) -> str:
    """What a complaint depends on: the versions, the model, the mode."""
    import cryspy
    import cryspy_editor
    return (f"CrysPy {getattr(cryspy, '__version__', '?')} · CrysPy Editor "
            f"{getattr(cryspy_editor, '__version__', '?')} · model {model_name} · mode {mode}")


def take_entry_key(line: str) -> str:
    """A complaint without its time and its count: the same key is the same
    complaint."""
    return RE_COUNT.sub("", line.split(" · ", 1)[-1])


def form_entry_line(time_text: str, source: str, request: str, text: str) -> str:
    s_request = f" (request: \"{request}\")" if request else ""
    return f"- {time_text} · {source}{s_request}: {text}"


def form_complaint_note(complaint: str) -> str:
    """The complaint of the assistant shown after its answer."""
    return f"{COMPLAINT_LABEL}: {complaint}" if complaint else ""


class ComplaintsBook:
    """The book in the file path (take_book_path by default): one line per
    complaint. l_entry: the lines written by this object (its chat or its
    session of R@R)."""

    def __init__(self, path: Optional[str] = None):
        self.path = take_book_path() if path is None else path
        self.l_entry: List[str] = []

    def add(self, source: str, request: str, text: str, context: str = "") -> str:
        """Write a complaint under the heading of the session of context
        (form_context), or count it when the session has it already; the
        line written ("" for an empty text). A file that cannot be written
        leaves the complaint in l_entry only."""
        text = " ".join(str(text).split())
        if not text or not is_collecting_complaints():
            return ""
        line = form_entry_line(time.strftime("%Y-%m-%d %H:%M"), source, " ".join(str(request).split()), text)
        self.l_entry.append(line)
        try:
            self.write_line(line, context)
        except OSError:
            pass
        return line

    def write_line(self, line: str, context: str):
        l_line = read_book().split("\n") if os.path.isfile(self.path) else []
        while l_line and l_line[-1] == "":
            l_line.pop()
        if not l_line:
            l_line = [BOOK_HEADING]
        heading = _D_SESSION_HEADING.get(self.path, "")
        if context and (context not in heading or heading not in l_line):
            heading = f"## {time.strftime('%Y-%m-%d %H:%M')} · {context}"
            _D_SESSION_HEADING[self.path] = heading
            l_line.extend(["", heading, ""])
        # the complaints of the session (after its heading) are counted
        i_start = l_line.index(heading) + 1 if heading in l_line else 0
        key = take_entry_key(line)
        for i_line in range(i_start, len(l_line)):
            if l_line[i_line].startswith("- ") and take_entry_key(l_line[i_line]) == key:
                match = RE_COUNT.search(l_line[i_line])
                n_count = int(match.group(1)) + 1 if match else 2
                l_line[i_line] = f"{RE_COUNT.sub('', l_line[i_line])} (×{n_count})"
                break
        else:
            l_line.append(line)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fid:
            fid.write("\n".join(l_line) + "\n")

    def add_attempts(self, request: str, l_action: list, context: str = ""):
        """The failed actions of a request (action, arguments, result: an
        error starts with "Error"), in order, with the action that worked
        after them (form_attempts)."""
        for text in form_attempts(l_action):
            self.add(SOURCE_PROGRAM, request, text, context)

    def take_lines(self) -> List[str]:
        """The complaints in the file."""
        try:
            with open(self.path, encoding="utf-8") as fid:
                return [line.rstrip("\n") for line in fid if line.startswith("- ")]
        except OSError:
            return []

    def clear(self) -> str:
        """Only the heading is left (the book itself is deleted when the
        person switches it off)."""
        if os.path.isfile(self.path):
            with open(self.path, "w", encoding="utf-8") as fid:
                fid.write(f"{BOOK_HEADING}\n\n")
        self.l_entry = []
        return BOOK_CLEARED.format(path=self.path)

    def form_text(self, n_max: int = N_MAX_SHOWN) -> str:
        """The last complaints of the book for the person, with the file."""
        l_line = self.take_lines()
        if not l_line:
            return EMPTY_BOOK
        l_shown = l_line[-n_max:]
        return "\n".join([BOOK_INTRO.format(n=len(l_shown), n_all=len(l_line), path=self.path), ""] + l_shown)

    def run_command(self, text: str) -> str:
        """The command @complaints [clear]; BOOK_OFF without the consent of
        the person (the book is still cleared)."""
        if text.strip().lower() in CLEAR_WORDS:
            return self.clear()
        return self.form_text() if is_complaints_book_on() else BOOK_OFF
