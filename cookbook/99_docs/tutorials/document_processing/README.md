# Document processing

Run from the repository root in an activated virtual environment with `OPENAI_API_KEY` set. Each script sends one or more [fictional PDFs](samples/) to OpenAI and can incur charges. Keep these sample files next to the scripts. Use the sample data only. Nothing is posted to an external business system.

```bash
uv pip install -U agno openai pypdf
```

## Reconcile an invoice

[invoices.py](invoices.py) · The invoice has two line items. Check for `INV-1042` and a total of 3240 cents. Use `--receipt` to read `R-77` instead. The script stages the row in memory only after checking the line amounts, subtotal and tax.

```bash
python cookbook/99_docs/tutorials/document_processing/invoices.py
```

## Compare an agreement with a template

[contracts.py](contracts.py) · Read the Finance and Legal queues. The payment deadline changes from 30 to 15 days. The second payment clause stays in place and the agreement adds a confidentiality clause. This example sends two documents in separate requests.

```bash
python cookbook/99_docs/tutorials/document_processing/contracts.py
```

## Combine application pages

[forms.py](forms.py) · The default reads a résumé and a reference sheet together. Look for two jobs, one qualification and two references. With `--identity`, look for `000742` and a missing expiry date.

```bash
python cookbook/99_docs/tutorials/document_processing/forms.py
```

## Review a proposed action

[review.py](review.py) · Compare the extracted row with the sample before deciding. Enter `y` to allow a local preview or press Enter to decline. Use `--unclear` for a missing total and `--evaluate` to compare a clear invoice with known values and request a model grade.

```bash
python cookbook/99_docs/tutorials/document_processing/review.py
```

The confidence labels are model estimates. Verify the actual values against the original document. A printed preview has no effect outside this process. Check exact field mismatches alongside the model grade.

## Process two bills concurrently

[Compare two extractions](invoice_batch.py) using the schema from [invoices.py](invoices.py). Keep both files and the bundled samples together. The batch sends two PDFs to OpenAI. Each document can incur a charge.

```bash
python cookbook/99_docs/tutorials/document_processing/invoice_batch.py
```

Look for `INV-1042` at 3240 cents and `R-77` at 324 cents. Results print in input order. If one call fails, the other result still prints and the command exits with an error. Add `--concurrency 1` to run the same inputs in sequence.

## Poll a saved run

[Submit one bill](poll_invoice.py) and look for the run ID, then the extracted number and total. The script polls once per second for up to 90 attempts. It sends one sample PDF to OpenAI and keeps the run in temporary SQLite storage. Closing the process stops unfinished work.

```bash
uv pip install -e 'libs/agno[openai,sqlite]'
python cookbook/99_docs/tutorials/document_processing/poll_invoice.py
```

## Queue a document key

[Start the intake service](invoice_intake.py) with a fresh, dedicated PostgreSQL database. Set `COOKBOOK_DB_URL` to its `postgresql+psycopg://` URL and set `OPENAI_API_KEY`. Queue records and session data persist. Keep the unauthenticated service on loopback. Each accepted sample extraction sends the invoice to OpenAI and can incur charges.

```bash
uv pip install -e 'libs/agno[os,openai,postgres]' croniter
python cookbook/99_docs/tutorials/document_processing/invoice_intake.py
```

Send the bundled invoice key from another terminal. The worker looks up a fixed PDF. Do not send a file, URL or filesystem path.

```bash
curl -fsS http://127.0.0.1:7777/agents/invoice-extractor/runs \
  -F 'message=INV-1042' -F 'background=true' -F 'stream=false'
```

Copy the returned IDs into the following command. Repeat it to see the saved result. Check the status before using the extracted amounts.

```bash
curl -fsS 'http://127.0.0.1:7777/agents/invoice-extractor/runs/RUN_ID?session_id=SESSION_ID'
```

Stop the service with Ctrl+C. To inspect the nightly setup, add `--schedule` to the Python command. It records a disabled 2 a.m. New York schedule and exits. Running it again keeps the existing schedule and prints its current state. The separate `--scheduler` option starts the service and polls **all enabled schedules** in that database. Leave the sample disabled to avoid recurring charges. A manual request and a scheduled request each create a new run.
