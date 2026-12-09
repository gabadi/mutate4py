"""Unit tests for manifest embed/extract/diff (F2)."""

import hashlib
import json
import pytest

from mutate4py._manifest import (
    _find_manifest_block,
    _uncomment_line,
    build_manifest,
    diff_manifests,
    embed_manifest,
    extract_manifest,
    source_sha256,
    strip_manifest,
)


def _make_manifest(**overrides) -> dict:
    base = {
        "version": 1,
        "module_hash": "abc123",
        "functions": [],
    }
    base.update(overrides)
    return base


@pytest.mark.unit
def test_strip_no_marker_returns_source_unchanged():
    src = "x = 1\n"
    assert strip_manifest(src) == src


@pytest.mark.unit
def test_strip_no_marker_trailing_newlines_preserved():
    src = "x = 1\n\n"
    assert strip_manifest(src) == src


@pytest.mark.unit
def test_strip_removes_footer():
    src = "x = 1\n"
    marker = "# mutate4py-manifest-begin\n# {}\n# mutate4py-manifest-end\n"
    embedded = src.rstrip("\n") + "\n\n" + marker
    assert strip_manifest(embedded) == "x = 1\n"


@pytest.mark.unit
def test_strip_leaves_trailing_single_newline():
    marker = "# mutate4py-manifest-begin\n# {}\n# mutate4py-manifest-end\n"
    embedded = "x = 1\n\n" + marker
    stripped = strip_manifest(embedded)
    assert stripped == "x = 1\n"


@pytest.mark.unit
def test_embed_appends_begin_end_markers():
    src = "x = 1\n"
    m = _make_manifest()
    result = embed_manifest(src, m)
    assert "# mutate4py-manifest-begin\n" in result
    assert "# mutate4py-manifest-end\n" in result


@pytest.mark.unit
def test_embed_json_line_starts_with_hash_space():
    src = "x = 1\n"
    m = _make_manifest()
    result = embed_manifest(src, m)
    lines = result.splitlines()
    begin_idx = lines.index("# mutate4py-manifest-begin")
    json_line = lines[begin_idx + 1]
    assert json_line.startswith("# ")
    json.loads(json_line[2:])


@pytest.mark.unit
def test_embed_json_is_compact_no_spaces():
    src = "x = 1\n"
    m = _make_manifest(functions=[{"id": "func/foo", "name": "foo", "line": 1, "end_line": 2, "hash": "x"}])
    result = embed_manifest(src, m)
    lines = result.splitlines()
    begin_idx = lines.index("# mutate4py-manifest-begin")
    json_line = lines[begin_idx + 1][2:]
    assert '", "' not in json_line and '": "' not in json_line


@pytest.mark.unit
def test_embed_body_above_footer_is_trimmed_original():
    src = "x = 1\n\n\n"
    m = _make_manifest()
    result = embed_manifest(src, m)
    begin_idx = result.index("# mutate4py-manifest-begin")
    body = result[:begin_idx]
    assert body == "x = 1\n\n\n"


@pytest.mark.unit
def test_embed_strip_then_re_embed_is_idempotent_body():
    src = "def foo():\n    return 1\n"
    m = _make_manifest()
    first = embed_manifest(src, m)
    second = embed_manifest(first, m)
    begin_first = first.index("# mutate4py-manifest-begin")
    begin_second = second.index("# mutate4py-manifest-begin")
    assert first[:begin_first] == second[:begin_second]


@pytest.mark.unit
def test_embed_exactly_one_begin_marker_after_re_embed():
    src = "x = 1\n"
    m = _make_manifest()
    first = embed_manifest(src, m)
    second = embed_manifest(first, m)
    assert second.count("# mutate4py-manifest-begin") == 1


@pytest.mark.unit
def test_find_manifest_block_no_markers_returns_none():
    assert _find_manifest_block("x = 1\n") is None


@pytest.mark.unit
def test_find_manifest_block_begin_only_returns_none():
    assert _find_manifest_block("x = 1\n# mutate4py-manifest-begin\n") is None


