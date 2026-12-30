"""Pure domain logic for the Dual-Source Free-Channel Radar (zero I/O)."""

from __future__ import annotations

import html as html_lib
import re
from typing import Any
from urllib.parse import urlparse

from model_pick.domain.models import CatalogModel
from model_pick.domain.normalize import normalize_model_name

_CANONICAL_PROVIDER_ALIASES: dict[str, str] = {
    "google": "google-gemini",
    "google-ai-studio": "google-gemini",
    "google-gemini": "google-gemini",
    "gemini": "google-gemini",
    "bigmodel": "z-ai-zhipu-ai",
    "zhipu": "z-ai-zhipu-ai",
    "zhipu-ai": "z-ai-zhipu-ai",
    "z-ai": "z-ai-zhipu-ai",
    "z-ai-zhipu-ai": "z-ai-zhipu-ai",
    "mistral": "mistral-ai",
    "mistral-ai": "mistral-ai",
    "kilo": "kilo-code",
    "kilo-code": "kilo-code",
    "opencode": "opencode-zen",
    "opencode-zen": "opencode-zen",
    "nvidia": "nvidia-nim",
    "nvidia-nim": "nvidia-nim",
    "github": "github-models",
    "github-models": "github-models",
    "cloudflare": "cloudflare-workers-ai",
    "cloudflare-workers-ai": "cloudflare-workers-ai",
    "chutes": "chutes-ai",
    "chutes-ai": "chutes-ai",
    "glhf": "glhf-chat",
    "glhf-chat": "glhf-chat",
    "llm7": "llm7-io",
    "llm7-io": "llm7-io",
}

_SUGGESTED_MAGPIE_ID: dict[str, str] = {
    "google-gemini": "google",
    "kilo-code": "kilo",
    "z-ai-zhipu-ai": "bigmodel",
    "mistral-ai": "mistral",
    "nvidia-nim": "nvidia",
    "cloudflare-workers-ai": "cloudflare",
}

_ANCHOR_RE = re.compile(r'<a\s+id="([^"]+)"></a>')
_LINK_RE = re.compile(r"\[([^\]]+)\]\(#([^)]+)\)")
_HREF_RE = re.compile(r'href="([^"]+)"')
_CODE_RE = re.compile(r"<code>([^<]+)</code>")
_BT_URL_RE = re.compile(r"`(https?://[^`\s]+)`")
_CTX_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([kKmM])?")
_CARD_REQ_RE = re.compile(
    r"(?<!no\s)(?<!without\s)(?:credit\s+)?card\s+required|requires?\s+(?:a\s+)?(?:credit\s+)?card|payment\s+method\s+required",
    re.IGNORECASE,
)
_NO_CARD_RE = re.compile(
    r"no\s+(?:credit\s+)?card|without\s+(?:a\s+)?(?:credit\s+)?card",
    re.IGNORECASE,
)


def canonical_provider_id(raw_id: str) -> str:
    """Normalize a provider slug via the explicit alias map (no fuzzy guessing)."""
    slug = str(raw_id or "").strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")
    return _CANONICAL_PROVIDER_ALIASES.get(slug, slug)


def suggested_magpie_provider_id(canonical_id: str) -> str:
    """Return the default magpie provider ID suggested when connecting a radar entry."""
    return _SUGGESTED_MAGPIE_ID.get(canonical_id, canonical_id)


