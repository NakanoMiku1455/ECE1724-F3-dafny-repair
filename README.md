# Does Dafny Counterexample Feedback Help LLMs Repair Code and Proofs?

A 1724 F3 course project on whether feedback from Dafny improves LLM-guided repair. The experiment compares the same model with and without access to Dafny's potential counterexample, using separate groups of executable code defects and proof annotation defects.

Start with the [results report](results/README.md). The repository includes the benchmark, verifier audits, and recorded pilot, formal, and replication trials. To recompute the formal summary from the recorded trials, run `python -m repairlab summarize runs/formal-qwen25-coder-7b-v2` from this directory.

## Experiment

| Condition | Information supplied to the model |
| --- | --- |
| Source only | Original buggy method, including its contract and proof annotations |
| LLM counterexample first | The same source, plus the model's own proposed counterexample |
| Diagnostics | Standard Dafny verifier output |
| Diagnostics + counterexample | The same output plus the native potential counterexample when available |
| Dafny counterexample only | Numbered method, editable lines and Dafny's potential counterexample when available |

Each condition starts from the same buggy method with fixed preconditions and postconditions. The source-only baseline sees the numbered method, the editable lines and the repair instructions. It submits one answer. The LLM counterexample condition first asks the same model to reason from the source and contract alone. It can propose a legal input and failing execution, describe an abstract state that exposes a proof gap, or report that it found no witness. Its reply is logged verbatim and supplied as an unverified hypothesis alongside the original method for one repair attempt. The paired comparison with source only measures the effect of that extra model call, including its time and tokens.

The diagnostics and diagnostics + counterexample conditions receive the task description and standard Dafny diagnostics. The latter also receives Dafny's potential counterexample when available. The Dafny counterexample only condition appends the raw counterexample to the numbered method using the prompt below. If extraction yields no counterexample for the current code, that turn contains only the numbered method and editable lines. All three conditions allow up to three repair attempts.

```text
Here's a counter example an expert found to the proof and this code: <counter example>, fix the function with that.
```

Model history is isolated across conditions and all calls use the same completion-token cap. All candidates are graded by the same verifier and replay checks. The run order is shuffled with a recorded seed, and extraction time is included in runtime.

The model receives a line-numbered method and may replace expressions at listed executable or proof lines. It receives no defect label, reference implementation, oracle inputs, changed-line metadata or other files. A candidate passes if Dafny verifies it under the unchanged contract and all concrete outputs agree with the independent oracle across the declared finite input domain. The log also tracks when an accepted proof repair changed executable code. The editable subset covers arithmetic, comparisons, Boolean expressions and conditionals.

## Benchmark and validation

| Suite | Code defects | Proof defects | Base methods |
| --- | ---: | ---: | ---: |
| Pilot | 4 | 4 | 4 |
| Formal | 50 | 50 | 25 |

