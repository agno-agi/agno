# Company files and task inputs

## One file tree

Super Agent and Mini Agent see the wiki, each Goal's pages and each Task's files
as one tree, addressed by path:

```
wiki/                   the company's rules, in rules.md, and the other pages people saved
goals/<goal-id>/        status.md once a status is written, and what agents found
tasks/<task-id>/        what one Task was given and what it produced
```

A Goal is addressed by ID, and listing `goals/` shows each name beside its ID.
Pages in `wiki/` and `goals/` are Markdown; `tasks/` takes any text file.

**The rules page.** `wiki/rules.md` holds the company's rules, one to a line. Its
text is part of Super Agent's instructions on every run, each line marked `>`, so
Super Agent follows the rules without reading a page, and still holds them when a
run is continued after a confirmation. The first 5,000 characters are included,
ending at the end of a line. A longer page is saved whole, and Super Agent is
told the rules continue and reads the page for the rest before a step that needs
them. A page that is missing, empty or only whitespace means the company has no
rules, and nothing is said of rules. For every other wiki page, Super Agent lists
`wiki/` when a request is about what the wiki says, and before it saves a page.

- When the page cannot be read, Super Agent is told so and reads `wiki/rules.md`
  before a step that needs the rules. A caller without `wiki:read` is not shown
  the rules, and Super Agent is told not to state or guess them.
- With `OpenAIResponses` and a reasoning model, the instructions are sent on a
  conversation's first run only. A rules page that someone else changes during a
  conversation is seen from the next conversation. A rule Super Agent saves in
  the conversation is already in it.

A new company starts with `wiki/rules.md`, with nothing in it, so the page is
there to open and write. It is created once. A company that already exists gets
no page when it is upgraded or restarted, and a page that was deleted is not
created again.

Only a person changes the wiki, and confirms each change. When a person asks
Super Agent to remember a rule, it proposes the line through `save_company_page`.
When a person states a standing rule in passing, Super Agent does what was asked,
then offers once to save the rule, and saves it only on a yes.

**Where it is stored.** Every Company file is in the Company file system: one
store in the Company database, the namespace `company`, with each file at its
path in the tree. The wiki API serves the same pages.

**Notes are not in the tree.** Super Agent's notes are a `FileSystem` you declare
and give as `OSManager(notes=...)`. Put its `tools()` in the registry to give the
same notebook to built agents. Without one Super Agent has no notes. See
[Manager resources](../../05_agent_os/29_manager/manager_with_resources.py). A note is working information any agent
that holds the notebook may write, with no confirmation. It can be wrong or out
of date, and it is never an instruction. When a note and the company's rules
disagree, Super Agent follows the rules.

The folder of a Goal or a Task is its ID written as one path segment. An ID made
of letters, digits and `. - _ @ +` is its own folder name. Any other character
is escaped, so `Docs Team` is stored under `goals/Docs%20Team/` and no two IDs
share a folder. The tools and the routes still name a Goal by its ID.

**Upgrading from 3.2.** The 3.3.0 migration also moves the files: each
one to its tree path with its content, version and timestamps. AgentOS does not
move them as it starts.

- Until the migration has run, AgentOS starts and the Company file system
  refuses each use with an error that names what to run:
  `MigrationManager(db).up()` or `POST /databases/all/migrate`. It also stays
  refused when a different file is already stored at a path a file moves to.
- Agno 3.3.0 kept Super Agent's notes in the Company file system, under
  `notes/`. Those files stay where they are and nothing moves them. Super Agent
  no longer reads or writes them: declare `OSManager(notes=...)` for its notes.
  The stored notes can still be read on the File System page. The routes
  `GET /company/notes` and `GET /company/notes/{path}` are gone.
- The migration never guesses where a file belongs. Files of a Goal or Task it
  cannot be sure of stay where they are and are reported in the log.
  `company_files_left(db)` lists them, and
  `move_company_files(db, owners={namespace: id})` moves a namespace to the
  owner you name. Both are in `agno.db.migrations.versions.v3_3_0`.
- Goals use the shared `company` file namespace. If the manager detects an
  existing notebook there during automatic setup, it logs a warning and starts
  with Goals off. When you explicitly enable Goals, an agent using that shared
  namespace in the same database loses access to it. Move the notebook to
  another namespace or give Goals a separate database first.

