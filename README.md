# Natural Language to SQL Assistant: Querying Databases with LLMs

Master's Data Science final project | Category 4 | Northwind / SQLite / Qwen2.5-Coder / VS Code

## Start here (Windows)

1. Extract the ZIP completely. Open the extracted `NL2SQL_VSCode` folder in VS Code (File > Open Folder). Do not run it inside the ZIP.
2. Run `CHECK_HARDWARE.bat` to see total/free RAM, CPU, GPU and free C: disk. Default model is `qwen2.5-coder:7b` (Ollama's quantized package, approximately 4.7 GB download). Prefer 16 GB RAM or more, with other programs closed, and 15 GB free storage. CPU inference may be slow. On a memory-constrained 8 GB laptop, you can choose `qwen2.5-coder:3b` (approximately 1.9 GB download) by editing the `model` value in `config.json` before setup. This is a different model and needs its own evaluation. Neither size is guaranteed to fit every machine. Do not run both simultaneously. The 4,096-token context is intentionally limited to reduce memory use.
3. Install Ollama for Windows: https://ollama.com/download/windows (Windows 10 22H2 or newer according to Ollama). Open it from the Start menu and leave it running. Restart VS Code after installing. Python 3.12 (recommended) or 3.13 must already be installed; https://www.python.org/downloads/ if needed. No paid API or API key is required.
4. In VS Code select Terminal > New Terminal. With the project folder open, run ` .\SETUP.bat ` (without the backticks/spaces). It creates a private `.venv`, installs the UI libraries, downloads Northwind, verifies its discount range and schema, checks Ollama, automatically pulls the configured Qwen model if missing, and runs the isolated test suite. Downloads need internet. Wait until the terminal says setup successful; errors are printed rather than hidden. No manual activation is required.
5. Run ` .\START_APP.bat `. It opens Streamlit in a browser at http://localhost:8501 (or follow the URL printed in the terminal). Select an example or type a question, then click Run analysis. Use Ctrl+C in the terminal to stop the application. Local-only server, no public sharing.
6. After checking the live demo, stop Streamlit and run ` .\RUN_EVALUATION.bat `. This runs 16 deterministic validation checks and 14 language-model questions with automatic result comparison, saves actual SQL, expected results, answers, timing and metrics in a timestamped subfolder of `results/`. Use ` .\RUN_EVALUATION.bat --limit 2 ` for a smoke test first if desired. Use ` .\RUN_EVALUATION.bat --security-only ` for deterministic tests only, or `--no-explanations` for a separate SQL-only experiment (not the full system evaluation). The full run can be slow on CPU. Partial outputs are saved after each case. Open `metrics.json` and `evaluation_results.csv` when finished.

You can close VS Code and reopen later. The `.venv`, database, model cache and saved results persist on disk. Run setup only when needed. The model stays loaded for 10 minutes after a request; `ollama stop qwen2.5-coder:7b` releases it (use the configured tag if different). No need to rerun everything on restart.

### If something fails

- `py` missing: install Python 3.12 and the Windows launcher, then restart VS Code.
- Ollama connection refused: open the Ollama app. In a separate terminal, `ollama list` should work. If no app/server is running, `ollama serve` can start it; do not start a second server if the port is already in use.
- Model missing: run `ollama pull qwen2.5-coder:7b` (or your chosen tag), then rerun setup.
- Slow inference / out of memory: close other apps; check `ollama ps`; choose the 3B tag in `config.json` if needed and run setup again. Record the actual model tag. Do not combine results from different configurations.
- Database download blocked: download the upstream database from https://github.com/jpwhite3/northwind-SQLite3/blob/main/dist/northwind.db via its download button, then put it at `data/northwind.db`. Or use your original Colab `northwind.db` (preferred for cross-run comparison). Rerun setup. No substitute synthetic database is used by the app.
- `setconfig` or SQLite configuration error: use an official Python 3.12/3.13 build with SQLite DQS configuration support. The application fails closed rather than disabling safeguards.
- UI error: read the VS Code terminal. For a port conflict, run `.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8502 --server.address 127.0.0.1`.

## What each file does

| File | Purpose |
|---|---|
| `app.py` | Streamlit UI: question, SQL, answer, actual results and latency |
| `database.py` | Download, schema extraction, SQLite query preparation and authorizer, safe execution |
| `llm.py` | Local Ollama API, model configuration |
| `assistant.py` | Prompting, one controlled retry, grounded response generation |
| `evaluate.py` | Validation tests and held-out question evaluation |
| `evaluation_cases.json` | Questions and reference SQL or expected rejection |
| `tests/test_system.py` | Independent fixture tests with scripted model responses |
| `setup_project.py` | Initial dataset and model checks |
| `config.json` | Selected model, context, timeouts and row cap |
| `requirements.txt` | Python dependencies |

## Architecture and project scope

```mermaid
flowchart TD
    A[Streamlit: user question] --> B[Qwen: schema-aware SQL generation]
    S[SQLite schema and business definitions] --> B
    B --> C[SQLite compiler and authorization]
    C -->|Read-only accepted| D[SQLite: execute query]
    C -->|Recoverable syntax or schema error| E[Qwen: one repair attempt]
    E --> C
    C -->|Unsafe or unrecoverable| F[Show rejection or error]
    D --> G[Actual rows: limited evidence]
    G --> H[Qwen: explain result]
    H --> I[SQL, rows and natural-language answer]
```

Schema is dynamically extracted for eight core tables; large binary fields are excluded. Other Northwind tables and recursive SQL are outside the project scope. The default revenue definition is net sales after discounts; no currency is assumed. The validation approach differs from the earlier Colab prototype: SQLite's own parser and semantic compiler (`EXPLAIN QUERY PLAN`) replace SQLGlot as the validation layer, avoiding an extra dependency. The single-query API and SQLite authorizer deny writes, other database access, nonapproved functions and disallowed columns. Query-only mode and a read-only file connection are additional safeguards. SQLite's double-quoted string fallback is disabled to detect invented quoted columns. One correction is allowed only for schema/syntax errors. A five-second approximate SQLite execution deadline, size limits and 500-row result cap reduce resource use. These are not a general-purpose sandbox or a guarantee of correct answers. Valid SQL can produce an incorrect answer. The explanation is based on a limited sample; the UI shows actual returned rows. The model can still hallucinate. Use only the public sample dataset, not private records.

## Evaluation and evidence for the paper

- The runner checks 14 questions: ten answerable questions and four unavailable, ambiguous, unsafe or prompt-injection questions. It compares complete result rows with independently written reference queries (column position must match; aliases are ignored; row order matters only for explicit ranking). Numeric comparisons round to five decimal places. If the task is a rejection, its expected status is checked; blocking an unsafe query is also accepted. The model isn't given reference SQL.
- The deterministic security suite has 16 checks. The included unittest suite additionally exercises recovery and explanations with scripted model responses on a small synthetic fixture. These are **not** real model accuracy results.
- `metrics.json` reports execution accuracy among answerable questions, execution success, schema errors, unsafe-request handling, recovery outcomes and latency. Empty denominators are null. If the model fails or a reference query is invalid, the runner stops instead of fabricating results. Partial runs are identified. For final reporting use a full suite and check all reference queries and failures.
- Manually review the natural-language answers against actual rows in `result_details.jsonl`. Mark `explanation_human_review` in the CSV as correct / incorrect / partial or not applicable, and record why. Compute explanation correctness only over reviewed eligible explanations. Do not call successful execution proof of semantic correctness.
- Retain earlier Colab experiments as development evidence but do not combine their metrics with this Ollama run. The quantization/backend differs and the upstream database might change. `metadata.json` records model details, settings, database hash and counts. `database_metadata.json` records the dataset from setup.
- For the final paper, use actual measured data; include at least one failure and its cause, privacy/security limitations, and an architecture diagram. The professor also requires presentation slides and source submission. Those are separate deliverables; this package is the implementation and its reproducibility documentation, not a finished research paper or slides.

## Source and references

- Northwind SQLite conversion: https://github.com/jpwhite3/northwind-SQLite3 (upstream sample dataset; repository license and source at that URL).
- Qwen model card: https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct
- Ollama model tags: https://ollama.com/library/qwen2.5-coder
- Ollama Windows: https://docs.ollama.com/windows
- Ollama API: https://docs.ollama.com/api/chat
- Python SQLite API: https://docs.python.org/3/library/sqlite3.html
- SQLite authorizer: https://sqlite.org/c3ref/set_authorizer.html
- Streamlit: https://docs.streamlit.io/

For a submission ZIP, include source files, README, config, evaluation questions and actual results, but not `.venv`, model weights, API keys or credentials. Include the database source instructions; if you include the database itself, retain upstream license/attribution. No model weights or Northwind binary are bundled in this starter ZIP; setup downloads them. Network access and Windows hardware were unavailable in the packaging environment; live Ollama, actual Northwind and Streamlit were not end-to-end tested here.
