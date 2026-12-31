from typing import Any, Dict

from agno.models.response import ToolExecution
from agno.os.interfaces.slack.builders import build_pause_message
from agno.os.interfaces.slack.ids import (
    ACTION_EXTERNAL_RESULT,
    ACTION_FEEDBACK_SELECT,
    ACTION_INPUT_FIELD_PREFIX,
    ACTION_ROW_APPROVE,
    ACTION_ROW_REJECT,
    ACTION_SUBMIT,
    parse_row_block_id,
    pause_block_id,
    row_block_id,
)
from agno.os.interfaces.slack.interactions import parse_submit_payload
from agno.run.requirement import RunRequirement, UserFeedbackQuestion
from agno.tools.function import UserFeedbackOption, UserInputField

# -- Helpers --


def _make_tool_execution(**overrides) -> ToolExecution:
    defaults = dict(tool_name="do_something", tool_args={"path": "/tmp/demo.txt"})
    defaults.update(overrides)
    return ToolExecution(**defaults)


def _make_requirement(req_id: str = "r1", **te_overrides) -> RunRequirement:
    return RunRequirement(tool_execution=_make_tool_execution(**te_overrides), id=req_id)


def _submit_payload(state_values=None, message_blocks=None) -> Dict[str, Any]:
    return {
        "state": {"values": state_values or {}},
        "message": {"blocks": message_blocks or []},
    }


# -- pause_type property --


class TestPauseType:
    def test_user_feedback_wins(self):
        # Priority: feedback > external > input > confirmation (most specific wins)
        req = _make_requirement(
            user_feedback_schema=[UserFeedbackQuestion(question="?", options=[UserFeedbackOption(label="A")])],
            requires_user_input=True,
            requires_confirmation=True,
        )
        assert req.pause_type == "user_feedback"

    def test_external_execution_wins_over_input_and_confirmation(self):
        req = _make_requirement(
            external_execution_required=True,
            requires_user_input=True,
            requires_confirmation=True,
        )
        assert req.pause_type == "external_execution"

    def test_user_input_wins_over_confirmation(self):
        req = _make_requirement(requires_user_input=True, requires_confirmation=True)
        assert req.pause_type == "user_input"

    def test_defaults_to_confirmation(self):
        req = _make_requirement(requires_confirmation=True)
        assert req.pause_type == "confirmation"

    def test_missing_tool_execution_is_confirmation(self):
        req = _make_requirement()
        req.tool_execution = None
        assert req.pause_type == "confirmation"


# -- row_block_id / parse_row_block_id --


class TestRowBlockId:
    def test_pending_round_trip(self):
        assert parse_row_block_id(row_block_id("r1", "confirmation")) == {
            "req_id": "r1",
            "kind": "confirmation",
            "status": "pending",
        }

    def test_decided_round_trip(self):
        assert parse_row_block_id(row_block_id("r1", "confirmation", decided="approve")) == {
            "req_id": "r1",
            "kind": "confirmation",
            "status": "decided",
            "decided": "approve",
        }

    def test_non_row_prefix_returns_none(self):
        assert parse_row_block_id("pause:A1") is None
        assert parse_row_block_id("rowact:r1:confirmation") is None


# -- Confirmation row --


