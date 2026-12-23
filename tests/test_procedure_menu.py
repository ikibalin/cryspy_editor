"""Menu actions of CrysPy procedures run the procedure of their action.

The old slot took the procedure from self.sender().object. In a lambda slot
the sender is not reliable: the first click on "Estimate absorption" gave
the object panel as sender and AttributeError
'WObjectPanel' object has no attribute 'object'.
"""



def procedure_actions(editor_window):
    l_action = []
    for menu_action in editor_window.menu_bar.actions():
        menu = menu_action.menu()
        if menu is None:
            continue
        l_action.extend(a for a in menu.actions() if hasattr(a, "object"))
    return l_action


def test_each_action_runs_its_procedure(qapp, editor_window, monkeypatch):
    l_run = []
    monkeypatch.setattr(editor_window, "press_procedure", l_run.append)
    l_action = procedure_actions(editor_window)
    assert len(l_action) > 0
    for action in l_action:
        action.trigger()
    assert l_run == [a.object for a in l_action]


def test_sender_is_the_object_panel(qapp, editor_window, monkeypatch):
    """As after a click in the object panel: the slot must not ask
    self.sender() which action was clicked."""
    l_run = []
    monkeypatch.setattr(editor_window, "press_procedure", l_run.append)
    monkeypatch.setattr(editor_window, "sender", lambda: editor_window.w_object_panel)
    action = procedure_actions(editor_window)[0]
    action.trigger()
    assert l_run == [action.object]


def take_menu_titled(menu, title):
    for action in menu.actions():
        if action.menu() is not None and action.menu().title() == title:
            return action.menu()
    return None


def test_file_conversions_are_in_file_import_and_export(qapp, editor_window):
    """"Menu: File > Import > FullProf" puts the action FullProf into the
    submenu Import of File, before Exit."""
    l_title = [action.text() for action in editor_window.menu_file.actions()]
    assert "Import" in l_title and "Export" in l_title
    assert l_title.index("Import") < l_title.index("Export") < l_title.index("Exit")
    menu_import = take_menu_titled(editor_window.menu_file, "Import")
    d_action = {action.text(): action.object for action in menu_import.actions() if hasattr(action, "object")}
    assert d_action["FullProf"].__name__ == "add_fullprof_files"
    menu_export = take_menu_titled(editor_window.menu_file, "Export")
    assert "FullProf" in [action.text() for action in menu_export.actions()]
    assert not any(action.text() == "File > Import > FullProf" for action in editor_window.menu_bar.actions())
