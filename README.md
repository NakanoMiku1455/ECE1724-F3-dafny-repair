# Does Dafny Counterexample Feedback Help LLMs Repair Code and Proofs?

A 1724 F3 course project on whether feedback from Dafny improves LLM-guided repair. The experiment compares the same model with and without access to Dafny's potential counterexample, using separate groups of executable code defects and proof annotation defects.

Start with the [results report](results/README.md). The repository includes the benchmark, verifier audits, and recorded pilot, formal, and replication trials. To recompute the formal summary from the recorded trials, run `python -m repairlab summarize runs/formal-qwen25-coder-7b-v2` from this directory.

## Experiment

| Arm | Feedback after a failed check |
| --- | --- |
| Diagnostics | Standard Dafny verifier output |
| Diagnostics + counterexample | The same output plus the native potential counterexample when available |

Both arms start from the same file, task description and immutable preconditions and postconditions. Each run has an isolated conversation, up to three repair attempts and the same completion-token cap. The runner shuffles case, repetition and arm order with a recorded seed. After every candidate, the same Dafny verification command runs in both arms. Only the second arm makes an extra extraction call for verification failures. An unavailable counterexample leaves the diagnosis unchanged and its availability is recorded. Extraction time is included in end-to-end runtime.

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

Use `deepseek-flash` for an API-based pilot. With the official DeepSeek endpoint, the runner disables thinking mode, sets temperature to zero, and records both settings in the run protocol. Both feedback arms use the same settings. The cloud run uses the bundled benchmark and audit, Python and Dafny. [DeepSeek model and endpoint](https://api-docs.deepseek.com/) · [Chat Completions parameters](https://api-docs.deepseek.com/api/create-chat-completion/).

In Windows PowerShell, run these commands from the repository root. If Dafny is installed outside the locations described above, set `$env:DAFNY_PATH` to the full path to its executable first.

```powershell
$env:REPAIR_API_BASE = 'https://api.deepseek.com'
$env:REPAIR_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'DeepSeek API key' -AsSecureString)).Password
python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/pilot-deepseek --model deepseek-flash
```

In Bash, set the same variables with a hidden key prompt and run the pilot.

```bash
export REPAIR_API_BASE=https://api.deepseek.com
read -rsp 'DeepSeek API key: ' REPAIR_API_KEY
printf '\n'
export REPAIR_API_KEY
python3 -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/pilot-deepseek --model deepseek-flash
```

The pilot runs eight cases in both arms and makes at most 48 model requests. Its summary is written to `runs/pilot-deepseek/summary.json`. If Dafny's version check fails, install the pinned 4.11.0 release and verify which executable the runner is using. Keep the key in your terminal session. To run the formal suite after the pilot, use a different output folder.

```powershell
python -m repairlab run --suite formal --audit results/formal-audit.json --out runs/formal-deepseek --model deepseek-flash
```

### Local Qwen model on Windows

To run local inference, obtain the pinned llama.cpp Vulkan build and Qwen2.5-Coder-7B-Instruct weights for `.tools/local-model/`. Use a Windows x64 machine with a suitable Vulkan GPU and enough available memory for the model and its context. The launcher starts the service on `http://127.0.0.1:18124/v1` with model ID `qwen2.5-coder-7b-instruct-q4-k-m`, checks the model ID through the API, runs the chosen suite, and stops the service when the command ends. It uses greedy decoding, an 8,192-token context, and the same settings for both arms. The run folder records the model revision, weight checksum and decoder settings. Pass a fresh output directory to run new trials and preserve the archived results.

```powershell
& .\run-local-model.ps1 -Suite pilot -OutputDirectory runs/pilot-reproduction
& .\run-local-model.ps1 -Suite formal -OutputDirectory runs/formal-reproduction
```

For a checkout without the bundled files, extract the b12359 Windows x64 Vulkan archive into `.tools/local-model/llama-b12359/` and save the pinned `qwen2.5-coder-7b-instruct-q4_k_m.gguf` in `.tools/local-model/`. The script defaults to the first Vulkan device. Use `-Device` to choose a different device from the output of `llama-server.exe --list-devices`. [llama.cpp b12359](https://github.com/ggml-org/llama.cpp/releases/tag/b12359) · [Pinned Qwen weights](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/blob/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf).

### Other API providers

The default remote endpoint is OpenAI and accepts `OPENAI_API_KEY` or `REPAIR_API_KEY`. For another OpenAI-compatible remote endpoint, set `REPAIR_API_BASE` to its base URL including any `/v1` suffix and set `REPAIR_API_KEY`. The client sends `max_tokens` to DeepSeek and loopback endpoints and `max_completion_tokens` to other remote endpoints. Replace `MODEL_ID` with the exact model ID served by that endpoint.

```powershell
python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/pilot-model --model MODEL_ID
python -m repairlab run --suite formal --audit results/formal-audit.json --out runs/formal-model --model MODEL_ID
python -m repairlab summarize runs/formal-model
```

Review the model pilot before launching the formal suite. The default formal run makes 200 arm runs and at most 600 model calls. Use the same command and output directory to resume after an interrupted run. The runner resumes completed arms using their original protocol. Run only one process per output directory.

## Outputs

- `benchmark/pilot/` and `benchmark/formal/` contain generated model-visible tasks and separate grading metadata.
- `results/` contains local verifier and replay evidence. See [validation results](results/README.md).
- Run folders record the protocol, completed arm logs and a paired summary. The summary includes complete, partial and unstarted pairs, success rates, the direction of each unmatched success, attempts, wall-clock time and token usage when reported. Code and proof results are reported separately. The subgroup with an initial counterexample available lets readers inspect the effect where the intervention was delivered.

The primary outcome is the paired difference in acceptance rate, in percentage points. Read it alongside the counts where only one arm succeeded. Report code and proof subsets and group related variants by base method. Time includes verifier and extraction work, model calls and final output replay. Missing provider token usage is recorded as unavailable.
