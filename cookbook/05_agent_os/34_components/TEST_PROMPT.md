# Verify the components examples

Use the cookbook [style guide](../../STYLE_GUIDE.md) and the [run instructions](README.md).

1. Check imports in a fresh directory with a temporary JWT verification key. No model call, component save, Docker operation or server startup should occur.
2. Run each save and load pair twice in the same disposable directory. Confirm the IDs, versions and linked members or steps. A load with no prior save should tell the reader which file to run.
3. Run the registry and workflow examples without live flags. Check the restored tool output, executor, routing, stopping rule and human review fields.
4. Exercise the registry servers individually. With two synthetic JWT users, verify draft and published visibility and owner-only updates. Use local test data only.
5. Record observed results and any skipped work in the nearest test log. Keep live provider requests, PostgreSQL and sandbox work separate.

From the repository root with the development environment active, check the scripts.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/05_agent_os/34_components --recursive
ruff check cookbook/05_agent_os/34_components
ruff format --check cookbook/05_agent_os/34_components
```
