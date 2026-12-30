"""Configuration loading, validation, and TOML serialization for model-pick."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

DEFAULT_CAPABILITY_TABLE_PATH = "state/capability-table.json"
DEFAULT_BACKUP_DIR = "state/backups"
DEFAULT_MANUAL_ORDER_DB_PATH = "state/manual_order.db"
DEFAULT_MANUAL_SCORES_PATH = "state/manual-scores.json"
DEFAULT_OFFICIAL_PRICING_PATH = "state/official-pricing.json"
DEFAULT_RADAR_STATE_PATH = "state/radar-state.json"
DEFAULT_FREE_LLM_BASE_URL = (
    "https://raw.githubusercontent.com/xinrui-z/free-llm/main/site/src/data/providers"
)
DEFAULT_AWESOME_README_URL = (
    "https://raw.githubusercontent.com/open-free-llm-api/awesome-freellm-apis/main/README.zh-CN.md"
)
DEFAULT_PROVIDERS_PATH = "~/.config/magpie/providers.json"
DEFAULT_ROUTING_DIR = "~/.config/magpie/routing"
DEFAULT_CONFIG_PATH = "config/model-pick.toml"


@dataclass(frozen=True)
class GroupConfig:
    id: str
    label: str
    required_input_modality: str | None = "image"
    exclude_input_modalities: tuple[str, ...] = ()
    enabled: bool = True


DEFAULT_GROUPS: tuple[GroupConfig, ...] = (
    GroupConfig(
        id="free-loop",
        label="多模态 · free-loop",
        required_input_modality="image",
        exclude_input_modalities=(),
        enabled=True,
    ),
    GroupConfig(
        id="free-text-loop",
        label="纯文本 · free-text-loop",
        required_input_modality=None,
        exclude_input_modalities=("image",),
        enabled=True,
    ),
)


@dataclass(frozen=True)
class MagpieConfig:
    base_url: str = "http://127.0.0.1:3425/v1"
    providers_path: str = DEFAULT_PROVIDERS_PATH
    group_id: str = "free-loop"
    interval_hours: float = 0.5


@dataclass(frozen=True)
class StorageConfig:
    capability_table_path: str = DEFAULT_CAPABILITY_TABLE_PATH
    backup_dir: str = DEFAULT_BACKUP_DIR
    manual_order_db_path: str = DEFAULT_MANUAL_ORDER_DB_PATH
    manual_scores_path: str = DEFAULT_MANUAL_SCORES_PATH


@dataclass(frozen=True)
class DiscoveryConfig:
    openrouter_models_url: str = "https://openrouter.ai/api/v1/models"
    opencode_zen_models_url: str = "https://opencode.ai/zen/v1/models"
    kilo_enabled: bool = True
    kilo_models_url: str = "https://api.kilo.ai/api/gateway/models"
    kilo_provider_id: str = "kilo"
    request_timeout_seconds: int = 20


@dataclass(frozen=True)
class FilterConfig:
    require_zero_pricing: bool = True
    required_output_modalities: tuple[str, ...] = ("text",)
    required_input_modality: str | None = "image"
    exclude_input_modalities: tuple[str, ...] = ()
    require_tools: bool = True
    exclude_types: tuple[str, ...] = (
        "image",
        "video",
        "decision",
        "decisions",
        "embedding",
        "embeddings",
        "rerank",
        "audio",
    )
    exclude_id_substrings: tuple[str, ...] = ("-image", "decision")
    exclude_ids: tuple[str, ...] = ("openrouter/free", "kilo-auto/free")


@dataclass(frozen=True)
class TerminalBenchSourceConfig:
    enabled: bool = True
    weight: float = 0.35
    url: str = "https://www.tbench.ai/leaderboard"
    version_policy: str = "auto"


@dataclass(frozen=True)
class LMArenaWebDevSourceConfig:
    enabled: bool = True
    weight: float = 0.15
    primary_url: str = "https://lmarena.ai/leaderboard/webdev"
    hf_dataset: str = "lmarena-ai/leaderboard-dataset"
    hf_subset: str = "webdev"
    hf_split: str = "latest"
    category: str = "overall"


@dataclass(frozen=True)
class ArtificialAnalysisSourceConfig:
    enabled: bool = True
    weight: float = 0.50
    url: str = "https://artificialanalysis.ai/leaderboards/models"
    metric: str = "intelligence_index"  # "intelligence_index" or "coding_mean"


@dataclass(frozen=True)
class ScoringConfig:
    normalization: str = "max_ratio"  # "max_ratio" or "raw"
    partial_source_mode: str = "total_weight"  # "total_weight" or "matched_weight"
    require_scored: bool = True
    unscored_tiebreakers: tuple[str, ...] = (
        "context_window",
        "supports_reasoning",
        "supports_tools",
    )
    terminal_bench: TerminalBenchSourceConfig = field(
        default_factory=TerminalBenchSourceConfig
    )
    lmarena_webdev: LMArenaWebDevSourceConfig = field(
        default_factory=LMArenaWebDevSourceConfig
    )
    artificial_analysis: ArtificialAnalysisSourceConfig = field(
        default_factory=ArtificialAnalysisSourceConfig
    )


@dataclass(frozen=True)
class ProbeConfig:
    max_tokens: int = 8
    timeout_seconds: int = 15
    concurrency: int = 6
    # 探活兜底直连（仅 403 model unticked 时）使用的显式 HTTP 代理；留空则沿用进程环境变量。
    upstream_proxy_host: str = ""
    upstream_proxy_port: int = 0
    upstream_proxy_username: str = ""
    upstream_proxy_password: str = ""

    @property
    def upstream_proxy_url(self) -> str | None:
        """返回 http://[user[:pass]@]host:port 形式的代理地址；host 为空时返回 None。"""
        host = self.upstream_proxy_host.strip()
        if not host:
            return None
        auth = ""
        if self.upstream_proxy_username:
            auth = quote(self.upstream_proxy_username, safe="")
            if self.upstream_proxy_password:
                auth += f":{quote(self.upstream_proxy_password, safe='')}"
            auth += "@"
        return f"http://{auth}{host}:{self.upstream_proxy_port}"


