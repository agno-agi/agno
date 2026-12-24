# Test Log

## 24 December 2026

Used the demo environment, real ReportLab, a PDF reader and the OpenAI SDK with a simulated HTTP response. The development environment imported the example without ReportLab. No model requests left the machine.

### file_generation_workflow.py

**Status:** PASS (offline)

**Description:** Pass a PDF between workflow steps. Run `.venvs/demo/bin/python cookbook/04_workflows/06_advanced_concepts/file_propagation/file_generation_workflow.py` from the repository root.

**Result:** The PDF contained all four regional totals. Its bytes matched both the analyst’s request and the workflow result. Two runs each sent one simulated request. Missing ReportLab stopped generation with installation guidance.

---
