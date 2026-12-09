#!/usr/bin/env python3
"""
용해도 회귀 모델 학습 (자료 13·14장)

입력 : ESOL 측정값 CSV (delaney-processed.csv)
특성 : SMILES -> 분자 특성 6개 (RDKit)
모델 : 은닉층 32·16 MLP 회귀
평가 : Bemis-Murcko 골격 그룹 분리 5-fold (같은 골격이 학습/평가에 함께 들어가지 않음)
출력 : 예측 logS = log10(mol/L), 평가셋 MAE

재현성:
  - 난수 시드를 임의로 고정하지 않는다.
  - 폴드 배정   : sha256(scaffold) % N_FOLDS
  - MLP 초기화  : sha256(정렬된 SMILES 전체)에서 유도한 값 (데이터가 같으면 항상 같음)
  두 값 모두 run_config.json / train_report.json 에 기록한다.

사용:
  python3 train_solubility.py \
      --esol ~/dl-final/data/delaney-processed.csv \
      --outdir ~/dl-final/experiment/stage2
"""

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import rdkit
from rdkit import Chem, RDLogger
from rdkit.Chem import Crippen, Descriptors, Lipinski, rdMolDescriptors
from rdkit.Chem.Scaffolds import MurckoScaffold

import sklearn
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error, r2_score
import joblib

RDLogger.DisableLog("rdApp.*")

# ----- 고정 규칙 (보고서에 그대로 옮길 수 있게 한 곳에 모아 둔다) -----
FEATURE_NAMES = [
    "mw",       # Descriptors.MolWt
    "logp",     # Crippen.MolLogP
    "hbd",      # Lipinski.NumHDonors
    "hba",      # Lipinski.NumHAcceptors
    "tpsa",     # Descriptors.TPSA
    "rotb",     # rdMolDescriptors.CalcNumRotatableBonds
]
HIDDEN_LAYER_SIZES = (32, 16)
N_FOLDS = 5
MAX_ITER = 3000
TARGET_COL_EXACT = "measured log solubility in mols per litre"
SMILES_COL_EXACT = "smiles"
SCAFFOLD_RULE = "Bemis-Murcko (MurckoScaffold.MurckoScaffoldSmiles, canonical SMILES)"
FOLD_RULE = "fold = int(sha256(scaffold_smiles), 16) % 5  (고리 없는 분자는 scaffold='' 로 동일 그룹)"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def featurize(smiles: str):
    """SMILES -> (특성 6개, scaffold). 실패하면 (None, 실패이유)."""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None, "parse_fail"
    try:
        feats = [
            Descriptors.MolWt(mol),
            Crippen.MolLogP(mol),
            Lipinski.NumHDonors(mol),
            Lipinski.NumHAcceptors(mol),
            Descriptors.TPSA(mol),
            rdMolDescriptors.CalcNumRotatableBonds(mol),
        ]
    except Exception:
        return None, "descriptor_fail"
    try:
        scaffold = MurckoScaffold.MurckoScaffoldSmiles(mol=mol)
    except Exception:
        scaffold = ""
    return feats, scaffold


