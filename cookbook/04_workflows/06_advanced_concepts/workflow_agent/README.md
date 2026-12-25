# Ask a workflow a follow-up question

From the Agno repository root, activate the demo environment and set `OPENAI_API_KEY`. OpenAI requests can incur charges.

Look for `Formatting a new story.` when the agent runs the steps. The follow-up can use the story stored in the same session. The model decides whether to run the steps again. Add `--stream`, `--async` or both. The script checks the agent status even if the workflow completes. A streamed response with no answer stops the conversation.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_agent/basic_workflow_agent.py
```

For a workflow with a conditional step, see [workflow_agent_with_condition.py](workflow_agent_with_condition.py).

## [Use a workflow agent with a conditional editor](./workflow_agent_with_condition.py)

Watch for the punctuation check on a new story. A doubled exclamation mark triggers editing. The follow-up can use the same session’s history. The model decides whether to run the steps again and may choose different punctuation.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_agent/workflow_agent_with_condition.py
```
