# Give an agent a workflow tool

From the Agno repository root, activate the demo environment and set `OPENAI_API_KEY`. OpenAI requests can incur charges.

The agent can call `run_workflow` with a topic and an audience. Inspect the printed tool arguments and the resulting outline. Try `--async` for the asynchronous call.

```bash
python cookbook/04_workflows/06_advanced_concepts/tools/workflow_tools.py
```