@pytest.mark.unit
def test_find_manifest_block_end_only_returns_none():
    assert _find_manifest_block("x = 1\n# mutate4py-manifest-end\n") is None


@pytest.mark.unit
def test_find_manifest_block_end_before_begin_returns_none():
    src = "# mutate4py-manifest-end\n# mutate4py-manifest-begin\n"
    assert _find_manifest_block(src) is None


@pytest.mark.unit
def test_find_manifest_block_returns_between_markers():
    src = "# mutate4py-manifest-begin\n# payload\n# mutate4py-manifest-end\n"
    block = _find_manifest_block(src)
    assert block is not None
    assert "payload" in block


@pytest.mark.unit
def test_uncomment_line_empty_returns_empty():
    assert _uncomment_line("") == ""


@pytest.mark.unit
def test_uncomment_line_whitespace_only_returns_empty():
    assert _uncomment_line("   ") == ""


@pytest.mark.unit
def test_uncomment_line_hash_only_returns_empty():
    assert _uncomment_line("#") == ""


@pytest.mark.unit
def test_uncomment_line_strips_hash_prefix():
    assert _uncomment_line("# hello") == "hello"


@pytest.mark.unit
def test_uncomment_line_hash_no_space_strips_single_hash():
    assert _uncomment_line("#hello") == "hello"


@pytest.mark.unit
def test_uncomment_line_non_comment_returns_stripped():
    assert _uncomment_line("  hello  ") == "hello"


@pytest.mark.unit
def test_extract_no_markers_returns_none_false():
    assert extract_manifest("x = 1\n") == (None, False)


@pytest.mark.unit
def test_extract_begin_only_returns_none_false():
    src = "x = 1\n# mutate4py-manifest-begin\n"
    assert extract_manifest(src) == (None, False)


@pytest.mark.unit
def test_extract_end_before_begin_returns_none_false():
    src = "# mutate4py-manifest-end\n# mutate4py-manifest-begin\n"
    assert extract_manifest(src) == (None, False)


@pytest.mark.unit
def test_extract_bad_json_returns_none_false():
    src = "x = 1\n# mutate4py-manifest-begin\n# not-json\n# mutate4py-manifest-end\n"
    assert extract_manifest(src) == (None, False)


@pytest.mark.unit
def test_extract_valid_returns_manifest_true():
    src = "x = 1\n"
    m = _make_manifest()
    embedded = embed_manifest(src, m)
    result, ok = extract_manifest(embedded)
    assert ok is True
    assert result is not None


@pytest.mark.unit
def test_extract_is_inverse_of_embed():
    src = "def foo():\n    return 1\n"
    m = _make_manifest(functions=[{"id": "func/foo", "name": "foo", "line": 1, "end_line": 2, "hash": "abc"}])
    embedded = embed_manifest(src, m)
    result, ok = extract_manifest(embedded)
    assert ok is True
    assert result["version"] == m["version"]
    assert result["module_hash"] == m["module_hash"]
    assert result["functions"] == m["functions"]


@pytest.mark.unit
def test_build_manifest_version_is_1():
    src = "x = 1\n"
    m = build_manifest(src)
    assert m["version"] == 1


@pytest.mark.unit
def test_build_manifest_carries_no_tested_at():
    src = "x = 1\n"
    m = build_manifest(src)
    assert "tested_at" not in m


@pytest.mark.unit
def test_build_manifest_functions_empty_for_no_defs():
    src = "x = 1\n"
    m = build_manifest(src)
    assert m["functions"] == []


@pytest.mark.unit
def test_build_manifest_module_hash_non_empty():
    src = "x = 1\n"
    m = build_manifest(src)
    assert isinstance(m["module_hash"], str) and len(m["module_hash"]) > 0


@pytest.mark.unit
def test_build_manifest_records_def_function():
    src = "def foo():\n    return 1\n"
    m = build_manifest(src)
    assert len(m["functions"]) == 1
    fn = m["functions"][0]
    assert fn["id"] == "func/foo"
    assert fn["name"] == "foo"


