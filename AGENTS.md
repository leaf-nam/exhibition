# 행사 조사 에이전트 지침
- `2027_exhibition_research_plan.md`의 조사 범위를 따른다. 마지막 실행 규격이 기존 시트/컬럼 제안보다 우선한다.
- 공식 출처를 조사하고 `data/events.json`에 JSON 배열로 작성한다. 기존 엑셀을 직접 수정하지 않는다.
- `.venv/bin/python scripts/update_events.py data/events.json --dry-run`으로 검증 후 동일 명령에서 `--dry-run`을 빼고 실행한다.
- 출처 없는 확정 일정 금지. 모르는 값은 null. 날짜 변경 및 이름 변경은 중복 가능성을 확인하고 사용자에게 보고한다.
- 완료 후 신규/갱신/동일 건수와 미확인 사항을 보고한다.
