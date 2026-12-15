"""PuLP 0-1 MILP Multi-Objective Infrastructure Budget Optimizer.

Strictly excludes active-DLP assets, maximizes risk reduction weighted dynamically by
tenant `pulp_weights_json`, and enforces per-block equity caps (`block_equity_cap_ratio`).
Returns verbatim `BudgetPlan` matching `packages/shared-core/src/types/domain.ts`.
"""

from __future__ import annotations

from datetime import date
from typing import Any


def has_active_dlp(asset: dict[str, Any], as_of: date | None = None) -> bool:
    """Return True if any work record on the asset still has an active DLP warranty."""
    today = as_of or date.today()
    for work in asset.get("workHistory") or []:
        raw_exp = work.get("dlpExpiryDate")
        if not raw_exp:
            continue
        try:
            if date.fromisoformat(str(raw_exp)[:10]) >= today:
                return True
        except ValueError:
            continue
    return False


def compute_asset_priority_score(
    asset: dict[str, Any],
    *,
    pulp_weights: dict[str, float],
    max_citizens: int,
) -> tuple[float, float]:
    """Compute (priority_score, risk_reduction_points) strictly from tenant weights."""
    w_monsoon = float(pulp_weights.get("monsoon_risk", 0.55))
    w_aci = float(pulp_weights.get("aci_deficit", 0.30))
    w_pop = float(pulp_weights.get("population_impact", 0.15))

    monsoon_risk = max(0.0, min(1.0, float(asset.get("monsoonFailureRisk") or 0.0)))
    current_aci = max(0.0, min(100.0, float(asset.get("currentAci") or 0.0)))
    aci_deficit_norm = (100.0 - current_aci) / 100.0
    citizens = max(0, int(asset.get("citizensServed") or 0))
    pop_norm = citizens / float(max(1, max_citizens))

    score = (w_monsoon * monsoon_risk + w_aci * aci_deficit_norm + w_pop * pop_norm) * 100.0
    risk_reduction_pts = round(max(1.0, (monsoon_risk * 60.0) + (aci_deficit_norm * 40.0)), 2)
    return round(score, 4), risk_reduction_pts


def _solve_exact_fallback(
    candidates: list[dict[str, Any]],
    *,
    budget_lakhs: float,
    block_equity_cap_ratio: float,
) -> list[int]:
    """Deterministic exact/density-guided solver fallback when PuLP/CBC is not installed."""
    distinct_blocks = {c["block_code"] for c in candidates}
    enforce_equity = len(distinct_blocks) >= 2 and 0.0 < block_equity_cap_ratio < 1.0
    block_cap = budget_lakhs * block_equity_cap_ratio

    # For small problem sizes (<= 22 candidates), solve exact 0-1 branch-and-bound
    n = len(candidates)
    if n <= 22:
        order = sorted(
            range(n),
            key=lambda i: candidates[i]["priority_score"] / max(0.1, candidates[i]["cost_lakhs"]),
            reverse=True,
        )
        best_val = -1.0
        best_pick: list[int] = []

        def _dfs(pos: int, rem_budget: float, curr_val: float, block_spend: dict[str, float], picked: list[int]) -> None:
            nonlocal best_val, best_pick
            if curr_val > best_val:
                best_val = curr_val
                best_pick = list(picked)
            if pos >= n:
                return

            # Optimistic fractional upper bound for pruning
            ub = curr_val
            rem = rem_budget
            for k in range(pos, n):
                c = candidates[order[k]]
                if c["cost_lakhs"] <= rem:
                    ub += c["priority_score"]
                    rem -= c["cost_lakhs"]
                else:
                    ub += c["priority_score"] * (rem / max(0.01, c["cost_lakhs"]))
                    break
            if ub <= best_val + 1e-6:
                return

            idx = order[pos]
            cand = candidates[idx]
            cost = cand["cost_lakhs"]
            blk = cand["block_code"]
            new_blk_spend = block_spend.get(blk, 0.0) + cost

            if cost <= rem_budget + 1e-6 and (not enforce_equity or new_blk_spend <= block_cap + 1e-6):
                block_spend[blk] = new_blk_spend
                picked.append(idx)
                _dfs(pos + 1, rem_budget - cost, curr_val + cand["priority_score"], block_spend, picked)
                picked.pop()
                block_spend[blk] -= cost

            _dfs(pos + 1, rem_budget, curr_val, block_spend, picked)

        _dfs(0, budget_lakhs, 0.0, {}, [])
        return best_pick

    # Larger fallback: priority-per-lakh greedy with strict block equity cap
    ordered = sorted(
        range(n),
        key=lambda i: candidates[i]["priority_score"] / max(0.1, candidates[i]["cost_lakhs"]),
        reverse=True,
    )
    selected: list[int] = []
    spent = 0.0
    block_spend: dict[str, float] = {}
    for idx in ordered:
        cand = candidates[idx]
        cost = cand["cost_lakhs"]
        blk = cand["block_code"]
        if spent + cost > budget_lakhs + 1e-6:
            continue
        if enforce_equity and (block_spend.get(blk, 0.0) + cost > block_cap + 1e-6):
            continue
        selected.append(idx)
        spent += cost
        block_spend[blk] = block_spend.get(blk, 0.0) + cost
    return selected


