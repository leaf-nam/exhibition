#!/usr/bin/env python3
"""Import a JSON array into the existing single-sheet event workbook."""
import argparse, json, re, shutil, tempfile
from pathlib import Path
from datetime import date, datetime
from copy import copy
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.cell_range import CellRange

ROOT = Path(__file__).resolve().parents[1]
KEYS = 'name region country type field start_date end_date venue time status source notes'.split()
HEADERS = dict(zip(KEYS,'행사명 지역 국가 유형 분야 시작일(날짜) 종료일(날짜) 장소 시간 상태 출처 추가정보'.split()))
DOMESTIC = ['서울','경기','인천','충청','부울경','전라','강원','제주','국내 미정']
REGIONS = DOMESTIC + ['미국','호주','프랑스','독일','이스라엘','동남아','기타 해외']
STATUS = ['일정 공개','조사 대상','잠정','취소','연기']
def norm(v): return re.sub(r'\s+', '', str(v or '')).casefold()
def day(v): return v.date() if isinstance(v, datetime) else v

def parse(item):
    if not isinstance(item, dict) or set(item)-set(KEYS): raise ValueError('잘못된 필드: '+str(item))
    row = [item.get(k) for k in KEYS]
    for i,v in enumerate(row):
        if v is not None and not isinstance(v,str): raise ValueError(f'{KEYS[i]}: 문자열 또는 null 필요')
        row[i] = v.strip() or None if v is not None else None
    if not row[0] or not row[2] or row[1] not in REGIONS or row[9] not in STATUS: raise ValueError('행사명, 국가, 지역, 상태 확인 필요')
    if (row[2]=='대한민국') != (row[1] in DOMESTIC): raise ValueError('국가와 지역 불일치')
    for i in (5,6):
        if row[i]: row[i]=date.fromisoformat(row[i])
    if row[6] and (not row[5] or row[6]<row[5]): raise ValueError('날짜 순서 오류')
    if row[5] and not (row[5]<=date(2027,12,31) and (row[6] or row[5])>=date(2027,1,1)): raise ValueError('2027년 범위 밖')
    if row[10] and not re.match(r'^https?://\S+$',row[10]): raise ValueError('출처 URL 오류')
    if row[9]=='일정 공개' and not (row[5] and row[10]): raise ValueError('공개 일정에는 시작일과 출처 필수')
    return row

def main():
    p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('--workbook',type=Path,default=ROOT/'2027_events.xlsx');p.add_argument('--dry-run',action='store_true')
    p.add_argument('--reschedule', action='store_true', help='갱신이 확인된 일정은 동일 행사명·국가의 유일한 기존 행을 갱신')
    a=p.parse_args()
    items=json.loads(a.input.read_text(encoding='utf-8')); assert isinstance(items,list), 'JSON 배열 필요'
    incoming=[parse(i) for i in items]
    w=load_workbook(a.workbook); assert len(w.worksheets)==1
    s=w.active; t=s.tables['Events2027']; end=CellRange(t.ref).max_row
    header=[s.cell(9,c).value for c in range(1,s.max_column+1)]
    missing=[h for h in HEADERS.values() if h not in header]
    if missing: raise ValueError('헤더 누락: '+', '.join(missing))
    col={k:header.index(h)+1 for k,h in HEADERS.items()}
    rows=[];styles=[];heights=[]
    for r in range(10,max(end,s.max_row)+1):
        if s.cell(r,col['name']).value:
            rows.append([s.cell(r,col[k]).value for k in KEYS])
            styles.append([copy(s.cell(r,col[k])._style) for k in KEYS])
            heights.append(s.row_dimensions[r].height)
    added=updated=unchanged=0
    for row in incoming:
        matches=[i for i,x in enumerate(rows) if (norm(x[0]),norm(x[2]))==(norm(row[0]),norm(row[2]))]
        exact=[i for i in matches if day(rows[i][5])==row[5]]
        pending=[i for i in matches if not rows[i][5]]
        candidates=exact or (pending if row[5] else matches)
        if a.reschedule and row[5] and matches and not candidates:
            candidates = matches
        if len(candidates)>1: raise ValueError(f'중복 후보 모호: {row[0]}')
        if candidates:
            i=candidates[0]; old=rows[i]; new=[v if v is not None else old[j] for j,v in enumerate(row)]
            if old[9]=='일정 공개' and row[9]=='조사 대상': new[9]=old[9]
            if [day(v) for v in old]==[day(v) for v in new]: unchanged+=1
            else: rows[i]=new; updated+=1
        else:
            rows.append(row);styles.append([copy(s.cell(10,col[k])._style) for k in KEYS])
            heights.append(s.row_dimensions[10].height);added+=1
    order=sorted(range(len(rows)),key=lambda i:(day(rows[i][5]) or date.max,norm(rows[i][0])))
    rows=[rows[i] for i in order];styles=[styles[i] for i in order];heights=[heights[i] for i in order]
    print(f'신규 {added}, 갱신 {updated}, 동일 {unchanged}, 총 {len(rows)}')
    if a.dry_run: return
    last=9+len(rows)
    for r,row in enumerate(rows,10):
        st=styles[r-10]
        for j,(k,v) in enumerate(zip(KEYS,row)):
            c=col[k]; cell=s.cell(r,c); cell._style=copy(st[j]); cell.value=v
            if isinstance(v,str): cell.data_type='s'
            if k=='source': cell.hyperlink=v if v and v.startswith(('https://','http://')) else None
        s.row_dimensions[r].height=heights[r-10]
    for r in range(last+1,end+1):
        for k in KEYS: s.cell(r,col[k]).value=None;s.cell(r,col[k]).hyperlink=None
    t.ref=f'A9:L{last}'
    if t.autoFilter: t.autoFilter.ref=t.ref
    for dv in s.data_validations.dataValidation:
        dv.sqref=' '.join(f'{get_column_letter(x.min_col)}{x.min_row}:{get_column_letter(x.max_col)}{max(1000,last)}' for x in dv.sqref.ranges)
    for r in (3,5,7):
        for cell in s[r]:
            if cell.data_type=='f': cell.value=re.sub(r'(\$?[A-Z]{1,3}\$?)10000',lambda m: m.group(1)+str(max(10000,last)),cell.value)
    backup=a.workbook.parent/'backups';backup.mkdir(exist_ok=True)
    shutil.copy2(a.workbook,backup/f'{a.workbook.stem}_{datetime.now():%Y%m%d_%H%M%S_%f}.xlsx')
    with tempfile.NamedTemporaryFile(dir=a.workbook.parent,suffix='.xlsx',delete=False) as f: tmp=Path(f.name)
    try: w.save(tmp);tmp.replace(a.workbook)
    finally: tmp.unlink(missing_ok=True)
if __name__=='__main__': main()
