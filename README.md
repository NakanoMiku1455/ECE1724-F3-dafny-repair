# Does Dafny Counterexample Feedback Help LLMs Repair Code and Proofs?

An ECE1724 F3 project on the value of verifier feedback for automated repair. We evaluate five model configurations on the same 100 synthetic Dafny defects and ask how much a native counterexample adds to ordinary verification diagnostics. The benchmark covers executable code and proof annotations. Every accepted patch passes Dafny verification and a concrete output check.

## Formal Results

Each cell gives the number of cases repaired **on the first attempt / within the allowed attempts**, out of 100. The model links open the archived run folders, which include an HTML report and a machine-readable summary.

| Model | Source only | Dafny diagnostics | Diagnostics + Dafny counterexample | LLM-generated counterexample first | Dafny counterexample only |
| --- | ---: | ---: | ---: | ---: | ---: |
| [DeepSeek Flash](runs/formal-deepseek-v41-flash-minimal-v4/) | 61 / 61 | 88 / 100 | 88 / 100 | 65 / 65 | — |
| [Qwen3.5-9B](runs/formal-qwen35-9b-q3-1200t-3a-four-arms/) | 62 / 62 | 76 / 88 | 73 / 86 | 74 / 74 | — |
| [Qwen3.8-27B](runs/formal-qwen38-27b-q3-1200t-3a-four-arms/) | 95 / 95 | 100 / 100 | 98 / 100 | 85 / 85 | — |
| [Granite 4.2 8B](runs/formal-granite-4.2-8b-Q3_K_XL-v5/) | 70 / 70 | 78 / 87 | 70 / 87 | 31 / 31 | 52 / 56 |
| [Gemma 4 12B IT](runs/formal-gemma-4-12b-it-UD-Q3_K_XL-v6/) | 27 / 27 | 55 / 95 | 57 / 97 | 60 / 60 | 34 / 87 |

- **Native counterexamples had mixed effects on final repair success.** Adding them to diagnostics changed the final rate by 0, −2, 0, 0, and +2 percentage points in table order. First-attempt success on proof defects fell and mean end-to-end runtime per case rose in all five runs.
- **Model-generated counterexamples were sensitive to the model configuration.** The proposal-and-repair workflow improved on source-only repair for DeepSeek Flash, Qwen3.5, and Gemma. Source-only repair performed better for Qwen3.8 and Granite.
- **Standard diagnostics outperformed the counterexample-only workflow** in the two runs that included it. Granite repaired 87 versus 56 cases, and Gemma repaired 95 versus 87.

The formal archive contains **2,200 trials**. All five models ran the four shared conditions. Granite and Gemma each ran the fifth condition on the same 100 cases. Each model, case, and condition has one recorded trial. The results describe this set of related, single-expression mutations and the configurations below. The primary comparison pairs feedback conditions within each model.

## Benchmark and Grading

| Suite | Base methods | Code defects | Proof defects | Total |
| --- | ---: | ---: | ---: | ---: |
| Pilot | 4 | 4 | 4 | 8 |
| Formal | 25 | 50 | 50 | 100 |

