# 文档导航

本目录存放 `model-pick` 的领域设计、系统架构、工程实施规划与架构决策记录（ADR）。

| 文档 | 用途 |
| --- | --- |
| [GLOSSARY.md](../GLOSSARY.md) | 领域统一语言词汇表（无实现细节） |
| [domain-design.md](./domain-design.md) | 领域边界、核心概念模型、过滤/评分/探活/滞回与对账规则 |
| [architecture.md](./architecture.md) | 系统架构、实测环境核对结论、数据源契约、原子写与恢复机制 |
| [implementation-plan.md](./implementation-plan.md) | 分阶段工程实施路径、交付物清单与验证矩阵 |
| [adr/0001-offline-member-reconciliation-boundary.md](./adr/0001-offline-member-reconciliation-boundary.md) | ADR-0001：只做离线成员对账，不介入请求路径调度 |
| [adr/0002-strict-normalized-leaderboard-matching.md](./adr/0002-strict-normalized-leaderboard-matching.md) | ADR-0002：榜单名称严格归一化匹配，禁止相似猜测 |
