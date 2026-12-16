# 领域设计（Domain Design）

## 1. 领域边界与问题定位

`model-pick` 处于单一限界上下文（**Free-Loop Group Maintenance**）中，解决的问题是：**在不动 Pi 侧模型绑定、不接管 magpie 运行时请求路径的前提下，定期离线刷新受管免费模型组（当前包括多模态 `free-loop` 与纯文本 `free-text-loop`）的成员集合与优先级顺序。**

### 上下文边界（In Scope vs Out of Scope）

| 归属 | 本项目负责（In Scope） | 由 magpie / Pi 负责（Out of Scope） |
| --- | --- | --- |
| 模型目录发现 | 拉取 `openrouter`、`opencode-zen` 与 `kilo` 公开目录并按组过滤 | 维护其他付费/自有 provider（codex、vankit 等） |
| 能力与榜单评估 | 抓取公开榜单、严格归一化匹配、维护统一能力表并排序 | 请求时根据上下文或用户意图动态选模型 |
| 存活确认 | 每轮对各组候选并集发轻量探活请求 | 请求失败重试、错误退避、冷却状态机（cooldown） |
| 组配置维护 | 按滞回与手工锁定规则分别对账各受管组 `members` | `routing: drain` 排空、负载均衡、请求级转发 |
| 客户端暴露 | 写后校验各受管组在 `/v1/models` 中仍存在 | Pi 侧配置（不改名、不新增模型） |

---

## 2. 核心领域模型

```
Upstream Catalog (openrouter / opencode-zen / kilo)
        │  [1. 发现与按组过滤 ([[groups]])]
        ▼
  Candidate Model (union) ──(严格归一化匹配)──► Leaderboard Score (AA / TB / LMArena)
        │                                       │
        │  [4. 并集单次探活]                      │  [3. 综合排序 + 统一能力表持久化]
        ▼                                       ▼
  Qualified Member ◄─────── 写入 ──────► Capability Table (JSON, 含 eligibleGroups/ranksByGroup)
        │
        │  [5. 按组独立滞回 / 手工排序锁定 + 同事务原子对账]
        ▼
  Target Groups (free-loop.members & free-text-loop.members in providers.json)
```

### 核心对象说明

1. **Candidate Model（候选模型）**
   - 唯一标识：`<source_provider>/<upstream_model_id>`（例如 `opencode-zen/deepseek-v4.1-flash-free`、`openrouter/meta/muse-ember-1.1:free`、`kilo/xiaomi/mimo-v2-pro:free`）。
   - 关键属性：`source_provider`、`upstream_id`、`canonical_id`（若上游提供）、`context_window`、`supports_reasoning`、`supports_tools`、`supports_vision`、`pricing_zero`。
2. **Leaderboard Snapshot（榜单快照）**
   - 每个来源由 `(source_id, version)` 唯一标识（例如 `artificial_analysis@intelligence_index@...`、`terminal_bench@4.1`、`lmarena_webdev@latest`）。
   - 若某来源发布新版本，能力表自动按新版本键追加记录列，不修改排序与存储逻辑。
3. **Capability Table（能力表）**
   - 单一持久化 JSON 文件，记录最新一轮所有并集候选模型的能力画像、探活状态、各榜单来源分数/版本/取分时间、`eligibleGroups` 与 `ranksByGroup`，以及按组存储的滞回跟踪状态（`hysteresis_by_group`）。
4. **Target Group（受管目标组，由 `[[groups]]` 声明）**
   - 例如多模态 `free-loop` 与纯文本 `free-text-loop`；仅维护各自的 `members` 有序列表，保留其余既有字段（`id`、`name`、`note`、`former`、`routing`、`context` 等）。

---

## 3. 核心业务规则

### 规则 A：按组资格过滤（Eligibility per Group）
模型必须**同时满足**以下通用条件：
1. **零费用**：输入与输出单价均为 `0`。
2. **聊天文本输出**：`type` 为聊天模型（若目录提供该字段），且输出模态为 `text`。
3. **组别输入模态隔离（严格互斥，方案 1）**：
   - `free-loop`（`required_input_modality = "image"`）：输入模态必须包含图片；
   - `free-text-loop`（`required_input_modality` 为空、`exclude_input_modalities = ["image"]`）：显式排除支持 `image` 输入的多模态模型，只收纯文本模型，彻底隔离免费额度；
   - （以上规则均可在 `[[groups]]` 或 Web 控制面内调整，默认采用严格互斥隔离）。
