# Human review in documentation guides

Start with the [feature examples](../../02_agents/09_human_in_the_loop/) for basic confirmation, user input and external tools. The scripts here show how to resume a run when you add history, use async calls or stream the answer.

Run one script at a time from the repository root in the demo environment. Set `OPENAI_API_KEY`. Model calls can incur charges. Reservations are simulated and the package history is sample data. Enter a fictional name for the badge because your answers go to the model. Session data lives in memory for the current run.

```bash
.venvs/demo/bin/python cookbook/99_docs/hitl/confirmation_stream.py
```

When the agent asks to reserve a seat, enter `y` to run the tool. Press Enter to decline. Only the approved run prints a demo reservation. In a streaming example, let the current stream finish before continuing the paused run.

Run another file with the same command by replacing the filename.

| Script | What to try |
| --- | --- |
| [confirmation_async.py](confirmation_async.py) | Press Enter to decline or type `y` to see the simulated booking. The prompt runs in a worker thread. |
| [confirmation_stream.py](confirmation_stream.py) | Check the workshop name at the pause. Type `y` to approve or press Enter to decline. The answer arrives on the resumed stream. |
| [confirmation_stream_async.py](confirmation_stream_async.py) | Check the workshop name at the pause. Type `y` to approve or press Enter to decline. The answer arrives on the resumed stream. |
| [confirmation_history.py](confirmation_history.py) | The first turn supplies a workshop name. The second turn requests a reservation without repeating it. Check the proposed arguments. |
| [confirmation_mixed.py](confirmation_mixed.py) | The class lookup runs before the prompt. Press Enter and check that the lookup ran while the reservation was skipped. |
| [external_async.py](external_async.py) | The application supplies an arrival time after the agent pauses. Change the sample arrival time and compare the answer. |
| [external_stream_async.py](external_stream_async.py) | The application supplies the sample order during the pause. The stream resumes with the delivery details. |
| [external_toolkit.py](external_toolkit.py) | The toolkit marks delivery_status as external. The application supplies the result without calling the placeholder method. |
| [input_all_fields.py](input_all_fields.py) | Enter a sample name such as `Sam` and a workshop such as `Watercolors` at the prompts. Check the final badge. |
| [input_async.py](input_async.py) | Enter `Sam` at the prompt. The agent supplies the workshop name and the application collects the attendee name. |
| [input_stream_async.py](input_stream_async.py) | Enter `Sam` at the prompt. Check that the agent keeps the workshop name when streaming resumes. |
