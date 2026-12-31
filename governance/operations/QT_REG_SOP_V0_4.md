# QT-REG / SOP v0.4 — Organization and Operations
Decision QT-DEC-20261129-02 | Founder approved 2026-11-29 KST, including final implementation notes. Reference only; implementation, independent verification and activation pending. Subordinate to canonical vision and QT-IPS v0.2; existing Holdings authority and #142/#150 gates unchanged. No live order or automatic cancellation.

## Organization and job descriptions
Four functional divisions, 12 subordinate departments (2+5+3+2), separate HQ, independent Audit and separate Investment Committee (IC). Fourteen job descriptions include HQ and Audit; IC is governed by QT-IC. Risk administratively in Control, independently reports to Founder, has veto; Audit also directly reports to Founder. HQ coordinates, never overrides Risk or Audit. These are logical responsibilities, not 14 persistent agents or servers.

| Division / role | Duty and deliverable | Boundary / performance evidence |
|---|---|---|
| HQ | priority, delegation, blockers, management report | no risk override/capital change; completed work, delay, aging |
| Client/Strategy — CLI | private client facts, liquidity, goals, versioned change report | no securities recommendation; completeness/freshness |
| Client/Strategy — STR | mandate, allocation, risk posture proposal | no unilateral IPS changes; consistency |
| Research — DATA | collect, normalize, validate, store, backup lawful evidence | no imputation of missing material data; completeness, freshness, recovery |
| Research — MACRO | regime, calendar, rates, credit, FX, sector cycle | no direct order; reproducible judgement and forecast errors |
| Research — FUND | filings, valuation, thesis, scenarios | no allocation decision; evidence completeness and forecast quality |
| Research — TECH | multi-horizon price/volume/indicators, entry conditions | no unvalidated trading signal; reproducibility and false signals |
| Research — CTR | contrary evidence, invalidation, independent challenge | no self-review presented as independent; material error detection |
| Management — PORT | opportunity cost, position sizing, rebalance proposal | no order approval; policy/risk/cost-adjusted improvement |
| Management — DEC | translate IC direction into dated price, quantity, conditions | cannot change IC direction; new review for material changes |
| Management — EXEC | reconcile manual orders, fills, partials, cancellation | no automatic order/cancel; duplicate/reconciliation errors |
| Control — RISK | exposure, stress, drawdown, FX, liquidity, open orders | independent veto; missed risk/false positives/latency |
| Control — PERF | ledger, TWR/MDD, dividends, FX, costs, postmortems | no flow as profit or deletion; reconciliation accuracy |
| Independent — AUD | policy, authority, costs, integrity, missed work, recovery | independent direct reporting; detection/false positives/recurrence measured on known samples |
IC decides WHAT, DEC decides WHEN and under which conditions, Founder approves and manually executes; EXEC records. AI conditional, deterministic first, authority/cost gates unchanged.

## Work/SOP and handoff
Four types: scheduled (calendar), event (material news), conditional (threshold), research (bounded question). SOP must define ID, owner, trigger, priority, dependencies, inputs/as-of, deterministic processing, artifact and evidence, receiver, AI gate, failure/retry, acceptance and SLA. Example PORT-CLOSE: verified close + account snapshot + FX + holdings + cash + open orders + policy version -> portfolio snapshot and adjustment proposal -> risk; missing material input BLOCKED; no AI by default.
Conceptual states REQUESTED -> ASSIGNED -> RUNNING -> SUBMITTED -> VERIFIED -> ACCEPTED -> CLOSED; exceptions BLOCKED, FAILED, REJECTED, CANCELLED. Map to Holdings existing Work/Handoff/Artifact before implementing; do not duplicate engine. Required acceptance by actual receiving role or explicit terminal artifact owner, rejection creates linked correction, delay escalates. P0 immediate internal protective block on detection; P1 initial triage target 30 min; P2 within due cycle; P3 predeclared deadline. Detection/triage is not completion or guarantee. Scope of D0–D3 determined by impact, authority, cost, reversibility, not effort.

