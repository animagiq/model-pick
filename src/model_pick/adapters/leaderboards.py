"""Public zero-key leaderboard fetchers and parsers (Terminal-Bench & LMArena WebDev)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlencode

from model_pick.adapters.http import fetch_json, fetch_text
from model_pick.config import (
    ArtificialAnalysisSourceConfig,
    LMArenaWebDevSourceConfig,
    TerminalBenchSourceConfig,
)
from model_pick.domain.models import LeaderboardEntry, LeaderboardSnapshot
from model_pick.domain.normalize import normalize_model_name

_TBENCH_TITLE_RE = re.compile(r'"title"\s*:\s*"Terminal-Bench\s+([0-9]+(?:\.[0-9]+)*)"')
_TBENCH_NAME_RE = re.compile(r'"name"\s*:\s*"([0-9]+(?:-[0-9]+)*)"\s*,\s*"title"\s*:\s*"Terminal-Bench')
_ROWS_KEY_RE = re.compile(r'"rows"\s*:\s*\[')
_AA_RELEASE_RE = re.compile(r'"release"\s*:\s*\{\s*"slug"\s*:\s*"')


def _version_tuple(ver: str) -> tuple[int, ...]:
    parts = [int(p) for p in re.findall(r"[0-9]+", ver)]
    return tuple(parts) if parts else (0,)


def _extract_row_version_map(unescaped: str) -> tuple[str, list[tuple[int, str]]]:
    """Find Terminal-Bench version markers and pair each '"rows":[' offset with its version."""
    markers: list[tuple[int, str]] = []
    for m in _TBENCH_TITLE_RE.finditer(unescaped):
        markers.append((m.start(), m.group(1)))
    if not markers:
        for m in _TBENCH_NAME_RE.finditer(unescaped):
            markers.append((m.start(), m.group(1).replace("-", ".")))
    markers.sort(key=lambda x: x[0])

    latest_version = max((v for _, v in markers), key=_version_tuple) if markers else "unknown"
    paired_rows: list[tuple[int, str]] = []
    for match in _ROWS_KEY_RE.finditer(unescaped):
        arr_start = match.end() - 1
        ver = "unknown"
        for pos, v in markers:
            if pos < arr_start:
                ver = v
            else:
                break
        paired_rows.append((arr_start, ver))
    return latest_version, paired_rows


def parse_terminal_bench_html(html: str, fetched_at: str) -> LeaderboardSnapshot:
    """Extract the latest Terminal-Bench version and model accuracy rows from RSC/HTML."""
    unescaped = html.replace('\\"', '"')
    decoder = json.JSONDecoder()
    latest_version, paired_rows = _extract_row_version_map(unescaped)

    best_by_norm: dict[str, LeaderboardEntry] = {}
    for arr_start, block_version in paired_rows:
        if latest_version != "unknown" and block_version != latest_version:
            continue
        try:
            rows, _ = decoder.raw_decode(unescaped, arr_start)
        except json.JSONDecodeError:
            continue
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            meta = row.get("metadata")
            metrics = row.get("metrics")
            if not isinstance(meta, dict) or not isinstance(metrics, dict):
                continue
            model_disp = meta.get("model_display")
            label = model_disp.get("label") if isinstance(model_disp, dict) else None
            acc = metrics.get("accuracy")
            if not label or acc is None:
                continue
            try:
                score = float(acc)
            except (TypeError, ValueError):
                continue
            norm = normalize_model_name(str(label))
            if not norm:
                continue
            rank_val = row.get("rank")
            rank_int = int(rank_val) if isinstance(rank_val, int) else None
            prev = best_by_norm.get(norm)
            if prev is None or score > prev.raw_score:
                best_by_norm[norm] = LeaderboardEntry(
                    model_name=str(label),
                    normalized_name=norm,
                    raw_score=score,
                    rank=rank_int,
                )

    if not best_by_norm:
        raise ValueError("terminal_bench:no_leaderboard_rows_found")

    entries = tuple(
        sorted(best_by_norm.values(), key=lambda e: (-e.raw_score, e.model_name))
    )
    return LeaderboardSnapshot(
        source_id="terminal_bench",
        version=latest_version,
        fetched_at=fetched_at,
        entries=entries,
    )


def fetch_terminal_bench(
    cfg: TerminalBenchSourceConfig,
    fetched_at: str,
    timeout: int = 20,
    text_fetcher: Callable[[str, int], str] = fetch_text,
) -> LeaderboardSnapshot:
    """Fetch Terminal-Bench official leaderboard page (auto-following latest version)."""
    html = text_fetcher(cfg.url, timeout)
    return parse_terminal_bench_html(html, fetched_at=fetched_at)


def parse_lmarena_hf_rows(
    rows: list[dict[str, Any]],
    category: str,
    fetched_at: str,
) -> LeaderboardSnapshot:
    """Parse rows returned by Hugging Face Datasets Server for lmarena webdev."""
    best_by_norm: dict[str, LeaderboardEntry] = {}
    publish_dates: list[str] = []

    for item in rows:
        row = item.get("row") if isinstance(item, dict) and "row" in item else item
        if not isinstance(row, dict):
            continue
        row_cat = row.get("category")
        if category and row_cat and str(row_cat) != category:
            continue
        name = row.get("model_name") or row.get("model")
        rating = row.get("rating")
        if not name or rating is None:
            continue
        try:
            score = float(rating)
        except (TypeError, ValueError):
            continue
        pub_date = row.get("leaderboard_publish_date")
        if pub_date:
            publish_dates.append(str(pub_date))
        norm = normalize_model_name(str(name))
        if not norm:
            continue
        rank_val = row.get("rank")
        rank_int = int(rank_val) if isinstance(rank_val, int) else None
        prev = best_by_norm.get(norm)
        if prev is None or score > prev.raw_score:
            best_by_norm[norm] = LeaderboardEntry(
                model_name=str(name),
                normalized_name=norm,
                raw_score=score,
                rank=rank_int,
            )

    if not best_by_norm:
        raise ValueError("lmarena_webdev:no_rows_found")

    version = max(publish_dates) if publish_dates else "latest"
    entries = tuple(
        sorted(best_by_norm.values(), key=lambda e: (-e.raw_score, e.model_name))
    )
    return LeaderboardSnapshot(
        source_id="lmarena_webdev",
        version=version,
        fetched_at=fetched_at,
        entries=entries,
    )


def fetch_lmarena_webdev(
    cfg: LMArenaWebDevSourceConfig,
    fetched_at: str,
    timeout: int = 20,
    json_fetcher: Callable[[str, int], Any] = fetch_json,
) -> LeaderboardSnapshot:
    """Fetch LMArena WebDev scores via Hugging Face public dataset API (zero API key)."""
    page_size = 100

    def _fetch_page(offset: int) -> dict[str, Any]:
        qs = urlencode(
            {
                "dataset": cfg.hf_dataset,
                "config": cfg.hf_subset,
                "split": cfg.hf_split,
                "offset": offset,
                "limit": page_size,
            }
        )
        url = f"https://datasets-server.huggingface.co/rows?{qs}"
        return json_fetcher(url, timeout)

    first = _fetch_page(0)
    all_rows: list[dict[str, Any]] = list(first.get("rows") or [])
    total = int(first.get("num_rows_total") or len(all_rows))
    remaining_offsets = list(range(page_size, total, page_size))

    if remaining_offsets and len(all_rows) >= page_size:
        with ThreadPoolExecutor(max_workers=min(4, len(remaining_offsets))) as pool:
            for payload in pool.map(_fetch_page, remaining_offsets):
                all_rows.extend(payload.get("rows") or [])

    return parse_lmarena_hf_rows(all_rows, category=cfg.category, fetched_at=fetched_at)


def _extract_aa_metric(obj: dict[str, Any], metric: str) -> float | None:
    if metric == "coding_mean":
        scores = obj.get("scores")
        if not isinstance(scores, dict):
            return None
        vals: list[float] = []
        for key in ("terminalbench-4-1", "frontiercode-2-0"):
            raw = scores.get(key)
            if isinstance(raw, (int, float)):
                vals.append(float(raw) * 100.0)
        if not vals:
            return None
        return sum(vals) / len(vals)

    raw_ii = obj.get("intelligenceIndex")
    if isinstance(raw_ii, (int, float)):
        return float(raw_ii)
    return None


def parse_artificial_analysis_html(
    html: str,
    metric: str = "intelligence_index",
    fetched_at: str = "",
) -> LeaderboardSnapshot:
    """Parse Artificial Analysis /leaderboards/models RSC payload without an API key."""
    unescaped = html.replace('\\"', '"')
    decoder = json.JSONDecoder()
    best_by_norm: dict[str, LeaderboardEntry] = {}

    for match in _AA_RELEASE_RE.finditer(unescaped):
        start = unescaped.rfind("{", 0, match.start())
        if start < 0:
            continue
        try:
            obj, _ = decoder.raw_decode(unescaped, start)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict) or "intelligenceIndex" not in obj:
            continue

        score = _extract_aa_metric(obj, metric)
        if score is None:
            continue

        rel = obj.get("release") or {}
        disp_name = str(rel.get("name") or obj.get("name") or "")
        for raw_key in (rel.get("slug"), rel.get("name")):
            if not raw_key:
                continue
            norm = normalize_model_name(str(raw_key))
            if not norm:
                continue
            prev = best_by_norm.get(norm)
            if prev is None or score > prev.raw_score:
                best_by_norm[norm] = LeaderboardEntry(
                    model_name=disp_name or str(raw_key),
                    normalized_name=norm,
                    raw_score=round(score, 4),
                    rank=None,
                )

    if not best_by_norm:
        raise ValueError("artificial_analysis:no_model_rows_found")

    # Deduplicate entries that share multiple normalized forms by keeping sorted unique rows
    entries = tuple(
        sorted(best_by_norm.values(), key=lambda e: (-e.raw_score, e.model_name))
    )
    return LeaderboardSnapshot(
        source_id="artificial_analysis",
        version=metric,
        fetched_at=fetched_at,
        entries=entries,
    )


def fetch_artificial_analysis(
    cfg: ArtificialAnalysisSourceConfig,
    fetched_at: str,
    timeout: int = 20,
    text_fetcher: Callable[[str, int], str] = fetch_text,
) -> LeaderboardSnapshot:
    """Fetch Artificial Analysis public models leaderboard (zero API key)."""
    html = text_fetcher(cfg.url, timeout)
    return parse_artificial_analysis_html(
        html, metric=cfg.metric, fetched_at=fetched_at
    )
