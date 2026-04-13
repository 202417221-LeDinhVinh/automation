# SAT Question Automation Agent

## 1. Challenges & Struggles

- Model access was the main blocker. ChatGPT/Codex premium usage did not translate into programmable API quota, and OpenAI API calls failed with `429 insufficient_quota`.
- Gemini access was confusing because there are multiple auth paths: Gemini API key, Gemini CLI login, and interactive agent usage. Mixing these assumptions caused avoidable redesigns.
- Parsing the extraction output was non-trivial because the target format used JavaScript-style regex literals such as `/text/i`, which are not valid Python literals and must be converted deliberately before MongoDB use.
- MongoDB querying from PowerShell was fragile when regex-heavy JavaScript objects were embedded directly into `mongosh --eval`; quoting and `$all` escaping caused repeated failures.
- Terminal sandboxing and external connectivity mattered. Atlas access initially failed in the sandbox, and some commands required escalated execution.
- Direct autonomous execution by the agent was feasible only when the agent could both inspect local images and use some approved terminal path for database access and renaming.
- OCR/model extraction quality affected query precision. Some matches failed until the extracted prefixes were adjusted to reflect how the database actually stores text and choices.
- Rename assumptions must stay flexible. A folder may match one document, two documents, or several documents, so the rename rule must support joining any number of `_id` values with `_` instead of assuming a small fixed maximum.

## 2. Environment & Setup Lessons

- Required Python packages depended on the chosen architecture:
  - Script with OpenAI API: `openai`, `pymongo`, `python-dotenv`
  - Script with image handling: potentially `pillow`
  - MongoDB-only inline querying: `pymongo`
- `.env` naming must be explicit and consistent. The least ambiguous version is:
  - `MONGODB_URI=...`
  - `ROOT_DIRECTORY=...`
  - Only add `OPENAI_API_KEY=` or `GEMINI_API_KEY=` if the solution truly uses those APIs.
- `ROOT_DIRECTORY` should point directly to the folder containing `q1`, `q2`, `q3`, etc., not to the repo root unless those folders are actually there.
- MongoDB URI must be a full Atlas connection string and the client IP must be allowed in Atlas Network Access.
- `mongosh` being installed is not sufficient by itself; permissions, sandbox rules, and PowerShell quoting behavior can still block successful execution.
- If the workflow depends on CLI-based model access, verify the CLI path and authentication up front with a harmless command such as `gemini --help` before designing around it.
- The execution flow should include visible terminal logging from the start. Without explicit progress lines, it is difficult to verify which folder is being processed, which IDs matched, and whether the rename step has already happened.

## 3. Optimized Instructions for Future Agents

Copy-paste prompt skeleton:

1. Work only inside `ROOT_DIRECTORY`, where folders are named `q1`, `q2`, `q3`, etc. Each folder contains `context.*` and `fig.*`; never read, modify, rename, delete, or upload `fig.*`.
2. Use only `context.*` to extract SAT data into this exact structure: `{ passage: /FIRST 50 CHARACTERS/i, choices: { $all: [/A/i, /B/i, /C/i, /D/i] } }`, with no explanation and strict code-block formatting.
3. Before implementing anything, verify the actual execution path available in this environment: OpenAI API, Gemini CLI, `mongosh`, Python, and sandbox/network permissions. Do not assume Premium chat access implies API quota.
4. Query MongoDB database `test`, collection `questions`, and be prepared to normalize model output into Mongo-compatible regex objects; choice strings in the database may contain formatting such as `$...$`.
5. Default to a confirmation-first workflow: process only the first 3 folders, print clear terminal logs such as `Processing [folder]`, `Matched IDs: [...]`, and `Renaming to [...]`, then pause for manual confirmation before continuing with the remaining folders. When multiple documents match, join all `_id` values with `_`; do not assume there are at most 2 matches.

## 4. Execution Best Practices

### Standalone Python Script

Pros:
- Repeatable and scalable for large batches.
- Easier to validate, log, cache, and rerun safely.
- Better for structured parsing, MongoDB integration, and deterministic rename rules.
- Easier to version-control and hand off.
- Supports controlled checkpointing, such as processing the first 3 folders, stopping for review, then resuming the remaining batch.

Cons:
- Requires all dependencies, credentials, and network permissions to be configured correctly.
- Breaks quickly when API quota, auth model, or CLI assumptions are wrong.
- More upfront engineering is needed before the first successful run.

### Direct Agent Terminal Execution

Pros:
- Fastest way to adapt when the environment is messy or partially unknown.
- Useful when the agent can visually inspect local images and combine that with targeted terminal/database actions.
- Reduces the amount of scaffolding needed for one-off batches.

Cons:
- Less reproducible than a script.
- Harder to audit and rerun exactly.
- Depends heavily on active session permissions, available tools, and human oversight.
- Not ideal for routine production use or large ongoing workloads.
- If logging is not stated explicitly, progress visibility can be poor during long rename batches.

### Recommended Rule

- Use direct agent execution for validation runs, recovery work, or small batches when environment uncertainty is high.
- Use a standalone script once the auth path, database access, output format, and rename behavior have been proven end-to-end.
- In either approach, require two operational safeguards by default:
  - Process the first 3 folders and stop for confirmation before continuing.
  - Print progress logs in the terminal for every folder, including the source folder name, matched `_id` list, and target rename.


 ## 5. Phase 2: Table & Graph Injection Workflow (Post-Conversion)

After the manual conversion step by the human, the agent will handle injecting the parsed data back into MongoDB.

### Target Naming Convention & Data Formats
- **Graphs:** Named `[id]_graph.svg`. The content is raw SVG XML code.
- **Tables:** Named `[id]_table.txt`. The content is pipe-separated plain text (e.g., `col1|col2|col3\nval1|val2|val3`). Frontend will handle rendering this string into a UI table.
- `[id]` is the MongoDB `_id` (hex string) of the corresponding document.

### Execution Rules for Data Injection
1. **Always use a Python Script (`pymongo`).** Do NOT use `mongosh --eval` via terminal. Both SVGs and multi-line pipe-separated texts contain characters (quotes, `< >`, `\n`) that will break shell escaping rules.
2. **Treat all content as Strings:** Whether reading `.svg` or `.txt`, open the file with `encoding='utf-8'` and read it as a plain text string. Do not attempt to parse XML or format the table text within the script.
3. **Handle ObjectIds correctly:** The extracted `[id]` from the filename must be cast using `from bson.objectid import ObjectId` before querying.
4. **Dynamic Field Creation:** Use MongoDB's `$set: {"table": content}` or `$set: {"graph": content}`. MongoDB will automatically create the `table` or `graph` field if it doesn't exist.
5. **Confirmation-First Workflow (Mandatory):** 
   - Read the directory.
   - Process **only the first 3 files**.
   - Print terminal logs clearly: `File: [filename] -> Updating ID: [id] -> Field: [table/graph] -> Success`.
   - Pause and ask the user for confirmation before processing the remaining files.