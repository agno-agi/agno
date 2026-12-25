# Tutorial checks

## 25 December 2026

Development and demo Python ran the linked scripts in isolated temporary folders with outbound requests blocked and scripted model responses. No live model quality or provider availability was tested.

The checks also parsed all eight PDFs and matched the submitted bytes to the corresponding local files.

### [invoices.py](invoices.py)

**PASS** · Validated the original invoice twice and the smaller receipt. A missing invoice number, an incorrect quantity and a mismatched total each stopped before staging. A simulated provider rejection surfaced as an error.

### [contracts.py](contracts.py)

**PASS** · Matched four exact clauses to the sample page, preserved both payment clauses and identified the changed deadline and added confidentiality sentence. Rejected a fabricated quote. A simulated provider rejection surfaced as an error.

### [forms.py](forms.py)

**PASS** · Both files reached the application request in order. The identity case preserved leading zeros and the missing date. A simulated provider rejection surfaced as an error.

### [review.py](review.py)

**PASS** · Approval printed the row. Empty input prevented the preview. A medium field and both missing and invented totals on the damaged sample went to review. The evaluator received the supplied row and produced a grade. A missing grade raised an error. A simulated provider rejection surfaced as an error.

## 25 December 2026 · Tutorial checks

### invoice_batch.py

**Status:** PASS (offline)

**Result:** The two samples reached the intercepted OpenAI transport as the expected bytes. Concurrency limits of one and two yielded matching peak counts. The printed totals were 3240 and 324 cents. An invalid limit failed before extraction. A rejected invoice preserved the receipt and returned a nonzero exit status.

### poll_invoice.py

**Status:** PASS (offline)

**Result:** Two runs each started pending and loaded a completed bill from fresh SQLite storage. A simulated request rejection produced a terminal error.

### invoice_intake.py

**Status:** PASS (isolated HTTP)

**Result:** Invalid keys and file uploads were rejected. Two loopback requests returned 202 and ran through the queue worker. Both completed with the matching sample bytes and a 3240-cent bill. Two registrations kept a single disabled schedule. Starting the scheduler left it disabled and caused no extra model calls.

All three scripts ran in development and demo Python with simulated model output. Queue checks used SQLite and an in-memory queue store. PostgreSQL durability, crash recovery and actual scheduled firing were not tested.
