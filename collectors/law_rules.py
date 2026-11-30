"""V3 todo 47-①: 법령 본문 수집 (기본: 산업안전보건기준에 관한 규칙)

API: 국가법령정보 OPEN API (확인 결과 docs/api/v3_api_check.md 3장)
  1. 목록 lawSearch.do  → 이름이 정확히 같은 법령의 법령일련번호(MST) 찾기
  2. 본문 lawService.do → 조문·부칙·별표 전체 (JSON)

출력
  data/raw/law/<날짜>/search_<법령ID>.json        목록 응답 원본
  data/raw/law/<날짜>/law_<법령ID>_<MST>.json     본문 응답 원본 (가공하지 않음 → 나누는 규칙을 고쳐도 다시 받지 않음)

확인 (화면 출력)
  - 받은 법령 이름 = 요청한 이름, 시행일자·공포일자
  - 조문단위 수, 실제 조문(조문여부=조문)과 장·절 제목(전문) 수, 삭제 조문 수, 별표 수
  - 조문시행일자 종류, 가지 조문(제○조의2) 수
  - 항·호·목 단계별 필드 이름 → 조 단위로 나누기(pipeline/chunk_law.py) 규칙을 정하는 데 씀

- 같은 날짜 폴더에 이미 받은 파일이 있으면 API를 다시 부르지 않고 그 파일로 확인만 한다
- 인증키는 .env 의 LAW_OC 에서 읽기만 한다. 오류 메시지·저장 파일에 섞이면 *** 로 가린다
- 등록한 공인 IP에서만 호출된다. JSON이 아닌 응답이 오면 IP 미등록을 먼저 의심 (open.law.go.kr 마이페이지에서 수정)

사용법
  python collectors/law_rules.py
  python collectors/law_rules.py --name "산업안전보건법"
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SEARCH_URL = "https://www.law.go.kr/DRF/lawSearch.do"
SERVICE_URL = "https://www.law.go.kr/DRF/lawService.do"
DEFAULT_NAME = "산업안전보건기준에 관한 규칙"
DELETED_RE = re.compile(r"^\s*제\s*\d+\s*조(의\s*\d+)?\s*(\(.*?\))?\s*삭제")


def law_oc() -> str:
    load_dotenv(ROOT / ".env")
    return os.environ["LAW_OC"].strip()


def as_list(v) -> list:
    """결과가 1건이면 리스트가 아니라 dict 로 오는 경우가 있어 항상 리스트로 맞춘다"""
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def call(url: str, params: dict, oc: str) -> dict:
    for i in range(3):
        try:
            r = requests.get(url, params={"OC": oc, "type": "JSON", **params}, timeout=60)
            r.raise_for_status()
        except Exception as e:
            msg = str(e).replace(oc, "***")  # 요청 URL(=키)이 오류 메시지에 들어갈 수 있음
            if i == 2:
                sys.exit(f"호출 실패: {msg[:300]}")
            print(f"  재시도 {i + 1}: {msg[:120]}")
            time.sleep(3 * 2**i)
            continue
        try:
            return r.json()
        except ValueError:
            sys.exit(f"JSON 이 아닌 응답 (IP 미등록·OC 오류 가능성):\n{r.text.replace(oc, '***')[:500]}")


def save(path: Path, data: dict, oc: str) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=1).replace(oc, "***")
    path.write_text(text, encoding="utf-8")


def find_law(name: str, day_dir: Path, oc: str) -> dict:
    cached = sorted(day_dir.glob("search_*.json"))
    for p in cached:
        data = json.loads(p.read_text(encoding="utf-8"))
        hit = pick(data, name)
        if hit:
            print(f"목록: {p.relative_to(ROOT)} (저장된 파일 사용)")
            return hit
    data = call(SEARCH_URL, {"target": "law", "query": name}, oc)
    hit = pick(data, name)
    if not hit:
        laws = as_list(data.get("LawSearch", data).get("law"))
        names = [x.get("법령명한글") for x in laws]
        sys.exit(f"이름이 정확히 같은 법령이 없음: {name!r}\n검색 결과: {names}")
    path = day_dir / f"search_{hit['법령ID']}.json"
    save(path, data, oc)
    print(f"목록: {path.relative_to(ROOT)} 저장")
    return hit


def pick(data: dict, name: str) -> dict | None:
    laws = as_list(data.get("LawSearch", data).get("law"))
    return next((x for x in laws if str(x.get("법령명한글", "")).strip() == name), None)


def keys_by_level(articles: list[dict]) -> dict[str, Counter]:
    """조문 → 항 → 호 → 목 단계별로 어떤 필드가 몇 번 나오는지"""
    levels = {"조문": Counter(), "항": Counter(), "호": Counter(), "목": Counter()}
    for a in articles:
        levels["조문"].update(a.keys())
        for h in as_list(a.get("항")):
            if not isinstance(h, dict):
                continue
            levels["항"].update(h.keys())
            for ho in as_list(h.get("호")):
                if not isinstance(ho, dict):
                    continue
                levels["호"].update(ho.keys())
                for mok in as_list(ho.get("목")):
                    if isinstance(mok, dict):
                        levels["목"].update(mok.keys())
    return levels


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default=DEFAULT_NAME, help="법령 이름 (정확히 같은 이름만)")
    ap.add_argument("--date", default=date.today().strftime("%Y%m%d"), help="저장 폴더 이름 (수집일)")
    args = ap.parse_args()

    oc = law_oc()
    day_dir = ROOT / "data/raw/law" / args.date
    day_dir.mkdir(parents=True, exist_ok=True)

    hit = find_law(args.name, day_dir, oc)
    law_id, mst = hit["법령ID"], hit["법령일련번호"]
    print({k: hit.get(k) for k in ("법령명한글", "법령구분명", "법령ID", "법령일련번호", "공포일자", "시행일자", "소관부처명")})

    path = day_dir / f"law_{law_id}_{mst}.json"
    if path.exists():
        body = json.loads(path.read_text(encoding="utf-8"))
        print(f"본문: {path.relative_to(ROOT)} (저장된 파일 사용)")
    else:
        body = call(SERVICE_URL, {"target": "law", "MST": mst}, oc)
        save(path, body, oc)
        print(f"본문: {path.relative_to(ROOT)} 저장 ({path.stat().st_size / 1024:.0f}KB)")

    law = body.get("법령", body)
    info = law.get("기본정보", {})
    got = str(info.get("법령명_한글", "")).strip()
    print(f"\n법령명 {got!r} (요청과 {'같음' if got == args.name else '⚠️ 다름'})"
          f", 시행일자 {info.get('시행일자')}, 공포일자 {info.get('공포일자')}")

    units = as_list((law.get("조문") or {}).get("조문단위"))
    kinds = Counter(u.get("조문여부") for u in units)
    articles = [u for u in units if u.get("조문여부") == "조문"]
    deleted = [a for a in articles if DELETED_RE.match(str(a.get("조문내용", "")))]
    branch = [a for a in articles if str(a.get("조문가지번호") or "").strip() not in ("", "0")]
    eff = Counter(a.get("조문시행일자") for a in articles)
    with_hang = sum(1 for a in articles if as_list(a.get("항")))
    tables = as_list((law.get("별표") or {}).get("별표단위"))

    print(f"조문단위 {len(units)}개: {dict(kinds)}")
    print(f"실제 조문 {len(articles)}개 (삭제 {len(deleted)}, 가지 조문 {len(branch)}, 항이 있는 조문 {with_hang})")
    print(f"조문시행일자 {len(eff)}종: {dict(eff.most_common(5))}")
    print(f"별표 {len(tables)}개")
    print(f"법령 아래 키: {list(law.keys())}")

    print("\n단계별 필드 (필드: 나온 횟수)")
    for level, c in keys_by_level(articles).items():
        print(f"  {level}: {dict(c)}")
    if branch:
        a = branch[0]
        print(f"\n가지 조문 예: 조문번호={a.get('조문번호')!r} 조문가지번호={a.get('조문가지번호')!r} 제목={a.get('조문제목')!r}")


if __name__ == "__main__":
    main()
