#!/usr/bin/env python3
"""
2단계 · 용해도 판정 (자료 13·14장)

입력 : experiment/stage1/candidates_final.csv  (1단계 최종 후보)
처리 : SMILES -> 분자 특성 6개 -> 학습된 MLP -> 예측 logS = log10(mol/L)
판정 : 예측 logS >= THRESHOLD (기본 -4) 이면 유지
출력 : stage2/solubility.csv, stage_counts.csv, status_summary.csv, run_config.json

검산 구조 (1단계와 동일):
  - 화합물 1개당 최종 status 정확히 1개
  - status 집계 합계 == 입력 행 수   (불일치 시 비정상 종료)
  - 중복 ID 0개                      (불일치 시 비정상 종료)
  - 단계별 후보 수 표를 stage_counts.csv 로 저장

재현성:
  - 추론에 난수를 쓰지 않는다. 같은 입력 + 같은 모델 = 같은 출력.
  - 표본 규칙은 1단계의 sha256(ID) 규칙을 그대로 이어받는다(전체 사용).
  - 입력 파일·모델 파일의 sha256 을 run_config.json 에 기록한다.

사용:
  python3 screen_stage2.py --jobs 7
  python3 screen_stage2.py --jobs 7 --limit 20000      # 먼저 소규모로 확인
"""

import argparse
import csv
import hashlib
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from multiprocessing import Pool

import numpy as np
import pandas as pd
import joblib

import rdkit
from rdkit import Chem, RDLogger
from rdkit.Chem import Crippen, Descriptors, Lipinski, rdMolDescriptors
import sklearn

RDLogger.DisableLog("rdApp.*")

FEATURE_NAMES = ["mw", "logp", "hbd", "hba", "tpsa", "rotb"]

# 화합물 1개당 하나만 부여되는 status 목록 (집계 합계 == 입력 수 검증용)
STATUS_ORDER = [
    "kept_soluble",                # 유지: 예측 logS >= 임계값
    "dropped_insoluble",           # 제외: 예측 logS < 임계값
    "skipped_not_representative",  # 제외: 1단계 골격 대표가 아님
    "error_missing_smiles",        # 실패: SMILES 결측
    "error_parse",                 # 실패: RDKit 파싱 실패
    "error_descriptor",            # 실패: 특성 계산 실패
]
STATUS_VERDICT = {
    "kept_soluble": "keep",
    "dropped_insoluble": "drop",
    "skipped_not_representative": "drop",
    "error_missing_smiles": "fail",
    "error_parse": "fail",
    "error_descriptor": "fail",
}


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def id_key(text):
    """중복 검사용 8바이트 해시(메모리 절약)."""
    return int.from_bytes(hashlib.blake2b(str(text).encode(), digest_size=8).digest(), "big")


def featurize_batch(batch):
    """[(id, smiles, scaffold)] -> [(id, feats|None, status|None, scaffold)]  (워커에서 실행)"""
    out = []
    for cid, smi, scaf in batch:
        if smi is None or smi != smi or smi == "":
            out.append((cid, None, "error_missing_smiles", scaf))
            continue
        mol = Chem.MolFromSmiles(smi)
        if mol is None:
            out.append((cid, None, "error_parse", scaf))
            continue
        try:
            feats = (
                Descriptors.MolWt(mol),
                Crippen.MolLogP(mol),
                float(Lipinski.NumHDonors(mol)),
                float(Lipinski.NumHAcceptors(mol)),
                Descriptors.TPSA(mol),
                float(rdMolDescriptors.CalcNumRotatableBonds(mol)),
            )
        except Exception:
            out.append((cid, None, "error_descriptor", scaf))
            continue
        out.append((cid, feats, None, scaf))
    return out


