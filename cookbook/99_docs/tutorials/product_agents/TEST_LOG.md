# Tutorial checks

## 25 December 2026

Development and demo Python ran the linked scripts in isolated temporary folders with outbound requests blocked and scripted model responses. No live model quality or provider availability was tested.

### [customer_agent.py](customer_agent.py)

**PASS** · The factory refused a missing key. An in-process ASGI client received 401 without credentials and with an invalid key. A disposable local key allowed a JSON reply and a streamed follow-up in the same thread. Checked host and port without opening a listener.

### [remember_preferences.py](remember_preferences.py)

**PASS** · Repeated the conversation in two fresh stores. A scripted memory update reached Maya’s second thread. Leo had no saved memory and no preference in his request.

### [10_custom_provider.py](../../../12_context/10_custom_provider.py)

**PASS** · The agent called query_faq, received the local 30-day policy and returned the answer.
