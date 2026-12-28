# Test log

## 28 December 2026 · Catalog paths

**PASS** Imported the following scripts with network access blocked and API keys unset in development and demo Python. Checked the guide links and command paths. No live services were tested. Earlier provider checks are in the [chapter log](../TEST_LOG.md).

[cartesia_tools.py](cartesia_tools.py), [desi_vocal_tools.py](desi_vocal_tools.py), [elevenlabs_tools.py](elevenlabs_tools.py), [gandr_tools.py](gandr_tools.py), [mlx_transcribe_tools.py](mlx_transcribe_tools.py), [sixtydb_tools.py](sixtydb_tools.py), [smallest_tools.py](smallest_tools.py).

Ran [gandr_tools.py](gandr_tools.py) in preview mode. Checked the missing key message for [elevenlabs_tools.py](elevenlabs_tools.py). The 60db unit tests in development Python used local HTTP responses and simulated model output to cover [voice selection and WAV output](sixtydb_tools.py).