@pytest.mark.unit
def test_build_manifest_records_async_def():
    src = "async def foo():\n    return 1\n"
    m = build_manifest(src)
    assert len(m["functions"]) == 1
    assert m["functions"][0]["id"] == "func/foo"


@pytest.mark.unit
def test_build_manifest_method_id():
    src = "class C:\n    def m(self):\n        return 1\n"
    m = build_manifest(src)
    assert m["functions"][1]["id"] == "func/C.m"
    assert m["functions"][1]["name"] == "m"


@pytest.mark.unit
def test_build_manifest_of_a_footed_source_equals_build_of_its_body():
    body = "def foo():\n    return 1\n"
    footed = embed_manifest(body, _make_manifest(module_hash="stale"))
    assert build_manifest(footed) == build_manifest(body)


def _entries(src):
    return {fn["id"]: fn for fn in build_manifest(src)["functions"]}


@pytest.mark.unit
def test_build_manifest_records_a_class_as_its_own_unit_beside_its_methods():
    entries = _entries("class C:\n    LIMIT = 2\n\n    def m(self):\n        return 1\n")
    assert list(entries) == ["class/C", "func/C.m"]
    assert (entries["class/C"]["name"], entries["class/C"]["line"], entries["class/C"]["end_line"]) == ("C", 1, 5)


@pytest.mark.unit
def test_build_manifest_records_a_class_nested_in_a_class_but_not_one_inside_a_function():
    entries = _entries("class A:\n    class B:\n        X = 1\n\n\ndef f():\n    class C:\n        X = 1\n")
    assert list(entries) == ["class/A", "class/A.B", "func/f"]


@pytest.mark.unit
def test_two_classes_that_nest_a_class_of_the_same_name_get_two_entries():
    entries = _entries("class A:\n    class Meta:\n        X = 1\n\n\nclass B:\n    class Meta:\n        X = 2\n")
    assert list(entries) == ["class/A", "class/A.Meta", "class/B", "class/B.Meta"]
    assert entries["class/A.Meta"]["line"] != entries["class/B.Meta"]["line"]


@pytest.mark.unit
def test_two_classes_that_nest_a_class_with_the_same_method_get_two_function_entries():
    src = (
        "class A:\n    class Meta:\n        def f(self):\n            return 1\n\n\n"
        "class B:\n    class Meta:\n        def f(self):\n            return 2\n"
    )
    entries = _entries(src)
    assert [i for i in entries if i.startswith("func/")] == ["func/A.Meta.f", "func/B.Meta.f"]


@pytest.mark.unit
def test_a_class_hash_ignores_an_edit_to_a_method_body():
    before = _entries("class C:\n    LIMIT = 2\n\n    def m(self):\n        return 1\n")
    after = _entries("class C:\n    LIMIT = 2\n\n    def m(self):\n        return 2\n")
    assert before["class/C"]["hash"] == after["class/C"]["hash"]
    assert before["func/C.m"]["hash"] != after["func/C.m"]["hash"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "edited",
    [
        "class C:\n    LIMIT = 3\n",
        "@wrap\nclass C:\n    LIMIT = 2\n",
        "class C(Base):\n    LIMIT = 2\n",
    ],
)
def test_a_class_hash_changes_with_its_body_decorators_or_bases(edited):
    assert _entries("class C:\n    LIMIT = 2\n")["class/C"]["hash"] != _entries(edited)["class/C"]["hash"]


@pytest.mark.unit
def test_an_outer_class_hash_ignores_an_edit_to_a_nested_class():
    before = _entries("class A:\n    X = 1\n\n    class B:\n        Y = 1\n")
    after = _entries("class A:\n    X = 1\n\n    class B:\n        Y = 2\n")
    assert before["class/A"]["hash"] == after["class/A"]["hash"]
    assert before["class/A.B"]["hash"] != after["class/A.B"]["hash"]


