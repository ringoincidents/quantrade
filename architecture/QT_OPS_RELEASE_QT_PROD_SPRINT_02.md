# QT-PROD-SPRINT-02 · 소유자 인수와 운영 진단

**코드·합성 검증 완료 / 운영 R1 BLOCKED / #202 Draft 유지**
[작업 지시](https://github.com/ringoincidents/quantrade/pull/202#issuecomment-7667776439) · [모바일 관측](https://github.com/ringoincidents/quantrade/issues/150#issuecomment-7667689873) · [R3 복원 설계](QT_OPS_RELEASE_ROLLBACK_R3.md) · [Sprint 01 인계](QT_OPS_RELEASE_QT_PROD_SPRINT_01.md)

|구분|고정 리비전|
|---|---|
|동결된 #201 및 #202의 비교 기준| `0c42919415c7bb8636b24f105c94f1aa0d1d1d3c` |
|이번 작업 시작점| `0449b1124a5af5baf02e26657cb207aa398ed544` |
|시험한 응용 코드| `b39f18b5773712051539b2282d7bf39860939f6d` |

최종 문서·화면 증거를 포함한 SHA와 해당 CI 결과는 [#202 인수인계](https://github.com/ringoincidents/quantrade/pull/202)에 기록한다. 운영 배포 핀은 미지정이다. 이 문서는 배포, 복구 쓰기, 권한 변경, 시장자료 이용이나 매매를 승인하지 않는다.

## 1. 가장 먼저 확인할 사항

기존 Office에서 로그인 뒤 부서 15개가 미확인으로 보였다. 해당 세대의 발행 성공 표시, 일반 파일 존재, Chart 서비스 활성 상태와 Office의 설정 인식만으로 서명된 v1 응답 수신을 입증할 수 없다. 운영 원인은 **미확인**이다. 다음 자연 주기에 발행 세대와 동일 세대를 가리키는 소유자 인증 응답을 비공개로 대조하는 것이 우선이다.

|구간|시험 및 판독|
|---|---|
|Office 설정|구 Office와 후보의 HTTPS 원점, 고정 포트·경로, 호스트 검증, 상이한 요청·응답 키를 대조한다. `NOT_CONFIGURED`, `CONFIG_REJECTED`, `STAGE_SOURCE`는 전송 성공을 뜻하지 않는다.|
|전송|기존 Chart 원점에서 상태 경로만 `/internal/v1/qt-sop-status`로 바꾼다. 프록시 환경변수와 리디렉션을 따르지 않는다. mTLS 신뢰 체인·호스트명·유효기간과 클라이언트 신원을 확인한다. `TLS_REJECTED`, `TIMEOUT`, `TRANSPORT_UNAVAILABLE`, `ROUTE_REJECTED`, `HTTP_REJECTED`를 구분한다.|
|백엔드|실제 구 핸들러와 후보에서 동일한 합성 v1 요청을 시험했다. 정상 200 → Chart 저장소 준비 실패 503 → 오래된 상태 파일 503 → 정상 복구 200을 재현했다. 구버전과 후보 모두 503만으로 HMAC 거절, 저장소 차단, 파일 오류를 구분할 수 없다. 후보는 `REMOTE_UNAVAILABLE`로 표시한다.|
|서명과 내용|최대 8 KiB의 정규 JSON, 방향별 HMAC, nonce·요청 해시, 발급 후 60초 미만 및 시계 순서, 생성 후 0–900초, 15개 역할과 수치, 인수 0·주문 불허를 검증한다. 형식, 서명, 요청 결합, 시각, 스키마 불일치 코드는 각각 `MALFORMED_RESPONSE`, `SIGNATURE_REJECTED`, `BINDING_REJECTED`, `FRESHNESS_REJECTED`, `SCHEMA_REJECTED`다.|
|표시|생성 시각과 보고서 시각을 분리한다. 서명이 유효해도 보고서가 없으면 15개가 미확인이다. 보고서가 24시간을 넘으면 알린다. 새로고침 실패·인증 만료·숨김·기한 경과 시 성공 표시와 이전 집계를 지운다.|

Chart의 `ep.lab.ready()` 의존을 유지했다. 별도 저장소 권한과 독립된 검증 계약이 없으므로 준비 검사 우회나 별도 경로를 허용하지 않는다. 실제 원인을 좁히려면 아래 세 증거가 함께 필요하다.

### 기존 운영자의 읽기 전용 절차

이미 승인된 실행 환경에서 검토된 후보 도구만 사용한다. 서비스 신원을 변경하거나 디버그 로그·환경 전체·인증서·키·원본 응답을 반출하지 않는다. 접근할 수 없는 항목은 UNKNOWN으로 보류한다. 예시는 이 작업에서 실제 호스트에 실행하지 않았다.

1. 기존 호스트 조회 신원으로 타이머 8개와 대응 서비스 결과를 확인한다. oneshot의 종료 상태와 다음 트리거, 주 실행 결과와 별도 publisher 성공 표시 `QT_SOP_STATUS_PUBLISHED`를 같은 자연 주기 기준으로 각각 확인한다. 강제 실행하지 않는다.

```bash
python -B verification/operations-duty/host_readonly_evidence.py --release --seconds 1
systemctl show qt-sop-local.service -p ActiveState -p Result -p ExecMainStatus
systemctl is-active qt-sop-local.timer
```

2. 기존 Chart 서비스와 같은 접근 경계에서 아래 검사를 실행한다. 부모 디렉터리의 소유자·그룹·0750, 단일 일반 파일의 소유자·그룹·0640, 길이·형식·시각을 실제 reader로 확인한다. `VALID_LOCAL_ONLY`는 로컬 검사만 통과한 상태다. `MISSING`, `ACCESS_DENIED`, `UNSAFE_OR_MALFORMED`, `STALE`, `FUTURE`는 종료 2다. 저장소 준비, 발행 세대 일치, mTLS는 별도 확인한다.

```bash
python -B verification/private-office/sop_status_backend.py --check-v1
```

3. 권한 있는 소유자가 기존 인증된 Office 원점에서 `/workspace?space=office`를 열고 동일 세션의 `/workspace/sop-clock` 응답을 로컬에서만 확인한다. v2 OFF에서 200만으로 판정하지 않는다. `local_status`가 비어 있으면 실패다. 구 Office에 후보의 세부 진단 코드가 없을 수 있다. 성공은 `actual_execution=LOCAL_REFERENCE_RECEIPT`, 검증된 `local_status`의 v1 스키마·생성 시각과 발행 세대 일치, 미승인 상태 유지까지 대조한다. 미인증 401과 로그아웃 후 401도 확인한다. 보고 누락과 전송 실패를 따로 기록한다. 실기기 인수와 업무 실행·투자 인수는 별개다.

## 2. 모바일 화면 증거

세 공간의 왼쪽 탐색과 기존 경로를 유지했다. 각 공간은 주요 작업 3–4개, 원장 상태, 시각, 예외 수를 먼저 보여 준다. 조직도·진단·합성 실험·설정을 펼쳐서 본다. 개인 자산이 없거나 잠겨 있으면 해당 상태를 명시한다.

**아래 9개 화면은 전부 합성 데이터다.** Chromium 높이 844px, 임시 인증 세션, 루프백 mTLS, 시험용 F08 보고서와 빈 부서 보고서로 촬영했다. 합성 화면에서만 시험 설정을 사용했다. 실운영의 서명 성공이나 실제 자산을 나타내지 않는다.

|화면 폭|필드|랩|오피스|
|---|---|---|---|
|320px|[필드](qt-prod-sprint-02/field-320.png)|[랩](qt-prod-sprint-02/lab-320.png)|[오피스](qt-prod-sprint-02/office-320.png)|
|390px|[필드](qt-prod-sprint-02/field-390.png)|[랩](qt-prod-sprint-02/lab-390.png)|[오피스](qt-prod-sprint-02/office-390.png)|
|1280px|[필드](qt-prod-sprint-02/field-1280.png)|[랩](qt-prod-sprint-02/lab-1280.png)|[오피스](qt-prod-sprint-02/office-1280.png)|

브라우저에서 공간 선택 포함 최대 두 번의 동작, 가로 넘침, 중복 경로, 기본 접힘, 모달 뒤로 가기·Esc·닫기·포커스 복귀, 차트 저장 후 재조회, 세션 만료와 로그아웃을 확인했다. 24시간이 지난 합성 보고서에서 참고 1·차단 1·미확인 13을 표시한 뒤 조회 실패 시 미확인 15로 돌아갔다. 실제 기기 및 사용자 유용성 인수는 남아 있다.

## 3. #150 전송과 감사

[과거 관측](https://github.com/ringoincidents/quantrade/issues/150#issuecomment-7663836452)과 [후속 분류](https://github.com/ringoincidents/quantrade/issues/150#issuecomment-7663863829)의 예외 22건은 12월 2–4일 UST HTTPError 5건, 후속 차단 15건, 독립 검토 대기 5건을 묶은 예외 1건, HQ 전달 불명 1건이다. 최근 UST·BLS 각 3회 성공과 이력은 병존한다. 감사 종료 2는 예외다. 별도 감사 READY 6건은 22건에 더하지 않는다. 이번 작업 초기에 조회한 #150 댓글 186개 중 동일 보고 digest의 발행 본문을 찾지 못했다. 삭제·편집 가능성, 발행자 및 로컬 시도 증거가 남아 있어 **미전송으로 확정할 수 없다**. 현재 호스트 상태도 미확인이다.

- 기존 감사 서비스의 읽기 권한 안에서만 실행한다. 두 DB는 이미 존재하는 서로 다른 절대 경로다. `review-queue`는 안정된 rollback journal 형식에 한해 미완료 행 100개까지 집계한다. 변경·WAL·sidecar·범위 초과·원본 불일치 시 부분 집계를 버리고 `UNVERIFIED`로 중단한다. 결과 0은 조회 성공이다. UNKNOWN은 미확인 수만 집계한다.
- 개별 READY는 기존 `review-ready`로 대조한다. 1,800초 초과, 시도 흔적 없음, 원본 일치가 모두 필요하다. 별도 소유자 승인으로 보류된 건은 `HELD_UNSENT`이고 원본은 READY다. 실제 보류 승인이나 일괄 변경은 하지 않는다.
- 아래 마지막 명령은 원격 **읽기**가 별도로 승인되어 기존 교환 권한과 신원이 이미 갖춰졌을 때만 적용된다. 이번 작업에서는 실행하지 않았다. 설정을 바꾸지 않는다. 운영자 전용 인자와 결과를 공개하지 않는다.

```bash
python -B verification/operations-duty/audit_bridge.py --audit-db "$AUDIT_DB" --outbox-db "$AUDIT_OUTBOX_DB" review-queue
python -B verification/operations-duty/audit_bridge.py --audit-db "$AUDIT_DB" --outbox-db "$AUDIT_OUTBOX_DB" review-ready --at "$CHECKED_AT"
python -B verification/operations-duty/hq_bridge.py --db "$PUBLIC_DB" reconcile --digest "$REPORT_DIGEST" --publisher-id "$PUBLISHER_ID" --token-file "$TOKEN_FILE"
```

기존 본문·digest·발행자·시도 시각·미편집 조건이 맞는 유일한 댓글과 검토된 ID가 있어야 별도 복구 승인 대상으로 올린다. 그 전에는 `DELIVERY_UNKNOWN` 유지, 재게시와 SENT 처리 금지다. 게시 입증과 수신자 인수는 별개다. 해당 시간대 시작 후 2시간 이상 경과해도 소유자의 별도 승인 없이는 후속 시간대를 열지 않는다. 감사 후속 발행도 보류 이후의 새 스냅샷과 독립 승인이 필요하다.

## 4. 비공개 전진·복원 확인표

아래 핀은 과거 관측치다. **현재 실행본과 하나라도 다르거나 읽지 못하면 중단**한다.

|물리 단위|대조할 기존 리비전과 보호 대상|
|---|---|
|sop-local|runner `471b2597f29b321469ff86c540012dbb33923976`, publisher `04f26fb6868f6200531d64c312188f3cef5b916e`. 공유 unit과 drop-in을 한 번씩만 기록하고 timer를 보호한다.|
|chart-backend|상태 핸들러 `04f26fb6868f6200531d64c312188f3cef5b916e`, 기존 Chart 모듈 `cb5ee2e50c670928af9d657f9dbb37680c81b175`. 고정 blob 4개, 실제 import 경로, 프록시와 인증 경계를 비교한다.|
|office|Office `cf477961bf59717964234d486b466ad6b773f8fc`. 서비스와 설정은 고정하고 이전 배포 ID 및 실제 복원 가능 여부를 확인한다.|
|변경 제외|Worker는 같은 Office 리비전, broker와 daily-work는 `4f19b711e24077b2cf1306a46be9c04577424eac`와 대조한다. daily-pull, 기존 감사·HQ, 타이머와 프록시는 별도 승인 범위다.|

1. 운영자는 실제 unit·drop-in·실행 사용자·소유권·모드·프로세스·이미지 digest·프록시·스케줄·제한·비용과 직전 복원본을 비공개로 보존한다. 암호화 저장소와 복원 시험, 기존 데이터 복제본으로 구 reader 호환성, 자연 주기와 발행 결과를 각각 확인한다. 변경 전·후 원본과 SHA-256, 명시적인 원래 부재, 시도 순서를 보관한다. 읽기 실패를 부재로 기록하지 않는다.
2. [기존 플래그 표](QT_OPS_RELEASE_QT_PROD_SPRINT_01.md#플래그) 및 [planner의 FLAGS](../scripts/qt_ops_release_preflight.py) 기준으로 7개 소유자별 실제 유효값을 대조한다. SOP 상태 v2·보고 요약·실행, 연구 전달, daily v2, DART 주식수, F08이 모두 OFF여야 한다. 기존 Chart backend·remote, Stage A, 인증·암호화, HQ exchange·recovery·continuation 권한은 따로 확인한다. 설정·키 원문은 입력하지 않는다.
3. 아래는 사전 검토한 비공개 해시·리비전·불리언만 처리하는 기존 함수 호출 순서다. 실제 실행 권한은 없다. 전진 계획은 검토된 대상과 순서를 명시하고, 복원 검토에는 별도 보관한 검토 digest를 쓴다. 시도 목록에는 중단된 마지막 시도도 포함한다.

```python
from scripts.qt_ops_release_preflight import plan, plan_digest, rollback
planned = plan(before, after, old_pins, reviewed_candidate_sha,
               flags=observed_flags, order=reviewed_order, targets=reviewed_targets)
digest_for_independent_review = plan_digest(planned)
# 복원 검토 시 새로 관측한 상태와 외부에서 고정한 검토 digest 사용
proposal = rollback(current, planned, attempted_prefix, current_pins=observed_pins,
                    flags=current_flags, reviewed_sha256=independently_recorded_digest)
```

4. 별도 승인이 있을 때에만 승인된 대상에 대해 공유 SOP → Chart → Office 순으로 한 물리 단위씩 검토한다. 매번 유효 핀, 기존 시각과 권한, 자연 주기와 발행, v1 서명·거부, 기존 Chart와 소유자 인증을 대조한 후 다음 단계로 간다. 새 플래그 활성화는 이 범위 밖이다.
5. 실패하면 진행을 멈춘다. 모든 객체와 실제 프로세스를 OLD / NEW / UNKNOWN으로 대조한다. 기록 밖 변경, 미확인 핀·플래그·해시는 즉시 조사한다. 시도한 구간의 확인된 NEW만 역순으로 복원한다. Office는 정확한 직전 배포 ID, 서비스는 원본 바이트와 권한으로 복원하며 원래 없던 파일만 개별 검토한다. 기존 OLD는 유지한다. 파일이 복원되어도 새 프로세스가 남을 수 있다. 재검증 후 승인된 재적용과 자연 주기·v1·인증 인수를 확인한다. 원장·예약·보관 자료·상태 파일은 삭제하거나 되감지 않는다.

## 5. #142 F08 및 #182 인수 경계

- F08 보고서와 사전 점검 모두 소유자 전용 32 MiB 이하의 분리된 메모리 사본을 사용한다. 원본을 SQLite로 열지 않는다. 두 저장소의 기존 접근 게이트를 읽기 전후 확인한다. 동시 변경·WAL·마운트 상실 시 이전 결과를 표시하지 않는다. `entry_report.py --preflight`는 권한 있는 소유자 환경의 읽기 전용 진단이다. Stage A에서는 차단한다.
- 기존 한도 원장은 DELETE/EXTRA 예약 커밋과 전송 직전 승인 대조를 유지한다. 어댑터 생존 중 파일 장치·inode가 바뀌면 전송을 거절한다. 응답 시각 역행, 시간대 누락, KST 일자나 거래일 후보 변경도 거절한다. 이미 확정한 예약은 돌려주지 않는다. 재시작·이전 백업 복원 뒤의 전역 단일 원장 신원이나 실제 전원 장애 복구까지 증명하지는 않는다.
- #142는 S1.2부터 실증이 남아 있다. 운영자는 개인 암호화 저장소·복원과 승인자 신원을 검증한다. 데이터 담당자는 시장별 이용권, 최신 정규장과 휴장·조기종료, 확정 종가·기업행사·조정 기준을 확인한다. 실제 참고값은 계속 BLOCKED다. 기존 저녁 SOP의 당일 KST 확인용 loader는 운영 main에 연결하지 않았다. S1.3은 별도 승인된 자동 갱신, 같은 입력과 기준의 최소 10거래일 대조, 차이 전수 설명, 누락·지연 표시, 모바일 접근성과 유용성 인수가 필요하다. S1.4 기록과 명시적 승인 전에는 기존 알림을 전환하지 않는다.
- #182는 별도 업무다. `ClientCapitalRuntime`의 목표·현금흐름, `compile_company_strategy`의 검토 지시, `audit_daily_case`의 근거 범위, `assess_portfolio_opportunity`의 대안·여력, `create_risk_opinion`과 `InvestmentOfficeInstitutionalBridge.bind`의 위험·사건 연결을 재사용할 수 있다. 기존 합성 검증은 독립적인 실제 위원회 인수가 아니다. 실제 자산·부채·조건부 현금흐름 대조, 12/36/60개월 지연·부족 시나리오, 시점 고정 시장·업종 범위와 독립 후보, 순환·추세·가치·현금·패시브 대안의 재원·거래비용·위험 거부권, 사전 고정한 기준 대비 모의 성과와 다음 계획이 남았다. #142 순서를 건너뛰거나 새 전략을 가동하지 않는다.

## 6. 재현 기록

작업 시작점과 시험 코드에서 같은 23개 그룹을 실행했다. Python 3.12, 네트워크 차단 컨테이너, 임시 합성 파일을 사용했다. 합계는 중복 가능성이 있는 실행 건수다.

|그룹|시작점|후보|
|---|---:|---:|
|vault / reference / macro|104 / 30 / 8|104 / 30 / 8|
|duty / workbench / office|122 / 88 / 305|124 / 90 / 307|
|capabilities / institutional|187 / 206|187 / 206|
|valuation / counter / worker / office-register|97 / 16 / 19 / 4|97 / 16 / 19 / 4|
|별도 pytest 파일 11개|96|96|
|통과 합계|1,282|1,288|

[기존 회귀 명령](QT_OPS_RELEASE_QT_PROD_SPRINT_01.md#재현-절차)의 12개 suite와 11개 pytest 파일에 이어 아래 명령을 사용한다. Git 과거 객체, 프로젝트의 기존 시험 의존성, 별도 Chromium·Playwright 환경이 필요하다. 임시 경로는 Git 트리 밖의 소유자 전용 디렉터리를 사용한다.

```bash
set -euo pipefail
python -B -S scripts/qt_release_offline.py office-public
python -B scripts/qt_ops_release_preflight.py
python -B scripts/qt_release_copy_contract.py
for part in v1 sop ledger services
do
  python -B "scripts/qt_release_cross_pin_${part}.py"
done
docker build --network none -t qt-handoff-worker -f verification/fundamental-case/Dockerfile .
python -B scripts/qt_release_cross_pin_archive.py
docker build -t qt-handoff-office -f verification/private-office/Dockerfile.ui-auth-chart-frontend .
docker run --rm --network none --entrypoint python qt-handoff-office -B -m unittest test_ui_authenticated test_entry_report
docker run --rm --network none --entrypoint tar qt-handoff-office -C /app -cf - chart-lab-assets | tar xf - -C "$TMPDIR"
python -B scripts/qt_release_office_browser.py --chart-assets "$TMPDIR/chart-lab-assets" --screenshots "$TMPDIR/screens"
```

- 표준 라이브러리 전용 office-public 267건 중 266건 통과, root 소유 파일이 필요한 1건 생략. 비관리자 office 단독 시험에서는 같은 이유로 2건 생략했다. 전체 회귀의 격리 컨테이너와 별도 보관 호환 시험에서 해당 소유권 검사를 유지한 채 실행했다.
- planner 7건, COPY와 import, v1·SOP·ledger·서비스·archive 교차 시험 통과. Worker ↔ Office 양방향, 실제 과거 모듈과 합성 루프백 mTLS, 인증서·키 거절, 후보 v2 OFF 404, 구 v1 보관 양방향을 확인했다. v2 영수증은 후보에서만 검사했다.
- 두 이미지 빌드와 UID/GID 65534 실행, 일일 v2 클라이언트 9건, Office 인증·보고서 24건, 컨테이너 교체 후 합성 저장소·백업 대조와 세 화면 폭 브라우저 시험 통과. 로컬 Office 빌드는 npm 설치 단계에만 기존 프록시 신뢰 CA를 임시 BuildKit 마운트로 사용했다. 저장소의 Dockerfile과 의존성·CI 설정은 변경하지 않았다. [기존 CI](../.github/workflows/qt-release-integration.yml)의 원본 Dockerfile 결과와 로컬 브라우저 시험을 구분한다.

### 이번 변경 파일

- `verification/private-office/`의 `sop_status_transport.py`, `sop_status_backend.py`, `test_sop_status_transport.py`, `ui_authenticated.py`, `ui_functional_preview.py`, `test_ui_authenticated.py`, `entry_report.py`, `test_entry_report.py`
- `verification/operations-duty/`의 `audit_bridge.py`, `test_audit_bridge.py`
- `quantrade/workbench/`의 `reference_attempts.py`, `reference_close.py` 및 `tests/workbench/test_reference_close.py`
- `scripts/`의 `qt_release_cross_pin_services.py`, `qt_release_office_browser.py`
- 이 문서와 `architecture/qt-prod-sprint-02/`의 합성 화면 9개

**HQ 기록 제안** — MNEMOSYNE에는 최종 핀·비교 기준·제한 CI와 합성 시험 범위, R1/E2 미인수, #150 전송 불명과 감사 대기, #142의 이용권·실제 10거래일·사용자 인수, #182 별도 범위와 다음 자연 주기 증거 담당자를 기록한다. HQ가 별도로 기록하며 이번 작업에서는 쓰지 않았다.
