#!/usr/bin/env python3
"""
선별된 후보 -> 도킹용 3D SDF

ETKDG로 3D 좌표를 만들고 MMFF94(실패 시 UFF)로 최적화한다.
GNINA에 그대로 --ligand 로 넣을 수 있는 멀티-SDF를 출력한다.

사용법:
    python 03_prepare_3d.py candidates.csv ligands.sdf
"""
import argparse
import sys

from rdkit import Chem, RDLogger
from rdkit.Chem import AllChem

RDLogger.DisableLog("rdApp.*")


def embed(smiles, seed):
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    mol = Chem.AddHs(mol)

    params = AllChem.ETKDGv3()
    params.randomSeed = seed
    params.useSmallRingTorsions = True
    if AllChem.EmbedMolecule(mol, params) != 0:
        params.useRandomCoords = True
        if AllChem.EmbedMolecule(mol, params) != 0:
            return None

    try:
        if AllChem.MMFFHasAllMoleculeParams(mol):
            AllChem.MMFFOptimizeMolecule(mol, maxIters=500)
        else:
            AllChem.UFFOptimizeMolecule(mol, maxIters=500)
    except Exception:
        pass  # 최적화 실패해도 임베딩된 좌표는 쓸 수 있다

    return mol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("infile", help="02 단계가 만든 CSV")
    ap.add_argument("outfile", help="출력 SDF")
    ap.add_argument("--smiles-col", default="smiles")
    ap.add_argument("--id-col", default="chembl_id")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    import pandas as pd
    df = pd.read_csv(args.infile)

    ok = failed = 0
    failures = []

    writer = Chem.SDWriter(args.outfile)
    for _, row in df.iterrows():
        cid = str(row[args.id_col])
        mol = embed(row[args.smiles_col], args.seed)
        if mol is None:
            failed += 1
            failures.append(cid)
            continue
        mol.SetProp("_Name", cid)
        for col in df.columns:
            if col not in (args.smiles_col, args.id_col):
                mol.SetProp(col, str(row[col]))
        writer.write(mol)
        ok += 1
        if ok % 100 == 0:
            print(f"  {ok}개 생성", file=sys.stderr, flush=True)
    writer.close()

    print(f"\n3D 생성 성공 {ok}개 / 실패 {failed}개 -> {args.outfile}")
    if failures:
        print("실패 ID:", ", ".join(failures[:20]),
              "..." if len(failures) > 20 else "")


if __name__ == "__main__":
    main()
