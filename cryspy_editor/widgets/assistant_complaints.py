"""The book of complaints and suggestions of the AI Assistant, without Qt.

What made the work hard for an agent is written to the file
book_of_complaints_and_suggestions.md
next to the settings of CrysPy Editor (settings.take_config_dir), so that
the person can send it to the developers of CrysPy and CrysPy Editor:

- the AI Assistant complains (key "complaint" of its reply) when CrysPy
  made a request hard: an action or a method it could not find, arguments
  or a syntax it did not understand, a result it could not use;
- the program writes the actions that ended with an error, whatever the
  model says about them (a model that tries an action several times shows
  a part of CrysPy that is hard to use);
- R@R complains (key "complaint" of its turn) about the replies of the AI
  Assistant that did not answer its request.

The book grows over the chats and the sessions of the program. The
complaint of the assistant is shown with its reply (to the person, or to
R@R in Rock and Roll); the command @complaints shows the book and where
its file is, "@complaints clear" empties it; the report of R@R keeps the
complaints of its session in its part "Complaints and suggestions".
"""
import json
import os
import time
from typing import List, Optional

from cryspy_editor.settings import take_config_dir

BOOK_FILE_NAME = "book_of_complaints_and_suggestions.md"
SOURCE_ASSISTANT = "AI Assistant"
SOURCE_PROGRAM = "failed action"
COMPLAINTS_COMMAND = "complaints"
CLEAR_WORDS = ("clear", "очистить")
N_MAX_COMPLAINT = 500  # characters of one complaint
N_MAX_ARGUMENTS = 150  # characters of the arguments of a failed action
N_MAX_ERROR = 300  # characters of the error of a failed action
N_MAX_SHOWN = 60  # the last entries of the book shown by @complaints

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
BOOK_CLEARED = "The book of complaints is empty now ({path})."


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
    s_arguments = json.dumps(arguments, default=str, ensure_ascii=False)
    if len(s_arguments) > N_MAX_ARGUMENTS:
        s_arguments = s_arguments[:N_MAX_ARGUMENTS - 3] + "..."
    s_error = " ".join(str(result).split())
    if len(s_error) > N_MAX_ERROR:
        s_error = s_error[:N_MAX_ERROR - 3] + "..."
    return f"`{action}` {s_arguments}: {s_error}"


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

    def add(self, source: str, request: str, text: str) -> str:
        """Write a complaint; the line written ("" for an empty text). A
        file that cannot be written leaves the complaint in l_entry only."""
        text = " ".join(str(text).split())
        if not text:
            return ""
        line = form_entry_line(time.strftime("%Y-%m-%d %H:%M"), source, " ".join(str(request).split()), text)
        self.l_entry.append(line)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            flag_new = not os.path.isfile(self.path)
            with open(self.path, "a", encoding="utf-8") as fid:
                if flag_new:
                    fid.write(f"{BOOK_HEADING}\n\n")
                fid.write(line + "\n")
        except OSError:
            pass
        return line

    def add_failed_actions(self, request: str, l_action: list):
        """The actions of a request that ended with an error: (action,
        arguments, result) with the result starting with "Error"."""
        for action, arguments, result in l_action:
            if str(result).startswith("Error"):
                self.add(SOURCE_PROGRAM, request, form_failed_action_text(action, arguments, result))

    def take_lines(self) -> List[str]:
        """The complaints in the file."""
        try:
            with open(self.path, encoding="utf-8") as fid:
                return [line.rstrip("\n") for line in fid if line.startswith("- ")]
        except OSError:
            return []

    def clear(self) -> str:
        try:
            os.remove(self.path)
        except OSError:
            pass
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
        """The command @complaints [clear]."""
        return self.clear() if text.strip().lower() in CLEAR_WORDS else self.form_text()
