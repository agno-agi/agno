# Review a loop

Decide whether to run an entire loop or inspect the result of each iteration.

Run from the repository root in an activated environment with Agno and SQLAlchemy installed. Each run uses temporary SQLite storage.

## [loop_confirmation.py](loop_confirmation.py)

No key is needed. Type `y` once to split ten items into batches of four, four and two. The loop stops when no items remain. Press Enter to skip it.

```bash
python cookbook/04_workflows/08_human_in_the_loop/loop/loop_confirmation.py
```

## [loop_confirmation_streaming.py](loop_confirmation_streaming.py)

No key is needed. Watch the first stream pause. Approve the loop, then watch the resumed stream report each batch. A refusal skips every batch and still runs the report.

```bash
python cookbook/04_workflows/08_human_in_the_loop/loop/loop_confirmation_streaming.py
```

## [loop_iteration_review.py](loop_iteration_review.py)

Install `openai` and set `OPENAI_API_KEY`. Each revision can incur charges. Enter `n` and ask the editor to mention travel, then review the next draft. Enter `y` to accept it. The loop stops after at most five revisions.

```bash
python cookbook/04_workflows/08_human_in_the_loop/loop/loop_iteration_review.py
```