def extract_url_host(url: str | None) -> str:
    """Return lowercase hostname (without port) for exact URL host matching."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    return (parsed.hostname or "").lower()


def classify_upstream_card_status(access_text: str, notes: str = "") -> tuple[str, str]:
    """Classify upstream card requirement into (status, raw_label)."""
    label = str(access_text or "").strip()
    combined = f"{label} {notes}".strip()
    low_label = label.lower()

    if _CARD_REQ_RE.search(low_label) or (
        not low_label and _CARD_REQ_RE.search(notes)
    ):
        return "card_required", label or "需绑卡"

    if _NO_CARD_RE.search(combined):
        return "no_card", label or "免卡"

    if low_label in ("phone verify", "phone + id", "free*", "credits", "credits†", "no card"):
        return "no_card", label

    if "phone" in low_label and "card" not in low_label:
        return "no_card", label

    if label:
        return "unknown", label

    return "unknown", "未标注"


def _strip_tags(text: str) -> str:
    return html_lib.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def _parse_context_int(raw: Any) -> int:
    if isinstance(raw, int):
        return max(0, raw)
    if isinstance(raw, float):
        return max(0, int(raw))
    m = _CTX_RE.search(str(raw or ""))
    if not m:
        return 0
    num = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit == "m":
        return int(num * 1024 * 1024)
    if unit == "k":
        return int(num * 1024)
    return int(num)


def _normalize_modalities(raw: Any) -> list[str]:
    if isinstance(raw, str):
        parts = [p.strip().lower() for p in re.split(r"[,;/]", raw) if p.strip()]
    elif isinstance(raw, (list, tuple)):
        parts = [str(p).strip().lower() for p in raw if str(p).strip()]
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        norm = "vision" if p in ("img", "image", "images") else p
        if norm not in seen:
            out.append(norm)
            seen.add(norm)
    return out


def parse_free_llm_provider(raw: dict[str, Any]) -> dict[str, Any]:
    """Parse a single xinrui-z/free-llm provider JSON object."""
    raw_id = str(raw.get("id") or "").strip()
    cid = canonical_provider_id(raw_id)
    quota_note = str(raw.get("quota_note") or "").strip()
    pricing_note = str(raw.get("pricing_note") or "").strip()
    card_status, access_label = classify_upstream_card_status(
        "", f"{quota_note} {pricing_note}"
    )

    models: list[dict[str, Any]] = []
    for item in raw.get("models") or ():
        if not isinstance(item, dict) or not item.get("id"):
            continue
        models.append(
            {
                "id": str(item["id"]).strip(),
                "name": str(item.get("name") or item["id"]).strip(),
                "contextWindow": str(item.get("context_window") or "").strip(),
                "modalities": _normalize_modalities(item.get("modalities")),
                "rpm": item.get("rpm"),
                "tpm": item.get("tpm"),
                "status": str(item.get("status") or "active"),
            }
        )

    return {
        "id": cid,
        "rawId": raw_id,
        "name": str(raw.get("name") or raw_id).strip(),
        "description": str(raw.get("description") or "").strip(),
        "baseUrl": str(raw.get("base_url") or "").strip().rstrip("/"),
        "signupUrl": str(raw.get("signup_url") or "").strip(),
        "websiteUrl": str(raw.get("website_url") or "").strip(),
        "guideUrl": "",
        "lastVerified": str(raw.get("last_verified") or "").strip(),
        "tags": [str(t) for t in (raw.get("tags") or ()) if str(t).strip()],
        "geoRestrictions": [str(g) for g in (raw.get("geo_restrictions") or ()) if str(g).strip()],
        "quotaNote": quota_note,
        "pricingNote": pricing_note,
        "upstreamCardStatus": card_status,
        "upstreamAccessLabel": access_label,
        "sources": ["xinrui-z/free-llm"],
        "models": models,
        "reportedModelCount": len(models),
    }


def _extract_awesome_sections(md_text: str) -> dict[str, dict[str, Any]]:
    """Extract Base URL, API key URL, description, and model rows per anchor section."""
    sections: dict[str, dict[str, Any]] = {}
    matches = list(_ANCHOR_RE.finditer(md_text))
    for idx, m in enumerate(matches):
        slug = m.group(1).strip().lower()
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(md_text)
        block = md_text[start:end]

        base_url = ""
        signup_url = ""
        description = ""
        models: list[dict[str, Any]] = []

        for line in block.splitlines():
            s = line.strip()
            if not description and s and not s.startswith(("#", "|", "-", "<", "Base URL:")):
                description = _strip_tags(s)
            if not base_url:
                if "Base URL:" in s or "**Global:**" in s or "**CN:**" in s:
                    url_m = _BT_URL_RE.search(s)
                    if url_m:
                        base_url = url_m.group(1).rstrip("/")
                elif s.startswith("http"):
                    base_url = s.split()[0].rstrip("/")
            if not signup_url and ("API Key" in s or "获取 API Key" in s):
                hm = _HREF_RE.search(s)
                if hm:
                    signup_url = hm.group(1).strip()

            if s.startswith("|") and "<code>" in s:
                cells = [c.strip() for c in s.strip("|").split("|")]
                if len(cells) >= 4:
                    cm = _CODE_RE.search(cells[0])
                    if cm:
                        mid = html_lib.unescape(cm.group(1)).strip()
                        ctx = _strip_tags(cells[1])
                        mods = _normalize_modalities(_strip_tags(cells[3]))
                        rate = _strip_tags(cells[4]) if len(cells) >= 5 else ""
                        models.append(
                            {
                                "id": mid,
                                "name": mid,
                                "contextWindow": ctx if ctx not in ("-", "—") else "",
                                "modalities": mods,
                                "rpm": rate if rate not in ("-", "—", "") else None,
                                "tpm": None,
                                "status": "active",
                            }
                        )

        sections[slug] = {
            "baseUrl": base_url,
            "signupUrl": signup_url,
            "description": description,
            "models": models,
        }
    return sections


def parse_awesome_readme(md_text: str) -> list[dict[str, Any]]:
    """Parse open-free-llm-api/awesome-freellm-apis README.zh-CN.md summary table & sections."""
    sections = _extract_awesome_sections(md_text)
    providers: list[dict[str, Any]] = []
    in_summary = False

    for line in md_text.splitlines():
        s = line.strip()
        if s.startswith("| Provider |"):
            in_summary = True
            continue
        if not in_summary:
            continue
        if not s.startswith("|"):
            break
        if s.startswith("| :---") or s.startswith("|:---"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 7:
            continue

        lm = _LINK_RE.search(cells[0])
        if not lm:
            continue
        name = _strip_tags(lm.group(1))
        anchor_slug = lm.group(2).strip().lower()
        cid = canonical_provider_id(anchor_slug)

        count_m = re.search(r"\d+", _strip_tags(cells[1]))
        reported_count = int(count_m.group(0)) if count_m else 0
        access_text = _strip_tags(cells[2])
        guide_m = _HREF_RE.search(cells[5])
        key_m = _HREF_RE.search(cells[6])
        guide_url = guide_m.group(1).strip() if guide_m else ""
        key_url = key_m.group(1).strip() if key_m else ""

        sec = sections.get(anchor_slug) or {}
        card_status, access_label = classify_upstream_card_status(
            access_text, sec.get("description", "")
        )
        models = list(sec.get("models") or ())

        providers.append(
            {
                "id": cid,
                "rawId": anchor_slug,
                "name": name,
                "description": sec.get("description", ""),
                "baseUrl": sec.get("baseUrl", ""),
                "signupUrl": key_url or sec.get("signupUrl", ""),
                "websiteUrl": guide_url,
                "guideUrl": guide_url,
                "lastVerified": "",
                "tags": [],
                "geoRestrictions": [],
                "quotaNote": "",
                "pricingNote": "",
                "upstreamCardStatus": card_status,
                "upstreamAccessLabel": access_label,
                "sources": ["awesome-freellm-apis"],
                "models": models,
                "reportedModelCount": max(reported_count, len(models)),
            }
        )
    return providers


def merge_radar_sources(
    free_llm_list: list[dict[str, Any]],
    awesome_list: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Deterministically merge dual-source provider lists by canonical provider ID."""
    merged: dict[str, dict[str, Any]] = {}

    for entry in free_llm_list:
        cid = canonical_provider_id(entry["id"])
        item = dict(entry)
        item["id"] = cid
        item["sources"] = list(dict.fromkeys(entry.get("sources") or ["xinrui-z/free-llm"]))
        item["models"] = [dict(m) for m in (entry.get("models") or ())]
        merged[cid] = item

    for entry in awesome_list:
        cid = canonical_provider_id(entry["id"])
        if cid not in merged:
            item = dict(entry)
            item["id"] = cid
            item["sources"] = list(dict.fromkeys(entry.get("sources") or ["awesome-freellm-apis"]))
            item["models"] = [dict(m) for m in (entry.get("models") or ())]
            merged[cid] = item
            continue

        cur = merged[cid]
        for src in entry.get("sources") or ("awesome-freellm-apis",):
            if src not in cur["sources"]:
                cur["sources"].append(src)

        if not cur.get("baseUrl") and entry.get("baseUrl"):
            cur["baseUrl"] = entry["baseUrl"]
        if not cur.get("signupUrl") and entry.get("signupUrl"):
            cur["signupUrl"] = entry["signupUrl"]
        if not cur.get("websiteUrl") and entry.get("websiteUrl"):
            cur["websiteUrl"] = entry["websiteUrl"]
        if not cur.get("guideUrl") and entry.get("guideUrl"):
            cur["guideUrl"] = entry["guideUrl"]
        if not cur.get("description") and entry.get("description"):
            cur["description"] = entry["description"]

        # awesome-freellm-apis has an explicit Access column; prefer it when informative.
        if entry.get("upstreamAccessLabel") and entry["upstreamAccessLabel"] != "未标注":
            cur["upstreamAccessLabel"] = entry["upstreamAccessLabel"]
            if entry.get("upstreamCardStatus") != "unknown":
                cur["upstreamCardStatus"] = entry["upstreamCardStatus"]

        existing_models = {m["id"]: m for m in cur["models"]}
        for m in entry.get("models") or ():
            mid = m["id"]
            if mid not in existing_models:
                cur["models"].append(dict(m))
                existing_models[mid] = cur["models"][-1]
            else:
                em = existing_models[mid]
                if not em.get("contextWindow") and m.get("contextWindow"):
                    em["contextWindow"] = m["contextWindow"]
                if not em.get("modalities") and m.get("modalities"):
                    em["modalities"] = list(m["modalities"])

        cur["reportedModelCount"] = max(
            len(cur["models"]),
            int(cur.get("reportedModelCount") or 0),
            int(entry.get("reportedModelCount") or 0),
        )

    order_rank = {"no_card": 0, "unknown": 1, "card_required": 2}
    result = list(merged.values())
    result.sort(key=lambda p: (order_rank.get(p.get("upstreamCardStatus", "unknown"), 1), p["name"].lower()))
    return result


