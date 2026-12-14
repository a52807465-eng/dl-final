#!/usr/bin/env python3
"""report/final.docx 자가 점검 (SKILL.md 22·28~31절).

저장소 루트를 스크립트 위치에서 구한다. 절대경로를 쓰지 않는다.
어긋난 항목이 있으면 종료 코드 1 로 끝낸다.
"""
import re
import sys
from pathlib import Path

from docx import Document
from docx.shared import Mm

ROOT = Path(__file__).resolve().parent
DOCX = ROOT / "report" / "final.docx"

if not DOCX.exists():
    sys.exit(f"없음: {DOCX.relative_to(ROOT)}")

doc = Document(DOCX)
fail = []
warn = []


def mm(emu):
    return round(emu / 36000, 1)


# ---------- 본문 텍스트 ----------
body = [p.text for p in doc.paragraphs if p.text.strip()]
def is_evidence_table(t):
    return bool(t.rows) and "SHA-256" in t.rows[0].cells[-1].text

cells = [c.text for t in doc.tables if not is_evidence_table(t)
         for r in t.rows for c in r.cells if c.text.strip()]
ev_cells = [c.text for t in doc.tables if is_evidence_table(t)
            for r in t.rows for c in r.cells if c.text.strip()]
joined = "\n".join(body + cells)

# ---------- 28절: 지시문 유출 ----------
PATTERNS = [
    (r"사실만 (쓴다|보여준다|제시한다|적는다)", "메타 서술"),
    (r"다른 칸에 적었다|한 칸에 섞", "메타 서술"),
    (r"파일에서 읽은 값", "규칙 문구 유출"),
    (r"서술 문단 대신", "편집 의도 노출"),
    (r"이 보고서는 기술|설계 의도를 서술하지 않는다", "보고서 자기언급"),
    (r"천 단위 쉼표를 붙였다|자릿수를 그대로 쓰고", "표기 규칙 유출"),
    (r"괄호로 적었다", "편집 의도 노출"),
    (r"그대로 (쓴다|보고한다|옮겼다|적는다)", "쓰기 행위 서술"),
    (r"(함께|사실만) (쓴다|보고한다|적는다)", "쓰기 행위 서술"),
    (r"덧붙이지 않으며", "지시문 어투"),
    (r"표로 넘기지 않고", "편집 의도 노출"),
    (r"목표\(1[0-9]~1[0-9]쪽\)|본문 분량이 목표", "분량 목표 노출"),
    (r"늘었는지", "생성 지시 노출"),
    (r"(매우 cheap|same 파일|카드 file|cheap한)", "영어 단어 혼입"),
    (r"지어내지", "지시문 어투"),
    (r"뭉개지", "지시문 어투"),
    (r"섞지 않기 위해", "지시문 어투"),
    (r"(?<![0-9])\d{1,2}절(에|의)? ?(적는다|따른다|있다)", "SKILL.md 절 번호 인용"),
    (r"파일에서 읽어 적는다", "지시문 어투"),
    (r"자리 있음", "값 없는 키 이름"),
    (r"자리마다 대조", "검산 과정 노출"),
    (r"아님\)", "정정 메모 노출"),
    (r"142,435", "틀린 값"),
    (r"(?<![0-9,])\d{4,}\.0(?![0-9])", "천단위 쉼표 없는 원시 float"),
]
for pat, why in PATTERNS:
    for m in re.finditer(pat, joined):
        s = max(0, m.start() - 45)
        fail.append(f"[28절 {why}] …{joined[s:m.end()+45]}…")

# ---------- 표에 불리언이 새어 나왔는지 (열 밀림) ----------
for i, t in enumerate(doc.tables):
    for j, r in enumerate(t.rows):
        for k, c in enumerate(r.cells):
            if c.text.strip() in ("False", "True"):
                head = t.rows[0].cells[k].text.strip()[:20]
                msg = (f"[열 밀림] 표 {i} '{head}' 열에 {c.text.strip()} "
                       f"(CSV 를 열 이름으로 읽어야 한다)")
                if msg not in fail:
                    fail.append(msg)
                break

# ---------- 29절: 도킹 비용 네 값 ----------
for need, label in [("142,345", "직렬 환산초"), ("71,172", "2작업자 환산초"),
                    ("39.5", "직렬 시간"), ("19.77", "병렬 시간")]:
    if need not in joined:
        fail.append(f"[29절] {label}({need}) 가 본문에 없다")

