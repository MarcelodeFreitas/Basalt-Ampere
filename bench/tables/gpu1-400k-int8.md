### GPU1-400k-int8 (config `gpu1-400k-int8-direct.json`, target 400,000)

- loaded: `cache_max_tokens=400000`, `context={'native': 400000, 'max_positions': 400000, 'elastic_kv_ceiling': 400000}`
- startup: expert cache **9,418 slots** (18.31 GiB VRAM); page-locked complement 20.31 GiB; image encoder 864 MiB pinned RAM; 711 MiB VRAM free after load; elastic KV fits 400000 cells (prompt chunk floor 358 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 100000 | 99924 | 128 | 6979.8 | 14316.1 | 14.54 | 111.5 | 1148.0 | 66/106 | 95.6% | 224 | 0 | 23581 | 22109 |
| 50.0% | 200000 | 199922 | 128 | 6635.3 | 30130.0 | 30.33 | 152.9 | 837.2 | 116/119 | 82.6% | 200 | 0 | 23513 | 20631 |
| 75.0% | 300000 | 299914 | 128 | 6275.3 | 47792.5 | 48.014 | 170.8 | 749.5 | 110/110 | 87.0% | 222 | 0 | 23711 | 19914 |
| 90.0% | 360000 | 359925 | 128 | 6149.9 | 58525.5 | 58.697 | 159.5 | 802.7 | 112/112 | 85.9% | 172 | 0 | 23485 | 18437 |
| 99.9% | 399600 | 399511 | 128 | 6060.8 | 65916.7 | 66.062 | 160.6 | 797.1 | 112/112 | 85.5% | 145 | 0 | 23524 | 17359 |

