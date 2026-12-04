"""tools/check_lua_api.py 的纯 Python 辅助函数单测（离线，仅标准库）。

Offline unit tests for strip_lua, FORBIDDEN, api_names and own_fields.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "tools" / "check_lua_api.py"
_spec = importlib.util.spec_from_file_location("check_lua_api", _PATH)
assert _spec is not None and _spec.loader is not None
cla = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("check_lua_api", cla)
_spec.loader.exec_module(cla)


def _hits(line: str) -> list[int]:
    """Indexes of the FORBIDDEN rules that match one line after strip_lua."""
    s = cla.strip_lua(line)
    return [i for i, (rx, _why) in enumerate(cla.FORBIDDEN) if rx.search(s)]


# ---------------------------------------------------------------- strip_lua


def test_strip_line_comment_keeps_code_and_newline() -> None:
    assert cla.strip_lua("local a = 1 -- global\nlocal b = 2") == "local a = 1 \nlocal b = 2"


@pytest.mark.parametrize("src", ["--[[ global\nmath.random ]]", "--[=[ global\nmath.random ]=]", "--[==[ x ]] y\nz ]==]"])
def test_strip_long_comments_remove_text_and_keep_line_count(src: str) -> None:
    out = cla.strip_lua(src + "\nkeep")
    assert "global" not in out and "math.random" not in out
    assert out.count("\n") == (src + "\nkeep").count("\n")
    assert out.endswith("keep")


@pytest.mark.parametrize("src", ["x = [[ global\nmath.random ]]", "x = [==[ a ]] b\nc ]==]"])
def test_strip_long_strings_become_empty_literal_and_keep_line_count(src: str) -> None:
    out = cla.strip_lua(src)
    assert '""' in out
    assert "global" not in out and "math.random" not in out
    assert out.count("\n") == src.count("\n")


@pytest.mark.parametrize("src,inner", [
    ("--[[ zz_only_inside_comment ]]", "zz_only_inside_comment"),
    ("--[==[ zz_only_inside\nsecond ]] line ]==]", "zz_only_inside"),
    ("x = [[ zz_only_inside_string ]]", "zz_only_inside_string"),
    ("x = [==[ zz_only_inside\nstring ]] still ]==]", "zz_only_inside"),
    ("a = --[=[ zz_inline ]=] b", "zz_inline"),
])
def test_strip_removes_arbitrary_comment_and_string_content(src: str, inner: str) -> None:
    out = cla.strip_lua(src)
    assert inner not in out
    assert out.count("\n") == src.count("\n")


def test_strip_short_strings_with_escaped_quotes() -> None:
    out = cla.strip_lua("a = \"he said \\\"global\\\"\" b = 'it\\'s math.random' c = 1")
    assert "global" not in out and "math.random" not in out
    assert out.count('""') == 2
    assert out.endswith("c = 1")


def test_strip_preserves_line_numbers_across_mixed_content() -> None:
    src = "a = 1\n--[[ c1\nc2 ]]\nb = [[ s1\ns2 ]]\n-- tail\nc = 3\n"
    out = cla.strip_lua(src)
    assert out.count("\n") == src.count("\n")
    assert out.split("\n")[-2] == "c = 3"


# ---------------------------------------------------------------- FORBIDDEN


@pytest.mark.parametrize(
    ("line", "rule"),
    [
        ("global.x = 1", 0),
        ("local j = game.json_to_table(s)", 1),
        ("local s = game.table_to_json(t)", 1),
        ("for k in pairs(game.entity_prototypes) do end", 2),
        ("local r = math.random(1, 3)", 3),
        ("game.player.print('x')", 4),
        ("local e = {direction = 4}", 5),
        ("local d = defines.direction.north + 2", 6),
    ],
)
def test_forbidden_rules_catch_real_violations(line: str, rule: int) -> None:
    assert rule in _hits(line)


@pytest.mark.parametrize(
    "line",
    [
        "local my_global = 1",
        "t.global = 1",
        "local e = {direction = defines.direction.north}",
        "local d = defines.direction.north",
        "-- global.x = 1 and math.random()",
        "local s = 'game.player and math.random'",
        "--[[ game.entity_prototypes ]] local ok = true",
    ],
)
def test_forbidden_rules_have_no_false_positives(line: str) -> None:
    assert _hits(line) == []


def test_forbidden_has_seven_rules_with_reasons() -> None:
    assert len(cla.FORBIDDEN) == 7
    assert all(why for _rx, why in cla.FORBIDDEN)


# ---------------------------------------------------------------- api_names


def _api() -> dict:
    return {
        "classes": [
            {
                "name": "LuaSurface",
                "methods": [
                    {
                        "name": "create_entity",
                        "parameters": [{"name": "surface_param"}],
                        "variant_parameter_groups": [{"parameters": [{"name": "group_param"}]}],
                    }
                ],
                "attributes": [{"name": "daytime"}],
                "operators": [{"name": "call"}],
            }
        ],
        "concepts": [
            {
                "name": "SomeConcept",
                "type": {
                    "parameters": [{"name": "concept_field", "type": {"parameters": [{"name": "nested_field"}]}}],
                    "variant_parameter_groups": [{"parameters": [{"name": "concept_group_field"}]}],
                    "options": [{"parameters": [{"name": "option_field"}]}],
                    "value": {"parameters": [{"name": "value_field"}]},
                    "key": {"parameters": [{"name": "key_field"}]},
                },
            },
            {"name": "StringConcept", "type": "string"},
        ],
        "events": [{"name": "on_built", "data": [{"name": "event_field"}]}],
        "defines": [
            {
                "name": "direction",
                "values": [{"name": "north"}],
                "subkeys": [{"name": "sub", "values": [{"name": "deep_value"}]}],
            }
        ],
        "global_objects": [{"name": "game"}],
        "global_functions": [{"name": "log"}],
    }


def test_api_names_collects_every_section() -> None:
    names = cla.api_names(_api())
    expected = {
        "LuaSurface", "create_entity", "surface_param", "group_param", "daytime", "call",
        "SomeConcept", "concept_field", "nested_field", "concept_group_field", "option_field",
        "value_field", "key_field", "StringConcept", "on_built", "event_field",
        "direction", "north", "sub", "deep_value", "game", "log",
    }
    assert names == expected


def test_api_names_global_functions_are_optional() -> None:
    api = _api()
    del api["global_functions"]
    names = cla.api_names(api)
    assert "game" in names and "log" not in names


def test_api_names_ignores_unknown_names() -> None:
    api = _api()
    api["classes"][0]["description"] = "not_in_api"
    api["classes"][0]["methods"][0]["doc"] = "not_in_api"
    api["events"][0]["notes"] = "not_in_api"
    api["unknown_section"] = [{"name": "not_in_api"}]
    assert "not_in_api" not in cla.api_names(api)
    assert "not_in_api" not in cla.api_names(_api())


# ---------------------------------------------------------------- own_fields


def test_own_fields_table_keys_dot_assignments_and_functions() -> None:
    src = "local t = {alpha = 1, [\"beta\"] = 2}\nm.delta = 4\nfunction m.eps() end\nfunction m:zeta() end\n"
    got = cla.own_fields([src])
    assert {"alpha", "beta", "delta", "eps", "zeta"} <= got


def test_own_fields_request_tables_storage_and_labels() -> None:
    src = "local x = args.foo + req.bar\nstorage.cache.entry = 1\nlocal y = storage.a.b\n::retry::\n"
    got = cla.own_fields([src])
    assert {"foo", "bar", "entry", "b", "retry"} <= got


def test_own_fields_does_not_treat_comparison_as_assignment() -> None:
    got = cla.own_fields(["if obj.same == 1 then end\n"])
    assert "same" not in got


def test_own_fields_merges_several_sources() -> None:
    got = cla.own_fields(["m.one = 1\n", "m.two = 2\n"])
    assert {"one", "two"} <= got
