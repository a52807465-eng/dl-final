#!/usr/bin/env python3
"""
3단계 · ADMET 분류 판정 (자료 13장 ③ ADMET 분류)

입력 : 2단계 통과 ID 목록 + SMILES 원본(1단계 CSV)
처리 : SMILES -> ADMET-AI (chemprop 앙상블) -> endpoint별 양성 확률
판정 : endpoint마다 '양성이 유해인지 흡수됨인지' 확인한 뒤 방향별 임계값 적용
출력 : stage3/admet.csv, stage_counts.csv, status_summary.csv, run_config.json,
       model_card_admet.json  (endpoint별 task_type·단위·성능·근거 URL)

판정 규칙 (알츠하이머 · 중추신경계 타깃 기준, --rules 로 변경 가능)
  BBB_Martins      >= 0.5   양성 = 혈액뇌장벽 투과  -> 필요하므로 유지 조건
  HIA_Hou          >= 0.5   양성 = 장 흡수됨        -> 경구 투여 전제
  hERG             <  0.5   양성 = hERG 차단(유해)
  DILI             <  0.5   양성 = 간손상(유해)
  AMES             <  0.5   양성 = 돌연변이원(유해)
  (ClinTox·Carcinogens 등 AUPRC 낮은 endpoint 는 판정에 쓰지 않고 참고용으로만 저장)

검산 구조 (1·2단계와 동일)
  - 화합물 1개당 최종 status 1개, status 집계 합계 == 입력 수 (불일치 시 exit 1)
  - 중복 ID 0개
  - 중단 후 --resume 으로 이어서 실행 가능 (이미 처리한 ID 는 건너뛰고 집계에 포함)

사용:
  python3 experiment/screen_stage3.py --limit 500          # 먼저 속도 측정
  python3 experiment/screen_stage3.py --jobs 7             # 전체
  python3 experiment/screen_stage3.py --jobs 7 --resume     # 중단 지점부터
"""

import os

# macOS(conda)에서 torch·rdkit 등이 각자 OpenMP 런타임을 들고 와 충돌하면
#   OMP: Error #15: Initializing libomp.dylib, but found libomp.dylib already initialized
# 로 즉시 abort 한다. 아래 설정은 공식적으로 "unsafe" 로 표시된 우회책이라,
# 결과가 조용히 달라지지 않는지 --jobs 1 과 --jobs N 의 출력을 비교해 확인해야 한다
# (README 및 run_config.json 의 omp_workaround 항목 참고).
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import argparse
import csv
import hashlib
import json
import platform
import sys
import time
from datetime import datetime, timezone

import pandas as pd

# 판정에 쓰는 규칙: (endpoint, 비교방향, 임계값, 양성의 의미)
DEFAULT_RULES = [
    ("BBB_Martins", ">=", 0.5, "양성 = 혈액뇌장벽 투과 (중추신경계 타깃이라 필요)"),
    ("HIA_Hou", ">=", 0.5, "양성 = 사람 장 흡수됨 (경구 투여 전제)"),
    ("hERG", "<", 0.5, "양성 = hERG 차단 (심독성 위험)"),
    ("DILI", "<", 0.5, "양성 = 약물유발 간손상"),
    ("AMES", "<", 0.5, "양성 = 돌연변이원성"),
]
# 판정에는 쓰지 않고 함께 저장만 하는 참고 endpoint
REFERENCE_ENDPOINTS = [
    "ClinTox", "Carcinogens_Lagunin", "Bioavailability_Ma",
    "Pgp_Broccatelli", "CYP3A4_Veith", "CYP2D6_Veith", "QED",
]


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def parse_rules(text):
    """'BBB_Martins>=0.5,hERG<0.3' 형태를 규칙 목록으로."""
    rules = []
    for part in [p.strip() for p in text.split(",") if p.strip()]:
        for op in (">=", "<=", ">", "<"):
            if op in part:
                ep, thr = part.split(op, 1)
                rules.append((ep.strip(), op, float(thr), "사용자 지정"))
                break
        else:
            raise SystemExit(f"[중단] 규칙을 해석할 수 없습니다: {part}")
    return rules


