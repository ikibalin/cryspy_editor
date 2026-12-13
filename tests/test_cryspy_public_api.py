"""CrysPy Editor uses only the public names of CrysPy: `cryspy` and
`cryspy.assistant`. The inner modules (`cryspy.procedure_assistant.recipes`,
`cryspy.A_functions_base.unit_cell`, ...) are renamed by CrysPy."""
import ast
import importlib.util
import os

import pytest

DIR_EDITOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cryspy_editor")
PUBLIC_MODULES = ("cryspy", "cryspy.assistant")


def take_python_files() -> list[str]:
    return sorted(os.path.join(root, name) for root, _, l_name in os.walk(DIR_EDITOR)
                  for name in l_name if name.endswith(".py"))


def take_inner_cryspy_modules(path: str) -> list[str]:
    """The modules of CrysPy imported by the file that are not public."""
    with open(path, encoding="utf-8") as fid:
        tree = ast.parse(fid.read())
    l_module = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            l_module.append(node.module)
            if node.module == "cryspy":  # from cryspy import procedure_assistant
                l_module.extend(f"cryspy.{alias.name}" for alias in node.names
                                if importlib.util.find_spec(f"cryspy.{alias.name}") is not None)
        elif isinstance(node, ast.Import):
            l_module.extend(alias.name for alias in node.names)
    return [module for module in l_module
            if module.split(".")[0] == "cryspy" and module not in PUBLIC_MODULES]


@pytest.mark.parametrize("path", take_python_files(), ids=lambda path: os.path.relpath(path, DIR_EDITOR))
def test_only_public_modules_of_cryspy_are_imported(path):
    assert take_inner_cryspy_modules(path) == []
