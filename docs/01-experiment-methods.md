# 实验方法阶梯

## 1. 方法矩阵

| ID | 方法 | 知识组织 | 推理方式 | 主要用途 |
|---|---|---|---|---|
| B0 | `full_context_cot` | 全部模块直接放入上下文 | 单次 CoT 生成 | 对齐论文实际 Generic CoT 实现 |
| B1 | `flat_rag` | 平面向量索引 | Top-K 检索 + 单次生成 | 经典 RAG 基线 |
| B2 | `graph_rag` | 通用图索引/子图 | 子图检索与摘要 + 单次生成 | 对齐论文 GraphRAG 基线 |
| A1 | `hier_index_single` | 论文式层次知识索引 | 简单检索/单次生成 | 隔离层次索引贡献 |
| A2 | `flat_hier_reasoning` | 平面模块库 | 层次化选择与剪枝 | 隔离层次推理贡献 |
| Ours | `hier_index_hier_reasoning` | 层次知识索引 | 宏观判断、分支 Evaluator、剪枝、Chief Engineer | 完整论文方法 |

## 2. 推荐开发顺序

### M0：实验骨架

- 定义公共 Schema 和 `DesignMethod`。
- 实现数据版本、RunConfig、Trace 和评价入口。
- 尚不依赖 Agent 框架。

验收条件：一个固定假数据任务可以通过 StubMethod 产生合法 `DesignResult`，评价器能够读取。

### M1：B0 Full-context CoT

- 将全部模块序列化到 Prompt。
- 使用统一结构化输出。
- 记录输入模块数量、Prompt 版本、Token 和结果。

验收条件：输出模块 ID 均可在知识库解析；失败时生成明确的解析报告。

当前实现固定为 `method_id=full_context_cot`、`prompt_version=b0-full-context-v1`。模型 Provider 可替换，但论文配置使用百炼兼容端点的 `deepseek-r1`；同模型公平实验应复用相同配置。

### M2：B1 Flat RAG

- 每个模块生成一份检索文档。
- 建立 Embedding 和平面向量索引。
- 原始需求作为 Query，执行固定 Top-K 检索。
- 检索证据注入统一 Prompt，单次生成方案。

禁止：层次遍历、Agent 循环、自动反思、验证后修复。

验收条件：可计算 Recall@K、正确模块排名、实体链接和最终方案指标。

当前实现固定为 `method_id=flat_rag`、`prompt_version=b1-flat-rag-v1`。论文默认配置为百炼兼容 `deepseek-v3`、`text-embedding-v3`、1024 维和全局 Top-K=10；生成模型与 Embedding Provider 均通过协议注入，核心方法和自动化测试不需要云服务。

严格 B1 使用项目内精确余弦检索，不引入向量数据库。文档索引以数据集哈希、`retrieval-document-v1`、Provider ID/版本、Embedding 模型和维度作为缓存身份，持久化为 `flat-rag-index-cache-v1`；Top-K、Prompt 和 LLM 配置不进入缓存身份。文档向量可跨任务复用，每个任务仍实时生成 Query 向量。

单任务真实 smoke test 已验证云端适配器、缓存、检索、生成、Trace 和独立评价的完整数据流。开发任务的检索 `Recall@10=0.8571`、MRR=1、必需子系统覆盖率=1、实体链接准确率=1；最终组合违反槽位能力与接口闭合规则，因此评价失败。这是 baseline 的可测量输出，不通过重试或评价反馈自动修复。

### M3：B2 GraphRAG

- 将开源 Microsoft GraphRAG 包装为独立方法适配器。
- 固定索引配置和版本。
- 将检索子图序列化后交给同类生成模型。

验收条件：GraphRAG 特有结果进入 Trace，最终结果仍满足公共 Schema。

### M4：A1 层次索引消融

- 确定性映射知识图谱。
- 节点描述、Embedding、HDBSCAN 社区树。
- 自底向上社区摘要。
- 使用简单检索或单次生成，不执行逐层 Evaluator。

验收条件：社区树、父子关系、叶节点和摘要均可追溯到原始模块。

### M5：A2 层次推理消融

- 在平面知识库上组织预定义或动态分层选择流程。
- 引入结构化工作状态、分支上下文、评分和剪枝。
- 最终由 Chief Engineer 角色选择模块。

验收条件：每次剪枝均保存输入、评分、阈值、理由和状态变更。

### M6：完整方法

- 合并层次知识索引和层次推理。
- 保持 A1、A2 与完整方法共享同一份核心组件，避免复制后产生实现漂移。

验收条件：在统一任务集上生成完整实验矩阵，并能够按方法、任务、重复轮次聚合指标。

## 3. 可选增强实验

- B1a：全局 Top-K Flat RAG。
- B1b：按子系统分别检索后合并证据。
- B1c：混合 BM25 + 向量检索。
- 规模实验：加入相似模块和无关干扰模块，观察从 33 项扩大后的性能变化。
- 模型公平实验：所有方法使用同一 LLM。
- 论文配置复现实验：按论文分别使用其指定模型。

这些增强必须作为新的方法 ID 或配置维度记录，不能覆盖 B1 的严格基线定义。
