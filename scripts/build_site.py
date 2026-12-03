#!/usr/bin/env python3
"""여러 행사 JSON 파일을 병합해 단일 정적 index.html(GitHub Pages용)로 생성한다.

사용 예:
    python scripts/build_site.py                      # data/*.json 전체 사용
    python scripts/build_site.py data/events.json data/event2_validated.json
    python scripts/build_site.py a.json b.json -o docs/index.html

- 인자를 생략하면 현재 디렉터리의 data/ 아래 모든 *.json을 파일명 순으로 읽는다.
- 입력 JSON은 update_events.py와 동일한 스키마(배열)를 따른다.
- 같은 행사(행사명+국가 정규화 기준)는 병합한다. 뒤에 준 파일의 non-null 값이 우선하며,
  '일정 공개' 상태는 '조사 대상'/'잠정'으로 내려가지 않는다.
- 외부 CDN 없이 데이터가 HTML 안에 내장되므로 파일 하나만 배포하면 된다.
"""
import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KEYS = "name region country type field start_date end_date venue time status source notes".split()
STATUS_RANK = {"일정 공개": 3, "잠정": 2, "조사 대상": 1, "연기": 2, "취소": 4}


def norm(v):
    return re.sub(r"\s+", "", str(v or "")).casefold()


def load(path: Path):
    items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise SystemExit(f"{path}: JSON 배열이 필요합니다.")
    out = []
    for i, it in enumerate(items):
        if not isinstance(it, dict) or not it.get("name"):
            raise SystemExit(f"{path}[{i}]: 행사명이 없는 항목입니다.")
        extra = set(it) - set(KEYS)
        if extra:
            print(f"경고: {path}[{i}] 알 수 없는 필드 무시: {sorted(extra)}", file=sys.stderr)
        row = {k: (it.get(k).strip() or None if isinstance(it.get(k), str) else it.get(k)) for k in KEYS}
        for k in ("start_date", "end_date"):
            if row[k]:
                date.fromisoformat(row[k])  # 형식 검증
        out.append(row)
    return out


def merge(sources):
    """sources: [(label, rows)] -> (merged rows, stats)"""
    merged = []
    stats = {"added": 0, "merged": 0}
    for label, rows in sources:
        for row in rows:
            key = (norm(row["name"]), norm(row["country"]))
            matches = [i for i, x in enumerate(merged) if (norm(x["name"]), norm(x["country"])) == key]
            exact = [i for i in matches if merged[i]["start_date"] == row["start_date"]]
            pending = [i for i in matches if not merged[i]["start_date"]]
            cands = exact or (pending if row["start_date"] else matches)
            if len(cands) > 1:
                print(f"경고: 중복 후보 모호, 병합하지 않고 추가: {row['name']}", file=sys.stderr)
                cands = []
            if cands:
                old = merged[cands[0]]
                new = {k: (row[k] if row[k] is not None else old[k]) for k in KEYS}
                if STATUS_RANK.get(old["status"], 0) > STATUS_RANK.get(row["status"], 0) and old["status"] == "일정 공개":
                    new["status"] = old["status"]
                merged[cands[0]] = new
                stats["merged"] += 1
            else:
                merged.append(dict(row))
                stats["added"] += 1
    merged.sort(key=lambda r: (r["start_date"] or "9999-12-31", norm(r["name"])))
    return merged, stats


def safe_json(obj):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    # <script> 안에서 안전하도록 이스케이프
    return s.replace("</", "<\\/").replace("<!--", "<\\!--").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


