# Scripts

脚本按职责分组，避免数据构建代码与后续 Agent/实验运行代码混在一起。

```text
scripts/
├── run_b0.py       B0 Full-context CoT 单任务入口
├── run_b1.py       B1 Flat RAG 单任务入口
└── dataset/        reconstructed-v1.0.0 的来源定义、构建和校验
```

后续建议新增：

```text
scripts/
├── dataset/
├── experiments/    批量实验入口
└── maintenance/    迁移、清理和发布辅助脚本
```

核心业务实现不放在 `scripts/`，而放在 `src/aerial_bomb_agent/` 包中；脚本只负责组装配置、Provider、Trace 和评价入口。

## 单任务实验入口

两个入口都从进程环境读取 `DASHSCOPE_API_KEY`，在标准输出返回统一结果与独立评价，并把 Full Trace 写入 Git 忽略的 `runs/`。核心方法与测试支持 Provider 注入，不要求云服务。

```bash
PYTHONPATH=src .venv/bin/python scripts/run_b0.py
PYTHONPATH=src .venv/bin/python scripts/run_b1.py
```

`run_b1.py` 默认使用 `deepseek-v3`、`text-embedding-v3`、1024 维和全局 Top-K=10。它将 Trace 写入 `runs/b1-trace.jsonl`，将可跨任务复用的文档向量索引写入 `runs/indexes/flat-rag/`；Query 向量仍按任务实时生成。可用 `--help` 查看任务、模型、Top-K、路径、超时和重试参数。

运行入口不得接收命令行明文 Key。Full Trace 含原始需求、证据和模型响应，不适合秘密输入，也不得提交到 Git。
