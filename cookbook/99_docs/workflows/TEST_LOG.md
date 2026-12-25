# Workflow guide checks

### [blog_generator.py](blog_generator.py)

**Status:** PASS · 25 December 2026 · offline

**Command:** `python cookbook/99_docs/workflows/blog_generator.py` with GitHub and OpenAI HTTP fixtures in the development and demo environments.

**Result:** Two clean launches per environment each made one release request and one model request across two runs. The workflow skipped prereleases and empty notes, attached both selected links and reused the draft. A second session and a changed topic requested fresh drafts. An HTTP failure, missing releases, a provider error and a blank draft each raised on the first attempt and left the topic uncached. A retry succeeded. Live requests, output quality and provider access remain unverified.
