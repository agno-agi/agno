# 04_entity_memory test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### entity_tools.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/04_entity_memory/entity_tools.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

### links_and_forget.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/04_entity_memory/links_and_forget.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [entity_tools.py](entity_tools.py)

**PASS** Created the Radar project and recorded a fact.

### [links_and_forget.py](links_and_forget.py)

**PASS** All four tools were available in the fresh namespace. No archive action was simulated.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> Tested 2026-07-25 against gpt-5.5 (OpenAIResponses), branch feat/entity-memory-revamp,
> Postgres (pgvector container on 5532). Rebuilt on the four-tool surface.

### entity_tools.py

**Status:** PASS

**Description:** Capture (facts + events + link via remember_about/link_entities), a
correction, and relevance recall in a fresh session.

**Result:** Turn 2's "radar shipped v1" retired the "blocked on security review" fact via
supersession (tool reply: "Superseded 1 earlier fact(s)"); the live-facts print shows only
"status: v1 shipped to production (as of 2026-07-25)" plus the reciprocal designer edge.
Turn 3 in a fresh session recalled radar through the message-driven path and answered from
the injected block. Model behavior note: the agent also chose to record the ship as both a
fact (status line) and an event - exactly the intended split.

Earlier phrasing note (kept for honesty): with turn 2 phrased "no longer using Postgres, we
switched to SQLite for the prototype", the judge did NOT supersede "uses Postgres" -
it read "for the prototype" as scoping that can coexist with prod Postgres. Defensible
conservatism; the demo now uses the unambiguous blocked->shipped correction.

---

### links_and_forget.py

**Status:** PASS

**Description:** Reciprocal links, one-hop names, browse-by-recency, archive via forget.

**Result:** The edge landed on both rows with the far end's type (radar: "designs <-
sarah_chen"; sarah_chen: outgoing twin). Browse turn listed all tracked entities with the
directory. The archive turn called forget; the explicit search then showed
"**radar project** (project) (archived)" while the entity left the directory. Model
behavior note: the agent named the entity "radar project" (slug radar_project) rather than
"radar" - consistent within the run, and resolution keeps later variants merged.

---
