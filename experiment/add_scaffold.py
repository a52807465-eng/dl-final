#!/usr/bin/env python3
"""
활성 데이터에 Bemis-Murcko 골격 컬럼을 추가한다.

venv 의 pip RDKit 2026.09.2 는 Chem.MurckoDecompose 가 'bad any cast' 로 깨져 있어
골격을 뽑지 못한다. 골격은 1단계와 같은 conda RDKit 으로 계산해 컬럼으로 넘기고,
학습(chemprop)은 venv 에서 수행한다. 골격 정의가 1단계와 같아지는 이점도 있다.

실행 (conda base 파이썬 — venv 아님):
  python3 experiment/add_scaffold.py
"""

import argparse
import hashlib
import json
import os
import sys

import pandas as pd
import rdkit
from rdkit import Chem, RDLogger
from rdkit.Chem.Scaffolds import MurckoScaffold

RDLogger.DisableLog("rdApp.*")


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--activity", default=f"{home}/dl-final/data/activity/activity_ache_ic50.csv")
    ap.add_argument("--out", default="", help="기본값: 입력 파일명에 _with_scaffold 를 붙인다")
    ap.add_argument("--smiles-column", default="canonical_smiles")
    args = ap.parse_args()

    src = os.path.expanduser(args.activity)
    if not os.path.exists(src):
        raise SystemExit(f"[중단] 파일이 없습니다: {src}")
    out = os.path.expanduser(args.out) if args.out else \
        src.replace(".csv", "_with_scaffold.csv")

    # 이 환경의 RDKit 이 골격을 뽑을 수 있는지 먼저 확인한다 (조용한 실패 방지)
    probe = MurckoScaffold.MurckoScaffoldSmiles(mol=Chem.MolFromSmiles("CC(=O)Oc1ccccc1C(=O)O"))
    if probe != "c1ccccc1":
        raise SystemExit(f"[중단] 골격 추출 점검 실패: 아스피린 골격이 'c1ccccc1' 이 아니라 '{probe}'")
    print(f"[점검] RDKit {rdkit.__version__} · 골격 추출 정상 (아스피린 → {probe})")

    df = pd.read_csv(src)
    if args.smiles_column not in df.columns:
        raise SystemExit(f"[중단] '{args.smiles_column}' 컬럼이 없습니다. 실제: {list(df.columns)}")

    scaffolds, n_fail, n_empty = [], 0, 0
    for smi in df[args.smiles_column]:
        mol = Chem.MolFromSmiles(str(smi))
        if mol is None:
            scaffolds.append("")
            n_fail += 1
            continue
        try:
            scaf = MurckoScaffold.MurckoScaffoldSmiles(mol=mol)
        except Exception as exc:
            raise SystemExit(f"[중단] 골격 추출 실패: {type(exc).__name__}: {exc}\n"
                             f"  SMILES: {smi}")
        if scaf == "":
            n_empty += 1
        scaffolds.append(scaf)

    df["scaffold"] = scaffolds
    df.to_csv(out, index=False)

    uniq = len({s for s in scaffolds if s != ""})
    folds = {}
    for s in scaffolds:
        f = int(hashlib.sha256(s.encode()).hexdigest(), 16) % 5
        folds[f] = folds.get(f, 0) + 1
    print(f"[결과] {len(df):,}행 · 고유 골격 {uniq:,}개 · 빈 골격(고리 없음) {n_empty:,}개 "
          f"· SMILES 파싱 실패 {n_fail:,}개")
    print(f"[폴드] sha256(scaffold) % 5 분포: {dict(sorted(folds.items()))}")
    print(f"[저장] {out}")
    if uniq < 10:
        print("[주의] 고유 골격이 너무 적습니다. 입력 파일을 확인하세요.", file=sys.stderr)


if __name__ == "__main__":
    main()