class TestConfirmationRow:
    def test_block_type_is_card(self):
        # Confirmation renders as a single Card with title (tool name),
        # subtitle (args), and embedded Approve/Deny buttons. Coexists with
        # the streaming plan/task_card above; dropped on decision via
        # chat.update.
        req = _make_requirement(tool_name="delete_file")
        blocks = build_pause_message("A1", [req])
        assert [b.type for b in blocks] == ["card"]

    def test_card_title_contains_tool_name(self):
        card = build_pause_message("A1", [_make_requirement(tool_name="delete_file")])[0]
        assert card.title.text == "*delete_file*"

    def test_card_body_renders_args(self):
        card = build_pause_message("A1", [_make_requirement(tool_name="delete_file", tool_args={"path": "/tmp/x"})])[0]
        assert "path" in card.body.text
        assert "/tmp/x" in card.body.text

    def test_start_pr_shows_scope_and_preserves_the_exact_decision(self):
        args = {
            "tasks": [{"title": "Fix `parser` <@U1>", "task_id": "task-123", "updated_at": 321, "revision": "abc123"}],
            "executor_type": "agent",
            "executor_id": "coder",
            "start_and_open_pr_in": "example/sdk",
        }
        req = _make_requirement(tool_name="accept_company_task", tool_args=args)
        card, details = build_pause_message("A1", [req], owner="U2")
        assert "Fix" in card.title.text and "<@U1>" not in card.title.text
        assert "example/sdk" in card.body.text and "No merge or deploy" in card.body.text
        assert all(value in details.text.text for value in ("task-123", "321", "coder", "abc123"))
        assert [action.text.text for action in card.actions] == ["Start Task", "Decline"]
        assert [action.action_id for action in card.actions] == [ACTION_ROW_APPROVE, ACTION_ROW_REJECT]
        assert card.actions[0].value == "r1|A1||U2"
        args["start_and_open_pr_in"] = "a" * 39 + "/" + "b" * 100
        long_card = build_pause_message("A1", [_make_requirement(tool_name="accept_company_task", tool_args=args)])[0]
        assert len(long_card.body.text) <= 200
        args["start_and_open_pr_in"] = None
        ordinary = build_pause_message("A1", [_make_requirement(tool_name="accept_company_task", tool_args=args)])[0]
        assert ordinary.actions[0].text.text == "Approve"

    def test_button_action_ids(self):
        card = build_pause_message("A1", [_make_requirement()])[0]
        assert [el.action_id for el in card.actions] == [ACTION_ROW_APPROVE, ACTION_ROW_REJECT]

    def test_button_value_routing(self):
        # The row handlers split on "|" to recover (req_id, run_id, awaiting_ts, owner).
        card = build_pause_message("A1", [_make_requirement()])[0]
        assert card.actions[0].value == "r1|A1||"
        assert card.actions[1].value == "r1|A1||"

    def test_buttons_no_confirm_dialogs(self):
        # Direct action without confirmation popup for faster UX
        card = build_pause_message("A1", [_make_requirement()])[0]
        assert card.actions[0].confirm is None
        assert card.actions[1].confirm is None

    def test_long_tool_args_truncated_to_200_chars(self):
        # Slack Card block body has 200 char limit; exceeding causes invalid_blocks
        long_comment = "x" * 300
        card = build_pause_message(
            "A1", [_make_requirement(tool_name="comment_on_issue", tool_args={"body": long_comment})]
        )[0]
        assert len(card.body.text) <= 200
        assert card.body.text == "• body\n_Full values below._"


# -- User-input row --


class TestUserInputRow:
    def test_block_types(self):
        req = _make_requirement(
            requires_user_input=True,
            user_input_schema=[UserInputField(name="to_address", field_type=str)],
        )
        blocks = build_pause_message("A1", [req])
        # Input fields + global Submit. Header lives in the plan timeline.
        assert [b.type for b in blocks] == ["input", "actions"]

    def test_per_field_block_ids_are_unique(self):
        # Regression — Slack rejects messages with duplicate block_ids.
        req = _make_requirement(
            requires_user_input=True,
            user_input_schema=[
                UserInputField(name="to_address", field_type=str),
                UserInputField(name="subject", field_type=str),
                UserInputField(name="body", field_type=str),
            ],
        )
        input_blocks = [b for b in build_pause_message("A1", [req]) if b.type == "input"]
        ids = [b.block_id for b in input_blocks]
        assert len(set(ids)) == len(ids) == 3

    def test_bool_field_uses_static_select(self):
        req = _make_requirement(
            requires_user_input=True,
            user_input_schema=[UserInputField(name="force", field_type=bool)],
        )
        block = build_pause_message("A1", [req])[0]
        assert block.element.type == "static_select"
        assert [o.value for o in block.element.options] == ["true", "false"]

    def test_list_field_uses_multiline(self):
        req = _make_requirement(
            requires_user_input=True,
            user_input_schema=[UserInputField(name="tags", field_type=list)],
        )
        block = build_pause_message("A1", [req])[0]
        assert block.element.multiline is True