# ---------- 한계 절에 보고서 자기언급이 있는지 ----------
in_lim = False
for t in body:
    if re.match(r"^\s*1?0?\s*\.?\s*한계", t) or t.strip().endswith("한계"):
        in_lim = True
        continue
    if in_lim:
        if re.match(r"^\s*(부록|그림 \d|1?[12]\s*\.)", t):
            in_lim = False
            continue
        if re.search(r"(이 보고서|본문 분량|쪽\)|서술하지 않는다)", t):
            fail.append(f"[한계 절] 연구의 한계가 아닌 보고서 자기언급: {t[:70]}")

# ---------- 30절: 용지·여백 ----------
s = doc.sections[0]
if not (205 <= mm(s.page_width) <= 215 and 292 <= mm(s.page_height) <= 302):
    fail.append(f"[30절] 용지가 A4 가 아니다: {mm(s.page_width)} x {mm(s.page_height)} mm")
for attr in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
    v = mm(getattr(s, attr))
    if abs(v - 20) > 1:
        fail.append(f"[30절] {attr} = {v} mm (20mm 이어야 한다)")

# ---------- 30절: 표 열 수 ----------
for i, t in enumerate(doc.tables):
    if len(t.columns) > 6:
        fail.append(f"[30절] 표 {i} 의 열이 {len(t.columns)}개다 (6 이하)")

# ---------- 36절: 절 번호 ----------
heads = {t.strip() for t in body}
need_num = {1: "요약", 2: "질병", 3: "구조", 4: "후보", 5: "예측 모델",
            6: "도킹", 7: "병렬화", 8: "결과", 9: "실패", 10: "한계", 11: "부록"}
for n, kw in need_num.items():
    if not any(re.match(rf"^{n}\.\s*\S", h) and kw in h for h in heads):
        fail.append(f"[36절] '{n}. …{kw}…' 제목이 없다")
for letter in "ABCD":
    if not any(re.match(rf"^{letter}\.\s*\S", h) for h in heads):
        fail.append(f"[36절] 부록 '{letter}.' 제목이 없다")
if any(h.startswith("5-4") or h.startswith("5-2") or h.startswith("5-3") for h in heads):
    fail.append("[36절] 5-1 없이 5-2/5-3/5-4 가 있다 (번호를 다시 매긴다)")

# ---------- 22절: 그림 ----------
shapes = len(doc.inline_shapes)
if shapes != 6:
    fail.append(f"[22절] 보이는 그림 {shapes}개 (6개 이어야 한다)")
for i, sh in enumerate(doc.inline_shapes):
    h = mm(sh.height * 36000 / 36000) if False else round(sh.height / 36000, 1)
    if h > 76:
        fail.append(f"[30절] 그림 {i} 높이 {h} mm (75mm 상한)")

import zipfile
parts = len([n for n in zipfile.ZipFile(DOCX).namelist() if "/media/" in n])
if parts != shapes:
    warn.append(f"이미지 파트 {parts}개 ≠ 보이는 그림 {shapes}개 (고아 파트 가능)")

# ---------- 9절: 본문 11pt ----------
style = doc.styles["Normal"]
if style.font.size is None or round(style.font.size.pt, 1) != 11.0:
    fail.append(f"[9절] Normal 스타일 크기 = {style.font.size}")
if style.font.name != "맑은 고딕":
    fail.append(f"[21절] Normal 글꼴 = {style.font.name}")

# ---------- 18절: 부록 근거 표 3열 ----------
app = [t for t in doc.tables if t.rows and "SHA-256" in t.rows[0].cells[-1].text]
if not app:
    fail.append("[18절] SHA-256 열을 가진 부록 근거 표가 없다")
else:
    if len(app) > 1:
        fail.append(f"[30절] SHA-256 표가 {len(app)}개다 (부록 1개만)")
    if len(app[-1].columns) != 3:
        fail.append(f"[18절] 부록 근거 표가 {len(app[-1].columns)}열이다 (3열)")

# ---------- 보고 ----------
print(f"본문 {len(body)}단락 · 표 {len(doc.tables)}개 · 그림 {shapes}개 · "
      f"글자 {len(joined):,}자")
print(f"용지 {mm(s.page_width)} x {mm(s.page_height)} mm · 여백 {mm(s.left_margin)} mm")
for w in warn:
    print("경고:", w)
if fail:
    print(f"\n어긋난 항목 {len(fail)}개")
    for f in fail:
        print(" -", f)
    sys.exit(1)
print("\n모든 항목 통과")
