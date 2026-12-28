# OpenAI test log

## 2026-12-28 · First response

**PASS** — In development and demo, [responses/basic.py](responses/basic.py) and [chat/basic.py](chat/basic.py) each sent one request to the Responses endpoint in all four combinations of sync, async and streaming. Checked the model ID, the printed reply and the explicit `store=False` in the Responses example using simulated HTTP replies. No live requests.
