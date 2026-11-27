#!/usr/bin/env python3
"""
단계 3-2: scaffold(Bemis-Murcko) 그룹당 대표 2~3개 선택

선택 규칙 (기록용):
    Ro5 위반 수 적은 순 -> QED 높은 순 -> chembl_id 순
고리가 없는 분자는 scaffold가 빈 문자열이라 한 그룹으로 묶인다.
이 경우 다양성이 과소평가될 수 있어 별도 그룹으로 집계해 둔다.

사용법:
    python 02_scaffold_select.py data/audit.csv data/candidates.csv data/counts.csv
    python 02_scaffold_select.py data/audit.csv data/candidates.csv data/counts.csv --per-scaffold 2
"""
import argparse
import csv
import sys
import time

SELECTION_RULE = "Ro5 위반 수 오름차순 -> QED 내림차순 -> chembl_id 오름차순"
ACYCLIC_KEY = "(고리 없음)"

csv.field_size_limit(10_000_000)


def sort_key(violations, qed, cid):
    """작을수록 먼저 뽑힌다. QED는 없으면 가장 뒤로 보낸다."""
    return (violations, -(qed if qed is not None else -1.0), cid)


def pass_one(auditfile, per_scaffold):
    """scaffold별 상위 per_scaffold개의 ID만 메모리에 유지한다."""
    groups = {}
    read = 0
    passed = 0
    start = time.time()

    with open(auditfile, newline="", encoding="utf-8") as fh:
        for rec in csv.DictReader(fh):
            read += 1
            if rec["status"] != "pass":
                continue
            passed += 1

            scaffold = rec["scaffold"] or ACYCLIC_KEY
            try:
                violations = int(rec["ro5_violations"])
            except (TypeError, ValueError):
                violations = 99
            try:
                qed = float(rec["qed"])
            except (TypeError, ValueError):
                qed = None

            cid = rec["chembl_id"]
            entry = (sort_key(violations, qed, cid), cid)

            bucket = groups.setdefault(scaffold, [])
            bucket.append(entry)
            if len(bucket) > per_scaffold:
                bucket.sort()
                del bucket[per_scaffold:]

            if read % 500000 == 0:
                print(f"  {read:,}행 확인 / 통과 {passed:,} / "
                      f"그룹 {len(groups):,} ({read/(time.time()-start):,.0f} row/s)",
                      file=sys.stderr, flush=True)

    for bucket in groups.values():
        bucket.sort()

    return groups, read, passed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("auditfile")
    ap.add_argument("outfile")
    ap.add_argument("countsfile", help="01이 만든 counts.csv (단계가 추가됨)")
    ap.add_argument("--per-scaffold", type=int, default=3,
                    help="그룹당 대표 수 (과제 권장 2~3, 기본 3)")
    args = ap.parse_args()

    print(f"선택 규칙: {SELECTION_RULE}")
    print(f"그룹당 대표 수: {args.per_scaffold}\n")

    groups, read, passed = pass_one(args.auditfile, args.per_scaffold)

    selected = {cid for bucket in groups.values() for _, cid in bucket}
    acyclic_group = 1 if ACYCLIC_KEY in groups else 0

    print(f"\naudit 전체 {read:,}행, Ro5 통과 {passed:,}개")
    print(f"scaffold 그룹 {len(groups):,}개 (고리 없음 그룹 {acyclic_group}개 포함)")
    print(f"선택된 대표 {len(selected):,}개")

    # 2차 통과: 선택된 ID의 전체 정보를 원본 순서대로 뽑아 쓴다
    written = 0
    with open(args.auditfile, newline="", encoding="utf-8") as fh, \
         open(args.outfile, "w", newline="", encoding="utf-8") as out:
        reader = csv.DictReader(fh)
        fields = list(reader.fieldnames) + ["selection_rule"]
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for rec in reader:
            if rec["chembl_id"] in selected:
                rec["selection_rule"] = SELECTION_RULE
                writer.writerow(rec)
                written += 1

    if written != len(selected):
        print(f"경고: 선택 {len(selected):,}개인데 {written:,}개만 기록됐습니다. "
              "audit.csv에 중복 ID가 있는지 확인하세요.", file=sys.stderr)

    with open(args.countsfile, "a", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow([f"scaffold 그룹 수 (고리 없음 {acyclic_group}그룹 포함)",
                         len(groups)])
        writer.writerow([f"scaffold 대표 선택 (그룹당 {args.per_scaffold}개)",
                         written])

    print(f"\n{args.outfile} 저장 ({written:,}행)")
    print(f"{args.countsfile}에 단계 2줄 추가")


if __name__ == "__main__":
    main()
