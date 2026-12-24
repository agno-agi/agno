# Human review guides

### confirmation_async.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review a reservation in an async run. Run `python cookbook/99_docs/hitl/confirmation_async.py`.

**Result:** The async continuation executed only the approved reservation. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### confirmation_stream.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Pause a stream to review a reservation. Run `python cookbook/99_docs/hitl/confirmation_stream.py`.

**Result:** Both decisions resumed the stream. Only approval printed a demo reservation. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### confirmation_stream_async.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Pause an async stream to review a reservation. Run `python cookbook/99_docs/hitl/confirmation_stream_async.py`.

**Result:** Both decisions resumed the stream. Only approval printed a demo reservation. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### confirmation_history.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Use the previous turn when reviewing a reservation. Run `python cookbook/99_docs/hitl/confirmation_history.py`.

**Result:** The second request referenced the first response via its ID. The confirmed call used Watercolors. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### confirmation_mixed.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Look up a workshop automatically and review its reservation. Run `python cookbook/99_docs/hitl/confirmation_mixed.py`.

**Result:** The lookup ran for both decisions. Only approval printed a reservation. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### external_async.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Provide an order update during an async pause. Run `python cookbook/99_docs/hitl/external_async.py`.

**Result:** The order status reached the resumed async call. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### external_stream_async.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Resume an async stream with an order update. Run `python cookbook/99_docs/hitl/external_stream_async.py`.

**Result:** The resumed stream received York and 09:15 and returned text. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### external_toolkit.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Provide an external result for a custom toolkit. Run `python cookbook/99_docs/hitl/external_toolkit.py`.

**Result:** The application supplied the order status through a toolkit requirement. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### input_all_fields.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Collect every field for a workshop badge. Run `python cookbook/99_docs/hitl/input_all_fields.py`.

**Result:** Both values were collected before the local tool ran. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### input_async.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Collect one missing field in an async run. Run `python cookbook/99_docs/hitl/input_async.py`.

**Result:** The async tool received the entered name and the original workshop. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---

### input_stream_async.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Pause an async stream for a badge name. Run `python cookbook/99_docs/hitl/input_stream_async.py`.

**Result:** The stream resumed after the name was supplied and the tool returned the full badge. Ran twice in development and demo with simulated model responses, real pause and resume calls and in-memory SQLite.

---
