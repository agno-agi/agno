# FileSystem tests · 00_quickstart

## 28 December 2026 · Offline execution

Both development and demo interpreters used isolated stores.

### track_links.py

**Status:** PASS

**Description:** Ran `python cookbook/13_filesystem/00_quickstart/track_links.py` offline.

**Result:** The first check found A and flagged C. The SQLite log contained A, B and C exactly once. The second check returned no missing links.

---

## Earlier checks on the original standalone example

The quickstart previously ran as `standalone.py`. The older output below predates the new link log.

### track_links.py

**Status:** PASS (offline)

**Description:** Checked exact lines on 25 December 2026 with simulated services.

**Result:** The stored URL appeared as found and the new URL as missing. Appending the new URL changed its classification.

---

### track_links.py

**Status:** PASS

**Description:** The programmatic API with no Agent import and no API keys: write, read, append, exact-line membership via contains(), list, usage.

**Result:** Config read back verbatim ("focus: AI infrastructure / audience: engineers"). First membership check returned `{'found': ['https://example.com/a'], 'missing': ['https://example.com/c']}`; after appending the missing record the second check returned `{'found': ['https://example.com/c'], 'missing': []}`. Final listing `['notes/config.md', 'seen/2026-07-24.md']`, usage `{'files': 2, 'bytes': 111}`.

---
