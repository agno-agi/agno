# Test Log: 34_photon

Tested on 2026-12-12 against Agno `main` at `e699dd45f` with this directory's
changes, on Photon staging and production, over iMessage. The runs used a test
app that builds the same AgentOS `Photon` interface as `basic.py` and
`webhook.py` (an Agent with `SqliteDb` and history), wraps its responder so only
the tester's own handles get answers, and logs each Photon call. Messages were
sent from the tester's own iMessage account. Model: `mimo-v2.6-pro-ultraspeed`
through an OpenAI-compatible gateway.

The offline unit suites `libs/agno/tests/unit/tools/photon/` and
`libs/agno/tests/unit/os/interfaces/photon/` cover these code paths with a
mocked Photon API and a local Socket.IO server.

### basic.py

**Status:** PASS (staging and production); two conversations at the same
moment not observed live

**Description:** Over the event stream, with no public URL: texted "Remember
that my project is Cedar", then "What is my project?"; sent three messages
0.4 seconds apart; asked the agent to call `list_spaces`; stopped the process,
sent a message, and started it again with the cursor store from the previous
run; turned on `typing_indicator` and `read_receipts` and sent one more message.
From an iPhone: sent a photo with the caption "Describe this photo in one
sentence.", then "What is this page about? https://photon.codes".

**Result:** The second message was answered "Your project is Cedar." on staging
and "Your project is **Willow**." on production. The three messages arrived as
one batch and got one reply. `list_spaces` and a send to another conversation
both returned `OUTSIDE_CONVERSATION`, and the agent told the sender it could
only act on the current conversation. The message sent while the process was
stopped was answered once after the restart. With both options on, each reply
came with typing on and off messages and one `markSpaceRead` call (202) on
staging and production. The iPhone photo arrived as `image/heic`; it and its
caption arrived as one batch, the model received one image, and the one reply
described the photo. iMessage split the link message into the text and the URL,
created 1.5 seconds apart, but with the 3-second batch window used then, the
URL's event reached the stream after the window had closed, and the two parts
got one reply each. With the default raised to 5 seconds, the same message on
production, split into a text and a URL created 4.4 seconds apart, arrived as
one batch and got one reply. A WhatsApp message sent next was answered by the
agent with `send_message`, and the responder sent nothing more: one reply. It
reached Photon 17 seconds after the iMessage, when that conversation had
already been answered, so the two conversations did not overlap.

After the Photon API date became required, a `PhotonClient` on `2026-07-01`
subscribed to the event stream on staging and production, and one on
`2020-01-01` ended with `PhotonApiVersionRejected` listing `2026-07-01`.

---

### webhook.py

**Status:** PASS (staging)

**Description:** Over a signed webhook behind a public HTTPS tunnel: texted the
line, then sent a POST without a signature to `/photon/webhook`.

**Result:** The message got one reply. The unsigned POST got 401 and started no
run.

---