# -- User-feedback row --


class TestUserFeedbackRow:
    def test_multi_select_uses_checkboxes(self):
        req = _make_requirement(
            user_feedback_schema=[
                UserFeedbackQuestion(
                    question="Pick toppings",
                    options=[UserFeedbackOption(label="Mushroom"), UserFeedbackOption(label="Olives")],
                    multi_select=True,
                ),
            ],
        )
        block = build_pause_message("A1", [req])[0]
        assert block.element.type == "checkboxes"
        assert block.element.action_id == f"{ACTION_FEEDBACK_SELECT}:0"

    def test_single_select_uses_static_select(self):
        req = _make_requirement(
            user_feedback_schema=[
                UserFeedbackQuestion(
                    question="Pick one",
                    options=[UserFeedbackOption(label="A"), UserFeedbackOption(label="B")],
                ),
            ],
        )
        block = build_pause_message("A1", [req])[0]
        assert block.element.type == "static_select"

    def test_question_index_in_block_id(self):
        req = _make_requirement(
            user_feedback_schema=[
                UserFeedbackQuestion(question="q0", options=[UserFeedbackOption(label="A")]),
                UserFeedbackQuestion(question="q1", options=[UserFeedbackOption(label="B")]),
            ],
        )
        input_blocks = [b for b in build_pause_message("A1", [req]) if b.type == "input"]
        prefix = row_block_id("r1", "user_feedback")
        assert [b.block_id for b in input_blocks] == [f"{prefix}:q0", f"{prefix}:q1"]


# -- External-execution row --


class TestExternalExecutionRow:
    def test_block_types(self):
        req = _make_requirement(tool_name="run_shell", external_execution_required=True)
        blocks = build_pause_message("A1", [req])
        assert [b.type for b in blocks] == ["input", "actions"]

    def test_multiline_plain_text_input(self):
        req = _make_requirement(external_execution_required=True)
        block = build_pause_message("A1", [req])[0]
        assert block.element.type == "plain_text_input"
        assert block.element.multiline is True
        assert block.element.action_id == ACTION_EXTERNAL_RESULT


# -- Global Submit --


class TestGlobalSubmit:
    def test_confirmation_only_skips_submit(self):
        blocks = build_pause_message("A1", [_make_requirement(req_id="r1"), _make_requirement(req_id="r2")])
        # Tail is per-row Approve/Deny, not a global Submit.
        assert blocks[-1].block_id != pause_block_id("A1")

    def test_mixed_pause_adds_submit(self):
        confirm = _make_requirement(req_id="r1", tool_name="delete_file")
        input_req = _make_requirement(
            req_id="r2",
            requires_user_input=True,
            user_input_schema=[UserInputField(name="x", field_type=str)],
        )
        blocks = build_pause_message("A1", [confirm, input_req])
        assert blocks[-1].block_id == pause_block_id("A1")
        assert blocks[-1].elements[0].action_id == ACTION_SUBMIT


# -- parse_submit_payload --


