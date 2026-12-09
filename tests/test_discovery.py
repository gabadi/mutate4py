"""Unit tests for mutation site discovery (F1 — site-discovery)."""

import ast
import pathlib
import textwrap
import pytest
from mutate4py._discovery import Site, apply_mutant, discover_sites, partition_sites
from mutate4py._site_selection import _select_sites

_SRC_DIR = pathlib.Path(__file__).resolve().parents[1] / "src" / "mutate4py"


def scan(src: str):
    return discover_sites(textwrap.dedent(src))


@pytest.mark.unit
@pytest.mark.parametrize(
    "expr,count",
    [
        ("x = a + b", 1),
        ("x = a - b", 1),
        ("x = a * b", 1),
        ("x = a > b", 1),
        ("x = a >= b", 1),
        ("x = a < b", 1),
        ("x = a <= b", 1),
        ("x = a == b", 1),
        ("x = a != b", 1),
        ("x = a is b", 1),
        ("x = a is not b", 1),
        ("x = a in b", 1),
        ("x = a not in b", 1),
        ("x = a and b", 1),
        ("x = a or b", 1),
        ("x = True", 1),
        ("x = False", 1),
        ("x = 0", 1),
        ("x = 1", 1),
        ("x = not a", 1),
        ("x = -a", 1),
    ],
)
def test_catalogued_construct_yields_one_site(expr, count):
    sites = scan(expr)
    assert len(sites) == count


@pytest.mark.unit
@pytest.mark.parametrize(
    "expr",
    [
        "a += b",
        "a -= b",
        "x = a / b",
        "x = 2",
    ],
)
def test_excluded_construct_yields_no_site(expr):
    assert scan(expr) == []


@pytest.mark.unit
def test_sites_sorted_by_line_col():
    src = """\
        x = a + b
        y = c - d
    """
    sites = scan(src)
    assert len(sites) == 2
    assert sites[0].line < sites[1].line
    assert sites[0].index == 0
    assert sites[1].index == 1


@pytest.mark.unit
@pytest.mark.parametrize(
    "src,expected_id",
    [
        ("def foo():\n    x = a + b\n", "func/foo"),
        ("async def foo():\n    x = a + b\n", "func/foo"),
        ("class C:\n    def m(self):\n        x = a + b\n", "func/C.m"),
    ],
)
def test_basic_function_attribution(src, expected_id):
    sites = scan(src)
    assert sites[0].function_id == expected_id


@pytest.mark.unit
def test_module_level_no_def():
    src = "x = a + b\n"
    sites = scan(src)
    assert sites[0].function_id == ""


@pytest.mark.unit
@pytest.mark.parametrize(
    "src",
    [
        "def outer():\n    def inner():\n        x = a + b\n",
        "def outer():\n    f = lambda: a + b\n",
    ],
)
def test_nested_constructs_fold_into_outer(src):
    sites = scan(src)
    assert all(s.function_id == "func/outer" for s in sites)


@pytest.mark.unit
@pytest.mark.parametrize(
    "src,expected_id",
    [
        ("class C:\n    LIMIT = 2 > 1\n", "class/C"),
        ("@wrap(1 > 0)\nclass C:\n    pass\n", "class/C"),
        ("class Outer:\n    class Inner:\n        LIMIT = 2 > 1\n", "class/Outer.Inner"),
        ("class Outer:\n    class Inner:\n        pass\n    LIMIT = 2 > 1\n", "class/Outer"),
    ],
)
def test_a_site_in_a_class_body_belongs_to_that_class(src, expected_id):
    assert scan(src)[-1].function_id == expected_id


@pytest.mark.unit
def test_a_site_in_a_nested_class_of_each_of_two_classes_gets_its_own_id():
    sites = scan("class A:\n    class Meta:\n        X = 1 > 0\n\n\nclass B:\n    class Meta:\n        X = 2 > 1\n")
    assert {s.line: s.function_id for s in sites if s.desc.endswith("> 0") or s.desc.endswith("> 1")} == {
        3: "class/A.Meta",
        8: "class/B.Meta",
    }


@pytest.mark.unit
def test_a_site_in_a_method_of_a_nested_class_gets_the_id_of_its_parent_chain():
    src = (
        "class A:\n    class Meta:\n        def f(self):\n            return 1 > 0\n\n\n"
        "class B:\n    class Meta:\n        def f(self):\n            return 2 > 1\n"
    )
    sites = scan(src)
    assert {s.line: s.function_id for s in sites if s.desc.endswith("> 0") or s.desc.endswith("> 1")} == {
        4: "func/A.Meta.f",
        10: "func/B.Meta.f",
    }


