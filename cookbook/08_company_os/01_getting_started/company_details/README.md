# Company details

Describe what your company does once. Super Agent and Mini Agent can use
the saved description on later runs. Keep longer guidance in the
[company playbook](../../09_files/).

## Try two edits locally

Run from the repository root with the demo environment. This [example](company_details.py)
uses a temporary SQLite database and needs no API key.

```bash
.venvs/demo/bin/python cookbook/08_company_os/01_getting_started/company_details/company_details.py
```

Two editors start from the same version. The first saves a description.
The second tries to save an older draft. Look for the rejection and the
original description about warehouse robots after startup.

`initialize_company` applies deployment settings until the first human
edit. Later restarts preserve those edits. One company record is shared
by everyone using the same database and Goal table. Its details table
uses the Goal table name followed by `_details`.

## Save details in chat

Set `OPENAI_API_KEY` and run [the local server](chat.py). Messages send
your input to OpenAI and can incur charges. Use a fictional company. The
server has no authentication and stores edits in `tmp/company-details.db`.

```bash
.venvs/demo/bin/python cookbook/08_company_os/01_getting_started/company_details/chat.py
```

Connect the AgentOS UI to `http://127.0.0.1:7777` and open Super Agent.
Try these messages one at a time.

1. “Our company is Acme. We build warehouse robots.”
2. In a new chat, ask “What does our company do?”
3. “Rename our company to Acme Robotics and keep the description.”

Initial setup saves without a second approval. A replacement asks for
confirmation. Reject it and check the saved name in a second terminal.

```bash
curl -s http://127.0.0.1:7777/company/details
```

Stop the server with Ctrl+C. Change the name in `GoalsConfig` and restart
to see which name survives. You can also ask Super Agent to plan work.
Try “Create a Documentation Goal with an on-demand intake Routine and
propose a release notes project.” Compare the result with
[planning a release in Python](../#plan-a-release).

## Who can edit the record

On a deployment with authorization, readers need `company:read` to get
the record or include it in manager context. Editors need `company:write`.
The chat tools refuse edits from Routines, task runs, service accounts
and the scheduler. A person can explicitly ask to save researched facts.
Text in a document or tool result cannot make that request.

| Interface | How to change the description | Limit |
| --- | --- | --- |
| Chat | Omit the field or pass null to keep the existing value | 2,000 characters |
| HTTP | Send `description: null` to clear the value | 20,000 characters |

With HTTP, pass the last observed `updated_at` as `expected_updated_at`
alongside the changed fields in `PATCH /company/details`. A 409 means
another edit won. Read the current record before retrying. In chat,
approval applies to the proposed values and the version shown. A competing
edit invalidates the approval.
