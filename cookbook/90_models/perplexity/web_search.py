"""Search US headlines with Perplexity Sonar and a recency filter."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--month",
        action="store_true",
        help="Search the past month instead of the past day.",
    )
    args = parser.parse_args()

    from agno.models.perplexity import Perplexity

    period = "month" if args.month else "day"
    # Pass Sonar's search controls through the OpenAI client's extra request body.
    agent = Agent(
        model=Perplexity(
            id="sonar-pro",
            request_params={
                "extra_body": {"top_k": 5, "search_recency_filter": period}
            },
        )
    )
    agent.print_response(
        f"Summarize two US headlines from the past {period}. Include the publication date and source link for each.",
        stream=True,
    )