TEMPLATE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>2027 행사 일정</title>
<style>
:root{--bg:#fafaf8;--surface:#fff;--text:#1d1d1b;--muted:#6b6b66;--line:#e3e2dc;--accent:#1f5f8b;--accent-bg:#e8f1f8;
--ok:#1e6b3a;--ok-bg:#e4f3e9;--warn:#8a5a00;--warn-bg:#fcf1d9;--info:#3d4a8a;--info-bg:#e9ecfa;--bad:#8a2a2a;--bad-bg:#f8e3e3;color-scheme:light}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#16171a;--surface:#1e2024;--text:#ecebe6;--muted:#9a9a93;--line:#34363b;--accent:#7bb6e0;--accent-bg:#22384a;
--ok:#7fd1a0;--ok-bg:#1d3326;--warn:#e6bd6a;--warn-bg:#3a2f16;--info:#a3b0f0;--info-bg:#262b47;--bad:#f0a0a0;--bad-bg:#3d2323;color-scheme:dark}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Noto Sans KR","Malgun Gothic",sans-serif}
header,main{max-width:none;margin:0 auto;padding:0 24px}
header{padding-top:28px}
h1{font-size:22px;margin:0 0 4px}
.sub{color:var(--muted);font-size:13px;margin:0 0 16px}
.controls{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px}
.controls input,.controls select{font:inherit;padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--text);min-width:0}
.controls input{flex:1 1 220px}
.controls button{font:inherit;padding:7px 12px;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--text);cursor:pointer}
.controls button:hover{border-color:var(--accent)}
.count{color:var(--muted);font-size:13px;margin:4px 0 8px}
.wrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--surface)}
table{border-collapse:collapse;width:100%;min-width:max-content}
th,td{padding:9px 14px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line);white-space:nowrap;word-break:keep-all}
th{position:sticky;top:0;background:var(--surface);font-size:12px;color:var(--muted);font-weight:600;white-space:nowrap;cursor:pointer;user-select:none}
th[aria-sort="ascending"]::after{content:" ▲";font-size:10px}
th[aria-sort="descending"]::after{content:" ▼";font-size:10px}
tr:last-child td{border-bottom:0}
tbody tr:hover{background:var(--accent-bg)}
td.name{font-weight:600}
td.date{white-space:nowrap;font-variant-numeric:tabular-nums}
td.notes{color:var(--muted);font-size:13px;white-space:normal;min-width:360px;max-width:560px}
.tbd{color:var(--muted)}
.badge{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;white-space:nowrap}
.s-일정공개{background:var(--ok-bg);color:var(--ok)}
.s-잠정{background:var(--warn-bg);color:var(--warn)}
.s-조사대상{background:var(--info-bg);color:var(--info)}
.s-취소,.s-연기{background:var(--bad-bg);color:var(--bad)}
a{color:var(--accent)}
.empty{padding:32px;text-align:center;color:var(--muted)}
footer{margin:16px auto 40px;padding:0 24px;color:var(--muted);font-size:12px}
</style>
</head>
<body>
<header>
  <h1>2027 행사 일정</h1>
  <p class="sub">전시회·컨퍼런스·학술대회 조사 결과 · 마지막 빌드: __BUILT__</p>
  <div class="controls">
    <input id="q" type="search" placeholder="행사명, 장소, 분야, 추가정보 검색" aria-label="검색">
    <select id="fScope" aria-label="국내/해외"><option value="">국내+해외</option><option value="kr">국내</option><option value="abroad">해외</option></select>
    <select id="fRegion" aria-label="지역"></select>
    <select id="fMonth" aria-label="월"></select>
    <select id="fType" aria-label="유형"></select>
    <select id="fField" aria-label="분야"></select>
    <select id="fStatus" aria-label="상태"></select>
    <button id="reset" type="button">초기화</button>
  </div>
  <div class="count" id="count"></div>
</header>
<main>
  <div class="wrap">
    <table>
      <thead><tr id="head"></tr></thead>
      <tbody id="body"></tbody>
    </table>
    <div class="empty" id="empty" hidden>조건에 맞는 행사가 없습니다.</div>
  </div>
