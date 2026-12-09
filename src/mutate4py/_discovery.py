"""Mutation site discovery: AST walk to find all mutable constructs."""

import ast
import dataclasses
import functools
import re

from mutate4py._ids import class_body_unit_id, enclosing_class_names, function_unit_id


@dataclasses.dataclass(frozen=True)
class Site:
    index: int
    line: int
    col: int
    end_line: int
    end_col: int
    function_id: str
    orig_text: str
    mutant_text: str
    desc: str


_RawSite = tuple[int, int, int, int, str, str, str, str]

_ARITH_OPS = {ast.Add, ast.Sub, ast.Mult}
_RELATIONAL_OPS = {ast.Gt, ast.GtE, ast.Lt, ast.LtE}
_EQUALITY_OPS = {ast.Eq, ast.NotEq}
_IDENTITY_OPS = {ast.Is, ast.IsNot}
_MEMBERSHIP_OPS = {ast.In, ast.NotIn}
_COMPARE_OPS = _RELATIONAL_OPS | _EQUALITY_OPS | _IDENTITY_OPS | _MEMBERSHIP_OPS

_ARITH_TOKEN_MUTATIONS: dict[type, tuple[str, str]] = {
    ast.Add: ("+", "-"),
    ast.Sub: ("-", "+"),
    ast.Mult: ("*", "/"),
}

_COMPARE_TOKEN_MUTATIONS: dict[type, tuple[str, str]] = {
    ast.Gt: (">", ">="),
    ast.GtE: (">=", ">"),
    ast.Lt: ("<", "<="),
    ast.LtE: ("<=", "<"),
    ast.Eq: ("==", "!="),
    ast.NotEq: ("!=", "=="),
    ast.Is: ("is", "is not"),
    ast.IsNot: ("is not", "is"),
    ast.In: ("in", "not in"),
    ast.NotIn: ("not in", "in"),
}

_BOOL_OP_TOKEN_MUTATIONS: dict[type, tuple[str, str]] = {
    ast.And: ("and", "or"),
    ast.Or: ("or", "and"),
}

_UNARY_TOKENS: dict[type, str] = {ast.Not: "not", ast.USub: "-"}
_WORD_CHAR = re.compile(r"\w")
_COMMENT = re.compile(r"#[^\n]*")


