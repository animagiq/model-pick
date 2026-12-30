# 系统架构与环境核对（Architecture）

## 1. 本机实测背景核对（2026-12-14 实测）

在项目初始化阶段，已在本机对 magpie 网关、本地配置与外部公开数据源完成只读核对：

### 1.1 magpie 本地配置与网关状态
- **配置文件**：`C:\Users\83494\.config\magpie\providers.json`（UTF-8 编码，含中文群组名如 `免费切换`，读写必须显式指定 `utf-8`）。
- **目标模型组**：`providers.json` 中同时维护多个免费模型组（由 `config/model-pick.toml` 的 `[[groups]]` 声明）：
  - `free-loop`（多模态：`required_input_modality = "image"`）：`routing = "drain"`，`context = 512000`
  - `free-text-loop`（纯文本：`exclude_input_modalities = ["image"]`，仅收纯文本模型）：仅维护其 `members`，保留既有组属性
- **运行期网关**：`http://127.0.0.1:3425/v1/models` 可达（返回 15 个模型），包含 `group/free-loop` 及上述成员。
- **调度间隔基准**：小时制，最小 0.5 小时，默认 0.5 小时。`~/.config/magpie/our-free-model/settings.json` 中的 `probeIntervalMinutes = 15` 仅为 magpie 侧历史探活基准，本工具巡检间隔不再按分钟对齐。
- **路由写接口初探**：`GET http://127.0.0.1:3425/v1/magpie/route` 返回 HTTP 400（并非只读查询接口）；后续实施阶段将确认 magpie 是否暴露安全的组写 API，若无则采用 `providers.json` 原子写入方案。

### 1.2 关键核对结论：magpie 对“未列出模型”的路由行为
通过向 `http://127.0.0.1:3425/v1/chat/completions` 发送最小请求实测，发现 magpie 对未出现在 `provider.models` 中的模型存在**两类截然不同的行为**：

1. **位于 `provider.pickedFrom`（magpie 已知目录）但未勾选进 `provider.models` 的模型 → magpie 本地拦截并返回 HTTP 403**
   - 实测 `openrouter/nvidia/nemotron-3.5-super-vl:free`：
     `HTTP 403`: `"model openrouter/nvidia/nemotron-3.5-super-vl:free is not one of the models ticked for OpenRouter in magpie, so magpie doesn't send it there; tick nvidia/nemotron-3.5-super-vl:free in that provider's models to use it, or ask for one that is ticked"`
   - 实测 `opencode-zen/nemotron-3.5-super-vl-free`：
     `HTTP 403`: `"model opencode-zen/nemotron-3.5-super-vl-free is not one of the models ticked for OpenCode Zen in magpie, so magpie doesn't send it there; tick nemotron-3.5-super-vl-free in that provider's models to use it, or ask for one that is ticked"`
2. **既不在 `provider.models` 也不在 `provider.pickedFrom` 的未知模型 → magpie 直接透传至上游，返回上游 HTTP 400**
   - 实测 `openrouter/nonexistent-dummy-xyz:free`：返回 OpenRouter 上游 `HTTP 400`（`not a valid model ID`）。
   - 实测 `opencode-zen/nonexistent-dummy-xyz`：返回 OpenCode Zen 上游 `HTTP 400`（`Model is unavailable`）。

**架构推论与约束**：
- 当前 `providers.json` 中，`openrouter.models` 仅勾选了 `["meta/muse-ember-1.1:free"]`，`opencode-zen.models` 仅勾选了 `["deepseek-v4.1-flash-free", "muse-ember-1.1-free"]`，而它们各自的 `pickedFrom` 中包含大量候选免费模型。
- 如果脚本仅更新 `groups[id=...].members` 而不处理 `provider.models`，**通过 magpie 网关对新发现模型做探活会直接收到 magpie 的 HTTP 403 拦截**；同时需在 Phase 1 验证各组在实际请求时是否也会受 `provider.models` 勾选检查约束。
- 因此设计上预留可配置策略 `reconciliation.sync_provider_models`（以及针对未勾选模型的探活路径设计），保证加入受管组的成员在 magpie 中可被真实路由，同时绝不改动 Pi 侧配置。

### 1.3 探活兜底直连与代理出口

