# Playground

> 快速验证 Cell / Nexus / Cortex 三库集成

## 结构

```
Playground/
├── CMakeLists.txt          # 顶层构建，通过 Cortex 引入三库
├── CMakePresets.json
├── libs/
│   └── cortex → ../../Cortex   # symlink（内含 Cell + Nexus submodule）
└── src/
    ├── demo_nexus.cpp      # Nexus 异步框架演示（无 root）
    └── demo_cortex.cpp     # Cortex 全栈演示（无 root / --exec 需 root）
```

## 构建

```bash
# 创建 symlink（已完成则跳过）
mkdir -p libs
ln -sfn ../../Cortex libs/cortex

# 配置 & 编译
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
```

## 运行

```bash
# Nexus 异步框架
./build/linux-gcc-debug/demo_nexus

# Cortex（无 root — 注册/ACL/配额/状态）
./build/linux-gcc-debug/demo_cortex

# Cortex（有 root — 包含 Cell 容器执行）
sudo ./build/linux-gcc-debug/demo_cortex --exec
```

## 各 Demo 覆盖内容

| Demo | 验证内容 | 需 root |
|------|---------|---------|
| demo_nexus | Task 创建/等待、链式调用、错误处理、when_all、when_any | 否 |
| demo_cortex | 工具注册、ACL、配额信号量、Agent 状态、冻结/恢复、指标、停机 | 否 |
| demo_cortex --exec | + Cell 容器内工具执行 | 是 |
