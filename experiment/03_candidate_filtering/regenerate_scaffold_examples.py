#!/usr/bin/env python3
"""Regenerate scaffold examples using the scaffold strings stored in candidates.csv."""
import csv
from pathlib import Path

import matplotlib.pyplot as plt
from rdkit import Chem
from rdkit.Chem import Draw
from rdkit.Chem.Scaffolds import MurckoScaffold


HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "candidates.csv"
CHECK_PATH = HERE / "scaffold_idempotency_check.csv"
PNG_PATH = HERE / "scaffold_examples.png"
EXAMPLE_IDS = ["CHEMBL838", "CHEMBL17588", "CHEMBL36518"]


def main():
    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    with CHECK_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["chembl_id", "scaffold_csv", "scaffold_reextracted", "changed"])
        for row in rows:
            scaffold = row["scaffold_smiles"]
            mol = Chem.MolFromSmiles(scaffold)
            reextracted = MurckoScaffold.MurckoScaffoldSmiles(mol=mol) if mol else ""
            writer.writerow([row["chembl_id"], scaffold, reextracted, scaffold != reextracted])

    by_id = {row["chembl_id"]: row for row in rows}
    fig, axes = plt.subplots(3, 1, figsize=(13, 14))
    for ax, cid in zip(axes, EXAMPLE_IDS):
        row = by_id[cid]
        scaffold = row["scaffold_smiles"]
        mol = Chem.MolFromSmiles(row["smiles"])
        scaffold_mol = Chem.MolFromSmiles(scaffold)
        if mol is None or scaffold_mol is None:
            raise ValueError(f"Could not parse structure/scaffold for {cid}")
        match = mol.GetSubstructMatch(scaffold_mol)
        if not match:
            raise ValueError(f"CSV scaffold does not match original molecule for {cid}: {scaffold}")
        highlight_bonds = [b.GetIdx() for b in mol.GetBonds()
                           if b.GetBeginAtomIdx() in match and b.GetEndAtomIdx() in match]
        left = Draw.MolToImage(mol, size=(620, 340), highlightAtoms=list(match),
                               highlightBonds=highlight_bonds, kekulize=True)
        right = Draw.MolToImage(scaffold_mol, size=(500, 340), kekulize=True)
        ax.imshow(left, extent=(0.02, 0.52, 0.12, 0.91), aspect="auto")
        ax.imshow(right, extent=(0.56, 0.98, 0.12, 0.91), aspect="auto")
        ax.text(0.01, 0.98, cid, transform=ax.transAxes, va="top", fontsize=10)
        ax.text(0.01, 0.91, f"scaffold_smiles: {scaffold}", transform=ax.transAxes,
                va="top", fontsize=7, family="monospace")
        ax.text(0.27, 0.04, "Original structure (CSV scaffold highlighted)",
                transform=ax.transAxes, ha="center", fontsize=9)
        ax.text(0.77, 0.04, "CSV scaffold", transform=ax.transAxes,
                ha="center", fontsize=9)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.axis("off")
        if cid != EXAMPLE_IDS[-1]:
            ax.axhline(0, color="#cccccc", linewidth=0.8, clip_on=False)

    fig.tight_layout()
    fig.savefig(PNG_PATH, dpi=180, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
