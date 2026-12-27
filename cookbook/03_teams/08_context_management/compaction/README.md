# Compact a team conversation

Run from the repository root with an activated environment and `OPENAI_API_KEY` set. Both conversation and summary calls can incur charges. Run one example at a time. The scripts each create a fresh session in `tmp/team_compactions.db`. The database retains previous sessions. A first token estimate can download tokenizer data.

```bash
uv pip install -e libs/agno openai sqlalchemy tiktoken
python cookbook/03_teams/08_context_management/compaction/team_compaction.py
python cookbook/03_teams/08_context_management/compaction/team_compaction_events.py
python cookbook/03_teams/08_context_management/compaction/team_compaction_members.py
python cookbook/03_teams/08_context_management/compaction/team_compaction_searchable_archive.py
```

- [Manual compaction](team_compaction.py) keeps the latest exchange and summarizes the earlier one. Compare the saved chat counts before and after `team.compact()`. Check whether the summary retained the $4,000 budget. A very short conversation can grow when summarized.
- [Streaming events](team_compaction_events.py) shows the leader’s compaction events between the start and end of a run. A zero count means no fold completed.
- [Member compaction](team_compaction_members.py) gives the researcher a lower threshold than the leader. Look for `researcher` as the record owner. Only delegated questions add to its history.
- [Searchable archive](team_compaction_searchable_archive.py) keeps the original inventory rows. Check the printed search arguments and compare the answer with `PART-1017` in the sample list, bin F17 with 88 in stock. The model may answer without searching.

These examples set `store=False` on the models reading history so Agno controls which earlier messages reach the next request. Automatic compaction checks the size at the start of a run. The demonstration thresholds are small enough to produce warnings for long replies. If short replies leave the context below the threshold, try another question. A fold needs an older turn in addition to the one kept intact.
