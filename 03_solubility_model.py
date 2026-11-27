#!/usr/bin/env python3
"""
단계 4-1: 용해도 회귀 (ESOL 학습 -> 후보 logS 예측 -> logS >= -4 유지)

입력  SMILES -> 분자 특성 6개 -> MLP(은닉층 32, 16)
출력  예측 logS = log10(mol/L), 클수록 잘 녹는다
평가  scaffold 그룹을 나눠 평가, MAE 보고

RDKit과 PyTorch를 같은 프로세스에서 쓰면 macOS에서 OpenMP 충돌로 죽는다.
그래서 ESOL 특성 추출(RDKit)은 자식 프로세스에서 먼저 끝내고 npz로 넘긴다.
후보 예측은 audit 단계에서 계산해 둔 6개 열을 그대로 쓰므로 RDKit이 필요 없다.

사용법:
    python 03_solubility_model.py data/candidates.csv data/solubility.csv data/counts.csv
"""
import argparse
import csv
import os
import subprocess
import sys
import urllib.request
from collections import defaultdict

import numpy as np
import pandas as pd

ESOL_URL = ("https://deepchemdata.s3-us-west-1.amazonaws.com/"
            "datasets/delaney-processed.csv")
TARGET_COL = "measured log solubility in mols per litre"
FEATURES = ["mw", "logp", "tpsa", "rotb", "hbd", "hba"]
SEED = 42


# ---------------------------------------------------------------- 자식 프로세스
def run_featurize(esol_path, cache_path):
    """RDKit만 쓰는 단계. 부모 프로세스는 RDKit을 import하지 않는다."""
    from rdkit import Chem, RDLogger
    from rdkit.Chem import Crippen, Descriptors, Lipinski, rdMolDescriptors
    from rdkit.Chem.Scaffolds import MurckoScaffold

    RDLogger.DisableLog("rdApp.*")
    esol = pd.read_csv(esol_path)

    rows, targets, scaffolds, dropped = [], [], [], 0
    for smi, value in zip(esol["smiles"], esol[TARGET_COL]):
        mol = Chem.MolFromSmiles(smi)
        if mol is None:
            dropped += 1
            continue
        rows.append([
            Descriptors.MolWt(mol),
            Crippen.MolLogP(mol),
            rdMolDescriptors.CalcTPSA(mol),
            Lipinski.NumRotatableBonds(mol),
            Lipinski.NumHDonors(mol),
            Lipinski.NumHAcceptors(mol),
        ])
        targets.append(float(value))
        try:
            scaffolds.append(MurckoScaffold.MurckoScaffoldSmiles(mol=mol))
        except Exception:
            scaffolds.append("")

    np.savez(cache_path,
             x=np.array(rows, dtype=np.float64),
             y=np.array(targets, dtype=np.float64),
             scaffolds=np.array(scaffolds, dtype=object),
             dropped=np.array([dropped]))
    print(f"ESOL 분자 {len(targets):,}개 특성 추출 완료 (파싱 실패 {dropped}개)")


# ---------------------------------------------------------------- 학습·예측
def scaffold_split(scaffolds, test_fraction):
    groups = defaultdict(list)
    for index, scaffold in enumerate(scaffolds):
        groups[scaffold].append(index)

    ordered = sorted(groups.values(), key=len, reverse=True)
    n_train = int(round(len(scaffolds) * (1.0 - test_fraction)))

    train_idx, test_idx = [], []
    for group in ordered:
        if len(train_idx) + len(group) <= n_train:
            train_idx.extend(group)
        else:
            test_idx.extend(group)
    return np.array(train_idx), np.array(test_idx), len(groups)


def train_torch(x_train, y_train, epochs):
    import torch
    import torch.nn as nn

    torch.manual_seed(SEED)
    model = nn.Sequential(
        nn.Linear(x_train.shape[1], 32), nn.ReLU(),
        nn.Linear(32, 16), nn.ReLU(),
        nn.Linear(16, 1),
    )
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-2)
    loss_fn = nn.MSELoss()
    xb = torch.tensor(x_train, dtype=torch.float32)
    yb = torch.tensor(y_train, dtype=torch.float32).view(-1, 1)

    model.train()
    for epoch in range(epochs):
        optimizer.zero_grad()
        loss = loss_fn(model(xb), yb)
        loss.backward()
        optimizer.step()
        if (epoch + 1) % 200 == 0:
            print(f"    epoch {epoch + 1}/{epochs}  train MSE {loss.item():.4f}")

    def predict(x):
        model.eval()
        with torch.no_grad():
            return model(torch.tensor(x, dtype=torch.float32)).numpy().ravel()

    return predict, "PyTorch MLP(32, 16)"


