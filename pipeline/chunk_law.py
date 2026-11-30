"""V3 todo 47-②: 법령 본문을 검색용 조각으로 나누기 (decisions [27])

입력  data/raw/law/<날짜>/law_<법령ID>_<MST>.json   collectors/law_rules.py 결과 (API 응답 원본)
출력  data/processed/law_chunks.csv                  조각 한 줄 = 조각ID·종류·법령명·표기·제목·위치·부분·관련조문·본문·글자수·시행일자·원문링크·칸어긋남

규칙
1. 조문: 조문 하나 = 조각 하나 (길어도 자르지 않음, 인용 단위가 조문이라서)
   본문 = 조문내용 + 항내용 + 호내용 + 목내용을 순서대로 줄바꿈으로 이음 (①·1.·가. 번호는 원문에 이미 붙어 있음)
   삭제 조문(`제71조 삭제 <2024.6.28>`)과 번호만 남은 빈 조문(`제336조`, 내용은 제333조로 이동)은 뺌
2. 위치: 조문 사이에 끼어 있는 편·장·절·관·속 제목(조문여부=전문)으로 "제2편 … > 제1장 … > 제3절 …"
   상위 단계가 바뀌면 하위 단계는 지움. 삭제된 절(`제7절 삭제`)은 위치에 넣지 않음
3. 별표: 삭제된 별표·별지 서식(표지 양식)은 뺌
   BYEOL_WHOLE 자 이하면 통째로 하나, 넘으면 표의 행·"1." 큰 항목 단위로 BYEOL_TARGET 자 안팎씩 묶음
   항목 하나가 BYEOL_MAX 자를 넘으면 줄 단위로 나누고 항목 첫 줄을 "(이어서)"로 다시 붙임
   조각마다 앞에 "[별표 3] 제목"을, 표 행 앞에는 그 표의 머리 줄을 붙임. 원문링크 열 = 법제처 별표 PDF
4. 선 그림 표(┃│─): 가로선(─━) 사이 줄들을 한 행으로 보고, 세로선(│┃)으로 칸을 나눠 칸마다 꺾인 글을 띄어쓰기로 이음
   → "1. 프레스등을 사용하여 작업을 할 때(…) | 가. 클러치 및 브레이크의 기능 나. …" (조문 속 표도 같은 방식)
   가로선 없이 마지막 칸이 줄마다 짧은 값(VALUE_MAX 자 이하)이면 줄마다 행 (별표 9·13, 제321조),
   앞쪽 빈 칸은 위 행 값을 물려받음 ("가스 상태 | 외부식 측방흡인형 | 0.5")
   번호(1.·가.) 행인데 값이 번호 없는 줄에 찍혀 있으면 칸이 어긋났을 수 있어 칸어긋남=Y + 본문에 원문 PDF 확인 문구
   (API 글자 표는 합친 칸의 값을 칸 가운데 높이에 찍어서 값이 아래 행으로 밀려 보임: 별표 9 질산·과망간산·중크롬산)
   가로선 줄에 글자가 섞여 있어도(여러 행에 걸친 합친 칸, 별표 14 "예방 접종 한 경우") 같은 표시 (원문 대조에서 추가)
5. 잡음 지우기: `<개정 …>`·`<신설 …>`·`<2023.11.14>` 날짜 표시, `<img …>` 그림 태그,
   살아 있는 조문 안의 삭제된 항·호(`3. 삭제<2023.11.14>`) 줄. 대괄호 `[…]`는 본문 내용이라 남김
- 검색할 때 넣는 글은 "법령명 > 위치\n본문" (본문 첫 줄이 "제42조(추락의 방지)"·"[별표 3] 작업시작 전 점검사항…")

사용법
  python pipeline/chunk_law.py                     # 가장 최근 날짜 폴더의 법령 파일 전부
  python pipeline/chunk_law.py --show 제42조       # 전체 저장 후 이 조문·별표의 조각을 화면에 출력 (원문 대조용)
  python pipeline/chunk_law.py --show 별표3
"""
import argparse
import html
import json
import re
import statistics
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/raw/law"
OUT = ROOT / "data/processed/law_chunks.csv"

BYEOL_WHOLE = 1500   # 이하면 별표 통째로 하나
BYEOL_TARGET = 800   # 큰 별표를 나눌 때 조각 크기 목표
BYEOL_MAX = 1200     # 항목 하나가 이보다 크면 줄 단위로 나눔

SHORT = {"산업안전보건기준에 관한 규칙": "기준규칙"}  # 조각ID 앞머리
LEVELS = ["편", "장", "절", "관", "속"]

