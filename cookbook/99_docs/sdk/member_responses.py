"""Compare each member's review with the final migration guide."""

from review_team import review_team

if __name__ == "__main__":
    review_team.print_response(
        "POST /orders now requires a currency field.",
        show_member_responses=True,
    )
