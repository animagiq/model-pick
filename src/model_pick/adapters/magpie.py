"""Magpie gateway probe, post-write verification, and upstream unticked fallback."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from model_pick.adapters.http import fetch_json, post_json
from model_pick.config import ProbeConfig
from model_pick.domain.models import CatalogModel, ProbeResult

PostJsonFn = Callable[[str, dict[str, Any], int, dict[str, str] | None], tuple[int, Any]]


def _extract_error_reason(status: int, body: Any) -> str:
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            code = err.get("code")
            msg = str(err.get("message") or "")
            return f"http_{status}:{code or msg[:120]}".strip(":")
    return f"http_{status}:{str(body)[:120]}"


def _find_provider(providers_data: dict[str, Any] | None, provider_id: str) -> dict[str, Any] | None:
    if not providers_data:
        return None
    for prov in providers_data.get("providers") or ():
        if prov.get("id") == provider_id:
            return prov
    return None


def _post_upstream(
    post_fn: PostJsonFn,
    upstream_proxy: str | None,
    url: str,
    payload: dict[str, Any],
    timeout: int,
    headers: dict[str, str] | None,
) -> tuple[int, Any]:
    """兜底直连上游：配置了显式代理时由 post_json 走该出口，否则沿用注入的 post_fn（测试夹具）。"""
    if upstream_proxy and post_fn is post_json:
        return post_json(url, payload, timeout, headers, proxy=upstream_proxy)
    return post_fn(url, payload, timeout, headers)


def probe_single_model(
    model: CatalogModel,
    magpie_base_url: str,
    providers_data: dict[str, Any] | None,
    probe_cfg: ProbeConfig,
    sync_provider_models: bool,
    probed_at: str,
    post_fn: PostJsonFn = post_json,
    upstream_proxy: str | None = None,
) -> ProbeResult:
    """Send a lightweight chat completion request to confirm liveness."""
    if providers_data is not None and _find_provider(providers_data, model.provider_id) is None:
        return ProbeResult(
            full_id=model.full_id,
            alive=False,
            status_code=None,
            reason=f"provider_not_configured_in_magpie:{model.provider_id}",
            probed_at=probed_at,
            via="magpie",
        )

    magpie_chat_url = f"{magpie_base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model.full_id,
        "messages": [{"role": "user", "content": "Reply with OK"}],
        "max_tokens": probe_cfg.max_tokens,
        "temperature": 0,
    }
    try:
        status, body = post_fn(magpie_chat_url, payload, probe_cfg.timeout_seconds, None)
    except Exception as exc:
        return ProbeResult(
            full_id=model.full_id,
            alive=False,
            status_code=None,
            reason=f"magpie_err:{exc}",
            probed_at=probed_at,
            via="magpie",
        )

    if 200 <= status < 300:
        return ProbeResult(
            full_id=model.full_id,
            alive=True,
            status_code=status,
            reason="ok",
            probed_at=probed_at,
            via="magpie",
        )

    reason = _extract_error_reason(status, body)
    is_unticked_403 = status == 403 and "not one of the models ticked" in str(body).lower()
    if is_unticked_403 and sync_provider_models:
        prov = _find_provider(providers_data, model.provider_id)
        chat_base = (prov or {}).get("chat")
        api_key = (prov or {}).get("key")
        if chat_base:
            upstream_url = f"{str(chat_base).rstrip('/')}/chat/completions"
            upstream_payload = {
                "model": model.upstream_id,
                "messages": [{"role": "user", "content": "Reply with OK"}],
                "max_tokens": probe_cfg.max_tokens,
                "temperature": 0,
            }
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else None
            try:
                u_status, u_body = _post_upstream(
                    post_fn,
                    upstream_proxy,
                    upstream_url,
                    upstream_payload,
                    probe_cfg.timeout_seconds,
                    headers,
                )
                if 200 <= u_status < 300:
                    return ProbeResult(
                        full_id=model.full_id,
                        alive=True,
                        status_code=u_status,
                        reason="ok_upstream_unticked",
                        probed_at=probed_at,
                        via="upstream",
                    )
                return ProbeResult(
                    full_id=model.full_id,
                    alive=False,
                    status_code=u_status,
                    reason=_extract_error_reason(u_status, u_body),
                    probed_at=probed_at,
                    via="upstream",
                )
            except Exception as exc:
                return ProbeResult(
                    full_id=model.full_id,
                    alive=False,
                    status_code=None,
                    reason=f"upstream_err:{exc}",
                    probed_at=probed_at,
                    via="upstream",
                )

    return ProbeResult(
        full_id=model.full_id,
        alive=False,
        status_code=status,
        reason=reason,
        probed_at=probed_at,
        via="magpie",
    )


def probe_candidates(
    models: list[CatalogModel],
    magpie_base_url: str,
    providers_data: dict[str, Any] | None,
    probe_cfg: ProbeConfig,
    sync_provider_models: bool,
    probed_at: str,
    post_fn: PostJsonFn = post_json,
    upstream_proxy: str | None = None,
) -> dict[str, ProbeResult]:
    """Probe candidate models concurrently without any persistent cooldown state."""
    if not models:
        return {}
    results: dict[str, ProbeResult] = {}
    workers = max(1, min(probe_cfg.concurrency, len(models)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(
                probe_single_model,
                model,
                magpie_base_url,
                providers_data,
                probe_cfg,
                sync_provider_models,
                probed_at,
                post_fn,
                upstream_proxy,
            ): model.full_id
            for model in models
        }
        for fut in as_completed(futures):
            res = fut.result()
            results[res.full_id] = res
    return results


def probe_upstream_direct(
    models: list[CatalogModel],
    chat_base_url: str,
    api_key: str | None,
    probe_cfg: ProbeConfig,
    probed_at: str,
    post_fn: PostJsonFn = post_json,
    upstream_proxy: str | None = None,
) -> dict[str, ProbeResult]:
    """Probe candidate models directly against an OpenAI-compatible upstream without touching magpie."""
    if not models:
        return {}
    upstream_url = f"{chat_base_url.rstrip('/')}/chat/completions"
    cleaned_key = str(api_key).strip() if api_key else ""
    headers = {"Authorization": f"Bearer {cleaned_key}"} if cleaned_key else None

    def _one(model: CatalogModel) -> ProbeResult:
        payload = {
            "model": model.upstream_id,
            "messages": [{"role": "user", "content": "Reply with OK"}],
            "max_tokens": probe_cfg.max_tokens,
            "temperature": 0,
        }
        try:
            status, body = _post_upstream(
                post_fn,
                upstream_proxy,
                upstream_url,
                payload,
                probe_cfg.timeout_seconds,
                headers,
            )
            if 200 <= status < 300:
                return ProbeResult(
                    full_id=model.full_id,
                    alive=True,
                    status_code=status,
                    reason="ok",
                    probed_at=probed_at,
                    via="direct",
                )
            return ProbeResult(
                full_id=model.full_id,
                alive=False,
                status_code=status,
                reason=_extract_error_reason(status, body),
                probed_at=probed_at,
                via="direct",
            )
        except Exception as exc:
            err_text = str(exc)
            if cleaned_key and cleaned_key in err_text:
                err_text = err_text.replace(cleaned_key, "***")
            return ProbeResult(
                full_id=model.full_id,
                alive=False,
                status_code=None,
                reason=f"direct_err:{err_text}",
                probed_at=probed_at,
                via="direct",
            )

    results: dict[str, ProbeResult] = {}
    workers = max(1, min(probe_cfg.concurrency, len(models)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_one, m): m.full_id for m in models}
        for fut in as_completed(futures):
            res = fut.result()
            results[res.full_id] = res
    return results


def verify_groups_online(
    magpie_base_url: str,
    group_ids: list[str] | tuple[str, ...],
    timeout: int = 10,
    json_fetcher: Callable[[str, int], Any] = fetch_json,
) -> tuple[bool, str]:
    """Verify all target group/<group_id> entries are present in magpie /v1/models."""
    url = f"{magpie_base_url.rstrip('/')}/models"
    try:
        payload = json_fetcher(url, timeout)
    except Exception as exc:
        return False, f"verify_models_failed:{exc}"

    ids = {
        str(item.get("id"))
        for item in (payload.get("data") or ())
        if isinstance(item, dict) and item.get("id")
    }
    missing = [f"group/{gid}" for gid in group_ids if f"group/{gid}" not in ids]
    if not missing:
        return True, "ok"
    return False, f"missing_group_in_models:{','.join(missing)}"


def verify_group_online(
    magpie_base_url: str,
    group_id: str,
    timeout: int = 10,
    json_fetcher: Callable[[str, int], Any] = fetch_json,
) -> tuple[bool, str]:
    """Verify group/<group_id> is present in magpie /v1/models."""
    return verify_groups_online(
        magpie_base_url=magpie_base_url,
        group_ids=[group_id],
        timeout=timeout,
        json_fetcher=json_fetcher,
    )
