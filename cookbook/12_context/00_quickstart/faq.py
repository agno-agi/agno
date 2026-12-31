"""Query a local FAQ directly or give the same tool to an agent."""

import argparse
import asyncio

from agno.context import Answer, ContextProvider, Status
from agno.run import RunContext

FAQ = {
    "return": "Returns accepted within 30 days. Email support@example.com.",
    "hours": "We're open Mon-Fri, 9am-5pm ET.",
    "shipping": "Orders ship in 2-3 business days via USPS.",
}


class FAQContextProvider(ContextProvider):
    def status(self) -> Status:
        return Status(ok=True, detail=f"{len(FAQ)} entries")

    async def astatus(self) -> Status:
        return self.status()

    def query(self, question: str, *, run_context: RunContext | None = None) -> Answer:
        key = next((k for k in FAQ if k in question.lower()), None)
        return Answer(text=FAQ[key] if key else "No FAQ entry matches that.")

    async def aquery(
        self, question: str, *, run_context: RunContext | None = None
    ) -> Answer:
        return self.query(question, run_context=run_context)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", default="What is the return policy?")
    parser.add_argument(
        "--agent", action="store_true", help="Send the question to OpenAI."
    )
    args = parser.parse_args()
    faq = FAQContextProvider(id="faq")

    if not args.agent:
        print("FAQ:", faq.status().detail)
        answer = await faq.aquery(args.question)
        print(answer.text)
        return

    from agno.agent import Agent

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=faq.get_tools(),
        instructions=faq.instructions(),
    )
    await agent.aprint_response(
        f"Use query_faq to answer: {args.question}", stream=True
    )


if __name__ == "__main__":
    asyncio.run(main())
