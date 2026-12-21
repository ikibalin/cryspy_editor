"""Qt part of the AI assistant: the window "AI Assistant / CrysPy Editor",
the dialog of the model settings, the background workers and the menu.

The structure is the one of ui_assistant.py of PyColl5.
"""
import html
import os
import time
import traceback
from typing import Optional

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import QObject, QThread, pyqtSignal
from cryspy_editor import error_guard

from cryspy_editor.widgets.assistant import (
    DEFAULT_SETTINGS,
    INSTALL_HINT,
    L_RECOMMENDED_MODELS,
    NO_MODEL,
    Assistant,
    get_total_memory_gb,
    take_recommended_index,
    take_settings,
)
from cryspy_editor.widgets.assistant_commands import (
    COMMAND_PREFIX,
    RUN_PLAN,
    SAVE_PLAN,
    form_completions,
    shorten,
)
from cryspy_editor.widgets.assistant_report import (
    REPORT_NAME,
    RR_LABEL,
    form_fit_line,
    form_state_markdown,
    set_report_text,
    take_report_text,
    take_session_figures,
)
from cryspy_editor.widgets.assistant_complaints import (
    N_MAX_COMPLAINTS,
    form_data_blocks_text,
    is_book_full,
    set_complaints_book_on,
)
from cryspy_editor.widgets.assistant_rock_and_roll import (
    MODE_NAME,
    RR_MODEL_FAILED,
    RockAndRoll,
    form_assistant_guide,
)
from cryspy_editor.widgets.assistant_tools import set_progress, suggest_requests
from cryspy_editor.widgets.assistant_models import (
    D_DEFAULT_URL,
    D_SOURCE_NAMES,
    SOURCE_GGUF,
    SOURCE_OLLAMA,
    form_context_text,
    form_max_tokens_text,
    list_server_models,
    recommend_max_tokens,
    take_gguf_context,
    take_gguf_thinking,
    take_ollama_capabilities,
    take_ollama_context,
)
from cryspy_editor.widgets.assistant_documents import (
    KEY_FOLDER,
    close_embedding,
    init_documents,
    take_document_folder,
)
from cryspy_editor.widgets.recipe_editor import init_user_recipe_folder

WINDOW_TITLE = "AI Assistant / CrysPy Editor"
PLACEHOLDER = "Ask the question or request an action"
PLACEHOLDER_ANSWER = "Answer the question ('cancel' to stop)"
N_MAX_BUTTON = 60  # characters of the label of a button of a possible answer
# modes of the assistant (the list under the Stop button): (key, label, tooltip)
MODE_ACT, MODE_PLAN, MODE_RR = "act", "plan", "rr"
L_MODES = (
    (MODE_ACT, "Act", "Act: the assistant does the action you ask and stops; it does not go on to the "
                      "next step by itself"),
    (MODE_PLAN, "Plan", "Plan first: the assistant writes the steps as a recipe and changes nothing; you "
                        "run the plan, change it in words or save it"),
    (MODE_RR, MODE_NAME, f"{MODE_NAME}: a second agent, {RR_LABEL}, takes your place in the chat. It asks the "
                         "assistant, answers its questions, analyses the replies and writes its report "
                         "_report_md of the file (its memory; shown in the View tab, saved with the file). "
                         "The assistant works on the model of the file: History and Undo keep the state "
                         "before every request. Choosing it starts it; words typed in the input line before "
                         "are the goal of R&R for the session (e.g. 'find the magnetic structure from the "
                         "data', 'write a report of the current analysis'). Stop ends it; then the mode is "
                         "Act again"),
)
PLACEHOLDER_RR = f"{MODE_NAME}: send a goal for {RR_LABEL} to start it again with it"
PLACEHOLDER_RR_THINKING = f"{RR_LABEL} analyses the reply... (Stop ends {MODE_NAME})"
RR_STOPPED = "Stopped by the person."
RR_END = (f"{MODE_NAME} ended: {{reason}}\nThe report is in report_md (View tab); the History menu has the "
          "state before every request.")
RR_NO_FILE = f"No file is opened: {MODE_NAME} analyses the opened rcif file. Open a file and start it again."
# (class of actions, label, tooltip) of the setting "auto_approve" (assistant_tools.ACTION_CLASSES)
L_APPROVE_CLASSES = (
    ("read", "reading", "Actions that only show information (list, show, describe, help)"),
    ("change", "changes", "Actions that change the object (set a value, add or remove an item); "
                          "Undo returns the object"),
    ("run", "refinements and procedures", "Refinement, profile matching, scan of a parameter, "
                                          "procedures and methods of the object"),
)
EXAMPLES = (
    "Examples of requests:\n"
    "- which parameters are refined?\n"
    "- fix all parameters and refine only atomic positions of all atoms\n"
    "- refine the scale factor; refine the polarization\n"
    "- set a of crystal_pbso4 to 8.48 and run the refinement\n"
    "- calculate the nuclear structure factor of the reflection (5 0 3)\n"
    "- download Al from COD and add it to my data\n"
    "- how to describe thermal vibrations?\n"
    "- what can you do?\n"
    "- @refine_structure (a recipe), @refine_parameters scale (an action): the names are proposed after @")


def form_hint_html(memory_gb) -> str:
    """Table of recommended models; the row for this computer is bold."""
    index = take_recommended_index(memory_gb)
    ls_rows = []
    for ind, (min_memory, models, size) in enumerate(L_RECOMMENDED_MODELS):
        s_memory = f"&lt; 8 GB" if min_memory == 0 else f"{min_memory} GB and more"
        cells = [s_memory, html.escape(models), size]
        if ind == index:
            cells = [f"<b>{cell}</b>" for cell in cells]
        ls_rows.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    if memory_gb is None:
        s_memory = "The memory of this computer is unknown."
    else:
        s_memory = (f"This computer has {memory_gb:.0f} GB of memory; "
                    "the matching row is in bold.")
    return f"""
<p>Any <i>instruct</i> (chat) model in GGUF format works. Recommended:
<b>Qwen2.5-7B-Instruct Q4_K_M</b>; with 16 GB of memory or more
<b>Qwen2.5-14B-Instruct Q4_K_M</b>, which follows the step-by-step recipes
(e.g. the structure refinement) much more reliably. A <i>thinking</i> model
(Qwen3, e.g. Qwen/Qwen3-14B-GGUF; in Ollama qwen3:14b) thinks before each
answer: it plans the steps and reads a request better, but answers more
slowly; switch on <b>Thinking</b> and take a context of 16384 or more. Take a general
<i>Instruct</i> model, not a <i>Coder</i> one: coder models follow
instructions and reason step by step worse. Take the Q4_K_M quantization:
it is more accurate than Q4_0 at the same size. The model file should take
no more than half of the memory.
{s_memory}</p>
<table border="1" cellpadding="3" cellspacing="0">
<tr><th>Memory</th><th>Model</th><th>Q4_K_M file</th></tr>
{''.join(ls_rows)}
</table>
<p>Download the file once from huggingface.co (search for the model name
with "GGUF", e.g. bartowski/Qwen2.5-7B-Instruct-GGUF) and save it in
any folder. After that no internet connection is needed: the model runs on
this computer.</p>
<p><b>Threads</b>: 0 uses all cores but one. <b>GPU layers</b>: -1 puts the
whole model on the GPU (Metal on Apple Silicon), 0 runs on CPU only.
<b>Context</b>: the length of the conversation the model sees, in tokens;
larger needs more memory and makes the answers slower. When a model is chosen,
its range and the value recommended for this computer are shown under the
field and the field is set to it. For the step-by-step work by recipes take
8192 or more.</p>
<p><b>Ollama</b> (ollama.com) or another server of models (LM Studio, llama.cpp
server): choose it in <b>Source</b>, give its address and pick the model
(e.g. <code>ollama pull qwen2.5:7b-instruct</code> first). The assistant then
works exactly as with a GGUF file; the server keeps the model in its memory,
llama-cpp-python is not needed.</p>
<p><b>Thinking</b>: a thinking model (qwen3, deepseek-r1, ...) can think
before each answer: it weighs the results and decides better, but slower. The
thinking is shown in the assistant window apart from the answers (button
Thoughts). The thinking is a part of the answer, so the <b>maximal answer
length</b> must hold it: the recommended value is set when the thinking is
turned on. <b>Maximal thinking length</b>: the model is asked to think
briefly, and a longer thinking is stopped: the model then decides from what
it has thought, without thinking again (Ollama and GGUF files; another server
is only asked). The thoughts are cleared at each new request.</p>"""


