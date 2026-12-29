# Benchmark Results (vLLM Qwen2.5-7B-AWQ)

## Part A: vLLM Cold-Start LLM Calls (500 Unique Connections, 3 & 6 Workers)

| Config | Workers | Cold Start Wall | Throughput | p50 | Errors |
|---|---:|---|---|---|---|
| All 3 Combined (8) | 3 | 326.7s | 1.53/s | 5276ms | 164f/0t |
| All 3 Combined (8) | 6 | ERR | ERR/s | ERR | ERR |

## Part B: 500-Connection Steady-State Matrix (5 Configs x 1, 3, 6 Workers)

| Config | Workers | Unchanged (jobs/s / p50 / Q) | Mutated (jobs/s / p50 / Q) | Errors |
|---|---:|---|---|---|
| Baseline | 1 | 35.47/s / 12ms / Q:463 | 34.1/s / 13ms / Q:463 | 0f/0t |
| Baseline | 3 | 71.8/s / 13ms / Q:407 | 71.22/s / 14ms / Q:406 | 0f/0t |
| Baseline | 6 | 97.31/s / 16ms / Q:343 | 95.66/s / 18ms / Q:336 | 0f/0t |
| 1. Concurrency (8) | 1 | 81.19/s / 31ms / Q:357 | 74.72/s / 33ms / Q:387 | 0f/0t |
| 1. Concurrency (8) | 3 | 96.1/s / 38ms / Q:289 | 97.37/s / 40ms / Q:314 | 0f/0t |
| 1. Concurrency (8) | 6 | 94.27/s / 65ms / Q:240 | 97.19/s / 65ms / Q:280 | 0f/0t |
| 2. HTTP Pool | 1 | 65.77/s / 1ms / Q:412 | 65.16/s / 1ms / Q:416 | 0f/0t |
| 2. HTTP Pool | 3 | 104.89/s / 1ms / Q:300 | 103.87/s / 1ms / Q:318 | 0f/0t |
| 2. HTTP Pool | 6 | 115.26/s / 4ms / Q:165 | 115.33/s / 3ms / Q:227 | 0f/0t |
| 3. Batched DB | 1 | 45.49/s / 10ms / Q:461 | 45.57/s / 11ms / Q:450 | 0f/0t |
| 3. Batched DB | 3 | 86.05/s / 12ms / Q:365 | 85.68/s / 12ms / Q:368 | 0f/0t |
| 3. Batched DB | 6 | 111.13/s / 16ms / Q:235 | 108.89/s / 16ms / Q:280 | 0f/0t |
| 4. All 3 Combined (8) | 1 | 109.62/s / 8ms / Q:245 | 113.76/s / 6ms / Q:247 | 0f/0t |
| 4. All 3 Combined (8) | 3 | 102.85/s / 10ms / Q:173 | 110.71/s / 8ms / Q:207 | 0f/0t |
| 4. All 3 Combined (8) | 6 | 90.54/s / 17ms / Q:98 | 110.08/s / 20ms / Q:11 | 0f/0t |
