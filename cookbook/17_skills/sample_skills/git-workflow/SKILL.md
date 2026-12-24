---
name: git-workflow
description: Draft or check a conventional commit subject and suggest a branch name or pull request summary.
license: Apache-2.0
metadata:
  version: "1.0.0"
  author: agno-team
---
# Draft a commit message

Read `get_skill_reference("git-workflow", "commit-types.md")` to choose a type.
Write a short imperative description of what changed. Add a scope if it helps
the reader identify the affected feature.

Run the helper with the type, description and optional scope for the actual change.

```python
get_skill_script(
    skill_name="git-workflow",
    script_path="commit_message.py",
    execute=True,
    args=["generate", "fix", "count all units in a cart", "cart"],
)
```

To check an existing message, pass `args=["validate", message]`. To list types,
pass `args=["types"]`. Read the JSON in `stdout` on success. Report errors if the
tool fails or the JSON contains an error. Only call a message valid when the
validator returns `valid: true`.

If asked for a branch name, suggest a short name such as `fix/cart-quantity`.
For a pull request, explain the bug, the fix and which tests actually ran.
Return drafts only. Leave the repository unchanged.
