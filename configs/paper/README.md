# Reproduce the five experiment tables

From a clean checkout, run the following with Python 3.10+.

~~~sh
python3 scripts/paper_experiments.py
~~~

Open `runs/paper-experiments.html`. This offline command uses only the standard library, the paper's reported 3 × 3 table, and archived measurements. Section 1 retains the published peak for each released Qwen3-4B Sol-C result. The second 4B row and the Qwen3-8B and Llama-3.1-8B-Instruct rows are reserved for new, independently validation-selected measurements. All scores use native strict success, including full purchase success on WebShop.

## Rerun a model

Install the repository's experiment dependencies (`python -m pip install -e evolution` and Node.js/npm), configure the native environments and model endpoints, then choose one mode.

* **Replay the published 4B programs.** Run `python3 scripts/paper_experiments.py --replay-release runs/retest`. The launcher initializes the frozen profiles, installs the harness runtime, runs their official test manifests and adds a new replay row to the report. It resumes existing measurements. For one environment, add e.g. `--domains webshop`. The release provides ALFWorld, DBBench and WebShop programs. OS narrow has public task IDs and paper results only.
* **Complete a new three-solver leaderboard from sealed programs.** Run `python3 scripts/paper_experiments.py --study studies.json --evaluate`. The index is a JSON object with a `workspaces` array of paths relative to the index, one native Sol-C search workspace per solver/domain. An index can contain all twelve workspaces. Use a separate index per independent search seed. Run without `--evaluate` to import existing rows without making model calls. The three solvers are Qwen3-4B-Instruct-2507, Qwen3-8B and Llama-3.1-8B-Instruct (vendor prefixes accepted). The experiment machine must have access to the solver and the same native benchmark runner used during that search. Each workspace supplies its own endpoint settings.
* **Read a historical comparison.** Section 3 is the published table, transcribed from the paper, independently of later search archives. Section 4 distinguishes three estimates: best observed test-curve point, published headline (including separate frozen retests) and the last training-retained program. A missing held-out validation measurement remains missing. New searches choose among R0 and the last two retained programs using the validation split, then freeze the winner before the final test. Later diagnostic checkpoint probes must be logged separately from selection.

For example, an index containing two existing workspaces can be written as follows. Paths refer to the actual searches you ran. The reporter reads their config, seal, validation-selection record and per-episode test rows.

~~~json
{"workspaces":["study/qwen3-8b/dbbench-sol","study/llama-3.1-8b/webshop-sol"]}
~~~

For the historical frozen profiles inspect `configs/frozen/<domain>/experiment.yaml`. Set the endpoint and environment variables referenced there before evaluating. ALFWorld requires its game data, WebShop a running compatible service, DBBench its database/data and tokenizer/transport service, and OS its fixtures and container runtime. Optional `HOOK_ASSETS_<DOMAIN>` points to an assets root with the subdirectories expected by the native runner. Keep API keys in the process environment. Use separate output directories when changing endpoints or model settings. The report and plot bundle can be regenerated on a laptop without those services.

## Budget and Pareto input

Pass `--costs costs.csv` for a measured comparison. The header is:

~~~csv
method,solver,domain,protocol,budget_group,usd,tokens,success_pct
~~~

Use one row per method in a matched cohort (fixed seeds or the same seed aggregate). Use a single budget-group ID only for arms with the same proposal, task-execution and validation allowances, starting condition, split, retries policy and price basis. Count solver and improver prompt/completion tokens and charges including retries; store the underlying per-role usage, wall time and pricing date separately. Report deployment-only retests separately. For each group the command computes two non-dominated sets, minimizing USD or tokens while maximizing success. Never substitute zero for unobserved usage.
