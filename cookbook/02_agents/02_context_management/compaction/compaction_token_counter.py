"""Compare a local estimate, a model count and an optional local tokenizer."""

import argparse
import json
from pathlib import Path

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb
from agno.models.message import Message
from agno.models.openai import OpenAIResponses
from agno.utils.tokens import count_tokens

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", type=Path, help="Path to a local tokenizer.json")
    args = parser.parse_args()
    model = OpenAIResponses(id="gpt-6.1-terra")
    sample = [Message(role="user", content="Compare B-tree indexes with hash indexes.")]
    print("Local estimate:", count_tokens(sample))
    print("Model count:", model.count_tokens(sample))

    if args.tokenizer:
        from tokenizers import Tokenizer

        loaded = Tokenizer.from_file(str(args.tokenizer))
        # Tokenizers 1.0 separates configuration from encoding.
        encode = loaded.encode if hasattr(loaded, "encode") else loaded.compile().encode

        def count_local(messages, tools) -> int:
            text = "\n".join(message.get_content_string() for message in messages)
            if tools:
                schemas = [
                    tool.to_dict() if hasattr(tool, "to_dict") else tool
                    for tool in tools
                ]
                text += "\n" + json.dumps(schemas)
            return len(encode(text).ids)

        print("Custom estimate:", count_local(sample, None))
        policy = Compaction(
            compact_at_tokens=1_500, uncompacted_runs=1, token_counter=count_local
        )
    else:
        policy = Compaction(
            compact_at_tokens=1_500, uncompacted_runs=1, use_model_token_count=True
        )

    agent = Agent(
        model=model,
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="indexes",
        compaction=policy,
    )
    for topic in ("B-tree", "hash", "partial", "covering"):
        reply = agent.run(f"Explain {topic} indexes with a worked example.")
        reply.raise_for_status()
        print("Topic:", topic)
        if reply.compaction:
            record = reply.compaction
            print("Messages summarized:", record.messages_compacted)
            print("Tokens before and after:", record.tokens_before, record.tokens_after)

    print("Summaries:", policy.stats.compactions)
