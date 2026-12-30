# AGENTS.md

本文件规定在本仓库协作的所有开发者与 AI Agent 必须遵守的架构红线、领域语言规范与工程约束。

## 1. 绝对红线（Hard Constraints）

1. **禁止触碰 Pi 侧配置**：Pi 侧固定认 `group/free-loop`（以及用户在 magpie 既有创建的 `free-text-loop`）。禁止修改 Pi 配置文件、禁止重命名或删除现有组。
2. **只做离线成员维护，不介入请求路径**：禁止在脚本中实现请求时 drain、失败重试、冷却状态机（cooldown）、负载均衡或逐请求路由选择；这些完全交由 magpie 的 `routing: "drain"` 处理。
3. **保留组既有属性**：更新 `providers.json` 时只维护已配置目标组（`free-loop` 与 `free-text-loop`）的 `members`（以及经明确配置允许同步的对应 `provider.models` 白名单），不得篡改 `routing`、`context`、`name`、`note` 等其他字段或其余组/provider 配置。
   - **唯一例外（用户主动触发）**：Web 控制面“免费渠道雷达”的 `POST /api/radar/connect` 被授权在用户明确提交时，向 `providers.json` 原子新增或合并**单个目标 provider**（`id`/`name`/`chat`/`key`/`models`/`website`/`keysUrl`），`DELETE /api/radar/provider` 被授权在用户明确确认时原子移除**单个目标 provider** 及其在受管组（`free-loop` / `free-text-loop`）中的 `<provider_id>/*` 成员，均走同一套“时间戳备份 → 临时文件校验 + `fsync` → `os.replace` → `/v1/models` 校验”流程；不得触碰 Pi 配置、其余 provider 与任何组属性。提交的明文 API Key 严禁出现在 HTTP 响应、SSE 事件、错误信息与日志中，前端仅可见布尔 `hasKey`。
4. **禁止半截写 `providers.json`**：任何对真实 `providers.json` 的写入必须先做变更比对（一致则跳过），再依次执行“带时间戳 UTF-8 备份 → 同目录临时文件写入 → JSON 反序列化校验 + `fsync` → `os.replace` 原子覆盖 → 请求 `/v1/models` 确认 `group/free-loop` 在线”。
5. **免 API Key 与禁猜名原则**：所有榜单数据必须来自免 key 公开数据源（Terminal-Bench 官方页、LMArena 官网或其 Hugging Face 公开数据）；榜单名与模型 ID 必须经确定性归一化后精确匹配，严禁使用模糊匹配或相似度猜测。

## 2. 已验证的本地环境事实（勿自行假设）

- 运行环境：Windows + Python 3.14（项目基线要求 Python >= 3.11），读写本地 JSON（含中文分组名）必须显式使用 `encoding="utf-8"`。
- magpie 网关：`http://127.0.0.1:3425/v1/models` 返回含 `group/free-loop` 的模型列表；`~/.config/magpie/our-free-model/settings.json` 的 `probeIntervalMinutes` 为 `15`。
- **未列出模型路由实测结论**：对于在 `provider.pickedFrom` 中但未勾选进 `provider.models` 的模型，直接经 magpie 请求会返回 **HTTP 403**（提示需先 tick 到 `provider.models`）；未知模型（不在 `pickedFrom` 中）则会透传至上游返回 HTTP 400。后续实现探活与写回逻辑时必须正视这一行为，详见 [docs/architecture.md](docs/architecture.md)。

## 3. 领域与代码分层规范

- **统一语言**：新增或修改领域概念时，须遵循 [GLOSSARY.md](GLOSSARY.md) 的定义；`GLOSSARY.md` 本身只写领域定义，不写代码或部署细节。
- **架构决策**：满足“难逆转 + 缺上下文会困惑 + 存在真实权衡”的决策，精简记录在 `docs/adr/`。
- **纯净核心 vs 外部适配器**：
  - `src/model_pick/domain/` 下只放无 I/O、可单测的纯函数与数据模型（过滤、归一化、评分排序、滞回与对账计算）。
  - `src/model_pick/adapters/` 负责 HTTP 拉取、探活、文件锁/原子读写。
  - 所有单元测试（`tests/`）不得读写真实的 `~/.config/magpie/providers.json`，必须使用 `tmp_path` 与离线 mock 夹具。
- **代码质量检查**：代码变更后应运行 `pytest`（以及 `ruff check` 如已安装），保持函数短小、配置驱动、无重复逻辑。
