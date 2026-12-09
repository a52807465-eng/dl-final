#!/usr/bin/env python3
"""
5단계 · 도킹 대상 선정 (자료 8·10·17장)

입력 : stage4/candidates_stage4.csv (4단계 활성 통과 후보) + 1단계 CSV 의 scaffold 컬럼
규칙 : ① 예측 pIC50 >= THRESHOLD
       ② 골격(Bemis-Murcko) 그룹당 대표 1개
          - 그룹 내 예측 pIC50 높은 순 -> ID 사전순 (동점 시 결정적)
       ③ 남은 후보를 예측 pIC50 높은 순 -> ID 사전순으로 상위 N개
출력 : stage5/docking_set.csv, stage_counts.csv, status_summary.csv, run_config.json

검산 : 화합물 1개당 status 1개, 집계 합계 == 입력 수 (불일치 시 exit 1)
재현성 : 난수 없음. 정렬 기준만으로 결정된다.

실행 (conda 파이썬):
  python3 experiment/select_docking.py --threshold 7.0 --top-n 100
"""

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd

STATUS_ORDER = [
    "selected_for_docking",
    "dropped_below_threshold",
    "dropped_scaffold_duplicate",
    "dropped_rank_cap",
]


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default=f"{home}/dl-final/experiment/stage4/candidates_stage4.csv")
    ap.add_argument("--scaffold-source", default=f"{home}/dl-final/experiment/stage1/candidates_final.csv")
    ap.add_argument("--outdir", default=f"{home}/dl-final/experiment/stage5")
    ap.add_argument("--threshold", type=float, default=7.0)
    ap.add_argument("--top-n", type=int, default=100)
    ap.add_argument("--exclude-training", action="store_true",
                    help="활성 학습셋에 있던 분자(in_training_set=True)를 제외한다")
    args = ap.parse_args()

    cand_path = os.path.expanduser(args.candidates)
    scaf_path = os.path.expanduser(args.scaffold_source)
    outdir = os.path.expanduser(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    for p, label in ((cand_path, "4단계 후보"), (scaf_path, "골격 원본")):
        if not os.path.exists(p):
            raise SystemExit(f"[중단] {label} 파일이 없습니다: {p}")

    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()

    df = pd.read_csv(cand_path, dtype={"id": str, "smiles": str})
    n_input = len(df)
    if "pred_pic50" not in df.columns:
        raise SystemExit(f"[중단] pred_pic50 컬럼이 없습니다. 실제: {list(df.columns)}")
    df["pred_pic50"] = pd.to_numeric(df["pred_pic50"], errors="coerce")
    if df["pred_pic50"].isna().any():
        raise SystemExit(f"[중단] pred_pic50 에 빈 값이 {int(df['pred_pic50'].isna().sum())}개 있습니다.")
    if df["id"].duplicated().any():
        raise SystemExit(f"[중단] 입력에 중복 ID 가 {int(df['id'].duplicated().sum())}개 있습니다.")
    print(f"[입력] {n_input:,}개 후보  ({os.path.basename(cand_path)})")

    # ---------- 골격 붙이기 (1단계가 계산해 둔 값을 그대로 쓴다) ----------
    want = set(df["id"])
    scaf_of = {}
    for chunk in pd.read_csv(scaf_path, chunksize=200_000, usecols=["id", "scaffold"],
                             dtype=str, keep_default_na=False, na_values=[""]):
        hit = chunk[chunk["id"].isin(want)]
        for cid, scaf in zip(hit["id"], hit["scaffold"]):
            scaf_of[cid] = "" if scaf is None or scaf != scaf else scaf
    df["scaffold"] = df["id"].map(scaf_of)
    n_no_scaffold = int(df["scaffold"].isna().sum())
    if n_no_scaffold:
        raise SystemExit(f"[중단] 골격을 찾지 못한 후보가 {n_no_scaffold}개 있습니다. "
                         f"--scaffold-source 가 1단계 출력인지 확인하세요.")
    print(f"[골격] 후보 {n_input:,}개 · 고유 골격 {df['scaffold'].nunique():,}개")

    # ---------- 규칙 적용 ----------
    status = {}

    if args.exclude_training and "in_training_set" in df.columns:
        in_train = df["in_training_set"].astype(str).str.lower() == "true"
        for cid in df.loc[in_train, "id"]:
            status[cid] = "dropped_in_training_set"
        if "dropped_in_training_set" not in STATUS_ORDER:
            STATUS_ORDER.append("dropped_in_training_set")
        df = df[~in_train]

    below = df["pred_pic50"] < args.threshold
    for cid in df.loc[below, "id"]:
        status[cid] = "dropped_below_threshold"
    passed = df[~below].copy()
    print(f"[규칙 ①] pIC50 >= {args.threshold} : {len(passed):,}개 "
          f"(-{int(below.sum()):,})")

    # 골격 그룹당 대표 1개: 예측값 높은 순 -> ID 사전순
    passed = passed.sort_values(["scaffold", "pred_pic50", "id"],
                               ascending=[True, False, True], kind="mergesort")
    passed["rank_in_scaffold"] = passed.groupby("scaffold").cumcount() + 1
    dup = passed["rank_in_scaffold"] > 1
    for cid in passed.loc[dup, "id"]:
        status[cid] = "dropped_scaffold_duplicate"
    reps = passed[~dup].copy()
    print(f"[규칙 ②] 골격당 대표 1개 : {len(reps):,}개 (-{int(dup.sum()):,})")

    # 상위 N개: 예측값 높은 순 -> ID 사전순
    reps = reps.sort_values(["pred_pic50", "id"], ascending=[False, True], kind="mergesort")
    reps["final_rank"] = range(1, len(reps) + 1)
    selected = reps[reps["final_rank"] <= args.top_n].copy()
    for cid in reps.loc[reps["final_rank"] > args.top_n, "id"]:
        status[cid] = "dropped_rank_cap"
    for cid in selected["id"]:
        status[cid] = "selected_for_docking"
    print(f"[규칙 ③] 상위 {args.top_n}개 : {len(selected):,}개 "
          f"(-{max(0, len(reps) - len(selected)):,})")

    # ---------- 저장 ----------
    out_cols = ["final_rank", "id", "smiles", "pred_pic50", "scaffold"]
    if "in_training_set" in selected.columns:
        out_cols.append("in_training_set")
    dock_csv = os.path.join(outdir, "docking_set.csv")
    selected[out_cols].to_csv(dock_csv, index=False)

    all_csv = os.path.join(outdir, "selection.csv")
    full = pd.read_csv(cand_path, dtype={"id": str, "smiles": str})
    full["scaffold"] = full["id"].map(scaf_of)
    full["status"] = full["id"].map(status)
    rank_of = dict(zip(selected["id"], selected["final_rank"]))
    full["final_rank"] = full["id"].map(rank_of)
    full.to_csv(all_csv, index=False)

    counts = {s: 0 for s in STATUS_ORDER}
    for v in status.values():
        counts[v] = counts.get(v, 0) + 1
    total = sum(counts.values())
    problems = []
    if total != n_input:
        problems.append(f"status 합계 {total:,} != 입력 수 {n_input:,}")
    if full["status"].isna().any():
        problems.append(f"status 가 비어 있는 행 {int(full['status'].isna().sum())}개")

    counts_rows = [
        ("입력(4단계 통과)", n_input, "", os.path.basename(cand_path)),
        (f"pIC50 >= {args.threshold}", n_input - counts.get("dropped_below_threshold", 0)
         - counts.get("dropped_in_training_set", 0),
         -counts.get("dropped_below_threshold", 0), "활성 임계값 상향"),
        ("골격당 대표 1개", len(reps), -counts.get("dropped_scaffold_duplicate", 0),
         "예측값 높은 순 → ID 사전순"),
        (f"상위 {args.top_n}개 (도킹 대상)", len(selected), -counts.get("dropped_rank_cap", 0),
         "예측값 높은 순 → ID 사전순"),
    ]
    with open(os.path.join(outdir, "stage_counts.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["step", "count", "delta", "note"])
        w.writerows(counts_rows)
    with open(os.path.join(outdir, "status_summary.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["status", "count"])
        for s in STATUS_ORDER:
            w.writerow([s, counts.get(s, 0)])
        w.writerow(["TOTAL", total])

    sel = selected["pred_pic50"]
    run_config = {
        "stage": "5 · 도킹 대상 선정 (자료 8·10·17장)",
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "input_file": cand_path,
        "input_sha256": sha256_file(cand_path),
        "scaffold_source": scaf_path,
        "scaffold_note": "골격은 1단계에서 계산한 값을 그대로 사용 (정의 일관)",
        "selection_rules": [
            {"order": 1, "rule": f"예측 pIC50 >= {args.threshold}",
             "reason": "활성 모델 MAE 0.7 을 감안해 경계에서 충분히 떨어진 후보만 남긴다"},
            {"order": 2, "rule": "골격 그룹당 대표 1개 (예측값 높은 순 → ID 사전순)",
             "reason": "한 계열에 후보가 몰리지 않게 한다 (자료 8장)"},
            {"order": 3, "rule": f"예측값 높은 순 → ID 사전순 상위 {args.top_n}개",
             "reason": "GNINA 도킹 계산량 한계 (분자당 수십 초)"},
        ],
        "excluded_training_molecules": bool(args.exclude_training),
        "counts": counts,
        "n_input": n_input,
        "n_selected": int(len(selected)),
        "n_unique_scaffolds_selected": int(selected["scaffold"].nunique()),
        "selected_pred_pic50": {
            "min": round(float(sel.min()), 4),
            "median": round(float(sel.median()), 4),
            "max": round(float(sel.max()), 4),
        } if len(selected) else None,
        "selected_in_training_set": (
            int((selected["in_training_set"].astype(str).str.lower() == "true").sum())
            if "in_training_set" in selected.columns else None
        ),
        "verification": {
            "status_sum_equals_input": total == n_input,
            "problems": problems,
        },
        "limits": "예측 pIC50 은 실험 결합력이 아니다. 이 100개가 AChE 에 결합하거나 "
                  "안전하다는 결론은 도킹·실험 없이 낼 수 없다.",
        "outputs": {"docking_set": dock_csv, "selection_all": all_csv},
        "random_seed": "사용하지 않음 (정렬 기준만으로 결정)",
    }
    with open(os.path.join(outdir, "run_config.json"), "w", encoding="utf-8") as fh:
        json.dump(run_config, fh, ensure_ascii=False, indent=2)

    print()
    print("단계별 후보 수")
    for step, count, delta, _ in counts_rows:
        d = f"  ({delta:+,})" if isinstance(delta, int) and delta else ""
        print(f"  {step:<28} {count:>8,}{d}")
    print("\nstatus 집계")
    for s in STATUS_ORDER:
        print(f"  {s:<28} {counts.get(s, 0):>8,}")
    print(f"  {'합계':<28} {total:>8,}   (입력 {n_input:,})")
    if len(selected):
        print(f"\n선정 {len(selected)}개 · 고유 골격 {selected['scaffold'].nunique()}개 · "
              f"예측 pIC50 {sel.min():.2f} ~ {sel.max():.2f}")
        print("\n상위 5개")
        for _, r in selected.head(5).iterrows():
            print(f"  {int(r['final_rank']):3d}  {r['id']:<16} pIC50 {r['pred_pic50']:.2f}")
    print(f"\n[저장] {dock_csv}")
    print(f"[저장] {all_csv}")
    if problems:
        print("\n[검산 실패]", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        sys.exit(1)
    print("\n[검산 통과] 화합물 1개당 status 1개 · 합계 == 입력 수")


if __name__ == "__main__":
    main()
