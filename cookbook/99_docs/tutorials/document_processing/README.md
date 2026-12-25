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