class ModelSettingsDialog(QtWidgets.QDialog):
    """Choose the model file and its parameters."""

    def __init__(self, model_path: str = "", settings: dict = None,
                 parent=None, d_model: dict = None):
        super().__init__(parent)
        self.setWindowTitle("AI assistant: model settings")
        settings = take_settings(settings)
        d_model = dict(d_model) if d_model else {}
        self.memory_gb = get_total_memory_gb()

        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self.cb_source = QtWidgets.QComboBox(self)
        for source, name in D_SOURCE_NAMES.items():
            self.cb_source.addItem(name, source)
        form.addRow("Source", self.cb_source)

        layout_path = QtWidgets.QHBoxLayout()
        self.line_model_path = QtWidgets.QLineEdit(model_path, self)
        self.line_model_path.setMinimumWidth(400)
        layout_path.addWidget(self.line_model_path)
        button_browse = QtWidgets.QPushButton("Browse...", self)
        button_browse.clicked.connect(self.browse_model)
        layout_path.addWidget(button_browse)
        form.addRow("Model file (*.gguf)", layout_path)
        self.line_model_path.editingFinished.connect(self.update_context)

        self.line_url = QtWidgets.QLineEdit(d_model.get("url", ""), self)
        form.addRow("Server address", self.line_url)
        layout_server_model = QtWidgets.QHBoxLayout()
        self.cb_server_model = QtWidgets.QComboBox(self)
        self.cb_server_model.setEditable(True)
        self.cb_server_model.setMinimumWidth(300)
        self.cb_server_model.setEditText(d_model.get("model", ""))
        self.cb_server_model.activated.connect(lambda _: self.update_context())
        layout_server_model.addWidget(self.cb_server_model)
        self.button_refresh = QtWidgets.QPushButton("List models", self)
        self.button_refresh.clicked.connect(self.refresh_server_models)
        layout_server_model.addWidget(self.button_refresh)
        form.addRow("Model of the server", layout_server_model)

        self.sb_threads = QtWidgets.QSpinBox(self)
        self.sb_threads.setRange(0, max(1, os.cpu_count() or 1))
        self.sb_threads.setValue(settings["n_threads"])
        form.addRow(f"Threads (0 = auto, {os.cpu_count()} cores)", self.sb_threads)

        self.sb_gpu_layers = QtWidgets.QSpinBox(self)
        self.sb_gpu_layers.setRange(-1, 1000)
        self.sb_gpu_layers.setValue(settings["n_gpu_layers"])
        form.addRow("GPU layers (-1 = all, 0 = CPU)", self.sb_gpu_layers)

        self.sb_n_ctx = QtWidgets.QSpinBox(self)
        self.sb_n_ctx.setRange(512, 131072)
        self.sb_n_ctx.setSingleStep(1024)
        self.sb_n_ctx.setValue(settings["n_ctx"])
        form.addRow("Context (tokens)", self.sb_n_ctx)
        self.label_context = QtWidgets.QLabel(self)
        self.label_context.setWordWrap(True)
        form.addRow("", self.label_context)

        self.sb_max_tokens = QtWidgets.QSpinBox(self)
        self.sb_max_tokens.setRange(64, 32768)
        self.sb_max_tokens.setSingleStep(256)
        self.sb_max_tokens.setValue(settings["max_tokens"])
        form.addRow("Maximal answer length (tokens)", self.sb_max_tokens)
        self.label_max_tokens = QtWidgets.QLabel(self)
        self.label_max_tokens.setWordWrap(True)
        form.addRow("", self.label_max_tokens)

        self.check_thinking = QtWidgets.QCheckBox("The model thinks before each answer", self)
        self.check_thinking.setToolTip(
            "Thinking models (qwen3, deepseek-r1, ...) weigh the results before they decide; "
            "the thinking is shown in the assistant window apart from the answers. "
            "Slower, and the answer length must hold the thinking.")
        self.check_thinking.setChecked(settings["thinking"])
        self.check_thinking.toggled.connect(lambda _: self.update_max_tokens())
        form.addRow("Thinking", self.check_thinking)
        self.sb_max_thinking = QtWidgets.QSpinBox(self)
        self.sb_max_thinking.setRange(128, 32768)
        self.sb_max_thinking.setSingleStep(256)
        self.sb_max_thinking.setValue(settings["max_thinking_tokens"])
        self.sb_max_thinking.setToolTip(
            "The model is asked to think briefly; a longer thinking is stopped and the model "
            "decides from what it has thought (for Ollama and GGUF files; another server is only asked).")
        self.sb_max_thinking.valueChanged.connect(lambda _: self.update_max_tokens())
        form.addRow("Maximal thinking length (tokens)", self.sb_max_thinking)
        self.flag_thinking_model = False

        self.dsb_temperature = QtWidgets.QDoubleSpinBox(self)
        self.dsb_temperature.setRange(0.0, 2.0)
        self.dsb_temperature.setSingleStep(0.1)
        self.dsb_temperature.setValue(settings["temperature"])
        form.addRow("Temperature", self.dsb_temperature)

        self.sb_max_steps = QtWidgets.QSpinBox(self)
        self.sb_max_steps.setRange(1, 100000)
        self.sb_max_steps.setValue(settings["max_steps"])
        self.sb_max_steps.setToolTip("The most actions the assistant does for one request step by step "
                                     "(recipes); Stop ends the work earlier.")
        form.addRow("Maximal number of steps of the agent", self.sb_max_steps)
        # the actions of the model done without asking the user (Assistant.is_allowed)
        layout_approve = QtWidgets.QHBoxLayout()
        self.d_check_approve = {}
        for action_class, label, tooltip in L_APPROVE_CLASSES:
            check = QtWidgets.QCheckBox(label, self)
            check.setToolTip(tooltip)
            check.setChecked(action_class in settings["auto_approve"])
            layout_approve.addWidget(check)
            self.d_check_approve[action_class] = check
        form.addRow("Run without asking", layout_approve)
        layout.addLayout(form)
        self.form = form
        self.l_gguf_fields = [layout_path, self.sb_threads, self.sb_gpu_layers]
        self.l_server_fields = [self.line_url, layout_server_model]
        index = self.cb_source.findData(d_model.get("source", SOURCE_GGUF))
        self.cb_source.setCurrentIndex(max(index, 0))
        self.cb_source.currentIndexChanged.connect(self.on_source_changed)
        self.on_source_changed(flag_set_context=False)

        hint = QtWidgets.QTextBrowser(self)
        hint.setOpenExternalLinks(True)
        hint.setHtml(form_hint_html(get_total_memory_gb()))
        hint.setMinimumHeight(260)
        layout.addWidget(hint)

        buttons = QtWidgets.QDialogButtonBox(self)
        button_defaults = buttons.addButton(
            "Defaults", QtWidgets.QDialogButtonBox.ResetRole)
        button_defaults.clicked.connect(self.set_defaults)
        buttons.addButton("Load model", QtWidgets.QDialogButtonBox.AcceptRole)
        buttons.addButton(QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def browse_model(self):
        f_dir = os.path.dirname(self.line_model_path.text())
        if not os.path.isdir(f_dir):
            f_dir = os.path.expanduser("~")
        file_name, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Choose local model", f_dir,
            "GGUF models (*.gguf);; All Files (*)")
        if file_name:
            self.line_model_path.setText(file_name)
            self.update_context()

    def source(self) -> str:
        return self.cb_source.currentData()

    def _set_row_visible(self, field, flag: bool):
        label = self.form.labelForField(field)
        if label is not None:
            label.setVisible(flag)
        if isinstance(field, QtWidgets.QLayout):
            for ind in range(field.count()):
                widget = field.itemAt(ind).widget()
                if widget is not None:
                    widget.setVisible(flag)
        else:
            field.setVisible(flag)

    def on_source_changed(self, *args, flag_set_context: bool = True):
        source = self.source()
        flag_gguf = source == SOURCE_GGUF
        for field in self.l_gguf_fields:
            self._set_row_visible(field, flag_gguf)
        for field in self.l_server_fields:
            self._set_row_visible(field, not flag_gguf)
        if not flag_gguf and self.line_url.text().strip() in [""] + list(D_DEFAULT_URL.values()):
            self.line_url.setText(D_DEFAULT_URL[source])
        self.update_context(flag_set_value=flag_set_context)

    def refresh_server_models(self):
        try:
            l_model = list_server_models(self.source(), self.line_url.text().strip())
        except ConnectionError as error:
            self.label_context.setText(str(error))
            return
        text = self.cb_server_model.currentText()
        self.cb_server_model.clear()
        self.cb_server_model.addItems(l_model)
        if text in l_model or not l_model:
            self.cb_server_model.setEditText(text)
        self.update_context()

    def update_context(self, flag_set_value: bool = True):
        """Show the context range of the chosen model and set the value
        recommended for this computer."""
        source = self.source()
        d_range = None
        if source == SOURCE_GGUF:
            if os.path.isfile(self.model_path()):
                d_range = take_gguf_context(self.model_path(), self.memory_gb)
        elif source == SOURCE_OLLAMA and self.server_model() != "":
            d_range = take_ollama_context(self.line_url.text().strip(), self.server_model(), self.memory_gb)
        self.update_thinking()
        if d_range is None:
            self.label_context.setText(
                "Choose the model to see its context range." if source in (SOURCE_GGUF, SOURCE_OLLAMA)
                else "Give the context set for the model in the server: the questions are shortened to it.")
            return
        self.label_context.setText(form_context_text(d_range, self.memory_gb))
        if flag_set_value:
            self.sb_n_ctx.setValue(d_range["n_recommended"])
            self.update_max_tokens()

    def update_thinking(self):
        """The thinking can be turned on for a thinking model only (for a
        server other than Ollama it is unknown: it may be turned on)."""
        source = self.source()
        if source == SOURCE_GGUF:
            flag = os.path.isfile(self.model_path()) and take_gguf_thinking(self.model_path())
        elif source == SOURCE_OLLAMA:
            flag = self.server_model() != "" and "thinking" in take_ollama_capabilities(
                self.line_url.text().strip(), self.server_model())
        else:
            flag = True
        self.flag_thinking_model = bool(flag)
        self.check_thinking.setEnabled(self.flag_thinking_model)
        self.sb_max_thinking.setEnabled(self.flag_thinking_model)
        self.check_thinking.setText("The model thinks before each answer" if self.flag_thinking_model
                                    else "The model thinks before each answer (not a thinking model)")
        self.update_max_tokens(flag_set_value=False)

    def flag_thinking(self) -> bool:
        return self.flag_thinking_model and self.check_thinking.isChecked()

    def update_max_tokens(self, flag_set_value: bool = True):
        """Explain the answer length and set the value recommended for the
        model, the thinking and the context."""
        n_ctx, max_thinking = self.sb_n_ctx.value(), self.sb_max_thinking.value()
        self.label_max_tokens.setText(form_max_tokens_text(self.flag_thinking(), n_ctx, max_thinking))
        if flag_set_value:
            self.sb_max_tokens.setValue(recommend_max_tokens(self.flag_thinking(), n_ctx, max_thinking))

    def server_model(self) -> str:
        return self.cb_server_model.currentText().strip()

    def model_description(self) -> dict:
        """'source', 'model_path', 'url', 'model' of the chosen model."""
        return {"source": self.source(), "model_path": self.model_path(),
                "url": self.line_url.text().strip(), "model": self.server_model()}

    def set_defaults(self):
        self.check_thinking.setChecked(DEFAULT_SETTINGS["thinking"])
        self.sb_max_thinking.setValue(DEFAULT_SETTINGS["max_thinking_tokens"])
        self.sb_threads.setValue(DEFAULT_SETTINGS["n_threads"])
        self.sb_gpu_layers.setValue(DEFAULT_SETTINGS["n_gpu_layers"])
        self.sb_n_ctx.setValue(DEFAULT_SETTINGS["n_ctx"])
        self.sb_max_tokens.setValue(DEFAULT_SETTINGS["max_tokens"])
        self.dsb_temperature.setValue(DEFAULT_SETTINGS["temperature"])
        self.sb_max_steps.setValue(DEFAULT_SETTINGS["max_steps"])
        for action_class, check in self.d_check_approve.items():
            check.setChecked(action_class in DEFAULT_SETTINGS["auto_approve"])

    def accept_if_valid(self):
        if self.source() == SOURCE_GGUF:
            from cryspy_editor.widgets.assistant import flag_llama_cpp
            if not flag_llama_cpp:
                QtWidgets.QMessageBox.information(self, "AI assistant", INSTALL_HINT)
                return
            if not os.path.isfile(self.model_path()):
                QtWidgets.QMessageBox.warning(
                    self, "AI assistant",
                    "Choose an existing model file (*.gguf).")
                return
        elif self.server_model() == "":
            QtWidgets.QMessageBox.warning(
                self, "AI assistant", "Give the model of the server (List models shows them).")
            return
        self.accept()

    def model_path(self) -> str:
        return self.line_model_path.text().strip()

    def settings(self) -> dict:
        return {
            "n_ctx": self.sb_n_ctx.value(),
            "n_threads": self.sb_threads.value(),
            "n_gpu_layers": self.sb_gpu_layers.value(),
            "max_tokens": self.sb_max_tokens.value(),
            "temperature": self.dsb_temperature.value(),
            "max_steps": self.sb_max_steps.value(),
            "thinking": bool(self.check_thinking.isChecked()),
            "max_thinking_tokens": self.sb_max_thinking.value(),
            "auto_approve": [action_class for action_class, check in self.d_check_approve.items()
                             if check.isChecked()],
        }