DELETED_ART_RE = re.compile(r"^\s*제\s*\d+\s*조(의\s*\d+)?\s*(\(.*?\))?\s*삭제")
MOVED_RE = re.compile(r"^\s*제\s*\d+\s*조(의\s*\d+)?\s*$")  # "제336조"만 있는 조문 ([종전 제336조는 제333조로 이동])
HEADING_RE = re.compile(r"^제\s*\d+\s*(?:의\s*\d+)?\s*(편|장|절|관|속)\s*(.*)$")
TAG_RE = re.compile(r"\s*<\s*(?:개정|신설|전문개정|본조신설|제목개정)?\s*[\d.,\s]*\d\.?\s*>")
IMG_RE = re.compile(r"<img[^>]*>|</img>", re.I)
DELETED_LINE_RE = re.compile(r"^(?:\d+\.|[①-⑳]|[가-하]\.)\s*삭제\s*$")
TABLE_CHARS = "┃│"
HLINE_RE = re.compile(r"[─━]{2,}")
SPAN_RE = re.compile(r"[가-힣A-Za-z0-9]")  # 가로선 줄에 이런 글자가 있으면 합친 칸
TOP_ITEM_RE = re.compile(r"^\s{0,3}\d{1,2}\.\s")
ITEM_START_RE = re.compile(r"^(?:\d{1,2}\.(?!\d)|[가-하]\.|\d{1,3}\)|\(\d{1,2}\))")  # 1. 가. 1) (1), 0.3은 아님
VALUE_MAX = 12       # 표 마지막 칸이 이 글자 수 이하인 줄뿐이면 "줄마다 행"인 표
WARN_LINE = "※ 원문 표의 칸 위치가 글자 표에서 어긋나 있어 값 대응이 틀릴 수 있음. 원문 PDF 확인"
LAW_SITE = "https://www.law.go.kr"
DOTS = str.maketrans({"·": "ㆍ", "・": "ㆍ", "‧": "ㆍ"})  # 가운뎃점 모양 통일 (제목 비교용)
RELATED_RE = re.compile(r"\(([^()]*관련)\)\s*$")


def as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def flat(x) -> list[str]:
    """목내용처럼 리스트 안에 리스트가 오는 경우까지 줄 목록으로 편다"""
    if isinstance(x, list):
        return [s for y in x for s in flat(y)]
    return str(x).split("\n") if x is not None else []


def clean(text: str) -> str:
    text = html.unescape(text)
    text = IMG_RE.sub("", text)
    return TAG_RE.sub("", text)


# ---------- 선 그림 표 ----------

def is_hline(line: str) -> bool:
    return bool(HLINE_RE.search(line))


def is_table_line(line: str) -> bool:
    return is_hline(line) or any(c in line for c in TABLE_CHARS)


def split_cells(line: str) -> list[str]:
    return [c.strip() for c in re.split(r"[│┃]", line.strip().strip(TABLE_CHARS))]


def join_cells(lines_cells: list[list[str]]) -> str:
    """여러 줄의 칸 목록 → 칸마다 꺾인 글을 띄어쓰기로 이은 한 행"""
    cols: list[list[str]] = []
    for cells in lines_cells:
        for i, c in enumerate(cells):
            while len(cols) <= i:
                cols.append([])
            if c:
                cols[i].append(c)
    return " | ".join(" ".join(c) for c in cols if c)


def is_value_block(lines_cells: list[list[str]]) -> bool:
    """마지막 칸이 줄마다 짧은 값(10킬로그램·접촉금지·0.4)이면 가로선 없이 줄마다 행인 표
    (별표 9·13, 제321조). 긴 글이 꺾인 표(별표 3·4)는 마지막 칸이 길어서 해당하지 않음"""
    last = [cells[-1] for cells in lines_cells if len(cells) > 1 and cells[-1]]
    return len(last) >= 2 and all(len(v) <= VALUE_MAX for v in last)


def value_misaligned(lines_cells: list[list[str]]) -> bool:
    """번호(1.·가.)로 행을 구분하는 표인데 값이 번호 없는 줄에 찍혀 있으면 칸이 어긋났을 수 있음.
    API 글자 표는 합친 칸의 값을 칸 가운데 높이 줄에 찍어서, 값이 아래 행으로 밀려 보임 (별표 9)"""
    if not any(ITEM_START_RE.match(cells[0]) for cells in lines_cells if cells):
        return False
    return any(len(cells) > 1 and cells[-1] and not ITEM_START_RE.match(cells[0]) for cells in lines_cells)


