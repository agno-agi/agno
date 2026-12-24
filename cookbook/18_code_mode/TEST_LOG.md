# Code Mode verification

## 2026-12-24

**Status:** PASS for offline checks and the fixed-cell example.

**Description:** Used Python 3.12.8, the local Agno source and temporary
dependencies from the offline package cache. IPython used ipykernel 7.4.0,
jupyter_client 8.10.0 and dill 0.4.1. The test process started with a clean
environment, temporary home and working directory, and no API key.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/18_code_mode --recursive
ruff format --check cookbook/18_code_mode
ruff check cookbook/18_code_mode
```

**Result:** All six scripts passed the static checks. Importing each script
created no files in the working directory. The five agent examples used
stand-ins for model calls to check construction and request options. No
model-generated Python or shell commands were executed. The deterministic
developer example ran twice using a real IPython kernel.

See the [basics](01_basics/TEST_LOG.md), [tools](02_tools_in_code/TEST_LOG.md)
and [persistence](03_persistence/TEST_LOG.md) logs for scope and historical runs.
