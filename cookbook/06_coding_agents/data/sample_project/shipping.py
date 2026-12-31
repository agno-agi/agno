"""Calculate shipping fees for three sample orders."""

import json
from pathlib import Path


def shipping_fee(subtotal: int) -> int:
    """Charge eight dollars below the hundred-dollar free-shipping threshold."""
    if subtotal < 0:
        raise ValueError("subtotal must be non-negative")
    return 0 if subtotal >= 100 else 8


if __name__ == "__main__":
    orders = json.loads(Path(__file__).with_name("orders.json").read_text())
    for order in orders:
        fee = shipping_fee(order["subtotal"])
        print(f"{order['id']}: ${fee}")