@pytest.mark.unit
def test_a_site_in_a_method_still_belongs_to_the_method_not_its_class():
    sites = scan("class C:\n    LIMIT = 2 > 1\n    def m(self):\n        return 3 > 2\n")
    assert {s.line: s.function_id for s in sites if s.desc.startswith("2 >") or s.desc.startswith("3 >")} == {
        2: "class/C",
        4: "func/C.m",
    }


@pytest.mark.unit
def test_a_class_inside_a_function_folds_into_the_function():
    sites = scan("def f():\n    class C:\n        LIMIT = 2 > 1\n")
    assert {s.function_id for s in sites} == {"func/f"}


@pytest.mark.unit
def test_integer_2_excluded():
    assert scan("x = 2") == []


@pytest.mark.unit
def test_integer_3_excluded():
    assert scan("x = 3") == []


@pytest.mark.unit
def test_division_excluded():
    assert scan("x = a / b") == []


@pytest.mark.unit
def test_augassign_plus_excluded():
    assert scan("a += b") == []


@pytest.mark.unit
def test_augassign_minus_excluded():
    assert scan("a -= b") == []


def _unary_sites(src: str):
    return [s for s in discover_sites(src) if s.orig_text in ("not", "-")]


def _unary_mutants(src: str):
    """Yield (site, mutated_source) for every unary site in src."""
    for site in discover_sites(src):
        if site.orig_text in ("not", "-"):
            yield site, apply_mutant(src, site)


def _splice_unary(src: str) -> str:
    """Apply the single unary site in src; the mutated source must parse."""
    sites = _unary_sites(src)
    assert len(sites) == 1
    mutated = apply_mutant(src, sites[0])
    ast.parse(mutated)
    return mutated


@pytest.mark.unit
def test_unary_minus_yields_one_site():
    assert [(s.orig_text, s.mutant_text) for s in scan("x = -a")] == [("-", "")]


@pytest.mark.unit
def test_unary_not_yields_one_site():
    assert [(s.orig_text, s.mutant_text) for s in scan("x = not a")] == [("not", "")]


@pytest.mark.unit
@pytest.mark.parametrize(
    "src,desc",
    [
        ("if not x:\n    pass\n", "not x -> x"),
        ("y = -y\n", "-y -> y"),
        ("z = not(a)\n", "not(a) -> (a)"),
        ("x = not  a\n", "not  a -> a"),
        ("def f(x):\n    return-x\n", "-x -> x"),
        ("x = (not a) and b\n", "not a -> a"),
    ],
)
def test_unary_desc_is_node_source_with_operator_removed(src, desc):
    assert [s.desc for s in _unary_sites(src)] == [desc]


@pytest.mark.unit
@pytest.mark.parametrize(
    "src,expected",
    [
        ("if not ok:\n    pass\n", "if ok:\n    pass\n"),
        ("if x:\n    not a\n", "if x:\n    a\n"),
        ("if x:\n    - a\n", "if x:\n    a\n"),
        ("if-x:\n    pass\n", "if x:\n    pass\n"),
        ("def f(x):\n    return-x\n", "def f(x):\n    return x\n"),
        ("x=not a\n", "x=a\n"),
        ("x = a - -b\n", "x = a - b\n"),
        ("x = -(a + b)\n", "x = (a + b)\n"),
        ('x = f"{-y}"\n', 'x = f"{y}"\n'),
    ],
)
def test_unary_mutant_splices_to_expected_source(src, expected):
    assert _splice_unary(src) == expected


@pytest.mark.unit
def test_negative_literal_yields_two_sites():
    assert [(s.orig_text, s.mutant_text) for s in scan("x = -1")] == [("-", ""), ("1", "0")]


@pytest.mark.unit
def test_negative_zero_yields_only_constant_site_as_negating_zero_is_equivalent():
    assert [(s.orig_text, s.mutant_text) for s in scan("x = -0")] == [("0", "1")]


@pytest.mark.unit
@pytest.mark.parametrize("expr", ["x = -0.0", "x = -0j"])
def test_negative_float_and_complex_zero_yield_no_site(expr):
    assert scan(expr) == []


@pytest.mark.unit
@pytest.mark.parametrize("expr", ["x = -0", "x = -0.0", "x = -0j", "x = -0.0j", "x = -(0)"])
def test_unary_minus_on_each_numeric_zero_type_yields_no_unary_site(expr):
    assert _unary_sites(expr) == []


@pytest.mark.unit
@pytest.mark.parametrize("expr", ["x = -0.5", "x = -1.0", "x = -1j", "x = -False"])
def test_unary_minus_on_non_zero_or_bool_still_yields_one_site(expr):
    assert len(_unary_sites(expr)) == 1


