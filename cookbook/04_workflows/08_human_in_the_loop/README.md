# Human review in workflows

Start with a decision you can see. Should the workflow run a step, keep a draft
or ask for changes? The eleven scripts below each use a temporary SQLite
database and discard it on exit. Email examples only print previews.

Run commands from the repository root with the demo environment set up.

```bash
.venvs/demo/bin/python cookbook/04_workflows/08_human_in_the_loop/confirmation/01_basic_step_confirmation.py
```

## Run locally without a key

Use the same command with any of these files.

| Lesson | What to try |
| --- | --- |
| [Confirm a step](confirmation/01_basic_step_confirmation.py) | Type `y` to compare 40 tickets with 30. The report shows a 25% drop. Press Enter on a second run to skip the comparison and still get a report. |
| [Review a draft](output_review/01_basic_output_review.py) | Read the change to Monday at 10 am. Type `y` to preview the email or press Enter to cancel the workflow. |
| [Request a revision](output_review/02_output_review_with_retry.py) | Type `n`, enter `Bring laptops.` and read the revised draft. Type `yes` to preview it. After three retries, rejecting the fourth draft cancels the run. |
| [Edit a draft](output_review/03_edit_output.py) | Type `e` and enter replacement text. The preview uses your edit. Type `a` to keep the original or `r` to cancel. A blank edit also cancels. |
| [Let a review expire](timeout/01_hitl_timeout.py) | Wait six seconds. When the workflow resumes, it finds the five-second deadline has passed and approves a lunch invitation for local preview. Choose a timeout policy that fits the consequences of your own step. |

## Compare confirmation policies

```bash
.venvs/demo/bin/python cookbook/04_workflows/08_human_in_the_loop/steps/01_steps_pipeline_confirmation.py
.venvs/demo/bin/python cookbook/04_workflows/08_human_in_the_loop/condition/01_condition_user_decision.py
.venvs/demo/bin/python cookbook/04_workflows/08_human_in_the_loop/loop/01_loop_confirmation.py
```

[steps/01_steps_pipeline_confirmation.py](steps/01_steps_pipeline_confirmation.py)

One decision controls normalization and counting. Type `y` for three yes votes out of four. Press Enter to skip both steps and still receive a report. With `--stream`, the script follows events up to the pause and reloads that specific run before asking.

[condition/01_condition_user_decision.py](condition/01_condition_user_decision.py)

Type `y` for a breakdown by topic or press Enter for the total. Try `--reject skip`, `--reject cancel` or `--no-else` and decline again. Skipping reaches the final report. Cancellation stops the workflow.

[loop/01_loop_confirmation.py](loop/01_loop_confirmation.py)

Type `y` once to split ten items into batches of four, four and two. The loop stops when zero remain. Press Enter to skip the loop entirely.

## Try an agent

Set `OPENAI_API_KEY` first. Each draft or revision uses a model request that may incur charges.

| Lesson | What to try |
| --- | --- |
| [Review each iteration](loop/03_loop_iteration_review.py) | Type `n` and ask the editor to mention travel. Read the next revision and type `y` to finish. The loop returns its fifth revision automatically if you reject the first four. |
| [Review long drafts](output_review/04_conditional_output_review.py) | A short draft goes straight to the preview. For a longer draft, type `y` to approve or `n` and ask for a shorter email. Rejecting the second retry cancels the workflow. |
| [Review a handoff](output_review/05_full_review_cycle.py) | The default approves the first plan. Add `--decision retry` to request a tire repair exercise and approve the revised plan. Use `--decision cancel` to stop before the writer runs. |

To compare a retry with a cancellation, run the handoff twice.

```bash
.venvs/demo/bin/python cookbook/04_workflows/08_human_in_the_loop/output_review/05_full_review_cycle.py --decision retry
.venvs/demo/bin/python cookbook/04_workflows/08_human_in_the_loop/output_review/05_full_review_cycle.py --decision cancel
```

## How a review works

Call `workflow.run()` once. While the run is paused, read the pending
requirements, record your decision and pass the result to
`workflow.continue_run()`. Check the final status before using its content.
The rejection policy determines whether the workflow skips a step, retries
it or cancels the run.
