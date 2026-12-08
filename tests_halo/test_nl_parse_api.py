"""POST /v1/intents/parse: the dashboard's natural-language (Laya) prompt. Read-only; applying goes through /v1/intents."""
import importlib.util

import pytest

from test_intent_layer_api import AUTH, env  # noqa: F401  (fixture)

HAVE_LAYA = importlib.util.find_spec("laya") is not None


def parse(env, text, parser="rules", headers=AUTH):
    return env.client.post("/v1/intents/parse", json={"text": text, "parser": parser}, headers=headers)


@pytest.mark.parametrize("text, action, cls, duration", [
    ("Prioritise my Zoom call for 45 minutes", "boost", "call", 2700),
    ("Gaming ko 1 ghanta priority do", "boost", "gaming", 3600),
    ("Slow down the TV downloads for 2 hours", "deprioritize", None, 7200),   # applied as bulk whatever the class
    ("Stop the priority on my laptop", "stop", None, None),
    ("Extend my call by 10 minutes", "extend", "call", 600),
    ("what is the weather", "none", None, None),
])
def test_rule_parser_proposes_action_class_and_timer(env, text, action, cls, duration):
    r = parse(env, text)
    assert r.status_code == 200, r.text
    b = r.json()
    assert (b["action"], b["duration_s"], b["parser"]) == (action, duration, "rules")
    if cls:
        assert b["cls"] == cls
    assert b["max_ttl"] >= 3600 and b["requester"]


def test_parse_is_read_only(env):
    before = env.client.get("/v1/intents", headers=AUTH).json()
    assert parse(env, "Prioritise my call for 1 hour").status_code == 200
    assert env.client.get("/v1/intents", headers=AUTH).json() == before


def test_parse_needs_the_bearer_token(env):
    assert parse(env, "Prioritise my call", headers={}).status_code == 401


@pytest.mark.parametrize("text", ["", "x" * 301])
def test_parse_bounds_the_input(env, text):
    assert parse(env, text).status_code == 422


def test_auto_is_the_rule_parser_because_it_measured_more_accurate(env):
    assert parse(env, "Prioritise my call", parser="auto").json()["parser"] == "rules"


@pytest.mark.skipif(HAVE_LAYA, reason="laya is installed here")
def test_explicit_laya_without_the_package_is_refused_not_substituted(env):
    assert parse(env, "Prioritise my call", parser="laya").status_code == 503
