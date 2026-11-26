# Local verification and replay results

Dafny 4.11.0 verified all 29 reference methods. Each of the following 108 mutants failed verification and met the suite's behavior and single-edit checks.

| Suite and defect type | Eligible cases | Dafny models with legal integer inputs | Model inputs that reproduce a wrong program output |
| --- | ---: | ---: | ---: |
| Pilot code | 4 / 4 | 4 / 4 | 4 / 4 |
| Pilot proof | 4 / 4 | 4 / 4 | 0 / 4 |
| Formal code | 50 / 50 | 50 / 50 | 50 / 50 |
| Formal proof | 50 / 50 | 50 / 50 | 0 / 50 |

The audit compiled and evaluated 328 mutant/input combinations in the pilot and 2,980 in the formal suite. All output mismatches occurred in code mutants. See the full [pilot audit](pilot-audit.json) and [formal audit](formal-audit.json).

**Code example.** For `pilot-001`, Dafny reported `x = -1`. The compiled mutant returned `2` on that input. The reference output is `1`.

**Proof example.** For `pilot-008`, Dafny reported an abstract state with `n = 9`, `i = 9`, and `r = 19` after a loop with a weakened invariant. Concrete execution with `n = 9` returned the expected `18`. The model helps locate the proof gap, and replay establishes the concrete output.

The offline integration demo restores known correct expressions to exercise verification and replay in both arms. Its outcome is a pipeline check.

## Local model pilot

Qwen2.5-Coder-7B-Instruct Q4_K_M completed eight paired trials with up to three attempts per arm.

| Defect type | Diagnostics | Diagnostics + counterexample |
| --- | ---: | ---: |
| Code | 4 / 4 | 4 / 4 |
| Proof | 3 / 4 | 4 / 4 |
| Total | 7 / 8 | 8 / 8 |

In the one discordant pair, the counterexample arm fixed the weakened loop invariant in `pilot-008`. The diagnostics arm spent its three attempts on executable lines and left the invariant unchanged. The average end-to-end run time was 2.73 seconds for diagnostics and 3.38 seconds with extraction enabled.

An initial format calibration exposed replies that included the complete assignment on an editable line. The final pilot and formal protocol apply the same normalization in both arms, accepting the fixed statement text while validating only the replacement expression. Contract edits and additional statements remain outside the allowed grammar.

## Formal paired experiment

The same local Qwen model completed all 100 pairs under the final protocol. Both arms received identical initial diagnostics in every pair. Dafny supplied a potential counterexample for every initial failure in the counterexample arm.

| Defect type | Diagnostics | Diagnostics + counterexample | Both fixed | Only diagnostics fixed | Only counterexample fixed | Neither fixed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Code | 27 / 50 | 41 / 50 | 27 | 0 | 14 | 9 |
| Proof | 27 / 50 | 41 / 50 | 27 | 0 | 14 | 9 |
| Total | 54 / 100 | 82 / 100 | 54 | 0 | 28 | 18 |

| Efficiency measure | Diagnostics | Diagnostics + counterexample |
| --- | ---: | ---: |
| Mean attempts per case | 1.92 | 1.36 |
| Mean end-to-end seconds per case | 2.69 | 3.77 |
| Mean extraction seconds per case | 0 | 1.04 |
| Total input tokens | 114,120 | 97,869 |
| Total output tokens | 6,237 | 5,979 |

The observed success rate was 28 percentage points higher with counterexample feedback. The counterexample arm used fewer attempts and tokens and took 1.09 seconds longer per case on average, with extraction accounting for about 1.04 seconds per case. Across attempts, the diagnostics arm returned 65 rejected edits and the counterexample arm returned 17. Those counts describe the effect of feedback on the entire repair procedure, including how the model formats its proposed changes.

Sixteen of the 25 base methods had a higher acceptance rate with counterexamples, and nine were tied. The results cover one quantized model, one fixed prompt and related synthetic defects in small teaching methods.

A separate run with the same configuration reproduced the acceptance decision and attempt count in all 200 trials. The replication averaged 2.60 seconds per case with diagnostics and 3.65 seconds with counterexamples.

[Pilot summary](../runs/pilot-qwen25-coder-7b-v2/summary.json) · [Formal summary](../runs/formal-qwen25-coder-7b-v2/summary.json) · [Formal per-trial logs](../runs/formal-qwen25-coder-7b-v2/runs.jsonl) · [Replication summary](../runs/formal-reproduction-2026-11-24/summary.json) · [Replication per-trial logs](../runs/formal-reproduction-2026-11-24/runs.jsonl).
