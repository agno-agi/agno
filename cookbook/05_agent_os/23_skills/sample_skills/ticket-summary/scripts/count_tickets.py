#!/usr/bin/env python3
"""Count tickets in a small sample queue without connecting to a help desk."""

import json
from collections import Counter

tickets = {
    "T101": "open",
    "T102": "closed",
    "T103": "open",
}


if __name__ == "__main__":
    print(json.dumps(Counter(tickets.values())))
