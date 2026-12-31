# Structured workflow inputs and outputs

`input_schema.py` runs locally with Agno and Pydantic. Other examples call OpenAI and may incur charges. The image example also sends a public image URL to OpenAI and queries external news services using DDGS.

Run from the repository root in an active environment. Install the dependencies below and set `OPENAI_API_KEY` before running a model example.

```bash
uv pip install -U agno pydantic openai ddgs
```

## Validate a request before running a step

The valid dictionary becomes a `ResearchTopic` and uses the default of three sources. The next request asks for zero and prints a validation error. Try changing zero to eight.

```bash
python cookbook/04_workflows/06_advanced_concepts/structured_io/input_schema.py
```

## Find news about a photographed landmark

The script sends a public image URL to OpenAI and uses DDGS for a news search. Check the story link against the landmark. Only substitute images you can share.

```bash
python cookbook/04_workflows/06_advanced_concepts/structured_io/image_input.py
```

## Pass a Pydantic model into a workflow

Construct a `ResearchTopic` before calling the workflow. The first step reads its fields directly. Change `target_audience` and compare the brief passed to the planner.

```bash
python cookbook/04_workflows/06_advanced_concepts/structured_io/pydantic_input.py
```

## Define a schema for each agent step

Follow a reader question through findings, strategy and a tutorial plan. Each agent validates its own output. Try replacing the comments with questions about a different skill.

```bash
python cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_agent.py
```

## Read and return typed data in Python steps

The analysis function reads a `ResearchFindings` object, counts distinct quotes and returns an `AnalysisReport`. The last step formats that report as text. Try adding a third comment.

```bash
python cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_function.py
```

## Connect teams with structured outputs

The research team asks an analyst for a shared reader question. The publishing team takes the findings to an editor. Check the final plan for a title, sections and a success metric.

```bash
python cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_team.py
```