4. **工具调用能力**：显式支持 `tools`。
5. **显式排除**：
   - 生图、视频、决策（`decisions` / `decision`）、`embeddings`、`rerank`、`audio` 专用模型；
   - 聚合伪模型（`openrouter/free`、`kilo-auto/free`）及模型 ID 中包含 `-image` 的条目。

### 规则 B：名称归一化与严格匹配
- 目标：在**上游目录模型名**与**榜单模型名**之间建立确定性映射，禁止靠模糊相似度猜名。
- 归一化步骤（两侧使用完全相同的纯函数）：
  1. 去除常见渠道后缀（如 `:free`、`-free`、`:tee`、`:batch` 等免费/路由标签，或保留去前缀后的基础名）；
  2. 去除 provider 命名空间前缀（如 `meta/`、`xiaomi/`、`nvidia/`），同时保留上游提供的 `canonical_id` 归一化值作为候选键；
  3. 统一小写，将连续空白与符号（`_`、`/`、`.`、`-`）归一化为统一分隔形式后进行**精确集合交集匹配**。
- 未命中任何榜单名称的模型记为“无分（`unscored`）”，不得回退模糊匹配。

### 规则 C：可配置评分与排序
- 每个榜单来源拥有配置权重 $w_i$（默认 `artificial_analysis = 0.50`、`terminal_bench = 0.35`、`lmarena_webdev = 0.15`）。
- 榜单原始分值先在各自来源内做可配置的归一化（例如按当期榜单最高分或 min-max 映射至 `[0, 100]`），再按可用权重加权汇总；若某模型仅在一个来源有分，可配置按有效权重重归一化或按全权重折算。
- **强制有分门禁（`require_scored = true`，默认开启）**：任何公开榜单都未命中、综合评分为空的模型**直接跳过探活与入组**（并在能力表中标记 `skipped_unscored`），不占用免费探活额度或组内席位。
- 当 `require_scored = false` 时才按两层排序顺序处理无分模型（`context_window` → `supports_reasoning` → `supports_tools` → 模型 ID 字典序）。

### 规则 D：轻量探活（无冷却状态机）
- 对候选模型发起最小化真实对话请求（`max_tokens` 极小、短提示词），确认当前未下架且未报错。
- 探活失败（HTTP 非 2xx、超时或上游明确返回不可用/下架）的模型**本轮不进入 `free-loop.members`**，但在能力表中保留其记录与失败原因；下一维护周期重新参与全量探测，不建立跨周期冷却封禁状态机。

### 规则 E：组头滞回（Head Hysteresis）
- 设当前 `providers.json` 中 `free-loop.members[0]` 为 $H_{cur}$，本轮按规则排序且探活通过的第一名为 $H_{top}$。
- 若 $H_{cur}$ 仍在“本轮探活通过的候选集”中，且 $H_{top} \neq H_{cur}$：
  - 只有当同一个 $H_{top}$ **连续 2 个周期**（可配置 `head_hysteresis_cycles = 2`）位列第一时，才允许将组头替换为 $H_{top}$；
  - 在未满 2 个周期前，保持 $H_{cur}$ 位于 `members[0]`，其余成员按本轮排序紧随其后。
- 若 $H_{cur}$ 本轮已失效（未通过探活或已不在候选中），则**立即**提升 $H_{top}$ 为新组头并重置连续计数，避免把已知死模型继续留在第一位。

### 规则 F：幂等对账（Reconciliation）
- 计算出最终期望列表 `desired_members` 后，读取目标组当前 `members`。
- 若 `desired_members == current_members`（集合与顺序均一致），**不执行任何写入**。
- 若存在差异且非空，则走安全更新流程；若本轮出现异常导致候选集为空（例如网络全断），**保留现网配置不清空**，只记录告警日志。