class LoadWorker(QObject):
    """Loads the model in a background thread."""

    finished = pyqtSignal(object)  # emits Assistant
    error = pyqtSignal(str)

    def __init__(self, d_model, settings: dict = None):
        """d_model: see assistant_models.create_model; a text is the path
        of a GGUF file."""
        super().__init__()
        if isinstance(d_model, str):
            d_model = {"source": SOURCE_GGUF, "model_path": d_model}
        self.d_model = d_model
        self.settings = settings
        self.assistant = None

    def run(self):
        try:
            from cryspy_editor.widgets.assistant_models import create_model
            # kept here too: shutdown frees it if the window never gets it
            self.assistant = Assistant(create_model(self.d_model, self.settings))
            self.finished.emit(self.assistant)
        except BaseException as e:  # noqa: BLE001 - the thread must end with a signal
            traceback.print_exc()
            self.error.emit(f"{type(e).__name__}: {e}")


# the progress of a long action is shown at most every PROGRESS_INTERVAL s
PROGRESS_INTERVAL = 0.5
# the report of R&R is shown again at most once in this time (ms): the tree
# and the tabs of a large file are slow to make, and the user works there
RR_RENEW_INTERVAL = 3000


def form_progress_text(info: dict) -> str:
    """Placeholder text of an iteration of a long action ('Stop' ends it)."""
    if info.get("label"):  # index_documents: "Reading documents 3/40"
        s_step = f" {info.get('step', 0)}/{info['n_step']}" if info.get("n_step") else ""
        return f"{info['label']}{s_step} ... (Stop ends it)"
    ls_out = [f"Iteration {info['iteration']}" if "iteration" in info else "Working"]
    if info.get("n_step"):  # refine_one_by_one: the parameter being tried
        ls_out.insert(0, f"Parameter {info.get('step', 0)}/{info['n_step']}")
    if info.get("chi_sq_per_n") is not None:
        ls_out.append(f"chi²/n = {float(info['chi_sq_per_n']):.4g}")
    return ", ".join(ls_out) + " ... (Stop ends it)"


def take_link(text: str, token: int, n_link: int):
    """Number of the button of a link 'act:<token>:<number>' of the last
    reply, else None (an old button or another link)."""
    l_part = text.split(":")
    if len(l_part) != 3 or l_part[0] != "act" or not l_part[1].isdigit() or not l_part[2].isdigit():
        return None
    if int(l_part[1]) != token or int(l_part[2]) >= n_link:
        return None
    return int(l_part[2])


