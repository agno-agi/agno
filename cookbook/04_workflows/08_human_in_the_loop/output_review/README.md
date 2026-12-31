# Check a draft before the next step

The first three examples run locally without a key. Each email is a preview. For the final two, install `openai` and set `OPENAI_API_KEY`. Each model request can incur charges.

Run from the repository root in an activated environment with Agno and SQLAlchemy installed. Each run uses temporary SQLite storage.

## [basic_output_review.py](basic_output_review.py)

Read the Monday meeting time. Enter `y` to preview the email or press Enter to cancel before the preview.

```bash
python cookbook/04_workflows/08_human_in_the_loop/output_review/basic_output_review.py
```

## [output_review_with_retry.py](output_review_with_retry.py)

Enter `n`, add “Bring laptops.” and approve the second draft. After three retries the workflow stops if you decline the fourth draft.

```bash
python cookbook/04_workflows/08_human_in_the_loop/output_review/output_review_with_retry.py
```

## [edit_output.py](edit_output.py)

Enter `e` and type a replacement. The preview uses your edit. Choose `a` to keep the original or `r` to cancel. A blank edit also cancels.

```bash
python cookbook/04_workflows/08_human_in_the_loop/output_review/edit_output.py
```

## [conditional_output_review.py](conditional_output_review.py)

Drafts longer than 200 characters pause for review. Enter `y` to approve or `n` with feedback to request a shorter email. A short draft goes straight to the preview.

```bash
python cookbook/04_workflows/08_human_in_the_loop/output_review/conditional_output_review.py
```

## [full_review_cycle.py](full_review_cycle.py)

The default approves a workshop plan and hands it to the writer. Try `--decision retry` to ask for a tire repair exercise before approval or `--decision cancel` to stop before the writer runs.

```bash
python cookbook/04_workflows/08_human_in_the_loop/output_review/full_review_cycle.py
```
