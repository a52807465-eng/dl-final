#!/usr/bin/env python3
"""
4단계 · 타겟 활성 판정 (자료 13장 ② 타겟 활성)

입력 : 3단계 ADMET 통과 ID (stage3/admet.csv 의 kept_admet) + SMILES 원본
처리 : 분자 그래프 -> chemprop D-MPNN 체크포인트 -> 예측 pIC50
판정 : 예측 pIC50 >= THRESHOLD (기본 6.0 = IC50 1 uM) 이면 유지
출력 : stage4/activity.csv, candidates_stage4.csv, stage_counts.csv,
       status_summary.csv, run_config.json

검산 구조 (앞 단계와 동일)
  - 화합물 1개당 최종 status 1개, 집계 합계 == 입력 수 (불일치 시 exit 1)
  - 단계별 수·status 집계는 activity.csv 전체 기준 (--resume 로 나눠 돌려도 동일)

실행:
  .venv-admet/bin/python experiment/screen_stage4.py --jobs 7
"""

import os
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import argparse
import csv
import hashlib
import json
import platform
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

STATUS_ORDER = ["kept_active", "dropped_inactive", "error_missing_smiles", "error_parse"]
STATUS_VERDICT = {
    "kept_active": "keep",
    "dropped_inactive": "drop",
    "error_missing_smiles": "fail",
    "error_parse": "fail",
}


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=f"{home}/dl-final/experiment/stage3/admet.csv",
                    help="3단계 결과 CSV. status==kept_admet 인 행만 사용")
    ap.add_argument("--ids-status", default="kept_admet",
                    help="--ids 에서 고를 status 값 (빈 문자열이면 전체 사용)")
    ap.add_argument("--smiles-source", default=f"{home}/dl-final/experiment/stage1/candidates_final.csv")
    ap.add_argument("--checkpoint", default=f"{home}/dl-final/experiment/stage4/model_activity.ckpt")
    ap.add_argument("--outdir", default=f"{home}/dl-final/experiment/stage4")
    ap.add_argument("--threshold", type=float, default=6.0,
                    help="예측 pIC50 유지 기준 (기본 6.0 = IC50 1 uM)")
    ap.add_argument("--batch-size", type=int, default=256)
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--training-ids",
                    default=f"{home}/dl-final/data/activity/activity_ache_ic50_with_scaffold.csv",
                    help="활성 모델 학습에 쓴 분자 목록. 후보와 겹치는지 셈해 기록한다")
    args = ap.parse_args()

    ids_path = os.path.expanduser(args.ids)
    src_path = os.path.expanduser(args.smiles_source)
    ckpt_path = os.path.expanduser(args.checkpoint)
    outdir = os.path.expanduser(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    for p, label in ((ids_path, "3단계 결과"), (src_path, "SMILES 원본"), (ckpt_path, "활성 모델 체크포인트")):
        if not os.path.exists(p):
            raise SystemExit(f"[중단] {label} 파일이 없습니다: {p}")

    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()

    os.environ.setdefault("OMP_NUM_THREADS", str(max(1, args.jobs)))
    import torch
    torch.set_num_threads(max(1, args.jobs))
    from lightning import pytorch as pl
    import chemprop
    from chemprop import data as cpdata, featurizers, models
    from rdkit import Chem, RDLogger
    RDLogger.DisableLog("rdApp.*")

    # ---------- 대상 ID ----------
    want = []
    with open(ids_path, newline="", encoding="utf-8") as fh:
        rdr = csv.DictReader(fh)
        for row in rdr:
            if args.ids_status and row.get("status") != args.ids_status:
                continue
            cid = row.get("id") or row.get("molecule_chembl_id")
            if cid:
                want.append(cid)
    if args.limit:
        want = want[: args.limit]
    want_set = set(want)
    n_input = len(want)
    print(f"[입력] {n_input:,}개 ID  ({os.path.basename(ids_path)}, status={args.ids_status or '전체'})")
    if n_input == 0:
        raise SystemExit("[중단] 대상 ID 가 0개입니다. --ids-status 값을 확인하세요.")

    out_csv = os.path.join(outdir, "activity.csv")
    done = set()
    if args.resume and os.path.exists(out_csv):
        with open(out_csv, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                done.add(row["id"])
        print(f"[이어서] 이미 저장된 {len(done):,}개는 건너뜁니다.")

    # ---------- SMILES ----------
    smiles_of = {}
    for chunk in pd.read_csv(src_path, chunksize=200_000, usecols=["id", "smiles"],
                             dtype=str, keep_default_na=False, na_values=[""]):
        hit = chunk[chunk["id"].isin(want_set)]
        for cid, smi in zip(hit["id"], hit["smiles"]):
            smiles_of[cid] = smi
    missing = [c for c in want if c not in smiles_of]
    print(f"[SMILES] 확보 {len(smiles_of):,} / 결측 {len(missing):,}")

    # 후보 라이브러리(ChEMBL)와 활성 학습셋(ChEMBL)이 같은 출처라 분자가 겹칠 수 있다.
    # 겹친 분자의 예측값은 일반화가 아니라 학습 데이터의 암기이므로 따로 셈해 기록한다.
    train_ids = set()
    tid_path = os.path.expanduser(args.training_ids)
    if os.path.exists(tid_path):
        tdf = pd.read_csv(tid_path, usecols=lambda c: c in ("molecule_chembl_id", "status"))
        if "status" in tdf.columns:
            tdf = tdf[tdf["status"] == "kept"]
        if "molecule_chembl_id" in tdf.columns:
            train_ids = set(tdf["molecule_chembl_id"].astype(str))
        print(f"[학습셋] 활성 모델 학습 분자 {len(train_ids):,}개 목록을 읽었습니다.")
    else:
        print(f"[학습셋] 목록 파일이 없어 겹침 검사를 건너뜁니다: {tid_path}", file=sys.stderr)
    n_overlap_input = len(want_set & train_ids)
    if train_ids:
        print(f"[겹침] 입력 후보 중 학습셋에 있는 분자 {n_overlap_input:,}개 "
              f"({100.0 * n_overlap_input / max(1, n_input):.2f}%)")

    new_file = not (args.resume and os.path.exists(out_csv))
    fh_out = open(out_csv, "w" if new_file else "a", newline="", encoding="utf-8")
    w_out = csv.writer(fh_out)
    if new_file:
        w_out.writerow(["id", "pred_pic50", "verdict", "status", "in_training_set"])
    keep_csv = os.path.join(outdir, "candidates_stage4.csv")
    fh_keep = open(keep_csv, "w" if new_file else "a", newline="", encoding="utf-8")
    w_keep = csv.writer(fh_keep)
    if new_file:
        w_keep.writerow(["id", "smiles", "pred_pic50", "in_training_set"])

    this_run = {}

    def emit(cid, pred, status):
        this_run[status] = this_run.get(status, 0) + 1
        w_out.writerow([cid, "" if pred is None else f"{pred:.4f}",
                        STATUS_VERDICT[status], status,
                        "True" if cid in train_ids else "False"])

    for cid in missing:
        emit(cid, None, "error_missing_smiles")

    todo = [c for c in want if c in smiles_of and c not in done]
    print(f"[처리 대상] {len(todo):,}개  ·  배치 {args.batch_size}  ·  스레드 {args.jobs}")

    model = models.MPNN.load_from_checkpoint(ckpt_path, map_location="cpu")
    model.eval()
    featurizer = featurizers.SimpleMoleculeMolGraphFeaturizer()
    trainer = pl.Trainer(accelerator="cpu", devices=1, logger=False,
                         enable_checkpointing=False, enable_progress_bar=False)

    n_done = 0
    t_pred0 = time.time()
    CHUNK = max(args.batch_size, 2000)
    for i in range(0, len(todo), CHUNK):
        part = todo[i : i + CHUNK]
        ok_ids, dps = [], []
        for cid in part:
            mol = Chem.MolFromSmiles(smiles_of[cid])
            if mol is None:
                emit(cid, None, "error_parse")
                continue
            ok_ids.append(cid)
            dps.append(cpdata.MoleculeDatapoint(mol=mol, y=None))
        if ok_ids:
            ds = cpdata.MoleculeDataset(dps, featurizer)
            loader = cpdata.build_dataloader(ds, batch_size=args.batch_size,
                                             num_workers=0, shuffle=False)
            with torch.inference_mode():
                out = trainer.predict(model=model, dataloaders=loader)
            preds = torch.cat(out).squeeze(-1).numpy().reshape(-1)
            for cid, pred in zip(ok_ids, preds):
                pred = float(pred)
                if pred >= args.threshold:
                    emit(cid, pred, "kept_active")
                    w_keep.writerow([cid, smiles_of[cid], f"{pred:.4f}",
                                     "True" if cid in train_ids else "False"])
                else:
                    emit(cid, pred, "dropped_inactive")
        fh_out.flush()
        fh_keep.flush()
        n_done += len(part)
        rate = n_done / max(1e-9, time.time() - t_pred0)
        eta = (len(todo) - n_done) / rate / 60 if rate > 0 else float("nan")
        print(f"  진행 {n_done:,}/{len(todo):,}  {rate:.1f}분자/초  남은 예상 {eta:.1f}분  "
              f"유지 {this_run.get('kept_active', 0):,}", flush=True)

    fh_out.close()
    fh_keep.close()

    # ---------- 검산: activity.csv 전체 기준 ----------
    final_counts, seen, file_dups = {}, set(), 0
    preds_kept = []
    n_kept_in_train = 0
    n_kept_unseen = 0
    with open(out_csv, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            cid = row["id"]
            if cid in seen:
                file_dups += 1
                continue
            seen.add(cid)
            final_counts[row["status"]] = final_counts.get(row["status"], 0) + 1
            if row["status"] == "kept_active" and row["pred_pic50"]:
                preds_kept.append(float(row["pred_pic50"]))
                if row.get("in_training_set") == "True":
                    n_kept_in_train += 1
                else:
                    n_kept_unseen += 1

    total = sum(final_counts.values())
    problems = []
    if total != n_input:
        problems.append(f"activity.csv 고유 ID {total:,} != 입력 수 {n_input:,}")
    if file_dups:
        problems.append(f"activity.csv 에 중복 기록 {file_dups}건 (파일을 지우고 재실행 권장)")
    not_in_file = want_set - seen
    if not_in_file:
        problems.append(f"입력에 있으나 출력에 없는 ID {len(not_in_file):,}개")

    n_kept = final_counts.get("kept_active", 0)
    n_drop = final_counts.get("dropped_inactive", 0)
    n_err = sum(v for k, v in final_counts.items() if k.startswith("error"))

    train_report = {}
    trp = os.path.join(outdir, "train_report.json")
    if os.path.exists(trp):
        with open(trp, encoding="utf-8") as fh:
            train_report = json.load(fh)

    counts_rows = [
        ("입력(3단계 통과)", n_input, "", os.path.basename(ids_path)),
        ("SMILES 확보", n_input - len(missing), -len(missing) if missing else "", "원본 조회"),
        ("활성 예측 성공", n_kept + n_drop, -n_err if n_err else "", "chemprop D-MPNN"),
        (f"예측 pIC50 >= {args.threshold} 유지", n_kept, -n_drop if n_drop else "", "활성 임계값"),
    ]
    with open(os.path.join(outdir, "stage_counts.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["step", "count", "delta", "note"])
        w.writerows(counts_rows)
    with open(os.path.join(outdir, "status_summary.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["status", "verdict", "count"])
        for s in STATUS_ORDER:
            w.writerow([s, STATUS_VERDICT[s], final_counts.get(s, 0)])
        w.writerow(["TOTAL", "", total])

    ev = train_report.get("evaluation") or {}
    run_config = {
        "stage": "4 · 타겟 활성 판정 (자료 13장 ②)",
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "input_ids_file": ids_path,
        "input_ids_status_filter": args.ids_status,
        "input_ids_sha256": sha256_file(ids_path),
        "smiles_source": src_path,
        "checkpoint": ckpt_path,
        "checkpoint_sha256": sha256_file(ckpt_path),
        "model_summary": train_report.get("model"),
        "prediction": {
            "input": "후보 분자 그래프 (SMILES -> RDKit Mol -> chemprop MolGraph)",
            "output": "예측 pIC50",
            "reading": "큰 값 = 높은 활성 방향",
            "unit": "log 스케일 (pIC50 = 9 - log10(IC50[nM]))",
        },
        "decision_rule": {
            "threshold": args.threshold,
            "rule": f"예측 pIC50 >= {args.threshold} 이면 유지",
            "threshold_meaning": f"IC50 {10 ** (9 - args.threshold):.3g} nM 에 해당",
        },
        "confidence": {
            "MAE": ev.get("MAE"),
            "RMSE": ev.get("RMSE"),
            "R2": ev.get("R2"),
            "Spearman": ev.get("Spearman"),
            "evaluation_scheme": ev.get("scheme"),
            "n_test": ev.get("n_test"),
            "note": f"임계값 {args.threshold} ± MAE 구간의 판정은 불확실하다. "
                    f"예측 pIC50 은 실험 결합력이 아니다.",
        },
        "counts": {
            "input": n_input, "smiles_missing": len(missing),
            "predicted": n_kept + n_drop, "kept": n_kept,
            "dropped": n_drop, "errors": n_err,
        },
        "training_set_overlap": {
            "training_ids_file": tid_path if train_ids else None,
            "n_training_molecules": len(train_ids),
            "n_input_also_in_training": n_overlap_input,
            "n_kept_also_in_training": n_kept_in_train,
            "n_kept_not_in_training": n_kept_unseen,
            "why_it_matters": "후보 라이브러리와 활성 학습셋이 모두 ChEMBL 37 이라 분자가 겹칠 수 있다. "
                              "겹친 분자의 예측 pIC50 은 일반화 성능이 아니라 학습 데이터 암기에 가깝다. "
                              "최종 후보를 고를 때는 in_training_set=False 쪽을 우선 보는 것이 안전하다.",
        },
        "status_counts_cumulative": final_counts,
        "status_counts_this_run": this_run,
        "pred_pic50_summary_kept": (
            {"min": round(min(preds_kept), 4),
             "median": round(float(np.median(preds_kept)), 4),
             "max": round(max(preds_kept), 4)} if preds_kept else None
        ),
        "verification": {
            "unique_ids_in_output": total,
            "status_sum_equals_input": total == n_input,
            "duplicate_rows_in_output": file_dups,
            "ids_missing_from_output": len(not_in_file),
            "problems": problems,
        },
        "runtime": {
            "jobs": args.jobs, "batch_size": args.batch_size,
            "molecules_per_sec": round(n_done / max(1e-9, time.time() - t_pred0), 2),
            "chemprop": getattr(chemprop, "__version__", "unknown"),
            "torch": torch.__version__,
            "platform": platform.platform(),
            "random_seed": "추론에 난수 없음",
        },
        "outputs": {"activity_csv": out_csv, "candidates_stage4_csv": keep_csv},
        "scale_note": "13장: 다른 척도의 값은 더하지 않는다. logS·ADMET 확률·pIC50 을 "
                      "합산하지 않고 순차 필터로 적용했다.",
    }
    with open(os.path.join(outdir, "run_config.json"), "w", encoding="utf-8") as fh:
        json.dump(run_config, fh, ensure_ascii=False, indent=2)

    print()
    print("단계별 후보 수")
    for step, count, delta, _ in counts_rows:
        d = f"  ({delta:+,})" if isinstance(delta, int) else ""
        print(f"  {step:<28} {count:>10,}{d}")
    print("\nstatus 집계 (activity.csv 전체 기준)")
    for s in STATUS_ORDER:
        print(f"  {s:<28} {final_counts.get(s, 0):>10,}")
    print(f"  {'합계':<28} {total:>10,}   (입력 {n_input:,})")
    if ev.get("MAE") is not None:
        print(f"\n신뢰도 MAE {ev['MAE']} · R2 {ev.get('R2')} · Spearman {ev.get('Spearman')} "
              f"(골격 분리 평가 n={ev.get('n_test')})")
    if preds_kept:
        print(f"유지된 후보 예측 pIC50 {min(preds_kept):.2f} ~ {max(preds_kept):.2f} "
              f"(중앙값 {float(np.median(preds_kept)):.2f})")
    if train_ids:
        print(f"유지된 후보 중 학습셋에 있던 분자 {n_kept_in_train:,}개 · "
              f"학습에 쓰지 않은 분자 {n_kept_unseen:,}개")
    print(f"\n경과 {(time.time()-t0)/60:.1f}분")
    if problems:
        print("\n[검산 실패]", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        sys.exit(1)
    print("\n[검산 통과] 화합물 1개당 status 1개 · 합계 == 입력 수 · 중복 ID 0")


if __name__ == "__main__":
    main()
