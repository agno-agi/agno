# Review pending proposals

An editor has proposed the same documentation change twice. A third task
belongs to the company at large. Use [the review script](review_proposals.py)
to see how cancelling one duplicate changes both lists.

```bash
.venvs/demo/bin/python cookbook/08_company_os/07_attention/review_proposals.py
```

The script uses temporary SQLite and needs no API key. Look for three
proposals overall and two in Documentation before cancellation. Afterwards
two remain overall, including one Documentation task. The laptop request
is outside that Goal.

`CompanyManager.attention()` gives counts for task proposals, reviews,
input requests and failures. For the shared inbox with individual decisions
and Findings, try [a pilot review](../06_findings/#compare-two-sources).
For a signed-in user's task history, try
[the session example](../03_tasks/#share-a-task-session).

## Read the inbox over HTTP

Use `GET /company/attention/items?view=all&page=1&limit=20` to show every pending decision
the caller can read. Use `view=me` for **For you** and `view=shared` for **Shared**.
A proposal waits in Shared. When someone starts or retries a Task, questions, failures
and reviews from that attempt appear in For you for that person. Automatic Routine outcomes stay shared.

Each row includes `created_by` with a `type` and nullable `id`, and `waiting_on_user_id`
(null for shared decisions). For example, if Intake proposes a Task and Alice retries it,
the creator stays `{"type": "routine", "id": "intake"}` and the retry waits on Alice.
Filter the full list with `?view=all&creator_type=routine&creator_id=intake`.
Creator types are `user`, `routine`, `schedule`, `service_account` and `unknown`.
New scheduled work carries its schedule ID, including when authorization is off. When an older
record contains only a principal, Attention returns that principal. If neither is recorded it returns `unknown`.

Use the same view, creator filters and optional `goal_id` on `GET /company/attention/counts`.
Omit `kind` for badges covering every category. Apply the selected `kind` to the items request
and use its `meta.total_count` for pagination.

Omitting `view` keeps the original `team` behavior. For signed-in users this matches Shared.
On deployments without personal identities, legacy Team shows all readable decisions.
Rows are ordered by oldest wait, record type, then ID.

Use the row's `record_type` and `record_id` to open `/company/tasks/{id}` or `/company/projects/{id}`.
Render the returned actions. For an `answer` action on attempt 2, send the following request.

```http
POST /company/tasks/{id}/transitions
Content-Type: application/json

{"target":"ready","reason":"Use the main branch.","attempt":2}
```

The response contains the saved Task in Ready. Its last transition holds the answer and the
question it answered. Starting the next attempt is separate. On 409, refresh the list and Task.
Other decisions open the record for review.

A Goal's Tasks come from `GET /company/tasks?goal_id=release`, including Tasks in the Default
Project. Load its board with `GET /company/tasks?project_id=default`.
