"""상위 후보의 구조와 scaffold 강조 그림 (자료 11장).
입력: experiment/stage6/analysis/top_candidates.csv (smiles_docked, scaffold 열)
출력: experiment/stage6/analysis/top6_scaffold.png
값을 지어내지 않는다. CSV 에 있는 SMILES 만 그린다.
"""
import csv, os
from rdkit import Chem
from rdkit.Chem import Draw

SRC = "experiment/stage6/analysis/top_candidates.csv"
OUT = "experiment/stage6/analysis/top6_scaffold.png"
N = 6

rows = list(csv.DictReader(open(SRC, encoding="utf-8")))[:N]
mols, legends, highlights = [], [], []

for r in rows:
    mol = Chem.MolFromSmiles(r["smiles_docked"])
    if mol is None:
        print("파싱 실패, 건너뜀:", r["id"]); continue
    hit = ()
    scaf = Chem.MolFromSmiles(r["scaffold"]) if r.get("scaffold") else None
    if scaf is not None:
        match = mol.GetSubstructMatch(scaf)
        hit = tuple(match) if match else ()
    mols.append(mol)
    highlights.append(hit)
    legends.append(
        f"{r['final_rank']}. {r['id']}  affinity {r['affinity_kcal_mol']}  CNN {r['cnn_pose_score']}"
    )

img = Draw.MolsToGridImage(
    mols, molsPerRow=3, subImgSize=(420, 340),
    legends=legends, highlightAtomLists=highlights, useSVG=False,
)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
data = img.data if hasattr(img, "data") else img
open(OUT, "wb").write(data) if isinstance(data, bytes) else img.save(OUT)
print("저장:", OUT)
print("그린 후보:", len(mols), "개 / scaffold 강조 성공:", sum(1 for h in highlights if h))