The formal suite contains 21 original teaching methods and four methods adapted from DafnyBench. Each base method contributes two code mutants and two proof mutants. A code mutant changes an executable expression. A proof mutant changes an assertion or a loop invariant while preserving the original outputs over the declared integer domain. The method signature and public contract stay fixed. [DafnyBench paper](https://openreview.net/forum?id=yBgTVWccIx) · [Upstream license](third_party/DafnyBench-LICENSE.txt)

Before the experiment, we checked that each reference verifies and agrees with an independently specified oracle, each mutant fails verification, and each mutation changes one expression of the intended type. Replaying the input reported by Dafny reproduced an incorrect output for all 50 formal code mutants. All 50 formal proof mutants retained the expected output on replay. A potential counterexample can describe an abstract proof state permitted by a weak invariant. [Formal audit](results/formal-audit.json) · [Pilot audit](results/pilot-audit.json) · [Dafny counterexample documentation](https://dafny.org/v4.11.0/DafnyRef/DafnyRef#sec-counterexamples)

The model sees the numbered method and the allowed edit locations. It returns a JSON map from line numbers to replacement expressions. The runner validates the edits, verifies the candidate under the original contract, and checks its outputs against the oracle on every input in the declared finite domain. Grading metadata stays outside the model prompt.

## Feedback Conditions in the Archived Runs

| Condition | Repair context | Attempts per case |
| --- | --- | --- |
| Source only | Numbered source, contract, and editable lines | One repair |
| Dafny diagnostics | Source, task description, and ordinary verifier diagnostics | Up to three repairs |
| Diagnostics + Dafny counterexample | The same diagnostics plus Dafny’s potential counterexample, when available | Up to three repairs |
| LLM-generated counterexample first | Source-only context plus an unverified example proposed by the same model | One proposal call and one repair |
| Dafny counterexample only | Numbered source, editable lines, and the potential counterexample framed as an expert-provided example | Up to three repairs |

The two diagnostic conditions share the task description, repair prompt, and attempt budget. The combined condition runs `dafny verify --extract-counterexample` after a verification failure and adds the returned example to the standard diagnostics. The counterexample-only workflow supplies the example for the current source when one is available.

Every model call has a 1,200-token output cap. The proposal and repair calls each have their own cap. Reported measures include first-attempt and final acceptance, repair attempts, token usage, and end-to-end runtime. Runtime includes model requests, verification, counterexample extraction, and concrete replay. The extra proposal request contributes to both runtime and token usage.

## Archived Configurations

| Model | Inference configuration | Reasoning | Protocol |
| --- | --- | --- | --- |
| DeepSeek Flash | Hosted `deepseek-flash` API | Low | v4 |
| Qwen3.5-9B | `UD-Q3_K_XL` GGUF, llama.cpp b12359 | Off | v4 |
| Qwen3.8-27B | `UD-Q3_K_XL` GGUF, llama.cpp b12359 | Off | v4 |
| Granite 4.2 8B | `Q3_K_XL` GGUF, llama.cpp b12849 | Low | v5 |
| Gemma 4 12B IT | `UD-Q3_K_XL` GGUF, llama.cpp b12849 | Off, reasoning budget 0 | v8 |

All formal runs used Dafny 4.11.0 and trial-order seed 1724. The Qwen runs used temperature 0 and a 4,096-token context. Granite used temperature 0, and Gemma used temperature 1.0, top-p 0.95, and top-k 64. Both used an 8,192-token context. The Gemma formal run appended a 1,200-token output reminder to each prompt. Each run records its protocol, and each local run records its model revision and server settings.

## Use the Repository

Run commands from the repository root. Use Python 3.10 or newer and [Dafny 4.11.0](https://github.com/dafny-lang/dafny/releases/tag/v4.11.0). Put Dafny on `PATH` or set `DAFNY_PATH` to the executable. On Windows, RepairLab also detects `.tools/dafny-4.11.0/dafny/Dafny.exe`.

### Rerun the formal conditions with a shared task description

Run the first command in Bash for source only and Dafny counterexample only. The second
command independently runs the self-generated counterexample condition.

```bash
bash run-formal-source-counterexample.sh
bash run-formal-self-generated.sh
```

In PowerShell, run `.\.venv\Scripts\python.exe -u rerun_formal.py source-and-dafny`
or use `self-generated` for the second batch. The Bash launchers also select this
Windows interpreter under WSL when the project contains the Windows venv and pinned
Dafny executable. Set `PYTHON` to select a specific interpreter.

Each script shows progress and resumes completed trials under `runs/formal-shared-task-v9/`.
Pass `--dry-run` to preview the plan or `--models gemma granite-low` to run a subset.
Both cover 100 formal cases across six configurations by default, including Gemma at
temperature 0 and both Granite reasoning settings. Configure the hosted DeepSeek endpoint
and API key as described below. On Windows the runner fetches the pinned Qwen Vulkan
server and any missing GGUF weights on first use. Set `LLAMA_SERVER_B12359` (Qwen) or
`LLAMA_SERVER_B12849` (Gemma and Granite) to use a matching installed binary.

Protocol v9 adds the English task description to each repair and proposal prompt that
previously omitted it. The source-only, Dafny-counterexample-only, and self-generated
repair calls begin with “Repair the given Dafny method.” Each condition retains its
feedback wording and archived output-length reminder.

### Recompute a Saved Result

For example, regenerate the summary and chart for the archived Qwen3.5 run:

```sh
python -m repairlab summarize runs/formal-qwen35-9b-q3-1200t-3a-four-arms
```

This command reads `protocol.json` and `runs.jsonl` and writes `summary.json` and `report.html` in the same directory. It needs only Python. Open `report.html` from a local checkout in a browser. Use a copy of the run folder to preserve the archived HTML file.

### Verify the Benchmark Locally

```sh
python -m unittest discover -s tests -v
python -m repairlab show pilot-001
python -m repairlab audit --suite pilot --out runs/local-audit/pilot.json
python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/reference-demo --demo
```

The audit checks case construction and behavior. The demo restores reference expressions to exercise the repair and grading pipeline without calling a model.

### Run With DeepSeek

In a fresh terminal, create a repo-local `.env` with your API credentials:

```dotenv
REPAIR_API_BASE=https://api.deepseek.com
REPAIR_API_KEY=your-deepseek-api-key
```

```sh
python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/pilot-deepseek-v8 --model deepseek-flash --minimal-thinking
```

The `--minimal-thinking` flag requests low reasoning effort. For the formal suite, use `--suite formal --audit results/formal-audit.json` and a fresh output folder. [DeepSeek Chat Completions API](https://api-docs.deepseek.com/api/create-chat-completion/)

### Run With Granite or Gemma

Install a compatible `llama-server` and put it on `PATH`, or set `LLAMA_SERVER` to its executable. The launcher retrieves the pinned GGUF and serves it locally. It shuts down the server when the run finishes.

```sh
python -m pip install huggingface_hub
python run-local-model.py granite --suites pilot
python run-local-model.py gemma --suites pilot
```

For the formal suite, pass `--suites formal` or run `bash run-experiments.sh all`. The current launcher disables reasoning for both models, so matching the archived Granite run requires its recorded low-reasoning server arguments. [Granite weights](https://huggingface.co/bartowski/granite-4.2-8b-GGUF) · [Gemma weights](https://huggingface.co/unsloth/gemma-4-12b-it-GGUF/commit/fc034cfff751157913579611efad8462ac1be606)

### Run With Qwen

To run only the Dafny counterexample-only condition with Qwen3.8-27B, use the local launcher. The pilot covers eight cases. Replace `pilot` with `formal` for all 100.

```powershell
python run-local-model.py qwen38 --suites pilot --counterexample-only
```

The launcher checks the pinned Unsloth UD-Q3_K_XL weights, starts llama.cpp on localhost, and uses the current repair protocol with reasoning off. Results go to `runs/pilot-qwen3.8-27b-ud-q3-k-xl-counterexample-only-v9/`. Repeat the command to resume. Omit `--counterexample-only` to run all five feedback conditions with Qwen. On a fresh checkout, install `huggingface_hub` for the download and point `LLAMA_SERVER` at your server executable.

Use the corresponding quantized GGUF from [Qwen3.5-9B revision 12882f5](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/commit/12882f50993b7c39f492f9749ea30bd37d7d959b) or [Qwen3.8-27B revision 4af51b3](https://huggingface.co/unsloth/Qwen3.8-27B-GGUF/commit/4af51b3542f775b0a8e4b310bfb3f17e01c306c9). Save the file under `.tools/local-model/` and put a compatible `llama-server` on `PATH`. The archive used the [b12359 Vulkan build](https://github.com/ggml-org/llama.cpp/releases/tag/b12359).

For Qwen3.5, start the server in one PowerShell terminal:

```powershell
llama-server --model .tools/local-model/Qwen3.5-9B-UD-Q3_K_XL.gguf --alias qwen3.5-9b-ud-q3-k-xl --host 127.0.0.1 --port 18124 --ctx-size 4096 --parallel 1 --temp 0 --seed 1724 --gpu-layers all --no-cache-prompt --cache-ram 0 --reasoning off
```

Run RepairLab in a second terminal:

```powershell
$env:REPAIR_API_BASE = 'http://127.0.0.1:18124/v1'
$env:REPAIR_API_KEY = $null
python -m repairlab run --suite pilot --audit results/pilot-audit.json --out runs/pilot-qwen35-v8 --model qwen3.5-9b-ud-q3-k-xl
```

For Qwen3.8, use `Qwen3.8-27B-UD-Q3_K_XL.gguf` and `qwen3.8-27b-ud-q3-k-xl` as both the served alias and the runner’s model ID. Give each model and suite its own output directory.

### Match an Archived Protocol

Fresh runs use protocol v9 with a shared English task description. To keep the condition set and prompts from an archived run, copy **only** its `protocol.json` to a new output directory and invoke `python -m repairlab run` with that directory. The runner checks the interpreter version, Dafny version, endpoint, model ID, and recorded budget against the copied protocol before it sends any requests. Match local model settings to `local-model.json`. The archived Qwen runs used Python 3.10.8. The archived DeepSeek, Granite, and Gemma formal runs used Python 3.13.2.

For an interrupted run, rerun the same command with the same output directory. RepairLab resumes from the completed trial records in `runs.jsonl`.

## Repository Layout

| Path | Contents |
| --- | --- |
| [`benchmark/`](benchmark/) | Pilot and formal suites with separate task and grading files |
| [`repairlab/`](repairlab/) | Benchmark generation, Dafny verification and replay, repair loop, and reporting |
| [`results/`](results/) | Benchmark audit JSON files |
| [`runs/`](runs/) | Archived pilot and formal protocols, trial logs, summaries, and charts |
| [`tests/`](tests/) | Tests for edit restrictions and feedback behavior |
