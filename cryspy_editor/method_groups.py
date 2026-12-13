"""Group the methods of a CrysPy object for the context menu Methods.

The groups come from CrysPy (cryspy.group_methods_for_menu): methods with
the same first word (calc_, report_, ...) go to a submenu (Calculate,
Report, ...) when there are at least 4 of them, a line "Menu: <name>" in
the docstring sets the submenu, "Menu: -" hides the method from the menu.
"""
from typing import Callable, Dict, List, Optional, Tuple

from cryspy import group_methods_for_menu

# a submenu appears when at least so many methods share the first word
MIN_METHODS_IN_SUBMENU = 4


def group_methods(
        d_method: Dict[str, Callable],
        min_methods: int = MIN_METHODS_IN_SUBMENU,
) -> List[Tuple[Optional[str], List[str]]]:
    """[(submenu, names), ...] in alphabetical order of the submenus, then
    (None, names) of the methods directly in the menu."""
    return group_methods_for_menu(d_method, min_methods)
