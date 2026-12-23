"""History of the rcif object: its text before each change, without Qt.

The main window keeps the last N_HISTORY states, so that the user can go
back when a refinement or an edit went wrong, and apart from them the last
N_MODELS models that Rock and Roll of the AI assistant saved to compare
them (a kept model is a state itself, not the state before a change). The
history lives in memory for the session of the program.
"""
import time
from typing import List, NamedTuple

N_HISTORY = 10
N_MODELS = 10


class HistoryEntry(NamedTuple):
    time: float
    label: str
    text: str
    flag_model: bool = False  # a model kept by its name, not the state before a change

    def title(self) -> str:
        s_time = time.strftime('%H:%M:%S', time.localtime(self.time))
        return f"{s_time}  {self.label}" if self.flag_model else f"{s_time}  before {self.label}"


class RcifHistory:
    """The last states of the rcif object, the newest one last."""

    def __init__(self, n_max: int = N_HISTORY, n_max_models: int = N_MODELS):
        self.n_max = n_max
        self.n_max_models = n_max_models
        self.entries: List[HistoryEntry] = []

    def push(self, label: str, text: str) -> bool:
        """Keep the state before the change `label`. A state equal to the
        newest kept one is not added again: that entry takes the new label
        (the last action tried on it). Returns True if added."""
        if self.entries and self.entries[-1].text == text and not self.entries[-1].flag_model:
            self.entries[-1] = HistoryEntry(time.time(), label, text)
            return False
        self.entries.append(HistoryEntry(time.time(), label, text))
        self.trim()
        return True

    def push_model(self, label: str, text: str):
        """Keep a model by its name `label` (Rock and Roll): it is not merged
        with an equal state, and the states before changes do not push it
        out, only newer models."""
        self.entries.append(HistoryEntry(time.time(), label, text, flag_model=True))
        self.trim()

    def trim(self):
        """The oldest states beyond n_max and the oldest models beyond
        n_max_models go."""
        for flag_model, n_max in ((False, self.n_max), (True, self.n_max_models)):
            l_index = [index for index, entry in enumerate(self.entries) if entry.flag_model == flag_model]
            for index in reversed(l_index[:max(len(l_index) - n_max, 0)]):
                del self.entries[index]

    def clear(self):
        self.entries = []

    def __len__(self) -> int:
        return len(self.entries)
