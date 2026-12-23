### E1-kv-nvfp4 (config `exp-e1-kv-nvfp4.json`, target 400,000)

- loaded: `cache_max_tokens=400000`, `context={'native': 400000, 'max_positions': 400000, 'elastic_kv_ceiling': 400000}`
- startup: expert cache **10,160 slots** (19.76 GiB VRAM); page-locked complement 18.12 GiB; image encoder 864 MiB pinned RAM; 638 MiB VRAM free after load; elastic KV fits 400000 cells (prompt chunk floor 365 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 100000 | 99924 | 128 | 5867.6 | 17029.9 | 17.269 | 33.4 | 3836.2 | 110/110 | 84.2% | 239 | 23576 | 1629 | 14477 |
| 50.0% | 200000 | 199922 | 128 | 5700.8 | 35069.3 | 35.285 | 83.5 | 1533.8 | 110/112 | 68.1% | 216 | 23492 | 1611 | 12959 |
| 75.0% | 300000 | 299914 | 128 | 5724.2 | 52394.4 | 55.926 | 73.9 | 1731.0 | 116/117 | 66.0% | 3532 | 23508 | 1763 | 11546 |
| 90.0% | 360000 | 359925 | 128 | 5660.7 | 63583.5 | 66.274 | 76.9 | 1664.9 | 111/112 | 63.3% | 2690 | 23514 | 1897 | 9828 |
| 99.9% | 399600 | 399511 | 128 | 5568.4 | 71746.1 | 74.375 | 73.0 | 1754.0 | 114/116 | 49.0% | 2629 | 23514 | 2073 | 9045 |

### E3-ple-direct (config `exp-e3-ple-direct.json`, target 400,000)

- loaded: `cache_max_tokens=400000`, `context={'native': 400000, 'max_positions': 400000, 'elastic_kv_ceiling': 400000}`
- startup: expert cache **10,151 slots** (19.75 GiB VRAM); page-locked complement 19.9 GiB; image encoder 864 MiB pinned RAM; 696 MiB VRAM free after load; elastic KV fits 400000 cells (prompt chunk floor 354 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 100000 | 99924 | 128 | 6124.1 | 16316.6 | 16.612 | 121.5 | 1053.8 | 109/114 | 85.4% | 295 | 23586 | 1830 | 22743 |
| 50.0% | 200000 | 199922 | 128 | 5862.1 | 34104.1 | 36.528 | 74.9 | 1709.2 | 116/119 | 64.0% | 2424 | 23514 | 1819 | 21123 |
| 75.0% | 300000 | 299914 | 128 | 5834.8 | 51401.3 | 54.793 | 77.9 | 1642.8 | 110/110 | 57.4% | 3392 | 23514 | 1660 | 20192 |
| 90.0% | 360000 | 359925 | 128 | 5743.4 | 62667.6 | 65.388 | 78.1 | 1638.3 | 112/112 | 55.1% | 2720 | 23514 | 1658 | 18672 |
| 99.9% | 399600 | 399511 | 128 | 5694.5 | 70157.4 | 72.744 | 74.1 | 1727.2 | 113/119 | 58.3% | 2587 | 23514 | 1659 | 17173 |

### E4-k8v4 (config `exp-e4-kv-k8v4.json`, target 400,000)

- loaded: `cache_max_tokens=400000`, `context={'native': 400000, 'max_positions': 400000, 'elastic_kv_ceiling': 400000}`
- startup: expert cache **10,157 slots** (19.76 GiB VRAM); page-locked complement 19.01 GiB; image encoder 864 MiB pinned RAM; 692 MiB VRAM free after load; elastic KV fits 400000 cells (prompt chunk floor 365 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 100000 | 99924 | 128 | 4232.4 | 23609.2 | 23.865 | 301.0 | 425.2 | 109/111 | 99.9% | 256 | 23634 | 1784 | 13306 |
| 50.0% | 200000 | 199922 | 128 | 4397.0 | 45468.3 | 45.615 | 282.7 | 452.7 | 109/119 | 99.8% | 147 | 23626 | 1719 | 12432 |
| 75.0% | 300000 | 299914 | 128 | 4580.7 | 65473.5 | 65.654 | 291.2 | 439.6 | 110/110 | 99.4% | 180 | 23616 | 1715 | 11789 |
| 90.0% | 360000 | 359925 | 128 | 4582.1 | 78550.7 | 78.685 | 285.7 | 448.1 | 112/112 | 99.4% | 134 | 23590 | 1889 | 10573 |
| 99.9% | 399600 | 399511 | 128 | 4589.6 | 87046.3 | 87.144 | 284.7 | 449.6 | 112/112 | 99.5% | 98 | 23626 | 1604 | 9785 |