def _format_function_id(ancestors: list[ast.AST]) -> str:
    """Formatted function-unit id for a site's ancestor chain; nested defs fold into the outermost function."""
    outermost_fn = None
    outermost_idx = -1
    for i, ancestor in enumerate(ancestors):
        if isinstance(ancestor, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if outermost_fn is None:
                outermost_fn = ancestor
                outermost_idx = i

    if outermost_fn is None:
        return class_body_unit_id(ancestors)

    parent = ancestors[outermost_idx - 1] if outermost_idx > 0 else None
    return function_unit_id(outermost_fn, parent, enclosing_class_names(ancestors[:outermost_idx]))


def _build_line_index(source: str) -> list[int]:
    """Return list of character offsets for each line start (0-indexed lines → 1-indexed lines)."""
    offsets = [0]
    for i, ch in enumerate(source):
        if ch == "\n":
            offsets.append(i + 1)
    return offsets


@functools.lru_cache(maxsize=4096)
def _line_utf8_bytes(source: str, line_start: int, line_end: int) -> bytes:
    """UTF-8 encoding of one source line, cached across the _abs_offset calls that share it."""
    return source[line_start:line_end].encode("utf-8")


def _abs_offset(source: str, line_index: list[int], lineno: int, byte_col_offset: int) -> int:
    """Convert a 1-based lineno and a 0-based UTF-8 byte col_offset to an absolute character offset."""
    line_start = line_index[lineno - 1]
    line_end = line_index[lineno] if lineno < len(line_index) else len(source)
    line_bytes = _line_utf8_bytes(source, line_start, line_end)
    char_col = len(line_bytes[:byte_col_offset].decode("utf-8"))
    return line_start + char_col


def _node_text(source: str, line_index: list[int], node: ast.AST) -> str:
    """Extract source text for a node using its span attributes."""
    start = _abs_offset(source, line_index, node.lineno, node.col_offset)  # type: ignore[attr-defined]
    end = _abs_offset(source, line_index, node.end_lineno, node.end_col_offset)  # type: ignore[attr-defined]
    return source[start:end]


def _swap_operator(between: str, orig_op: str, mutant_op: str) -> str:
    """Replace the operator token in the text between two operands, skipping any comment there."""
    masked = _COMMENT.sub(lambda comment: " " * len(comment.group()), between)
    at = masked.find(orig_op)
    if at < 0:
        return between
    return between[:at] + mutant_op + between[at + len(orig_op) :]


def _mutate_binop(source: str, line_index: list[int], node: ast.BinOp) -> tuple[str, str] | None:
    """Return (orig_text, mutant_text) for a BinOp mutation, or None."""
    token_pair = _ARITH_TOKEN_MUTATIONS.get(type(node.op))
    if token_pair is None:
        return None
    orig_op, mutant_op = token_pair
    orig = _node_text(source, line_index, node)
    left_end = _abs_offset(source, line_index, node.left.end_lineno, node.left.end_col_offset)  # type: ignore[attr-defined]
    right_start = _abs_offset(source, line_index, node.right.lineno, node.right.col_offset)  # type: ignore[attr-defined]
    node_start = _abs_offset(source, line_index, node.lineno, node.col_offset)  # type: ignore[attr-defined]
    between = source[left_end:right_start]
    new_between = _swap_operator(between, orig_op, mutant_op)
    if new_between == between:
        return None
    rel_left_end = left_end - node_start
    rel_right_start = right_start - node_start
    mutant = orig[:rel_left_end] + new_between + orig[rel_right_start:]
    return orig, mutant


def _mutate_compare(source: str, line_index: list[int], node: ast.Compare) -> tuple[str, str] | None:
    """Return (orig_text, mutant_text) for first mutable Compare op, or None."""
    lefts = [node.left] + list(node.comparators[:-1])
    for left_node, op, right_node in zip(lefts, node.ops, node.comparators):
        token_pair = _COMPARE_TOKEN_MUTATIONS.get(type(op))
        if token_pair is None:
            continue
        orig_op, mutant_op = token_pair
        orig = _node_text(source, line_index, node)
        left_end = _abs_offset(source, line_index, left_node.end_lineno, left_node.end_col_offset)  # type: ignore[attr-defined]
        right_start = _abs_offset(source, line_index, right_node.lineno, right_node.col_offset)  # type: ignore[attr-defined]
        node_start = _abs_offset(source, line_index, node.lineno, node.col_offset)  # type: ignore[attr-defined]
        between = source[left_end:right_start]
        new_between = _swap_operator(between, orig_op, mutant_op)
        if new_between == between:
            continue
        rel_left_end = left_end - node_start
        rel_right_start = right_start - node_start
        mutant = orig[:rel_left_end] + new_between + orig[rel_right_start:]
        return orig, mutant
    return None


def _mutate_boolop(source: str, line_index: list[int], node: ast.BoolOp) -> tuple[str, str] | None:
    """Return (orig_text, mutant_text) for a BoolOp mutation, or None."""
    token_pair = _BOOL_OP_TOKEN_MUTATIONS.get(type(node.op))
    if token_pair is None:
        return None
    orig_op, mutant_op = token_pair
    orig = _node_text(source, line_index, node)
    first_end = _abs_offset(source, line_index, node.values[0].end_lineno, node.values[0].end_col_offset)  # type: ignore[attr-defined]
    second_start = _abs_offset(source, line_index, node.values[1].lineno, node.values[1].col_offset)  # type: ignore[attr-defined]
    node_start = _abs_offset(source, line_index, node.lineno, node.col_offset)  # type: ignore[attr-defined]
    between = source[first_end:second_start]
    new_between = _swap_operator(between, orig_op, mutant_op)
    if new_between == between:
        return None
    rel_first_end = first_end - node_start
    rel_second_start = second_start - node_start
    mutant = orig[:rel_first_end] + new_between + orig[rel_second_start:]
    return orig, mutant


def _neighbour_is_word(source: str, offset: int) -> bool:
    """True when the character at offset exists and matches \\w."""
    return 0 <= offset < len(source) and _WORD_CHAR.match(source[offset]) is not None


def _mutate_unary(source: str, line_index: list[int], node: ast.UnaryOp) -> tuple[str, str, int, str]:
    """Return (token, mutant_text, end_col, desc) for a not or - deletion spliced over the token and its blanks."""
    token = _UNARY_TOKENS[type(node.op)]
    start = _abs_offset(source, line_index, node.lineno, node.col_offset)
    run_end = start + len(token)
    while run_end < len(source) and source[run_end] in " \t":
        run_end += 1
    keeps_space = _neighbour_is_word(source, start - 1) and _neighbour_is_word(source, run_end)
    orig = _node_text(source, line_index, node)
    desc = f"{orig} -> {orig[run_end - start :]}"
    return token, " " if keeps_space else "", node.col_offset + (run_end - start), desc


def _mutate_int_constant(value: int) -> tuple[str, str] | None:
    if value == 0:
        return "0", "1"
    if value == 1:
        return "1", "0"
    return None


def _mutate_constant(node: ast.Constant) -> tuple[str, str] | None:
    """Return (orig_text, mutant_text) for a Constant mutation, or None."""
    if node.value is True:
        return "True", "False"
    if node.value is False:
        return "False", "True"
    if isinstance(node.value, int) and not isinstance(node.value, bool):
        return _mutate_int_constant(node.value)
    return None


def apply_mutant(source: str, site: Site) -> str:
    """Return source with the site's mutation spliced in."""
    line_index = _build_line_index(source)
    start = _abs_offset(source, line_index, site.line, site.col)
    end = _abs_offset(source, line_index, site.end_line, site.end_col)
    return source[:start] + site.mutant_text + source[end:]


def partition_sites(sites: list[Site], covered_lines: set[int]) -> tuple[int, int]:
    """Return (covered_count, uncovered_count) for the given sites."""
    covered = sum(1 for s in sites if s.line in covered_lines)
    return covered, len(sites) - covered


def discover_sites(source: str) -> list[Site]:
    """Parse source and return all mutation sites, sorted by (line, col)."""
    tree = ast.parse(source)
    line_index = _build_line_index(source)
    raw: list[_RawSite] = []
    _walk(tree, source, line_index, raw)
    raw.sort(key=lambda x: (x[0], x[1]))
    return [
        Site(
            index=i,
            line=line,
            col=col,
            end_line=end_line,
            end_col=end_col,
            function_id=fid,
            orig_text=orig,
            mutant_text=mutant,
            desc=desc,
        )
        for i, (line, col, end_line, end_col, fid, orig, mutant, desc) in enumerate(raw)
    ]


def _walk(
    root: ast.AST,
    source: str,
    line_index: list[int],
    sites: list[_RawSite],
) -> None:
    """Iterative AST traversal; avoids recursion-limit failures on deep trees."""
    stack: list[tuple[ast.AST, list[ast.AST]]] = [(root, [])]
    while stack:
        node, ancestors = stack.pop()
        _classify(node, ancestors, source, line_index, sites)
        next_ancestors = ancestors + [node]
        for child in ast.iter_child_nodes(node):
            stack.append((child, next_ancestors))


def _constant_is_mutable(node: ast.Constant) -> bool:
    if node.value is True or node.value is False:
        return True
    return isinstance(node.value, int) and not isinstance(node.value, bool) and node.value in (0, 1)


def _is_zero_negation(node: ast.UnaryOp) -> bool:
    """Unary minus on a numeric zero literal is equivalent, so no site."""
    operand = node.operand
    return (
        isinstance(node.op, ast.USub)
        and isinstance(operand, ast.Constant)
        and type(operand.value) in (int, float, complex)
        and operand.value == 0
    )


def _compare_is_mutable(node: ast.Compare) -> bool:
    return any(type(op) in _COMPARE_OPS for op in node.ops)


def _unary_is_mutable(node: ast.UnaryOp) -> bool:
    return type(node.op) in _UNARY_TOKENS and not _is_zero_negation(node)


def _is_mutable(node: ast.AST) -> bool:
    if isinstance(node, ast.BinOp):
        return type(node.op) in _ARITH_OPS
    if isinstance(node, ast.Compare):
        return _compare_is_mutable(node)
    if isinstance(node, ast.BoolOp):
        return True
    if isinstance(node, ast.Constant):
        return _constant_is_mutable(node)
    return isinstance(node, ast.UnaryOp) and _unary_is_mutable(node)


def _dispatch_mutation(
    node: ast.AST,
    source: str,
    line_index: list[int],
) -> tuple[str, str] | None:
    if isinstance(node, ast.BinOp):
        return _mutate_binop(source, line_index, node)
    if isinstance(node, ast.Compare):
        return _mutate_compare(source, line_index, node)
    if isinstance(node, ast.BoolOp):
        return _mutate_boolop(source, line_index, node)
    if isinstance(node, ast.Constant):
        return _mutate_constant(node)
    return None


def _classify(
    node: ast.AST,
    ancestors: list[ast.AST],
    source: str,
    line_index: list[int],
    sites: list[_RawSite],
) -> None:
    if not _is_mutable(node):
        return
    if isinstance(node, ast.UnaryOp):
        orig, mutant, end_col, desc = _mutate_unary(source, line_index, node)
        end_line = node.lineno
    else:
        mutation = _dispatch_mutation(node, source, line_index)
        if mutation is None:
            return
        orig, mutant = mutation
        end_line = node.end_lineno  # type: ignore[attr-defined]
        end_col = node.end_col_offset  # type: ignore[attr-defined]
        desc = f"{orig} -> {mutant}"
    fid = _format_function_id(ancestors)
    sites.append(
        (
            node.lineno,  # type: ignore[attr-defined]
            node.col_offset,  # type: ignore[attr-defined]
            end_line,
            end_col,
            fid,
            orig,
            mutant,
            desc,
        )
    )
