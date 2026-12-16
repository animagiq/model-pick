# 工程实施计划（Implementation Plan）

## Phase 0：工程初始化与领域建模（当前阶段）
- [x] 本机核对 `providers.json`、`our-free-model/settings.json`、`http://127.0.0.1:3425/v1/models`
- [x] 实测 magpie 对未勾选模型的 403 拦截行为与未收录模型的透传行为
- [x] 实测 OpenRouter、OpenCode Zen、Terminal-Bench 与 Hugging Face `lmarena-ai/leaderboard-dataset` 可达性
- [x] 初始化目录结构、`pyproject.toml`、`GLOSSARY.md`、`README.md`、`AGENTS.md` 与 `docs/`

## Phase 1：外部数据契约与 magpie 写入面精测（已完成）
- [x] 解析 `tbench.ai/leaderboard` RSC payload 中版本与具体评分行结构，实现自动识别最新版本提取。
- [x] 验证 Hugging Face `lmarena-ai/leaderboard-dataset` `webdev` split 经 Datasets Server JSON API 免依赖分页读取。
- [x] 确认 `http://127.0.0.1:3425/` 暴露路由列表且无组写 API，确定走 `providers.json` 原子写入，并实测 `pickedFrom` 未勾选模型的 403 行为与对应处理策略。

## Phase 2：纯领域核心实现与单元测试（已完成）
- [x] 实现 `filter.py`、`normalize.py`、`scoring.py`、`reconcile.py`、`capability.py`。
- [x] 编写覆盖过滤边界、严格归一化防碰撞、新榜单版本自动追列、2 周期滞回与失效立即切头的单元测试。

## Phase 3：适配器、探活与原子写入链路（已完成）
- [x] 实现 `catalogs.py`、`leaderboards.py`、`magpie.py`、`storage.py`、`pipeline.py`、`cli.py`。
- [x] 本地离线单元测试与实网 `--once --dry-run` 验证通过。

## Phase 4：本地 Web 控制面（已完成）
- [x] 实现 `ControlPlaneCoordinator`（`runtime.py`）：单进程托管可唤醒调度线程（小时制，最小 0.5 小时）、Single-Writer 锁 + 文件锁、Singleflight、手动冷却防抖、`If-Match` 乐观并发与 SSE 广播。
- [x] 实现 `web/` 控制面服务端与前端界面：支持 Read Model 能力表展示、Dry-Run Plan 预览、受控手动触发、实时 SSE 日志、动态修改 `interval_hours` 与权重、历史备份 diff 与一键原子回滚。
- [x] 补充 `tests/test_web_control_plane.py` 全量单元测试与本地 HTTP 集成测试。

## Phase 5：按需运行生效
- 启动后台与 Web 控制面：`$env:PYTHONPATH = "src"; python -m model_pick.cli --web`（浏览器访问 `http://127.0.0.1:8425`）。
- 如仅跑单轮对账：`$env:PYTHONPATH = "src"; python -m model_pick.cli --once`。
