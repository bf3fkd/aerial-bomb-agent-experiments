# Scripts

脚本按职责分组，避免数据构建代码与后续 Agent/实验运行代码混在一起。

```text
scripts/
└── dataset/        reconstructed-v1.0.0 的来源定义、构建和校验
```

后续建议新增：

```text
scripts/
├── dataset/
├── experiments/    批量实验入口
└── maintenance/    迁移、清理和发布辅助脚本
```

核心业务实现不放在 `scripts/`，而应放入未来的 `src/aerial_bomb_agent/` 包中。