class TestParseSubmitPayload:
    def test_user_input_reads_per_field_block_ids(self):
        req = _make_requirement(
            requires_user_input=True,
            user_input_schema=[
                UserInputField(name="to_address", field_type=str),
                UserInputField(name="subject", field_type=str),
            ],
        )
        prefix = row_block_id("r1", "user_input")
        payload = _submit_payload(
            state_values={
                f"{prefix}:to_address": {
                    f"{ACTION_INPUT_FIELD_PREFIX}to_address": {"type": "plain_text_input", "value": "you@example.com"},
                },
                f"{prefix}:subject": {
                    f"{ACTION_INPUT_FIELD_PREFIX}subject": {"type": "plain_text_input", "value": "Q1 results"},
                },
            }
        )
        decisions, errors = parse_submit_payload(payload, [req])
        assert errors == []
        assert decisions[0].input_values == {"to_address": "you@example.com", "subject": "Q1 results"}

    def test_user_input_bool_value_returned_from_slack(self):
        req = _make_requirement(
            requires_user_input=True,
            user_input_schema=[UserInputField(name="force", field_type=bool)],
        )
        prefix = row_block_id("r1", "user_input")
        payload = _submit_payload(
            state_values={
                f"{prefix}:force": {
                    f"{ACTION_INPUT_FIELD_PREFIX}force": {
                        "type": "static_select",
                        "selected_option": {"value": "true"},
                    },
                },
            }
        )
        decisions, errors = parse_submit_payload(payload, [req])
        assert errors == []
        assert decisions[0].input_values == {"force": "true"}

    def test_user_input_list_value_returned_from_slack(self):
        req = _make_requirement(
            requires_user_input=True,
            user_input_schema=[UserInputField(name="tags", field_type=list)],
        )
        prefix = row_block_id("r1", "user_input")
        payload = _submit_payload(
            state_values={
                f"{prefix}:tags": {
                    f"{ACTION_INPUT_FIELD_PREFIX}tags": {"type": "plain_text_input", "value": '["a","b"]'},
                },
            }
        )
        decisions, errors = parse_submit_payload(payload, [req])
        assert errors == []
        assert decisions[0].input_values == {"tags": '["a","b"]'}

    def test_user_input_plain_text_value_does_not_require_json_parsing(self):
        req = _make_requirement(
            requires_user_input=True,
            user_input_schema=[UserInputField(name="tags", field_type=list)],
        )
        prefix = row_block_id("r1", "user_input")
        payload = _submit_payload(
            state_values={
                f"{prefix}:tags": {
                    f"{ACTION_INPUT_FIELD_PREFIX}tags": {"type": "plain_text_input", "value": "not json"},
                },
            }
        )
        decisions, errors = parse_submit_payload(payload, [req])
        assert errors == []
        assert decisions[0].input_values == {"tags": "not json"}

    def test_confirmation_legacy_decided_block_id(self):
        # Backwards-compat — older messages use section + decided block_id.
        req = _make_requirement(tool_name="delete_file")
        payload = _submit_payload(
            message_blocks=[
                {"block_id": row_block_id("r1", "confirmation", decided="approve"), "type": "section"},
            ]
        )
        decisions, errors = parse_submit_payload(payload, [req])
        assert errors == []
        assert decisions[0].approved is True

    def test_confirmation_legacy_decided_block_id_reject(self):
        # Deny click path: _handle_action synthesizes this exact block_id
        # shape when deleting the Card, so parser must recognize reject here.
        req = _make_requirement(tool_name="delete_file")
        payload = _submit_payload(
            message_blocks=[
                {"block_id": row_block_id("r1", "confirmation", decided="reject"), "type": "section"},
            ]
        )
        decisions, errors = parse_submit_payload(payload, [req])
        assert errors == []
        assert decisions[0].approved is False

    def test_confirmation_without_click_requires_explicit_decision(self):
        # Submit without clicking Approve/Deny returns validation error
        req = _make_requirement(tool_name="delete_file")
        decisions, errors = parse_submit_payload(_submit_payload(), [req])
        assert decisions[0].approved is None
        assert len(errors) == 1
        assert errors[0].message == "Approval decision required"

    def test_external_execution_strips_whitespace(self):
        # Strip avoids accidental whitespace from pasted terminal output.
        req = _make_requirement(external_execution_required=True)
        prefix = row_block_id("r1", "external_execution")
        payload = _submit_payload(
            state_values={
                f"{prefix}:result": {
                    ACTION_EXTERNAL_RESULT: {"type": "plain_text_input", "value": "  ok\n"},
                },
            }
        )
        decisions, errors = parse_submit_payload(payload, [req])
        assert errors == []
        assert decisions[0].external_result == "ok"

    def test_external_execution_empty_value_records_error(self):
        req = _make_requirement(external_execution_required=True)
        prefix = row_block_id("r1", "external_execution")
        payload = _submit_payload(
            state_values={
                f"{prefix}:result": {
                    ACTION_EXTERNAL_RESULT: {"type": "plain_text_input", "value": "   "},
                },
            }
        )
        _, errors = parse_submit_payload(payload, [req])
        assert len(errors) == 1
        assert errors[0].requirement_id == "r1"


