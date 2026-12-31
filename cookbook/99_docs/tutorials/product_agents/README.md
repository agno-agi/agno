# Product agents

Run from the repository root in an activated environment. Set `OPENAI_API_KEY` for these examples. Requests can incur charges. Use fictional details and a private machine.

```bash
uv pip install -U "agno[os]" openai
```

## Serve a workshop assistant

Set the same disposable `OS_SECURITY_KEY` in two terminals. This shared key controls access to the local demo. Anyone who has it can supply user and session IDs. Keep the key out of browser code. A service for multiple customers needs verified identities and user isolation.

[customer_agent.py](customer_agent.py) · Start a workshop assistant at `http://127.0.0.1:7777`. Its conversation history and memory last for this process. The server requires a shared demo key. Stop it with Ctrl+C.

```bash
python cookbook/99_docs/tutorials/product_agents/customer_agent.py
```

In your second terminal, try a request. Change `stream=false` to `stream=true` for events. Reuse the thread ID and ask which topic you chose.

```bash
curl -N http://127.0.0.1:7777/agents/customer-agent/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=Plan a printmaking workshop.' \
  -F 'user_id=demo' -F 'session_id=thread-42' -F 'stream=false'
```

## Compare customers

[remember_preferences.py](remember_preferences.py) · Maya shares a workshop preference in one thread and asks about it in another. Leo then asks the same question. Compare each reply with the memories actually stored for that customer. The model decides what to remember.

```bash
python cookbook/99_docs/tutorials/product_agents/remember_preferences.py
```

## Read a local FAQ

[Custom context provider](../../../12_context/00_quickstart/faq.py) · The agent asks a local FAQ about a return window. Compare the reply with the `return` entry in the source. Try replacing the question with one about shipping.

```bash
python cookbook/12_context/00_quickstart/faq.py --agent
```
