# Writing an Agno cookbook

Give the reader one useful thing to try. They should be able to run the file, see what happened and change one thing to explore the feature.

## Name chapters, sections and files

Use lowercase snake_case. Numbers show the order of chapters and learning sections on GitHub. The section README gives the order for running individual scripts.

- **Chapters** use two digits and a name, such as `02_agents/`. Keep `scripts/` for cookbook tooling.
- **Learning sections** start with `00_quickstart/`, then `01_basics/`, `02_input_output/` and so on. Use each number once among siblings. Use `01_basics/` instead of `_01_basics/`. Give each chapter with sections a home for every example inside a section.
- **Catalogs** use descriptive, alphabetical folders for independent applications, providers, tools, integrations, frameworks and guide topics. For example, use `90_models/openai/responses/` and `99_docs/get_started/`. A sequence within a catalog can still use numbered learning sections.
- **Python scripts** use descriptive, unnumbered names such as `agent_with_tools.py` so they can be imported normally. Reserve a leading underscore for internal helpers like `_db.py`.

Aim for at most three directory levels below `cookbook/`. Put shared inputs in `data/` or `assets/`. Create a section when it has a working example. Keep historical material outside the learning sequence. Include a README and a test log in each chapter and example section.

Keep one canonical Python source for each documentation example. Link to an existing topic example when it covers the lesson. Use `99_docs/` for guide-specific code. When a path changes, update imports, commands, tests and the [documentation index](99_docs/README.md#update-the-index) together.

## Start with a working example

| Example | What to look for |
| --- | --- |
| [Agent](02_agents/01_quickstart/agent_with_instructions.py) | How instructions shape the action items extracted from meeting notes |
| [Team](03_teams/01_quickstart/01_basic_coordination.py) | How a planner and a writer collaborate on a workshop invitation |
| [Workflow](04_workflows/01_basic_workflows/01_sequence_of_steps/sequence_of_steps.py) | How the first step selects changes and the second writes release notes |
| [AgentOS](05_agent_os/basic.py) | How to serve a documentation agent and find it in `/config` |
| [Learning](15_learning/00_quickstart/01_always_learn.py) | What the agent saves and recalls across two sessions |

## Write the script

Open with a short docstring explaining what the reader will do. Keep the input, configuration and result easy to find. Most basic examples fit in 30–60 lines. Use sections when they make a longer file easier to follow.

```python
"""Turn a bug report into steps someone can follow."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
List the steps to reproduce the bug in order.
End with what the reporter expected and what actually happened.
""",
)

if __name__ == "__main__":
    agent.print_response(
        "I chose Dark under Settings and clicked Save. "
        "When I reopened the app, it was back in Light mode.",
        stream=True,
    )
```

- Use `model="openai:gpt-6.1-terra"` by default. When teaching another provider, use that provider's model. Use a model class when the example needs provider-specific options.
- Write instructions as a string. For several lines, use a triple-quoted string and write directly to the agent. Leave out instructions when the example works without them.
- Prefer a synchronous call with `stream=True` for interactive text. Show async calls or events when they are the lesson. Use `output_schema` for structured results. Omit `markdown=True` unless the example needs explicit Markdown formatting.
- Reuse agents across calls. Start with one agent and add other components only when the example needs them. Use SQLite for local storage and PostgreSQL for production patterns.
- Keep imports safe. Put model calls, data loading, server startup and cleanup behind the main guard. Only clean up data created by the example. Make reruns predictable and explain what persists.
- Use comments for decisions the reader might miss. Skip decorative banners in short files. Keep emoji out of Python examples.

## Choose what the reader runs

**Scripts** should run from the repository root and print a useful result or create an artifact the reader can inspect.

**Servers** should expose an importable app and start when run directly. Include a URL, request or prompt to try after startup. Explain how to stop the server.

**Client examples** should teach the client or protocol. Name the server, port and startup order. Keep mocks, permission matrices, test clients and checks of framework internals in the relevant test suite.

## Document and verify

In the folder README, include the prerequisites, a copyable command, what to look for and one variation. Call out paid services, external writes and persistent data before the command. Link related examples for other execution modes.

Run the command from a clean starting state. Repeat stateful examples and exercise a request for servers. Record the command, date, status and observed result in the folder's `TEST_LOG.md`. Distinguish a live run from an offline check and say what remains unverified.

Check the folder from the repository root with the development environment active.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/02_agents/01_quickstart
```

The checker looks for a docstring, a nonempty main guard and common calls that would run on import. Underscore-prefixed support files may omit the guard. Review indirect effects and the actual output when testing.
