---
name: code-review
description: Review a Python snippet for incorrect behavior, naming issues and missing tests.
license: Apache-2.0
metadata:
  version: "1.0.0"
  author: agno-team
---
# Review Python code

Trace the example input through the function. State the expected and actual
results, point to the line that explains the difference and suggest a small fix.

Read the team conventions with `get_skill_reference("code-review", "style-guide.md")`.
Run the checker with the original Python source as one argument. Leave out
Markdown code fences.

```python
get_skill_script(
    skill_name="code-review",
    script_path="check_style.py",
    execute=True,
    args=[code],
)
```

If the script succeeds, read the JSON in `stdout`. Separate its style findings
from the behavior you traced. If it fails, report the error and skip claims
about the checker. Never execute the submitted code.

Finish with a test case that would catch the bug.