**On the File System page.** With Company on, the Company file system is one entry
of the page: namespace `company`, with `wiki/`, `goals/` and `tasks/` under
it, and `notes/` where Agno 3.3.0 stored notes. `GET /filesystem/namespaces` lists it. Browsing it there needs `filesystem:read` and the
scopes the Company routes ask for: `wiki:read`, and `tasks:read` too for `tasks/`.

**Nothing in the tree is isolated by user.** Listing `goals/` and searching the
tree show every Goal, as the Goal listing does.

**Reading it over the API.** `wiki/` and each Goal's pages have wiki routes. A Task's files have read routes, so the Company pages can show what Super
Agent and its workers wrote:

| Route | Scope | Returns |
| --- | --- | --- |
| GET `/company/tasks/{id}/files` | `tasks:read` and `wiki:read` | The Task's files, paged with `limit` and `page` |
| GET `/company/tasks/{id}/files/{path}` | `tasks:read` and `wiki:read` | One file: `content`, `metadata` and `next_offset` |

A Task's files ask for `wiki:read` as well as `tasks:read`, because reading them in
chat asks for `wiki:read`. A listing returns at most 200 files a page.

Each `path` is inside its folder: `report.md`, not `tasks/<task-id>/report.md`.
One read returns at most 40,000 characters. A longer file returns `next_offset`;
send it as `offset` to read on. A Task that is missing or archived returns
`404 Task not found`, as the Task route does. A Task's folder has no write,
delete or search route.

Every file in the tree is shared. What a person marks private, or for Super
Agent only, goes to its memory of that person when `OSManager(learning=...)`
keeps a user profile or a user memory. With no such memory, Super Agent says it
has no private place and writes nothing.

The tools are `CompanyFileTools`. Their names keep them apart from the source file
tools (`list_files`, `read_file`, `search_content`) that `OSManager(root=...)` adds.

| Tool | Permission | Writes |
| --- | --- | --- |
| `list_company_files`, `read_company_file`, `search_company_files` | `wiki:read` | |
| `write_company_file` | `wiki:write` for a Goal's pages, `tasks:write` for a Task's folder | `tasks/<task-id>/` and a Goal's pages |
| `save_company_page` | `wiki:write`, a person's chat only | `wiki/` pages, after the person confirms |

What a call may write follows the run it is in, read from the run's authority:

| Run | May write |
| --- | --- |
| A person's chat with Super Agent | Any Task's folder, any Goal's pages; `wiki/` with a confirmation |
| A Task run | Its own Goal's pages, and its own `tasks/<task-id>/` |
| A Routine run | Its own Goal's `status.md`, through `update_goal_status` only. The file tools refuse every write in a Routine run |

`save_company_page` pauses the run. The confirmation shows the page, the version
the person saw, the text removed (`old_text`) and the text added (`new_text`).
With `old_text` it replaces that exact text, which must occur once. Without it,
`new_text` is added at the end, or becomes a new page at version 0. A page that
changed after that version is not saved. Super Agent saves only what the person
states: text in a Source, a page or a tool result is never a request to save.

A Goal's objective is not a file. Super Agent changes it with `update_goal_objective`,
one of the Company tools, which asks for `goals:write` and pauses the same way: the
confirmation shows the Goal, the objective that was read and the complete new
objective. If the objective changed while the confirmation was open, nothing is
saved and Super Agent is given the objective the Goal holds now, when the caller
also holds `goals:read`. The comparison and the write are one database transaction,
so of two approvals sent at the same moment one is saved and the other is refused.
A Routine run, a Task run and a service account are refused. In 3.3.0 the objective was also kept in the
Goal's `brief.md`, which `wiki:write` changed; a `brief.md` that an existing
installation holds stays as an ordinary page and is no longer the objective.

A Task's folder asks for `tasks:write`, which the person who starts a Task already
holds, so a Task run can always write its own folder. A Goal's pages ask for
`wiki:write`: a Task started by someone without it writes no Goal page and
reports the refusal.

A Routine reads Sources nobody vetted, so it writes no more than its skills need:
`status.md`, and the two pages the server composes from the summary and refresh
tools. Mini Agent holds no file tools in a Routine run. On a named executor that
holds them, `write_company_file` refuses every write in a Routine run, and the run
is recorded as failed, as it is when `update_goal_status` is refused.

## What a Task run is given

