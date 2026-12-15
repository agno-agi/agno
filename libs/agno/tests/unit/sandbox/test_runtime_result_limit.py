"""A long run keeps its answer when its transcript alone is over the result limit.

The sandbox runtime refuses to return an execution result larger than ``_MAX_RESULT``.
For a long coding session the payload is dominated by tool results (every file read and
command output), not by the final answer, so the whole run used to be discarded. These
tests cover the trimming that keeps the run.
"""

from agno.sandbox import runtime


def _result(*, tool_chars: int = 0, messages=None):
    tools = [{"tool_name": "read", "result": "x" * tool_chars}] if tool_chars else []
    return {
        "type": "execution_finished",
        "run": {"run_id": "r", "content": "the answer", "tools": tools, "messages": messages or []},
        "session": {},
    }


def test_small_result_is_untouched():
    result = _result(tool_chars=100)

    fitted = runtime._fit_result(result)

    assert fitted["run"]["tools"][0]["result"] == "x" * 100
    assert "truncated_tool_results" not in fitted


def test_oversized_tool_result_is_trimmed_and_the_answer_kept():
    limit = 20_000
    result = _result(tool_chars=200_000)

    fitted = runtime._fit_result(result, limit)

    assert len(runtime._encode(fitted)) <= limit
    assert fitted["run"]["content"] == "the answer"
    assert fitted["truncated_tool_results"] == 1
    assert fitted["run"]["tools"][0]["result"].endswith(runtime._TRUNCATION_MARKER)


def test_oversized_tool_messages_are_trimmed_and_other_messages_are_not():
    limit = 20_000
    result = _result(
        messages=[
            {"role": "tool", "content": "y" * 100_000},
            {"role": "assistant", "content": "z" * 100},
        ]
    )

    fitted = runtime._fit_result(result, limit)

    assert len(runtime._encode(fitted)) <= limit
    assert fitted["run"]["messages"][0]["content"].endswith(runtime._TRUNCATION_MARKER)
    assert fitted["run"]["messages"][1]["content"] == "z" * 100


def test_result_without_a_run_is_returned_unchanged():
    result = {"type": "execution_error", "error": "boom"}

    assert runtime._fit_result(result) == result


def test_result_that_cannot_be_trimmed_stays_oversized():
    limit = 1_000
    result = _result(tool_chars=10)
    result["run"]["content"] = "q" * 5_000

    fitted = runtime._fit_result(result, limit)

    assert len(runtime._encode(fitted)) > limit
    assert "truncated_tool_results" not in fitted
