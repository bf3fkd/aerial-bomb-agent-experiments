# Aerial Bomb Agent Experiments

本仓库由论文作者之一维护，是论文 *A Model-Based Systems Engineering- and Large Language Model-Driven Method for Intelligent Generation of Aerial Bomb Design Solution*（JCISE，2026，[DOI: 10.1115/1.4070795](https://doi.org/10.1115/1.4070795)）的可复现实验工程与重建研究基准。

项目通过统一接口比较 Full-context CoT、经典 Flat RAG、GraphRAG、层次知识索引、层次推理及完整论文方法，服务于毕业论文实验、方法消融和组内技术交流。

## 当前状态

- 已完成：问题定义、实验方法阶梯、统一接口 v1、公开数据/Gold 隔离仓库、单任务运行、方法注册、完整 JSONL Trace、独立确定性评价、B0 Full-context CoT 的 Mock 与真实单任务验证、阿里云百炼兼容 Provider，以及 `reconstructed-v1.0.0` 数据集。
- 尚未开始：B1 及后续 Agent/RAG 方法、批量实验和正式结果分析。
- 当前边界：仅研究概念级模块选择、需求匹配与兼容性验证，不纳入敏感制造参数或操作流程。

## 核心决定

1. 不从零实现所有基础设施，但实验契约、方法逻辑和评价规则由本项目掌握。
2. 所有方法通过统一的 `DesignMethod` 接口运行，内部实现可以完全不同。
3. 第一版先实现 Full-context CoT 和经典 Flat RAG，再逐步增加 GraphRAG、层次索引和层次推理。
4. 论文所需“记忆”采用单次运行内的结构化工作状态，不等同于聊天历史。
5. 只采用可本地运行的开源基础组件；云服务不得成为必需依赖。
6. Trace、版本、耗时、Token 和评价结果从第一版开始记录。

## 文档导航

- [讨论结论与项目范围](docs/00-discussion-baseline.md)
- [实验方法阶梯](docs/01-experiment-methods.md)
- [统一接口与系统架构](docs/02-system-architecture.md)
- [开源技术栈与许可证](docs/03-open-source-stack.md)
- [评价与复现实验规范](docs/04-evaluation-protocol.md)
- [Agent 阶段映射与记忆设计](docs/05-agent-stage-mapping.md)
- [数据重建说明](docs/06-dataset-reconstruction.md)
- [Git 开发工作流](docs/07-git-workflow.md)
- [数据集使用说明](data/README.md)
- [Dataset Card](data/dataset_card.md)
- [作者校对清单](data/AUTHOR_REVIEW_CHECKLIST.md)
- [reconstructed-v1.0.0 质量报告](reports/reconstructed-v1.0.0-quality.md)

## 参考论文

Wenqiang Yuan et al., *A Model-Based Systems Engineering- and Large Language Model-Driven Method for Intelligent Generation of Aerial Bomb Design Solution*, Journal of Computing and Information Science in Engineering, 2026, DOI: `10.1115/1.4070795`。

本机论文路径：`/Users/wangkaidi/Desktop/杭电/sci论文accepted/jcise-25-1403.pdf`。

## 下一步

1. 实现 B1 Flat RAG，并验证检索和实体链接指标。
3. 逐步增加 GraphRAG、层次索引和层次推理方法。
4. 建立批量实验配置、结果聚合与可复现报告。
5. 在 Agent 开发并行进行时，按校对清单逐步修订数据集。

## 常用检查

首次建立隔离环境：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
```

执行完整验证：

```bash
make verify PYTHON=.venv/bin/python
```

该命令会重新构建数据、生成质量报告并运行全部测试。

## B0 单任务运行

B0 将公开方法视图中的全部 33 个模块注入同一次模型调用，最终方案仍由独立评价器读取 Gold 判定。先在当前 shell 配置百炼密钥：

```bash
export DASHSCOPE_API_KEY="your-rotated-key"
```

运行一个开发任务：

```bash
PYTHONPATH=src .venv/bin/python scripts/run_b0.py
```

命令默认使用 300 秒超时和 8192 输出 tokens。它会在标准输出打印统一 `DesignResult` 和 `EvaluationReport`，并将完整 RunConfig、Prompt、`reasoning_content`、原始回答、规范化结果、独立评价、Token 与错误写入被 Git 忽略的 `runs/b0-trace.jsonl`。不要在包含秘密信息的需求上启用 Full Trace。
