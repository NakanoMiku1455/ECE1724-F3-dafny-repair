# Individual Dafny diagnostic cues

Run the Gemma 4 12B study from the project root. On this Windows checkout the command is

```powershell
python run-local-model.py gemma --ablation --server .tools/local-model/llama-b12849/llama-server.exe
```

On other installations, set `LLAMA_SERVER` or put `llama-server` on PATH and omit `--server`. The existing launcher checks the pinned Gemma UD-Q3_K_XL weights, starts a local server and stops it when the run exits. Use `--port` to select an available port and `--output-root` to choose a parent directory.

Seed 1724 selects one mutant from each of 20 formal base methods, with 10 code defects and 10 proof defects. Each case receives one fresh repair call per condition, for 80 scored calls in shuffled order. All four arms share the task description, numbered method, editable lines, system instructions, decoding settings, and Dafny and oracle acceptance checks.

| Arm | Additional feedback |
| --- | --- |
| source_only | None |
| L | Reported line number |
| T | Verifier failure category |
| C | Source line quoted by the verifier, stripped of its gutter, caret and surrounding whitespace |

Cues come from the first primary error in the matching formal audit. For a postcondition failure, Dafny can point to the opening brace of a failing return path and list the postcondition as a related location. L and C use the primary location consistently, so C can consist of a single brace.

The server enables reasoning with a 128-token budget. The request caps total completion at 1,200 tokens including thinking. The pinned local build reports aggregate completion usage. Median tokens and cap hits use that count.

By default, results go in `runs/ablation-gemma-4-12b-it-UD-Q3_K_XL-ltc-v1/`. The protocol records the sample, exact cues, seeds and server settings before the first repair. Each completed trial appends its prompt, reply, usage and grading result to `runs.jsonl`. Repeat the same command after an interruption to resume. The final `summary.json` gives accepted first attempts, median completion tokens, cap hits and the paired gains and losses for each cue against source only.
