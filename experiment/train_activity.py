#!/usr/bin/env python3
"""
타겟 활성 모델 학습 (자료 13장 ② 타겟 활성)

입력 : data/activity/activity_<label>_<type>.csv  (fetch_activity.py 산출물, status==kept)
모델 : chemprop D-MPNN  (분자 그래프 -> 메시지 패싱 GNN -> 회귀)
출력 : 예측 pIC50 (큰 값 = 높은 활성 방향)
평가 : Bemis-Murcko 골격 그룹 분리. fold = sha256(scaffold) % 5
         fold 0 = 평가셋, fold 1 = 검증셋, fold 2·3·4 = 학습셋
       같은 골격이 학습/검증/평가에 걸쳐 들어가지 않는지 직접 검증(assert)

재현성:
  - 난수 시드를 임의로 고정하지 않는다.
  - 폴드 배정   : sha256(scaffold)
  - 가중치 초기화: sha256(정렬된 학습 SMILES) 에서 유도한 값
  두 값 모두 train_report.json 에 기록한다.

실행 (ADMET 용 venv 의 파이썬을 쓴다 — chemprop 이 거기 있다):
  .venv-admet/bin/python experiment/train_activity.py --epochs 40
"""

import argparse
import hashlib
import json
import math
import os
import platform
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

N_FOLDS = 5