@pytest.mark.unit
def test_build_manifest_line_is_def_line_not_decorator():
    src = "@decorator\ndef foo():\n    return 1\n"
    m = build_manifest(src)
    fn = m["functions"][0]
    assert fn["line"] == 2


@pytest.mark.unit
def test_build_manifest_function_has_line_end_line_hash():
    src = "def foo():\n    return 1\n"
    m = build_manifest(src)
    fn = m["functions"][0]
    assert "line" in fn
    assert "end_line" in fn
    assert "hash" in fn


@pytest.mark.unit
def test_build_manifest_hash_stable_across_whitespace_reformat():
    src1 = "def foo():\n    return 1\n"
    src2 = "def foo():\n    return   1\n"
    m1 = build_manifest(src1)
    m2 = build_manifest(src2)
    assert m1["functions"][0]["hash"] == m2["functions"][0]["hash"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "src1,src2",
    [
        ("def foo(a, b):\n    return a + b\n", "def foo(a, b):\n    return a - b\n"),
        ("def foo():\n    return 1\n", "def bar():\n    return 1\n"),
    ],
)
def test_build_manifest_hash_changes_for_semantic_edit(src1, src2):
    m1 = build_manifest(src1)
    m2 = build_manifest(src2)
    assert m1["functions"][0]["hash"] != m2["functions"][0]["hash"]


@pytest.mark.unit
def test_build_manifest_hash_stable_for_comment_edit():
    src1 = "def foo():\n    return 1\n"
    src2 = "def foo():\n    # a comment\n    return 1\n"
    m1 = build_manifest(src1)
    m2 = build_manifest(src2)
    assert m1["functions"][0]["hash"] == m2["functions"][0]["hash"]


@pytest.mark.unit
def test_build_manifest_module_hash_stable_for_comment_edit():
    src1 = "x = 1\n"
    src2 = "# comment\nx = 1\n"
    m1 = build_manifest(src1)
    m2 = build_manifest(src2)
    assert m1["module_hash"] == m2["module_hash"]


@pytest.mark.unit
def test_build_manifest_functions_ordered_by_line():
    src = "def foo():\n    return 1\n\ndef bar():\n    return 2\n"
    m = build_manifest(src)
    assert len(m["functions"]) == 2
    assert m["functions"][0]["line"] <= m["functions"][1]["line"]


@pytest.mark.unit
def test_build_manifest_nested_function_not_recorded():
    src = "def outer():\n    def inner():\n        pass\n    return inner\n"
    m = build_manifest(src)
    ids = [fn["id"] for fn in m["functions"]]
    assert "func/outer" in ids
    assert "func/inner" not in ids


@pytest.mark.unit
def test_build_manifest_source_sha256_matches_raw_bytes():
    src = "def foo():\n    return 1\n"
    m = build_manifest(src)
    assert m["source_sha256"] == hashlib.sha256(src.encode()).hexdigest()


@pytest.mark.unit
def test_build_manifest_source_sha256_changes_for_comment_only_edit():
    """Byte-level, unlike module_hash/functions[*].hash which are AST-level."""
    src1 = "def foo():\n    return 1\n"
    src2 = "def foo():\n    # a comment\n    return 1\n"
    m1 = build_manifest(src1)
    m2 = build_manifest(src2)
    assert m1["source_sha256"] != m2["source_sha256"]


@pytest.mark.unit
def test_build_manifest_source_sha256_stable_for_identical_bytes():
    src = "def foo():\n    return 1\n"
    m1 = build_manifest(src)
    m2 = build_manifest(src)
    assert m1["source_sha256"] == m2["source_sha256"]


@pytest.mark.unit
def test_source_sha256_matches_hashlib_directly():
    src = "x = 1\n"
    assert source_sha256(src) == hashlib.sha256(src.encode()).hexdigest()


@pytest.mark.unit
def test_source_sha256_differs_for_different_source():
    assert source_sha256("x = 1\n") != source_sha256("x = 2\n")


