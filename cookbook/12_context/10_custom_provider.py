"""Expose a local FAQ as a query tool without calling a second model."""

import asyncio

from agno.agent import Agent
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
    faq = FAQContextProvider(id="faq")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=faq.get_tools(),
        instructions=faq.instructions(),
    )
    await agent.aprint_response(
        "Use query_faq to look up the return policy. How long do I have?",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
