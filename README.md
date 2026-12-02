# Do Counterexamples Help Language Models Repair Dafny Programs?

An ECE1724 F3 course project on using Dafny feedback to repair executable code and proof annotations. We compare five feedback conditions across six model configurations on the same 100 defects. A repair counts only if Dafny verifies it under the original contract and its output agrees with an independent oracle on every input in the case's finite domain.

## Formal results

Each score is the number of cases accepted on the **first repair attempt**, out of 100. The last column gives the change in percentage points when a native Dafny counterexample is added to standard diagnostics.

| Model configuration | Source only | Dafny example only | Diagnostics | Diagnostics + Dafny example | Self-generated example | Change from adding an example |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Gemma 4 12B IT](runs/formal-shared-task-v9/source-and-dafny/gemma/) | 37 | 49 | 58 | 62 | 52 | +4 |
| [Granite 4.2 8B, low thinking](runs/formal-shared-task-v9/source-and-dafny/granite-low/) | 36 | 44 | 78 | 70 | 31 | −8 |
| [Granite 4.2 8B, thinking off](runs/formal-shared-task-v9/source-and-dafny/granite-off/) | 36 | 38 | 5 | 1 | 31 | −4 |
| [DeepSeek Flash](runs/formal-shared-task-v9/source-and-dafny/deepseek/) | 92 | 95 | 98 | 100 | 96 | +2 |
| [Qwen3.5-9B](runs/formal-shared-task-v9/source-and-dafny/qwen35/) | 64 | 67 | 76 | 73 | 74 | −3 |
| [Qwen3.8-27B](runs/formal-shared-task-v9/source-and-dafny/qwen38/) | 97 | 96 | 100 | 98 | 85 | −2 |

In the matched diagnostic pair, adding a counterexample helped two configurations and hurt four. The change ranged from −8 to +4 percentage points. Across the recorded protocols, standard diagnostics scored above both source only and standalone Dafny examples in five of six configurations. Granite with thinking off had frequent unusable first replies. After a second attempt it reached 84 accepted repairs with diagnostics and 83 with diagnostics plus an example.

### Where the results come from

- **1,200 v9 trials.** Source only and Dafny example only use the [shared-task v9 batch](runs/formal-shared-task-v9/source-and-dafny/), with the English task description in both prompts. Model-call limits stay fixed. The Qwen3.8 example-only prompt also retains an archived reminder about the output limit. The model links above open the v9 protocols, logs, summaries, and charts.
- **1,800 archived trials.** Diagnostics, diagnostics plus a Dafny example, and self-generated examples come from the configurations mapped in [`evaluation.py`](evaluation.py). The two diagnostic conditions use the same benchmark, model settings, repair prompt, and per-case budget within each archived configuration.
- **Self-generated examples.** The archived workflow makes a separate proposal call and omits the English task description used by the v9 source baseline. Its scores against that baseline describe the two workflows as run. The difference can't be attributed to the example alone.

These results cover single-expression mutations in short Dafny methods. Each formal method contributes four related cases. The experiment uses a 1,200-token cap **per model call**, so the proposal-and-repair workflow has two separately capped calls.

## Benchmark and repair procedure

| Suite | Base methods | Code defects | Proof defects | Total |
| --- | ---: | ---: | ---: | ---: |
| Pilot | 4 | 4 | 4 | 8 |
| Formal | 25 | 50 | 50 | 100 |

The formal suite includes 21 original teaching methods and four adapted from DafnyBench. Each method contributes two executable expression mutations and two mutations to assertions or loop invariants. Each reference verified and agreed with the oracle. Each mutant failed verification and met the benchmark's single-expression and behavior checks. [DafnyBench paper](https://openreview.net/forum?id=yBgTVWccIx) · [Upstream license](third_party/DafnyBench-LICENSE.txt)

All 50 formal code defects produced an incorrect output when the input from Dafny's potential counterexample was replayed. All 50 formal proof defects produced the expected output on replay. A potential counterexample for a proof defect can describe an intermediate state allowed by an invariant. [Formal audit](results/formal-audit.json) · [Pilot audit](results/pilot-audit.json)

The model sees the numbered method, its contract, and the editable lines. It returns a JSON map from line numbers to replacement expressions. The runner applies valid edits, checks the candidate with Dafny, and replays the case's finite input domain against the oracle. Task and grading data are stored separately, keeping the expected outputs and injected fault location out of the repair prompt.