@pytest.mark.unit
@pytest.mark.parametrize("expr", ["x = a not in b", "x = a is not b"])
def test_negated_comparison_yields_no_unary_site(expr):
    assert _unary_sites(expr) == []


@pytest.mark.unit
def test_unary_site_selected_only_in_changed_function():
    src = "def f(a):\n    return not a\n\ndef g(b):\n    return -b\n"
    sites = scan(src)
    not_site = next(s for s in sites if s.orig_text == "not")
    minus_site = next(s for s in sites if s.orig_text == "-")
    assert not_site.function_id != minus_site.function_id
    covered = {s.line for s in sites}
    _, selected = _select_sites(
        sites,
        covered,
        {minus_site.function_id},
        differential=True,
    )
    assert [s.orig_text for s in selected] == ["-"]


def _oracle_unary_count(source: str) -> int:
    """Count unary sites straight from the AST, independently of discover_sites (ADR 0024)."""
    count = 0
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.UnaryOp) and type(node.op) in (ast.Not, ast.USub)):
            continue
        operand = node.operand
        zero_negation = (
            type(node.op) is ast.USub
            and isinstance(operand, ast.Constant)
            and type(operand.value) in (int, float, complex)
            and operand.value == 0
        )
        if not zero_negation:
            count += 1
    return count