- 探活首选经 magpie 网关（`{base_url}/chat/completions`，默认 `http://127.0.0.1:3425/v1`），该请求走本机直连，不受代理影响。
- 仅当网关返回 **403 model unticked** 且 `reconciliation.sync_provider_models = true` 时，才会改用 `provider.chat` + `provider.key` 兜底直连上游（`adapters/magpie.py:probe_single_model`）。
- 这条兜底直连的出站代理由 `[probe]` 的 `upstream_proxy_host` / `upstream_proxy_port` / `upstream_proxy_username` / password 显式指定（认证可留空）。`upstream_proxy_host` 留空表示沿用进程环境变量 `HTTP(S)_PROXY`；填写后由 `urllib` 的显式 `ProxyHandler` 完全接管，**不再读取环境变量**（`adapters/http.py:_open_url`）。
- 代理只作用于该直连请求，**不做多出口轮换、重试或逐请求路由**，符合本仓库的红线 2。
- 403 本身无法靠换代理消除：它表示 magpie 侧该模型未被勾选进 `provider.models`。要消除 403 只能扩大勾选范围（属于对账业务变更，需显式授权）；即便勾选成功，上游额度耗尽带来的 429 仍会照常出现。

---

## 2. 外部数据源契约（已实测）

| 数据源 | 访问入口 | 实测状态 | 关键字段映射 |
| --- | --- | --- | --- |
| OpenRouter 目录 | `https://openrouter.ai/api/v1/models` | HTTP 200 | `id`, `context_length`, `pricing.prompt/completion`, `architecture.input_modalities/output_modalities`, `supported_parameters` |
| OpenCode Zen 目录 | `https://opencode.ai/zen/v1/models` | HTTP 200 | `id`, `canonical_id`, `type`, `limit.context`, `cost.text.input/output.price`, `modalities.input`（MIME 如 `image/png`）, `modalities.output`, `capabilities.tools.supported`, `capabilities.reasoning.supported` |
| Kilo Gateway 目录 | `https://api.kilo.ai/api/gateway/models` | HTTP 200 | 与 OpenRouter 兼容结构，发现免费模型（排除 `kilo-auto/free` 聚合伪模型） |
| Artificial Analysis | `https://artificialanalysis.ai/leaderboards/models` | HTTP 200 | 抽取 `intelligenceIndex`（默认权重 `0.50`）等公开榜单指标 |
| Terminal-Bench 榜 | `https://www.tbench.ai/leaderboard` | HTTP 200（Next.js RSC 页面） | 解析版本声明及对应榜单行，自动跟随最新版本（默认权重 `0.35`） |
| LMArena WebDev | 主站受限时回退 Hugging Face `lmarena-ai/leaderboard-dataset` | HF API HTTP 200（含 `webdev/latest-00000-of-00001.parquet`） | 免 API key 读取 `webdev` split/parquet 公开数据（默认权重 `0.15`） |

---

## 3. 多组单轮流水线与模块划分

```text
单轮 run_once():
  1) 一次目录发现（OpenRouter + OpenCode Zen + Kilo Gateway，去重汇总）
  2) 按 [[groups]] 逐组互斥过滤（free-loop 要求 image 输入；free-text-loop 排除 image 输入）
  3) 对所有入围组并集做一次 3 源榜单严格匹配与综合评分（若 require_scored = true，全榜无分模型跳过探活与入组）
  4) 对有分并集做一次并发轻量探活（每模型只探测一次）
  5) 按组分别执行滞回 / SQLite 手工拖拽锁定对账，并持久化：
     - state/capability-table.json（含 eligibleGroups 与 ranksByGroup）
     - ~/.config/magpie/providers.json（同一次原子事务更新所有启用组）
```

