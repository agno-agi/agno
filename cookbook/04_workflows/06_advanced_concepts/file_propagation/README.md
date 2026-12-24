# Pass a PDF between workflow steps

Run [file_generation_workflow.py](file_generation_workflow.py) from the repository root. Install `reportlab` and `openai` in the demo environment. Set `OPENAI_API_KEY`. The analyst makes a model request that can incur charges.

```bash
.venvs/demo/bin/python cookbook/04_workflows/06_advanced_concepts/file_propagation/file_generation_workflow.py
```

The first step builds `sales.pdf` in memory. The workflow passes it to the analyst through `StepOutput.files`. Look for the filename, size and a gap of 160 units between East and West. Change the West figure to 300 and see which region comes last. The PDF goes to OpenAI and the script saves no local copy.
