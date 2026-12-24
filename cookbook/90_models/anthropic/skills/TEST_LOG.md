# TEST_LOG

## 2026-12-24 · Provider guides

**Status:** PASS for the offline checks below in development and demo.

**Description:** Imported each listed file from an empty directory with
credentials removed and network access blocked. No import started a model
request or wrote to the working directory. Runs used temporary state,
test credentials and fixture replies. No live model or service was tested.

**Result:**

- `agent_with_powerpoint.py` twice saved separate files. A pre-existing
  file stayed unchanged. Simulated failed runs, missing files, an unsupported
  extension and an empty download all stopped with errors.
- `agent_with_excel.py` and `agent_with_documents.py` requested the correct
  skills and saved the expected extensions.
- `multi_skill_agent.py` saved both the spreadsheet and the Word report.
  `_files.py` recognized nested Python and Bash results, deduplicated IDs
  and used local names for files with path components in the metadata.

Intercepted HTTP requests from Anthropic SDK 2.25.0 in development and 1.2.0 in demo.
The test returned inert bytes through the Files API. No hosted code ran,
no documents were opened and their visual content was not evaluated.