```text
src/model_pick/
├── config.py          # 读取、校验与渲染 TOML 配置（含 [[groups]]、[web] 与动态 interval_hours）
├── pipeline.py        # 单次发现+评分+探活、逐组对账编排与 CycleReport / SSE 事件发射
├── runtime.py         # ControlPlaneCoordinator：单写者锁、Singleflight、可唤醒调度器、分群组手工排序与回滚
├── domain/
│   ├── models.py      # CandidateModel, CapabilityEntry, LeaderboardSnapshot 等纯数据模型
│   ├── filter.py      # 多源目录标准化 + 按 GroupConfig 适配的资格过滤规则
│   ├── normalize.py   # 确定性模型名归一化与严格匹配器
│   ├── scoring.py     # 可配置多源加权评分、版本列管理、无分模型次序规则
│   ├── reconcile.py   # 按组滞回状态机（连续 N 周期）+ 手工锁定融合 + 幂等列表比较
│   └── capability.py  # 能力表投影（含 hysteresis_by_group / eligibleGroups / ranksByGroup）
├── adapters/
│   ├── catalogs.py    # OpenRouter / OpenCode Zen / Kilo Gateway 目录拉取
│   ├── leaderboards.py# Artificial Analysis / Terminal-Bench / LMArena WebDev 抓取解析
│   ├── magpie.py      # magpie 网关探活、上游回退、多组 /v1/models 在线校验
│   ├── manual_order.py# SQLite 手工排序持久化（按 group_id 分组存储）
│   └── storage.py     # 能力表读写、文件锁、TOML/providers.json 多组同事务原子写与备份回滚
├── web/
│   ├── security.py    # 回环地址限定与 Origin/Host CSRF 校验
│   ├── server.py      # ThreadingHTTPServer JSON/SSE API（支持 ?groupId / groupId 参数）
│   └── ui.py          # Scoped Master-Detail Workbench 本地控制面单页界面
└── cli.py             # 主循环入口（--once / --dry-run / --web）与结构化日志
```

---

## 4. 原子写入与手动恢复设计

### 4.1 `providers.json` 原子写入流程
1. **读前校验**：解析现有 `providers.json`，校验所有启用组在 `groups` 中均存在（缺任一组则报错中止，绝不盲目覆盖）。
2. **变更检查**：比对各组 `desired_members` 与当前 `members`（以及 `provider.models` 白名单），全部一致则跳过写入。
3. **时间戳备份**：复制原文件至 `state/backups/providers.json.<YYYYMMDD-HHMMSS>.bak`（UTF-8 原样字节复制）。
4. **临时文件写入与校验**：在同目录写入临时文件 `providers.json.tmp.<pid>`，重新 `json.loads` 校验语法、UTF-8 与关键结构完整性，调用 `fsync`。
5. **原子替换**：使用 `os.replace(tmp_path, providers_path)` 一次提交所有组变更，禁止半截写。
6. **写后网关确认**：请求 `GET http://127.0.0.1:3425/v1/models` 确认所有受管组（如 `group/free-loop`、`group/free-text-loop`）均在线。

### 4.2 手动恢复流程（基线定义）
一旦写入后发现异常，运维人员可通过以下一步恢复（或在 Web 右侧“备份与回滚”点击对应快照一键回滚）：
1. 从 `state/backups/` 找到最近时间戳备份文件 `providers.json.<timestamp>.bak`；
2. 覆盖回 `C:\Users\<user>\.config\magpie\providers.json`；
3. 请求 `http://127.0.0.1:3425/v1/models` 确认受管分组恢复。

## 5. 免费渠道雷达与单点接入（Radar）

- **双源拉取与缓存**：`src/model_pick/adapters/radar.py` 并发（`max_workers=3` + `502/503/504` 有限重试）拉取 `xinrui-z/free-llm`（`_order.json` + 各 `<id>.json`）与 `open-free-llm-api/awesome-freellm-apis`（`README.zh-CN.md`），由 `src/model_pick/domain/radar.py` 按规范别名表确定性合并并缓存在 `state/radar-state.json`（默认 24 小时刷新）。
- **免卡状态可编辑**：每个平台保留上游原始免卡标注（`upstreamCardStatus` / `upstreamAccessLabel`）并支持用户覆盖（`实测免卡` / `实测需卡` / `跟随上游` + 备注），策略变动时可随时更新。
- **原子接入边界**：`POST /api/radar/connect` 校验 CSRF 与 `If-Match` 后，通过 `atomic_upsert_provider` 在同一次时间戳备份 + JSON 校验 + `os.replace` 事务中新增或合并目标 provider（不触碰其他 provider 与任何组属性），且严禁在 HTTP 响应、SSE 事件或日志中回显明文 API Key。
- **单模型 / 单供应商探活与评分**：`POST /api/radar/probe` 对已接入供应商的模型独立执行轻量探活（沿用 `upstream_proxy` 兜底策略），并复用 30 分钟内存榜单快照缓存完成三榜严格归一化评分。
