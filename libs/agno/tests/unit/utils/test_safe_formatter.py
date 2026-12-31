import pytest

from agno.utils.safe_formatter import SafeFormatter


@pytest.mark.parametrize(
    "template,args,kwargs,expected",
    [
        ("{} {}", ("hello", "world"), {}, "hello world"),
        ("{1} {0}", ("first", "second"), {}, "second first"),
        ("{0} {name}", ("hello",), {"name": "world"}, "hello world"),
        ("{0:.2f}", (1.234,), {}, "1.23"),
        ("{0[label]}", ({"label": "value"},), {}, "value"),
        ("{0!r}", ("text",), {}, "'text'"),
    ],
)
def test_formatter_resolves_positional_values(template, args, kwargs, expected):
    assert SafeFormatter().format(template, *args, **kwargs) == expected


def test_missing_positional_argument_retains_existing_fallback():
    assert SafeFormatter().format("{0} {1}", "only one") == "only one 1"
    assert SafeFormatter().format("Use {0} here", name="x") == "Use 0 here"


def test_missing_named_argument_retains_existing_fallback():
    assert SafeFormatter().format("{known} {missing}", known="value") == "value missing"


def test_invalid_format_specifier_retains_literal_fallback():
    assert SafeFormatter().format('{foo:"bar"}', foo="val") == '{val:"bar"}'
    assert SafeFormatter().format('{missing:"bar"}') == '{missing:"bar"}'
