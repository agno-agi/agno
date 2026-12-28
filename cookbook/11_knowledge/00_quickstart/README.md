# Inspect a passage before indexing it

Run [inspect_passages.py](inspect_passages.py) from the repository root
with Agno installed. It reads the [coffee guide](../testing_resources/coffee.md)
locally. You don't need a model, a vector database or credentials.

```bash
.venvs/demo/bin/python cookbook/11_knowledge/00_quickstart/inspect_passages.py
```

The script splits the guide with `RecursiveChunking` and prints the
passage containing the words `Cold Brew` for each target size.

| Target size | What the matching passage tells you |
| --- | --- |
| 160 characters | The heading names the drink. The steeping time falls in the next passage. |
| 300 characters | The heading and the 12–24 hour steeping time appear together. |

Try changing `topic` to `Cappuccino`. Can you see the cup size in both
passages? Check the output against the original guide.

This example uses a literal match so you can inspect the text directly.
Next, [compare automatic retrieval and agent search](../01_getting_started/)
using the same file in an in-memory vector database.