def value_rows(lines_cells: list[list[str]]) -> list[str]:
    """줄마다 행: 마지막 칸이 있는 줄이나 "1."·"가."로 시작하는 줄에서 새 행.
    마지막 칸이 빈 줄은 앞 행에 이어 붙이고, 새 행의 앞쪽 빈 칸은 위 행 값을 물려받음 (합친 칸)"""
    groups: list[list[list[str]]] = []
    prev: list[str] = []
    for cells in lines_cells:
        if not any(cells):
            continue
        first = next((c for c in cells if c), "")
        if not groups or (len(cells) > 1 and cells[-1]) or ITEM_START_RE.match(first):
            filled = list(cells)
            for i, c in enumerate(filled):
                if c:
                    break
                if i < len(prev):
                    filled[i] = prev[i]
            groups.append([filled])
            prev = filled
        else:
            groups[-1].append(cells)
    return [join_cells(g) for g in groups]


def table_rows(lines: list[str]) -> tuple[list[str], bool]:
    """표 줄 묶음 → (행 글 목록, 칸 어긋남 가능). 가로선 사이 줄들이 한 행, 세로선으로 칸을 나눠
    칸마다 꺾인 글을 이음. 첫 묶음(표 머리)이 아니고 짧은 값 표이면 줄마다 행"""
    rows, block, warn = [], [], [False]

    def flush():
        if not block:
            return
        cells = [split_cells(ln) for ln in block]
        if rows and is_value_block(cells):
            rows.extend(r for r in value_rows(cells) if r)
            warn[0] = warn[0] or value_misaligned(cells)
        else:
            r = join_cells(cells)
            if r:
                rows.append(r)
        block.clear()

    for ln in lines:
        if is_hline(ln):
            flush()
            if SPAN_RE.search(ln):  # 가로선 줄에 글자 = 여러 행에 걸친 합친 칸 (별표 14 "┃한  ├───┼")
                warn[0] = True
        else:
            block.append(ln)
    flush()
    return rows, warn[0]


def to_units(lines: list[str]) -> tuple[list[tuple[str, str, str | None]], bool]:
    """줄 목록 → ((종류, 글, 표 머리) 목록, 칸 어긋남 가능). 종류: row(표 행) / text(일반 줄)
    표 하나의 첫 행은 머리로 보고, 그 표의 나머지 행에 붙여 둔다"""
    units, i, warn = [], 0, False
    while i < len(lines):
        if is_table_line(lines[i]):
            j = i
            while j < len(lines) and is_table_line(lines[j]):
                j += 1
            rows, w = table_rows(lines[i:j])
            warn = warn or w
            if rows:
                head = rows[0]
                units.append(("row", head, None))
                units += [("row", r, head) for r in rows[1:]]
            i = j
        else:
            if lines[i].strip():
                units.append(("text", lines[i].rstrip(), None))
            i += 1
    return units, warn


# ---------- 조문 ----------

def article_lines(a: dict) -> list[str]:
    lines = flat(a.get("조문내용"))
    for h in as_list(a.get("항")):
        if not isinstance(h, dict):
            continue
        lines += flat(h.get("항내용"))
        for ho in as_list(h.get("호")):
            if not isinstance(ho, dict):
                continue
            lines += flat(ho.get("호내용"))
            for mok in as_list(ho.get("목")):
                if isinstance(mok, dict):
                    lines += flat(mok.get("목내용"))
    out = []
    for ln in clean("\n".join(lines)).split("\n"):
        if DELETED_LINE_RE.match(ln.strip()):
            continue
        out.append(ln)
    return out


def article_text(a: dict) -> str:
    """표가 없으면 줄 그대로, 표가 있으면 행 글로 바꿔 이음"""
    units, warn = to_units(article_lines(a))
    parts = [text.strip() for _, text, _ in units]
    if warn:
        parts.insert(1, WARN_LINE)
    return "\n".join(p for p in parts if p)


def label_of(a: dict) -> str:
    n = str(a.get("조문번호")).strip()
    b = str(a.get("조문가지번호") or "").strip()
    return f"제{n}조" + (f"의{int(b)}" if b not in ("", "0") else "")


def update_path(path: dict, heading: str) -> None:
    text = clean(heading).strip()
    m = HEADING_RE.match(text)
    if not m:
        return
    level, title = m.group(1), m.group(2).strip()
    for lv in LEVELS[LEVELS.index(level):]:
        path.pop(lv, None)
    if title != "삭제":
        path[level] = text


