---
name: financial-advisor
description: Run and extend the strictly local-only, read-only 4-pillar financial recommendation engine (Portfolio, CA MFJ Tax, Cashflow/Flex Budget, and Net Worth Forecast Milestones) without exposing PII externally.
---

# Skill: Financial Advisor (Local-Only, Read-Only)

Use this skill when evaluating a household's scoped financial state or adding new deterministic recommendation rules to `backend/app/services/advisor_service.py`.

## Security & Privacy Invariants (Non-Negotiable)

1. **Zero External Exfiltration**: Never send balances, holdings, paystubs, tax figures, or account names to external LLM APIs or third-party endpoints. All analysis runs strictly locally against SQLCipher.
2. **Strictly Read-Only**: Recommendations must never initiate trades, transfers, or account mutations.
3. **Couple Scope Isolation (`SEC-24`–`SEC-26`)**: Always compute metrics strictly through `ViewerContext` and `scoped_accounts_stmt(ctx, scope)` so Partner A's `private` accounts never influence Partner B's recommendations.
4. **Educational Disclaimer**: Every advisory output must clearly state it is educational decision-support, not licensed financial, tax, or legal advice.

## Four Evaluation Pillars

1. **Portfolio & Concentration (`pillar="portfolio"`)**:
   - Flag single-ticker concentration (`> 35%` of portfolio market value).
   - Flag excess cash drag (`> 20%` of investable assets in depository accounts).
   - Surface stale-quote or missing cost-basis holdings for review.
2. **Tax Optimization — CA MFJ (`pillar="tax"`)**:
   - Check 401(k) and HSA contribution headroom against annual IRS limits.
   - Flag IRS/FTB safe-harbor withholding gap from `tax_service.estimate_taxes` and remind about California HSA non-conformity.
3. **Cashflow & Flex Budget (`pillar="cashflow"`)**:
   - Check `budget_service.compute_flex_budget` for `Over budget` / `Ahead of pace` Flexible buckets.
   - Flag uncategorized transactions count and high credit-card balances.
4. **Forecast & Milestones (`pillar="forecast"`)**:
   - Evaluate `projection_service.run_forecast` against `projection_milestones` (`funded: false` / `gap_minor > 0`), factoring in partner/dependent ages.
5. **Document Notes, Directives & Local BM25 RAG Context (`v0.14.0`)**:
   - Read scoped `document_notes` (`tax_hint`, `cashflow_hint`, `forecast_hint`, `ignore_item`) and `vault_documents` summaries strictly within `ViewerContext` (`visibility == 'household'` or `owner_user_id == ctx.user_id`).
   - Surface deterministic document-context guidance or note-driven adjustments using local BM25 chunk retrieval (`document_chunks`) without ever sending document text or notes to external APIs.

## Adding a New Recommendation Rule

1. Implement a deterministic rule function in `backend/app/services/advisor_service.py` using exact `Decimal` / `*_minor` integer-cent math.
2. Assign a stable deterministic `id` (e.g., `"portfolio-concentration-vti"`) so `advisor_dismissals` persists cleanly.
3. Include `pillar`, `severity` (`high | medium | low`), `title`, quantified `rationale`, `impact_estimate`, `action_label`, and `action_url`.
4. Add unit & isolation tests in `tests/invariants/test_v08_projections_and_advisor.py` verifying both exact math and `private` account non-leakage.
