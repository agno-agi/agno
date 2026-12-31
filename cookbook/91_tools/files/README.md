# Files

Read, search and create local files. Run the examples from the repository root.

## Write and read files

Install `agno`, `openai` and `reportlab` and set `OPENAI_API_KEY`. Model calls can incur charges. The notes example uses a new temporary directory. The PDF stays in memory unless you add `--save`, which keeps a copy in a new `workshop-*` directory under the working directory.

```bash
python cookbook/91_tools/files/local_file_system_tools.py
python cookbook/91_tools/files/file_generation_tools.py
```

Look for the saved text and PDF size. Try `--write-only` on the [notes example](local_file_system_tools.py). Python still prints the file while the agent can only write. Run the [agenda example](file_generation_tools.py) with `--save` to see its local path.

## Try a local tool

Use an activated environment from the repository root. Install `agno openai`, set `OPENAI_API_KEY` and choose one example. The tools use sample data locally. The agent sends prompts and tool results to OpenAI and can incur charges.

```bash
python cookbook/91_tools/files/file_tools.py
```

- [Files](file_tools.py) gives the agent four read and search tools over a temporary sample project. Compare the default listing with `--show packages` and `--show all`. Exclusions filter listings and searches. A direct read can still open an excluded file by name. Keep secrets outside the project.