def article_chunks(law_name: str, short: str, units: list[dict]) -> list[dict]:
    rows, path = [], {}
    for u in units:
        if u.get("조문여부") == "전문":
            update_path(path, str(u.get("조문내용", "")))
            continue
        if u.get("조문여부") != "조문" or DELETED_ART_RE.match(str(u.get("조문내용", ""))):
            continue
        label = label_of(u)
        body = article_text(u)
        if MOVED_RE.match(body):  # 번호만 남은 빈 조문 (내용은 다른 번호로 이동)
            continue
        rows.append({
            "조각ID": f"{short}-{label}",
            "종류": "조문",
            "법령명": law_name,
            "표기": label,
            "제목": str(u.get("조문제목") or "").strip(),
            "위치": " > ".join(path[lv] for lv in LEVELS if lv in path),
            "부분": "",
            "관련조문": "",
            "본문": body,
            "글자수": len(body),
            "시행일자": str(u.get("조문시행일자") or ""),
            "원문링크": "",
            "칸어긋남": "Y" if WARN_LINE in body else "",
        })
    return rows


# ---------- 별표 ----------

def byeol_label(t: dict) -> str:
    n = int(str(t.get("별표번호")))
    b = int(str(t.get("별표가지번호") or "0") or 0)
    return f"별표{n}" + (f"의{b}" if b else "")


def byeol_body_lines(t: dict, title: str) -> list[str]:
    """맨 위 "■ … [별표 3] <개정 …>" 줄과 제목 줄(제목이 두 줄로 꺾인 경우 포함)을 뺀 나머지"""
    lines = clean("\n".join(flat(t.get("별표내용")))).split("\n")
    if lines and "[별표" in lines[0]:
        lines = lines[1:]
    want = re.sub(r"\s+", "", title).translate(DOTS)
    got, i = "", 0
    while i < len(lines) and len(got) < len(want):
        s = re.sub(r"\s+", "", lines[i]).translate(DOTS)
        if s and not want.startswith(got + s):
            break
        got += s
        i += 1
    return lines[i:] if got == want else lines


def split_long(unit: str, limit: int) -> list[str]:
    """한 줄짜리 긴 글(칸 하나에 비고 전체가 든 표 행 등)을 띄어쓰기 자리에서 limit 안팎으로 자름"""
    parts = []
    while len(unit) > limit:
        cut = unit.rfind(" ", 0, limit)
        cut = cut if cut > limit // 2 else limit
        parts.append(unit[:cut].strip())
        unit = unit[cut:]
    if unit.strip():
        parts.append(unit.strip())
    return parts


def group_units(units: list[tuple[str, str, str | None]]) -> list[tuple[list[str], str | None]]:
    """큰 항목 단위로 묶음: 표 행 하나, 또는 "1." 로 시작하는 줄부터 다음 큰 항목 전까지 → (줄 목록, 표 머리)"""
    items: list[tuple[list[str], str | None]] = []
    for kind, text, head in units:
        if kind == "row":
            if head is None:  # 표 머리 행은 조각마다 다시 붙이므로 따로 항목으로 두지 않음
                continue
            items.append(([text], head))
        elif TOP_ITEM_RE.match(text) or text.strip() == "비고" or not items or items[-1][1] is not None:
            items.append(([text.strip()], None))
        else:
            items[-1][0].append(text.strip())
    return items


def split_item(lines: list[str], head: str | None) -> list[tuple[str, str | None]]:
    """BYEOL_MAX 넘는 항목을 "1)"·"가." 같은 하위 항목이 시작하는 줄에서만 자름 (문장 중간에서 끊지 않게).
    뒤 조각에는 항목 첫 줄을 "(이어서)"로 다시 붙임"""
    out, first, buf = [], lines[0], []
    for ln in lines:
        for part in split_long(ln, BYEOL_MAX):
            size = len("\n".join(buf)) + len(part)
            if buf and size > BYEOL_TARGET and (ITEM_START_RE.match(part) or size > BYEOL_MAX):
                out.append(("\n".join(buf), head))
                buf = [f"{first[:60]} (이어서)"]
            buf.append(part)
    if buf:
        out.append(("\n".join(buf), head))
    return out


def render(top: str, warn: bool, pieces: list[tuple[str, str | None]]) -> str:
    """조각 글: 별표 제목 → (경고) → 항목들. 표 행 앞에는 그 표의 머리 줄을 넣음 (머리가 바뀌는 자리마다)"""
    out, last = [top] + ([WARN_LINE] if warn else []), None
    for text, head in pieces:
        if head and head != last:
            out.append(head)
        last = head
        out.append(text)
    return "\n".join(out)


