from agno.models.aws import AwsBedrock


def test_format_tools_preserves_optional_non_nullable_parameters():
    model = AwsBedrock(id="anthropic.claude-3-haiku-20240307-v1:0")
    tools = [
        {
            "type": "function",
            "function": {
                "name": "get_top_hackernews_stories",
                "description": "Fetch top Hacker News stories.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "num_stories": {"type": "integer", "description": "Number of stories"},
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_historical_stock_prices",
                "description": "Fetch stock prices.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string", "description": "Ticker symbol"},
                        "period": {"type": "string", "description": "Lookback period"},
                        "interval": {"type": "string", "description": "Bar interval"},
                    },
                    "required": ["symbol"],
                },
            },
        },
    ]

    formatted = model._format_tools_for_request(tools)
    schemas = {item["toolSpec"]["name"]: item["toolSpec"]["inputSchema"]["json"] for item in formatted}

    assert schemas["get_top_hackernews_stories"]["required"] == []
    assert schemas["get_historical_stock_prices"]["required"] == ["symbol"]


def test_format_tools_fallback_when_required_key_absent():
    model = AwsBedrock(id="anthropic.claude-3-haiku-20240307-v1:0")
    tools = [
        {
            "type": "function",
            "function": {
                "name": "legacy_tool",
                "description": "Tool without explicit required list.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": ["integer", "null"]},
                    },
                },
            },
        }
    ]

    formatted = model._format_tools_for_request(tools)
    schema = formatted[0]["toolSpec"]["inputSchema"]["json"]
    assert schema["required"] == ["query"]