def train_sklearn(x_train, y_train, epochs):
    from sklearn.neural_network import MLPRegressor

    model = MLPRegressor(hidden_layer_sizes=(32, 16), max_iter=epochs,
                         random_state=SEED, learning_rate_init=1e-2)
    model.fit(x_train, y_train)
    return model.predict, "scikit-learn MLPRegressor(32, 16)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", nargs="?")
    ap.add_argument("outfile", nargs="?")
    ap.add_argument("countsfile", nargs="?")
    ap.add_argument("--cutoff", type=float, default=-4.0)
    ap.add_argument("--esol", default="data/delaney-processed.csv")
    ap.add_argument("--cache", default="data/esol_features.npz")
    ap.add_argument("--epochs", type=int, default=1000)
    ap.add_argument("--test-fraction", type=float, default=0.2)
    ap.add_argument("--backend", choices=["auto", "torch", "sklearn"],
                    default="auto")
    ap.add_argument("--featurize-only", action="store_true",
                    help="내부용: RDKit 특성 추출만 수행")
    args = ap.parse_args()

    if args.featurize_only:
        run_featurize(args.esol, args.cache)
        return

    for name, value in (("candidates", args.candidates),
                        ("outfile", args.outfile),
                        ("countsfile", args.countsfile)):
        if not value:
            ap.error(f"{name} 경로가 필요합니다.")

    # 1. ESOL 받기
    if not os.path.exists(args.esol):
        os.makedirs(os.path.dirname(args.esol) or ".", exist_ok=True)
        print(f"ESOL 데이터 다운로드 중 -> {args.esol}")
        urllib.request.urlretrieve(ESOL_URL, args.esol)
    else:
        print(f"ESOL 데이터 사용: {args.esol}")

    # 2. RDKit 특성 추출은 자식 프로세스에서 (OpenMP 충돌 회피)
    if not os.path.exists(args.cache):
        print("RDKit 특성 추출을 별도 프로세스에서 실행합니다...")
        result = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--featurize-only",
             "--esol", args.esol, "--cache", args.cache],
            check=False)
        if result.returncode != 0 or not os.path.exists(args.cache):
            print("\nESOL 특성 추출에 실패했습니다.", file=sys.stderr)
            sys.exit(1)
    else:
        print(f"특성 캐시 사용: {args.cache}")

    cache = np.load(args.cache, allow_pickle=True)
    x, y = cache["x"], cache["y"]
    scaffolds = list(cache["scaffolds"])
    print(f"학습 데이터 {len(y):,}개")

    # 3. scaffold 분리 평가
    train_idx, test_idx, n_groups = scaffold_split(scaffolds, args.test_fraction)
    print(f"scaffold 그룹 {n_groups:,}개 -> 학습 {len(train_idx):,} / "
          f"평가 {len(test_idx):,} (scaffold 겹침 없음)")

    mean = x[train_idx].mean(axis=0)
    std = x[train_idx].std(axis=0)
    std[std == 0] = 1.0

    def normalize(arr):
        return (arr - mean) / std

    trainer = train_sklearn
    if args.backend in ("auto", "torch"):
        try:
            import torch  # noqa: F401
            trainer = train_torch
        except ImportError:
            if args.backend == "torch":
                print("PyTorch를 찾을 수 없습니다.", file=sys.stderr)
                sys.exit(1)
            print("PyTorch가 없어 scikit-learn으로 학습합니다.")

    print("\n학습 중...")
    predict, model_name = trainer(normalize(x[train_idx]), y[train_idx],
                                  args.epochs)

    pred_test = predict(normalize(x[test_idx]))
    mae = float(np.mean(np.abs(pred_test - y[test_idx])))
    rmse = float(np.sqrt(np.mean((pred_test - y[test_idx]) ** 2)))
    print(f"\n모델: {model_name}")
    print(f"평가셋 MAE {mae:.3f} logS 단위, RMSE {rmse:.3f}")
    print(f"→ 예측값 {args.cutoff - mae:.2f} ~ {args.cutoff + mae:.2f} 구간의 "
          "후보는 판정이 불확실합니다")

    # 4. 후보 예측
    print(f"\n{args.candidates} 예측 중...")
    kept = total = 0
    with open(args.outfile, "w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["chembl_id", "smiles", "pred_logS", "status",
                         "cutoff", "model", "test_mae"])

        for chunk in pd.read_csv(args.candidates, chunksize=200000,
                                 usecols=["chembl_id", "smiles"] + FEATURES):
            chunk = chunk.dropna(subset=FEATURES)
            preds = predict(normalize(chunk[FEATURES].to_numpy(dtype=np.float64)))
            for cid, smi, value in zip(chunk["chembl_id"], chunk["smiles"], preds):
                total += 1
                status = "pass" if value >= args.cutoff else "fail"
                if status == "pass":
                    kept += 1
                writer.writerow([cid, smi, round(float(value), 4), status,
                                 args.cutoff, model_name, round(mae, 3)])
            print(f"  {total:,}개 예측", file=sys.stderr, flush=True)

    with open(args.countsfile, "a", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["용해도 예측 입력", total])
        writer.writerow([f"용해도 통과 (예측 logS >= {args.cutoff})", kept])

    pct = kept / total * 100 if total else 0
    print(f"\n후보 {total:,}개 중 {kept:,}개 통과 ({pct:.1f}%)")
    print(f"{args.outfile} 저장 (통과·탈락 전부 기록)")


if __name__ == "__main__":
    main()