def _cap_row_matched_scores(cap_row: dict[str, Any]) -> list[dict[str, Any]]:
    scores_by_ver = cap_row.get("scoresByVersion") or {}
    out: list[dict[str, Any]] = []
    for meta in scores_by_ver.values():
        if not isinstance(meta, dict):
            continue
        out.append(
            {
                "source": meta.get("source"),
                "version": meta.get("version"),
                "rawScore": meta.get("rawScore"),
                "normalizedScore": meta.get("normalizedScore"),
                "matchedName": meta.get("matchedName"),
            }
        )
    return out


def annotate_radar_with_local_state(
    providers: list[dict[str, Any]],
    providers_data: dict[str, Any] | None,
    user_overrides: dict[str, dict[str, Any]] | None,
    probe_results: dict[str, dict[str, Any]] | None,
    capability_table: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Highlight local magpie connections, ticked/grouped models, card overrides, probes, and scores.

    Never exposes plaintext API keys; only boolean ``hasKey`` is emitted.
    """
    local_by_id: dict[str, dict[str, Any]] = {}
    local_by_cid: dict[str, dict[str, Any]] = {}
    local_by_host: dict[str, dict[str, Any]] = {}
    group_map: dict[str, list[str]] = {}

    if isinstance(providers_data, dict):
        for prov in providers_data.get("providers") or ():
            if not isinstance(prov, dict) or not prov.get("id"):
                continue
            pid = str(prov["id"])
            local_by_id[pid] = prov
            local_by_cid.setdefault(canonical_provider_id(pid), prov)
            host = extract_url_host(prov.get("chat"))
            if host:
                local_by_host.setdefault(host, prov)
        for grp in providers_data.get("groups") or ():
            if not isinstance(grp, dict) or not grp.get("id"):
                continue
            gid = str(grp["id"])
            for member in grp.get("members") or ():
                group_map.setdefault(str(member), []).append(gid)

    cap_by_id: dict[str, dict[str, Any]] = {}
    cap_score_by_norm: dict[str, dict[str, Any]] = {}
    cap_updated_at = ""
    if isinstance(capability_table, dict):
        cap_updated_at = str(capability_table.get("updatedAt") or "")
        for row in capability_table.get("models") or ():
            if not isinstance(row, dict) or not row.get("id"):
                continue
            rid = str(row["id"])
            cap_by_id[rid] = row
            if row.get("score") is not None:
                upstream_id = str(row.get("upstreamId") or rid.split("/", 1)[-1])
                norm_key = normalize_model_name(upstream_id)
                if norm_key and norm_key not in cap_score_by_norm:
                    cap_score_by_norm[norm_key] = row

    overrides = user_overrides or {}
    probes = probe_results or {}
    out: list[dict[str, Any]] = []

    for item in providers:
        cid = canonical_provider_id(item["id"])
        host = extract_url_host(item.get("baseUrl"))
        matched = (
            local_by_id.get(cid)
            or local_by_cid.get(cid)
            or (local_by_host.get(host) if host else None)
        )

        magpie_id = str(matched["id"]) if matched else ""
        ticked_set = set(str(x) for x in ((matched or {}).get("models") or ()))
        override = overrides.get(cid)
        if isinstance(override, dict) and override.get("cardStatus") in ("no_card", "card_required"):
            eff_card = str(override["cardStatus"])
            clean_override: dict[str, Any] | None = {
                "cardStatus": eff_card,
                "note": str(override.get("note") or ""),
                "updatedAt": str(override.get("updatedAt") or ""),
            }
        else:
            eff_card = str(item.get("upstreamCardStatus") or "unknown")
            clean_override = None

        model_rows: list[dict[str, Any]] = []
        ticked_matched_count = 0
        for m in item.get("models") or ():
            mid = str(m["id"])
            full_id = f"{magpie_id}/{mid}" if magpie_id else f"{suggested_magpie_provider_id(cid)}/{mid}"
            is_ticked = mid in ticked_set
            if is_ticked:
                ticked_matched_count += 1

            radar_probe = probes.get(full_id)
            cap_row = cap_by_id.get(full_id)
            cap_probe: dict[str, Any] | None = None
            if cap_row and isinstance(cap_row.get("probeStatus"), dict):
                ps = cap_row["probeStatus"]
                cap_score_val = cap_row.get("score")
                cap_probe = {
                    "fullId": full_id,
                    "providerId": magpie_id or suggested_magpie_provider_id(cid),
                    "modelId": mid,
                    "alive": bool(ps.get("alive")),
                    "statusCode": ps.get("statusCode"),
                    "reason": str(ps.get("reason") or "not_probed"),
                    "via": ps.get("via"),
                    "probedAt": str(ps.get("probedAt") or cap_updated_at),
                    "scored": cap_score_val is not None,
                    "score": cap_score_val,
                    "matchedScores": _cap_row_matched_scores(cap_row),
                }

            effective_probe: dict[str, Any] | None = None
            effective_probe_src: str | None = None
            if radar_probe and cap_probe:
                if str(radar_probe.get("probedAt") or "") >= str(cap_probe.get("probedAt") or ""):
                    effective_probe = radar_probe
                    effective_probe_src = "radar_probe"
                else:
                    effective_probe = cap_probe
                    effective_probe_src = "capability_table"
            elif radar_probe:
                effective_probe = radar_probe
                effective_probe_src = "radar_probe"
            elif cap_probe:
                effective_probe = cap_probe
                effective_probe_src = "capability_table"

            score_val: float | None = None
            scored_flag = False
            matched_scores: list[dict[str, Any]] = []
            score_source: str | None = None
            if effective_probe and effective_probe.get("scored") and effective_probe.get("score") is not None:
                score_val = float(effective_probe["score"])
                scored_flag = True
                matched_scores = list(effective_probe.get("matchedScores") or ())
                score_source = effective_probe_src
            elif cap_row and cap_row.get("score") is not None:
                score_val = float(cap_row["score"])
                scored_flag = True
                matched_scores = _cap_row_matched_scores(cap_row)
                score_source = "capability_table"
            else:
                norm_key = normalize_model_name(mid)
                norm_row = cap_score_by_norm.get(norm_key) if norm_key else None
                if norm_row and norm_row.get("score") is not None:
                    score_val = float(norm_row["score"])
                    scored_flag = True
                    matched_scores = _cap_row_matched_scores(norm_row)
                    score_source = "normalized_match"

            model_rows.append(
                {
                    **m,
                    "fullId": full_id,
                    "tickedInMagpie": is_ticked,
                    "inGroups": list(group_map.get(full_id, ())),
                    "probeResult": effective_probe,
                    "scored": scored_flag,
                    "score": score_val,
                    "matchedScores": matched_scores,
                    "scoreSource": score_source,
                }
            )

        out.append(
            {
                **item,
                "id": cid,
                "suggestedMagpieId": magpie_id or suggested_magpie_provider_id(cid),
                "connected": matched is not None,
                "magpieProviderId": magpie_id or None,
                "magpieProviderName": str(matched.get("name") or magpie_id) if matched else None,
                "magpieChatUrl": str(matched.get("chat") or "") if matched else None,
                "hasKey": bool((matched or {}).get("key")),
                "tickedModelsCount": len(ticked_set) if matched else 0,
                "matchedTickedModelsCount": ticked_matched_count,
                "userOverride": clean_override,
                "effectiveCardStatus": eff_card,
                "models": model_rows,
            }
        )

    return out


def radar_model_to_catalog_model(provider_id: str, model_dict: dict[str, Any]) -> CatalogModel:
    """Convert a radar model entry into a CatalogModel for probing and strict leaderboard scoring."""
    upstream_id = str(model_dict["id"]).strip()
    mods = _normalize_modalities(model_dict.get("modalities"))
    has_vision = any(m in ("vision", "image") for m in mods)
    in_mods = ("text", "image") if has_vision else ("text",)
    has_reasoning = any(m in ("reason", "reasoning", "thinking") for m in mods)
    return CatalogModel(
        full_id=f"{provider_id}/{upstream_id}",
        provider_id=provider_id,
        upstream_id=upstream_id,
        canonical_id=None,
        display_name=str(model_dict.get("name") or upstream_id),
        model_type="chat",
        context_window=_parse_context_int(model_dict.get("contextWindow")),
        input_modalities=in_mods,
        output_modalities=("text",),
        supports_tools=True,
        supports_reasoning=has_reasoning,
        supports_vision=has_vision,
        prompt_price=0.0,
        completion_price=0.0,
    )