</main>
<footer>일정은 변경될 수 있으니 방문 전 공식 출처에서 다시 확인하세요. 날짜 미정 항목은 맨 아래에 표시됩니다.</footer>
<script>
const DATA = __DATA__;
const DOMESTIC = new Set(["서울","경기","인천","충청","부울경","전라","강원","제주","국내 미정"]);
const REGION_ORDER = ["서울","경기","인천","충청","부울경","전라","강원","제주","국내 미정","미국","호주","프랑스","독일","이스라엘","동남아","기타 해외"];
const STATUS_ORDER = ["일정 공개","잠정","조사 대상","연기","취소"];
const COLS = [
  {k:"name",label:"행사명"},{k:"start_date",label:"일정"},{k:"region",label:"지역"},{k:"country",label:"국가"},
  {k:"type",label:"유형"},{k:"field",label:"분야"},{k:"venue",label:"장소"},{k:"time",label:"시간"},
  {k:"status",label:"상태"},{k:"source",label:"출처"},{k:"notes",label:"추가정보"}
];
const $ = id => document.getElementById(id);
const state = {sort:"start_date", dir:1};

function el(tag, props, ...kids){
  const n = document.createElement(tag);
  if (props) for (const [k,v] of Object.entries(props)) { if (k==="class") n.className=v; else n.setAttribute(k,v); }
  for (const c of kids) n.append(c);
  return n;
}
function fillSelect(sel, placeholder, values){
  sel.replaceChildren(el("option",{value:""},placeholder), ...values.map(v=>el("option",{value:v},v)));
}
function uniq(key, order){
  const s = [...new Set(DATA.map(r=>r[key]).filter(Boolean))];
  if (order) s.sort((a,b)=>(order.indexOf(a)+1||99)-(order.indexOf(b)+1||99));
  else s.sort((a,b)=>a.localeCompare(b,"ko"));
  return s;
}
function fmtDate(r){
  if (!r.start_date) return null;
  const [y,m,d] = r.start_date.split("-");
  if (!r.end_date || r.end_date === r.start_date) return `${y}-${m}-${d}`;
  const [y2,m2,d2] = r.end_date.split("-");
  return y===y2 && m===m2 ? `${y}-${m}-${d} ~ ${d2}` : y===y2 ? `${y}-${m}-${d} ~ ${m2}-${d2}` : `${r.start_date} ~ ${r.end_date}`;
}
function monthsOf(r){
  if (!r.start_date) return [];
  const s = new Date(r.start_date), e = new Date(r.end_date || r.start_date), out = [];
  for (let d = new Date(s.getFullYear(), s.getMonth(), 1); d <= e; d.setMonth(d.getMonth()+1)) out.push(d.getMonth()+1);
  return out;
}
function haystack(r){ return [r.name,r.region,r.country,r.type,r.field,r.venue,r.notes].filter(Boolean).join(" ").toLowerCase(); }