def _fn(id_: str, hash_: str) -> dict:
    return {
        "id": id_,
        "name": id_.split("/")[-1],
        "line": 1,
        "end_line": 2,
        "hash": hash_,
    }


@pytest.mark.unit
def test_diff_none_previous_returns_all_current_ids():
    current = _make_manifest(functions=[_fn("func/a", "h1"), _fn("func/b", "h2")])
    changed = diff_manifests(None, current)
    assert changed == {"func/a", "func/b"}


@pytest.mark.unit
def test_diff_same_hash_no_change():
    prev = _make_manifest(functions=[_fn("func/a", "h1")])
    curr = _make_manifest(functions=[_fn("func/a", "h1")])
    assert diff_manifests(prev, curr) == set()


@pytest.mark.unit
def test_diff_changed_hash_reports_id():
    prev = _make_manifest(functions=[_fn("func/a", "h1")])
    curr = _make_manifest(functions=[_fn("func/a", "h2")])
    assert diff_manifests(prev, curr) == {"func/a"}


@pytest.mark.unit
def test_diff_new_id_in_current_is_changed():
    prev = _make_manifest(functions=[_fn("func/a", "h1")])
    curr = _make_manifest(functions=[_fn("func/a", "h1"), _fn("func/b", "h3")])
    assert diff_manifests(prev, curr) == {"func/b"}


@pytest.mark.unit
def test_diff_removed_id_silently_dropped():
    prev = _make_manifest(functions=[_fn("func/a", "h1"), _fn("func/b", "h2")])
    curr = _make_manifest(functions=[_fn("func/a", "h1")])
    assert diff_manifests(prev, curr) == set()


@pytest.mark.unit
def test_diff_module_hash_not_in_changed_set():
    prev = _make_manifest(module_hash="old", functions=[_fn("func/a", "h1")])
    curr = _make_manifest(module_hash="new", functions=[_fn("func/a", "h1")])
    changed = diff_manifests(prev, curr)
    assert "module_hash" not in changed
    assert changed == set()


@pytest.mark.unit
def test_strip_source_with_double_trailing_newline_before_marker():
    src = "x = 1\n\n"
    marker = "# mutate4py-manifest-begin\n# {}\n# mutate4py-manifest-end\n"
    embedded = src + marker
    stripped = strip_manifest(embedded)
    assert stripped == "x = 1\n"
    assert stripped.endswith("\n")
    assert not stripped.endswith("\n\n")


@pytest.mark.unit
def test_embed_compact_json_no_space_after_colon():
    src = "x = 1\n"
    m = _make_manifest(functions=[{"id": "func/foo", "name": "foo", "line": 1, "end_line": 2, "hash": "abc"}])
    result = embed_manifest(src, m)
    lines = result.splitlines()
    begin_idx = lines.index("# mutate4py-manifest-begin")
    json_line = lines[begin_idx + 1][2:]
    assert ": " not in json_line, "No space after colon (compact separators)"
    assert ", " not in json_line, "No space after comma (compact separators)"


@pytest.mark.unit
def test_uncomment_line_hash_no_space_returns_payload():
    assert _uncomment_line("#hello") == "hello"


@pytest.mark.unit
def test_find_manifest_block_end_only_is_none():
    src = "x = 1\n# mutate4py-manifest-end\n"
    assert _find_manifest_block(src) is None


@pytest.mark.unit
def test_extract_functions_two_functions_ordered_by_line():
    src = "def foo():\n    return 1\n\ndef bar():\n    return 2\n"
    m = build_manifest(src)
    lines = [fn["line"] for fn in m["functions"]]
    assert lines == sorted(lines), "Functions must be ordered by line ascending"
    assert m["functions"][0]["name"] == "foo"
    assert m["functions"][1]["name"] == "bar"


@pytest.mark.unit
def test_strip_manifest_rstrip_only_newlines_not_spaces():
    src = "x = 1   \n"
    marker = "# mutate4py-manifest-begin\n# {}\n# mutate4py-manifest-end\n"
    embedded = src + marker
    stripped = strip_manifest(embedded)
    assert stripped == "x = 1   \n", f"Expected spaces preserved, got {stripped!r}"


