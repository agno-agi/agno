"""Tests for DashScope request parameters.

Regression tests for #12110: DashScope used to send `enable_thinking: false` on
every request, which Model Studio rejects for thinking-only models (e.g. glm-5.3).
`enable_thinking` now defaults to None and is only sent when explicitly set.
"""

from agno.models.dashscope import DashScope


def test_default_omits_enable_thinking():
    """A default DashScope model sends no enable_thinking flag at all."""
    model = DashScope(id="glm-5.3", api_key="<redacted>")
    params = model.get_request_params()

    assert "enable_thinking" not in (params.get("extra_body") or {})


def test_explicit_enable_thinking_false_is_sent():
    """An explicit enable_thinking=False is still sent (preserves #4290)."""
    model = DashScope(id="Qwen/Qwen3-235B-A22B", api_key="<redacted>", enable_thinking=False)
    params = model.get_request_params()

    assert params["extra_body"]["enable_thinking"] is False


def test_explicit_enable_thinking_true_is_sent():
    """An explicit enable_thinking=True is sent."""
    model = DashScope(id="qvq-max", api_key="<redacted>", enable_thinking=True)
    params = model.get_request_params()

    assert params["extra_body"]["enable_thinking"] is True


def test_thinking_budget_alone_is_sent_without_enable_thinking():
    """A caller who sets only thinking_budget still gets the budget sent,
    without an enable_thinking flag riding along."""
    model = DashScope(id="glm-5.2", api_key="<redacted>", thinking_budget=512)
    params = model.get_request_params()

    assert params["extra_body"]["thinking_budget"] == 512
    assert "enable_thinking" not in params["extra_body"]


def test_thinking_budget_with_explicit_enable_thinking_false():
    """thinking_budget and an explicit enable_thinking=False are both sent."""
    model = DashScope(id="glm-5.2", api_key="<redacted>", enable_thinking=False, thinking_budget=512)
    params = model.get_request_params()

    assert params["extra_body"] == {"enable_thinking": False, "thinking_budget": 512}


def test_include_thoughts_overrides_enable_thinking():
    """include_thoughts still drives enable_thinking when it is set."""
    model = DashScope(id="qwen-plus", api_key="<redacted>", include_thoughts=True)
    assert model.get_request_params()["extra_body"]["enable_thinking"] is True

    model = DashScope(id="qwen-plus", api_key="<redacted>", include_thoughts=False)
    assert model.get_request_params()["extra_body"]["enable_thinking"] is False


def test_user_extra_body_merged_with_thinking_params():
    """A user-supplied extra_body is preserved and merged with the thinking flags.

    Exercises the merge branch: both a user extra_body entry and explicit
    thinking settings are passed, so a replacement of extra_body (instead of
    a merge) would drop custom_key and fail this test.
    """
    model = DashScope(
        id="glm-5.3",
        api_key="<redacted>",
        extra_body={"custom_key": "custom_value"},
        enable_thinking=False,
        thinking_budget=512,
    )
    params = model.get_request_params()

    assert params["extra_body"] == {
        "custom_key": "custom_value",
        "enable_thinking": False,
        "thinking_budget": 512,
    }
