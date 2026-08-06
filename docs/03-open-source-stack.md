# 开源技术栈与许可证

核对日期：2026-08-06。正式开发时必须锁定具体版本，并重新核对对应 tag/commit 的许可证。

## 1. 推荐主栈

| 层 | 项目 | 许可证 | 本项目用途 | 是否必需 |
|---|---|---|---|---|
| Schema/API | Pydantic + FastAPI | MIT | 数据校验与统一 API | 是 |
| 状态工作流 | LangGraph | MIT | 层次推理、分支状态、检查点 | M5 起需要 |
| 向量检索 | Qdrant / qdrant-client | Apache-2.0 | Flat RAG 索引和检索 | M2 起需要 |
| 图结构 | NetworkX | BSD-3-Clause | KG、社区树、路径遍历 | M4 起需要 |
| GraphRAG | Microsoft GraphRAG | MIT | B2 对照方法 | M3 需要 |
| 实验追踪 | MLflow | Apache-2.0 | 本地实验记录和指标对比 | 推荐 |

## 2. 选型结论

- LangGraph 只负责状态图与执行，不负责定义论文方法。
- 不把 LangSmith 等云服务设为必需依赖；优先使用本地 SQLite Checkpointer。
- Qdrant 优先采用本地模式，当前数据规模不需要部署独立服务。
- NetworkX 足以承载小规模知识图谱；暂不引入 Neo4j。
- Microsoft GraphRAG 通过 Adapter 接入，避免其配置和 Schema 扩散到核心领域模型。
- MLflow 本地部署只承担实验追踪；若初期过重，可先写 JSONL，但公共 Trace Schema 不变。

## 3. LlamaIndex/Haystack 的位置

LlamaIndex（MIT）和 Haystack（Apache-2.0）都可以实现普通 RAG，但本项目不建议同时引入它们和 LangGraph：

- 会形成重复的 Pipeline、Agent 和状态抽象；
- 增加实验行为被框架默认配置影响的风险；
- 经典 Flat RAG 本身实现量有限，直接使用 Qdrant 客户端更透明。

如果后续团队已有明确技术偏好，可以二选一替换部分检索组件，但必须保持 `DesignMethod` 和评价接口不变。

## 4. 官方来源

- LangGraph: <https://github.com/langchain-ai/langgraph>
- LangGraph License: <https://github.com/langchain-ai/langgraph/blob/main/LICENSE>
- Qdrant: <https://github.com/qdrant/qdrant>
- NetworkX License: <https://github.com/networkx/networkx/blob/main/LICENSE.txt>
- Microsoft GraphRAG: <https://github.com/microsoft/graphrag>
- MLflow License: <https://github.com/mlflow/mlflow/blob/master/LICENSE.txt>
- LlamaIndex: <https://github.com/run-llama/llama_index>
- Haystack: <https://github.com/deepset-ai/haystack>

## 5. 许可证管理要求

正式安装依赖后创建：

```text
LICENSE
THIRD_PARTY_NOTICES.md
docs/dependency-licenses.md
uv.lock
```

对每个直接依赖记录：项目、仓库、版本、commit/tag、许可证、用途。实验期间禁止无锁文件自动升级。

