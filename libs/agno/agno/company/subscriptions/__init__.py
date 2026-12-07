"""Subscriptions: a Source receives events as they happen, and they become Tasks of its Goal.

``Subscription`` holds the rule every system follows. Each system has its own class in its own
module, which says how its events map to the items its Sources track.
"""

from agno.company.subscriptions.base import ORIGIN, Occurrence, Subscription
from agno.company.subscriptions.github import GitHubSubscription

__all__ = ["ORIGIN", "GitHubSubscription", "Occurrence", "Subscription"]
