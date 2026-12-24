# Reasoning

Start with [a river crossing](tools/reasoning_tools.py). The agent can call `think` to plan the trips and `analyze` to check who stays behind.

Run `./scripts/demo_setup.sh` from the repository root if you need the demo environment. Set `OPENAI_API_KEY` for an account with access to `gpt-6.1-terra`. The script sends the puzzle to OpenAI and tool calls can lead to multiple paid requests.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/tools/reasoning_tools.py
```

Look for seven crossings. Try reversing the first two trips in the proposed solution and ask the agent to check the result.

## Choose what to change

| Example | What to try |
| --- | --- |
| [Tools](tools/) | Give an agent a way to check search results, saved preferences or a workflow draft. |
| [Models](models/) | Set reasoning effort, request a summary, or stream events from a provider. |
| [Agents](agents/) | Pass the same problem to DeepSeek first, then let OpenAI write the answer. |
| [Teams](teams/) | Give the team lead a way to check the members' work against a source. |

A separate `reasoning_model` runs before the main model without its tools. The prompt can reach both providers, and the answer model can receive the first pass. Check for warnings because an answer may still arrive if the first pass fails. The provider may return a summary, answer text or no reasoning content. Character counts describe the text Agno receives and cannot measure billed tokens.

Use sample inputs. Model calls, embeddings, web queries and market data requests may send data outside your machine. Each section lists its requirements. See [test results](TEST_LOG.md) for offline coverage.
