# Team human-in-the-loop cookbook

Use the setup, commands and example inputs in [README.md](README.md). Record the script, result and limits in [TEST_LOG.md](TEST_LOG.md). Use synthetic data and a disposable working directory. Live runs require an OpenAI key and can incur charges.

## What to verify

- In `confirmation_required.py`, check the city before approving. Compare the sample forecast with a second run declined by pressing Enter.
- In `confirmation_required_async.py`, `confirmation_required_stream.py` and `confirmation_required_async_stream.py`, inspect the member’s proposed release. In `team_tool_confirmation.py` and `team_tool_confirmation_stream.py`, the tool belongs to the leader.
- Only a trimmed `y` or `Y` approves a proposal. Test rejection as well as approval. Check the actual tool call and returned value because a model can describe an action it did not perform.
- Both `confirmation_rejected` examples decline account removal without a prompt. Check that the member receives the refusal and the tool body never runs.
- In `confirmation_required_with_dependencies.py`, verify the same owner reaches the resumed tool. Only an approval changes the local watchlist.
- In `user_input_required.py`, supply a fictional destination and budget. In the streamed version only the fictional passenger name comes from the user. In `multi_round_user_input.py`, check both pauses. Blank answers stop the script.
- In `external_tool_execution.py`, type a simulated delivery outcome. In `external_tool_execution_stream.py`, check the caller returns only the fixed sample listing for `reports` and refuses other requests. Neither example executes the decorated tool body. Keep the lookup independent of the host filesystem and shell.

## State and failure paths

A request can finish without a tool call. Check the team pause separately from member pause events and verify a second pause never inherits the first approval. Inspect member failures as well as team failures.

The six streaming scripts and the weather, trip brief and delivery scripts use SQLite under `tmp/team_decisions.db`. Verify a stream resumes its own run in the same session. The dinner example uses a temporary SQLite file. Other runs stay in process. No database service is needed.

Framework references include `libs/agno/agno/run/requirement.py`, `libs/agno/agno/team/_run.py` and `libs/agno/tests/unit/team/test_paused_member_persistence.py`.
