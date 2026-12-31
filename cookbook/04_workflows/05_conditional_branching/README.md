# Choose a path with a workflow router

A selector receives the workflow input and returns one or more choices. Start with a ticket, then see how the selected steps pass data to each other. Run the commands from the repository root.

## Try the local examples

Install `agno`. These examples use Python functions and need no model key.

### [Route a support ticket by name](string_selector.py)

The selector returns a step name. Compare the replies for an invoice, a password and a plan change. Try a request for a refund.

```bash
.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/string_selector.py
```

### [Choose a single step or a sequence](nested_choices.py)

Pickup returns a single step. For delivery, the router wraps the nested list in a `Steps` object. Watch the formatter use the number of days from the estimate.

```bash
.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/nested_choices.py
```

### [Compare four selector results](selector_types.py)

Read the output in order. The first two cases choose by name and by object. The list and nested group both pass the product name to the pricing step.

```bash
.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/selector_types.py
```

## Route agents and loops

Install `agno` and `openai`, then set `OPENAI_API_KEY`. Each selected agent can make paid requests.

### [Select editors from the available steps](step_choices_parameter.py)

Agno supplies the prepared steps through `step_choices`. The default runs every editor in order. Start the input with `Facts only` or `Draft only` to choose just one.

```bash
.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/step_choices_parameter.py
```

### [Choose a draft and a loop together](loop_in_choices.py)

The default request runs the writer and two editing passes. `forward_iteration_output=True` sends the first edit to the next pass. Change `Polish` to `Draft` for one draft or `Quick` for a fixed reply.

```bash
.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/loop_in_choices.py
```

## Choose a research tool

Also install `ddgs`. These examples can fetch public Hacker News stories or send a query to web search. Use public topics. The final step writes a response in the terminal.

### [Choose a research source](router_basic.py)

A `Condition` decides whether to run its steps. Here a `Router` picks one of two researchers. Software topics go to Hacker News. Try `Find a story about train stations.` to switch to web search. The writer receives the selected result.

```bash
.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/router_basic.py
```

### [Stop researching after two links](router_with_loop.py)

The phrase `developer tools` selects a Hacker News loop. Watch the link count after each pass. The loop stops at two distinct links or two passes. Other topics use a single web search step. Both paths feed the same writer.

```bash
.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/router_with_loop.py
```

## Route a scene to a storyboard or an illustration

[Choose a format](selector_media_pipeline.py) with `agno`, `openai` and `OPENAI_API_KEY`. The optional image route requires image generation access. Requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/selector_media_pipeline.py
```

The default route writes a three-shot storyboard covering 15 seconds. Append `image` to create an illustration instead. The save step receives image bytes from the preceding step and prints a new PNG path in the temporary directory. Remove the file when you finish.
