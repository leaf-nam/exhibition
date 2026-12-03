# 2027 행사 조사 프로젝트 (WSL)

## 설치
```bash
sudo apt update && sudo apt install -y python3 python3-venv unzip
bash setup.sh
```
## 사용
Codex를 이 디렉터리에서 실행하고 `AGENTS.md에 따라 2027년 행사 일정을 조사하고 엑셀에 반영해줘`라고 요청한다. 웹 검색 가능한 에이전트가 필요하다. Python은 웹 검색을 하지 않는다.

수동 등록도 가능하다. `data/events.json`에 조사 결과 배열을 작성하고 아래를 실행한다.
```bash
.venv/bin/python scripts/update_events.py data/events.json --dry-run
.venv/bin/python scripts/update_events.py data/events.json
```
기존 파일은 backups/에 보관된다. 엑셀은 실행 전에 닫는다. 날짜 변경/행사명 변경 및 기관명 후보 정리는 수동 확인이 필요하다. 기존 48개 조사 후보는 그대로 포함되며 새로 검증하지 않았다.
