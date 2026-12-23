### GPU1-400k-free (config `gpu1-400k-int8-direct-8091.json`, target 400,000)

- loaded: `cache_max_tokens=400000`, `context={'native': 400000, 'max_positions': 400000, 'elastic_kv_ceiling': 400000}`
- startup: expert cache **10,042 slots** (19.53 GiB VRAM); page-locked complement 20.31 GiB; image encoder 864 MiB pinned RAM; 693 MiB VRAM free after load; elastic KV fits 400000 cells (prompt chunk floor 355 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 100000 | 99924 | 128 | 7388.2 | 13524.8 | 13.696 | 222.7 | 574.8 | 109/115 | 95.2% | 171 | 1865 | 23509 | 16653 |
| 50.0% | 200000 | 199922 | 128 | 7025.6 | 28456.2 | 28.624 | 175.2 | 730.8 | 116/119 | 84.7% | 168 | 1949 | 23509 | 15198 |
| 75.0% | 300000 | 299914 | 128 | 6681.1 | 44889.8 | 45.086 | 173.7 | 736.8 | 110/110 | 82.4% | 196 | 1948 | 23497 | 14448 |
| 90.0% | 360000 | 359925 | 128 | 6523.7 | 55171.7 | 55.319 | 163.7 | 781.7 | 112/112 | 83.0% | 147 | 1976 | 23463 | 16208 |
| 99.9% | 399600 | 399511 | 128 | 6412.5 | 62302.0 | 62.482 | 163.7 | 781.7 | 113/119 | 84.9% | 180 | 1911 | 23507 | 14940 |

