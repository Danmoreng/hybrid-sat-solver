# Batched GPU packed-row measurements

All 180 implementation results matched the independent bit oracle. The CUDA 12.4 build used the GTX 1070 Max-Q, driver 580.178.04 and host GCC 13. The CPU ran on CPU 3. Each shape used 15 repetitions per implementation and the full kernel process had a 30-second wall cap. The measured source tree was `1b195129eeced52b19defcfabe1bc1ca4fee33f7`.

| Matrices | Bytes | CPU (µs) | GPU resident (µs) | GPU with round trip (µs) |
| --- | ---: | ---: | ---: | ---: |
| 1 | 18,432 | 0.59 | 8.75 | 22.09 |
| 16 | 294,912 | 22.76 | 39.13 | 106.62 |
| 128 | 2,359,296 | 220.84 | 158.69 | 637.95 |
| 1,024 | 18,874,368 | 2,159.81 | 630.26 | 4,315.40 |

GPU resident measurements include kernel dispatch and synchronization. The round trip also uploads and downloads every row. Buffer allocation added about 0.11–0.13 ms per shape, and context startup took about 149 ms. Keeping the two largest batches on device sped up the operation, while reintroducing the CPU-owned input and proof rows erased the gain at each size. The observed SAT trail processes much smaller dependent updates and uses the row provenance on the host. The measured kernel therefore does not justify a default offload or an external distributed execution package.

```sh
mkdir -p build/gf2-gpu
nvcc -O3 -std=c++17 -arch=sm_61 -ccbin /usr/bin/g++-13 \
  -Xcompiler=-march=native tools/bench/gf2_gpu.cu -o build/gf2-gpu/compare
timeout 30s taskset -c 3 build/gf2-gpu/compare
```