def batch_stream(csv_path, chunk_size, batch_size, limit, cols, state):
    """CSV 를 청크로 읽어 워커용 소배치를 흘려보낸다. 부가 정보는 state 에 누적."""
    usecols = [c for c in cols if c]
    seen = 0
    for chunk in pd.read_csv(csv_path, chunksize=chunk_size, usecols=usecols,
                             dtype=str, keep_default_na=False, na_values=[""]):
        if limit and seen >= limit:
            break
        if limit and seen + len(chunk) > limit:
            chunk = chunk.iloc[: limit - seen]
        seen += len(chunk)

        id_col, smi_col, rep_col, scaf_col = cols
        ids = chunk[id_col].tolist()
        smis = chunk[smi_col].tolist()
        reps = chunk[rep_col].tolist() if rep_col else [None] * len(chunk)
        scafs = chunk[scaf_col].tolist() if scaf_col else [None] * len(chunk)

        state["n_input"] += len(chunk)
        for s in scafs:
            if s is not None and s == s:
                state["scaf_in"].add(id_key(s))

        pending = []
        for cid, smi, rep, scaf in zip(ids, smis, reps, scafs):
            if rep_col is not None and str(rep).strip().lower() in ("false", "0", "no", "f"):
                state["skipped"].append(cid)
                continue
            pending.append((cid, smi, scaf))

        for i in range(0, len(pending), batch_size):
            yield pending[i : i + batch_size]


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=f"{home}/dl-final/experiment/stage1/candidates_final.csv")
    ap.add_argument("--model", default=f"{home}/dl-final/experiment/stage2/model_solubility.joblib")
    ap.add_argument("--outdir", default=f"{home}/dl-final/experiment/stage2")
    ap.add_argument("--threshold", type=float, default=-4.0, help="예측 logS 유지 기준 (기본 -4.0)")
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--chunk-size", type=int, default=100_000, help="CSV 읽기 청크 행 수")
    ap.add_argument("--batch-size", type=int, default=2_000, help="워커 1회 처리 행 수")
    ap.add_argument("--limit", type=int, default=0, help="앞쪽 N행만 처리 (소규모 확인용)")
    ap.add_argument("--no-input-hash", action="store_true", help="입력 파일 sha256 생략")
    args = ap.parse_args()

    in_path = os.path.expanduser(args.input)
    model_path = os.path.expanduser(args.model)
    outdir = os.path.expanduser(args.outdir)
    os.makedirs(outdir, exist_ok=True)

    for p, label in ((in_path, "입력 후보 파일"), (model_path, "학습된 모델")):
        if not os.path.exists(p):
            raise SystemExit(f"[중단] {label}이 없습니다: {p}")

    t0 = time.time()
    started = datetime.now(timezone.utc).isoformat()

    bundle = joblib.load(model_path)
    model = bundle["pipeline"]
    if bundle.get("feature_names") != FEATURE_NAMES:
        raise SystemExit(f"[중단] 모델의 특성 순서가 다릅니다: {bundle.get('feature_names')}")

    header = pd.read_csv(in_path, nrows=0).columns.tolist()
    id_col = "id" if "id" in header else header[0]
    smi_col = "smiles" if "smiles" in header else None
    if smi_col is None:
        raise SystemExit(f"[중단] smiles 컬럼이 없습니다. 실제 컬럼: {header}")
    rep_col = "is_representative" if "is_representative" in header else None
    scaf_col = "scaffold" if "scaffold" in header else None
    cols = (id_col, smi_col, rep_col, scaf_col)

    state = {"n_input": 0, "skipped": [], "scaf_in": set()}

    sol_path = os.path.join(outdir, "solubility.csv")
    kept_path = os.path.join(outdir, "candidates_stage2.csv")
    status_counts = {s: 0 for s in STATUS_ORDER}
    id_keys = set()
    dup_ids = []
    preds_kept = []
    scaf_kept = set()

    fh_sol = open(sol_path, "w", newline="", encoding="utf-8")
    w_sol = csv.writer(fh_sol)
    w_sol.writerow(["id", "pred_logs", "verdict", "status"])
    fh_keep = open(kept_path, "w", newline="", encoding="utf-8")
    w_keep = csv.writer(fh_keep)
    w_keep.writerow(["id", "pred_logs", "scaffold"])

    def emit(cid, pred, status):
        if id_key(cid) in id_keys:
            dup_ids.append(cid)
        id_keys.add(id_key(cid))
        status_counts[status] += 1
        w_sol.writerow([cid, "" if pred is None else f"{pred:.4f}", STATUS_VERDICT[status], status])

    print(f"[입력] {in_path}")
    print(f"[모델] {model_path}")
    print(f"[기준] 예측 logS >= {args.threshold}  ·  워커 {args.jobs}개")

    stream = batch_stream(in_path, args.chunk_size, args.batch_size, args.limit, cols, state)
    n_done = 0
    with Pool(processes=args.jobs) as pool:
        for results in pool.imap(featurize_batch, stream, chunksize=1):
            ok_ids, ok_feats, ok_scafs = [], [], []
            for cid, feats, status, scaf in results:
                if status is not None:
                    emit(cid, None, status)
                else:
                    ok_ids.append(cid)
                    ok_feats.append(feats)
                    ok_scafs.append(scaf)
            if ok_ids:
                preds = model.predict(np.asarray(ok_feats, dtype=float))
                for cid, pred, scaf in zip(ok_ids, preds, ok_scafs):
                    pred = float(pred)
                    if pred >= args.threshold:
                        emit(cid, pred, "kept_soluble")
                        preds_kept.append(pred)
                        w_keep.writerow([cid, f"{pred:.4f}", "" if scaf is None else scaf])
                        if scaf is not None and scaf == scaf:
                            scaf_kept.add(id_key(scaf))
                    else:
                        emit(cid, pred, "dropped_insoluble")
            n_done += len(results)
            # 대표가 아니라 건너뛴 행을 그때그때 비워 준다
            while state["skipped"]:
                emit(state["skipped"].pop(), None, "skipped_not_representative")
            if n_done % 100_000 < args.batch_size:
                el = time.time() - t0
                print(f"  진행 {n_done:,}행  경과 {el/60:.1f}분  "
                      f"유지 {status_counts['kept_soluble']:,}")

    while state["skipped"]:
        emit(state["skipped"].pop(), None, "skipped_not_representative")

    fh_sol.close()
    fh_keep.close()

    # ---------------- 검산 ----------------
    n_input = state["n_input"]
    total_status = sum(status_counts.values())
    n_unique = len(id_keys)
    problems = []
    if total_status != n_input:
        problems.append(f"status 집계 합계 {total_status:,} != 입력 행 수 {n_input:,}")
    if n_unique != n_input:
        problems.append(f"고유 ID {n_unique:,} != 입력 행 수 {n_input:,} (중복 {len(dup_ids)}건)")

    n_kept = status_counts["kept_soluble"]
    n_dropped = status_counts["dropped_insoluble"]
    n_skipped = status_counts["skipped_not_representative"]
    n_failed = sum(status_counts[s] for s in STATUS_ORDER if STATUS_VERDICT[s] == "fail")
    n_scored = n_kept + n_dropped

    # ---------------- 표 저장 ----------------
    rows = [
        ("입력 후보(1단계 최종)", n_input, "", "stage1/candidates_final.csv"),
        ("골격 대표만 사용", n_input - n_skipped, -n_skipped if n_skipped else "",
         "is_representative == False 제외" if rep_col else "대표 컬럼 없음 → 전체 사용"),
        ("특성 6개 계산 성공", n_scored, -n_failed if n_failed else "",
         "RDKit 파싱·특성 계산 실패 제외"),
        (f"예측 logS >= {args.threshold} 유지", n_kept, -n_dropped if n_dropped else "",
         "용해도 회귀 MLP(32·16)"),
    ]
    with open(os.path.join(outdir, "stage_counts.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["step", "count", "delta", "note"])
        w.writerows(rows)

    with open(os.path.join(outdir, "status_summary.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["status", "verdict", "count"])
        for s in STATUS_ORDER:
            w.writerow([s, STATUS_VERDICT[s], status_counts[s]])
        w.writerow(["TOTAL", "", total_status])

    train_report = {}
    trp = os.path.join(outdir, "train_report.json")
    if os.path.exists(trp):
        with open(trp, encoding="utf-8") as fh:
            train_report = json.load(fh)

    run_config = {
        "stage": "2 · 용해도 회귀 판정 (자료 13·14장)",
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "input_file": in_path,
        "input_sha256": None if args.no_input_hash else sha256_file(in_path),
        "input_rows_read": n_input,
        "limit_applied": args.limit or None,
        "model_file": model_path,
        "model_sha256": sha256_file(model_path),
        "model_summary": train_report.get("model"),
        "prediction": {
            "features": FEATURE_NAMES,
            "feature_source": train_report.get("feature_source"),
            "output": "예측 logS = log10(mol/L), 클수록 잘 녹는다고 예측",
        },
        "decision_rule": {
            "threshold": args.threshold,
            "rule": f"예측 logS >= {args.threshold} 이면 유지, 미달이면 제외",
            "representative_rule": (
                "1단계 골격 그룹 대표(최대 3개)만 사용 — 대표 선택은 Ro5 위반 수 적은 순 → ID 사전순"
                if rep_col else "입력 전체 사용(대표 컬럼 없음)"
            ),
            "sampling_rule": "sha256(ID) 정규화 점수 < 1.0 (1단계에서 전체 사용, 난수 시드 없음)",
        },
        "confidence": {
            "metric": "MAE (평가셋 평균 절대오차)",
            "value": (train_report.get("evaluation") or {}).get("mae_mean"),
            "unit": "log10(mol/L)",
            "evaluation_scheme": (train_report.get("evaluation") or {}).get("scheme"),
            "scaffold_split_rule": (train_report.get("evaluation") or {}).get("fold_rule"),
            "note": "임계값 경계 근처(약 -4 ± MAE)의 판정은 불확실하다.",
        },
        "counts": {
            "input": n_input,
            "skipped_not_representative": n_skipped,
            "failed": n_failed,
            "scored": n_scored,
            "kept": n_kept,
            "dropped_insoluble": n_dropped,
            "unique_scaffolds_input": len(state["scaf_in"]) if scaf_col else None,
            "unique_scaffolds_kept": len(scaf_kept) if scaf_col else None,
        },
        "status_counts": status_counts,
        "pred_logs_summary_kept": (
            {
                "min": round(float(np.min(preds_kept)), 4),
                "median": round(float(np.median(preds_kept)), 4),
                "max": round(float(np.max(preds_kept)), 4),
            } if preds_kept else None
        ),
        "verification": {
            "status_sum_equals_input": total_status == n_input,
            "unique_ids_equals_input": n_unique == n_input,
            "duplicate_id_examples": dup_ids[:10],
            "problems": problems,
        },
        "runtime": {
            "jobs": args.jobs,
            "chunk_size": args.chunk_size,
            "batch_size": args.batch_size,
            "random_seed": "사용하지 않음 (추론에 난수 없음, 폴드 배정은 골격 해시)",
            "platform": platform.platform(),
            "python": platform.python_version(),
            "rdkit": rdkit.__version__,
            "sklearn": sklearn.__version__,
        },
        "outputs": {
            "solubility_csv": sol_path,
            "candidates_stage2_csv": kept_path,
            "stage_counts_csv": os.path.join(outdir, "stage_counts.csv"),
            "status_summary_csv": os.path.join(outdir, "status_summary.csv"),
        },
        "invalid_previous_files": [
            "data/counts.csv (이전 실행 기록, Ro5 수치 오류 — 기준값으로 쓰지 않음)",
            "data/solubility.csv (이전 실행 결과, 입력 후보군 변경으로 무효)",
        ],
    }
    with open(os.path.join(outdir, "run_config.json"), "w", encoding="utf-8") as fh:
        json.dump(run_config, fh, ensure_ascii=False, indent=2)

    # ---------------- 화면 요약 ----------------
    print()
    print("단계별 후보 수")
    for step, count, delta, note in rows:
        d = f"  ({delta:+,})" if isinstance(delta, int) else ""
        print(f"  {step:<28} {count:>12,}{d}")
    print()
    print("status 집계")
    for s in STATUS_ORDER:
        print(f"  {s:<28} {status_counts[s]:>12,}")
    print(f"  {'합계':<28} {total_status:>12,}   (입력 {n_input:,})")
    mae = (train_report.get("evaluation") or {}).get("mae_mean")
    if mae is not None:
        print(f"\n신뢰도 MAE = {mae:.3f} log10(mol/L) · 골격 그룹 분리 평가")
    print(f"경과 {(time.time()-t0)/60:.1f}분")

    if problems:
        print("\n[검산 실패]", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        sys.exit(1)
    print("\n[검산 통과] 화합물 1개당 status 1개 · status 합계 == 입력 수 · 중복 ID 0")


if __name__ == "__main__":
    main()