| Condition | Feedback supplied to the model | Repair budget |
| --- | --- | --- |
| Source only | Source, contract, editable lines, and the task description in v9 | One repair |
| Dafny example only | Source context with Dafny's potential counterexample when available | Two or three repairs |
| Diagnostics | Source context and standard Dafny verification errors | Two or three repairs |
| Diagnostics + Dafny example | Standard diagnostics with the extracted potential counterexample when available | Two or three repairs |
| Self-generated example | Source context with an unverified example proposed by the same model in a separate call | One proposal and one repair |

The verifier-feedback conditions allow up to two repair attempts for DeepSeek and three for the local configurations. The main table uses the first attempt so every condition has one scored repair submission. The trial logs retain subsequent attempts, token usage where reported, and end-to-end time, including verification, counterexample extraction, and replay.

## Gemma diagnostic cue study

A separate 20-case study samples one defect from each of 20 base methods, with ten code and ten proof defects. Gemma 4 12B IT had one repair attempt per condition. Source only accepted 8/20, a reported line number accepted 5/20, a verifier failure category accepted 5/20, and the source line quoted by Dafny accepted 7/20. This study used a 128-token reasoning budget within the 1,200-token completion cap. [Study design](ablations/README.md) · [Saved results](runs/gemma-temp0-default-sampling/ablation-gemma-4-12b-it-UD-Q3_K_XL-ltc-v1/summary.json)

## Reproduce the analysis

Run the commands from the repository root with Python 3.10 or newer.

### Read the recorded trials

```sh
python evaluation.py --batch source-and-dafny
python evaluation.py
```

The first command reads the v9 source-only and standalone Dafny-example columns. The second reads the earlier archive. To reproduce the main table above, take the first two score columns from the v9 output and the three remaining score columns from the archive output. Both commands report first-attempt acceptance, fault-line precision and recall, and results by defect type. Add `--format latex --output tables.tex` to export either set of tables as LaTeX.

To regenerate the summary and chart for one run, use `summarize`. It writes `summary.json` and `report.html` into the run directory. You can open the HTML in a browser from a local checkout.

```sh
python -m repairlab summarize runs/formal-shared-task-v9/source-and-dafny/qwen35
```

### Check the benchmark locally

Install [Dafny 4.11.0](https://github.com/dafny-lang/dafny/releases/tag/v4.11.0) and add it to your `PATH` or set `DAFNY_PATH` to the executable.

```sh
python -m unittest discover -s tests -v
python -m repairlab show pilot-001
python -m repairlab audit --suite pilot --out runs/local-audit/pilot.json
python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/reference-demo --demo
```

The demo uses the reference expressions to exercise grading without model inference. The saved results can be analyzed with Python alone.

### Start a fresh model run

```sh
python rerun_formal.py source-and-dafny --dry-run
python rerun_formal.py source-and-dafny --models qwen35 --output-root runs/local-v9
```

Omit `--models` to run all six configurations sequentially. The v9 runner downloads and validates the pinned GGUF weights as needed. The local Qwen configurations use llama.cpp b12359 with a 4,096-token context. Gemma and Granite use b12849 with an 8,192-token context. Set `LLAMA_SERVER_B12359` or `LLAMA_SERVER_B12849` to the matching executable, or put that build on your `PATH`. On Windows the runner can fetch the pinned b12359 Vulkan build. Model revisions and file hashes are recorded in [`download_models.py`](download_models.py).

For DeepSeek, add `REPAIR_API_BASE=https://api.deepseek.com` and your own `REPAIR_API_KEY` to a local `.env` file or export the two variables in your shell. Use `--models deepseek` to run just the hosted configuration.

The runner also supports `python rerun_formal.py self-generated --dry-run` to preview the v9 self-generated follow-up. The scores in the main table use the archived self-generated runs. Rerun the same command with the same output directory to resume an interrupted run.

To repeat the Gemma cue study at temperature zero with a compatible b12849 server, set `LLAMA_SERVER` or provide `--server`.

```sh
python run-local-model.py gemma --greedy --ablation --output-root runs/local-ablation
```

## Repository layout

| Path | Contents |
| --- | --- |
| [`benchmark/`](benchmark/) | Pilot and formal task data and separate grading files |
| [`repairlab/`](repairlab/) | Benchmark construction, verification, replay, repair loop, and reporting |
| [`results/`](results/) | Benchmark audits |
| [`runs/`](runs/) | Recorded trials with their protocols, summaries, and charts |
| [`ablations/`](ablations/) | Gemma diagnostic cue study |
| [`evaluation.py`](evaluation.py) | Table generation from saved logs |
| [`rerun_formal.py`](rerun_formal.py) | v9 formal batch runner |
| [`tests/`](tests/) | Tests for edit restrictions, feedback behavior, and cue selection |