function filtered(){
  const q = $("q").value.trim().toLowerCase(), scope = $("fScope").value, region = $("fRegion").value,
        month = $("fMonth").value, type = $("fType").value, field = $("fField").value, status = $("fStatus").value;
  return DATA.filter(r =>
    (!q || haystack(r).includes(q)) &&
    (!scope || (scope==="kr") === DOMESTIC.has(r.region)) &&
    (!region || r.region===region) &&
    (!month || (month==="tbd" ? !r.start_date : monthsOf(r).includes(+month))) &&
    (!type || r.type===type) && (!field || r.field===field) && (!status || r.status===status));
}
function cmp(a,b){
  const k = state.sort;
  let x = a[k], y = b[k];
  if (x==null && y==null) return a.name.localeCompare(b.name,"ko");
  if (x==null) return 1;           // 빈 값은 항상 아래
  if (y==null) return -1;
  const c = String(x).localeCompare(String(y),"ko") * state.dir;
  return c || a.name.localeCompare(b.name,"ko");
}
function cell(r,k){
  if (k==="start_date"){ const t=fmtDate(r); return el("td",{class:"date"}, t ?? el("span",{class:"tbd"},"미정")); }
  if (k==="status") return el("td",null, el("span",{class:"badge s-"+r.status.replace(/\s/g,"")}, r.status));
  if (k==="source"){
    const ok = r.source && /^https?:\/\//i.test(r.source);
    return el("td",null, ok ? el("a",{href:r.source,target:"_blank",rel:"noopener noreferrer"},"링크") : el("span",{class:"tbd"},"—"));
  }
  const v = r[k];
  const td = el("td", k==="name"?{class:"name"}: k==="notes"?{class:"notes"}:null);
  if (v==null || v==="미확인") td.append(el("span",{class:"tbd"},"—")); else td.append(v);
  return td;
}
function render(){
  const rows = filtered().sort(cmp);
  $("body").replaceChildren(...rows.map(r => el("tr",null,...COLS.map(c=>cell(r,c.k)))));
  $("empty").hidden = rows.length>0;
  const dated = rows.filter(r=>r.start_date).length;
  $("count").textContent = `${rows.length}건 표시 (전체 ${DATA.length}건 · 일정 확정 ${dated}건 · 미정 ${rows.length-dated}건)`;
  [...$("head").children].forEach((th,i)=> th.setAttribute("aria-sort", COLS[i].k===state.sort ? (state.dir>0?"ascending":"descending") : "none"));
}
function init(){
  $("head").replaceChildren(...COLS.map(c=>{
    const th = el("th",{scope:"col",tabindex:"0"},c.label);
    const go = ()=>{ state.dir = state.sort===c.k ? -state.dir : 1; state.sort=c.k; render(); };
    th.addEventListener("click",go);
    th.addEventListener("keydown",e=>{ if(e.key==="Enter"||e.key===" "){ e.preventDefault(); go(); }});
    return th;
  }));
  fillSelect($("fRegion"),"전체 지역",uniq("region",REGION_ORDER));
  fillSelect($("fType"),"전체 유형",uniq("type"));
  fillSelect($("fField"),"전체 분야",uniq("field"));
  fillSelect($("fStatus"),"전체 상태",uniq("status",STATUS_ORDER));
  const mo = $("fMonth");
  mo.replaceChildren(el("option",{value:""},"전체 월"), ...Array.from({length:12},(_,i)=>el("option",{value:String(i+1)},(i+1)+"월")), el("option",{value:"tbd"},"일정 미정"));
  ["q","fScope","fRegion","fMonth","fType","fField","fStatus"].forEach(id=>$(id).addEventListener("input",render));
  $("reset").addEventListener("click",()=>{ ["q","fScope","fRegion","fMonth","fType","fField","fStatus"].forEach(id=>$(id).value=""); render(); });
  render();
}
init();
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="*", type=Path,
                    help="입력 JSON 파일들 (기본: data/ 아래 모든 *.json, 파일명 순)")
    ap.add_argument("-o", "--output", type=Path, default=Path("index.html"), help="출력 경로 (기본: ./index.html)")
    args = ap.parse_args()

    inputs = args.inputs or sorted(Path("data").glob("*.json"))
    if not inputs:
        raise SystemExit("입력 파일이 없습니다. data/ 아래에 *.json을 두거나 경로를 인자로 주세요.")
    sources = []
    for p in inputs:
        if not p.exists():
            raise SystemExit(f"파일 없음: {p}")
        sources.append((p.name, load(p)))
        print(f"읽음: {p} ({len(sources[-1][1])}건)")

    rows, stats = merge(sources)
    html = TEMPLATE.replace("__DATA__", safe_json(rows)).replace("__BUILT__", datetime.now().strftime("%Y-%m-%d %H:%M"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html, encoding="utf-8")
    print(f"병합: 신규 {stats['added']}, 중복 병합 {stats['merged']}, 총 {len(rows)}건 → {args.output}")


if __name__ == "__main__":
    main()
