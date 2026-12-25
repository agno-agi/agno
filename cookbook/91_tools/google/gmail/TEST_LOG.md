# Test Log

### basic.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/google/gmail/basic.py`. List unread subjects with read-only access. Check that only subjects reach the model with `--summarize`.

**Result:** Both environments used a simulated browser, Google API and streamed model responses. Verified empty results, errors, removal of temporary credentials and preservation of an existing token file. No live authorization or model calls.

---
