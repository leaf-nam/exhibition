# 2027 행사 조사 프로젝트 (WSL)

2027년 행사 일정을 조사해 엑셀(`2027_events.xlsx`)에 반영하고, 같은 데이터로 정적 웹페이지(`index.html`)를 만들어 GitHub Pages로 배포한다.

## 구성

```
.
├── 2027_events.xlsx          # 단일 시트 행사 목록 (테이블: Events2027)
├── 2027_exhibition_research_plan.md
├── AGENTS.md                 # 조사 에이전트 지침
├── data/                     # 조사 결과 JSON 배열 (*.json)
├── scripts/
│   ├── update_events.py      # JSON → 엑셀 반영
│   └── build_site.py         # data/*.json 및 data/<연도>/*.json → index.html 생성
├── backups/                  # 엑셀 자동 백업 (Git 제외)
├── index.html                # 배포용 페이지 (build_site.py 결과)
├── requirements.txt
└── setup.sh
```

## 설치

```bash
sudo apt update && sudo apt install -y python3 python3-venv unzip
bash setup.sh
```

`build_site.py`는 표준 라이브러리만 사용하므로 별도 패키지가 필요 없다. 엑셀 반영(`update_events.py`)에만 `openpyxl`이 필요하다.

## 사용

### 1. 조사하기

Codex를 이 디렉터리에서 실행하고 아래처럼 요청한다. 웹 검색이 가능한 에이전트가 필요하며, Python은 웹 검색을 하지 않는다.

```
AGENTS.md에 따라 2027년 행사 일정을 조사하고 엑셀에 반영해줘
```

### 2. 엑셀에 수동 등록하기

`data/events.json`에 조사 결과 배열을 작성하고 아래를 실행한다. 먼저 `--dry-run`으로 검증한 뒤 실제로 반영한다.

```bash
.venv/bin/python scripts/update_events.py data/events.json --dry-run
.venv/bin/python scripts/update_events.py data/events.json
```

- 기존 파일은 `backups/`에 보관된다.
- 엑셀은 실행 전에 닫는다.
- 날짜 변경, 행사명 변경, 기관명 후보 정리는 수동 확인이 필요하다.
- 기존 48개 조사 후보는 그대로 포함되며 새로 검증하지 않았다.

### 3. 웹페이지(index.html) 만들기

`data/*.json`과 `data/<연도>/*.json`을 병합해 `index.html` 하나로 만든다. 데이터가 HTML 안에 내장되므로 외부 CDN이나 서버가 필요 없다.

```bash
python3 scripts/build_site.py                          # 기본 데이터 전체 → ./index.html
python3 scripts/build_site.py data/events.json data/event2_validated.json   # 파일 직접 지정
python3 scripts/build_site.py -o docs/index.html       # 출력 경로 지정
```

- 파일 인자를 생략하면 프로젝트 루트의 기본 데이터를 파일명 순으로 읽는다. `--events`는 기본 데이터 중 `data/events.json`을 대체한다.
- 같은 행사(행사명+국가 기준)가 여러 파일에 있으면 병합하며, 나중에 읽은 파일의 값이 우선한다. `일정 공개` 상태는 `잠정`이나 `조사 대상`으로 내려가지 않는다.
- 중복 후보가 모호하면 병합하지 않고 경고를 출력한 뒤 별도 행으로 추가한다.
- 화살표로 행사가 있는 연도를 이동한다. 모바일에서는 행사명과 날짜를 누르면 세부정보가 펼쳐진다.
- 페이지에서는 검색, 국내/해외·지역·월·유형·분야·상태 필터, 열 헤더 클릭 정렬을 쓸 수 있다. 날짜 미정 행은 맨 아래에 표시된다.

### 4. GitHub Pages 배포

```bash
python3 scripts/build_site.py
git add index.html data/
git commit -m "행사 일정 갱신"
git push
```

처음 한 번은 GitHub 저장소의 Settings → Pages에서 배포 브랜치와 폴더(root 또는 `/docs`)를 지정한다. `-o docs/index.html`로 만들었다면 `/docs`를 선택한다.

## 주의

- 일정은 변경될 수 있으므로 공개 전에 공식 출처로 다시 확인한다. `notes`에 "재확인 필요"가 적힌 항목은 그 내용이 페이지의 추가정보 열에 그대로 노출되니 정리 후 배포한다.
- 출처 없는 확정 일정은 등록하지 않으며, 모르는 값은 `null`로 둔다. (`AGENTS.md` 참고)

## kordfield.com 운영

`/opt/exhibition`에서 실행하는 `exhibition-crawl.timer`가 매일 오전 6시(한국시간)에 공식 행사 페이지를 확인한다. 기존 2027년 행사와 이름이 일치하는 구조화 데이터 및 스크립트에 정의된 날짜 표기를 사용한다. 읽을 수 없거나 일정이 상충하는 출처는 기존 정보를 보존한다.

변경이 확인되면 엑셀 검증과 반영, 웹페이지 생성을 모두 마친 뒤 `state/current` 링크를 교체한다. Nginx는 이 위치의 `index.html`을 `/exhibition/`에서 제공한다. 서빙 설정과 타이머 유닛은 `deploy/`에 있다.

- 다음 실행 시간 확인은 `systemctl list-timers exhibition-crawl.timer`를 사용한다.
- 실행 이력 확인은 `journalctl -u exhibition-crawl.service`를 사용한다.
- 즉시 갱신은 `sudo systemctl start exhibition-crawl.service`로 실행한다.