def byeol_chunks(law_name: str, short: str, tables: list[dict], eff: str) -> list[dict]:
    rows = []
    for t in tables:
        title = html.unescape(str(t.get("별표제목", ""))).strip()
        if t.get("별표구분") != "별표" or title.startswith("삭제"):
            continue
        label = byeol_label(t)
        top = f"[{label.replace('별표', '별표 ')}] {title}"
        units, warn = to_units(byeol_body_lines(t, title))
        whole = "\n".join([top] + ([WARN_LINE] if warn else []) + [u[1].strip() for u in units])

        if len(whole) <= BYEOL_WHOLE:
            bodies = [whole]
        else:
            pieces: list[tuple[str, str | None]] = []  # (글, 표 머리)
            for lines, head in group_units(units):
                text = "\n".join(lines)
                pieces += [(text, head)] if len(text) <= BYEOL_MAX else split_item(lines, head)
            bodies, cur = [], []
            for text, head in pieces:
                if cur and sum(len(x) + 1 for x, _ in cur) + len(text) > BYEOL_TARGET:
                    bodies.append(render(top, warn, cur))
                    cur = []
                cur.append((text, head))
            if cur:
                bodies.append(render(top, warn, cur))

        m = RELATED_RE.search(title)
        link = str(t.get("별표서식PDF파일링크") or "").strip()
        for k, body in enumerate(bodies, 1):
            rows.append({
                "조각ID": f"{short}-{label}" + (f"-{k}" if len(bodies) > 1 else ""),
                "종류": "별표",
                "법령명": law_name,
                "표기": label.replace("별표", "별표 "),
                "제목": RELATED_RE.sub("", title).strip(),
                "위치": "별표",
                "부분": f"{k}/{len(bodies)}" if len(bodies) > 1 else "",
                "관련조문": m.group(1).replace("관련", "").strip() if m else "",
                "본문": body,
                "글자수": len(body),
                "시행일자": eff,
                "원문링크": LAW_SITE + link if link.startswith("/") else link,
                "칸어긋남": "Y" if warn else "",
            })
    return rows


# ---------- 실행 ----------

def chunk_law_file(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    law = data.get("법령", data)
    info = law.get("기본정보", {})
    name = str(info.get("법령명_한글", "")).strip()
    short = SHORT.get(name, str(info.get("법령ID", path.stem)))
    units = as_list((law.get("조문") or {}).get("조문단위"))
    tables = as_list((law.get("별표") or {}).get("별표단위"))
    eff = str(info.get("시행일자", ""))
    return article_chunks(name, short, units) + byeol_chunks(name, short, tables, eff)


def latest_files() -> list[Path]:
    days = sorted(p for p in RAW.iterdir() if p.is_dir()) if RAW.exists() else []
    if not days:
        sys.exit(f"법령 원본이 없음: {RAW.relative_to(ROOT)} (collectors/law_rules.py 먼저 실행)")
    files = sorted(days[-1].glob("law_*.json"))
    if not files:
        sys.exit(f"{days[-1].relative_to(ROOT)} 에 law_*.json 이 없음")
    return files


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", help="저장 후 이 표기의 조각을 출력 (예: 제42조, 제4조의2, 별표3)")
    args = ap.parse_args()

    rows = []
    for f in latest_files():
        got = chunk_law_file(f)
        print(f"{f.relative_to(ROOT)}: 조각 {len(got)}개")
        rows += got
    df = pd.DataFrame(rows)
    dup = df["조각ID"][df["조각ID"].duplicated()].tolist()
    if dup:
        sys.exit(f"조각ID 중복: {dup[:10]}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False, encoding="utf-8-sig")

    for kind, g in df.groupby("종류", sort=False):
        n = g["글자수"]
        print(f"{kind} {len(g)}개: 중앙값 {statistics.median(n):.0f}자, 최소 {n.min()}, 최대 {n.max()}"
              f", 1000자 초과 {int((n > 1000).sum())}개")
    by = df[df["종류"] == "별표"].groupby("표기", sort=False).size()
    print("별표별 조각 수: " + ", ".join(f"{k} {v}" for k, v in by.items()))
    print(f"위치가 빈 조문 {int(((df['종류'] == '조문') & (df['위치'] == '')).sum())}개")
    warn = df[df["칸어긋남"] == "Y"]["표기"].unique().tolist()
    print(f"표 칸 어긋남 가능 (원문 PDF 확인 문구를 넣음): {warn or '없음'}")
    print(f"저장: {OUT.relative_to(ROOT)}")

    if args.show:
        key = args.show.replace(" ", "")
        hit = df[df["표기"].str.replace(" ", "") == key]
        if hit.empty:
            print(f"\n{args.show!r} 조각 없음")
        for _, r in hit.iterrows():
            print(f"\n===== {r['조각ID']} ({r['글자수']}자) {r['위치']}")
            print(r["본문"])


if __name__ == "__main__":
    main()
