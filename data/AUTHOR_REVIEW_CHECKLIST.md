# 作者校对清单

不需要在开始开发 Agent 系统前完成全部校对。建议按影响顺序处理。

## P0：影响论文结论

- [ ] 确认六个子系统槽位是否与原实验一致。
- [ ] 确认 Table 2 的 8 个模块 ID、名称和作用。
- [ ] 确认 `CTRL-GUIDE-LINK` 的提供/需求关系。
- [ ] 确认低成本反车队场景的参考方案。
- [ ] 判断 `GDS-SEEK-IIR` 作为单独 Guidance 选择是否应始终视为接口不闭合。

## P1：影响检索与消融

- [ ] 校对 Figure 5 中七个 Warhead ID 的真实全称。
- [ ] 校对 `WHD-SC-500` 是否适合作为 shaped-charge community 的重建 ID。
- [ ] 检查每个模块的 capability tags 是否会造成明显关键词泄漏。
- [ ] 检查每个测试任务的 distractor 是否足够相似且确实不满足要求。
- [ ] 为当前只有一个有效组合的任务补充允许的替代组合。

## P2：影响数据发布质量

- [ ] 校对概念 cost/reliability/environment 等级。
- [ ] 校对合成接口名称和闭合规则。
- [ ] 确认 10 个测试场景覆盖范围是否接近原实验。
- [ ] 决定数据集对外许可证。
- [ ] 将确认内容的来源等级改为 `author_confirmed`。

## 校对方法

不要直接修改生成文件；优先修改：

```text
scripts/dataset/reconstructed_v1_source.py
```

然后重新运行构建和校验脚本，以保持 Gold、KG、检索文档和哈希同步。
