# Aerial Bomb Agent Experiments

面向毕业论文实验的可复现 Agent/RAG 研究工程，用统一接口比较 Full-context CoT、经典 Flat RAG、GraphRAG、层次知识索引、层次推理及完整论文方法。

## 当前状态

- 已完成：问题定义、实验方法阶梯、统一接口方向、记忆模型、开源技术选型、评价原则，以及 `reconstructed-v1.0.0` 数据集。
- 尚未开始：Agent 方法代码、Prompt 定稿、模型接入和正式实验。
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

1. 固化模块、任务、约束、方案和评价结果的 Pydantic Schema。
2. 建立最小 Python 工程和依赖锁文件。
3. 用开发场景跑通 B0 Full-context CoT。
4. 实现 B1 Flat RAG，并验证检索和实体链接指标。
5. 在 Agent 开发并行进行时，按校对清单逐步修订数据集。

## 常用检查

```bash
make verify
```

该命令会重新构建数据、生成质量报告并运行全部测试。
