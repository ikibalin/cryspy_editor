"""History of the rcif object: going back after a failed change."""
import os

from cryspy_editor.history import RcifHistory

DIR_EXAMPLES = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "examples")


def test_history_keeps_last_ten_and_skips_equal_states():
    history = RcifHistory()
    history.push("first", "a")
    assert not history.push("second", "a")
    assert [e.label for e in history.entries] == ["second"]
    for ind in range(15):
        history.push(f"run {ind}", f"text {ind}")
    assert len(history) == 10
    assert history.entries[-1].text == "text 14"
    assert history.entries[0].text == "text 5"


def test_models_of_rock_and_roll_stay_in_history():
    """A model saved by R&R is a state by its name: an equal state does not
    take its place, and the states before changes do not push it out."""
    history = RcifHistory(n_max=3, n_max_models=2)
    history.push_model("model 'chi' of R&R", "a")
    assert history.push("request", "a")
    for ind in range(5):
        history.push(f"run {ind}", f"text {ind}")
    assert [e.label for e in history.entries] == ["model 'chi' of R&R", "run 2", "run 3", "run 4"]
    assert history.entries[0].title().endswith("  model 'chi' of R&R")
    assert history.entries[1].title().endswith("  before run 2")
    history.push_model("model 'g' of R&R", "b")
    history.push_model("model 'cef' of R&R", "c")
    assert [e.label for e in history.entries if e.flag_model] == ["model 'g' of R&R", "model 'cef' of R&R"]


def test_main_window_keeps_and_brings_back_models_of_rock_and_roll(qapp, monkeypatch, tmp_path):
    from cryspy_editor.ceditor import CMainWindow
    monkeypatch.chdir(tmp_path)
    window = CMainWindow()
    try:
        window.d_setup["data_file_name"] = os.path.join(DIR_EXAMPLES, "Fe3O4_5T_powder_1d", "main.rcif")
        window.take_rcif_object_from_d_setup()
        text = window.keep_rr_model("chi")
        assert "_cell_length_a 8.453" in text and window.history.entries[-1].flag_model
        for data in window.rcif_object.items:
            if data.is_attribute("cell"):
                data.cell.length_a = 9.0
        assert window.restore_rr_model("chi", text)
        assert "_cell_length_a 8.453" in window.rcif_object.to_cif()
        assert "_cell_length_a 9.0" in window.history.entries[-1].text  # going back can be undone
        entry_model = next(entry for entry in window.history.entries if entry.flag_model)
        window.restore_history(entry_model)
        assert "The object is the model 'chi' of R&R, kept at" in window.text_edit.toPlainText()
    finally:
        window.close()


def test_go_back_after_run(qapp, monkeypatch, tmp_path):
    from cryspy_editor.ceditor import CMainWindow
    monkeypatch.chdir(tmp_path)
    window = CMainWindow()
    try:
        window.d_setup["data_file_name"] = os.path.join(
            DIR_EXAMPLES, "Fe3O4_5T_powder_1d", "main.rcif")
        window.take_rcif_object_from_d_setup()
        assert len(window.history) == 0

        def change_cell(rcif_object):
            for data in rcif_object.items:
                if data.is_attribute("cell"):
                    data.cell.length_a = 9.0

        window.cthread.function = change_cell
        window.cthread.arguments = (window.rcif_object, )
        window.cthread.start()
        assert window.cthread.wait(10000)
        assert "_cell_length_a 9.0" in window.rcif_object.to_cif()
        assert len(window.history) == 1
        assert window.history.entries[0].label == "change cell"

        window.update_menu_history()
        actions = window.menu_history.actions()
        assert len(actions) == 1 and "before change cell" in actions[0].text()
        actions[0].trigger()
        assert "_cell_length_a 8.453" in window.rcif_object.to_cif()
        # going back is kept too and can be undone
        assert len(window.history) == 2
        assert "_cell_length_a 9.0" in window.history.entries[-1].text
    finally:
        window.close()
