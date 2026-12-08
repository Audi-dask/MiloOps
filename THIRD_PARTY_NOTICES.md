# 第三方许可证

`miloops/prometheus.py` 中的采样步长计算参考并改写自 HolmesGPT 的
`adjust_step_for_max_points`。MiloOps 使用整数步长，并将首尾采样点都纳入
上限。上游代码及其许可声明见下方链接。

- [HolmesGPT 上游文件（2154132de）](https://github.com/HolmesGPT/holmesgpt/blob/2154132de/holmes/plugins/toolsets/prometheus/prometheus.py)
- [Apache License 2.0 原文](LICENSES/Apache-2.0.txt)

这些第三方部分继续适用其上游许可证。Docker 镜像和 Python 依赖各自遵循其发布者提供的许可证。
