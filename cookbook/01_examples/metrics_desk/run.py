"""Compare regional revenue in the sample shop without starting a server."""

from metrics_desk import analyst, prepare_orders

if __name__ == "__main__":
    prepare_orders()
    analyst.print_response(
        "What was total revenue by region on 2026-07-21? Sort highest first.",
        stream=True,
    )
