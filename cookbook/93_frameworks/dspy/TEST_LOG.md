# DSPy checks

## 28 December 2026

Ran in temporary directories with network access blocked on DSPy 3.5.1 and 3.3.1. Predictions and streaming events were scripted. Live models, token delivery and server requests were outside this check.

### dspy_basic.py

**Status:** PASS offline

**Result:** The Agno adapter rendered the complete answer and assembled two simulated streaming chunks.

### dspy_tools.py

**Status:** PASS offline

**Result:** Both DSPy ReAct implementations called the local forecasts for London and Tokyo and returned the cycling recommendation.

### dspy_session.py

**Status:** PASS offline

**Result:** The second prediction received the Kyoto prompt and the first answer. SQLite returned two saved runs for the new session.
