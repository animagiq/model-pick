"""UTF-8 atomic storage, advisory file locking, timestamped backups, and rollback."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

if os.name == "nt":
    import msvcrt
else:
    import fcntl


def resolve_path(raw: str) -> Path:
    return Path(raw).expanduser()


def compute_file_etag(path: Path) -> str:
    """Return a strong ETag digest for a file's contents, or 'missing'."""
    if not path.exists():
        return "missing"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    return f'"{digest}"'


@contextmanager
def advisory_file_lock(lock_path: Path, timeout_seconds: float = 15.0) -> Iterator[None]:
    """Cross-process exclusive advisory file lock for single-writer safety."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+b")
    acquired = False
    deadline = time.monotonic() + timeout_seconds
    try:
        while True:
            try:
                if os.name == "nt":
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out waiting for lock: {lock_path}")
                time.sleep(0.05)
        yield
    finally:
        if acquired:
            try:
                if os.name == "nt":
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()


def load_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_write_text(path: Path, content: str) -> None:
    """Write UTF-8 text to a sibling temp file, fsync, and os.replace atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.tmp.{os.getpid()}"
    try:
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write UTF-8 JSON to a sibling temp file, validate + fsync, then os.replace."""
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    json.loads(serialized)
    atomic_write_text(path, serialized)


def extract_group_members(providers_data: dict[str, Any], group_id: str) -> list[str]:
    """Return current members list for target group or raise ValueError if missing."""
    for grp in providers_data.get("groups") or ():
        if isinstance(grp, dict) and grp.get("id") == group_id:
            return [str(m) for m in (grp.get("members") or ())]
    raise ValueError(f"Group '{group_id}' not found in providers.json")


def extract_provider_models(providers_data: dict[str, Any]) -> dict[str, list[str]]:
    """Return provider_id -> ticked models list."""
    out: dict[str, list[str]] = {}
    for prov in providers_data.get("providers") or ():
        if isinstance(prov, dict) and prov.get("id"):
            out[str(prov["id"])] = [str(m) for m in (prov.get("models") or ())]
    return out


def _create_timestamped_backup(providers_path: Path, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    candidate = backup_dir / f"{providers_path.name}.{ts}.bak"
    counter = 1
    while candidate.exists():
        candidate = backup_dir / f"{providers_path.name}.{ts}-{counter}.bak"
        counter += 1
    shutil.copy2(providers_path, candidate)
    return candidate


def atomic_update_providers_groups(
    providers_path: Path,
    backup_dir: Path,
    group_members_by_id: dict[str, tuple[str, ...]],
    provider_ticks_to_add: dict[str, tuple[str, ...]] | None = None,
) -> Path:
    """Backup providers.json once, update one or more groups + provider ticks, and replace atomically."""
    original_text = providers_path.read_text(encoding="utf-8")
    data = json.loads(original_text)
    updated = copy.deepcopy(data)

    groups_by_id = {
        grp.get("id"): grp
        for grp in (updated.get("groups") or ())
        if isinstance(grp, dict) and grp.get("id")
    }
    for gid, desired_members in group_members_by_id.items():
        target_group = groups_by_id.get(gid)
        if target_group is None:
            raise ValueError(f"Group '{gid}' not found in {providers_path}")
        target_group["members"] = list(desired_members)

    if provider_ticks_to_add:
        providers_by_id = {
            prov.get("id"): prov
            for prov in (updated.get("providers") or ())
            if isinstance(prov, dict) and prov.get("id")
        }
        for pid, to_add in provider_ticks_to_add.items():
            prov = providers_by_id.get(pid)
            if prov is None:
                continue
            existing = list(prov.get("models") or ())
            existing_set = set(existing)
            for mid in to_add:
                if mid not in existing_set:
                    existing.append(mid)
                    existing_set.add(mid)
            prov["models"] = existing

    backup_path = _create_timestamped_backup(providers_path, backup_dir)

    serialized = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
    verified = json.loads(serialized)
    for gid, desired_members in group_members_by_id.items():
        if extract_group_members(verified, gid) != list(desired_members):
            raise ValueError(f"Pre-write validation failed: group '{gid}' members mismatch")
    atomic_write_text(providers_path, serialized)
    return backup_path


def atomic_update_providers_json(
    providers_path: Path,
    backup_dir: Path,
    group_id: str,
    desired_members: tuple[str, ...],
    provider_ticks_to_add: dict[str, tuple[str, ...]] | None = None,
) -> Path:
    """Single-group wrapper around atomic_update_providers_groups."""
    return atomic_update_providers_groups(
        providers_path=providers_path,
        backup_dir=backup_dir,
        group_members_by_id={group_id: desired_members},
        provider_ticks_to_add=provider_ticks_to_add,
    )


def list_provider_backups(
    backup_dir: Path,
    group_id: str,
    current_members: list[str] | None = None,
    group_ids: list[str] | None = None,
    current_members_by_group: dict[str, list[str]] | None = None,
) -> list[dict[str, Any]]:
    """List timestamped backups in reverse chronological order with member summaries."""
    if not backup_dir.exists():
        return []

    tracked_ids = group_ids or [group_id]
    cur_map = current_members_by_group or (
        {group_id: current_members} if current_members is not None else {}
    )

    items: list[dict[str, Any]] = []
    files = sorted(
        (p for p in backup_dir.iterdir() if p.is_file() and p.name.endswith(".bak")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for path in files:
        stat = path.stat()
        mtime_iso = (
            datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        members: list[str] = []
        members_by_group: dict[str, list[str]] = {}
        diff_by_group: dict[str, dict[str, Any]] = {}
        valid = True
        err: str | None = None
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
            members = extract_group_members(parsed, group_id)
            for gid in tracked_ids:
                try:
                    gm = extract_group_members(parsed, gid)
                except ValueError:
                    gm = []
                members_by_group[gid] = gm
                cur_g = cur_map.get(gid)
                if cur_g is not None:
                    cur_set = set(cur_g)
                    bak_set = set(gm)
                    diff_by_group[gid] = {
                        "addedOnRestore": [m for m in gm if m not in cur_set],
                        "removedOnRestore": [m for m in cur_g if m not in bak_set],
                        "sameAsCurrent": (gm == cur_g),
                    }
        except Exception as exc:
            valid = False
            err = str(exc)

        primary_diff = diff_by_group.get(
            group_id,
            {"addedOnRestore": [], "removedOnRestore": [], "sameAsCurrent": False},
        )
        items.append(
            {
                "name": path.name,
                "sizeBytes": stat.st_size,
                "modifiedAt": mtime_iso,
                "valid": valid,
                "error": err,
                "members": members,
                "diffVsCurrent": primary_diff,
                "membersByGroup": members_by_group,
                "diffByGroup": diff_by_group,
            }
        )
    return items


def atomic_restore_providers_backup(
    providers_path: Path,
    backup_dir: Path,
    backup_name: str,
    group_id: str,
) -> tuple[Path, list[str]]:
    """Validate backup file, save a pre-rollback backup, and atomically restore providers.json."""
    if (
        not backup_name
        or "/" in backup_name
        or "\\" in backup_name
        or ".." in backup_name
        or not backup_name.endswith(".bak")
    ):
        raise ValueError("Invalid backup filename")

    target_backup = (backup_dir / backup_name).resolve()
    if target_backup.parent != backup_dir.resolve() or not target_backup.exists():
        raise FileNotFoundError(f"Backup not found: {backup_name}")

    backup_text = target_backup.read_text(encoding="utf-8")
    parsed = json.loads(backup_text)
    restored_members = extract_group_members(parsed, group_id)

    pre_rollback_backup = _create_timestamped_backup(providers_path, backup_dir)
    normalized_text = json.dumps(parsed, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(providers_path, normalized_text)
    return pre_rollback_backup, restored_members


def load_manual_scores(path: Path) -> dict[str, dict[str, float]]:
    """Load persisted manual leaderboard score overrides keyed by model full_id."""
    raw = load_json_if_exists(path)
    out: dict[str, dict[str, float]] = {}
    if not isinstance(raw, dict):
        return out
    overrides = raw.get("overrides")
    if not isinstance(overrides, dict):
        return out
    for mid, src_map in overrides.items():
        if not isinstance(src_map, dict):
            continue
        cleaned = {
            str(k): float(v)
            for k, v in src_map.items()
            if v is not None
        }
        if cleaned:
            out[str(mid)] = cleaned
    return out


def save_manual_scores(
    path: Path,
    overrides: dict[str, dict[str, float]],
    updated_at: str,
) -> None:
    """Atomically persist manual leaderboard score overrides to UTF-8 JSON."""
    cleaned = {
        mid: {src: float(val) for src, val in sorted(src_map.items())}
        for mid, src_map in sorted(overrides.items())
        if src_map
    }
    atomic_write_json(
        path,
        {
            "schemaVersion": 1,
            "updatedAt": updated_at,
            "overrides": cleaned,
        },
    )


def atomic_upsert_provider(
    providers_path: Path,
    backup_dir: Path,
    provider_id: str,
    name: str,
    chat_url: str,
    api_key: str | None,
    models_to_add: tuple[str, ...] = (),
    website: str | None = None,
    keys_url: str | None = None,
) -> tuple[Path, bool]:
    """Atomically add or merge a single provider in providers.json without touching groups or others.

    Returns ``(backup_path, created)``. Never includes ``api_key`` in any raised error message.
    """
    import re

    pid = str(provider_id or "").strip()
    if not pid or not re.match(r"^[a-zA-Z0-9._-]+$", pid):
        raise ValueError("Invalid provider id (allowed: letters, digits, ., _, -)")

    cleaned_chat = str(chat_url or "").strip().rstrip("/")
    if not (cleaned_chat.startswith("http://") or cleaned_chat.startswith("https://")):
        raise ValueError("Base URL must start with http:// or https://")

    cleaned_key = str(api_key).strip() if api_key is not None else ""

    original_text = providers_path.read_text(encoding="utf-8")
    data = json.loads(original_text)
    updated = copy.deepcopy(data)
    providers = list(updated.get("providers") or ())

    existing = next(
        (p for p in providers if isinstance(p, dict) and p.get("id") == pid),
        None,
    )
    created = False

    if existing is not None:
        if cleaned_chat:
            existing["chat"] = cleaned_chat
        if cleaned_key:
            existing["key"] = cleaned_key
        if name and not existing.get("name"):
            existing["name"] = name.strip()
        if website and not existing.get("website"):
            existing["website"] = website.strip()
        if keys_url and not existing.get("keysUrl"):
            existing["keysUrl"] = keys_url.strip()
        if models_to_add:
            cur_models = list(existing.get("models") or ())
            cur_set = set(cur_models)
            cur_picked = list(existing.get("pickedFrom") or ())
            picked_set = set(cur_picked)
            for mid in models_to_add:
                clean_mid = str(mid).strip()
                if not clean_mid:
                    continue
                if clean_mid not in cur_set:
                    cur_models.append(clean_mid)
                    cur_set.add(clean_mid)
                if clean_mid not in picked_set:
                    cur_picked.append(clean_mid)
                    picked_set.add(clean_mid)
            existing["models"] = cur_models
            existing["pickedFrom"] = cur_picked
    else:
        if not cleaned_key:
            raise ValueError("API key is required when adding a new provider")
        cleaned_models = [str(m).strip() for m in models_to_add if str(m).strip()]
        dedup_models = list(dict.fromkeys(cleaned_models))
        providers.append(
            {
                "id": pid,
                "name": str(name or pid).strip(),
                "key": cleaned_key,
                "chat": cleaned_chat,
                "models": dedup_models,
                "pickedFrom": list(dedup_models),
                "website": str(website or "").strip(),
                "keysUrl": str(keys_url or "").strip(),
            }
        )
        updated["providers"] = providers
        created = True

    backup_path = _create_timestamped_backup(providers_path, backup_dir)
    serialized = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
    verified = json.loads(serialized)
    if not any(
        isinstance(p, dict) and p.get("id") == pid
        for p in (verified.get("providers") or ())
    ):
        raise ValueError(f"Pre-write validation failed: provider '{pid}' missing")
    atomic_write_text(providers_path, serialized)
    return backup_path, created


def atomic_remove_provider(
    providers_path: Path,
    backup_dir: Path,
    provider_id: str,
    group_ids: tuple[str, ...] = (),
) -> tuple[Path, int]:
    """Atomically remove a single provider and its managed-group members from providers.json.

    Returns ``(backup_path, removed_group_members_count)``.
    """
    import re

    pid = str(provider_id or "").strip()
    if not pid or not re.match(r"^[a-zA-Z0-9._-]+$", pid):
        raise ValueError("Invalid provider id (allowed: letters, digits, ., _, -)")

    original_text = providers_path.read_text(encoding="utf-8")
    data = json.loads(original_text)
    updated = copy.deepcopy(data)

    providers = list(updated.get("providers") or ())
    remaining = [
        p for p in providers if not (isinstance(p, dict) and p.get("id") == pid)
    ]
    if len(remaining) == len(providers):
        raise FileNotFoundError(f"Provider '{pid}' not found in {providers_path}")
    updated["providers"] = remaining

    prefix = f"{pid}/"
    target_groups = set(group_ids)
    removed_members_count = 0
    for grp in updated.get("groups") or ():
        if not isinstance(grp, dict):
            continue
        gid = grp.get("id")
        if target_groups and gid not in target_groups:
            continue
        members = list(grp.get("members") or ())
        filtered = [m for m in members if not str(m).startswith(prefix)]
        removed_members_count += len(members) - len(filtered)
        if len(filtered) != len(members):
            grp["members"] = filtered

    backup_path = _create_timestamped_backup(providers_path, backup_dir)
    serialized = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
    verified = json.loads(serialized)
    if any(
        isinstance(p, dict) and p.get("id") == pid
        for p in (verified.get("providers") or ())
    ):
        raise ValueError(f"Pre-write validation failed: provider '{pid}' still present")
    atomic_write_text(providers_path, serialized)
    return backup_path, removed_members_count
