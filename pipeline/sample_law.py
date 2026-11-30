"""V3 todo 47-③: 법령 조각 원문 대조용 표본 뽑기 (👤 법제처 원문과 비교, decisions [27])

입력  data/processed/law_chunks.csv               pipeline/chunk_law.py 결과
출력  data/processed/law_chunks_check/대조.md      읽기용: 조각마다 법제처 원문 링크, 위치, 본문
      data/processed/law_chunks_check/대조.csv     판정용: 내용·경계·잡음·위치판정 O/X + 메모

표본 = 일부러 고른 조각(규칙이 틀리기 쉬운 곳) + 무작위 조문
  - 고른 조문: 가지 번호(제4조의2), 항 번호 없이 호만(제20조), 조문 속 표(제321조), 가장 긴 조문(제672조)
  - 고른 별표: 꺾인 표(별표3-1), 3칸 표(별표4-2), 칸 어긋남 표시(별표9-2), 합친 칸 물려받기(별표13),
              여러 단 머리(별표14-1), 긴 목록(별표12-1)
  - 무작위 조문: 고른 조문을 뺀 나머지에서 --n 개 (시드 고정 → 다시 실행해도 같은 조각)
- 판정을 적어 둔 대조.csv가 있으면 덮어쓰지 않고 멈춘다

판정 기준
  내용: 원문 글이 빠지거나 바뀌지 않았나 (별표는 표 행의 칸 대응이 맞는지도)
  경계: 조문 하나가 통째로 들어 있나 / 별표는 항목 중간에서 잘리지 않았나
  잡음: <개정 …> 날짜·그림 태그·선 문자 같은 원문 아닌 글이 남지 않았나
  위치판정: 위치(편 > 장 > 절)가 법제처 화면의 제목과 맞나 (별표는 "별표"라 O)

사용법
  python pipeline/sample_law.py
  python pipeline/sample_law.py --n 15 --seed 43   # 2차 대조 (규칙을 고친 뒤 새 표본)
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data/processed/law_chunks.csv"
OUT_DIR = ROOT / "data/processed/law_chunks_check"
SEED = 42
JUDGE = ["내용", "경계", "잡음", "위치판정", "메모"]
CHOSEN = {
    "기준규칙-제4조의2": "가지 번호",
    "기준규칙-제20조": "항 번호 없이 호만",
    "기준규칙-제321조": "조문 속 표",
    "기준규칙-제672조": "가장 긴 조문",
    "기준규칙-별표3-1": "꺾인 표",
    "기준규칙-별표4-2": "3칸 표",
    "기준규칙-별표9-2": "칸 어긋남 표시",
    "기준규칙-별표13": "합친 칸 물려받기",
    "기준규칙-별표14-1": "여러 단 머리",
    "기준규칙-별표12-1": "긴 목록",
}


def source_link(r) -> str:
    """조문은 법제처 조문 주소(https://www.law.go.kr/법령/<이름 붙여쓰기>/제42조), 별표는 PDF 링크"""
    if r["종류"] == "별표":
        return r["원문링크"]
    name = r["법령명"].replace(" ", "")
    return f"https://www.law.go.kr/법령/{name}/{r['표기']}"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10, help="무작위 조문 수")
    ap.add_argument("--seed", type=int, default=SEED, help="차수마다 바꿔 이전 표본과 겹치지 않게 (1차 42)")
    args = ap.parse_args()

    sheet = OUT_DIR / "대조.csv"
    if sheet.exists():
        old = pd.read_csv(sheet, dtype=str, encoding="utf-8-sig", keep_default_na=False)
        if any((old[c] != "").any() for c in JUDGE if c in old):
            sys.exit(f"{sheet.relative_to(ROOT)}에 적어 둔 판정이 있음 → 다른 이름으로 옮긴 뒤 다시 실행")

    df = pd.read_csv(SRC, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    missing = [k for k in CHOSEN if k not in set(df["조각ID"])]
    if missing:
        sys.exit(f"고른 조각이 law_chunks.csv에 없음 (조각 규칙이 바뀌었는지 확인): {missing}")

    chosen = df[df["조각ID"].isin(CHOSEN)].copy()
    chosen["묶음"] = "고름: " + chosen["조각ID"].map(CHOSEN)
    pool = df[(df["종류"] == "조문") & ~df["조각ID"].isin(CHOSEN)]
    rand = pool.sample(n=args.n, random_state=args.seed).copy()
    rand["묶음"] = "무작위"
    pick = pd.concat([chosen, rand], ignore_index=True)
    pick["원문"] = pick.apply(source_link, axis=1)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    md = ["# 법령 조각 원문 대조", "",
          "조각마다 원문 링크(조문: 법제처 조문 화면, 별표: 법제처 PDF)를 열어 비교하고 대조.csv에 적는다.",
          "- 조문 화면의 `<개정 …>` 날짜 표시는 일부러 지운 것이라 잡음이 아님 (없어야 정상)",
          "- 표는 칸을 ` | `로 나눴고, 칸 안에서 꺾인 줄은 띄어쓰기로 이어 `관 하여`처럼 갈라질 수 있음 (알려진 한계, X 아님)", ""]
    for i, r in enumerate(pick.to_dict("records"), 1):
        part = f" · {r['부분']}" if r["부분"] else ""
        md += [f"## {i}. {r['조각ID']} ({r['묶음']})", "",
               f"- 원문: {r['원문']}",
               f"- {r['표기']} {r['제목']}{part} · {r['글자수']}자",
               f"- 위치: {r['위치']}", "", "```text", r["본문"], "```", ""]
    (OUT_DIR / "대조.md").write_text("\n".join(md), encoding="utf-8")

    rows = pick[["조각ID", "묶음", "원문", "위치"]].copy()
    for c in JUDGE:
        rows[c] = ""
    rows.to_csv(sheet, index=False, encoding="utf-8-sig")
    print(f"표본 {len(pick)}개 (고름 {len(chosen)} + 무작위 조문 {len(rand)}): {OUT_DIR.relative_to(ROOT)}")
    print("  대조.md 읽기 → 대조.csv에 내용·경계·잡음·위치판정 O/X + 메모")


if __name__ == "__main__":
    main()