# -- _build_confirmation_toggle_card --


class TestBuildConfirmationToggleCard:
    def test_approve_selected_has_primary_style(self):
        from agno.os.interfaces.slack.builders import build_confirmation_toggle_card

        card = build_confirmation_toggle_card(
            req_id="r1",
            run_id="A1",
            awaiting_ts="123.456",
            tool_name="delete_file",
            body_text="• path: `/tmp/x`",
            selected="approve",
        )
        assert card.block_id == "rowact:r1:confirmation:selected:approve"
        approve_btn = card.actions[0]
        assert approve_btn.text.text == "Approved"
        assert approve_btn.style == "primary"

    def test_deny_selected_has_danger_style(self):
        from agno.os.interfaces.slack.builders import build_confirmation_toggle_card

        card = build_confirmation_toggle_card(
            req_id="r1",
            run_id="A1",
            awaiting_ts=None,
            tool_name="delete_file",
            body_text="• path: `/tmp/x`",
            selected="deny",
        )
        assert card.block_id == "rowact:r1:confirmation:selected:deny"
        deny_btn = card.actions[1]
        assert deny_btn.text.text == "Denied"
        assert deny_btn.style == "danger"

    def test_preserves_tool_name_and_body(self):
        from agno.os.interfaces.slack.builders import build_confirmation_toggle_card

        card = build_confirmation_toggle_card(
            req_id="r1",
            run_id="A1",
            awaiting_ts=None,
            tool_name="cancel_subscription",
            body_text="• customer_id: `C-42`",
            selected="approve",
        )
        assert card.title.text == "*cancel_subscription*"
        assert card.body.text == "• customer_id: `C-42`"

    def test_long_body_truncated_to_200_chars(self):
        from agno.os.interfaces.slack.builders import build_confirmation_toggle_card

        long_body = "• body: `" + "x" * 300 + "`"
        card = build_confirmation_toggle_card(
            req_id="r1",
            run_id="A1",
            awaiting_ts=None,
            tool_name="comment_on_issue",
            body_text=long_body,
            selected="approve",
        )
        assert len(card.body.text) <= 200
        assert card.body.text.endswith("…")


# -- response_blocks --