@dataclass(frozen=True)
class ReconcileConfig:
    head_hysteresis_cycles: int = 2
    sync_provider_models: bool = True


@dataclass(frozen=True)
class WebConfig:
    host: str = "127.0.0.1"
    port: int = 8425
    manual_cooldown_seconds: int = 45


@dataclass(frozen=True)
class UsageConfig:
    enabled: bool = True
    routing_dir: str = DEFAULT_ROUTING_DIR
    pricing_path: str = DEFAULT_OFFICIAL_PRICING_PATH
    usd_to_cny: float = 7.25
    deepseek_pricing_url: str = "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/"
    include_probes: bool = True


@dataclass(frozen=True)
class RadarConfig:
    enabled: bool = True
    state_path: str = DEFAULT_RADAR_STATE_PATH
    refresh_interval_hours: float = 24.0
    free_llm_base_url: str = DEFAULT_FREE_LLM_BASE_URL
    awesome_readme_url: str = DEFAULT_AWESOME_README_URL


@dataclass(frozen=True)
class AppConfig:
    magpie: MagpieConfig = field(default_factory=MagpieConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    discovery: DiscoveryConfig = field(default_factory=DiscoveryConfig)
    filter: FilterConfig = field(default_factory=FilterConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    probe: ProbeConfig = field(default_factory=ProbeConfig)
    reconciliation: ReconcileConfig = field(default_factory=ReconcileConfig)
    web: WebConfig = field(default_factory=WebConfig)
    usage: UsageConfig = field(default_factory=UsageConfig)
    radar: RadarConfig = field(default_factory=RadarConfig)
    groups: tuple[GroupConfig, ...] = DEFAULT_GROUPS


def _merge_tuple(val: object, default: tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(val, (list, tuple)):
        return tuple(str(x) for x in val)
    return default


def validate_config(cfg: AppConfig) -> AppConfig:
    """Validate critical invariants on AppConfig before accepting or persisting."""
    if cfg.magpie.interval_hours < 0.5:
        raise ValueError("magpie.interval_hours must be >= 0.5 (hours)")
    if cfg.reconciliation.head_hysteresis_cycles < 1:
        raise ValueError("reconciliation.head_hysteresis_cycles must be >= 1")
    if (
        cfg.scoring.terminal_bench.weight < 0
        or cfg.scoring.lmarena_webdev.weight < 0
        or cfg.scoring.artificial_analysis.weight < 0
    ):
        raise ValueError("Leaderboard source weights must be >= 0")
    enabled_weights = [
        src.weight
        for src in (
            cfg.scoring.terminal_bench,
            cfg.scoring.lmarena_webdev,
            cfg.scoring.artificial_analysis,
        )
        if src.enabled
    ]
    if enabled_weights and sum(enabled_weights) <= 0:
        raise ValueError("At least one enabled leaderboard weight must be > 0")
    if cfg.scoring.artificial_analysis.metric not in ("intelligence_index", "coding_mean"):
        raise ValueError("artificial_analysis.metric must be 'intelligence_index' or 'coding_mean'")
    if cfg.scoring.normalization not in ("max_ratio", "raw"):
        raise ValueError("scoring.normalization must be 'max_ratio' or 'raw'")
    if cfg.scoring.partial_source_mode not in ("total_weight", "matched_weight"):
        raise ValueError("scoring.partial_source_mode must be 'total_weight' or 'matched_weight'")
    if cfg.probe.max_tokens < 1 or cfg.probe.timeout_seconds < 1 or cfg.probe.concurrency < 1:
        raise ValueError("probe parameters must be >= 1")
    if cfg.probe.upstream_proxy_host.strip():
        if not (1 <= cfg.probe.upstream_proxy_port <= 65535):
            raise ValueError("probe.upstream_proxy_port must be between 1 and 65535")
        if cfg.probe.upstream_proxy_password and not cfg.probe.upstream_proxy_username:
            raise ValueError("probe.upstream_proxy_username is required when a password is set")
    elif (
        cfg.probe.upstream_proxy_port
        or cfg.probe.upstream_proxy_username
        or cfg.probe.upstream_proxy_password
    ):
        raise ValueError("probe.upstream_proxy_host is required when proxy port or credentials are set")
    if cfg.web.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("web.host must be a loopback address (127.0.0.1, localhost, or ::1)")
    if not (0 <= cfg.web.port <= 65535):
        raise ValueError("web.port must be between 0 and 65535")
    if cfg.web.manual_cooldown_seconds < 0:
        raise ValueError("web.manual_cooldown_seconds must be >= 0")
    if cfg.usage.usd_to_cny <= 0:
        raise ValueError("usage.usd_to_cny must be > 0")
    if cfg.radar.refresh_interval_hours < 0.5:
        raise ValueError("radar.refresh_interval_hours must be >= 0.5")
    if not cfg.groups:
        raise ValueError("At least one target group must be configured")
    seen_group_ids: set[str] = set()
    for g in cfg.groups:
        if not g.id.strip():
            raise ValueError("Group id must be non-empty")
        if g.id in seen_group_ids:
            raise ValueError(f"Duplicate group id: {g.id}")
        if g.required_input_modality and g.required_input_modality.lower() in {
            m.lower() for m in g.exclude_input_modalities
        }:
            raise ValueError(
                f"Group {g.id} cannot both require and exclude input modality {g.required_input_modality!r}"
            )
        seen_group_ids.add(g.id)
    if not any(g.enabled for g in cfg.groups):
        raise ValueError("At least one configured group must be enabled")
    return cfg


def parse_config_dict(raw: dict[str, Any]) -> AppConfig:
    """Parse and validate a nested config dict into an AppConfig."""
    m = raw.get("magpie", {})
    st = raw.get("storage", {})
    disc = raw.get("discovery", {})
    flt = raw.get("filter", {})
    sc = raw.get("scoring", {})
    srcs = sc.get("sources", {})
    tb = srcs.get("terminal_bench", {})
    lm = srcs.get("lmarena_webdev", {})
    aa = srcs.get("artificial_analysis", {})
    pr = raw.get("probe", {})
    rec = raw.get("reconciliation", {})
    wb = raw.get("web", {})
    usg = raw.get("usage", {})
    rdr = raw.get("radar", {})

    if "interval_hours" in m:
        interval_hours = float(m["interval_hours"])
    else:
        interval_hours = MagpieConfig.interval_hours

    raw_groups = raw.get("groups")
    if isinstance(raw_groups, list) and raw_groups:
        parsed_groups = []
        for g in raw_groups:
            if not isinstance(g, dict):
                continue
            req_in = g.get("required_input_modality")
            parsed_groups.append(
                GroupConfig(
                    id=str(g["id"]),
                    label=str(g.get("label") or g["id"]),
                    required_input_modality=str(req_in) if req_in else None,
                    exclude_input_modalities=tuple(
                        str(x).lower() for x in (g.get("exclude_input_modalities") or ()) if str(x).strip()
                    ),
                    enabled=bool(g.get("enabled", True)),
                )
            )
        groups_tuple = tuple(parsed_groups) if parsed_groups else DEFAULT_GROUPS
    elif "group_id" in m and str(m["group_id"]) != MagpieConfig.group_id:
        gid = str(m["group_id"])
        groups_tuple = (
            GroupConfig(
                id=gid,
                label=gid,
                required_input_modality=str(
                    flt.get("required_input_modality", FilterConfig.required_input_modality)
                )
                or None,
                enabled=True,
            ),
        )
    else:
        groups_tuple = DEFAULT_GROUPS

    req_in_base = flt.get("required_input_modality", FilterConfig.required_input_modality)

    cfg = AppConfig(
        magpie=MagpieConfig(
            base_url=str(m.get("base_url", MagpieConfig.base_url)).rstrip("/"),
            providers_path=str(m.get("providers_path", MagpieConfig.providers_path)),
            group_id=str(m.get("group_id", groups_tuple[0].id)),
            interval_hours=interval_hours,
        ),
        storage=StorageConfig(
            capability_table_path=str(
                st.get("capability_table_path", StorageConfig.capability_table_path)
            ),
            backup_dir=str(st.get("backup_dir", StorageConfig.backup_dir)),
            manual_order_db_path=str(
                st.get("manual_order_db_path", StorageConfig.manual_order_db_path)
            ),
            manual_scores_path=str(
                st.get("manual_scores_path", StorageConfig.manual_scores_path)
            ),
        ),
        discovery=DiscoveryConfig(
            openrouter_models_url=str(
                disc.get("openrouter_models_url", DiscoveryConfig.openrouter_models_url)
            ),
            opencode_zen_models_url=str(
                disc.get(
                    "opencode_zen_models_url", DiscoveryConfig.opencode_zen_models_url
                )
            ),
            kilo_enabled=bool(disc.get("kilo_enabled", DiscoveryConfig.kilo_enabled)),
            kilo_models_url=str(
                disc.get("kilo_models_url", DiscoveryConfig.kilo_models_url)
            ),
            kilo_provider_id=str(
                disc.get("kilo_provider_id", DiscoveryConfig.kilo_provider_id)
            ),
            request_timeout_seconds=int(
                disc.get(
                    "request_timeout_seconds", DiscoveryConfig.request_timeout_seconds
                )
            ),
        ),
        filter=FilterConfig(
            require_zero_pricing=bool(
                flt.get("require_zero_pricing", FilterConfig.require_zero_pricing)
            ),
            required_output_modalities=_merge_tuple(
                flt.get("required_output_modalities"),
                FilterConfig.required_output_modalities,
            ),
            required_input_modality=str(req_in_base) if req_in_base else None,
            exclude_input_modalities=_merge_tuple(
                flt.get("exclude_input_modalities"), FilterConfig.exclude_input_modalities
            ),
            require_tools=bool(flt.get("require_tools", FilterConfig.require_tools)),
            exclude_types=_merge_tuple(
                flt.get("exclude_types"), FilterConfig.exclude_types
            ),
            exclude_id_substrings=_merge_tuple(
                flt.get("exclude_id_substrings"), FilterConfig.exclude_id_substrings
            ),
            exclude_ids=_merge_tuple(flt.get("exclude_ids"), FilterConfig.exclude_ids),
        ),
        scoring=ScoringConfig(
            normalization=str(sc.get("normalization", ScoringConfig.normalization)),
            partial_source_mode=str(
                sc.get("partial_source_mode", ScoringConfig.partial_source_mode)
            ),
            require_scored=bool(sc.get("require_scored", ScoringConfig.require_scored)),
            unscored_tiebreakers=_merge_tuple(
                sc.get("unscored_tiebreakers"), ScoringConfig.unscored_tiebreakers
            ),
            terminal_bench=TerminalBenchSourceConfig(
                enabled=bool(tb.get("enabled", TerminalBenchSourceConfig.enabled)),
                weight=float(tb.get("weight", TerminalBenchSourceConfig.weight)),
                url=str(tb.get("url", TerminalBenchSourceConfig.url)),
                version_policy=str(
                    tb.get("version_policy", TerminalBenchSourceConfig.version_policy)
                ),
            ),
            lmarena_webdev=LMArenaWebDevSourceConfig(
                enabled=bool(lm.get("enabled", LMArenaWebDevSourceConfig.enabled)),
                weight=float(lm.get("weight", LMArenaWebDevSourceConfig.weight)),
                primary_url=str(
                    lm.get("primary_url", LMArenaWebDevSourceConfig.primary_url)
                ),
                hf_dataset=str(
                    lm.get("hf_dataset", LMArenaWebDevSourceConfig.hf_dataset)
                ),
                hf_subset=str(lm.get("hf_subset", LMArenaWebDevSourceConfig.hf_subset)),
                hf_split=str(lm.get("hf_split", LMArenaWebDevSourceConfig.hf_split)),
                category=str(lm.get("category", LMArenaWebDevSourceConfig.category)),
            ),
            artificial_analysis=ArtificialAnalysisSourceConfig(
                enabled=bool(aa.get("enabled", ArtificialAnalysisSourceConfig.enabled)),
                weight=float(aa.get("weight", ArtificialAnalysisSourceConfig.weight)),
                url=str(aa.get("url", ArtificialAnalysisSourceConfig.url)),
                metric=str(aa.get("metric", ArtificialAnalysisSourceConfig.metric)),
            ),
        ),
        probe=ProbeConfig(
            max_tokens=int(pr.get("max_tokens", ProbeConfig.max_tokens)),
            timeout_seconds=int(pr.get("timeout_seconds", ProbeConfig.timeout_seconds)),
            concurrency=int(pr.get("concurrency", ProbeConfig.concurrency)),
            upstream_proxy_host=str(pr.get("upstream_proxy_host", "") or "").strip(),
            upstream_proxy_port=int(pr.get("upstream_proxy_port", 0) or 0),
            upstream_proxy_username=str(pr.get("upstream_proxy_username", "") or ""),
            upstream_proxy_password=str(pr.get("upstream_proxy_password", "") or ""),
        ),
        reconciliation=ReconcileConfig(
            head_hysteresis_cycles=int(
                rec.get(
                    "head_hysteresis_cycles", ReconcileConfig.head_hysteresis_cycles
                )
            ),
            sync_provider_models=bool(
                rec.get("sync_provider_models", ReconcileConfig.sync_provider_models)
            ),
        ),
        web=WebConfig(
            host=str(wb.get("host", WebConfig.host)),
            port=int(wb.get("port", WebConfig.port)),
            manual_cooldown_seconds=int(
                wb.get("manual_cooldown_seconds", WebConfig.manual_cooldown_seconds)
            ),
        ),
        usage=UsageConfig(
            enabled=bool(usg.get("enabled", UsageConfig.enabled)),
            routing_dir=str(usg.get("routing_dir", UsageConfig.routing_dir)),
            pricing_path=str(usg.get("pricing_path", UsageConfig.pricing_path)),
            usd_to_cny=float(usg.get("usd_to_cny", UsageConfig.usd_to_cny)),
            deepseek_pricing_url=str(
                usg.get("deepseek_pricing_url", UsageConfig.deepseek_pricing_url)
            ),
            include_probes=bool(usg.get("include_probes", UsageConfig.include_probes)),
        ),
        radar=RadarConfig(
            enabled=bool(rdr.get("enabled", RadarConfig.enabled)),
            state_path=str(rdr.get("state_path", RadarConfig.state_path)),
            refresh_interval_hours=float(
                rdr.get("refresh_interval_hours", RadarConfig.refresh_interval_hours)
            ),
            free_llm_base_url=str(
                rdr.get("free_llm_base_url", RadarConfig.free_llm_base_url)
            ).rstrip("/"),
            awesome_readme_url=str(
                rdr.get("awesome_readme_url", RadarConfig.awesome_readme_url)
            ),
        ),
        groups=groups_tuple,
    )
    return validate_config(cfg)


def load_config_from_text(toml_text: str) -> AppConfig:
    """Parse and validate TOML text into AppConfig."""
    return parse_config_dict(tomllib.loads(toml_text))


def _toml_str(val: str) -> str:
    escaped = val.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _toml_bool(val: bool) -> str:
    return "true" if val else "false"


def _toml_list(items: tuple[str, ...]) -> str:
    return "[" + ", ".join(_toml_str(x) for x in items) + "]"


def render_config_toml(cfg: AppConfig) -> str:
    """Render AppConfig into deterministic, round-trip valid TOML text."""
    validate_config(cfg)
    lines = [
        "# model-pick runtime configuration",
        "",
        "[magpie]",
        f"base_url = {_toml_str(cfg.magpie.base_url)}",
        f"providers_path = {_toml_str(cfg.magpie.providers_path)}",
        f"group_id = {_toml_str(cfg.magpie.group_id)}",
        f"interval_hours = {cfg.magpie.interval_hours}",
        "",
        "[storage]",
        f"capability_table_path = {_toml_str(cfg.storage.capability_table_path)}",
        f"backup_dir = {_toml_str(cfg.storage.backup_dir)}",
        f"manual_order_db_path = {_toml_str(cfg.storage.manual_order_db_path)}",
        f"manual_scores_path = {_toml_str(cfg.storage.manual_scores_path)}",
        "",
        "[discovery]",
        f"openrouter_models_url = {_toml_str(cfg.discovery.openrouter_models_url)}",
        f"opencode_zen_models_url = {_toml_str(cfg.discovery.opencode_zen_models_url)}",
        f"kilo_enabled = {_toml_bool(cfg.discovery.kilo_enabled)}",
        f"kilo_models_url = {_toml_str(cfg.discovery.kilo_models_url)}",
        f"kilo_provider_id = {_toml_str(cfg.discovery.kilo_provider_id)}",
        f"request_timeout_seconds = {cfg.discovery.request_timeout_seconds}",
        "",
        "[filter]",
        f"require_zero_pricing = {_toml_bool(cfg.filter.require_zero_pricing)}",
        f"required_output_modalities = {_toml_list(cfg.filter.required_output_modalities)}",
        f"required_input_modality = {_toml_str(cfg.filter.required_input_modality or '')}",
        f"exclude_input_modalities = {_toml_list(cfg.filter.exclude_input_modalities)}",
        f"require_tools = {_toml_bool(cfg.filter.require_tools)}",
        f"exclude_types = {_toml_list(cfg.filter.exclude_types)}",
        f"exclude_id_substrings = {_toml_list(cfg.filter.exclude_id_substrings)}",
        f"exclude_ids = {_toml_list(cfg.filter.exclude_ids)}",
        "",
        "[scoring]",
        f"normalization = {_toml_str(cfg.scoring.normalization)}",
        f"partial_source_mode = {_toml_str(cfg.scoring.partial_source_mode)}",
        f"require_scored = {_toml_bool(cfg.scoring.require_scored)}",
        f"unscored_tiebreakers = {_toml_list(cfg.scoring.unscored_tiebreakers)}",
        "",
        "[scoring.sources.terminal_bench]",
        f"enabled = {_toml_bool(cfg.scoring.terminal_bench.enabled)}",
        f"weight = {cfg.scoring.terminal_bench.weight}",
        f"url = {_toml_str(cfg.scoring.terminal_bench.url)}",
        f"version_policy = {_toml_str(cfg.scoring.terminal_bench.version_policy)}",
        "",
        "[scoring.sources.lmarena_webdev]",
        f"enabled = {_toml_bool(cfg.scoring.lmarena_webdev.enabled)}",
        f"weight = {cfg.scoring.lmarena_webdev.weight}",
        f"primary_url = {_toml_str(cfg.scoring.lmarena_webdev.primary_url)}",
        f"hf_dataset = {_toml_str(cfg.scoring.lmarena_webdev.hf_dataset)}",
        f"hf_subset = {_toml_str(cfg.scoring.lmarena_webdev.hf_subset)}",
        f"hf_split = {_toml_str(cfg.scoring.lmarena_webdev.hf_split)}",
        f"category = {_toml_str(cfg.scoring.lmarena_webdev.category)}",
        "",
        "[scoring.sources.artificial_analysis]",
        f"enabled = {_toml_bool(cfg.scoring.artificial_analysis.enabled)}",
        f"weight = {cfg.scoring.artificial_analysis.weight}",
        f"url = {_toml_str(cfg.scoring.artificial_analysis.url)}",
        f"metric = {_toml_str(cfg.scoring.artificial_analysis.metric)}",
        "",
        "[probe]",
        f"max_tokens = {cfg.probe.max_tokens}",
        f"timeout_seconds = {cfg.probe.timeout_seconds}",
        f"concurrency = {cfg.probe.concurrency}",
        f"upstream_proxy_host = {_toml_str(cfg.probe.upstream_proxy_host)}",
        f"upstream_proxy_port = {cfg.probe.upstream_proxy_port}",
        f"upstream_proxy_username = {_toml_str(cfg.probe.upstream_proxy_username)}",
        f"upstream_proxy_password = {_toml_str(cfg.probe.upstream_proxy_password)}",
        "",
        "[reconciliation]",
        f"head_hysteresis_cycles = {cfg.reconciliation.head_hysteresis_cycles}",
        f"sync_provider_models = {_toml_bool(cfg.reconciliation.sync_provider_models)}",
        "",
        "[web]",
        f"host = {_toml_str(cfg.web.host)}",
        f"port = {cfg.web.port}",
        f"manual_cooldown_seconds = {cfg.web.manual_cooldown_seconds}",
        "",
        "[usage]",
        f"enabled = {_toml_bool(cfg.usage.enabled)}",
        f"routing_dir = {_toml_str(cfg.usage.routing_dir)}",
        f"pricing_path = {_toml_str(cfg.usage.pricing_path)}",
        f"usd_to_cny = {cfg.usage.usd_to_cny}",
        f"deepseek_pricing_url = {_toml_str(cfg.usage.deepseek_pricing_url)}",
        f"include_probes = {_toml_bool(cfg.usage.include_probes)}",
        "",
        "[radar]",
        f"enabled = {_toml_bool(cfg.radar.enabled)}",
        f"state_path = {_toml_str(cfg.radar.state_path)}",
        f"refresh_interval_hours = {cfg.radar.refresh_interval_hours}",
        f"free_llm_base_url = {_toml_str(cfg.radar.free_llm_base_url)}",
        f"awesome_readme_url = {_toml_str(cfg.radar.awesome_readme_url)}",
        "",
    ]
    for grp in cfg.groups:
        lines.extend(
            [
                "[[groups]]",
                f"id = {_toml_str(grp.id)}",
                f"label = {_toml_str(grp.label)}",
                f"required_input_modality = {_toml_str(grp.required_input_modality or '')}",
                f"exclude_input_modalities = {_toml_list(grp.exclude_input_modalities)}",
                f"enabled = {_toml_bool(grp.enabled)}",
                "",
            ]
        )
    return "\n".join(lines)


def resolve_active_config_path(config_path: Path | None) -> Path:
    """Return explicit config path or default runtime config path."""
    return config_path if config_path is not None else Path(DEFAULT_CONFIG_PATH)


def load_config(config_path: Path | None = None) -> AppConfig:
    """Load configuration from TOML if present, otherwise return defaults."""
    if config_path is None:
        default_local = Path(DEFAULT_CONFIG_PATH)
        if default_local.exists():
            config_path = default_local
        else:
            return AppConfig()
    return load_config_from_text(config_path.read_text(encoding="utf-8"))