class AskWorker(QObject):
    """Runs Assistant.ask in a background thread: the model and the tools
    of CrysPy work on the object there; the window reads the object only
    after the reply."""

    finished = pyqtSignal(dict)  # emits the result of Assistant.ask
    error = pyqtSignal(str)
    action_started = pyqtSignal(str)
    step_text = pyqtSignal(str)  # a step of the work by a recipe, as it goes
    thinking_text = pyqtSignal(str)  # the thinking of the model as it goes, "" starts a reply
    progress_text = pyqtSignal(str)  # iterations of a long action (refinement)

    def __init__(self, assistant: Assistant, question: str, cryspy_object):
        super().__init__()
        self.assistant = assistant
        self.question = question
        self.cryspy_object = cryspy_object
        self.time_progress = 0.

    def on_progress(self, info: dict):
        """An iteration of a long action (in the worker thread): shown at
        most twice a second; Stop ends the action at once (False)."""
        now = time.monotonic()
        if now - self.time_progress > PROGRESS_INTERVAL:
            self.time_progress = now
            self.progress_text.emit(form_progress_text(info))
        return not getattr(self.assistant, "flag_stop", False)

    def run(self):
        model = self.assistant.model
        if model is not None and hasattr(model, "on_thinking"):
            model.on_thinking = self.thinking_text.emit
        set_progress(self.on_progress)
        try:
            self.finished.emit(self.assistant.ask(
                self.question, self.cryspy_object, on_action=self.action_started.emit,
                on_step=self.step_text.emit))
        except BaseException as e:  # noqa: BLE001 - the thread must end with a signal
            traceback.print_exc()
            self.error.emit(f"{type(e).__name__}: {e}")
        finally:
            set_progress(None)
            if model is not None and hasattr(model, "on_thinking"):
                model.on_thinking = None


class RockAndRollWorker(QObject):
    """Runs RockAndRoll.next_turn in a background thread: R&R reads the
    reply of the assistant and gives its next request (it does not touch
    the object; the window writes its report)."""

    finished = pyqtSignal(dict)  # {"request", "stop", "analysis"} of RockAndRoll.next_turn
    error = pyqtSignal(str)
    thinking_text = pyqtSignal(str)

    def __init__(self, rock_and_roll: RockAndRoll, reply: Optional[dict]):
        super().__init__()
        self.rock_and_roll = rock_and_roll
        self.reply = reply

    def run(self):
        model = self.rock_and_roll.model
        if model is not None and hasattr(model, "on_thinking"):
            model.on_thinking = self.thinking_text.emit
        try:
            self.finished.emit(self.rock_and_roll.next_turn(self.reply))
        except BaseException as e:  # noqa: BLE001 - the thread must end with a signal
            traceback.print_exc()
            self.error.emit(f"{type(e).__name__}: {e}")
        finally:
            if model is not None and hasattr(model, "on_thinking"):
                model.on_thinking = None


class AskEdit(QtWidgets.QPlainTextEdit):
    """The request of the user in several lines (an algorithm described in
    words is long): Enter sends it, Shift+Enter starts a new line, the
    field grows with the text. It has the part of the QLineEdit API the
    window uses: text, setText, returnPressed, textEdited (typing only) and
    setCompleter (the list is filtered by the window, on_text_edited)."""

    returnPressed = pyqtSignal()
    textEdited = pyqtSignal(str)
    N_LINES_MIN = 3
    N_LINES_MAX = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabChangesFocus(True)
        self.setToolTip("Enter sends the request, Shift+Enter starts a new line.")
        self.document().contentsChanged.connect(self.fit_height)
        self.fit_height()

    def text(self) -> str:
        return self.toPlainText()

    def setText(self, text: str):
        self.setPlainText(text)
        self.moveCursor(QtGui.QTextCursor.End)

    def setCompleter(self, completer: QtWidgets.QCompleter):
        completer.setWidget(self)

    def keyPressEvent(self, event):
        if (event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter)
                and not event.modifiers() & QtCore.Qt.ShiftModifier):
            self.returnPressed.emit()
            return
        text = self.toPlainText()
        super().keyPressEvent(event)
        if self.toPlainText() != text:
            self.textEdited.emit(self.toPlainText())

    def fit_height(self):
        """From N_LINES_MIN to N_LINES_MAX lines, as the text needs."""
        n_line = int(self.document().size().height())
        n_line = min(max(n_line, self.N_LINES_MIN), self.N_LINES_MAX)
        margins = self.contentsMargins()
        height = (n_line * self.fontMetrics().lineSpacing() + 2 * self.document().documentMargin()
                  + margins.top() + margins.bottom() + 2)
        self.setFixedHeight(int(height))