class TestResponseBlocks:
    def test_strips_actions_from_cards(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [{"type": "card", "block_id": "rowact:r1:confirmation", "actions": [{"type": "button"}]}]
        result = response_blocks(original, {}, [])
        assert "actions" not in result[0]

    def test_converts_selected_approve_to_approved_title(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [
            {
                "type": "card",
                "block_id": "rowact:r1:confirmation:selected:approve",
                "title": {"type": "mrkdwn", "text": "*delete_file*"},
                "actions": [],
            }
        ]
        result = response_blocks(original, {}, [])
        assert result[0]["title"]["text"] == "*Approved:* delete_file"

    def test_converts_selected_deny_to_denied_title(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [
            {
                "type": "card",
                "block_id": "rowact:r1:confirmation:selected:deny",
                "title": {"type": "mrkdwn", "text": "*delete_file*"},
                "actions": [],
            }
        ]
        result = response_blocks(original, {}, [])
        assert result[0]["title"]["text"] == "*Denied:* delete_file"

    def test_skips_actions_blocks(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [
            {"type": "card", "block_id": "x", "actions": []},
            {"type": "actions", "block_id": "pause:A1"},
        ]
        result = response_blocks(original, {}, [])
        assert len(result) == 1
        assert result[0]["type"] == "card"

    def test_skips_reject_reason_inputs(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [
            {"type": "input", "block_id": "reject_reason:r1"},
            {"type": "card", "block_id": "x", "actions": []},
        ]
        result = response_blocks(original, {}, [])
        assert len(result) == 1
        assert result[0]["type"] == "card"

    def test_builds_submitted_card_from_input_values(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [
            {
                "type": "input",
                "block_id": "row:r1:user_input:field1",
                "label": {"type": "plain_text", "text": "Email"},
                "element": {"type": "plain_text_input", "action_id": "input_field:field1"},
            }
        ]
        state_values = {
            "row:r1:user_input:field1": {
                "input_field:field1": {"type": "plain_text_input", "value": "test@example.com"}
            }
        }
        result = response_blocks(original, state_values, [])
        submitted_card = result[-1]
        assert submitted_card["type"] == "card"
        assert submitted_card["title"]["text"] == "*Submitted*"
        assert "Email" in submitted_card["body"]["text"]
        assert "test@example.com" in submitted_card["body"]["text"]

    def test_truncates_body_over_200_chars(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [
            {
                "type": "input",
                "block_id": "row:r1:user_input:field1",
                "label": {"type": "plain_text", "text": "Data"},
                "element": {"type": "plain_text_input", "action_id": "input_field:field1"},
            }
        ]
        state_values = {
            "row:r1:user_input:field1": {"input_field:field1": {"type": "plain_text_input", "value": "x" * 300}}
        }
        result = response_blocks(original, state_values, [])
        submitted_card = result[-1]
        assert len(submitted_card["body"]["text"]) <= 200
        assert submitted_card["body"]["text"].endswith("…`")
        assert submitted_card["body"]["text"].count("`") % 2 == 0

        long_labels = [
            {
                "type": "input",
                "block_id": f"row:r1:user_input:field{i}",
                "label": {"type": "plain_text", "text": "L" * 110},
                "element": {"type": "plain_text_input", "action_id": f"input_field:field{i}"},
            }
            for i in (1, 2)
        ]
        label_values = {
            f"row:r1:user_input:field{i}": {f"input_field:field{i}": {"type": "plain_text_input", "value": v}}
            for i, v in ((1, "Yes"), (2, "No"))
        }
        label_body = response_blocks(long_labels, label_values, [])[-1]["body"]["text"]
        assert len(label_body) <= 200
        assert label_body.count("`") % 2 == 0
        assert label_body.endswith("…")

        many_fields = [
            {
                "type": "input",
                "block_id": f"row:r1:user_input:field{i}",
                "label": {"type": "plain_text", "text": f"Field {i}"},
                "element": {"type": "plain_text_input", "action_id": f"input_field:field{i}"},
            }
            for i in range(20)
        ]
        many_values = {
            f"row:r1:user_input:field{i}": {f"input_field:field{i}": {"type": "plain_text_input", "value": f"v{i}"}}
            for i in range(20)
        }
        many_body = response_blocks(many_fields, many_values, [])[-1]["body"]["text"]
        assert many_body.startswith("• Field 0: `v0`\n• Field 1: `v1`")
        assert many_body.endswith("\n…")
        assert len(many_body) <= 200
        assert many_body.count("`") % 2 == 0


# -- render_arg_value inerting --


class TestRenderArgValueInerting:
    def test_backtick_replaced_with_lookalike(self):
        from agno.os.interfaces.slack.builders import render_arg_value

        result = render_arg_value("x ` breakout `code`")
        assert "`" not in result
        assert "ˋ" in result

    def test_angle_brackets_replaced_with_lookalikes(self):
        from agno.os.interfaces.slack.builders import render_arg_value

        result = render_arg_value("<!channel> and <@U123>")
        assert "<" not in result
        assert ">" not in result
        assert "‹" in result
        assert "›" in result

    def test_newlines_neutralized(self):
        from agno.os.interfaces.slack.builders import render_arg_value

        result = render_arg_value("line1\nline2\rline3")
        assert "\n" not in result
        assert "\r" not in result
        assert "\\n" in result
        assert "\\r" in result

    def test_json_encoded_values_also_inerted(self):
        from agno.os.interfaces.slack.builders import render_arg_value

        result = render_arg_value({"cmd": "`rm -rf /`", "note": "<!here>\nping"})
        assert "`" not in result
        assert "<" not in result
        assert ">" not in result
        assert "\n" not in result

    def test_plain_string_passes_through(self):
        from agno.os.interfaces.slack.builders import render_arg_value

        assert render_arg_value("/tmp/demo.txt") == "/tmp/demo.txt"

    def test_card_body_inerts_untrusted_args(self):
        card = build_pause_message("A1", [_make_requirement(tool_args={"path": "a`b\nc<d>"})])[0]
        body = card.body.text
        # Only the two wrapping code-span backticks survive
        assert body.count("`") == 2
        assert "ˋ" in body
        assert "<" not in body
        assert ">" not in body
        assert "\n" not in body

    def test_card_body_inerts_untrusted_arg_keys(self):
        # Keys sit outside the code span, where <...> is an active Slack control sequence
        card = build_pause_message("A1", [_make_requirement(tool_args={"<!channel>": "v"})])[0]
        body = card.body.text
        assert "<" not in body
        assert ">" not in body
        assert "‹" in body
        assert "›" in body

    def test_card_body_key_backticks_and_newlines_neutralized(self):
        card = build_pause_message("A1", [_make_requirement(tool_args={"a`b\nc\rd": "v"})])[0]
        body = card.body.text
        # Only the two wrapping code-span backticks survive
        assert body.count("`") == 2
        assert "ˋ" in body
        assert "\n" not in body
        assert "\r" not in body

    def test_response_blocks_inerts_submitted_labels(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [
            {
                "type": "input",
                "block_id": "row:r1:user_input:field1",
                "label": {"type": "plain_text", "text": "<!here> `label`\nx"},
                "element": {"type": "plain_text_input", "action_id": "input_field:field1"},
            }
        ]
        state_values = {"row:r1:user_input:field1": {"input_field:field1": {"type": "plain_text_input", "value": "ok"}}}
        result = response_blocks(original, state_values, [])
        body = result[-1]["body"]["text"]
        assert "<" not in body
        assert ">" not in body
        # Only the two wrapping code-span backticks survive
        assert body.count("`") == 2
        assert "\n" not in body

    def test_response_blocks_inerts_submitted_values(self):
        from agno.os.interfaces.slack.builders import response_blocks

        original = [
            {
                "type": "input",
                "block_id": "row:r1:user_input:field1",
                "label": {"type": "plain_text", "text": "Command"},
                "element": {"type": "plain_text_input", "action_id": "input_field:field1"},
            }
        ]
        state_values = {
            "row:r1:user_input:field1": {"input_field:field1": {"type": "plain_text_input", "value": "a`b\n<!channel>"}}
        }
        result = response_blocks(original, state_values, [])
        body = result[-1]["body"]["text"]
        # Only the two wrapping code-span backticks survive
        assert body.count("`") == 2
        assert "ˋ" in body
        assert "<" not in body
        assert ">" not in body
        assert "\n" not in body


# -- Slack size limits and card owner --


def _to_dicts(blocks):
    from agno.os.interfaces.slack.types import block_to_dict

    return [block_to_dict(b) for b in blocks]


class TestSlackLimits:
    def test_long_option_text_truncated_value_kept(self):
        long_label = "L" * 100
        req = _make_requirement(
            user_feedback_schema=[
                UserFeedbackQuestion(
                    question="Pick", options=[UserFeedbackOption(label=long_label, description="D" * 200)]
                )
            ],
        )
        blocks = _to_dicts(build_pause_message("run-1", [req]))
        option = next(b for b in blocks if b.get("type") == "input")["element"]["options"][0]
        assert len(option["text"]["text"]) <= 75
        assert option["value"] == long_label
        assert len(option["description"]["text"]) <= 75

    def test_full_args_section_when_card_body_is_cut(self):
        long_value = "x" * 500
        req = _make_requirement(requires_confirmation=True, tool_args={"query": long_value, "limit": 5})
        blocks = _to_dicts(build_pause_message("run-1", [req]))
        card = next(b for b in blocks if b.get("type") == "card")
        assert card["body"]["text"] == "• query\n• limit\n_Full values below._"
        section = next(b for b in blocks if b.get("block_id") == "args:r1")
        assert long_value in section["text"]["text"]
        assert "• limit: `5`" in section["text"]["text"]

        huge_req = _make_requirement(requires_confirmation=True, tool_args={"query": "y" * 4000})
        huge_section = next(
            b for b in _to_dicts(build_pause_message("run-1", [huge_req])) if b.get("block_id") == "args:r1"
        )
        assert len(huge_section["text"]["text"]) <= 3000
        assert huge_section["text"]["text"].count("`") % 2 == 0

        command = "c" * 1500
        fit_req = _make_requirement(
            requires_confirmation=True, tool_args={"command": command, "cwd": "/repo", "timeout": "30"}
        )
        fit_section = next(
            b for b in _to_dicts(build_pause_message("run-1", [fit_req])) if b.get("block_id") == "args:r1"
        )
        assert f"• command: `{command}`" in fit_section["text"]["text"]

        short_req = _make_requirement(requires_confirmation=True, tool_args={"query": "hi"})
        short_card = next(b for b in _to_dicts(build_pause_message("run-1", [short_req])) if b.get("type") == "card")
        assert short_card["body"]["text"] == "• query: `hi`"

    def test_no_args_section_for_short_args(self):
        req = _make_requirement(requires_confirmation=True)
        blocks = _to_dicts(build_pause_message("run-1", [req]))
        assert not any(str(b.get("block_id", "")).startswith("args:") for b in blocks)

    def test_buttons_carry_owner_and_no_thread_ts_fallback(self):
        from agno.os.interfaces.slack.ids import decode_row_button_value

        req = _make_requirement(requires_confirmation=True)
        blocks = _to_dicts(build_pause_message("run-1", [req], None, owner="U_OWNER"))
        card = next(b for b in blocks if b.get("type") == "card")
        req_id, run_id, awaiting_ts, owner = decode_row_button_value(card["actions"][0]["value"])
        assert (req_id, run_id, owner) == ("r1", "run-1", "U_OWNER")
        # No awaiting indicator stays None, so "Check again" can never delete the thread root
        assert awaiting_ts is None


def test_a_link_pause_gets_a_label_pointing_to_the_api_and_no_card():
    from agno.os.interfaces.slack.pause import pause_labels

    link = _make_requirement(
        tool_name="connect_calendar",
        requires_url_action=True,
        url_requests=[{"url": "https://example.com/connect", "message": "Sign in"}],
    )
    assert link.pause_type == "url_action"
    [label] = pause_labels([link])
    assert "connect_calendar" in label and "AgentOS API" in label
    # No form row and no Submit button: Slack cannot resolve it
    assert build_pause_message("A1", [link]) == []
    # And the reply parser ignores it
    decisions, errors = parse_submit_payload(_submit_payload(), [link])
    assert decisions == [] and errors == []