@pytest.mark.unit
def test_every_unary_mutant_in_src_parses():
    total = 0
    for path in sorted(_SRC_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        mutants = list(_unary_mutants(source))
        assert len(mutants) == _oracle_unary_count(source), path.name
        for site, mutated in mutants:
            try:
                ast.parse(mutated)
            except SyntaxError as exc:
                pytest.fail(f"{path.name}:{site.line} {site.desc!r} does not parse: {exc}")
        total += len(mutants)
    assert total >= 40


@pytest.mark.unit
def test_double_unary_minus_yields_two_sites():
    assert len(_unary_sites("x = --x\n")) == 2


@pytest.mark.unit
@pytest.mark.parametrize(
    "src",
    [
        "if-x:\n    pass\n",
        "x = not(a)\n",
        "if x:\n    not a\n",
        "x = --x\n",
        "x = -1\n",
    ],
)
def test_unary_edge_case_mutants_parse(src):
    mutants = list(_unary_mutants(src))
    assert mutants
    for _site, mutated in mutants:
        ast.parse(mutated)


@pytest.mark.unit
def test_multiple_sites():
    src = "x = a + b\ny = c > d\nz = True\n"
    sites = scan(src)
    assert len(sites) == 3


@pytest.mark.unit
def test_deterministic():
    src = "x = a + b\ny = c - d\n"
    assert scan(src) == scan(src)


@pytest.mark.unit
def test_site_col_is_set():
    sites = scan("x = a + b")
    assert len(sites) == 1
    assert sites[0].col == 4


@pytest.mark.unit
def test_site_col_distinguishes_same_line_sites():
    src = "x = (a + b) > (c - d)\n"
    sites = scan(src)
    cols = [s.col for s in sites]
    assert len(cols) == len(set(cols)), "duplicate col values — sort key wrong"


@pytest.mark.unit
def test_same_line_sites_are_sorted_by_col():
    src = "x = a + b; y = c > d\n"
    sites = scan(src)
    assert len(sites) == 2
    assert sites[0].col < sites[1].col, "sites not sorted by col within same line"


@pytest.mark.unit
@pytest.mark.parametrize(
    "src,expected_id",
    [
        ("class C:\n    def m(self):\n        x = a + b\n", "func/C.m"),
        ("def foo():\n    x = a + b\n", "func/foo"),
        ("class A:\n    def method(self):\n        return a + b\n", "func/A.method"),
    ],
)
def test_format_function_id_outermost_idx_boundary(src, expected_id):
    sites = scan(src)
    assert sites[0].function_id == expected_id


@pytest.mark.unit
def test_classify_compare_with_non_catalogue_op_emits_nothing():
    sites = discover_sites("x = a // b\n")
    assert sites == []


@pytest.mark.unit
def test_top_level_function_not_mistakenly_attributed_to_class():
    src = """\
def standalone():
    return a + b

class C:
    def meth(self):
        return c - d
"""
    sites = scan(src)
    fids = {s.function_id for s in sites}
    assert "func/standalone" in fids
    assert "func/C.meth" in fids


from mutate4py._discovery import _format_function_id, _is_mutable  # noqa: E402


@pytest.mark.unit
def test_format_function_id_top_level_function_parent_is_none():
    tree = ast.parse("def foo():\n    x = a + b\n")
    module = tree
    fn_def = tree.body[0]
    result = _format_function_id([module, fn_def])
    assert result == "func/foo"


@pytest.mark.unit
def test_format_function_id_outermost_idx_zero_means_no_parent():
    tree = ast.parse("def foo():\n    pass\n")
    fn_def = tree.body[0]
    result = _format_function_id([fn_def])
    assert result == "func/foo"


@pytest.mark.unit
def test_format_function_id_method_in_class_outermost_idx_1():
    tree = ast.parse("class C:\n    def m(self):\n        x = a + b\n")
    module = tree
    class_def = tree.body[0]
    fn_def = class_def.body[0]
    result = _format_function_id([module, class_def, fn_def])
    assert result == "func/C.m"


@pytest.mark.unit
def test_is_mutable_compare_in_operator():
    node = ast.parse("a in b").body[0].value
    assert _is_mutable(node) is True


@pytest.mark.unit
def test_is_mutable_compare_not_in_operator():
    node = ast.parse("a not in b").body[0].value
    assert _is_mutable(node) is True


@pytest.mark.unit
def test_is_mutable_boolop_or():
    node = ast.parse("a or b").body[0].value
    assert _is_mutable(node) is True


@pytest.mark.unit
def test_is_mutable_boolop_and():
    node = ast.parse("a and b").body[0].value
    assert _is_mutable(node) is True


@pytest.mark.unit
def test_is_mutable_non_arith_binop_returns_false():
    node = ast.parse("a / b").body[0].value
    assert _is_mutable(node) is False


@pytest.mark.unit
def test_format_function_id_outermost_idx_sentinel_not_used_when_no_fn():
    tree = ast.parse("x = 1\n")
    module = tree
    result = _format_function_id([module])
    assert result == ""


@pytest.mark.unit
def test_format_function_id_outermost_idx_zero_parent_is_none_not_ancestors_minus_one():
    tree = ast.parse("def foo():\n    pass\n")
    fn_def = tree.body[0]
    result = _format_function_id([fn_def])
    assert result == "func/foo"


@pytest.mark.unit
def test_format_function_id_outermost_idx_1_parent_is_module_not_class():
    tree = ast.parse("def foo():\n    x = a + b\n")
    module = tree
    fn_def = tree.body[0]
    result = _format_function_id([module, fn_def])
    assert result == "func/foo"


@pytest.mark.unit
def test_discover_sites_sort_key_uses_line_and_col():
    from mutate4py._discovery import discover_sites

    src = "x = a + b; y = c > d\n"
    sites = discover_sites(src)
    assert len(sites) >= 2
    same_line = [s for s in sites if s.line == 1]
    if len(same_line) >= 2:
        cols = [s.col for s in same_line]
        assert cols == sorted(cols), f"Same-line sites not sorted by col: {cols}"


@pytest.mark.unit
def test_apply_mutant_compare_only_first_operator_mutated():
    src = "x = a > b\n"
    sites = discover_sites(src)
    assert len(sites) == 1
    mutated = apply_mutant(src, sites[0])
    assert ">=" in mutated
    assert mutated.count(">=") == 1


@pytest.mark.unit
def test_apply_mutant_compare_mutates_its_single_operator_once():
    import ast as _ast
    from mutate4py._discovery import _mutate_compare, _build_line_index  # type: ignore[attr-defined]

    src = "def f(a, b):\n    return a > b\n"
    line_index = _build_line_index(src)
    tree = _ast.parse(src)
    compare_node = tree.body[0].body[0].value
    result = _mutate_compare(src, line_index, compare_node)
    assert result is not None
    orig, mutant = result
    assert mutant.count(">=") == 1
    assert orig.count(">") >= 1


@pytest.mark.unit
@pytest.mark.parametrize(
    ("src", "mutated"),
    [
        ("x = (a  # > tie\n     > b)\n", "x = (a  # > tie\n     >= b)\n"),
        ("x = (a  # + tie\n     + b)\n", "x = (a  # + tie\n     - b)\n"),
        ("x = (a  # and tie\n     and b)\n", "x = (a  # and tie\n     or b)\n"),
        ("x = (a  # is tie\n     is b)\n", "x = (a  # is tie\n     is not b)\n"),
    ],
    ids=["compare", "binop", "boolop", "identity"],
)
def test_an_operator_token_in_a_comment_between_the_operands_is_left_alone(src, mutated):
    (site,) = discover_sites(src)
    assert apply_mutant(src, site) == mutated


from mutate4py._discovery import _mutate_constant  # noqa: E402  # type: ignore[attr-defined]


@pytest.mark.unit
def test_mutate_constant_false_returns_false_to_true():
    node = ast.parse("x = False").body[0].value
    result = _mutate_constant(node)
    assert result == ("False", "True")


@pytest.mark.unit
def test_mutate_constant_true_returns_true_to_false():
    node = ast.parse("x = True").body[0].value
    result = _mutate_constant(node)
    assert result == ("True", "False")


@pytest.mark.unit
def test_apply_mutant_replaces_operator():
    src = "def f(a, b):\n    return a > b\n"
    sites = discover_sites(src)
    assert len(sites) == 1
    mutated = apply_mutant(src, sites[0])
    assert "a >= b" in mutated
    assert "a > b" not in mutated


@pytest.mark.unit
def test_apply_mutant_restores_via_orig_text():
    src = "def f(a, b):\n    return a + b\n"
    sites = discover_sites(src)
    mutated = apply_mutant(src, sites[0])
    assert mutated != src
    assert sites[0].orig_text in src
    assert sites[0].mutant_text in mutated


@pytest.mark.unit
def test_apply_mutant_constant_true_to_false():
    src = "x = True\n"
    sites = discover_sites(src)
    assert len(sites) == 1
    mutated = apply_mutant(src, sites[0])
    assert mutated.strip() == "x = False"


@pytest.mark.unit
def test_apply_mutant_integer_0_to_1():
    src = "x = 0\n"
    sites = discover_sites(src)
    mutated = apply_mutant(src, sites[0])
    assert mutated.strip() == "x = 1"


@pytest.mark.unit
def test_discover_sites_accented_chars_counted_as_utf8_bytes_before_compare_operator():
    src = 'def f(t):\n    u = "éééé"; return len(t) > 2\n'
    sites = discover_sites(src)
    assert len(sites) == 1
    assert sites[0].orig_text == "len(t) > 2"


@pytest.mark.unit
def test_discover_sites_cjk_chars_before_binop_operator():
    src = 'def f(x):\n    label = "日本語"; return x + 5\n'
    sites = discover_sites(src)
    assert len(sites) == 1
    assert sites[0].orig_text == "x + 5"


@pytest.mark.unit
def test_discover_sites_astral_emoji_before_boolop_needs_no_utf16_handling():
    src = 'def f(a, b):\n    label = "🎉🎉"; return a and b\n'
    sites = discover_sites(src)
    assert len(sites) == 1
    assert sites[0].orig_text == "a and b"


@pytest.mark.unit
def test_discover_sites_combining_character_before_compare_operator():
    src = 'def f(t):\n    u = "éé"; return len(t) > 2\n'
    sites = discover_sites(src)
    assert len(sites) == 1
    assert sites[0].orig_text == "len(t) > 2"


@pytest.mark.unit
def test_apply_mutant_splices_correctly_with_non_ascii_before_mutation_column():
    src = 'def f(t):\n    u = "éééé"; return len(t) > 2\n'
    sites = discover_sites(src)
    assert len(sites) == 1
    mutated = apply_mutant(src, sites[0])
    assert mutated == 'def f(t):\n    u = "éééé"; return len(t) >= 2\n'


def _site(line: int) -> Site:
    return Site(
        index=0,
        line=line,
        col=0,
        end_line=line,
        end_col=1,
        function_id="",
        orig_text="x",
        mutant_text="y",
        desc="x -> y",
    )


@pytest.mark.unit
def test_partition_all_covered():
    sites = [_site(3), _site(5), _site(7)]
    covered, uncovered = partition_sites(sites, {3, 5, 7})
    assert covered == 3
    assert uncovered == 0


@pytest.mark.unit
def test_partition_none_covered():
    sites = [_site(3), _site(5), _site(7)]
    covered, uncovered = partition_sites(sites, set())
    assert covered == 0
    assert uncovered == 3


@pytest.mark.unit
def test_partition_partial():
    sites = [_site(3), _site(5), _site(7)]
    covered, uncovered = partition_sites(sites, {3, 7})
    assert covered == 2
    assert uncovered == 1


@pytest.mark.unit
def test_partition_covered_plus_uncovered_equals_total():
    sites = [_site(i) for i in range(10)]
    covered_lines = {0, 2, 4, 6, 8}
    covered, uncovered = partition_sites(sites, covered_lines)
    assert covered + uncovered == len(sites)


@pytest.mark.unit
def test_partition_empty_sites():
    covered, uncovered = partition_sites([], {3, 5})
    assert covered == 0
    assert uncovered == 0