@pytest.mark.unit
def test_strip_manifest_rstrip_only_newlines_not_x_chars():
    src = "varX\n"
    marker = "# mutate4py-manifest-begin\n# {}\n# mutate4py-manifest-end\n"
    embedded = src + marker
    stripped = strip_manifest(embedded)
    assert stripped == "varX\n", f"Expected trailing X preserved, got {stripped!r}"


@pytest.mark.unit
def test_embed_manifest_rstrip_only_newlines_not_spaces():
    src = "x = 1   \n"
    m = _make_manifest()
    result = embed_manifest(src, m)
    begin_idx = result.index("# mutate4py-manifest-begin")
    body = result[:begin_idx]
    assert "   " in body, f"Trailing spaces should be preserved in body: {body!r}"


@pytest.mark.unit
def test_embed_manifest_rstrip_only_newlines_not_x_chars():
    src = "varX\n"
    m = _make_manifest()
    result = embed_manifest(src, m)
    begin_idx = result.index("# mutate4py-manifest-begin")
    body = result[:begin_idx]
    assert "varX" in body, f"Expected trailing X preserved in body: {body!r}"


@pytest.mark.unit
def test_find_manifest_block_rfind_vs_find_single_marker():
    src = "x = 1\n# mutate4py-manifest-begin\n# {}\n# mutate4py-manifest-end\n"
    block = _find_manifest_block(src)
    assert block is not None
    assert "{}" in block


@pytest.mark.unit
def test_find_manifest_block_end_idx_sentinel():
    src = "x = 1\n# mutate4py-manifest-begin\n"
    assert _find_manifest_block(src) is None


@pytest.mark.unit
def test_find_manifest_block_end_before_begin_returns_none_for_the_bare_pair():
    src = "# mutate4py-manifest-end\n# mutate4py-manifest-begin\n"
    assert _find_manifest_block(src) is None


@pytest.mark.unit
def test_extract_manifest_space_join_matters():
    src = 'x = 1\n# mutate4py-manifest-begin\n# {"a": 1}\n# mutate4py-manifest-end\n'
    result, ok = extract_manifest(src)
    assert ok is True
    assert result == {"a": 1}


@pytest.mark.unit
def test_extract_manifest_multiline_json_space_join():
    src = 'x = 1\n# mutate4py-manifest-begin\n# {"version":\n# 1}\n# mutate4py-manifest-end\n'
    result, ok = extract_manifest(src)
    assert ok is True
    assert result == {"version": 1}


@pytest.mark.unit
def test_strip_manifest_find_vs_rfind_double_begin():
    src = (
        "x = 1\n"
        "# mutate4py-manifest-begin\n"
        "# old stuff\n"
        "# mutate4py-manifest-end\n"
        "# mutate4py-manifest-begin\n"
        "# {}\n"
        "# mutate4py-manifest-end\n"
    )
    result = strip_manifest(src)
    assert "# mutate4py-manifest-begin" not in result


@pytest.mark.unit
def test_find_manifest_block_find_vs_rfind_double_markers():
    src = (
        "# mutate4py-manifest-begin\n"
        "# {}\n"
        "# mutate4py-manifest-end\n"
        "# mutate4py-manifest-begin\n"
        '# {"version": 1}\n'
        "# mutate4py-manifest-end\n"
    )
    block = _find_manifest_block(src)
    assert block is not None
    assert "{}" in block


@pytest.mark.unit
def test_find_manifest_block_rfind_end_includes_too_much():
    src = (
        "# mutate4py-manifest-begin\n"
        '# {"a": 1}\n'
        "# mutate4py-manifest-end\n"
        "# ONLY_IN_SECOND_BLOCK\n"
        "# mutate4py-manifest-end\n"
    )
    block = _find_manifest_block(src)
    assert block is not None
    assert "ONLY_IN_SECOND_BLOCK" not in block