def resolve_column(df, exact, keyword, label):
    if exact in df.columns:
        return exact
    hits = [c for c in df.columns if keyword in c.lower()]
    if len(hits) == 1:
        print(f"[경고] {label} 컬럼명이 달라 '{hits[0]}' 를 사용합니다.", file=sys.stderr)
        return hits[0]
    raise SystemExit(
        f"[중단] {label} 컬럼을 찾을 수 없습니다. 기대: '{exact}' / 실제 컬럼: {list(df.columns)}"
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--esol", default=os.path.expanduser("~/dl-final/data/delaney-processed.csv"))
    ap.add_argument("--outdir", default=os.path.expanduser("~/dl-final/experiment/stage2"))
    args = ap.parse_args()

    esol_path = os.path.expanduser(args.esol)
    outdir = os.path.expanduser(args.outdir)
    os.makedirs(outdir, exist_ok=True)

    t0 = time.time()
    started = datetime.now(timezone.utc).isoformat()

    if not os.path.exists(esol_path):
        raise SystemExit(f"[중단] ESOL 파일이 없습니다: {esol_path}")

    df = pd.read_csv(esol_path)
    n_rows = len(df)
    smiles_col = resolve_column(df, SMILES_COL_EXACT, "smiles", "SMILES")
    target_col = resolve_column(df, TARGET_COL_EXACT, "measured", "측정 logS")

    # ---------- 특성 계산 ----------
    X, y, scaffolds, used_idx = [], [], [], []
    fail_parse = fail_desc = fail_target = 0
    smi_series = df[smiles_col]
    tgt_series = df[target_col]
    for i in range(n_rows):
        smi = smi_series.iat[i]
        tgt = tgt_series.iat[i]
        if pd.isna(smi) or pd.isna(tgt):
            fail_target += 1
            continue
        feats, scaf = featurize(str(smi))
        if feats is None:
            if scaf == "parse_fail":
                fail_parse += 1
            else:
                fail_desc += 1
            continue
        X.append(feats)
        y.append(float(tgt))
        scaffolds.append(scaf)
        used_idx.append(i)

    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    n_used = len(y)
    assert n_used + fail_parse + fail_desc + fail_target == n_rows, "학습 데이터 집계 불일치"
    print(f"[학습 데이터] 전체 {n_rows} / 사용 {n_used} "
          f"(파싱실패 {fail_parse}, 특성실패 {fail_desc}, 결측 {fail_target})")

    # ---------- 폴드 배정: 골격 해시 ----------
    folds = np.array([int(sha256_text(s), 16) % N_FOLDS for s in scaffolds], dtype=int)
    uniq_scaffolds = len(set(scaffolds))
    # 폴드 사이에 공유된 골격이 없는지 직접 검증
    for f in range(N_FOLDS):
        in_f = {s for s, k in zip(scaffolds, folds) if k == f}
        out_f = {s for s, k in zip(scaffolds, folds) if k != f}
        assert not (in_f & out_f), f"fold {f} 에 골격 누출 발생"

    # ---------- MLP 초기화 값: 데이터에서 유도 ----------
    data_digest = sha256_text("|".join(sorted(str(smi_series.iat[i]) for i in used_idx)))
    init_state = int(data_digest, 16) % (2**31 - 1)

    def make_model():
        return Pipeline([
            ("scale", StandardScaler()),
            ("mlp", MLPRegressor(
                hidden_layer_sizes=HIDDEN_LAYER_SIZES,
                activation="relu",
                solver="adam",
                learning_rate_init=1e-3,
                max_iter=MAX_ITER,
                random_state=init_state,
                early_stopping=False,
                shuffle=True,
            )),
        ])

    # ---------- 골격 그룹 분리 교차검증 ----------
    fold_rows = []
    for f in range(N_FOLDS):
        te = folds == f
        tr = ~te
        if te.sum() == 0 or tr.sum() == 0:
            continue
        m = make_model()
        m.fit(X[tr], y[tr])
        pred = m.predict(X[te])
        fold_rows.append({
            "fold": f,
            "n_train": int(tr.sum()),
            "n_test": int(te.sum()),
            "n_test_scaffolds": len({s for s, k in zip(scaffolds, folds) if k == f}),
            "mae": float(mean_absolute_error(y[te], pred)),
            "rmse": float(np.sqrt(np.mean((y[te] - pred) ** 2))),
            "r2": float(r2_score(y[te], pred)),
        })
        print(f"  fold {f}: n_test={te.sum():5d}  MAE={fold_rows[-1]['mae']:.3f}  R2={fold_rows[-1]['r2']:.3f}")

    mae_mean = float(np.mean([r["mae"] for r in fold_rows]))
    mae_std = float(np.std([r["mae"] for r in fold_rows]))
    print(f"[평가] 골격 분리 {N_FOLDS}-fold MAE = {mae_mean:.3f} (±{mae_std:.3f})  단위: log10(mol/L)")

    # ---------- 최종 모델: 전체 데이터로 재학습 ----------
    final = make_model()
    final.fit(X, y)
    model_path = os.path.join(outdir, "model_solubility.joblib")
    joblib.dump({"pipeline": final, "feature_names": FEATURE_NAMES}, model_path)

    report = {
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "esol_file": esol_path,
        "esol_sha256": sha256_file(esol_path),
        "esol_rows": n_rows,
        "smiles_column": smiles_col,
        "target_column": target_col,
        "target_unit": "logS = log10(mol/L)",
        "n_used": n_used,
        "n_failed_parse": fail_parse,
        "n_failed_descriptor": fail_desc,
        "n_missing_value": fail_target,
        "feature_names": FEATURE_NAMES,
        "feature_source": {
            "mw": "RDKit Descriptors.MolWt",
            "logp": "RDKit Crippen.MolLogP",
            "hbd": "RDKit Lipinski.NumHDonors",
            "hba": "RDKit Lipinski.NumHAcceptors",
            "tpsa": "RDKit Descriptors.TPSA",
            "rotb": "RDKit rdMolDescriptors.CalcNumRotatableBonds",
        },
        "model": {
            "type": "sklearn.neural_network.MLPRegressor (StandardScaler 전처리)",
            "hidden_layer_sizes": list(HIDDEN_LAYER_SIZES),
            "activation": "relu",
            "solver": "adam",
            "max_iter": MAX_ITER,
            "random_state_derivation": "int(sha256(정렬된 학습 SMILES)) % (2**31-1)",
            "random_state_value": init_state,
        },
        "evaluation": {
            "scheme": f"골격 그룹 분리 {N_FOLDS}-fold",
            "scaffold_rule": SCAFFOLD_RULE,
            "fold_rule": FOLD_RULE,
            "n_unique_scaffolds": uniq_scaffolds,
            "leakage_check": "폴드별 골격 집합 교집합 0 확인(assert)",
            "mae_mean": round(mae_mean, 4),
            "mae_std": round(mae_std, 4),
            "folds": fold_rows,
        },
        "model_file": model_path,
        "model_sha256": sha256_file(model_path),
        "versions": {
            "python": platform.python_version(),
            "rdkit": rdkit.__version__,
            "sklearn": sklearn.__version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
    }
    rpt_path = os.path.join(outdir, "train_report.json")
    with open(rpt_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    pd.DataFrame(fold_rows).to_csv(os.path.join(outdir, "train_folds.csv"), index=False)

    print(f"[저장] {model_path}")
    print(f"[저장] {rpt_path}")
    print(f"[저장] {os.path.join(outdir, 'train_folds.csv')}")


if __name__ == "__main__":
    main()
