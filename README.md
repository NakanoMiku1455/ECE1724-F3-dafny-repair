# Do Counterexamples Help Language Models Repair Dafny Programs?

An ECE1724 F3 course project on using Dafny feedback to repair executable code and proof annotations. We compare five feedback conditions across six model configurations on the same 100 defects. A repair counts only if Dafny verifies it under the original contract and its output agrees with an independent oracle on every input in the case's finite domain.

[Prompts](#prompts) · [Worked examples](#worked-examples) · [Formal results](#formal-results) · [Reproduction](#reproduce-the-analysis)

## Prompts

A repair request contains the numbered Dafny method, its contract, and the lines the model can edit. Where supplied, an English task description appears above the source. The system prompt asks for one JSON object with an `edits` map from line numbers to replacement expressions. The contract and all text outside those expressions are fixed. The expected outputs, reference implementation, defect type, and injected fault line stay in the grader.

| Condition | ID in `runs.jsonl` | What the model receives in addition to the numbered method and edit list | Calls per case |
| --- | --- | --- | --- |
| Source only | `source_only` | English task description in the v9 run | One repair |
| Dafny example only | `counterexample_only` | English task description in v9 and Dafny's potential counterexample, framed as an expert-provided example when available | Up to two or three repairs |
| Diagnostics | `diagnostic` | English task description and Dafny's standard error output | Up to two or three repairs |
| Diagnostics + Dafny example | `counterexample` | The same diagnostic, followed by Dafny's potential counterexample when available | Up to two or three repairs |
| Self-generated example | `generated_counterexample` | A separate call asks the model for a witness. Its proposal is passed to the repair call with the label “Your proposed counterexample is unverified.” | One proposal and one repair |

The diagnostic pair shares the repair system prompt and retry budget. Verifier-feedback conditions allow up to two repair attempts for DeepSeek and three for the local models. Every call has a **1,200-token output cap**. The proposal and repair in the self-generated condition each have their own cap.

<details>
<summary>System prompts and log fields</summary>

The two diagnostic conditions begin with “Repair a small Dafny method. Use the verifier feedback.” The v9 source-only and Dafny-example-only conditions begin with “Repair the given Dafny method.” The archived self-generated repair call begins with “Modify the Dafny method so its proof verifies.” Each uses the same edit instructions.

The self-generated condition starts with this separate proposal prompt:

```text
Examine the numbered Dafny method and its specification. Propose a counterexample: give input values satisfying the preconditions, trace the code, and identify the first violated assertion, invariant, or postcondition. If the problem is a missing proof fact, give a state permitted by the proof assumptions and identify the obligation it fails. Distinguish an abstract proof state from a reachable execution. If you cannot find a witness, say so. Do not propose edits.
```

See the [prompt implementation](repairlab/experiment.py#L31-L44), the [v9 Qwen3.5 protocol](runs/formal-shared-task-v9/source-and-dafny/qwen35/protocol.json), and the [archived Qwen3.5 protocol](runs/formal-qwen35-9b-q3-1200t-3a-four-arms/protocol.json). In a trial row, `attempts[0].prompt` and `attempts[0].reply` hold the first repair request's user message and reply. For the self-generated condition, `generation.prompt` and `generation.reply` hold the proposal call's user message and reply.

</details>

## Worked examples

### Code defect in `OddSum1` (`formal-073`)

The method should return the sum of the first `n` odd numbers. The mutant adds an extra `+ 1` to the loop update at line 12. This is the complete user message from the [Qwen3.5 v9 source-only trial](runs/formal-shared-task-v9/source-and-dafny/qwen35/runs.jsonl#L17):

```text
Task: Sum n consecutive odd terms, starting at 1.
Editable lines: 5, 6, 8, 9, 12, 13, 15

1: method OddSum1(n: int) returns (r: int)
2:   requires 0 <= n <= 12
3:   ensures r == n * n + 0 * n
4: {
5:   var i := 0;
6:   r := 0;
7:   while i < n
8:     invariant 0 <= i <= n
9:     invariant r == i * i + 0 * i
10:     decreases n - i
11:   {
12:     r := (r + 2 * i + 1) + 1;
13:     i := i + 1;
14:   }
15:   r := r;
16: }
```

The same case appears in all five conditions below. Feedback is abbreviated here. The links open the recorded prompts and replies.

| Condition | Case-specific feedback | Recorded Qwen3.5 trial |
| --- | --- | --- |
| Source only | No feedback block | [v9 source only](runs/formal-shared-task-v9/source-and-dafny/qwen35/runs.jsonl#L17) |
| Dafny example only | Dafny's potential trace includes the assignment `assume 2 == n` | [v9 Dafny example only](runs/formal-shared-task-v9/source-and-dafny/qwen35/runs.jsonl#L106) |
| Diagnostics | `Candidate.dfy(9,16): Error: this invariant could not be proved to be maintained by the loop` | [Archived diagnostics](runs/formal-qwen35-9b-q3-1200t-3a-four-arms/runs.jsonl#L152) |
| Diagnostics + Dafny example | The same line-9 diagnostic and Dafny's potential trace for `n = 2` | [Archived combined feedback](runs/formal-qwen35-9b-q3-1200t-3a-four-arms/runs.jsonl#L280) |
| Self-generated example | The model proposed `n = 1` and traced the loop to `i = 1, r = 2`, which violates the invariant on line 9 | [Archived proposal and repair](runs/formal-qwen35-9b-q3-1200t-3a-four-arms/runs.jsonl#L104) |

Replaying Dafny's input `n = 2` gives output `6` from the mutant and expected output `4`. Qwen3.5 returned this accepted reply in the source-only trial:

```json
{"edits":{"12":"r := r + 2 * i + 1;"}}
```

The grader normalizes the assignment to its replacement expression, verifies the repaired method, and checks all 13 inputs from `0` through `12`. The injected change is on line 12, and Dafny's standard error points to the invariant on line 9.

### Proof defect in `OddSum1` (`formal-076`)

Here the loop invariant is weakened, so Dafny can consider a state with `n = 10`, `i = 10`, and `r = 101`. Concrete execution with `n = 10` returns the expected `100`. The method produces the expected output across its whole finite domain. Qwen3.5's [accepted proof repair](runs/formal-qwen35-9b-q3-1200t-3a-four-arms/runs.jsonl#L326) restores the invariant at line 9:

```json
{"edits":{"9":"invariant r == i * i + 0 * i"}}
```

Find the prompts' source and edit lists in [formal tasks](benchmark/formal/tasks.jsonl#L73-L76), the grading data in [formal grading](benchmark/formal/grading.jsonl#L73-L76), and the replay results in the [formal audit](results/formal-audit.json).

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

These results cover single-expression mutations in short Dafny methods. Each formal method contributes four related cases.

## Benchmark and repair procedure

| Suite | Base methods | Code defects | Proof defects | Total |
| --- | ---: | ---: | ---: | ---: |
| Pilot | 4 | 4 | 4 | 8 |
| Formal | 25 | 50 | 50 | 100 |

The formal suite includes 21 original teaching methods and four adapted from DafnyBench. Each method contributes two executable expression mutations and two mutations to assertions or loop invariants. Each reference verified and agreed with the oracle. Each mutant failed verification and met the benchmark's single-expression and behavior checks. [DafnyBench paper](https://openreview.net/forum?id=yBgTVWccIx) · [Upstream license](third_party/DafnyBench-LICENSE.txt)

All 50 formal code defects produced an incorrect output when the input from Dafny's potential counterexample was replayed. All 50 formal proof defects produced the expected output on replay. A potential counterexample for a proof defect can describe an intermediate state allowed by an invariant. [Formal audit](results/formal-audit.json) · [Pilot audit](results/pilot-audit.json)

The runner applies valid edits, checks the candidate with Dafny, and replays the case's finite input domain against the oracle. The main table uses the first attempt so every condition has one scored repair submission. The trial logs retain subsequent attempts, token usage where reported, and end-to-end time, including verification, counterexample extraction, and replay.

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
python -m repairlab show formal-073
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