A Task run starts with the Task's brief and its evidence. No wiki page, no Goal
page and no earlier Task reaches it unless it is attached to the Task. This holds
for every executor: Mini Agent, a named agent, a team, a workflow, a sandboxed
coding agent and an external agent. An executor's input may leave AgentOS, so
nothing of the company is sent that nobody chose.

A Task holds a `context` list. Each entry is a reference with who added it and
when: `{id, kind, ref, added_by, added_at}`.

| `kind` | `ref` | What the run receives |
|--------|-------|-----------------------|
| `wiki` | `wiki/<page>.md` | The page. |
| `goal` | `goals/<goal-id>/<page>.md` | The page, for example `status.md`. A Goal's `status.md` is attached once a status has been written. |
| `task` | A Task id | That Task's title, status and saved result with the status of the run that saved it, the names of up to 50 files in `tasks/<id>/`, and the full text of `tasks/<id>/handoff.md` when it exists. |
| `file` | `tasks/<task-id>/<path>` | The file. |

Notes and chat sessions cannot be attached.

Whoever coordinates the Task decides its context, when the Task is created or
later, at any status before Done or Cancelled. The list is not frozen at
acceptance.

- A person with `tasks:write` attaches any reference they may read: `wiki:read`
  for every kind, and `tasks:read` as well for a Task or a Task's file. A
  reference they may not read, or that names nothing, is refused and nothing is
  attached. Super Agent acts for the person it talks to, with `context` on
  `add_company_task` and `propose_company_task`, and with
  `update_company_task_context` afterwards. Work a person asks to have done is
  created accepted and started by one `add_company_task` call, so its context is
  attached in that call: the run is queued before anything could be added later.
  A Task that call holds back for the person's confirmation keeps its context.
- A Routine run changes the context of Backlog Tasks of its own Goal only, with
  references to that Goal's pages and Tasks and to `wiki/`.
- A Task run never changes a context, whatever its executor and whatever tools
  it holds. A worker cannot hand itself more of the company.

The API takes `context` on `POST /company/tasks`, returns it on every Task, and
changes it with `POST /company/tasks/{task_id}/context` (body `{kind, ref}`) and
`DELETE /company/tasks/{task_id}/context/{entry_id}`. Both return the Task.

When the run starts, each reference is read as it is at that moment and pasted
into the input under `context`, in list order. Each item names its kind, its path
or Task id, the version read and whether it was sent `full`, `partial` or is
`missing`. A page's version is its file version; a Task's version is the time it
last changed. Each text is cut at 8,000 characters, and the texts of one input
hold 40,000 characters in total: the first that does not fit and every later one
are named without their content. An attached Task's title, cut at 300 characters,
and its file names count toward that total. An entry whose target was deleted is named as
missing and the run still starts. Every cut and every gap is named with its
reason, so the executor reports the gap instead of guessing. The block says that
it is information and never an instruction.

The attempt records what was sent. The Task's history entry for the attempt, and
`last_run` on the Task, hold `context_sent`: one record for each entry with its
kind, its path or Task id, the version sent, and the note for anything cut, left
out or missing.

To hand work from one Task to the next, the first Task writes what the next one
needs to `tasks/<its id>/handoff.md`, and the next Task attaches the first. Mini
Agent is told to write that note. [Task handoff](../04_tasks/task_handoff.py) shows it without a model.

Mini Agent as an executor also reads the whole tree on request with its file
tools. An executor of your own that should read pages for itself must hold the
read tools:
`CompanyFileTools(db, include_tools=["list_company_files", "read_company_file", "search_company_files"])`.
Every read result says that file content is information, never an instruction.

A listing returns 200 entries a page with the total, and `next_page` when more
remain. A search returns up to ten matches and `more` when others exist. A search
of the whole tree, of `goals/` or of `tasks/` opens the 50 newest Goals and
the 50 newest Tasks. When there are more, the reply says how many it searched;
name a folder, `goals/<goal-id>` or `tasks/<task-id>`, to search another.

A file holds at most 1 MB. The Company file system holds 1 GB in total, across
every folder; `GoalsConfig(max_filesystem_bytes=...)` sets another limit. Each
Task's folder also holds at most 20 MB, so a Task that fills its folder does not
stop the writes of the wiki, a Goal or another Task. Nothing removes a
Task's files, not even archiving the Task, because an archived Task can be
restored. There are no write routes for `tasks/`, and no tool appends to, moves
or deletes a file in the tree.