## Session scheduling
All offsets anchored to official exchange session open O/close C; timezone-aware exchange calendar; KST display; session ID local exchange date; holidays/short sessions handled explicitly. Ordinary normal-session reference:
| Task | Offset KR / US | KR KST | US standard KST | US daylight KST |
|---|---|---|---|---|
| precheck | O-120 min |07:00|21:30|20:30|
| final precheck | O-30 |08:30|23:00|22:00|
| open | O |09:00|23:30|22:30|
| first review | O+20..90 KR / O+30..90 US |09:20–10:30|00:00–01:00 next day|23:00–00:00 next day|
| intraday review | O+180 KR / O+150 US |12:00|02:00 next day|01:00 next day|
| second review | C-120..60 |13:30–14:30|04:00–05:00 next day|03:00–04:00 next day|
| open-order reconciliation | C-60 |14:30|05:00 next day|04:00 next day|
| no new orders | C-30 |15:00|05:30 next day|04:30 next day|
| close | C |15:30|06:00 next day|05:00 next day|
| close report | verified final close | event | event | event |
Only first/second review windows permit ordinary new order consideration, never automatic execution. KR 20 vs US 30 min opening observation is initial operational choice, not empirical optimum. If short-session windows overlap or lack safe time, defer; if intraday review reaches/exceeds C, replace with close review without duplication. Economic release times from official event calendars (e.g. 08:30 ET typical but never hardcoded). Extended-hours quotes stored separately from confirmed regular close; extended-hours trading default hold. Pending orders must be reconciled, not assumed cancelled. Evening Founder report 19–20 KST; US evening planning not permission to enter unattended orders.

## Founder availability
AVAILABLE: explicit, default 60 minutes, user may specify ending time; LIMITED: report review only; UNAVAILABLE/UNKNOWN: no execution review. Expired/missing -> UNKNOWN; app login or report reading cannot infer availability. All statuses permit data/research/risk/committee/order-plan drafting and risk alerts; actual manual order review only AVAILABLE with separate valid Founder approval and all gates. LIMITED/UNAVAILABLE alert means record and escalation, not actual cancellation or risk controlled. Require controllable broker validity across entire order management period, not just submission; if cannot limit expiry or monitor/cancel, defer. No automatic order or cancel in any status; existing submitted orders retain actual state after availability expires. Measure availability renewal frequency, expiry deferrals and user burden.
Risk reduction is classified by portfolio effect, not BUY/SELL label. Both risk increase and reduction require law/authority, actual approval, known order/holdings/execution data, independent risk and safe liquidity/quantity/price/settlement; unknown status blocks execution. New-entry margin and technical entry conditions do not apply to risk reduction; missing valuation can still permit reduction research, never bypass execution checks. Existing risk warnings/reduction review continue under emergency even when Founder absent.
Residual risk: 80% equity/ETF allocation, uniform risky asset drop with cash unchanged reaches 18% portfolio loss at 22.5% market drop; 30% drop implies 24%. KRW 5m illustrative only, not actual verified NAV; losses scale with NAV. No emergency automatic liquidation; pre-positioned cash, exposure sizing and risk limits are defenses, not loss guarantees.

## Recurring work and meetings
Scheduler checks 5 min, audit target 15 min, HQ hourly are existing pilot cadence, not proof of full deployment. Daily closes -> DATA/PERF/PORT/RISK; morning KR review and evening report; conditional IC only if material case. Weekly: Mon calendar/plan, Tue fundamentals, Wed industry, Thu portfolio, Fri KR preliminary, Sat US close combined weekly and research validation, Sun next-week management review. Use last actual market sessions. Monthly: first week prior close/flows/costs, second company valuations, third opportunities, fourth allocation review; use inflows first, formal rebalance review quarterly; urgent risk not delayed. Quarterly Q1 annual policy/previous results, Q2 industry/earnings, Q3 capital and risk, Q4 year-end tax/planning. Annual: Jan policy, Feb prior earnings, Mar annual filings, Apr Q1 review, May Q1 earnings/tax calendar, Jun allocation, Jul half-year review, Aug Q2 earnings, Sep long thesis/strategy, Oct Q3 review, Nov Q3 earnings/next candidates, Dec year-end prep. Actual filing/tax dates verified separately. Meetings conditional on agenda, routine summary by program; no unnecessary LLM. Report no-action status if no agenda, no fabricated minutes.
Performance: actual output/evidence and independent acceptance, no volume incentives (recommendations, vetoes, findings, AI calls). Audits distinguish own-process checks from independent validation. Preserve failures, no duplicated roles, root-cause recurring errors, escalation with scope and authority. Missing mandatory data blocks affected action, not all research.
Implementation pending: map Holdings Work/Handoff, calendar offsets DST/short-session tests, availability expiration and order validity capability, risk-reduction classifications, SLA/dedupe/acceptance, audit reporting. Founder approval -> implementation -> verification -> separately authorized runtime activation. All time targets are initial policy, not demonstrated live performance.
