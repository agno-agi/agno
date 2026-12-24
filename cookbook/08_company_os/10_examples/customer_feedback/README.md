# Review customer feedback in AgentOS

Mini Agent reads [customer conversations](feedback/conversations.md) and
[support reports](feedback/support.md). You decide which proposals to
accept. Feedback Analyst then writes a product brief and regression test
plan for you to review.

## Start the server

Use the demo environment and an isolated PostgreSQL database. Set
`OPENAI_API_KEY`. Manual and scheduled reviews send the bundled synthetic
feedback to OpenAI and incur charges. Leave private files out of `feedback/`.

```bash
.venvs/demo/bin/python cookbook/08_company_os/10_examples/customer_feedback/company_os.py
```

The local server listens at `http://127.0.0.1:7777` without authentication.
`FEEDBACK_PORT` changes both the listener and the scheduler callback.
`FEEDBACK_DATABASE_URL` defaults to
`postgresql+psycopg://ai:ai@localhost:5532/ai`. The schema
`customer_feedback_ui` stores the queue, records and run history.
Use a new `FEEDBACK_DB_SCHEMA` to start fresh and keep prior results.

## Review a proposal

1. Sign in to [AgentOS](https://os.agno.com), connect the local endpoint
   and open the **Customer Feedback** Goal.
2. Inspect the Source and trigger **review-feedback**. The Routine also runs
   daily at 09:00 UTC while the server is running. Let each review finish
   before starting another. Overlapping scans may propose duplicate work.
3. Look for reports of CSV failures when an export crosses midnight and
   missing timezone labels. The resolved email issue and the positive
   onboarding comment should create no work. Names and grouping may vary.
4. Review and approve a relevant Project. Its Tasks stay in Backlog because
   the Routine sets `auto_accept=False`. Run a second scan to check whether
   it reuses the proposals.
5. Check the Task brief and evidence, select **Feedback Analyst** and save.
   Move it to **To do** (`ready`). The scheduler checks for accepted work
   every minute. Look for `in_progress` followed by `in_review`.
6. Read the saved brief and run history. Check the supporting links,
   acceptance criteria, open questions and test plan before marking it
   **Done**. The analyst proposes changes and leaves the application code
   untouched.

## Try another review

Add a synthetic Markdown report to `feedback/`. Try another report of the
same incident, then a genuinely new issue. Look for one existing task
updated with new evidence and one new proposal.

Restarting preserves saved instructions and decisions. To change an existing
Routine, [update its saved instructions](../../../05_agent_os/30_company/README.md#update-saved-routine-instructions).
Pause daily reviews in the UI and stop the server with Ctrl+C.
