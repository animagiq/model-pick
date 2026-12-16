"""Pure domain logic for free-group daily token usage and official-pricing CNY calculation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from model_pick.domain.normalize import normalize_model_name

_BEIJING_TZ = timezone(timedelta(hours=8))

# Deterministic aliases where vendor pricing page uses a shorter family name
_CANONICAL_USAGE_ALIASES: dict[str, str] = {
    "deepseek-flash": "deepseek-v4-1-flash",
    "deepseek-v4-flash": "deepseek-v4-1-flash",
}


@dataclass(frozen=True)
class OfficialPriceRule:
    canonical_key: str
    display_name: str
    vendor: str
    currency: str = "CNY"  # "CNY" or "USD"
    input_per_1m: float = 0.0
    cache_read_per_1m: float = 0.0
    output_per_1m: float = 0.0
    offpeak_input_per_1m: float | None = None
    offpeak_cache_read_per_1m: float | None = None
    offpeak_output_per_1m: float | None = None
    time_schedule: str = "none"  # "none" or "deepseek_peak_bj"
    is_free: bool = False
    source: str = "manual"

    def to_dict(self) -> dict[str, Any]:
        return {
            "canonicalKey": self.canonical_key,
            "displayName": self.display_name,
            "vendor": self.vendor,
            "currency": self.currency,
            "inputPer1M": self.input_per_1m,
            "cacheReadPer1M": self.cache_read_per_1m,
            "outputPer1M": self.output_per_1m,
            "offpeakInputPer1M": self.offpeak_input_per_1m,
            "offpeakCacheReadPer1M": self.offpeak_cache_read_per_1m,
            "offpeakOutputPer1M": self.offpeak_output_per_1m,
            "timeSchedule": self.time_schedule,
            "isFree": self.is_free,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> OfficialPriceRule:
        key = normalize_model_name(str(raw.get("canonicalKey") or raw.get("canonical_key") or ""))
        key = _CANONICAL_USAGE_ALIASES.get(key, key)
        if not key:
            raise ValueError("canonicalKey must be non-empty")
        cur = str(raw.get("currency") or "CNY").upper()
        if cur not in ("CNY", "USD"):
            raise ValueError("currency must be 'CNY' or 'USD'")
        is_free = bool(raw.get("isFree", raw.get("is_free", False)))
        in_p = 0.0 if is_free else float(raw.get("inputPer1M", raw.get("input_per_1m", 0.0)) or 0.0)
        ca_p = 0.0 if is_free else float(raw.get("cacheReadPer1M", raw.get("cache_read_per_1m", 0.0)) or 0.0)
        ou_p = 0.0 if is_free else float(raw.get("outputPer1M", raw.get("output_per_1m", 0.0)) or 0.0)
        if in_p < 0 or ca_p < 0 or ou_p < 0:
            raise ValueError("Pricing rates must be >= 0")

        off_in = raw.get("offpeakInputPer1M", raw.get("offpeak_input_per_1m"))
        off_ca = raw.get("offpeakCacheReadPer1M", raw.get("offpeak_cache_read_per_1m"))
        off_ou = raw.get("offpeakOutputPer1M", raw.get("offpeak_output_per_1m"))
        return cls(
            canonical_key=key,
            display_name=str(raw.get("displayName") or raw.get("display_name") or key),
            vendor=str(raw.get("vendor") or "自定义"),
            currency=cur,
            input_per_1m=in_p,
            cache_read_per_1m=ca_p,
            output_per_1m=ou_p,
            offpeak_input_per_1m=float(off_in) if off_in is not None else None,
            offpeak_cache_read_per_1m=float(off_ca) if off_ca is not None else None,
            offpeak_output_per_1m=float(off_ou) if off_ou is not None else None,
            time_schedule=str(raw.get("timeSchedule") or raw.get("time_schedule") or "none"),
            is_free=is_free,
            source=str(raw.get("source") or "manual"),
        )


def canonical_usage_key(provider_id: str | None, model_id: str) -> str:
    """Normalize an upstream model id to its canonical vendor-model key."""
    raw = str(model_id or "").strip()
    if raw.startswith("~"):
        raw = raw[1:]
    norm = normalize_model_name(raw)
    if not norm and provider_id:
        norm = normalize_model_name(f"{provider_id}-{raw}")
    return _CANONICAL_USAGE_ALIASES.get(norm, norm)


def is_deepseek_peak_bj(ts_str: str | None) -> bool:
    """Return True if timestamp falls in DeepSeek Beijing peak hours (Mon-Fri 09-12, 14-18)."""
    if not ts_str:
        return True
    try:
        normalized = str(ts_str).strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        # Python 3.11+ handles up to 6 fractional digits; truncate 7+ nanosecond digits if present.
        if "." in normalized:
            dot_idx = normalized.index(".")
            tz_idx = max(
                normalized.find("+", dot_idx),
                normalized.find("-", dot_idx),
            )
            frac = normalized[dot_idx + 1 : tz_idx] if tz_idx != -1 else normalized[dot_idx + 1 :]
            if len(frac) > 6:
                suffix = normalized[tz_idx:] if tz_idx != -1 else ""
                normalized = normalized[: dot_idx + 1] + frac[:6] + suffix
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_BEIJING_TZ)
        bj = dt.astimezone(_BEIJING_TZ)
    except ValueError:
        return True

    if bj.weekday() >= 5:
        return False
    hm = bj.hour * 60 + bj.minute
    return (9 * 60 <= hm < 12 * 60) or (14 * 60 <= hm < 18 * 60)


def compute_usage_item_cost_cny(
    input_tokens: int,
    cache_read_tokens: int,
    output_tokens: int,
    ts_str: str | None,
    rule: OfficialPriceRule,
    usd_to_cny: float,
) -> tuple[float, bool]:
    """Compute CNY cost for a single usage record and return (cost_cny, used_offpeak)."""
    if rule.is_free:
        return 0.0, False

    use_offpeak = (
        rule.time_schedule == "deepseek_peak_bj"
        and rule.offpeak_input_per_1m is not None
        and rule.offpeak_output_per_1m is not None
        and not is_deepseek_peak_bj(ts_str)
    )
    if use_offpeak:
        in_rate = rule.offpeak_input_per_1m or 0.0
        ca_rate = (
            rule.offpeak_cache_read_per_1m
            if rule.offpeak_cache_read_per_1m is not None
            else rule.cache_read_per_1m
        )
        ou_rate = rule.offpeak_output_per_1m or 0.0
    else:
        in_rate = rule.input_per_1m
        ca_rate = rule.cache_read_per_1m
        ou_rate = rule.output_per_1m

    raw = (
        max(0, input_tokens) * in_rate
        + max(0, cache_read_tokens) * ca_rate
        + max(0, output_tokens) * ou_rate
    ) / 1_000_000.0
    fx = float(usd_to_cny) if rule.currency.upper() == "USD" else 1.0
    return raw * fx, use_offpeak


def _format_price_summary(rule: OfficialPriceRule) -> str:
    if rule.is_free:
        return "官方免费 (¥0)"
    unit = "$" if rule.currency == "USD" else "¥"
    base = f"{unit}{rule.input_per_1m:g} / 缓存{unit}{rule.cache_read_per_1m:g} / 输出{unit}{rule.output_per_1m:g} (每百万)"
    if rule.time_schedule == "deepseek_peak_bj" and rule.offpeak_input_per_1m is not None:
        return f"高峰 {base} · 空闲半价"
    return base


def aggregate_daily_usage(
    records: list[dict[str, Any]],
    target_date: str,
    price_rules: dict[str, OfficialPriceRule],
    usd_to_cny: float,
    group_models: tuple[str, ...] = ("group/free-loop", "group/free-text-loop"),
    include_probes: bool = True,
) -> dict[str, Any]:
    """Aggregate free-group & probe usage records by canonical vendor model for one day."""
    allowed_groups = set(group_models)
    buckets: dict[str, dict[str, Any]] = {}
    matched_requests = 0

    for rec in records:
        usage_list = rec.get("usage")
        if not isinstance(usage_list, list) or not usage_list:
            continue

        top_model = str(rec.get("model") or "")
        agent = str(rec.get("agent") or "")
        is_probe = agent == "model-pick"
        if top_model not in allowed_groups and not (include_probes and is_probe):
            continue

        matched_requests += 1
        ts_str = str(rec.get("time") or "")

        for item in usage_list:
            if not isinstance(item, dict):
                continue
            prov = str(item.get("provider") or rec.get("provider") or "").strip()
            mod = str(item.get("model") or "").strip()
            if not mod:
                continue

            in_tok = int(item.get("in") or 0)
            ca_tok = int(item.get("cache_read") or 0)
            ou_tok = int(item.get("out") or 0)
            re_tok = int(item.get("reasoning") or 0)
            tot_tok = in_tok + ca_tok + ou_tok

            ckey = canonical_usage_key(prov, mod)
            rule = price_rules.get(ckey)

            b = buckets.get(ckey)
            if b is None:
                b = {
                    "canonicalKey": ckey,
                    "displayName": rule.display_name if rule else ckey,
                    "vendor": rule.vendor if rule else "未指定",
                    "calls": 0,
                    "probeCalls": 0,
                    "inputTokens": 0,
                    "cacheReadTokens": 0,
                    "outputTokens": 0,
                    "reasoningTokens": 0,
                    "totalTokens": 0,
                    "peakCalls": 0,
                    "offpeakCalls": 0,
                    "priced": rule is not None,
                    "isFree": bool(rule.is_free) if rule else False,
                    "priceSource": rule.source if rule else None,
                    "priceSummary": _format_price_summary(rule) if rule else "未配置官方单价",
                    "priceRule": rule.to_dict() if rule else None,
                    "costCny": 0.0 if rule is not None else None,
                    "channels": {},
                }
                buckets[ckey] = b

            b["calls"] += 1
            if is_probe:
                b["probeCalls"] += 1
            b["inputTokens"] += in_tok
            b["cacheReadTokens"] += ca_tok
            b["outputTokens"] += ou_tok
            b["reasoningTokens"] += re_tok
            b["totalTokens"] += tot_tok

            ch_id = f"{prov}/{mod}" if prov else mod
            ch = b["channels"].setdefault(
                ch_id,
                {
                    "channelId": ch_id,
                    "provider": prov,
                    "model": mod,
                    "calls": 0,
                    "inputTokens": 0,
                    "cacheReadTokens": 0,
                    "outputTokens": 0,
                    "totalTokens": 0,
                    "costCny": 0.0 if rule is not None else None,
                },
            )
            ch["calls"] += 1
            ch["inputTokens"] += in_tok
            ch["cacheReadTokens"] += ca_tok
            ch["outputTokens"] += ou_tok
            ch["totalTokens"] += tot_tok

            if rule is not None:
                cny, used_offpeak = compute_usage_item_cost_cny(
                    in_tok, ca_tok, ou_tok, ts_str, rule, usd_to_cny
                )
                if used_offpeak:
                    b["offpeakCalls"] += 1
                else:
                    b["peakCalls"] += 1
                b["costCny"] = (b["costCny"] or 0.0) + cny
                ch["costCny"] = (ch["costCny"] or 0.0) + cny

    models_out: list[dict[str, Any]] = []
    total_calls = 0
    total_probe_calls = 0
    total_in = 0
    total_ca = 0
    total_ou = 0
    total_re = 0
    total_all = 0
    total_cost_cny = 0.0
    unpriced_count = 0

    for b in buckets.values():
        if b["costCny"] is not None:
            b["costCny"] = round(b["costCny"], 6)
            total_cost_cny += b["costCny"]
        else:
            unpriced_count += 1

        ch_list = []
        for ch in b["channels"].values():
            if ch["costCny"] is not None:
                ch["costCny"] = round(ch["costCny"], 6)
            ch_list.append(ch)
        ch_list.sort(key=lambda x: (-x["totalTokens"], x["channelId"]))
        b["channels"] = ch_list

        total_calls += b["calls"]
        total_probe_calls += b["probeCalls"]
        total_in += b["inputTokens"]
        total_ca += b["cacheReadTokens"]
        total_ou += b["outputTokens"]
        total_re += b["reasoningTokens"]
        total_all += b["totalTokens"]
        models_out.append(b)

    models_out.sort(
        key=lambda m: (
            0 if m["costCny"] is not None else 1,
            -(m["costCny"] or 0.0),
            -m["totalTokens"],
            m["canonicalKey"],
        )
    )

    return {
        "date": target_date,
        "usdToCny": usd_to_cny,
        "includeProbes": include_probes,
        "summary": {
            "matchedRequests": matched_requests,
            "modelCount": len(models_out),
            "unpricedCount": unpriced_count,
            "totalCalls": total_calls,
            "totalProbeCalls": total_probe_calls,
            "totalInputTokens": total_in,
            "totalCacheReadTokens": total_ca,
            "totalOutputTokens": total_ou,
            "totalReasoningTokens": total_re,
            "totalTokens": total_all,
            "totalCostCny": round(total_cost_cny, 6),
        },
        "models": models_out,
    }
