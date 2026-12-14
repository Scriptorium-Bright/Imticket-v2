# k6 실행기

[공통 SLO](../docs/SLO.md) 기준으로 완료한 부하 실험을 다시 평가하려면 `python3 k6/scripts/check-slo.py --profile normal <run-directory>`를 실행합니다. 입력은 각 회차의 원시 k6 포인트입니다.

[재현 안내](../docs/재현_안내.md)에서 실행 명령을 확인할 수 있습니다. 부하 조건과 지표는 [실험 설계](../docs/실험_설계.md), 실행 뒤 수치와 해석은 [실험 결과](../docs/실험_결과.md)에 있습니다.

P6 피크 부하 실행은 계정·fixture 준비 전에 워크로드 설정과 OCI 런타임을 대조합니다. 실행 방법과 Run37/X=100/direct 경로별 manifest는 [P6 실행 안내](../docs/imticket_notification_Phases_P0-P6_v2/docs/notification/scripts/p6/README.md#후속-email-및-피크-재검증)를 확인하세요.