def optimize_budget_plan(
    *,
    assets: list[dict[str, Any]],
    budget_lakhs: float,
    pulp_weights: dict[str, float],
    block_equity_cap_ratio: float = 0.45,
    as_of_date: date | None = None,
) -> dict[str, Any]:
    """Optimize rehabilitation allocation via PuLP 0-1 MILP respecting DLP lockout & block equity."""
    budget_cap = max(0.0, round(float(budget_lakhs), 2))
    eligible: list[dict[str, Any]] = []
    skipped_dlp: list[dict[str, Any]] = []

    for asset in assets:
        if has_active_dlp(asset, as_of=as_of_date):
            skipped_dlp.append(asset)
        else:
            cost = float(asset.get("estimatedRepairLakhs") or 0.0)
            if cost > 0.0:
                eligible.append(asset)

    if not eligible or budget_cap <= 0.0:
        return {
            "budgetLakhs": budget_cap,
            "allocatedLakhs": 0.0,
            "remainingLakhs": budget_cap,
            "selectedItems": [],
            "skippedDlpAssets": skipped_dlp,
            "totalRiskReductionPct": 0.0,
            "totalCitizensImpacted": 0,
            "solverEngine": "NO_ELIGIBLE_ASSETS",
        }

    max_citizens = max(1, max(int(a.get("citizensServed") or 0) for a in eligible))
    candidates: list[dict[str, Any]] = []
    total_possible_risk = 0.0

    for asset in eligible:
        p_score, risk_pts = compute_asset_priority_score(
            asset,
            pulp_weights=pulp_weights,
            max_citizens=max_citizens,
        )
        total_possible_risk += risk_pts
        candidates.append(
            {
                "asset": asset,
                "block_code": str(asset.get("blockCode") or "UNKNOWN"),
                "cost_lakhs": round(float(asset.get("estimatedRepairLakhs") or 0.0), 2),
                "priority_score": p_score,
                "risk_reduction_points": risk_pts,
                "citizens_impacted": int(asset.get("citizensServed") or 0),
            }
        )

    selected_indices: list[int] = []
    solver_engine = "PULP_CBC_MILP"

    try:
        import pulp

        prob = pulp.LpProblem("KKH25_Infrastructure_Budget_MILP", pulp.LpMaximize)
        x_vars = [pulp.LpVariable(f"x_{i}", lowBound=0, upBound=1, cat="Binary") for i in range(len(candidates))]

        # Objective: Maximize weighted priority score
        prob += pulp.lpSum(candidates[i]["priority_score"] * x_vars[i] for i in range(len(candidates)))

        # Total budget constraint
        prob += (
            pulp.lpSum(candidates[i]["cost_lakhs"] * x_vars[i] for i in range(len(candidates)))
            <= budget_cap,
            "TotalBudgetCap",
        )

        # Multi-block spatial equity cap
        by_block: dict[str, list[int]] = {}
        for i, cand in enumerate(candidates):
            by_block.setdefault(cand["block_code"], []).append(i)

        if len(by_block) >= 2 and 0.0 < block_equity_cap_ratio < 1.0:
            cap_val = budget_cap * block_equity_cap_ratio
            for blk_code, idxs in by_block.items():
                prob += (
                    pulp.lpSum(candidates[i]["cost_lakhs"] * x_vars[i] for i in idxs) <= cap_val,
                    f"EquityCap_{blk_code}",
                )

        solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=10)
        status = prob.solve(solver)
        if pulp.LpStatus[status] in ("Optimal", "Not Solved") and any(
            (pulp.value(v) or 0.0) > 0.5 for v in x_vars
        ):
            selected_indices = [i for i, v in enumerate(x_vars) if (pulp.value(v) or 0.0) > 0.5]
        else:
            selected_indices = []
    except ImportError:
        solver_engine = "PURE_PYTHON_EXACT_FALLBACK"
        selected_indices = _solve_exact_fallback(
            candidates,
            budget_lakhs=budget_cap,
            block_equity_cap_ratio=block_equity_cap_ratio,
        )

    selected_items = [
        {
            "asset": candidates[i]["asset"],
            "costLakhs": candidates[i]["cost_lakhs"],
            "riskReductionPoints": candidates[i]["risk_reduction_points"],
            "citizensImpacted": candidates[i]["citizens_impacted"],
            "priorityScore": round(candidates[i]["priority_score"], 2),
        }
        for i in selected_indices
    ]
    selected_items.sort(key=lambda item: item["priorityScore"], reverse=True)

    allocated = round(sum(item["costLakhs"] for item in selected_items), 2)
    remaining = round(max(0.0, budget_cap - allocated), 2)
    achieved_risk = sum(item["riskReductionPoints"] for item in selected_items)
    risk_pct = round((achieved_risk / max(1.0, total_possible_risk)) * 100.0, 1)
    total_citizens = sum(item["citizensImpacted"] for item in selected_items)

    return {
        "budgetLakhs": budget_cap,
        "allocatedLakhs": allocated,
        "remainingLakhs": remaining,
        "selectedItems": selected_items,
        "skippedDlpAssets": skipped_dlp,
        "totalRiskReductionPct": risk_pct,
        "totalCitizensImpacted": total_citizens,
        "solverEngine": solver_engine,
    }
