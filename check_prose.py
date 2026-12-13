#!/usr/bin/env python3
"""28~31절 검증: 지시문 어투가 본문에 남아 있지 않은지 검색한다."""

from docx import Document

path = "/Users/haneul/dl-final/report/final.docx"
doc = Document(path)

# 본문 텍스트 수집 (표 안 포함)
texts = []
for p in doc.paragraphs:
    if p.text.strip():
        texts.append(p.text)
for t in doc.tables:
    for row in t.rows:
        for cell in row.cells:
            if cell.text.strip():
                texts.append(cell.text)

joined = "\n".join(texts)

bad_words = ["적는다", "않는다", "지어내지"]
found = {}
for w in bad_words:
    cnt = joined.count(w)
    found[w] = cnt

print("=== 28~31절 지시문 어투 검색 결과 ===")
print(f"문서 전체 텍스트 길이: {len(joined)}자, 문단+셀 {len(texts)}조각")
print()
for w in bad_words:
    print(f"'{w}' 등장 횟수: {found[w]}")
print()

# 어투가 남은 문맥 예시 (있으면)
import re
patterns = {
    "적는다": [m.start() for m in re.finditer("적는다", joined)],
    "않는다": [m.start() for m in re.finditer("않는다", joined)],
    "지어내지": [m.start() for m in re.finditer("지어내지", joined)],
}
for w, positions in patterns.items():
    if positions:
        print(f"'{w}' 가 나타난 주변 문맥:")
        for pos in positions[:3]:
            start = max(0, pos - 60)
            end = min(len(joined), pos + 60)
            print(f"  ...{joined[start:end]}...")
        print()
