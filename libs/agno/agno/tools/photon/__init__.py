"""Photon messaging for Agno agents: iMessage, SMS, WhatsApp, email and Telegram.

``PhotonTools`` lets an agent message people. ``PhotonEventStream`` and ``PhotonResponder`` answer
the messages people send. The AgentOS interface lives in ``agno.os.interfaces.photon``.

Install with ``pip install "agno[photon]"``. Photon's Python SDK requires Python 3.11 or newer.
"""

import sys

if sys.version_info < (3, 11):
    raise ImportError("The Photon integration requires Python 3.11 or newer.")

from agno.tools.photon._reply import Reach
from agno.tools.photon.client import PhotonClient, TokenProvider
from agno.tools.photon.delivery import BatchHandler, CursorStore, Disposition, EventHandler, MemoryCursorStore
from agno.tools.photon.events import PhotonApiVersionMismatch, PhotonEvent, PhotonMessage, parse_webhook
from agno.tools.photon.responder import PhotonResponder
from agno.tools.photon.stream import PhotonApiVersionRejected, PhotonEventStream
from agno.tools.photon.toolkit import PhotonTools

__all__ = [
    "BatchHandler",
    "CursorStore",
    "Disposition",
    "EventHandler",
    "MemoryCursorStore",
    "PhotonApiVersionMismatch",
    "PhotonApiVersionRejected",
    "PhotonClient",
    "PhotonEvent",
    "PhotonEventStream",
    "PhotonMessage",
    "PhotonResponder",
    "PhotonTools",
    "Reach",
    "TokenProvider",
    "parse_webhook",
]