def rule_ok(value, op, thr):
    if value != value:          # NaN
        return None
    if op == ">=":
        return value >= thr
    if op == ">":
        return value > thr
    if op == "<=":
        return value <= thr
    return value < thr


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=f"{home}/dl-final/experiment/stage2/candidates_stage2.csv",
                    help="2단계 통과 후보 CSV (id 컬럼 사용)")
    ap.add_argument("--smiles-source", default=f"{home}/dl-final/experiment/stage1/candidates_final.csv",
                    help="id -> smiles 를 가져올 원본 CSV")
    ap.add_argument("--outdir", default=f"{home}/dl-final/experiment/stage3")
    ap.add_argument("--rules", default="", help="예: 'BBB_Martins>=0.5,hERG<0.3' (비우면 기본 규칙)")
    ap.add_argument("--batch-size", type=int, default=2000, help="ADMET-AI 1회 예측 분자 수")
    ap.add_argument("--jobs", type=int, default=7, help="torch 스레드 수")
    ap.add_argument("--limit", type=int, default=0, help="앞쪽 N개만 처리 (속도 측정용)")
    ap.add_argument("--resume", action="store_true", help="이미 저장된 ID 는 건너뛰고 이어서 실행")
    args = ap.parse_args()

    ids_path = os.path.expanduser(args.ids)
    src_path = os.path.expanduser(args.smiles_source)
    outdir = os.path.expanduser(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    for p, label in ((ids_path, "2단계 통과 후보"), (src_path, "SMILES 원본")):
        if not os.path.exists(p):
            raise SystemExit(f"[중단] {label} 파일이 없습니다: {p}")

    rules = parse_rules(args.rules) if args.rules else DEFAULT_RULES
    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()

    # 스레드 수는 torch 를 불러오기 전에 환경변수로도 고정한다(OpenMP 충돌 완화).
    os.environ.setdefault("OMP_NUM_THREADS", str(max(1, args.jobs)))
    os.environ.setdefault("MKL_NUM_THREADS", str(max(1, args.jobs)))
    import torch
    torch.set_num_threads(max(1, args.jobs))
    from admet_ai import ADMETModel
    from admet_ai import constants as C
    import admet_ai

    meta = pd.read_csv(C.DEFAULT_ADMET_PATH)
    meta_by_id = {r["id"]: r for _, r in meta.iterrows()}
    for ep, _, _, _ in rules:
        if ep not in meta_by_id:
            raise SystemExit(f"[중단] ADMET-AI 에 없는 endpoint: {ep}\n"
                             f"  사용 가능: {sorted(meta_by_id)[:20]} ...")
        if meta_by_id[ep]["task_type"] != "classification":
            print(f"[경고] {ep} 는 회귀 endpoint 입니다(확률이 아님). 임계값 의미를 확인하세요.",
                  file=sys.stderr)

    # ---------- 대상 ID 읽기 ----------
    want = []
    with open(ids_path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            cid = row.get("id") or row.get("molecule_chembl_id")
            if cid:
                want.append(cid)
    if args.limit:
        want = want[: args.limit]
    want_set = set(want)
    n_input = len(want)
    print(f"[입력] {n_input:,}개 ID  ({ids_path})")

    out_csv = os.path.join(outdir, "admet.csv")
    done = set()
    if args.resume and os.path.exists(out_csv):
        with open(out_csv, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                done.add(row["id"])
        print(f"[이어서] 이미 저장된 {len(done):,}개는 건너뜁니다.")

    # ---------- SMILES 수집 ----------
    smiles_of = {}
    for chunk in pd.read_csv(src_path, chunksize=200_000, usecols=["id", "smiles"],
                             dtype=str, keep_default_na=False, na_values=[""]):
        hit = chunk[chunk["id"].isin(want_set)]
        for cid, smi in zip(hit["id"], hit["smiles"]):
            smiles_of[cid] = smi
    missing = [c for c in want if c not in smiles_of]
    print(f"[SMILES] 확보 {len(smiles_of):,} / 결측 {len(missing):,}")

    # ---------- 출력 준비 ----------
    decision_eps = [r[0] for r in rules]
    ref_eps = [e for e in REFERENCE_ENDPOINTS if e in meta_by_id]
    header = ["id", "status", "verdict", "failed_rule"] + decision_eps + ref_eps
    new_file = not (args.resume and os.path.exists(out_csv))
    fh_out = open(out_csv, "a" if not new_file else "w", newline="", encoding="utf-8")
    w_out = csv.writer(fh_out)
    if new_file:
        w_out.writerow(header)

    status_counts = {}
    id_keys = set()
    dup_ids = []

    def bump(status):
        status_counts[status] = status_counts.get(status, 0) + 1

    def emit(cid, status, failed_rule, values):
        k = hashlib.blake2b(cid.encode(), digest_size=8).digest()
        if k in id_keys:
            dup_ids.append(cid)
        id_keys.add(k)
        bump(status)
        verdict = "keep" if status == "kept_admet" else ("fail" if status.startswith("error") else "drop")
        row = [cid, status, verdict, failed_rule or ""]
        for ep in decision_eps + ref_eps:
            v = values.get(ep) if values else None
            row.append("" if v is None or v != v else f"{float(v):.4f}")
        w_out.writerow(row)

    for cid in missing:
        emit(cid, "error_missing_smiles", "", None)
    for cid in (done & want_set):
        bump("already_done_previous_run")

    todo = [c for c in want if c in smiles_of and c not in done]
    print(f"[처리 대상] {len(todo):,}개  ·  배치 {args.batch_size}  ·  torch 스레드 {args.jobs}")

    model = ADMETModel()
    n_done = 0
    t_pred0 = time.time()
    for i in range(0, len(todo), args.batch_size):
        batch = todo[i : i + args.batch_size]
        smis = [smiles_of[c] for c in batch]
        preds = model.predict(smiles=smis)
        if isinstance(preds, pd.Series):
            preds = preds.to_frame().T
        preds = preds.reset_index(drop=True)
        for j, cid in enumerate(batch):
            vals = {ep: preds[ep].iloc[j] for ep in decision_eps + ref_eps if ep in preds.columns}
            failed = None
            for ep, op, thr, _ in rules:
                ok = rule_ok(vals.get(ep, float("nan")), op, thr)
                if ok is None:
                    failed = f"{ep}:no_value"
                    break
                if not ok:
                    failed = f"{ep}{op}{thr}"
                    break
            if failed and failed.endswith(":no_value"):
                emit(cid, "error_no_prediction", failed, vals)
            elif failed:
                emit(cid, "dropped_admet", failed, vals)
            else:
                emit(cid, "kept_admet", "", vals)
        fh_out.flush()
        n_done += len(batch)
        rate = n_done / max(1e-9, time.time() - t_pred0)
        eta = (len(todo) - n_done) / rate / 60 if rate > 0 else float("nan")
        print(f"  진행 {n_done:,}/{len(todo):,}  {rate:.1f}분자/초  남은 예상 {eta:.1f}분  "
              f"유지 {status_counts.get('kept_admet', 0):,}", flush=True)

    fh_out.close()

    # ---------- 검산: admet.csv 를 기준으로 누적 집계 ----------
    # (--resume 로 나눠 실행해도 보고서에 쓸 숫자는 항상 파일 전체 기준이어야 한다)
    final_counts = {}
    rule_hits = {}
    seen_ids = set()
    file_dups = 0
    with open(out_csv, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            cid = row["id"]
            if cid in seen_ids:
                file_dups += 1
                continue
            seen_ids.add(cid)
            st = row["status"]
            final_counts[st] = final_counts.get(st, 0) + 1
            if st == "dropped_admet" and row["failed_rule"]:
                rule_hits[row["failed_rule"]] = rule_hits.get(row["failed_rule"], 0) + 1

    total_status = sum(final_counts.values())
    problems = []
    if total_status != n_input:
        problems.append(f"admet.csv 의 고유 ID {total_status:,} != 입력 수 {n_input:,}")
    if dup_ids:
        problems.append(f"이번 실행 중복 ID {len(dup_ids)}건 (예: {dup_ids[:5]})")
    if file_dups:
        problems.append(f"admet.csv 에 같은 ID 가 {file_dups}번 중복 기록됨 "
                        f"(--resume 없이 다시 돌리거나 파일을 지우고 재실행)")
    not_in_file = want_set - seen_ids
    if not_in_file:
        problems.append(f"입력에 있으나 admet.csv 에 없는 ID {len(not_in_file):,}개 "
                        f"(예: {sorted(not_in_file)[:5]})")

    n_kept = final_counts.get("kept_admet", 0)
    n_drop = final_counts.get("dropped_admet", 0)
    n_err = sum(v for k, v in final_counts.items() if k.startswith("error"))
    status_counts_this_run = dict(status_counts)
    status_counts = final_counts

    counts_rows = [
        ("입력(2단계 통과)", n_input, "", os.path.basename(ids_path)),
        ("SMILES 확보", n_input - len(missing), -len(missing) if missing else "", "원본에서 조회"),
        ("ADMET 예측 성공", n_kept + n_drop, -n_err if n_err else "", "ADMET-AI 앙상블"),
        ("ADMET 규칙 통과", n_kept, -n_drop if n_drop else "",
         " · ".join(f"{e}{o}{t}" for e, o, t, _ in rules)),
    ]
    with open(os.path.join(outdir, "stage_counts.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["step", "count", "delta", "note"])
        w.writerows(counts_rows)
    with open(os.path.join(outdir, "status_summary.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["status", "count"])
        for k in sorted(status_counts):
            w.writerow([k, status_counts[k]])
        w.writerow(["TOTAL", total_status])

    # ---------- 모델 카드 (13장: 버전·학습 대상·단위·점수 방향) ----------
    def card(ep):
        r = meta_by_id[ep]
        return {
            "endpoint": ep,
            "name": r["name"],
            "category": r["category"],
            "task_type": r["task_type"],
            "units": None if str(r["units"]) in ("-", "nan") else r["units"],
            "training_set_size": None if pd.isna(r["size"]) else int(r["size"]),
            "AUROC": None if pd.isna(r["AUROC"]) else round(float(r["AUROC"]), 4),
            "AUPRC": None if pd.isna(r["AUPRC"]) else round(float(r["AUPRC"]), 4),
            "R2": None if pd.isna(r["R^2"]) else round(float(r["R^2"]), 4),
            "MAE": None if pd.isna(r["MAE"]) else round(float(r["MAE"]), 4),
            "source_url": r["url"],
        }

    model_card = {
        "model": "ADMET-AI (chemprop 앙상블)",
        "admet_ai_version": getattr(admet_ai, "__version__", "unknown"),
        "torch_version": torch.__version__,
        "output_meaning": "분류 endpoint 는 '양성 확률'. 양성이 유해인지 흡수됨인지 endpoint 마다 다르다.",
        "decision_endpoints": [
            {**card(ep), "rule": f"{op} {thr}", "positive_means": note}
            for ep, op, thr, note in rules
        ],
        "reference_only_endpoints": [card(ep) for ep in ref_eps],
        "warning": "AUPRC 가 낮은 endpoint(예: ClinTox, Carcinogens)는 판정 근거로 쓰지 않았다.",
    }
    with open(os.path.join(outdir, "model_card_admet.json"), "w", encoding="utf-8") as fh:
        json.dump(model_card, fh, ensure_ascii=False, indent=2)

    run_config = {
        "stage": "3 · ADMET 분류 판정 (자료 13장 ③)",
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "input_ids_file": ids_path,
        "input_ids_sha256": sha256_file(ids_path),
        "smiles_source": src_path,
        "limit_applied": args.limit or None,
        "resumed": bool(args.resume),
        "decision_rules": [
            {"endpoint": ep, "operator": op, "threshold": thr, "positive_means": note}
            for ep, op, thr, note in rules
        ],
        "rule_order_note": "규칙은 위 순서대로 평가하고 처음 걸린 규칙을 failed_rule 로 기록한다.",
        "counts": {
            "input": n_input,
            "smiles_missing": len(missing),
            "predicted": n_kept + n_drop,
            "kept": n_kept,
            "dropped": n_drop,
            "errors": n_err,
        },
        "status_counts_cumulative": status_counts,
        "status_counts_this_run": status_counts_this_run,
        "counts_basis": "단계별 수·status 집계는 admet.csv 의 고유 ID 전체 기준(이어서 실행해도 동일)",
        "dropped_by_rule": rule_hits,
        "verification": {
            "unique_ids_in_output": total_status,
            "status_sum_equals_input": total_status == n_input,
            "duplicate_rows_in_output": file_dups,
            "ids_missing_from_output": len(not_in_file),
            "problems": problems,
        },
        "omp_workaround": {
            "KMP_DUPLICATE_LIB_OK": os.environ.get("KMP_DUPLICATE_LIB_OK"),
            "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"),
            "reason": "macOS conda 환경의 libomp 중복 초기화(OMP Error #15) 회피",
            "risk": "공식 문서상 unsafe. --jobs 1 과 --jobs N 의 admet.csv 가 같은지 비교해 확인할 것",
        },
        "runtime": {
            "jobs_torch_threads": args.jobs,
            "batch_size": args.batch_size,
            "molecules_per_sec": round(n_done / max(1e-9, time.time() - t_pred0), 2),
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
        "model_card_file": os.path.join(outdir, "model_card_admet.json"),
        "outputs": {"admet_csv": out_csv},
        "scale_note": "13장: 다른 척도의 값은 더하지 않는다. logS·pIC50·ADMET 확률을 하나로 합치지 않고 순차 필터로 적용했다.",
    }
    with open(os.path.join(outdir, "run_config.json"), "w", encoding="utf-8") as fh:
        json.dump(run_config, fh, ensure_ascii=False, indent=2)

    print()
    print("단계별 후보 수")
    for step, count, delta, _ in counts_rows:
        d = f"  ({delta:+,})" if isinstance(delta, int) else ""
        print(f"  {step:<24} {count:>10,}{d}")
    print("\nstatus 집계 (admet.csv 전체 기준)")
    for k in sorted(status_counts):
        print(f"  {k:<28} {status_counts[k]:>10,}")
    print(f"  {'합계':<28} {total_status:>10,}   (입력 {n_input:,})")
    if rule_hits:
        print("\n규칙별 탈락 수")
        for k, v in sorted(rule_hits.items(), key=lambda kv: -kv[1]):
            print(f"  {k:<28} {v:>10,}")
    print(f"\n경과 {(time.time()-t0)/60:.1f}분")
    if problems:
        print("\n[검산 실패]", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        sys.exit(1)
    print("\n[검산 통과] 화합물 1개당 status 1개 · 합계 == 입력 수 · 중복 ID 0")


if __name__ == "__main__":
    main()
