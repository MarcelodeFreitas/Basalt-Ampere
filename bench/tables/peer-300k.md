### PEER-300k (config `peer-300k-int8.json`, target 300,000)

- loaded: `cache_max_tokens=300000`, `context={'native': 300000, 'max_positions': 300000, 'elastic_kv_ceiling': 300000}`
- startup: expert cache **10,153 slots** (19.75 GiB VRAM); page-locked complement 19.47 GiB; image encoder 864 MiB pinned RAM; 626 MiB VRAM free after load; elastic KV fits 300000 cells (prompt chunk floor 349 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 75000 | 74916 | 128 | 3665.6 | 20437.4 | 20.712 | 227.3 | 563.1 | 111/111 | 99.9% | 275 | 23514 | 2359 | 12522 |
| 50.0% | 150000 | 149907 | 128 | 4671.5 | 32089.8 | 32.366 | 197.1 | 649.5 | 113/126 | 99.9% | 276 | 23514 | 2125 | 11690 |
| 75.0% | 225000 | 224930 | 128 | 4738.3 | 47470.6 | 47.705 | 216.9 | 590.2 | 112/119 | 99.8% | 234 | 23514 | 2051 | 10699 |
| 90.0% | 270000 | 269910 | 128 | 4652.4 | 58015.5 | 58.223 | 232.6 | 550.4 | 111/112 | 99.7% | 208 | 23474 | 2094 | 10025 |
| 99.9% | 299700 | 299618 | 128 | 4677.1 | 64060.1 | 64.268 | 218.0 | 587.1 | 112/112 | 99.7% | 208 | 23514 | 2086 | 8937 |

