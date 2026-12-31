# Create documents with Claude Skills

Use the Anthropic API with access to Skills, hosted code execution and file downloads. Set `ANTHROPIC_API_KEY` and use sample data. The prompts, execution results and generated files are processed by Anthropic and can be retained there. Model and execution requests can incur charges.

## Create a presentation

From the repository root with your environment active, run the following commands.

```bash
uv pip install agno anthropic
python cookbook/90_models/anthropic/skills/agent_with_powerpoint.py
```

Ask Claude for three slides on renewable energy. Watch for the path printed after the response, then inspect the downloaded deck. Change the topic and compare the next result.

## Try another format

| Example | What to inspect |
| --- | --- |
| [agent_with_excel.py](agent_with_excel.py) | Verify the sales total, chart and quota calculations. |
| [agent_with_documents.py](agent_with_documents.py) | Compare the twelve-week project timeline with the budget. |
| [multi_skill_agent.py](multi_skill_agent.py) | Check that the total in the Word summary agrees with the spreadsheet formula. |

Run one at a time with `python cookbook/90_models/anthropic/skills/<filename>`.

## How the files arrive

Pass the skill IDs through `Claude(skills=...)`. Agno configures the hosted execution tool and the required beta values. Keep requests short. The scripts do not resume a paused generation.

The shared [_files.py](_files.py) helper checks both `file_ids` and nested server tool results. It downloads generated PowerPoint, Excel, Word and PDF documents from the Files API. Each invocation with a successful download creates its own `claude-skills-*` directory under the working directory. Files receive local numbered names, leaving earlier outputs intact. The scripts do not open documents or delete remote files. Review generated content before sharing.
