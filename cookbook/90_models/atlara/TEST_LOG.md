# Atlara Tests

### basic.py

**Status:** PARTIAL

**Description:** Basic Atlara model cookbook covering sync, streaming, async, and async streaming agent responses on `DeepSeek-V4.1-Flash`.

**Result:** Run on 2026-11-30 against the live Atlara API on Windows 11 with Python 3.12. Sync, sync streaming and async each printed a two-sentence story (3.1s, 1.5s, 2.3s). The final async streaming call failed with `Event loop is closed`: it is the second `asyncio.run()` in the script and reuses the async client created in the first one's event loop, which Windows' Proactor event loop rejects. Not specific to Atlara.

---

### tool_use.py

**Status:** PASS

**Description:** Agent with a `get_weather` function tool on `DeepSeek-V4.1-Flash`.

**Result:** Run on 2026-11-30 against the live Atlara API. The model called `get_weather(city=Paris)` and answered "The weather in Paris is currently 18°C and sunny".

---
