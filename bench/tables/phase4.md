### A-200k (config `bench-a-200k.json`, target 200,000)

- loaded: `cache_max_tokens=200000`, `context={'native': 200000, 'max_positions': 200000, 'elastic_kv_ceiling': 200000}`
- startup: expert cache **10,154 slots** (19.75 GiB VRAM); page-locked complement 17.64 GiB; image encoder 864 MiB pinned RAM; 696 MiB VRAM free after load; elastic KV fits 200000 cells (prompt chunk floor 328 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 50000 | 49929 | 128 | 7111.2 | 7021.2 | 7.253 | 134.0 | 955.3 | 112/112 | 79.1% | 232 | 23694 | 1599 | 10675 |
| 50.0% | 100000 | 99921 | 128 | 6033.9 | 16559.9 | 19.992 | 138.5 | 924.0 | 116/116 | 81.9% | 3432 | 23514 | 1622 | 9935 |
| 75.0% | 150000 | 149910 | 128 | 6041.6 | 24813.1 | 27.449 | 129.4 | 988.9 | 112/112 | 80.2% | 2636 | 23514 | 1775 | 9114 |
| 90.0% | 180000 | 179914 | 128 | 5878.4 | 30606.0 | 33.254 | 71.3 | 1795.7 | 106/123 | 70.1% | 2648 | 23482 | 1705 | 8096 |
| 99.9% | 199800 | 199720 | 128 | 5788.3 | 34504.3 | 37.073 | 72.8 | 1757.5 | 112/121 | 59.4% | 2569 | 23514 | 1703 | 7200 |

### B-300k (config `bench-b-300k.json`, target 300,000)

- loaded: `cache_max_tokens=300000`, `context={'native': 300000, 'max_positions': 300000, 'elastic_kv_ceiling': 300000}`
- startup: expert cache **10,153 slots** (19.75 GiB VRAM); page-locked complement 18.77 GiB; image encoder 864 MiB pinned RAM; 632 MiB VRAM free after load; elastic KV fits 300000 cells (prompt chunk floor 341 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 75000 | 74916 | 128 | 5380.4 | 13923.9 | 14.151 | 87.7 | 1459.7 | 111/111 | 70.3% | 227 | 23514 | 1552 | 9105 |
| 50.0% | 150000 | 149907 | 128 | 6026.8 | 24873.4 | 28.517 | 127.8 | 1001.5 | 112/112 | 80.0% | 3644 | 23514 | 1598 | 8229 |
| 75.0% | 225000 | 224930 | 128 | 5889.7 | 38190.4 | 40.784 | 83.1 | 1540.1 | 112/119 | 72.7% | 2594 | 23514 | 1829 | 6716 |
| 90.0% | 270000 | 269910 | 128 | 5742.4 | 47003.1 | 49.57 | 75.4 | 1698.2 | 112/112 | 47.3% | 2567 | 23514 | 1778 | 6887 |
| 99.9% | 299700 | 299618 | 128 | 5755.6 | 52056.6 | 55.436 | 73.4 | 1744.7 | 113/119 | 62.5% | 3379 | 23514 | 1711 | 6361 |

### C-350k (config `bench-c-350k.json`, target 350,000)

- loaded: `cache_max_tokens=350000`, `context={'native': 350000, 'max_positions': 350000, 'elastic_kv_ceiling': 350000}`
- startup: expert cache **10,151 slots** (19.75 GiB VRAM); page-locked complement 19.34 GiB; image encoder 864 MiB pinned RAM; 696 MiB VRAM free after load; elastic KV fits 350000 cells (prompt chunk floor 347 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 87500 | 87416 | 128 | 6188.7 | 14125.1 | 14.385 | 131.5 | 973.3 | 116/119 | 87.0% | 260 | 23514 | 1684 | 10250 |
| 50.0% | 175000 | 174918 | 128 | 5927.4 | 29510.0 | 31.593 | 103.8 | 1233.7 | 112/112 | 74.3% | 2083 | 23514 | 1742 | 9022 |
| 75.0% | 262500 | 262416 | 128 | 5797.1 | 45266.5 | 48.416 | 77.2 | 1657.1 | 112/112 | 51.6% | 3150 | 23514 | 1775 | 7221 |
| 90.0% | 315000 | 314925 | 128 | 5749.4 | 54775.2 | 57.9 | 77.9 | 1643.4 | 112/112 | 54.5% | 3125 | 23514 | 1750 | 5713 |
| 99.9% | 349650 | 349569 | 128 | 5725.6 | 61053.8 | 63.959 | 69.4 | 1844.4 | 114/126 | 60.0% | 2905 | 23514 | 1716 | 5021 |

### D-400k (config `bench-d-400k.json`, target 400,000)

- loaded: `cache_max_tokens=400000`, `context={'native': 400000, 'max_positions': 400000, 'elastic_kv_ceiling': 400000}`
- startup: expert cache **10,151 slots** (19.75 GiB VRAM); page-locked complement 19.9 GiB; image encoder 864 MiB pinned RAM; 696 MiB VRAM free after load; elastic KV fits 400000 cells (prompt chunk floor 354 slots)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 100000 | 99924 | 128 | 6074.7 | 16449.1 | 16.743 | 120.0 | 1067.1 | 109/114 | 85.4% | 294 | 23578 | 1699 | 9836 |
| 50.0% | 200000 | 199922 | 128 | 5839.3 | 34237.2 | 36.63 | 74.6 | 1716.6 | 116/119 | 64.0% | 2393 | 23514 | 1686 | 8182 |
| 75.0% | 300000 | 299914 | 128 | 5812.9 | 51594.5 | 55.057 | 76.8 | 1666.5 | 110/110 | 57.4% | 3462 | 23514 | 1684 | 7062 |
| 90.0% | 360000 | 359925 | 128 | 5720.1 | 62922.7 | 65.35 | 77.5 | 1651.3 | 112/112 | 55.1% | 2427 | 23514 | 1631 | 5877 |
| 99.9% | 399600 | 399511 | 128 | 5677.2 | 70371.6 | 72.992 | 73.3 | 1747.4 | 113/119 | 58.3% | 2620 | 23514 | 1514 | 6666 |

