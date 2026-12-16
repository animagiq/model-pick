"""Pure head hysteresis and idempotent reconciliation logic."""

from __future__ import annotations

from model_pick.domain.models import HysteresisState, ManualOrderState, ReconcilePlan


def compute_provider_ticks_to_add(
    desired_members: tuple[str, ...],
    providers_data: dict | None,
    sync_provider_models: bool,
) -> dict[str, tuple[str, ...]]:
    """Return missing provider model IDs that must be ticked in provider.models."""
    if not sync_provider_models or not providers_data:
        return {}

    existing_by_provider: dict[str, set[str]] = {}
    for prov in providers_data.get("providers") or ():
        pid = prov.get("id")
        if pid:
            existing_by_provider[pid] = set(prov.get("models") or ())

    missing: dict[str, list[str]] = {}
    for full_id in desired_members:
        if "/" not in full_id:
            continue
        provider_id, upstream_id = full_id.split("/", 1)
        if provider_id not in existing_by_provider:
            continue
        if upstream_id not in existing_by_provider[provider_id]:
            missing.setdefault(provider_id, []).append(upstream_id)
            existing_by_provider[provider_id].add(upstream_id)

    return {pid: tuple(items) for pid, items in missing.items()}


def reconcile_members(
    ranked_alive_ids: list[str],
    current_members: list[str],
    prev_hysteresis: HysteresisState,
    hysteresis_cycles: int = 2,
    providers_data: dict | None = None,
    sync_provider_models: bool = True,
    manual_order: ManualOrderState | None = None,
) -> ReconcilePlan:
    """Compute desired group members with optional manual lock, head hysteresis, and idempotency."""
    if not ranked_alive_ids:
        return ReconcilePlan(
            desired_members=tuple(current_members),
            changed=False,
            head_changed=False,
            next_hysteresis=prev_hysteresis,
            provider_ticks_to_add={},
            next_manual_order=manual_order,
        )

    current_head = current_members[0] if current_members else None
    alive_set = set(ranked_alive_ids)
    next_manual = manual_order

    if manual_order is not None and manual_order.locked:
        manual_alive = [m for m in manual_order.ordered_members if m in alive_set]
        if manual_alive:
            manual_set = set(manual_alive)
            tail_new = [m for m in ranked_alive_ids if m not in manual_set]
            desired = tuple(manual_alive + tail_new)
            next_hyst = HysteresisState(
                current_head=desired[0],
                pending_head=None,
                consecutive_cycles=0,
            )
            head_changed = current_head != desired[0]
            next_manual = ManualOrderState(
                locked=True,
                ordered_members=tuple(manual_alive),
                updated_at=manual_order.updated_at,
            )
            ticks = compute_provider_ticks_to_add(
                desired, providers_data=providers_data, sync_provider_models=sync_provider_models
            )
            changed = list(desired) != list(current_members) or bool(ticks)
            return ReconcilePlan(
                desired_members=desired,
                changed=changed,
                head_changed=head_changed,
                next_hysteresis=next_hyst,
                provider_ticks_to_add=ticks,
                next_manual_order=next_manual,
            )
        next_manual = ManualOrderState(locked=False, ordered_members=(), updated_at=manual_order.updated_at)

    cycles_required = max(1, hysteresis_cycles)
    top_candidate = ranked_alive_ids[0]

    if current_head is None or current_head not in alive_set:
        # Current head is missing or failed liveness probe: promote top alive immediately.
        desired = tuple(ranked_alive_ids)
        next_hyst = HysteresisState(
            current_head=top_candidate,
            pending_head=None,
            consecutive_cycles=0,
        )
        head_changed = current_head != top_candidate
    elif top_candidate == current_head:
        desired = tuple(ranked_alive_ids)
        next_hyst = HysteresisState(
            current_head=current_head,
            pending_head=None,
            consecutive_cycles=0,
        )
        head_changed = False
    else:
        streak = (
            prev_hysteresis.consecutive_cycles + 1
            if prev_hysteresis.pending_head == top_candidate
            else 1
        )
        if streak >= cycles_required:
            desired = tuple(ranked_alive_ids)
            next_hyst = HysteresisState(
                current_head=top_candidate,
                pending_head=None,
                consecutive_cycles=0,
            )
            head_changed = True
        else:
            desired = (current_head,) + tuple(
                mid for mid in ranked_alive_ids if mid != current_head
            )
            next_hyst = HysteresisState(
                current_head=current_head,
                pending_head=top_candidate,
                consecutive_cycles=streak,
            )
            head_changed = False

    ticks = compute_provider_ticks_to_add(
        desired, providers_data=providers_data, sync_provider_models=sync_provider_models
    )
    changed = list(desired) != list(current_members) or bool(ticks)
    return ReconcilePlan(
        desired_members=desired,
        changed=changed,
        head_changed=head_changed,
        next_hysteresis=next_hyst,
        provider_ticks_to_add=ticks,
        next_manual_order=next_manual,
    )
