### Table 1. Feedback conditions and per-case repair budgets

| Condition | Information supplied | Repair budget |
| --- | --- | --- |
| Source only | Task description, numbered source, contract, and editable lines | 1 attempt |
| Dafny example only | Source-only context with Dafny's potential counterexample | 2 or 3 attempts maximum |

### Table 2. Configurations and maximum repair attempts (source-and-dafny batch)

| Model | Inference configuration | Reasoning | Conditions | Limit |
| --- | --- | --- | --- | --- |
| DeepSeek Flash | Hosted API, V4.1-1017 | Disabled | 2 | 2 |
| Qwen3.5-9B | Local, UD-Q3_K_XL | Disabled | 2 | 3 |
| Qwen3.8-27B | Local, UD-Q3_K_XL | Disabled | 2 | 3 |
| Granite 4.2 8B | Local, Q3_K_XL | Low effort | 2 | 3 |
| Granite 4.2 8B | Local, Q3_K_XL | Disabled | 2 | 3 |
| Gemma 4 12B IT | Local, UD-Q3_K_XL | Disabled | 2 | 3 |

### Table 3. Accepted first repairs out of 100 cases

| Configuration | Source only | Dafny example |
| --- | --- | --- |
| Gemma 4 12B IT | 37 | 49 |
| Granite 4.2 8B (low thinking) | 36 | 44 |
| Granite 4.2 8B (no thinking) | 36 | 38 |
| DeepSeek Flash | 92 | 95 |
| Qwen3.5-9B | 64 | 67 |
| Qwen3.8-27B | 97 | 96 |

### Table 4. First-attempt fault-line precision / recall (%)

| Configuration | Source only | Dafny example |
| --- | --- | --- |
| Gemma 4 12B IT | 46.2 / 37 | 50.5 / 49 |
| Granite 4.2 8B (low thinking) | 90.2 / 37 | 80.4 / 45 |
| Granite 4.2 8B (no thinking) | 44.3 / 47 | 71.4 / 40 |
| DeepSeek Flash | 77.0 / 94 | 88.8 / 95 |
| Qwen3.5-9B | 55.2 / 74 | 62.9 / 73 |
| Qwen3.8-27B | 89.8 / 97 | 91.6 / 98 |

### Table 5. Accepted first repairs by defect type (50 code, 50 proof)

| Configuration | Source only / Code | Source only / Proof | Dafny example / Code | Dafny example / Proof |
| --- | --- | --- | --- | --- |
| Gemma 4 12B IT | 18 | 19 | 26 | 23 |
| Granite 4.2 8B (low thinking) | 25 | 11 | 25 | 19 |
| Granite 4.2 8B (no thinking) | 24 | 12 | 28 | 10 |
| DeepSeek Flash | 44 | 48 | 45 | 50 |
| Qwen3.5-9B | 37 | 27 | 38 | 29 |
| Qwen3.8-27B | 50 | 47 | 49 | 47 |
