# Review a cart calculation

## Inspect the skills

Run [inspect_skills.py](inspect_skills.py) from the repository root with
`agno` installed. It lists both skills, their references and their scripts,
then prints the instructions for `code-review`. It needs no API key.

```bash
python cookbook/17_skills/00_quickstart/inspect_skills.py
```

## Ask the agent

Install `openai` and set `OPENAI_API_KEY`. [review_cart.py](review_cart.py) sends
a sample function to OpenAI and can incur charges. The agent can run the
[local checker](../assets/code-review/scripts/check_style.py), which parses
the snippet without running it.

```bash
python cookbook/17_skills/00_quickstart/review_cart.py
```

The cart contains two units at $15 each. The function adds the price once
and ignores the quantity. The checker can also flag the name `orderTotal`.
Rename it to `order_total` throughout the snippet and rerun the review.
The naming issue should disappear while the calculation still needs a fix.

Next, [delegate the fix](../01_teams/).
