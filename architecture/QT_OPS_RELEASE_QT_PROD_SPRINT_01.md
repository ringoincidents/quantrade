# QT-PROD-SPRINT-01 릴리스 인수인계

2026-12-13 KST · [Draft #196](https://github.com/ringoincidents/quantrade/pull/196) · **HOLD**. 기본 플래그 OFF인 제한 배포와 개별 기능 활성화 모두 독립 검수 전까지 보류한다.

- 출발점은 [#184](https://github.com/ringoincidents/quantrade/pull/184)의 `fe7236cac3743dd321ac03537140d41b5ffd5177`이다. [기준 CI](https://github.com/ringoincidents/quantrade/actions/runs/48957843473)와 [Founder 전달 검수 결과](https://github.com/ringoincidents/quantrade/pull/184#issuecomment-7649456294)를 대조했다. E2 FAIL, R1 및 활성화 BLOCKED 판정은 그대로 유효하다.
- 고정 소스 후보는 [`22ebed23c4759375372b190475938e9c1effae06`](https://github.com/ringoincidents/quantrade/commit/22ebed23c4759375372b190475938e9c1effae06)이다. 이 문서만 추가된 PR 끝 커밋과 소스 차이가 없는지 확인하고, 검수 대상 SHA와 CI 실행 ID를 #150에 함께 기록한다. 최종 병합 결과가 다르면 다시 검수한다. 움직이는 브랜치나 로컬 이미지 태그를 배포 식별자로 쓰지 않는다.
- #196은 차이 검토를 위해 #184의 소스 브랜치를 대상으로 열었다. #184에 직접 병합하지 않는다. 통합 브랜치 `integration/quantrade-1.0-20261129`에서 관찰한 커밋은 `b743a9522b8099e634b727b52785de703fca637b`이다.
- [R1](QT_OPS_RELEASE_CORRECTIVE_R1.md), [R3](QT_OPS_RELEASE_ROLLBACK_R3.md), [R4](QT_OPS_RELEASE_PREFLIGHT_R4.md), [R5](QT_OPS_RELEASE_REGRESSION_R5.md)와 [기존 복구 절차](QT_RELEASE_ROLLBACK_2026-12-11.md)를 보완한다. 이 문서에는 운영 설정, 키, 개인정보, 실제 계좌 자료를 싣지 않는다.

## 변경 범위와 증거

아래 VERIFIED는 명시한 시험 환경에서 확인한 동작에 한정한다. 실제 운영은 모두 BLOCKED다. 전체 43개 파일과 변경 전후 내용은 [고정 비교](https://github.com/ringoincidents/quantrade/compare/fe7236cac3743dd321ac03537140d41b5ffd5177...22ebed23c4759375372b190475938e9c1effae06)에서 확인할 수 있다.

|업무와 단계|파일과 변경 이유|검증 범위와 남은 조건|
|---|---|---|
|일반 HQ·감사 VERIFIED|`verification/operations-duty/`의 `hq_bridge.py`, `audit_bridge.py`, `operations_audit.py`, `host_readonly_evidence.py` 및 각 `test_*.py`. 기존 public_duty·handoff·영수증 체계에 원문, 발신자, 시각 대조와 건별 보류를 추가했다.|과거 발행 추정, 중복 전송, 역행 시각, 재시작과 대기 6건을 재현했다. 운영자 승인과 실제 원격 대조가 필요하다.|
|E2 VERIFIED|`quantrade/institutional/organization.py`와 `verification/private-office/`의 `sop_due_runner.py`, `sop_execution.py`, `sop_local_cycle.py`, `sop_status_publish.py`, `test_sop_local_cycle.py`. 같은 슬롯의 결과와 종료를 단일 트랜잭션으로 연결하고 배타 잠금에서 복구한다.|강제 프로세스 종료·재시도·기존 결과·손상·중복을 시험했다. 900초 초과 시작은 실행 추적 ON에서만 RESULT_ON_FILE 또는 NO_LINKED_RESULT로 대조한다. 종료 시각을 추정하지 않는다. 미해결·손상은 차단하고 저하 상태 exit 2를 유지한다.|
|N1–N3 VERIFIED|같은 Office 경로의 `sop_status_transport.py`, `sop_status_backend.py`, `sop_status_publish.py`, `ui_authenticated.py`, `test_sop_status_transport.py`. v2 확장 계약을 서명에 포함하고 잠금 안에서 시각을 읽는다. 응답 오류·재전송·형식 오류를 거부한다.|이전 v2의 공통 필드 범위와 서명된 v1 경로를 확인했다. 오래된 상태·품질 저하를 정상으로 숨기지 않는다. 단일 프로세스와 신뢰 가능한 시계가 필요하다. v1의 잔여 위험과 실제 인증 경계는 별도 검수한다.|
|N4·N6 VERIFIED|`broker_archive.py`, `broker_daily_work.py`, `daily_pull.py`, `test_daily_archive.py`와 publisher. 일별 보관 경로·시점·해시를 확인하고 실수집 의존성을 필요한 시점에만 가져온다.|v1 양방향, v2 분리와 변조 거부를 시험했다. 새 v2 전용 자료는 구버전 호환 대상에서 제외한다. 운영 암호화·과거 전체 자료 검증은 남아 있다.|
|N5·R1 IMPLEMENTED / 운영 BLOCKED|`scripts/qt_ops_release_preflight.py` 및 읽기 전용 수집기. 서비스별 SHA와 물리 객체를 분리하고 허용된 항목과 해시만 받는다.|중단 지점별 복구 등 합성 시험 7개가 통과했다. 실제 적용 전후 파일 및 호스트의 복구 증거는 없다.|
|N7·패키징 VERIFIED|`.github/workflows/qt-release-integration.yml`, `scripts/qt_release_copy_contract.py`, Worker `Dockerfile`, Office `Dockerfile.ui-auth` 및 `Dockerfile.ui-auth-chart-frontend`, `verification/chart-lab-native/`의 `package.json`, `package-lock.json`, `.gitignore`. 중복 빌드와 권한 문제를 줄이고 패키지 버전을 고정했다.|기존 두 작업에서 회귀 범위를 확대하고 같은 PR의 대체된 실행만 취소한다. 실행 비용 절감액은 측정하지 않았다.|
|교차 시험 VERIFIED|`scripts/qt_release_cross_pin_{archive,ledger,services,sop}.py`와 기존 `qt_release_cross_pin_v1.py`. Git의 고정 버전을 분리 실행한다.|Worker와 Office 양방향, Chart Lab 네 모듈의 blob, mTLS, SOP 전송·일정·원장 해시를 검증했다. 운영의 모든 과거 스키마와 실서버 TLS까지 보증하지 않는다.|
|#142 INTEGRATED / 합성 VERIFIED|`quantrade/workbench/{entry_review,local_report}.py`, `tests/workbench/test_entry_review.py`, Office `entry_report.py`, `ui_authenticated.py`, `test_entry_report.py`, `test_ui_authenticated.py`와 `scripts/qt_release_office_browser.py`. 기존 close_parity, entry_monitor, 발행 묶음과 인증 화면을 연결했다.|승인·철회·거래일·통화·조정 조건, 공급자 오류, 출력 해시와 세션 만료를 확인했다. 실제 종가와 자동 일정은 BLOCKED다.|
|#182 INTEGRATED / 모의 VERIFIED|`tests/institutional/test_investment_office_bridge.py`의 `test_synthetic_client_review_hold_and_counterfactual_learning`. 기존 고객 임무, 전략, 조사, PE·DCF, 대안, 위험 의견, 위원회, 결정, 성과·학습을 호출한다.|HOLD를 기록하고 집행 없이 성과를 유지했다. 반사실 학습을 구분한다. 실제 독립 심사나 전략 수익성, Chart Lab 결과에 근거한 투자판단은 검증하지 않았다.|

## 재현 절차

작업은 외부 서비스 접근과 실제 자료를 차단한 환경에서 수행한다. 저장소 밖의 소유자 전용 임시 위치가 필요하다. 전체 회귀는 Python 3.12, 네트워크 없는 임시 컨테이너, 읽기 전용 루트와 전용 tmpfs에서 실행했다. 소유자 검사를 위해 해당 임시 컨테이너 안에서만 UID 0으로 실행했고 모든 capability를 제거했다. 실제 이미지의 사용자 시험은 별도로 수행했다. 테스트용 패키지는 pytest 9.2.0, requests 2.34.2, urllib3 2.8.0, pandas 3.1.2, exchange_calendars 4.13.4를 사용했다. 아래는 저장소 루트에서 실행하는 동등한 명령이다.

```bash
set -euo pipefail
git diff --check fe7236cac3743dd321ac03537140d41b5ffd5177 22ebed23c4759375372b190475938e9c1effae06
for suite in vault reference macro duty workbench office capabilities institutional valuation counter worker office-register
do
  python -B scripts/qt_release_offline.py "$suite"
done
for f in tests/test_*.py research/scripts/test_*.py research/social-event-study/{*,*/*}/test_*.py
do
  if test -f "$f"
  then
    PYTHONPATH="$PWD:$PWD/research/social-event-study/collector_v1:${PYTHONPATH:-}" python -B -m pytest -q -p no:cacheprovider "$f"
  fi
done
python -B -S scripts/qt_release_offline.py office-public
```

|실행|기준|후보|
|---|---:|---:|
|vault / reference / macro|104 / 30 / 8|104 / 30 / 8|
|duty / workbench / office|107 / 73 / 272|121 / 78 / 296|
|capabilities / institutional|187 / 205|187 / 206|
|valuation / counter / worker / office-register|97 / 16 / 19 / 4|97 / 16 / 19 / 4|
|추가 pytest 파일 11개|96|96|
|총 23개 그룹의 통과 실행 수|1,218|1,262|

중복 가능한 실행 수다. 최종 23개 그룹의 실패는 0이다. 별도 office-public 257회와 다음 검증은 합계에서 제외했다. CI에서는 해당 브랜치의 handoff-offline과 handoff-release-images를 확인한다. 별도 P1 커널 워크플로도 확인한다. 통합 전용 전체 매트릭스·Python 3.14·다른 Office 이미지·공공 데이터 3개 작업의 SKIPPED는 통과에 포함하지 않는다.

```bash
python -B scripts/qt_ops_release_preflight.py -v
python -B scripts/qt_release_copy_contract.py
for probe in v1 sop ledger services
do
  python -B "scripts/qt_release_cross_pin_$probe.py"
done
docker build --network none -t qt-handoff-worker -f verification/fundamental-case/Dockerfile .
python -B scripts/qt_release_cross_pin_archive.py
docker build -t qt-handoff-office -f verification/private-office/Dockerfile.ui-auth-chart-frontend .
docker run --rm --network none --entrypoint python qt-handoff-office -B -m unittest test_ui_authenticated test_entry_report
docker run --rm --network none -i --entrypoint python qt-handoff-office -B - < verification/private-office/test_daily_reference_v2_client.py
python -B scripts/qt_release_office_browser.py
assets=$(mktemp -d)
docker run --rm --network none --entrypoint tar qt-handoff-office -C /app -cf - chart-lab-assets | tar xf - -C "$assets"
npm --prefix verification/chart-lab-native run test:browser -- "$assets/chart-lab-assets"
```

- CI 파일에서 고정 Git 객체의 fetch 목록과 컨테이너 재생성 명령을 재사용한다. v1과 원장 각 4개, SOP 상태 5개, 아카이브 4개 버전을 시험했다. 구형 reader의 해시 검증과 일정 처리 범위를 넘어서는 의미 호환성은 미확인이다. 다른 키, 만료, 재사용, 변조, 인증서 누락, OFF 상태의 v2 요청을 시험했다.
- COPY 계약은 Worker 15개, Office 108개 소스다. 두 실제 이미지에서 UID/GID 65534, Python 3.12, 가격·일별 자료·참조 평가 자체 시험, Office 20개와 v2 클라이언트 9개, 차트 번들을 확인했다. 격리된 임시 볼륨으로 컨테이너를 바꿔 `restart_storage_probe.py write`와 `read`를 순서대로 실행해 `CROSS_CONTAINER_PERSISTENCE_AND_BACKUP_PASS`를 확인했다. 운영 볼륨 복원 검증은 남아 있다.
- 로컬 이미지 빌드 시점은 `85e50c15e8ed9e3c3a08f08f8738185f3bd6ef74`이다. 이후 변경은 시험 스크립트 2개, npm 시험 명령과 무시 목록이다. 실제 포함된 렌더러로 두 화면 폭에서 로그인, 종가 보고서, 합성 차트 1,200봉, 주봉 전환, 같은 세션의 복원과 로그인 만료를 시험했다. 브라우저 시험은 Python Playwright, Chromium, OpenSSL, Node/npm과 고정된 이전 Chart Lab 소스가 필요하다. 실제 휴대전화 검수는 남아 있다.
- 초기 실패도 재현 조건에 포함한다. 저장소 내부로 판정된 임시 경로와 누락된 연구 의존성은 별도 시험 환경에서 해결했다. Docker 데몬과 공유되지 않는 임시 메모리 경로는 아카이브 바인드에 쓸 수 없었다. 데몬이 읽는 임시 디렉터리에서 재실행했다. npm 인증서 오류는 로컬 빌드에서 한시적 CA 마운트로 해결했다. 인증서 검증은 유지했다. 제한적인 체크아웃 권한 때문에 비루트 사용자가 코드 파일을 읽지 못해 이미지 안의 공개 코드 권한을 수정했다.
- 승인 누락·과거 철회 누락을 호출 전에 막지 못했던 두 실패를 고쳤다. 누락된 브라우저 진입점을 복구하면서 구버전 모듈 혼입과 브라우저의 문자열 평가 차단을 확인했다. 버전별 import를 분리하고 화면 요소를 기다리도록 수정했다. CSP 설정은 유지했다.

## 운영자 사전 점검과 적용 순서

상태 조회 권한만 가진 기존 운영자가 비공개 공간에서 수행한다. 이전 수집 결과를 이번 실측으로 간주하지 않는다. 기존 운영자 전용 수집기와 대조하고 원본 설정·개인 경로·키·금융 자료는 반출하지 않는다. 수집기를 검증할 수 없거나 접근이 거부되면 UNKNOWN으로 보류한다. 권한 변경, 강제 주기 실행, 운영 API 호출은 이 절차에 포함되지 않는다.

```bash
python -B verification/operations-duty/host_readonly_evidence.py --release --seconds 1
systemctl show qt-sop-local.service -p ActiveState -p Result -p ExecMainStatus
systemctl is-active qt-sop-local.timer
python -B verification/private-office/daily_pull.py --check-v2-archive
```

- 8개 타이머의 활성 상태와 최근 트리거, 대응 서비스 결과, 공개 업무·감사·감사 발송 저장소의 집계를 각각 확인한다. oneshot의 종료 후 inactive는 실행 결과와 함께 판독한다. 짧은 샘플로 비용과 장기 부하를 판정할 수 없다. `publisher_verified=false`와 `release_authorized=false`를 유지한다. 다음 자연 주기에서 `QT_SOP_STATUS_PUBLISHED`, 해당 세대의 상태 시각과 서명된 v1 조회, 비인증 거절을 각각 확인한다. 주 서비스의 종료 코드만으로 발행을 확정할 수 없다.
- 마지막 명령은 **별도 daily v2 후보** 점검에만 사용한다. 기존 상위 경로·v1·별도 v2 경로의 소유자, 권한 0700, 동일 장치, 경로 분리와 링크 여부를 확인한다. `QT_DAILY_V2_LAYOUT_PASS encryption_attested=false`가 나와도 암호화와 복원 가능성은 독립 증빙이 필요하다. 미구성 시 v2만 계속 OFF로 두며 자동 생성·이관·권한 변경을 하지 않는다.
- 변경 전 모든 unit·drop-in·환경 플래그의 실제 유효값, 실행 파일·이미지 해시, 실행 사용자, 권한, 자원 제한, 타이머와 프록시, 배포 ID와 직전 복원 가능 ID를 운영자가 비공개로 보존한다. 파일별 적용 전·후 바이트, 원래 없던 파일, 적용 순서를 고정한다. 해시만 서로 다른 검토자와 대조한다. `qt_ops_release_preflight.py`는 합성 판정 도구다. 여기에 설정 원문을 입력하지 않는다.

### 조건을 충족한 뒤 검토할 제한 배포

아래 이전 버전은 R3 및 [이전 Chart Lab 확인 기록](https://github.com/ringoincidents/quantrade/issues/150#issuecomment-7650381843)의 비교값이다. 최신 실측과 다르면 중단한다. 각 대상은 모두 위 고정 소스 후보를 사용하며 단계별 중단과 복원이 가능해야 한다.

1. **SOP runner와 publisher**는 공유 서비스 한 개의 물리 파일 묶음으로 검토한다. 기존 runner `471b2597f29b321469ff86c540012dbb33923976`, publisher `04f26fb6868f6200531d64c312188f3cef5b916e` 각각의 실행 경로와 import 루트를 대조한다. 실제 시간대 DB, SQLite JSON, fcntl과 기존 읽기 권한이 필요하다. flags OFF에서도 미실행·연기 관련 원장 동작이 바뀔 수 있다. 운영본의 승인된 격리 복제본으로 먼저 의미와 읽기 호환성을 확인한다. 정규 주기와 publisher를 각각 검증하기 전 다음 단계로 넘어가지 않는다.
2. **Chart 상태 백엔드** 기존 `04f26fb6868f6200531d64c312188f3cef5b916e`. 기존 Chart Lab 모듈은 `cb5ee2e50c670928af9d657f9dbb37680c81b175`의 `chart_lab_remote.py`, `chart_lab_office.py`, `storage_layout.py`, `command_contract.py`와 blob을 비교한다. `qt_release_cross_pin_services.py`에 정확한 해시를 고정했다. 기존 mTLS 체인·호스트명·클라이언트 인증서·프록시 허용 경로를 독립 확인한다. 승인된 v1 서명 요청의 유효성, 잘못된 인증 거부, v2 OFF의 404와 원래 차트 경로를 확인한다. 인증서나 키를 수집 결과에 포함하지 않는다.
3. **Office** 기존 `cf477961bf59717964234d486b466ad6b773f8fc`. Chart용 Dockerfile은 Node 22, KLineCharts 10.1.1, esbuild 0.25.0으로 빌드하고 Python 3.12로 실행한다. 원래 서비스와 직전 배포 ID를 고정한다. 기존 인증·Origin·쿠키 만료·로그아웃과 `/workspace?space=lab`, `/chart-lab`, `/workspace?space=office`를 실제 사용자 세션에서 점검한다. 개인 영속 저장소 없는 Office에서 F08은 OFF를 유지한다.
4. **범위 밖**인 Worker는 이전 Office와 같은 SHA, broker/daily-work는 `4f19b711e24077b2cf1306a46be9c04577424eac`를 대조한다. 독립 daily-pull, 기존 타이머, 프록시도 유지한다. 운영 감사·HQ 복구는 기존 실행 파일의 별도 핀과 복원 절차가 확인된 뒤 별건으로 검수한다. 유료 호출·주문·실거래 권한은 없다.

### 플래그

모두 미설정 시 OFF이며 코드의 활성 조건은 문자열 `1`이다. 제한 배포에서는 변경 대상 7개를 모두 OFF로 대조한다. 기존 인증·보안 설정 및 이미 운용 중인 별도 서비스 상태는 임의로 바꾸지 않는다.

|기본 OFF|대조 대상|
|---|---|
|`QT_SOP_STATUS_V2_ENABLED`|publisher, Chart 상태 백엔드, Office|
|`QT_SOP_REPORT_SUMMARY_ENABLED`|publisher, Office. v2 별도 검수 후에만 검토|
|`QT_SOP_EXECUTION_ENABLED`|runner, publisher, Office. v2 별도 검수 후에만 검토|
|`QT_RESEARCH_HANDOFF_REFERENCE_ENABLED`|runner|
|`QT_DAILY_REFERENCE_V2_ENABLED`|runner, daily-work, daily-pull, Office|
|`QT_DART_SHARE_REFERENCE_ENABLED`|Worker|
|`QT_ENTRY_REPORT_ENABLED`|Office. `QT_MANUAL_PORTFOLIO_ENABLED`, 개인 DB, 기존 암호화 저장소 검증 필요|

기존 `QT_CHART_LAB_BACKEND_ENABLED`와 `QT_CHART_LAB_REMOTE_ENABLED`, Stage A 상호 배타 조건, 기존 인증 설정은 유효값을 별도로 대조한다. `QT_HQ_EXCHANGE_ENABLED`, `QT_HQ_RECOVERY_ENABLED`, `QT_HQ_CONTINUATION_ENABLED`도 기본 OFF이며 서로 다른 권한이다. 이 문서는 활성화를 지시하지 않는다. v2에는 단일 프로세스, 신뢰 가능한 비역행 시계, 최대 4,096개 nonce, 재시작 초 차단과 60초 유효기간 검토가 필요하다. 다중 프로세스 보장은 없다.

### 부분 적용과 복원

오류가 발생하면 진행을 멈춘다. 승인된 정비 잠금 아래 사전 기록과 유효 플래그를 먼저 대조한다. 각 물리 객체와 실행 중인 핀을 별개로 OLD, NEW, UNKNOWN으로 구분한다. 검토 해시가 다르거나 UNKNOWN 또는 미기록 변경이 있으면 덮어쓰지 않는다. 적용 기록에 있는 NEW만 역순으로 복원한다. Office는 정확한 이전 배포 ID, Chart와 SOP는 원래 unit·drop-in 바이트와 소유자·모드를 사용한다. 원래 없었던 것으로 명시한 신규 설정만 별도 승인 범위에서 원상복구한다. 공유 파일은 한 번만 복원한다. 다시 불러오기 전 설정의 유효성을 검사하고 이후 모든 OLD 해시, 실행 핀, 타이머와 v1 자연 주기를 재확인한다. 원장·아카이브·영수증은 유지한다. 구버전이 새 자료를 이해하지 못하면 호환되는 검수된 읽기 전용 버전에서 정지한다. 실제 환경 복원 시험은 BLOCKED다.

## #150, #142, #182의 다음 검증

[기존 #150 관측](https://github.com/ringoincidents/quantrade/issues/150#issuecomment-7663836452)과 [후속 분류](https://github.com/ringoincidents/quantrade/issues/150#issuecomment-7663863829)는 이번 세션의 운영 실측과 구분한다. 12월 2–4일 UST HTTPError 5건과 후속 차단 15건, 검토 대기 5건을 묶은 예외 1건, HQ 불명 1건으로 예외는 총 22건이다. 최근 UST와 BLS 각 3회 성공은 과거 실패를 해소하지 않는다. 별도 감사 READY 6건은 이 합계 밖이다. `operations_audit.py`의 `operational_context`는 소스별 최근 예정 슬롯과 이력, 최근 복구, 연쇄 차단, 검토 수와 독립 확인 항목을 구분한다. 감사는 정상 0, 예외 2, 실행 오류 1을 유지한다.

승인된 담당자만 소유자 전용 경로와 기존 읽기 권한을 사용한다. 아래 변수는 운영자의 비공개 파일 경로와 검토한 식별자다. 원격 조회는 이미 허용된 읽기 전용 신원과 교환 설정이 있는 경우에만 가능하다. 이 예시들은 발행하지 않는다.

```bash
python -B verification/operations-duty/hq_bridge.py --db "$PUBLIC_DB" reconcile \
  --digest "$REPORT_DIGEST" --publisher-id "$PUBLISHER_ID" --token-file "$TOKEN_FILE"
python -B verification/operations-duty/audit_bridge.py --audit-db "$AUDIT_DB" \
  --outbox-db "$AUDIT_OUTBOX_DB" review-ready --at "$CHECKED_AT"
```

1. 일반 HQ는 본문·digest·게시자·편집 여부·시각이 일치하는 유일한 `REMOTE_PUBLICATION_VERIFIED`에 한해 별도 승인 후 `apply-reconcile`에 동일 인자와 검토된 `--comment-id`를 사용한다. 원래 시도와 사건 기록을 보존하고 복구 영수증을 추가한다. 게시 확인은 수신자의 업무 인수 증명이 아니다. 일치하지 않으면 DELIVERY_UNKNOWN을 유지한다. 해당 시간 시작에서 2시간 이상 경과한 건은 소유자 승인 뒤 `approve-continuation --digest … --approval-ref …`로 후속 시간대만 검토한다. 원본 재발행은 금지한다.
2. 감사는 한 번에 한 행씩 조회한다. 1,800초가 지난 미시도·미발행 READY가 원 감사와 정확히 일치해 `STALE_READY`로 확인될 때만 소유자에게 보류 근거를 요청한다. 별도 승인 뒤 같은 DB 쌍에 `approve-continuation --at … --digest … --approval-ref …`를 사용한다. 승인 참조는 건별로 고유해야 한다. 원본 READY를 유지하고 `HELD_UNSENT` 영수증으로 분리한다. 시도 흔적·충돌·불명 건은 즉시 중단한다. 가장 최근 보류 뒤 새 검증 스냅샷만 `prepare`로 검토한다. prepare는 로컬 쓰기다. 외부 발송과 실제 수신 확인은 별도 절차다.
3. GPT와 독립 검수자는 변경 전후 감사의 실제 코드별 집계, 정상 주기와 검토 대기 5건을 재확인한다. 원장 자료나 exit 2를 지우지 않는다. 운영자는 비공개 증빙의 해시와 판정만 공유한다. Founder는 필요할 때만 건별 후속 전송 허가와 최종 인수를 결정한다.
4. #142는 승인된 읽기 어댑터를 `entry_review.run(directory, watchlist, read_close, reference_confirmed=True)`에 연결한다. MANUAL 모드에서는 사전에 기록한 동일 기준과 승인 시각을 확인한다. 로컬 선언은 시장자료 이용권과 실제 승인자의 신원 검증을 대신할 수 없다. `read_close(instrument, session_date)`는 payload, 시간대 포함 retrieved_at, revision과 KRX endpoint 또는 Massive adjusted를 반환한다. 운영 자격과 시세 권한이 확인될 때까지 입력 응답을 이용한 계약 시험으로 한정한다. 참고 가격은 BLOCKED로 유지한다. 합성 사례에서만 REVIEW·WAIT·BLOCKED를 비교했다. `runs.sqlite3`는 기존 개인 DB와 같은 승인된 저장 위치에서 읽는다. 실제 거래일·확정 종가·기업행사·10거래일 대조·모바일 검수는 남아 있다.
5. #182는 별도 권한을 가진 리스크 검수자와 실제 위원회가 동일 사건의 근거를 인수해야 한다. 실제 포트폴리오와 성과 기록을 만들지 않았다. 먼저 비공개 승인 범위에서 투자 제약과 대안 자료를 확인하고, 기존 위원회·위험·학습 테스트에 같은 경계를 적용한다. 실거래와 자동 주문은 범위 밖이다.


## 2026-12-13 단일 통합 후보 RC — 후속 인수 기준 (HOLD)

위의 과거 소스/시험 핀은 역사적 증거로 보존한다. **이번 통합 후보의 응용 소스 핀은 `ee66a2fce59f3db8129c2f687e2826a339e5f6f4`** 이다. 이 절만 추가된 HEAD와 소스 차이를 다시 대조한다. 통합 대상은 `integration/quantrade-1.0-20261129`의 관찰 핀 `b743a9522b8099e634b727b52785de703fca637b`이다. 통합 PR은 검수용이며 병합/배포 승인이 아니다. 이전 PR을 각각 병합하지 않고 정확한 조상 관계와 단일 diff를 확인한다.

|후속 후보|고정 HEAD|기존 CI 증거|
|---|---|---|
|#184|fe7236cac3743dd321ac03537140d41b5ffd5177|48957843473|
|#196|506aa98518c9efe03e5d8e3d398a2d3d0039d305|49059287782 / 49059287967|
|#197|2e13aac183cf52ea304522304ac394b7988bdea0|49063449353|
|#198|1c8625c0d997db2971e6f8621d70874e5d651822|49064768697|
|#199|8d110359cfa3237ace1b1d73054d433c3ef8f886|49065839786|
|#200|efdb616f554c08381d8041dce4f83abe9436e1e3|49066816373|

각 CI는 해당 후보의 두 handoff 작업 또는 별도 커널 작업에 한정되며, 생략된 작업을 통과로 계산하지 않는다. 기존 자동 코드 검수는 새 주요 결함 없음으로 보고했으나, #196–199의 과거 검수 스레드 및 독립 운영 승인은 별도로 대조한다. 실제 호스트의 배포, 개인 데이터 이용, 권한, 롤백을 검증한 것은 아니다.

통합 추가 변경: 두 Office 이미지에 새 F08 모듈(provider_probe, reference_close, reference_attempts)을 포함하고 명시적 import 자체시험을 추가했다. 신규 이미지 빌드/통합 CI 및 최종 SHA 자동/독립 검수는 **미검증**이다. 기존 CI를 재사용하며 별도 유료 인프라를 추가하지 않는다. #200 기준 통합 조상 비교는 188개 커밋, 86개 파일, 뒤처짐 0이었다. 최종 diff는 다시 확인한다.

### F08 후속 범위와 제한

- #197: 기존 LUKS gate로 보고서 DB까지 검사하고, 32MiB 메모리 스냅샷에서 원본 SQLite 연결 없이 사전 점검한다. 실제 저장소와 백업/복구는 미검증이다.
- #198: KRX/Massive 고정 조회 경로, 승인 전 조회 금지, 최대 세 종목, 시작/수신/종료 시각 검증. 참고 가격은 확정 종가가 아니며 실제 REVIEW/WAIT 승격 금지.
- #199: 명시적 초기화가 필요한 단일 소유자 전용 예약 원장 `reference-attempts.sqlite3`, DELETE/EXTRA, 트랜잭션 커밋 뒤 전송, 승인 재검증, 실패/불명 재호출 금지. 실제 전원 장애, 복원 후 원장 연속성 및 단일 원장 신원 미검증. 새 원장을 자동 생성하지 않는다. 운영 복구 시 기존 원장을 삭제/되감기하지 않는다.
- #200: 기존 저녁 SOP artifact에 현재 KST 날짜의 보고서 무결성 상태만 전달하는 선택적 loader. 운영 main에는 loader를 연결하지 않았다. 종목/가격/개인 데이터 전달 금지, 기존 SOP 상태/인수 권한 유지. 실제 자동 일일 수집 및 QT-DAILY-ENTRY는 여전히 비활성.

### 출시 순서

1. 최종 통합 diff와 실제 이미지 import/빌드/회귀 및 자동 검수 결과 확인. 과거 P1/P2에 대한 독립 검수와 R1/E2 운영 증거를 별도 확인한다.
2. 실제 운영자 사전 점검, 기존 서비스 및 플래그/원장/물리 객체/복원 핀/mTLS를 비공개 대조한다. 신규 F08 저장소나 플래그를 제한 배포에 포함하지 않는다.
3. 위 제한 배포 순서에 따라 별도 승인된 범위만 적용한다. HQ/감사 복구와 실제 배포 및 사용자 인수는 별도 기록한다.
4. F08 실사용은 개인 저장소 신원과 운영자 권한, 데이터 이용권, 실제 종가·기업행사 및 10거래일 대조, 승인된 자동 실행 통합을 검증한 후 별도 활성화한다. #182 실제 기관 인수는 별도다. 자동 주문은 허용하지 않는다.

현재 상태: PREPARED_NOT_AUTHORIZED / HOLD. 이 문서는 활성화나 병합 명령이 아니다.
