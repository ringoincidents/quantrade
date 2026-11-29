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

## Founder final mandate continuation — 2026-11-29 KST (supersedes snapshot above)
Release status: **INCOMPLETE**. No new branch or PR; #173 remains draft. #174 approved IPS reference, not activation. Actual public Treasury HTTP calls in isolated CI are the explicit exception to the earlier offline-only description; no paid inference, account read, trade, production mutation, main merge or storage purchase.

### Executed changes and evidence
| Commit | Scope | Evidence |
|---|---|---|
| 2e66915a9786201d248a59605f12df96bcf8d5b6 | Authenticated manual snapshots / private SQLite / backup / optimistic concurrency | CI 46222611465 |
| 26b1636c968f8eea7f341e001a5de1a4ecd36a45 | Treasury archive and existing UI cache adapter; pytest coverage | CI 46222769676 |
| 6c1d7f92b3426b8ec4010b594f40b4606a82b | Append-only trade/cash/dividend/fee journal and authenticated subpage | CI 46222951330 |
| 7549f2568f826db76e6f3d43d4276613dfef903f | Exact #174 inactive IPS reference, offline stress/limits, journal backup/HTTP tests | CI 46223122516 |
| d9d422eda4fa39c693de9afaf07f3654af1aa94b | Mandatory risk veto at approval, plan and simulated execution; blocked public-case intake; image test | superseded by next commit |
| c530f9093bd7144a4700d5ab5f538c5df06bc7b1 | Reject direct transitions around release preflight; durable ledger evidence | [14/14 CI](https://github.com/ringoincidents/quantrade/actions/runs/46223384027), [P1](https://github.com/ringoincidents/quantrade/actions/runs/46223384061) |

CI office job 141222875715: 110 tests passed; office image job 141222875477 successful (non-root image tests, not production). Institutional/capabilities use pytest rather than only unittest discovery. Actual Treasury job 141222875649: capture 2026-11-29T04:07:27.068248Z, observation 2026-11-27, 227 each 2Y/10Y; raw sha256 748f0217211390ec2450e17ee23931485ad867fd6e01ac51738c16d2ebeaa1ba, capture/reopen/dedup/restore pass. CI temporary directory, not permanent server; original publication timestamp/latest session not verified; no decision authority. Existing Vault and macro UI reused.

Manual journal supports BUY/SELL/DEPOSIT/WITHDRAWAL/DIVIDEND/FEE/VOID, revisions and per-currency cash flows. Not reconciled to actual broker or snapshot basis. Realized PNL, TWR, MWR remain blocked absent coverage/reconciliation. Full revision UI, sector/ETF exposure and automatic prices remain incomplete. Private storage permissions are not encryption. No real personal values entered.

Risk defect: committee previously carried VETO but kernel did not recheck on approval/plan/simulated execution. Current implementation conservatively makes historical explicit veto sticky until governed clearance design and independent review. No actual IPS activation. #174 exact reference JSON blob 0edc8f5d7686bd0e1d97bb503547907a84fd5369. Target 20/40/10/30, emergency 18%, candidate AI $5/month, actual authorized spend $0, order execution disabled. Hypothetical target weights with all risky assets down 30% imply loss 24%; not observed portfolio drawdown.

### E2E results (not five passed production workflows)
- QT-E2E-001: prior dated Samsung public filing accepted as dated reference only; missing admissible current price/valuation inputs recorded in actual existing InstitutionalKernel SQLite in test; promotion and approval blocked. No new live case or committee deliberation. #171/#172 independent HOLD remains.
- QT-E2E-002: Alteogen preflight with missing clinical/valuation inputs; BLOCKED; no invented probability.
- QT-E2E-003: US Apple preflight; missing admissible current price/financial/FX inputs; BLOCKED. Prior AAPL schema probe not current-price proof.
- QT-E2E-004: inactive IPS synthetic stress and veto regressions pass; actual portfolio stress and activation remain blocked.
- QT-E2E-005: offline outage/stale/conflict/missing/duplicate/storage related regressions and authority stop tests; actual live fault injection/recovery not performed.

### Infra audit
Railway quantrade verification: six services, one replica each, zero volumes, no staged changes. research-worker SUCCESS; broker-gateway, office-register-preview, f08-entry-monitor, ui-ux-preview, private-office-auth SLEEPING at inspection. Holdings world r2 verify task-104/task-105 FAILED, zero volumes. Existing code branch deployments differ from #173. Last-24h mean/peak memory GB: office .0202/.0591, worker .0361/.0520, F08 .0276/.0769; disk metric zero is not filesystem capacity. Actual billing not retrieved. Vultr direct SSH unavailable; #150 evidence only; no claim of continuous operation. Existing VPS private disk is first candidate; no new volume/plan approved.

### Dependency ledger (all on #173 unless indicated)
| ID | Priority / component | Prerequisite | State / completion evidence | New cost / approval |
|---|---|---|---|---|
| QT-R-A | P0 host / storage | read-only audit, existing disk capacity | BLOCKED; verify permissions, encrypted private persistence, backup capacity | no purchase; deployment/storage location approval |
| QT-R-B | P0 data / Vault #138 #142 | rights, source clock, quote parity | partial REAL_DATA_VERIFIED Treasury only; latest-close and history unresolved | no paid expansion; rights confirmation |
| QT-R-C | P0 portfolio / Office | A, auth deployment, owner entry | INTEGRATED/OFFLINE_TESTED manual snapshot/journal; actual reconciled prices, positions, accounting pending | deployment approval; no account read |
| QT-R-D | P0 governance / #174 | independent reviews, active policy authority | OFFLINE_TESTED inactive reference and veto; active policy BLOCKED | Founder activation, no spend |
| QT-R-E | P1 analysis | B, C, D, #171 method evidence | existing engines OFFLINE_TESTED; actual enterprise/technical/macro/valuation chain BLOCKED | no new API authority |
| QT-R-F | P1 scheduler/Holdings #150 | A,B, authenticated receipts, recoverable runtime | existing bounded pilot DEPLOYED; current reports and reverse channel not accepted | no paid calls; deployment scope approval |
| QT-R-G | P1 investment workflow | B–F, valid evidence, independent counter research | partial INTEGRATED; real decision and Founder acceptance BLOCKED | independent reviews, Founder authority |
| QT-R-H | P1 performance | C, reconciled ledger, full NAV and flow history | fixtures OFFLINE_TESTED; actual return/risk attribution BLOCKED | no account expansion |
| QT-R-I | P0 security/release | A–H | integration/image CI pass, independent security and mobile acceptance pending | separate reviewer and approved scoped deploy |
| QT-R-J | P0 elapsed acceptance | I, #142 valid start | 24h/72h/7d and 10 trading sessions NOT VERIFIED | no unapproved deployment; Founder release |

### 18 release criteria as of executable head
| # | Requirement | Status / missing |
|---|---|---|
| 1 | Auth office | INTEGRATED/OFFLINE_TESTED new build; existing pilot DEPLOYED, user actual access pending |
| 2 | Scheduler | DEPLOYED prior pilot; OPERATION_VERIFIED pending |
| 3 | Work/audit | INTEGRATED partial; authenticated receipts and recovery pending |
| 4 | Market data | BLOCKED current close/history rights, parity |
| 5 | Persistence | REAL_DATA_VERIFIED Treasury ephemeral only; operational storage BLOCKED |
| 6 | Macro | partial REAL_DATA_VERIFIED Treasury; actual comprehensive macro chain pending |
| 7 | Fundamental/value | BLOCKED accepted current valuation inputs/method |
| 8 | Technical | OFFLINE_TESTED; actual validated series BLOCKED |
| 9 | F08 | BLOCKED #142 S1/parity/10 trading sessions |
| 10 | Portfolio | INTEGRATED/OFFLINE_TESTED; deployed real owner use/reconciliation pending |
| 11 | IPS risk | OFFLINE_TESTED inactive reference; activation BLOCKED |
| 12 | Committee | INTEGRATED/OFFLINE_TESTED gates; actual approval chain pending |
| 13 | Performance | OFFLINE_TESTED partial, actual reconciled NAV/flows missing |
| 14 | Actual E2E | BLOCKED; blocked-case diagnostics are not end-to-end release |
| 15 | Regression/security | OFFLINE_TESTED 14/14 + P1; independent security review pending |
| 16 | Operational recovery | OFFLINE_TESTED + temporary public archive restore; live failover pending |
| 17 | Cost controls | OFFLINE_TESTED guard; actual bill/gateway activation absent |
| 18 | Founder final release | NOT_STARTED / withheld until mandatory gates met |

No criterion declared ACCEPTED by this continuation. No percentage of code or tests is used as release completion. Formal release request is premature. Reproduction uses Python 3.12 with pytest, requests, urllib3; see runbook. Next session start from current #173 HEAD and re-read #142/#150/#171/#174; don't recreate branch. Finish host audit, secure storage/rights, approved verification deployment, mobile test, actual E2E and independent/elapsed gates.
