"""The Unit hash and the module hash ignore docstrings and keep every other part of a definition."""

import ast

import pytest

from mutate4py._manifest import build_manifest
from mutate4py._unit_extraction import ast_sha256

MODULE = (
    '"""Module doc."""\n\n\n'
    "class Box:\n"
    '    """Class doc."""\n\n'
    "    SIZE = 2\n\n"
    "    def grow(self, a):\n"
    '        """Method doc."""\n'
    "        return a + self.SIZE\n\n\n"
    "def f(a, b):\n"
    '    """Function doc."""\n'
    "    def inner(x):\n"
    '        """Inner doc."""\n'
    "        return x\n"
    "    return a > inner(b)\n"
)


def _hashes(src: str) -> dict[str, str]:
    """The module hash and the hash of every unit, by id."""
    manifest = build_manifest(src)
    return {"module": manifest["module_hash"], **{fn["id"]: fn["hash"] for fn in manifest["functions"]}}


@pytest.mark.unit
@pytest.mark.parametrize(
    "old",
    ["Module doc.", "Class doc.", "Method doc.", "Function doc.", "Inner doc."],
    ids=["module", "class", "method", "function", "nested-function"],
)
def test_a_docstring_edit_changes_no_hash(old):
    assert _hashes(MODULE.replace(old, "A new text, and a longer one.")) == _hashes(MODULE)


@pytest.mark.unit
@pytest.mark.parametrize(
    "docstring_line",
    ['    """Function doc."""\n', '        """Method doc."""\n', '    """Class doc."""\n\n', '"""Module doc."""\n\n\n'],
    ids=["function", "method", "class", "module"],
)
def test_adding_or_removing_a_docstring_changes_no_hash(docstring_line):
    assert _hashes(MODULE.replace(docstring_line, "")) == _hashes(MODULE)


@pytest.mark.unit
def test_a_docstring_edit_that_moves_the_lines_changes_no_hash_and_moves_the_unit():
    longer = MODULE.replace('"""Function doc."""', '"""Function doc,\n\n    on three lines.\n    """')

    assert _hashes(longer) == _hashes(MODULE)
    moved = {fn["id"]: fn["end_line"] for fn in build_manifest(longer)["functions"]}
    kept = {fn["id"]: fn["end_line"] for fn in build_manifest(MODULE)["functions"]}
    assert moved["func/f"] == kept["func/f"] + 3


@pytest.mark.unit
@pytest.mark.parametrize(
    ("old", "new", "changed"),
    [
        ("return a > inner(b)", "return a >= inner(b)", {"module", "func/f"}),
        ("return x\n", "return x + 1\n", {"module", "func/f"}),
        ("return a + self.SIZE", "return a - self.SIZE", {"module", "func/Box.grow"}),
        ("SIZE = 2", "SIZE = 3", {"module", "class/Box"}),
        ("def f(a, b):", "def f(a: int, b):", {"module", "func/f"}),
        ("def f(a, b):", "@cache\ndef f(a, b):", {"module", "func/f"}),
        ("class Box:", "class Box(Base):", {"module", "class/Box"}),
    ],
    ids=["body", "nested-body", "method-body", "class-attribute", "annotation", "decorator", "base"],
)
def test_a_code_edit_changes_the_hash_of_its_unit_only(old, new, changed):
    before, after = _hashes(MODULE), _hashes(MODULE.replace(old, new))

    assert {key for key in before if before[key] != after[key]} == changed


@pytest.mark.unit
def test_a_string_that_is_not_the_first_statement_is_code():
    src = 'def f():\n    "first"\n    "second"\n'

    assert _hashes(src.replace("second", "other"))["func/f"] != _hashes(src)["func/f"]
    assert _hashes(src.replace("first", "other"))["func/f"] == _hashes(src)["func/f"]


@pytest.mark.unit
@pytest.mark.parametrize("first", ['f"{a}"', 'b"bytes"', "a", "1"], ids=["fstring", "bytes", "name", "number"])
def test_a_first_statement_that_is_not_a_string_constant_is_code(first):
    src = f"def f(a):\n    {first}\n    return a\n"

    assert _hashes(src)["func/f"] != _hashes("def f(a):\n    return a\n")["func/f"]


@pytest.mark.unit
def test_an_empty_docstring_is_a_docstring():
    assert _hashes('def f(a):\n    ""\n    return a\n') == _hashes("def f(a):\n    return a\n")


@pytest.mark.unit
def test_a_string_after_a_nested_definition_is_not_a_class_docstring():
    src = 'class C:\n    def m(self):\n        pass\n\n    "text"\n'

    assert _hashes(src.replace("text", "other"))["class/C"] != _hashes(src)["class/C"]
    assert _hashes(src)["class/C"] != _hashes("class C:\n    def m(self):\n        pass\n")["class/C"]


@pytest.mark.unit
def test_a_function_of_only_a_docstring_differs_from_a_function_of_pass():
    assert _hashes('def f():\n    "doc"\n')["func/f"] == _hashes('def f():\n    "other"\n')["func/f"]
    assert _hashes('def f():\n    "doc"\n')["func/f"] != _hashes("def f():\n    pass\n")["func/f"]


@pytest.mark.unit
def test_only_one_docstring_is_removed_from_a_body():
    two = 'def f():\n    "a"\n    "b"\n'

    assert _hashes(two)["func/f"] != _hashes('def f():\n    "a"\n')["func/f"]


@pytest.mark.unit
def test_an_async_function_docstring_is_ignored():
    assert _hashes('async def f():\n    "doc"\n    return 1\n') == _hashes('async def f():\n    "x"\n    return 1\n')


@pytest.mark.unit
def test_hashing_leaves_the_parsed_tree_with_its_docstrings():
    tree = ast.parse(MODULE)
    before = ast.dump(tree)

    ast_sha256(tree)
    build_manifest(MODULE)

    assert ast.dump(tree) == before
    assert ast.get_docstring(tree) == "Module doc."
    assert ast.get_docstring(tree.body[-1]) == "Function doc."


@pytest.mark.unit
def test_a_node_hash_equals_the_hash_of_the_same_node_without_its_docstring():
    with_doc = ast.parse('def f():\n    """Doc."""\n    return 1\n').body[0]
    without = ast.parse("def f():\n    return 1\n").body[0]

    assert ast_sha256(with_doc) == ast_sha256(without)
