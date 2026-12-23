### GPU1-400k-repeat (config `gpu1-400k-int8-direct.json`, target 400,000)

- loaded: `cache_max_tokens=400000`, `context={'native': 400000, 'max_positions': 400000, 'elastic_kv_ceiling': 400000}`
- startup: expert cache **9,412 slots** (18.3 GiB VRAM); page-locked complement 20.31 GiB; image encoder 864 MiB pinned RAM; 765 MiB VRAM free after load; elastic KV fits 400000 cells (prompt chunk floor 358 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 50.0% | 200000 | 199924 | 128 | 6842.1 | 29219.7 | 29.545 | 138.7 | 923.1 | 110/112 | 83.4% | 325 | 0 | 23511 | 22506 |
| 99.9% | 399600 | 399509 | 128 | 6124.5 | 65231.5 | 65.568 | 156.6 | 817.2 | 111/112 | 84.1% | 336 | 0 | 23513 | 20500 |