class AssistantWindow(QtWidgets.QWidget):
    """Chat with the assistant in a window of its own. Closing hides it, so
    that the chat, the size and the position stay for the session."""

    signal_object_changed = pyqtSignal()
    signal_model_loaded = pyqtSignal(str)  # model path, empty if failed
    # R&R wrote the report: the main window shows it; True when the item
    # _report_md was added (the tree of the object changes)
    signal_report_changed = pyqtSignal(bool)
    signal_book_full = pyqtSignal()  # the book of complaints is full: told once (AssistantController)

    def __init__(self, take_cryspy_object=None, parent=None, undo=None, peek_cryspy_object=None,
                 keep_model=None, restore_model=None):
        super().__init__(parent, QtCore.Qt.Window)
        # undo() -> bool: the object goes back to the state before the last
        # change of the assistant; peek_cryspy_object() -> the object, without
        # keeping its state in History (for the proposed requests and the
        # report of Rock and Roll); keep_model(name) -> rcif text: the model
        # R&R saves is kept in History; restore_model(name, text) -> bool: a
        # model R&R saved replaces the object
        self.undo = undo
        self.peek_cryspy_object = peek_cryspy_object
        self.keep_model = keep_model
        self.restore_model = restore_model
        # buttons in the chat are links "act:<token>:<number>"; only those of
        # the last reply work (the token changes with every reply)
        self.link_token = 0
        self.l_link = []
        self.setWindowTitle(WINDOW_TITLE)
        self.resize(600, 500)
        self.assistant = None
        self.assistant_no_model = None  # '@name' commands without a model
        self.take_cryspy_object = take_cryspy_object
        self.thread = None
        self.worker = None
        self.next_step = None  # started when the running thread has ended (_after_thread)
        # Rock and Roll: the session of R&R, the Stop of the person, and the
        # renewals of the view of its report (renew_report)
        self.rock_and_roll: Optional[RockAndRoll] = None
        self.flag_rr_stop = False
        self.flag_report_pending, self.flag_report_new_item = False, False
        self.timer_report = QtCore.QTimer(self)
        self.timer_report.setSingleShot(True)
        self.timer_report.setInterval(RR_RENEW_INTERVAL)
        self.timer_report.timeout.connect(self.on_report_timer)

        layout = QtWidgets.QVBoxLayout(self)

        layout_title = QtWidgets.QHBoxLayout()
        self.label_model = QtWidgets.QLabel("No model loaded")
        # a long model name is cut, not widening the window
        self.label_model.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        layout_title.addWidget(self.label_model, 1)
        # the thinking of a thinking model, apart from the answers
        self.button_thoughts = QtWidgets.QPushButton("Thoughts")
        self.button_thoughts.setCheckable(True)
        self.button_thoughts.setToolTip("Show the thinking of the model (when the thinking is turned on)")
        self.button_thoughts.toggled.connect(self.show_thoughts)
        layout_title.addWidget(self.button_thoughts)
        self.button_clear = QtWidgets.QPushButton("Clear chat")
        self.button_clear.clicked.connect(self.clear_chat)
        layout_title.addWidget(self.button_clear)
        layout.addLayout(layout_title)

        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical, self)
        # a browser for the links (buttons); a click must not open them as pages
        self.history_view = QtWidgets.QTextBrowser(self.splitter)
        self.history_view.setOpenLinks(False)
        self.history_view.setOpenExternalLinks(False)
        self.history_view.anchorClicked.connect(self.on_link)
        # 'Save chat...' in the context menu: no wider title bar
        self.history_view.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.history_view.customContextMenuRequested.connect(self.show_history_menu)
        self.history_view.setPlaceholderText(EXAMPLES)
        self.thoughts_view = QtWidgets.QPlainTextEdit(self.splitter)
        self.thoughts_view.setReadOnly(True)
        self.thoughts_view.setPlaceholderText("Thoughts of the model: shown as it thinks.")
        self.thoughts_view.setVisible(False)
        self.splitter.addWidget(self.history_view)
        self.splitter.addWidget(self.thoughts_view)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        layout.addWidget(self.splitter)

        self.input_line = AskEdit(self)
        self.input_line.setPlaceholderText(PLACEHOLDER)
        self.input_line.returnPressed.connect(self.on_send)
        self.input_line.textEdited.connect(self.on_text_edited)
        # '@' proposes the recipes and the actions with their descriptions
        self.completer = QtWidgets.QCompleter(QtGui.QStandardItemModel(self), self)
        self.completer.setCompletionRole(QtCore.Qt.UserRole)
        self.completer.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        self.completer.setMaxVisibleItems(12)
        self.input_line.setCompleter(self.completer)
        self.completer.activated[QtCore.QModelIndex].connect(
            lambda index: self.input_line.setText(f"{index.data(QtCore.Qt.UserRole)} "))
        # Tab and Shift+Tab go through the proposed names instead of moving the focus
        self.input_line.installEventFilter(self)
        self.completer.popup().installEventFilter(self)
        self.update_completions()
        layout_input = QtWidgets.QHBoxLayout()
        layout_input.addWidget(self.input_line, 1)
        layout_buttons = QtWidgets.QVBoxLayout()
        # Act, Plan (Assistant.ask_plan) or Rock and Roll (R&R asks the assistant in
        # place of the person, assistant_rock_and_roll): choosing it starts nothing
        self.combo_mode = QtWidgets.QComboBox()
        for index, (key, label, tooltip) in enumerate(L_MODES):
            self.combo_mode.addItem(label, key)
            self.combo_mode.setItemData(index, tooltip, QtCore.Qt.ToolTipRole)
        self.combo_mode.setToolTip("\n".join(tooltip for _, _, tooltip in L_MODES))
        self.combo_mode.activated[int].connect(self.on_mode_chosen)
        layout_buttons.addWidget(self.combo_mode, 0, QtCore.Qt.AlignBottom)
        # the step-by-step work of the assistant stops after the running action
        self.button_stop = QtWidgets.QPushButton("Stop")
        self.button_stop.setToolTip("Stop the step-by-step work after the running action")
        self.button_stop.clicked.connect(self.on_stop)
        self.button_stop.setEnabled(False)
        layout_buttons.addWidget(self.button_stop, 0, QtCore.Qt.AlignBottom)
        layout_input.addLayout(layout_buttons)
        layout.addLayout(layout_input)

    def update_completions(self):
        """The recipes (they may be changed in the window of recipes) and
        the actions: '@name' is completed, 'name: description' is shown."""
        model = self.completer.model()
        model.clear()
        for command, description in form_completions():
            item = QtGui.QStandardItem(f"{command}  {description}")
            item.setData(command, QtCore.Qt.UserRole)
            item.setToolTip(description)
            model.appendRow(item)

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.KeyPress and watched in (self.completer.popup(), self.input_line):
            if event.key() in (QtCore.Qt.Key_Tab, QtCore.Qt.Key_Backtab):
                if self.cycle_completion(event.key() == QtCore.Qt.Key_Backtab):
                    return True
            elif event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and self.take_completion():
                return True
        return super().eventFilter(watched, event)

    def take_completion(self) -> bool:
        """Enter on a proposed name writes it in the input line, followed by
        a space for the arguments; the next Enter sends the request."""
        popup = self.completer.popup()
        index = popup.currentIndex()
        if not popup.isVisible() or not index.isValid():
            return False
        self.input_line.setText(f"{index.data(QtCore.Qt.UserRole)} ")
        popup.hide()
        return True

    def cycle_completion(self, flag_back: bool = False) -> bool:
        """Highlight the next (previous) proposed name, which is written in
        the input line; Enter takes it. After '@name' without the list the
        list is opened. False when there is nothing to propose: Tab then
        moves the focus as usual."""
        popup = self.completer.popup()
        if not popup.isVisible():
            text = self.input_line.text()
            if not text.startswith(COMMAND_PREFIX) or " " in text:
                return False
            self.completer.setCompletionPrefix(text)
            if self.completer.completionCount() == 0:
                return False
            self.completer.complete()
        n_row = self.completer.completionCount()
        if n_row == 0:
            return False
        row = popup.currentIndex().row()
        if row < 0:
            row = n_row - 1 if flag_back else 0
        else:
            row = (row + (-1 if flag_back else 1)) % n_row
        index = self.completer.completionModel().index(row, 0)
        popup.setCurrentIndex(index)
        popup.scrollTo(index)
        self.input_line.setText(index.data(QtCore.Qt.UserRole))
        return True

    def on_text_edited(self, text: str):
        """Typing '@name' proposes the recipes and actions starting with it."""
        if text == COMMAND_PREFIX:
            self.update_completions()
        popup = self.completer.popup()
        if not text.startswith(COMMAND_PREFIX) or any(char.isspace() for char in text):
            popup.hide()
            return
        self.completer.setCompletionPrefix(text)
        if self.completer.completionCount() == 0:
            popup.hide()
        else:
            self.completer.complete()

    def take_assistant(self):
        """The assistant with the model, or one without a model for the
        commands '@name' and the question 'what can you do?'."""
        if self.assistant is not None:
            return self.assistant
        if self.assistant_no_model is None:
            self.assistant_no_model = Assistant(None)
        return self.assistant_no_model

    def show_window(self):
        """Show the window, or raise it if it is already open."""
        if self.history_view.document().isEmpty():
            self.show_requests()
        self.show()
        self.raise_()
        self.activateWindow()

    def is_busy(self) -> bool:
        return self.thread is not None

    def _start_thread(self, worker, on_finished, on_error):
        self.thread = QThread()
        error_guard.prepare_thread(self.thread)  # 512 KB on macOS by default
        self.worker = worker
        worker.moveToThread(self.thread)
        self.thread.started.connect(worker.run)
        worker.finished.connect(on_finished)
        worker.error.connect(on_error)
        worker.finished.connect(self.thread.quit)
        worker.error.connect(self.thread.quit)
        self.thread.finished.connect(self._thread_done)
        self.thread.start()

    def _thread_done(self):
        self.thread.deleteLater()
        self.thread = None
        self.worker = None
        next_step, self.next_step = self.next_step, None
        if next_step is not None:
            next_step()

    def _after_thread(self, step):
        """step() when the running thread has ended, or now: a step of Rock
        and Roll starts from the result of the step before, whose thread and
        worker must not be deleted while their queued signals still come."""
        if self.thread is None:
            step()
        else:
            self.next_step = step

    def load_model(self, d_model, settings: dict = None):
        """d_model: see LoadWorker."""
        if self.is_busy():
            return
        self.assistant = None
        self.input_line.setEnabled(False)
        if isinstance(d_model, str):
            s_model = d_model
        elif d_model.get("source", SOURCE_GGUF) == SOURCE_GGUF:
            s_model = d_model.get("model_path", "")
        else:
            s_model = f"{d_model.get('model', '')} from {d_model.get('url', '')}"
        self.label_model.setText(f"Loading {s_model} ...")
        self._start_thread(
            LoadWorker(d_model, settings), self.on_model_loaded,
            self.on_model_error)

    def unload_model(self):
        if self.is_busy():
            return
        self._free_model()
        self.label_model.setText("No model loaded")

    def _free_model(self):
        assistant, self.assistant = self.assistant, None
        if assistant is not None:
            assistant.close()

    def shutdown(self):
        """Before the program exits: wait for the running request or load
        and free the model, so that llama.cpp does not abort at exit."""
        self.next_step = None
        thread, worker = self.thread, self.worker
        self.thread = None
        self.worker = None
        if thread is not None:
            # no queued slot of the finished thread may run later: with
            # self.thread None, _thread_done would raise and PyQt aborts
            thread.finished.disconnect()
            worker.finished.disconnect()
            worker.error.disconnect()
            thread.quit()
            thread.wait()
            thread.deleteLater()
            # the result of a load finished now never reaches the window
            loaded = getattr(worker, "assistant", None)
            if loaded is not None and loaded is not self.assistant:
                loaded.close()
        self._free_model()

    def on_model_loaded(self, assistant: Assistant):
        self.assistant = assistant
        flag_thinking = bool(getattr(assistant.model, "flag_thinking", False))
        s_thinking = " (thinking)" if flag_thinking else ""
        self.label_model.setText(f"Model: {assistant.model_name}{s_thinking}")
        self.button_thoughts.setChecked(flag_thinking)
        self.input_line.setEnabled(True)
        self.input_line.setFocus()
        self.signal_model_loaded.emit(assistant.model_name)

    def on_model_error(self, msg: str):
        self.label_model.setText("No model loaded")
        self.append_history("Error", msg)
        self.input_line.setEnabled(True)
        self.signal_model_loaded.emit("")

    def show_thoughts(self, flag: bool):
        self.thoughts_view.setVisible(flag)

    def append_thinking(self, text: str):
        """The thinking of the model as it goes; "" starts the thinking of a
        new reply."""
        cursor = self.thoughts_view.textCursor()
        cursor.movePosition(QtGui.QTextCursor.End)
        if text == "":
            if not self.thoughts_view.document().isEmpty():
                cursor.insertText("\n\n" + "-" * 40 + "\n")
        else:
            cursor.insertText(text)
        self.thoughts_view.setTextCursor(cursor)
        self.thoughts_view.ensureCursorVisible()

    def clear_chat(self):
        self.history_view.clear()
        self.thoughts_view.clear()
        if self.assistant is not None:
            self.assistant.clear_history()
        self.show_requests()

    def show_history_menu(self, position):
        menu = self.history_view.createStandardContextMenu(position)
        menu.addSeparator()
        action = menu.addAction("Save chat...")
        action.setToolTip("Save the chat as a text file (e.g. for the lab notebook)")
        action.triggered.connect(self.save_chat)
        menu.exec_(self.history_view.viewport().mapToGlobal(position))

    def save_chat(self):
        file_name, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save chat", "assistant_chat.txt", "Text files (*.txt *.md);;All files (*)")
        if not file_name:
            return
        try:
            with open(file_name, "w", encoding="utf-8") as fid:
                fid.write(self.history_view.toPlainText())
        except OSError as error:
            QtWidgets.QMessageBox.warning(self, "Save chat", f"The chat is not saved: {error}")

    def show_requests(self):
        """Requests proposed for the object as buttons (empty chat)."""
        cryspy_object = self.peek_cryspy_object() if self.peek_cryspy_object is not None else None
        l_request = suggest_requests(cryspy_object)
        if l_request:
            self.append_links([("request", label, request) for label, request in l_request],
                              "You could start with:")

    def append_links(self, l_link: list, title: str = ""):
        """Buttons under the last message: l_link = [(kind, label, value)];
        kind "answer" and "request" send value as typed text, "undo" calls
        undo(). The buttons of earlier messages stop working."""
        self.link_token += 1
        self.l_link = list(l_link)
        ls_html = [f"<a href='act:{self.link_token}:{number}' style='text-decoration: none'>"
                   f"[{html.escape(label)}]</a>" for number, (_, label, _) in enumerate(l_link)]
        s_title = f"{html.escape(title)} " if title else ""
        self.history_view.append(f"<p>{s_title}{'&nbsp;&nbsp;'.join(ls_html)}</p>")
        self.history_view.moveCursor(QtGui.QTextCursor.End)

    def on_link(self, url):
        """A click on a button of the chat."""
        link = take_link(url.toString(), self.link_token, len(self.l_link))
        if link is None or self.is_busy():
            return
        kind, label, value = self.l_link[link]
        self.l_link = []  # one click per reply
        if kind == "undo":
            if self.undo is not None and self.undo():
                self.append_history("You", label)
                self.append_history("AI", "The object is as it was before the last change of the assistant "
                                          "(History menu has all states).")
            return
        self.input_line.setText(value)
        self.on_send()

    def append_history(self, role: str, text: str):
        # escape: replies contain CIF text and '<' signs
        self.history_view.append(
            f"<b>{html.escape(role)}:</b>"
            f"<pre style='white-space: pre-wrap'>{html.escape(text)}</pre>")

    def append_step(self, text: str):
        """A step of the work by a recipe, shown as it goes."""
        self.history_view.append(f"<pre style='white-space: pre-wrap'>{html.escape(text)}</pre>")
        self.history_view.moveCursor(QtGui.QTextCursor.End)

    def mode(self) -> str:
        """MODE_ACT, MODE_PLAN or MODE_RR chosen in the window."""
        return self.combo_mode.currentData() or MODE_ACT

    def set_mode(self, mode: str):
        """Choose the mode without starting anything (settings at start)."""
        index = self.combo_mode.findData(mode)
        self.combo_mode.setCurrentIndex(max(index, 0))
        self.input_line.setPlaceholderText(PLACEHOLDER_RR if self.mode() == MODE_RR else PLACEHOLDER)

    def on_mode_chosen(self, index: int):
        """The user chose a mode in the list: Rock and Roll starts at once,
        with the words typed in the input line as the goal of R&R (at
        its end the mode is Act again, so a next request never starts it)."""
        self.input_line.setPlaceholderText(PLACEHOLDER_RR if self.mode() == MODE_RR else PLACEHOLDER)
        if self.mode() == MODE_RR and not self.is_busy() and not self.take_assistant().is_asking():
            remark = self.input_line.text().strip()
            self.input_line.clear()
            self.start_rock_and_roll(remark)

    def start_rock_and_roll(self, remark: str = ""):
        """Rock and Roll: R&R (RockAndRoll) takes the place of the person in
        the chat; a goal typed by the person is shown under 'You:' and
        given to R&R for the whole session."""
        if self.is_busy():
            return
        if remark:
            self.append_history("You", remark)
        assistant = self.take_assistant()
        cryspy_object = self.peek_cryspy_object() if self.peek_cryspy_object is not None else None
        text = None
        if assistant.model is None:
            text = NO_MODEL
        elif cryspy_object is None or not getattr(cryspy_object, "items", []):
            text = RR_NO_FILE
        if text is not None:
            self.append_history("AI", text)
            self.set_mode(MODE_ACT)
            return
        self.rock_and_roll = RockAndRoll(assistant.model, take_report_text(cryspy_object), remark=remark,
                                         assistant=form_assistant_guide(cryspy_object))
        self.flag_rr_stop = False
        assistant.flag_rock_and_roll = True
        self.run_rock_and_roll_turn(None)

    def run_rock_and_roll_turn(self, reply: Optional[dict]):
        """R&R reads the reply of the assistant (None at the start) in a
        thread and gives its next request (on_rock_and_roll_turn)."""
        self._set_working(PLACEHOLDER_RR_THINKING)
        worker = RockAndRollWorker(self.rock_and_roll, reply)
        worker.thinking_text.connect(self.append_thinking)
        self._start_thread(worker, self.on_rock_and_roll_turn, self.on_rock_and_roll_error)

    def on_rock_and_roll_turn(self, turn: dict):
        """The request of R&R is sent to the assistant as a request of the
        person, under 'R&R:'; or Rock and Roll ends. The models R&R saves,
        brings back or chooses are handled first."""
        self.apply_rock_and_roll_models(turn)
        self.write_report(self.rock_and_roll.report_text())
        if self.flag_rr_stop:
            self.finish_rock_and_roll(RR_STOPPED)
        elif turn["stop"]:
            self.finish_rock_and_roll(turn["stop"])
        else:
            self.append_history(RR_LABEL, turn["request"])
            self._after_thread(lambda: self._start_request(turn["request"]))

    def apply_rock_and_roll_models(self, turn: dict):
        """Save the model of the file (in History, with chi_sq/n of every
        experiment by the program), bring a saved one back, record the
        chosen one: in this order, in the thread of the window. The report
        is not brought back with a model: R&R writes it again after."""
        rock_and_roll = self.rock_and_roll
        cryspy_object = self.peek_cryspy_object() if self.peek_cryspy_object is not None else None
        if turn.get("save_model") and cryspy_object is not None:
            name, why = turn["save_model"]
            try:
                text = self.keep_model(name) if self.keep_model is not None else cryspy_object.to_cif()
            except Exception as error:  # noqa: BLE001 - R&R is told and goes on
                text, reason = "", str(error)
            else:
                reason = "a procedure changes the object now"
            if text:
                rock_and_roll.add_model(name, why, text, form_fit_line(cryspy_object))
            else:
                rock_and_roll.add_note(RR_MODEL_FAILED.format(name=name, action="saved", reason=reason))
        name_restore = turn.get("restore_model")
        name_choose, why_choose = turn.get("choose_model") or ("", "")
        flag_chosen_restored, reason = False, ""
        if name_choose and not turn.get("flag_restore_chosen", True):
            reason = "the assistant waited for an answer"
        for name in (name_restore, "" if reason else name_choose):
            text = rock_and_roll.take_model_text(name) if name else ""
            if not text:
                continue
            if self.restore_model is not None and self.restore_model(name, text):
                rock_and_roll.add_restored(name)
                flag_chosen_restored = name == name_choose  # the main window shows the object
            else:
                reason = "the program could not change the object (a procedure runs)"
                rock_and_roll.add_note(RR_MODEL_FAILED.format(name=name, action="brought back", reason=reason))
        if name_choose:
            cryspy_object = self.peek_cryspy_object() if self.peek_cryspy_object is not None else None
            fit = form_fit_line(cryspy_object) if flag_chosen_restored and cryspy_object is not None else ""
            rock_and_roll.add_choice(name_choose, why_choose, fit, flag_chosen_restored, reason)

    def on_rock_and_roll_error(self, msg: str):
        self.append_history("Error", msg)
        self.finish_rock_and_roll(f"error of {RR_LABEL}: {msg}")

    def finish_rock_and_roll(self, reason: str):
        """The end of a session: the state of the model, the figures of the
        object when it was calculated, the last line of the log; the mode is Act again, so that
        the next request is an ordinary one."""
        rock_and_roll, self.rock_and_roll = self.rock_and_roll, None
        assistant = self.take_assistant()
        assistant.flag_rock_and_roll = False
        cryspy_object = self.peek_cryspy_object() if self.peek_cryspy_object is not None else None
        if cryspy_object is not None:  # calculates the object: before its figures
            rock_and_roll.set_state(form_state_markdown(cryspy_object, rock_and_roll.session))
        if rock_and_roll.flag_calculated and cryspy_object is not None:  # matplotlib: in this thread
            rock_and_roll.set_figures(take_session_figures(cryspy_object, rock_and_roll.session))
        rock_and_roll.finish(reason)
        self.write_report(rock_and_roll.report_text())
        if self.flag_report_pending:
            self.renew_report()
        self.timer_report.stop()
        self.flag_report_pending, self.flag_report_new_item = False, False
        self.append_history(RR_LABEL, RR_END.format(reason=reason))
        self.set_mode(MODE_ACT)
        self._ready_for_input(assistant.is_asking())

    def on_send(self):
        question = self.input_line.text().strip()
        if question == "" or self.is_busy():
            return
        if self.mode() == MODE_RR and not self.take_assistant().is_asking():
            self.input_line.clear()
            self.start_rock_and_roll(question)
            return
        self.append_history("You", question)
        self._start_request(question)

    def _set_working(self, placeholder: str):
        """The window waits for a reply: only Stop works."""
        self.thoughts_view.clear()  # the thinking of this request only
        self.input_line.clear()
        self.input_line.setEnabled(False)
        self.combo_mode.setEnabled(False)
        self.input_line.setPlaceholderText(placeholder)
        self.button_stop.setEnabled(not self.flag_rr_stop)

    def _start_request(self, question: str):
        assistant = self.take_assistant()
        assistant.flag_plan_mode = self.mode() == MODE_PLAN
        self._set_working("Thinking...")
        cryspy_object = None
        if self.take_cryspy_object is not None:
            cryspy_object = self.take_cryspy_object()
        worker = AskWorker(assistant, question, cryspy_object)
        worker.action_started.connect(
            lambda action: self.input_line.setPlaceholderText(f"Running '{action}'... (Stop ends the work)"))
        worker.step_text.connect(self.append_step)
        worker.thinking_text.connect(self.append_thinking)
        worker.progress_text.connect(self.input_line.setPlaceholderText)
        self._start_thread(worker, self.on_reply, self.on_error)

    def on_stop(self):
        if self.rock_and_roll is not None:  # Rock and Roll ends after the running step
            self.flag_rr_stop = True
            if isinstance(self.worker, AskWorker):
                self.worker.assistant.request_stop()
            self.button_stop.setEnabled(False)
            self.input_line.setPlaceholderText(f"Stopping {MODE_NAME} after the running step...")
        elif isinstance(self.worker, AskWorker):
            self.worker.assistant.request_stop()
            self.button_stop.setEnabled(False)
            self.input_line.setPlaceholderText("Stopping after the running action...")

    def _ready_for_input(self, flag_question: bool = False):
        self.button_stop.setEnabled(False)
        self.input_line.setEnabled(True)
        self.combo_mode.setEnabled(True)
        if flag_question:
            self.input_line.setPlaceholderText(PLACEHOLDER_ANSWER)
        else:
            self.input_line.setPlaceholderText(PLACEHOLDER_RR if self.mode() == MODE_RR else PLACEHOLDER)
        self.input_line.setFocus()

    def write_report(self, text: str) -> bool:
        """The report of R&R written into the object of the file, in the
        thread of the window and while no request runs; the main window
        shows it at once, or after RR_RENEW_INTERVAL when it was renewed
        just before."""
        cryspy_object = self.peek_cryspy_object() if self.peek_cryspy_object is not None else None
        if cryspy_object is None or not text:
            return False
        self.flag_report_new_item |= cryspy_object[REPORT_NAME] is None
        set_report_text(cryspy_object, text)
        self.flag_report_pending = True
        if not self.timer_report.isActive():
            self.renew_report()
        return True

    def renew_report(self):
        flag_new_item = self.flag_report_new_item
        self.flag_report_pending, self.flag_report_new_item = False, False
        self.timer_report.start()
        self.signal_report_changed.emit(flag_new_item)

    def on_report_timer(self):
        if self.flag_report_pending:
            self.renew_report()

    def take_answer_options(self) -> list:
        """The possible answers of the question the assistant asks."""
        dialog = getattr(self.take_assistant(), "dialog", None)
        if dialog is None or not hasattr(dialog, "current_options"):
            return []
        return list(dialog.current_options())

    def check_book_full(self):
        """Tell once that the book of complaints is full; again after it was
        cleared and filled again."""
        flag_full = is_book_full()
        if flag_full and not getattr(self, "flag_book_full_told", False):
            self.signal_book_full.emit()
        self.flag_book_full_told = flag_full

    def on_reply(self, result: dict):
        self.check_book_full()
        self.append_history("AI", result["text"])
        flag_question = bool(result.get("question", False))
        if result.get("flag_object_changed", False):
            self.signal_object_changed.emit()
        if self.rock_and_roll is not None:  # R&R reads the reply and answers it
            l_option = self.take_answer_options() if flag_question else []
            self.rock_and_roll.add_reply(result)
            self.write_report(self.rock_and_roll.report_text())
            if self.flag_rr_stop:
                self.finish_rock_and_roll(RR_STOPPED)
            else:
                cryspy_object = self.peek_cryspy_object() if self.peek_cryspy_object is not None else None
                reply = dict(result, answer_options=[answer for _, answer in l_option],
                             data_blocks=form_data_blocks_text(cryspy_object))
                self._after_thread(lambda: self.run_rock_and_roll_turn(reply))
            return
        self._ready_for_input(flag_question)
        l_link = []
        if flag_question:
            l_link = [("answer", label, answer) for label, answer in self.take_answer_options()]
        # possible answers of a question written in the answer of the model: a click
        # sends one as the next request, another answer is typed
        l_link.extend(("request", shorten(option, N_MAX_BUTTON), option) for option in result.get("options", []))
        if result.get("plan", False):
            l_link = [("request", "Run the plan", f"@{RUN_PLAN}"), ("request", "Save as recipe", f"@{SAVE_PLAN}")]
        if result.get("flag_object_changed", False) and self.undo is not None:
            l_link.append(("undo", "Undo this change", ""))
        if l_link:
            self.append_links(l_link)

    def on_error(self, msg: str):
        self.append_history("Error", msg)
        if self.rock_and_roll is not None:
            self.finish_rock_and_roll(f"error of the assistant: {msg}")
            return
        self._ready_for_input(self.take_assistant().is_asking())


