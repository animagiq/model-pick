# model-pick

离线定时维护 [magpie](http://127.0.0.1:3425/v1) 网关中 **`free-loop`（多模态+工具）** 与 **`free-text-loop`（纯文本+工具）** 两个免费模型组成员与排序的 Python 工具。

> **当前状态**：已完成核心逻辑、适配器、CLI 与本地 Web 控制面（方案 A：单进程后台值守 + 可动态调频控制面）。支持 `--once`、`--dry-run`、小时制常驻循环（默认 0.5 小时，最小 0.5 小时）与 `--web` 控制面。

## 定位与边界

Pi 侧固定且只认 `group/free-loop` 这一虚拟模型，magpie 原生负责 `routing: "drain"`、失败重试、冷却与请求级调度。`model-pick` 只在**请求路径之外**定期完成四件事：

1. **发现**：定期拉取 OpenRouter、opencode-zen 与 Kilo Gateway（可配）免费模型目录。
2. **按组互斥过滤**：仅保留零费用、文本输出、支持 `tools` 的聊天模型（排除生图、视频、decisions、embeddings、rerank、audio、含 `-image` 及聚合伪模型）；其中 `free-loop` 要求包含 `image` 输入（多模态），`free-text-loop` 显式排除 `image` 输入（纯文本额度隔离）。
3. **建表与评分排序**：写入 JSON 能力表（默认 `state/capability-table.json`），依据免 key 公开榜单（Artificial Analysis、Terminal-Bench 最新榜、LMArena WebDev）按可配置权重评分排序；严格归一化精确匹配，不猜名；新榜单版本自动追加列；默认 `require_scored = true` 跳过所有榜单均无分的模型。
4. **探活与安全对账**：轻量请求确认存活后，按“新第一名连续 2 周期才换组头”的滞回规则与 `~/.config/magpie/providers.json` 比对；有差异时才经 API 或“带时间戳备份 + 临时文件校验 + 原子替换”更新，并校验 `group/free-loop` 仍在 `/v1/models` 中。

**明确不做**：请求时排空（drain）、失败重试、冷却状态机（cooldown）、负载均衡、逐请求选模、改动 Pi 侧配置或重命名 `group/free-loop`。

## 项目结构

```text
model-pick/
├── README.md                     # 项目说明与文档入口
├── AGENTS.md                     # 开发者与 AI Agent 协作约束与红线
├── GLOSSARY.md                   # 领域统一词汇表
├── pyproject.toml                # Python 工程与测试/规范配置
├── config/
│   └── model-pick.example.toml   # 可配置规则示例（数据源权重、过滤、探活、滞回）
├── docs/
│   ├── README.md                 # 文档目录索引
│   ├── domain-design.md          # 领域建模与核心业务规则
│   ├── architecture.md           # 系统架构、magpie 实测路由核对、原子写与恢复设计
│   ├── implementation-plan.md    # 分阶段实施计划与验收标准
│   └── adr/                      # 关键架构决策记录
├── src/model_pick/               # Python 源码包
│   ├── config.py                 # TOML 配置加载、校验与序列化
│   ├── pipeline.py               # 单轮维护编排
│   ├── runtime.py                # 单写者协调器（调度循环、Singleflight、SSE、回滚）
│   ├── cli.py                    # CLI 入口（--once / --dry-run / --web / 循环）
│   ├── domain/                   # 纯领域核心（过滤、归一化、评分、滞回、能力表）
│   ├── adapters/                 # HTTP 目录/榜单拉取、magpie 探活、SQLite 手工排序、文件锁与原子存储
│   └── web/                      # 本地 127.0.0.1 控制面 HTTP/SSE 服务与前端页面
├── tests/                        # 单元测试与本地 HTTP 控制面集成测试
└── state/                        # 默认能力表与 providers.json 时间戳备份目录
```

## 快速运行

在仓库根目录执行（纯 Python 标准库实现，Python >= 3.11 即可运行）：

```powershell
# 1. 启动单进程后台值守 + 本地 Web 控制面（默认 http://127.0.0.1:8425）
$env:PYTHONPATH = "src"; python -m model_pick.cli --web

# 2. 只演练一轮（不写 capability-table.json 和 providers.json）
$env:PYTHONPATH = "src"; python -m model_pick.cli --once --dry-run

# 3. 正式执行一轮并退出
$env:PYTHONPATH = "src"; python -m model_pick.cli --once

# 4. 纯 CLI 常驻模式（默认每 0.5 小时执行一轮）
$env:PYTHONPATH = "src"; python -m model_pick.cli

# 5. 运行单元测试与控制面集成测试
$env:PYTHONPATH = "src"; python -m unittest discover -s tests -v
```

### Web 控制面安全与并发边界

- **本地回环限定**：`--web` 仅允许绑定 `127.0.0.1`、`localhost` 或 `::1`（默认 `http://127.0.0.1:8425`），拒绝 `0.0.0.0` 等非回环地址。
- **CSRF 防线**：所有写接口（`POST /api/plan`、`POST /api/run`、`PUT /api/config`、`PUT /api/group/order`、`DELETE /api/group/order`、`POST /api/rollback`）强制校验 `Host` 与 `Origin`/`Referer` 必须匹配本地控制面。
- **多组作用域控制面**：顶部提供 `free-loop`（多模态）与 `free-text-loop`（纯文本）切换器；一轮共享目录发现、三榜评分与去重探活后同时对账两个组。两个组的手工拖拽锁定与滞回各自独立持久化。
- **每日用量与官方计费看板**：顶部可切换至“每日用量与计费”，只读解析 `~/.config/magpie/routing/YYYY-MM-DD.jsonl[.gz]` 中 `group/free-loop`、`group/free-text-loop` 与 `model-pick` 探活的真实 `usage`，按底层原厂模型合并每日 Token 消耗，并按原厂官方定价（含 DeepSeek 免登分时段/缓存价 + 可编辑本地官方单价表与汇率）折算为人民币（CNY）。
- **单写者与防误触**：后台定时循环、手动触发、配置写回与备份回滚共享进程内锁与文件锁；并发同模式触发走 Singleflight 合并；手动实时对账默认带 `45s` 防抖冷却。
- **动态调度间隔**：巡检间隔只用小时单位（禁止分钟配置，如 `interval_minutes`），在网页修改 `interval_hours`（校验 `>= 0.5` 小时，默认 `0.5` 小时）并保存至 `config/model-pick.toml` 后，后台调度线程通过 `threading.Event` 立即唤醒重算下次触发时间，无需重启进程。

可选使用自定义配置（可先复制 `config/model-pick.example.toml` 为 `config/model-pick.toml`）：

```powershell
$env:PYTHONPATH = "src"; python -m model_pick.cli --config config/model-pick.toml --once
```

## 文档索引

- 领域词汇：[GLOSSARY.md](GLOSSARY.md)
- 领域设计：[docs/domain-design.md](docs/domain-design.md)
- 架构与本机核对报告：[docs/architecture.md](docs/architecture.md)
- 工程实施计划：[docs/implementation-plan.md](docs/implementation-plan.md)
- 架构决策记录：[ADR-0001](docs/adr/0001-offline-member-reconciliation-boundary.md) · [ADR-0002](docs/adr/0002-strict-normalized-leaderboard-matching.md)

## 配置、能力表、评分规则与恢复说明

- **能力表路径**：默认写入 [state/capability-table.json](state/capability-table.json)（同时已写入脚本头注释 [cli.py](src/model_pick/cli.py#L3-L8)，可通过 `storage.capability_table_path` 配置）。记录每个候选模型的 `id`、`source`、`contextWindow`、`supportsReasoning`、`supportsTools`、`supportsVision`、`probeStatus`、综合 `score`、`rank`、各榜单版本分列 `scoresByVersion` 以及滞回状态 `hysteresis`。
- **备份位置**：每次实际修改 `~/.config/magpie/providers.json` 前，均先在 `state/backups/` 生成带 UTC 时间戳的 UTF-8 原样备份 `providers.json.<YYYYMMDD-HHMMSS>.bak`，随后写入同目录临时文件、`json.loads` 校验 + `fsync`、`os.replace` 原子替换，并请求 `http://127.0.0.1:3425/v1/models` 确认 `group/free-loop` 在线。
- **评分规则**（均在 [model-pick.example.toml](config/model-pick.example.toml) 可配）：
  - 数据源（均免 API key）：
    1. **Artificial Analysis**（`https://artificialanalysis.ai/leaderboards/models`，默认使用 `intelligenceIndex`，权重 `0.50`）；
    2. **Terminal-Bench 官方页**（自动跟随页面最新版本，当前为 `4.1`，权重 `0.35`）；
    3. **LMArena WebDev 公开数据**（官网 403 时自动回退 Hugging Face `lmarena-ai/leaderboard-dataset` `webdev` split，`category = "overall"`，权重 `0.15`）；
  - 匹配：仅做大小写、前缀/免费标签与符号统一后的确定性精确匹配，未命中记为无分，禁止猜名；
  - 聚合与排序：各来源先按该榜最高分归一化到 `0–100` 再按权重加权；有分者严格排在无分者之前，无分者按 `contextWindow` → `supportsReasoning` → `supportsTools` 排序。
- **组头滞回**：当前组头若仍在探活通过集合中，新第一名须**连续 2 个周期**排名第一才替换组头；若原组头本轮探活失败或被移除，则立即切换。
- **手动恢复 `providers.json`**：
  1. 在 `state/backups/` 中找到最近一次备份 `providers.json.<YYYYMMDD-HHMMSS>.bak`；
  2. 复制覆盖回 `~/.config/magpie/providers.json`（例如 PowerShell：`Copy-Item state\backups\providers.json.<timestamp>.bak "$HOME\.config\magpie\providers.json" -Force`）；
  3. 请求 `http://127.0.0.1:3425/v1/models` 确认 `group/free-loop` 恢复。
