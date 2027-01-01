# 测试用例

每个测试用例是一个子目录，C 源码放在该子目录的 `src/` 下：

```
test/
  helpers/
    program.py        # 加载 .bin、构建 program/data memory、运行到 done
    setup.py
    memory.py
    format.py
    logger.py
    raster.py         # 光栅化测试的采样校验与图片导出
    raster_kernel.h   # 分辨率无关的分支无关光栅化内核
  <case>/
    __init__.py
    test_<case>.py    # 只写 data / threads / 二进制名
    src/
      <case>.c
      start.s
```

源码目录只保存输入。所有 `.s/.o/.elf/.bin` 以及光栅化图片都写入
`cmake-build-abyss/test/<case>/`。

光栅化用例共有 `raster16x16`、`raster32x32`、`raster64x64`、
`raster128x128`、`raster256x256`、`raster512x512`、`raster1024x1024` 七种分辨率。
三角形顶点可用 `RASTER_AX/.../RASTER_CY` 宏调整，具体写法见
`tools/README.md` 的“调整三角形顶点”一节。

## 运行

```bash
# 独立部署 Python 环境
python3 tools/bootstrap_python_env.py --check

# CMake 配置、构建全部 kernel/Verilator 模型并运行 CTest
cmake --preset abyss
cmake --build --preset abyss-tests
ctest --preset abyss

# 单个目标
cmake --build --preset abyss-matadd
ctest --preset abyss -R '^matadd$'
```

所有 CTest 用例都依赖 `abyss-build-artifacts` fixture，会先调用 Ninja
构建 `abyss-tests-build`，因此直接在 CLion 中运行单个测试也能获得完整
Verilator 模型和对应 `.bin`。

RTL 配置为 4 个 core、每个 core 8 线程/块。所有仿真统一使用 Verilator；
CMake 配置阶段生成 `cmake-build-abyss/verilator/gpu.v` 和 Verilator C++ 模型，
Ninja 负责编译模型和各 kernel，CTest 负责运行。

实测（8 lane / 4 core 配置，单位秒）：

| 用例 | 时间 |
| - | - |
| `raster128x128` | 约 29 s |
| `icache` | 约 23.5 s |
| `raster32x32` | 约 1.8 s |
| `raster16x16` | 约 0.8 s |
| `matadd` 等标量用例 | 约 0.8 s |

测试产物位于 `cmake-build-abyss/test/<case>/`，包括 `.s`、`.o`、`.elf` 和 `.bin`；
光栅化用例同时生成 `.png` 和 `.pixels.bin`。源码树里不再生成测试产物。

Python 功能模拟（`tools/run_abyss.py`、`tools/render_raster.py`）已标记为过时，
禁止用于测试验证或生成验收图片。

### RTL 性能分析

配置时开启 `ABYSS_ENABLE_PROFILE` 可以统计每个 core 的状态周期和已发射指令：

```bash
cmake --preset abyss -DABYSS_ENABLE_PROFILE=ON
cmake --build --preset abyss --target abyss-test-raster64x64
```

输出包含 `IDLE` / `FETCH` / `DECODE` / `REQUEST` / `WAIT` / `EXECUTE` /
`UPDATE` 的周期占比、指令类型计数和 LSU 阻塞线程周期，可直接用于定位瓶颈。

`abyss-test-matadd` 的处理流程完全由 `CMakeLists.txt` 定义：

1. 用 `clang --target=abyss -O2 -fno-vectorize -fno-slp-vectorize -c` 编译
   `src/matadd.c`，用 `llvm-mc -arch=abyss` 汇编 `src/start.s`；
2. 用 `ld.lld --image-base=0 -Ttext=0 -e _start` 链接成
   `cmake-build-abyss/test/matadd/matadd.elf`，再提取 `.bin`；
3. 使用 CMake 生成并编译的共享 Verilator 模型；
4. Python 入口通过 `test/helpers/program.py` 直接加载 `.bin`。

## 测试入口写法

入口只需要提供原来的内存参数和二进制产物名：

```python
import cocotb

from ..helpers.program import run_case


@cocotb.test()
async def test_matadd(dut):
    data = [
        0, 1, 2, 3, 4, 5, 6, 7,  # A
        0, 1, 2, 3, 4, 5, 6, 7,  # B
    ]

    data_memory, _ = await run_case(
        dut,
        "matadd",        # 对应 CMake 构建目录中的 matadd.bin
        data=data,
        threads=8,
        display=24,
    )

    expected = [a + b for a, b in zip(data[0:8], data[8:16])]
    for i, value in enumerate(expected):
        result = data_memory.memory[i + 16]
        assert result == value, f"C[{i}] expected {value}, got {result}"
```

`run_case` 负责：

- 从 CMake 构建目录的 `<case>/<binary>.bin`（或 `.o`）加载程序；
- 创建 `program`/`data` memory；
- 调用 `setup` 做时钟、复位、加载、启动；
- 跑到 `dut.done == 1`，返回 `data_memory` 和周期数。

## 新增用例

1. 新建 `test/<name>/src/<name>.c` 和 `test/<name>/src/start.s`；
2. 新建 `test/<name>/test_<name>.py`，按上面的写法调用 `run_case(dut, "<name>", ...)`；
3. 新建空的 `test/<name>/__init__.py`；
4. 重新运行 `cmake --preset abyss`。CMake 会自动发现完整测试并创建
   `abyss-test-<name>` 与同名 CTest 用例。