Each case is a single-expression mutation. Code mutations change a branch result, loop accumulation or final result. Proof mutations change an assertion or loop invariant. In the formal suite, each base method contributes two defects of each type. These are synthetic mutations in small, partly parameterized teaching examples. Treat results as evidence for the benchmark families and aggregate paired changes by base method when interpreting them. Several methods are adapted from examples in DafnyBench, with the exact sources recorded in each grading row. [DafnyBench paper](https://arxiv.org/abs/2406.08467) · [Pinned DafnyBench source](https://github.com/sun-wendy/DafnyBench/tree/0cd28feed9cd0179b07fdb9d002f8c39063658e4).

The audit checks that every reference verifies and agrees with the oracle, every mutant fails verification, and each mutation changes exactly one line of the intended type. It compiles the original and mutant Dafny methods with the Python backend and runs every legal input. Code defects must produce at least one wrong output. Proof defects must retain all outputs. The audit also records whether a reported model has a complete, legal integer input and whether its concrete execution produces a mismatch. A model may instead contain an abstract loop state, which is shown to the model as potential verifier evidence. [Dafny reference manual](https://dafny.org/latest/DafnyRef/DafnyRef.html).

## Run locally

Install Python 3.10+ and Dafny 4.11.0. Set `DAFNY_PATH` to the Dafny executable or put it on `PATH`. On Windows the runner also recognizes `.tools/dafny-4.11.0/dafny/Dafny.exe` automatically. Run the commands from the directory containing this README. Use `python3` if that is the command for Python on your machine. [Dafny 4.11.0 release](https://github.com/dafny-lang/dafny/releases/tag/v4.11.0).

```powershell
python -m repairlab build
python -m repairlab show pilot-001
python -m repairlab audit --suite pilot --out results/pilot-audit.json
python -m repairlab audit --suite formal --out results/formal-audit.json --jobs 4
python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/pilot-demo-v2 --demo
```

The last command restores known reference expressions to exercise the full pipeline without a model. Its output is marked `reference_replay_demo` in the protocol and summary.

### DeepSeek API

Use `deepseek-flash` for an API-based pilot. By default, with the official DeepSeek endpoint, the runner disables thinking mode, sets temperature to zero, and records both settings in the run protocol. Pass `--minimal-thinking` to use DeepSeek's lowest enabled reasoning effort (low). All conditions use the same settings. The cloud run uses the bundled benchmark and audit, Python and Dafny. [DeepSeek model and endpoint](https://api-docs.deepseek.com/) · [Chat Completions parameters](https://api-docs.deepseek.com/api/create-chat-completion/).

1. On a fresh Windows checkout, extract the [Dafny 4.11.0 Windows x64 archive](https://github.com/dafny-lang/dafny/releases/download/v4.11.0/dafny-4.11.0-x64-windows-2022.zip) into `.tools/dafny-4.11.0/`. The runner automatically finds `.tools/dafny-4.11.0/dafny/Dafny.exe`.

2. Open or create `.env` beside this README and fill in your DeepSeek API key. Git ignores both `.env` and `.tools/`. Use a fresh terminal if you previously set `REPAIR_API_BASE` in your shell. An explicit shell endpoint selects the shell's credentials for that run.

   ```dotenv
   REPAIR_API_BASE=https://api.deepseek.com
   REPAIR_API_KEY=your-deepseek-api-key
   ```

3. Run the pilot from the repository root. A fresh run evaluates eight cases in five conditions, makes at most 96 model requests and writes `summary.json` in the output folder.

   ```powershell
   python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/pilot-deepseek --model deepseek-flash
   ```

4. After reviewing the pilot, run the formal suite. Choose a fresh output folder for each new experiment. Reuse the same folder to resume an interrupted run.

   ```powershell
   python -m repairlab run --suite formal --audit results/formal-audit.json --out runs/formal-deepseek --model deepseek-flash
   ```

### Local Qwen model on Windows

To run local inference, obtain the pinned llama.cpp Vulkan build and Qwen2.5-Coder-7B-Instruct weights for `.tools/local-model/`. Use a Windows x64 machine with a suitable Vulkan GPU and enough available memory for the model and its context. The launcher starts the service on `http://127.0.0.1:18124/v1` with model ID `qwen2.5-coder-7b-instruct-q4-k-m`, checks the model ID through the API, runs the chosen suite, and stops the service when the command ends. It uses greedy decoding, an 8,192-token context, and the same settings in every condition. The run folder records the model revision, weight checksum and decoder settings. Pass a fresh output directory to run new trials and preserve the archived results.

```powershell
& .\run-local-model.ps1 -Suite pilot -OutputDirectory runs/pilot-reproduction
& .\run-local-model.ps1 -Suite formal -OutputDirectory runs/formal-reproduction
```

For a checkout without the bundled files, extract the b12359 Windows x64 Vulkan archive into `.tools/local-model/llama-b12359/` and save the pinned `qwen2.5-coder-7b-instruct-q4_k_m.gguf` in `.tools/local-model/`. The script defaults to the first Vulkan device. Use `-Device` to choose a different device from the output of `llama-server.exe --list-devices`. [llama.cpp b12359](https://github.com/ggml-org/llama.cpp/releases/tag/b12359) · [Pinned Qwen weights](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/blob/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf).

### Local Granite and Gemma experiments

To download both pinned GGUFs, run these commands from the repo root with Python 3.10+:

```sh
python -m pip install huggingface_hub
python download_models.py
```

The files are saved in `.tools/local-model/`, which Git ignores. To run experiments, install Dafny 4.11.0 and a llama.cpp build with support for Granite 4.2 and Gemma 4. Put `llama-server` on your PATH or set `LLAMA_SERVER` to its executable. Run these commands in Bash (including Git Bash on Windows). Set `PYTHON` to choose a specific Python interpreter.

```sh
bash run-experiments.sh granite   # formal suite with Granite Q3_K_XL
bash run-experiments.sh gemma     # formal suite with Gemma UD-Q3_K_XL
bash run-experiments.sh all       # both models, one at a time (default)
```

The launcher reuses the repo-local weights and downloads the selected model on first use if needed. Allow about 5.11 GB for Granite and 6.02 GB for Gemma. [Granite weights](https://huggingface.co/bartowski/granite-4.2-8b-GGUF/blob/a592100df8fe4931c7cffbac7b28e8176a1d52da/granite-4.2-8b-Q3_K_XL.gguf) · [Gemma weights](https://huggingface.co/unsloth/gemma-4-12b-it-GGUF/blob/fc034cfff751157913579611efad8462ac1be606/gemma-4-12b-it-UD-Q3_K_XL.gguf).

The script runs the formal suite for each selected model. RepairLab runs all five conditions for each of the 100 cases, producing 500 records per model. Each report is saved in `runs/formal-<model-and-quant>-v8/report.html`. Rerun the same command to resume, or use `--output-root runs/replication` for a fresh experiment. The server listens on loopback at port 18124 and exits after the suite finishes.

The launcher sets minimal reasoning for Granite and Gemma with `--reasoning-effort minimal --reasoning off --reasoning-budget 0`. Both models use a 1,200-token completion limit and an 8,192-token context. In v8, each counterexample proposal and repair request ends with “You must output an answer in less than 1200 tokens”. Gemma uses temperature 1.0, top-p 0.95, and top-k 64. Each output directory records the server arguments and model revision in `local-model.json` and the completion limit and prompt instruction in `protocol.json`. [Google's Gemma sampling guidance](https://huggingface.co/google/gemma-4-12B-it#1-sampling-parameters)

To serve a model interactively or run only one suite from PowerShell or Bash:

```sh
python run-local-model.py gemma --port 18125
python run-local-model.py granite --suites pilot
```

### Other API providers

The default remote endpoint is OpenAI and accepts `OPENAI_API_KEY` or `REPAIR_API_KEY`. For another OpenAI-compatible remote endpoint, set `REPAIR_API_BASE` to its base URL including any `/v1` suffix and set `REPAIR_API_KEY`. The client sends `max_tokens` to DeepSeek and loopback endpoints and `max_completion_tokens` to other remote endpoints. Replace `MODEL_ID` with the exact model ID served by that endpoint.

```powershell
python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/pilot-model --model MODEL_ID
python -m repairlab run --suite formal --audit results/formal-audit.json --out runs/formal-model --model MODEL_ID
python -m repairlab summarize runs/formal-model
```

Review the model pilot before launching the formal suite. With default budgets, a fresh formal run has 500 trials and at most 1,200 model calls. Use a fresh output folder to include the Dafny counterexample only condition. Existing runs resume and summarize under their original protocols. Use the same command and output directory to resume an interrupted run. Run only one process per output directory.

## Outputs

Each completed `python -m repairlab run` writes a standalone `report.html` alongside `summary.json`. Open the HTML file in a browser to compare repair acceptance rates overall and for code and proof defects. To generate the chart from a saved or interrupted run, use the run folder as the argument:

```powershell
python -m repairlab summarize runs/formal-qwen25-coder-7b-v2
Invoke-Item runs/formal-qwen25-coder-7b-v2/report.html
```

- `benchmark/pilot/` and `benchmark/formal/` contain generated model-visible tasks and separate grading metadata.
- `results/` contains local verifier and replay evidence. See [validation results](results/README.md).
- Run folders record the protocol, completed arm logs and a paired summary. The chart uses case/repetition sets with every condition complete and reports first-repair-attempt counts. For new runs, `generated_vs_source_only` gives the paired lift and counts of cases fixed by both, either alone, or neither. The generated arm's `generation` log contains its first prompt, reply, latency and reported token usage. Mean attempts count repair submissions, while runtime and token totals include both calls. Code and proof results are reported separately.

The primary outcome is the paired difference in acceptance rate, in percentage points. Read it alongside the counts where only one arm succeeded. Report code and proof subsets and group related variants by base method. Time includes verifier and extraction work, model calls and final output replay. Missing provider token usage is recorded as unavailable.
