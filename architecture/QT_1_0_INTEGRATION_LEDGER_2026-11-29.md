# QuanTrade 1.0 integration ledger — 2026-11-29 KST

Status: INCOMPLETE; integration candidate only. Founder directive Phase 1–4; #142 F08 gate remains unchanged. #150 operations and #171 research remain separate authorities. Baseline main 3279c79377d3d198c0cb55a2e1df79973eb0f1e4 confirmed via refs API. This is a source staging and offline regression lane, not release acceptance or deployment. No main merge, trade, account read, secret read, paid inference, provider call or production change.

## P0/P1 source reconciliation
Pinned upstream:
- #138 35e3ec0059de2f81c50bfd9a6ebedc819109b42c (Vault, technical library, backup, decision review)
- #141 f64b61c088a8e17cb04617f95d4f458671bea602 (F08 offline workbench, local report, quote parity, calendar, probe source)
- #148 26db2cb7e43938486c8b8f5724a094e805d2da9f (duty, audit, AI guard, report/command, backup; no timer or publisher enabled)
- #147 23845a8d32d1ddcacfef84f18fa963282e764437 (reference store + cost ledger)
- #159 98263a1b850169e328c3bad1d5d2a61c4693b6ac (existing UI, authenticated office, research worker, manual/synthetic projections, performance)
- #158 458b5021c14e793cd0c0aa55cff7db42f52b2016 (stack #119 -> #152 -> #154 -> #155 -> #156 -> #158; capability and method code/tests)
- #151 cd76bf84c75d0965b2e2a9a36d4a7bcf461629d6 (counter/thesis branch on #119; selected code)
- #120 f26c48220e51fa84ec326749b28c21957afbe6ea (institutional kernel stack through #108, code and tests; no broker/runtime invocation)
- #159 pinned #136 as-of engine; preserved research-only.
- #121 and #134 merged; actual read-only sync remains manually gated. #127 paper order path excluded.
- #133/#136/#140/#145/#146 and #160–#172 remain research-only or gated. #172 is a separate consolidation with overlapping valuation files; research dossier records COMPLETE_WITH_BLOCKERS, not a valuation or trading approval. Avoid double importing #160–#170. No new prediction, strategy, automatic execution or phase 5 scope.

Source selection: blob SHA identity preserved; existing paths never overwritten by differing blob. #138/#141 shared session calendar identical blob 4d79d838ada734faa2480f998bc0c3adbdbe7435. UI's copies of F08 and base capability files identical to selected originals. No upstream CI workflows, network workflows or deployment configuration activated. New regression workflow only for this integration branch, read-only token, no configured secrets, loopback-only Python network guard (not a full security sandbox). Other main workflows inspected: scheduled or dispatch-only external and account paths do not trigger on PR; existing institutional PR tests are offline. Source staging is not runtime integration.

## Prior evidence and limits
- Issue #150 Founder terminal evidence: Vultr pinned #148, 61 tests, three timers enabled, squid preserved; 24h/72h/7d evidence not elapsed/verified. Latest QT-HQ-REPORT-V1 digest 706f7265baaa8198b1faef59f6b8f7ff32f593983e330f089a63a1700213d71f; both BLS_V1 and UST_PAR NOT_RUN in that report, no LLM/trade authority. No direct SSH.
- #142: KRX KOSPI/KOSDAQ and Massive AAPL/IBM fixed 2026-11-25 authentication/schema passed. F08 rights, actual latest close parity, independent review, user acceptance, 10 trading sessions remain gating. DART/FRED sealed variable names previously confirmed; do not generalize actual access.
- Railway verification project: latest listed private-office-auth deployment SUCCESS at #159; research-worker SUCCESS at 5826a36c8ec20f642f300462bb720c8451100e06; F08 service SUCCESS at 5a92c47c54d8272c5e45aa8a1fc70f325fcf9628; UI preview SLEEPING at #157 b6ca243a54dae158904d8ceb3c60f2fad0049d7e. Latest list did not establish current broker gateway or office register health. No deploy from integration branch. Existing deployment success is not end-to-end acceptance.
- Holdings Core Boundary v0.2 and operating doctrine: no second work ontology, projection not truth; runtime DB + evidence determines actual state; independence and authority remain separate.
- Existing #172 research ledger: current share prices/cost of capital/valuation not admissible; separate independent review HOLD_REAL_VALUATION_AND_FORECAST. Do not fill missing inputs.
- Local git clone unavailable (DNS/network), GitHub connector Git tree source staging used. Integration tests must run on actual head; CI evidence pending at creation.

## 15-item acceptance snapshot (not percentages)
1 Auth office: DEPLOYED pilot, existing functions; actual authenticated user acceptance pending.
2 Scheduler: DEPLOYED bounded Vultr pilot, actual recurring evidence pending.
3 Audit/report: pilot report received; authenticated reverse receipt and recovery not accepted.
4 Actual market data: BLOCKED latest-close rights/parity; public-reference and schema pilots not full feed.
5 Persistent data: IMPLEMENTED SQLite and backup; synthetic tests pending on integration head; real rights/restore unverified.
6 Macro: IMPLEMENTED/PARTIAL pilot; market regime model RESEARCH_ONLY.
7 Fundamental/value: IMPLEMENTED, dated public filing report; current admissible valuation and independent method acceptance BLOCKED.
8 Technical: IMPLEMENTED research library; production actual historical input BLOCKED.
9 F08: IMPLEMENTED offline report; S1 acceptance/parity/10-day gate BLOCKED.
10 Portfolio: synthetic projection only; real/private read & durable user manual workflow not accepted.
11 Risk: IMPLEMENTED kernel and independent veto; real mandate/portfolio inputs BLOCKED.
12 Committee: IMPLEMENTED bridge; real case and Founder approval end-to-end unverified.
13 Performance: IMPLEMENTED fixture TWR/PNL and matched trade; real full NAV/flows required, MWR not implemented.
14 Real case: dated Samsung report and #171 blocked research dossier, no full production chain. Must stop at first missing mandatory evidence.
15 Integration regression/security: CI pending; independent review not performed on combined head.

## Reproduction
Checkout integration branch, Python 3.12, install requests and urllib3, run each:
```
python scripts/qt_release_offline.py workbench
python scripts/qt_release_offline.py vault
python scripts/qt_release_offline.py reference
python scripts/qt_release_offline.py macro
python scripts/qt_release_offline.py duty
python scripts/qt_release_offline.py capabilities
python scripts/qt_release_offline.py institutional
python scripts/qt_release_offline.py valuation
python scripts/qt_release_offline.py counter
python scripts/qt_release_offline.py office
python scripts/qt_release_offline.py worker
python scripts/qt_release_offline.py office-register
```
No live API or account probes. Fix actual CI failures, then verify service contracts and lawful data rights/close parity, manual private ledger, authenticated device acceptance and independent security review. Prior CI is upstream-specific. No new hosting cost authorized; actual monthly usage and disk space unavailable. Next: same branch; no new PR for individual fixes.