def take_saved_mode(d_setup: dict) -> str:
    """The mode of the last session: Act or Plan ("assistant_plan_mode" of
    older versions is Plan). R&R is not taken again: it would start the
    analysis by itself at the next request."""
    mode = d_setup.get("assistant_mode")
    if mode is None:
        mode = MODE_PLAN if d_setup.get("assistant_plan_mode", False) else MODE_ACT
    return MODE_PLAN if mode == MODE_PLAN else MODE_ACT


BOOK_FULL = ("The book of complaints and suggestions is full ({n} complaints): nothing more is collected.\n\n"
             "Send it to the developers now (then clear it in its window and the collection goes on), "
             "or delete it and stop collecting.")


class AssistantController(QObject):
    """Menu "AI assistant" of the main window: Load local model, Show
    assistant, Unload model; loads the model of the last session at start.

    d_setup keys (kept from older versions): llm_model_path, llm_settings,
    llm_autoload; assistant_window_visible; llm_source, llm_server_url,
    llm_server_model (Ollama or another server).
    """

    def __init__(self, main_window, d_setup: dict, save_settings, take_cryspy_object, on_object_changed):
        super().__init__(main_window)
        self.main_window = main_window
        self.d_setup = d_setup
        self.save_settings = save_settings
        self.window = AssistantWindow(
            take_cryspy_object=take_cryspy_object, parent=main_window,
            undo=getattr(main_window, "undo_assistant_change", None),
            peek_cryspy_object=lambda: getattr(main_window, "rcif_object", None),
            keep_model=getattr(main_window, "keep_rr_model", None),
            restore_model=getattr(main_window, "restore_rr_model", None))
        self.window.signal_object_changed.connect(on_object_changed)
        self.window.signal_model_loaded.connect(self.on_model_loaded)
        # not in the middle of the reply that filled it: after it is shown
        self.window.signal_book_full.connect(lambda: QtCore.QTimer.singleShot(0, self.on_book_full))
        # the report grows as R&R works: the main window shows it again
        renew = getattr(main_window, "renew_report_view", None)
        if renew is not None:
            self.window.signal_report_changed.connect(renew)
        self.window.set_mode(take_saved_mode(d_setup))
        self.recipe_dialog = None
        self.documents_dialog = None
        self.complaints_dialog = None
        init_user_recipe_folder()
        init_documents(d_setup)
        app = QtWidgets.QApplication.instance()
        if app is not None:
            # also when the program quits without closing the main window
            app.aboutToQuit.connect(self.shutdown)

    def init_menu(self, menu_bar):
        menu_ai = menu_bar.addMenu("AI assistant")
        load_action = menu_ai.addAction("Load model (GGUF file or Ollama)...")
        load_action.setStatusTip(
            "Choose a chat model (a GGUF file or a model of Ollama) and its settings; "
            "it runs on this computer.")
        load_action.triggered.connect(self.choose_model)
        show_action = menu_ai.addAction("Show assistant")
        show_action.triggered.connect(self.show_window)
        unload_action = menu_ai.addAction("Unload model")
        unload_action.triggered.connect(self.unload_model)
        menu_ai.addSeparator()
        recipes_action = menu_ai.addAction("CookBook...")
        recipes_action.setStatusTip(
            "Read, write and edit the recipes: the steps of typical analyses the assistant follows.")
        recipes_action.triggered.connect(self.show_recipes)
        documents_action = menu_ai.addAction("Documents...")
        documents_action.setStatusTip(
            "The folder of your papers, books and reports the assistant searches and cites, "
            "and the embedding model for the search by meaning.")
        documents_action.triggered.connect(self.show_documents)
        complaints_action = menu_ai.addAction("Book of complaints and suggestions...")
        complaints_action.setStatusTip(
            "What makes the work of the AI agents hard, kept with your consent on this computer: read, correct "
            "and send it to the developers.")
        complaints_action.triggered.connect(self.show_complaints)
        return menu_ai

    def take_free_model(self) -> tuple:
        """(the loaded model, "") when the assistant does not use it now, else
        (None, the reason)."""
        assistant = self.window.assistant
        if assistant is None or assistant.model is None:
            return None, "Load a model (menu AI assistant) to summarize the book."
        if self.window.is_busy():
            return None, "The assistant is working: summarize the book when it has answered."
        return assistant.model, ""

    def on_book_full(self):
        """The book of complaints is full and nothing more is collected: send
        it now (the window of the book) or delete it and switch it off."""
        choice = self.ask_book_full()
        if choice == "delete":
            set_complaints_book_on(False, self.d_setup)
            self.save_settings()
            if self.complaints_dialog is not None:
                self.complaints_dialog.set_check(False)
                self.complaints_dialog.load_book()
        elif choice == "send":
            self.show_complaints()

    def ask_book_full(self) -> str:
        """"send", "delete" or "" (the message closed)."""
        box = QtWidgets.QMessageBox(self.main_window)
        box.setWindowTitle("Book of complaints and suggestions")
        box.setIcon(QtWidgets.QMessageBox.Information)
        box.setText(BOOK_FULL.format(n=N_MAX_COMPLAINTS))
        button_send = box.addButton("Send it now...", QtWidgets.QMessageBox.AcceptRole)
        button_delete = box.addButton("Delete it and stop collecting", QtWidgets.QMessageBox.DestructiveRole)
        box.setDefaultButton(button_send)
        box.exec_()
        if box.clickedButton() is button_delete:
            return "delete"
        return "send" if box.clickedButton() is button_send else ""

    def show_complaints(self):
        from cryspy_editor.widgets.complaints_dialog import ComplaintsDialog
        if self.complaints_dialog is None:
            self.complaints_dialog = ComplaintsDialog(self.d_setup, self.save_settings, parent=self.main_window,
                                                      take_model=self.take_free_model)
            self.complaints_dialog.summary_running.connect(lambda flag: self.window.setEnabled(not flag))
        self.complaints_dialog.show_book()

    def show_documents(self):
        from cryspy_editor.widgets.documents_dialog import DocumentsDialog
        self.sync_document_folder()
        if self.documents_dialog is None:
            self.documents_dialog = DocumentsDialog(self.d_setup, self.save_settings, parent=self.main_window)
        self.documents_dialog.show()
        self.documents_dialog.raise_()

    def sync_document_folder(self):
        """Keep the folder of documents given in the chat (search_documents
        asks it when none is set) for the next session."""
        folder = take_document_folder()
        if folder is not None and folder != self.d_setup.get(KEY_FOLDER, ""):
            self.d_setup[KEY_FOLDER] = folder
            self.save_settings()

    def show_recipes(self):
        from cryspy_editor.widgets.recipe_editor import RecipeEditorDialog
        if self.recipe_dialog is None:
            self.recipe_dialog = RecipeEditorDialog(parent=self.main_window)
        else:
            self.recipe_dialog.update_list()
        self.recipe_dialog.show()
        self.recipe_dialog.raise_()

    def show_window(self):
        self.window.show_window()
        self.d_setup["assistant_window_visible"] = True

    def take_model_description(self) -> dict:
        return {"source": self.d_setup.get("llm_source", SOURCE_GGUF),
                "model_path": self.d_setup.get("llm_model_path", ""),
                "url": self.d_setup.get("llm_server_url", ""),
                "model": self.d_setup.get("llm_server_model", "")}

    def choose_model(self):
        if self.window.is_busy():
            QtWidgets.QMessageBox.information(
                self.main_window, WINDOW_TITLE, "The assistant is busy, try again later.")
            return
        dialog = ModelSettingsDialog(
            model_path=self.d_setup.get("llm_model_path", ""),
            settings=self.d_setup.get("llm_settings", None), parent=self.main_window,
            d_model=self.take_model_description())
        if dialog.exec_() == QtWidgets.QDialog.Accepted:
            self.d_setup["llm_settings"] = dialog.settings()
            d_model = dialog.model_description()
            self.d_setup["llm_source"] = d_model["source"]
            if d_model["source"] == SOURCE_GGUF:
                self.d_setup["llm_model_path"] = d_model["model_path"]
            else:
                self.d_setup["llm_server_url"] = d_model["url"]
                self.d_setup["llm_server_model"] = d_model["model"]
            self.show_window()
            self.load_model(d_model)

    def load_model(self, d_model):
        """d_model: see LoadWorker."""
        self.window.load_model(d_model, self.d_setup.get("llm_settings", None))

    def autoload_model(self):
        """Load the model of the last session (a GGUF file if
        llama-cpp-python is installed, or the model of a server); the window
        is shown if it was open then."""
        from cryspy_editor.widgets.assistant import flag_llama_cpp
        d_model = self.take_model_description()
        if not bool(self.d_setup.get("llm_autoload", False)):
            return
        if d_model["source"] == SOURCE_GGUF:
            if not (flag_llama_cpp and os.path.isfile(d_model["model_path"])):
                return
        elif d_model["model"] == "":
            return
        if bool(self.d_setup.get("assistant_window_visible", True)):
            self.window.show_window()
        self.load_model(d_model)

    def unload_model(self):
        if self.window.is_busy():
            return
        self.window.unload_model()
        # keep the path and settings for the dialog, but do not load at start
        self.d_setup["llm_autoload"] = False
        self.save_settings()

    def on_model_loaded(self, model_name: str):
        """model_name is empty when the model was not loaded."""
        self.d_setup["llm_autoload"] = model_name != ""
        self.save_settings()

    def shutdown(self):
        """Free the model before the program exits."""
        if self.documents_dialog is not None:
            self.documents_dialog.wait()
        self.window.shutdown()
        close_embedding()

    def save_window_state(self):
        """Remember for the next session whether the window is open (and
        the folder of documents given in the chat)."""
        self.sync_document_folder()
        self.d_setup["assistant_window_visible"] = self.window.isVisible()
        self.d_setup["assistant_mode"] = self.window.mode()
        self.d_setup.pop("assistant_plan_mode", None)  # the setting of older versions