def sha256_text(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--activity",
                    default=f"{home}/dl-final/data/activity/activity_ache_ic50_with_scaffold.csv",
                    help="add_scaffold.py 가 만든 scaffold 컬럼 포함 파일을 권장")
    ap.add_argument("--scaffold-column", default="scaffold",
                    help="이 컬럼이 있으면 골격을 다시 계산하지 않고 그대로 쓴다")
    ap.add_argument("--outdir", default=f"{home}/dl-final/experiment/stage4")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--label", default="pIC50", help="보고서에 쓸 출력 이름")
    ap.add_argument("--test-fold", type=int, default=0)
    ap.add_argument("--val-fold", type=int, default=1)
    args = ap.parse_args()

    act_path = os.path.expanduser(args.activity)
    outdir = os.path.expanduser(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    if not os.path.exists(act_path):
        raise SystemExit(f"[중단] 활성 데이터가 없습니다: {act_path}\n"
                         f"  먼저 fetch_activity.py 를 실행하세요.")

    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()

    os.environ.setdefault("OMP_NUM_THREADS", str(max(1, args.jobs)))
    import torch
    torch.set_num_threads(max(1, args.jobs))
    from lightning import pytorch as pl
    import chemprop
    from chemprop import data as cpdata, featurizers, models, nn
    from rdkit import Chem, RDLogger
    from rdkit.Chem.Scaffolds import MurckoScaffold
    RDLogger.DisableLog("rdApp.*")

    # ---------- 데이터 ----------
    df = pd.read_csv(act_path)
    n_rows = len(df)
    if "status" in df.columns:
        df = df[df["status"] == "kept"].copy()
    y_col = "p_value" if "p_value" in df.columns else None
    smi_col = "canonical_smiles" if "canonical_smiles" in df.columns else None
    if y_col is None or smi_col is None:
        raise SystemExit(f"[중단] 컬럼을 찾을 수 없습니다. 실제: {list(df.columns)}")

    use_column = args.scaffold_column in df.columns
    if use_column:
        print(f"[골격] '{args.scaffold_column}' 컬럼을 사용합니다 "
              f"(계산 환경: add_scaffold.py / conda RDKit)")
    else:
        print(f"[골격] '{args.scaffold_column}' 컬럼이 없어 이 환경의 RDKit 으로 계산합니다.")

    # 골격 추출: 실패를 조용히 빈 문자열로 넘기면 모든 분자가 같은 폴드로 몰린다.
    # 1차 경로가 실패하면 2차 경로를 쓰고, 그 사실과 원인을 기록한다.
    scaffold_errors = {"primary": 0, "fallback_used": 0, "both_failed": 0}
    first_error = {"primary": None, "fallback": None}

    def murcko_scaffold(mol):
        try:
            return MurckoScaffold.MurckoScaffoldSmiles(mol=mol), "primary"
        except Exception as exc:
            scaffold_errors["primary"] += 1
            if first_error["primary"] is None:
                first_error["primary"] = f"{type(exc).__name__}: {exc}"
        try:
            core = MurckoScaffold.GetScaffoldForMol(mol)
            scaffold_errors["fallback_used"] += 1
            return Chem.MolToSmiles(core), "fallback"
        except Exception as exc:
            scaffold_errors["both_failed"] += 1
            if first_error["fallback"] is None:
                first_error["fallback"] = f"{type(exc).__name__}: {exc}"
            return None, "failed"

    mols, ys, scaffolds, smis = [], [], [], []
    n_parse_fail = 0
    n_scaffold_fail = 0
    col_vals = df[args.scaffold_column].tolist() if use_column else [None] * len(df)
    for smi, y, scaf_col in zip(df[smi_col], df[y_col], col_vals):
        mol = Chem.MolFromSmiles(str(smi))
        if mol is None or pd.isna(y):
            n_parse_fail += 1
            continue
        if use_column:
            scaf = "" if (scaf_col is None or scaf_col != scaf_col) else str(scaf_col)
        else:
            scaf, _how = murcko_scaffold(mol)
        if scaf is None:
            n_scaffold_fail += 1
            continue
        mols.append(mol)
        ys.append(float(y))
        scaffolds.append(scaf)
        smis.append(str(smi))
    n_used = len(ys)
    print(f"[데이터] 파일 {n_rows}행 · kept {len(df)} · 사용 {n_used} "
          f"(파싱실패 {n_parse_fail}, 골격실패 {n_scaffold_fail})")
    if scaffold_errors["primary"]:
        print(f"[골격] 1차 경로(MurckoScaffoldSmiles) 실패 {scaffold_errors['primary']}건 → "
              f"2차 경로(GetScaffoldForMol) 사용 {scaffold_errors['fallback_used']}건")
        print(f"       1차 실패 원인: {first_error['primary']}")
    if first_error["fallback"]:
        print(f"[골격] 2차 경로도 실패한 경우가 있습니다: {first_error['fallback']}")

    # 골격이 하나로 뭉치면 그룹 분리 평가가 성립하지 않는다. 조용히 넘기지 않고 중단한다.
    n_uniq = len(set(scaffolds))
    n_empty = sum(1 for s in scaffolds if s == "")
    print(f"[골격] 고유 {n_uniq:,}개 · 빈 골격(고리 없음) {n_empty:,}개")
    if n_used and n_uniq <= max(2, n_used // 500):
        raise SystemExit(
            f"[중단] 고유 골격이 {n_uniq}개뿐입니다 (분자 {n_used}개). 골격 추출이 제대로 되지 않았습니다.\n"
            f"  1차 실패 원인: {first_error['primary']}\n"
            f"  2차 실패 원인: {first_error['fallback']}\n"
            f"  이 환경의 RDKit 이 골격을 못 뽑는 경우입니다. conda 파이썬으로 먼저 실행하세요:\n"
            f"    python3 experiment/add_scaffold.py\n"
            f"  그러면 scaffold 컬럼이 붙은 파일이 생기고, 이 스크립트가 그 컬럼을 그대로 씁니다.\n"
            f"  RDKit 직접 점검: "
            f"python -c \"from rdkit.Chem.Scaffolds import MurckoScaffold; from rdkit import Chem; "
            f"print(MurckoScaffold.MurckoScaffoldSmiles(mol=Chem.MolFromSmiles('CC(=O)Oc1ccccc1C(=O)O')))\""
        )

    folds = np.array([int(sha256_text(s), 16) % N_FOLDS for s in scaffolds])
    if args.test_fold == args.val_fold:
        raise SystemExit("[중단] --test-fold 와 --val-fold 는 달라야 합니다.")
    idx_test = np.where(folds == args.test_fold)[0]
    idx_val = np.where(folds == args.val_fold)[0]
    idx_train = np.where((folds != args.test_fold) & (folds != args.val_fold))[0]
    sizes = {f: int((folds == f).sum()) for f in range(N_FOLDS)}
    for idx, name in ((idx_train, "학습"), (idx_val, "검증"), (idx_test, "평가")):
        if len(idx) == 0:
            raise SystemExit(
                f"[중단] {name}셋이 0개입니다. 폴드별 분자 수: {sizes}\n"
                f"  골격 수가 적어 일부 폴드가 비었습니다. "
                f"--test-fold / --val-fold 로 비어 있지 않은 폴드를 지정하세요."
            )
    for a, b, na, nb in ((idx_train, idx_test, "학습", "평가"),
                         (idx_train, idx_val, "학습", "검증"),
                         (idx_val, idx_test, "검증", "평가")):
        sa = {scaffolds[i] for i in a}
        sb = {scaffolds[i] for i in b}
        assert not (sa & sb), f"{na}/{nb} 사이 골격 누출"
    print(f"[분할] 학습 {len(idx_train)} · 검증 {len(idx_val)} · 평가 {len(idx_test)}  "
          f"(고유 골격 {len(set(scaffolds))})")

    init_state = int(sha256_text("|".join(sorted(smis[i] for i in idx_train))), 16) % (2**31 - 1)
    torch.manual_seed(init_state)

    def make_dps(idx):
        return [cpdata.MoleculeDatapoint(mol=mols[i], y=np.array([ys[i]])) for i in idx]

    featurizer = featurizers.SimpleMoleculeMolGraphFeaturizer()
    train_ds = cpdata.MoleculeDataset(make_dps(idx_train), featurizer)
    scaler = train_ds.normalize_targets()
    val_ds = cpdata.MoleculeDataset(make_dps(idx_val), featurizer)
    val_ds.normalize_targets(scaler)
    test_ds = cpdata.MoleculeDataset(make_dps(idx_test), featurizer)

    train_loader = cpdata.build_dataloader(train_ds, batch_size=args.batch_size,
                                           num_workers=0, shuffle=True)
    val_loader = cpdata.build_dataloader(val_ds, batch_size=args.batch_size,
                                         num_workers=0, shuffle=False)
    test_loader = cpdata.build_dataloader(test_ds, batch_size=args.batch_size,
                                          num_workers=0, shuffle=False)

    # ---------- 모델 ----------
    mp = nn.BondMessagePassing()
    agg = nn.MeanAggregation()
    output_transform = nn.UnscaleTransform.from_standard_scaler(scaler)
    ffn = nn.RegressionFFN(output_transform=output_transform)
    model = models.MPNN(mp, agg, ffn, batch_norm=True,
                        metrics=[nn.metrics.MAE(), nn.metrics.RMSE(), nn.metrics.R2Score()])

    trainer = pl.Trainer(
        max_epochs=args.epochs,
        accelerator="cpu",
        devices=1,
        logger=False,
        enable_checkpointing=False,
        enable_progress_bar=True,
        deterministic=True,
    )
    trainer.fit(model, train_loader, val_loader)

    # ---------- 평가 ----------
    preds = torch.cat(trainer.predict(model=model, dataloaders=test_loader)).squeeze().numpy()
    y_true = np.array([ys[i] for i in idx_test])
    mae = float(np.mean(np.abs(preds - y_true)))
    rmse = float(np.sqrt(np.mean((preds - y_true) ** 2)))
    ss_res = float(np.sum((y_true - preds) ** 2))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    # 순위 상관 (활성 순위를 보는 용도라 함께 기록)
    rank_t = pd.Series(y_true).rank().to_numpy()
    rank_p = pd.Series(preds).rank().to_numpy()
    spearman = float(np.corrcoef(rank_t, rank_p)[0, 1])

    print(f"\n[평가] 골격 분리 평가셋 n={len(y_true)}")
    print(f"  MAE  {mae:.3f}   RMSE {rmse:.3f}   R2 {r2:.3f}   Spearman {spearman:.3f}"
          f"   단위: p{args.label.replace('p','')} (log 스케일)")

    ckpt = os.path.join(outdir, "model_activity.ckpt")
    trainer.save_checkpoint(ckpt)

    pred_csv = os.path.join(outdir, "test_predictions.csv")
    pd.DataFrame({
        "smiles": [smis[i] for i in idx_test],
        "scaffold": [scaffolds[i] for i in idx_test],
        "measured": y_true,
        "predicted": preds,
    }).to_csv(pred_csv, index=False)

    report = {
        "stage": "타겟 활성 모델 학습 (자료 13장 ②)",
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "activity_file": act_path,
        "activity_sha256": sha256_file(act_path),
        "n_rows_file": n_rows,
        "n_used": n_used,
        "n_parse_fail": n_parse_fail,
        "n_scaffold_fail": n_scaffold_fail,
        "output": {
            "name": args.label,
            "meaning": "예측 pIC50. 큰 값 = 높은 활성 방향",
            "unit": "log 스케일 (pIC50 = 9 - log10(IC50[nM]))",
        },
        "model": {
            "type": "chemprop D-MPNN (분자 그래프 메시지 패싱 GNN)",
            "chemprop_version": getattr(chemprop, "__version__", "unknown"),
            "torch_version": torch.__version__,
            "message_passing": "BondMessagePassing (기본 하이퍼파라미터)",
            "aggregation": "MeanAggregation",
            "predictor": "RegressionFFN",
            "batch_norm": True,
            "epochs": args.epochs,
            "batch_size": args.batch_size,
            "target_scaling": "학습셋 기준 StandardScaler, 출력에서 역변환",
            "weight_init_derivation": "int(sha256(정렬된 학습 SMILES)) % (2**31-1)",
            "weight_init_value": init_state,
            "note": "공개 체크포인트가 아니라 같은 단백질·같은 측정 조건 데이터로 직접 학습했다 "
                    "(13장: 동일 단백질·측정 조건에 맞춘 모델 필요)",
        },
        "evaluation": {
            "scheme": f"골격 그룹 분리 (fold {args.test_fold} 평가 / fold {args.val_fold} 검증 / 나머지 학습)",
            "fold_sizes": sizes,
            "fold_rule": "fold = int(sha256(scaffold_smiles), 16) % 5",
            "leakage_check": "학습/검증/평가 사이 골격 집합 교집합 0 확인(assert)",
            "n_train": int(len(idx_train)),
            "n_val": int(len(idx_val)),
            "n_test": int(len(idx_test)),
            "n_unique_scaffolds": n_uniq,
            "n_empty_scaffolds": n_empty,
            "scaffold_extraction": {
                "source": ("CSV 컬럼 (add_scaffold.py · conda RDKit, 1단계와 동일 정의)"
                           if use_column else "이 환경의 RDKit 에서 직접 계산"),
                "primary": "MurckoScaffold.MurckoScaffoldSmiles(mol=...)",
                "fallback": "MurckoScaffold.GetScaffoldForMol -> MolToSmiles",
                "primary_failures": scaffold_errors["primary"],
                "fallback_used": scaffold_errors["fallback_used"],
                "both_failed": scaffold_errors["both_failed"],
                "first_primary_error": first_error["primary"],
            },
            "MAE": round(mae, 4),
            "RMSE": round(rmse, 4),
            "R2": round(r2, 4),
            "Spearman": round(spearman, 4),
            "note": "경계 근처 판정은 불확실하다. MAE 만큼의 오차를 전제로 임계값을 읽어야 한다.",
        },
        "outputs": {"checkpoint": ckpt, "test_predictions": pred_csv},
        "versions": {"python": platform.python_version(), "platform": platform.platform()},
    }
    rpt = os.path.join(outdir, "train_report.json")
    with open(rpt, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"\n[저장] {ckpt}")
    print(f"[저장] {pred_csv}")
    print(f"[저장] {rpt}")


if __name__ == "__main__":
    main()
