#!/usr/bin/env python3
"""
단계 3-1: ChEMBL 전체에 Lipinski Ro5 적용 + 전체 감사 기록

통과한 것만 남기지 않고 '탈락한 것과 그 이유'까지 전부 기록한다.
audit.csv  - 입력 전체에 대한 후보별 기록 (status, exclude_reason, scaffold 포함)
counts.csv - 단계별 개수

사용법:
    python 01_ro5_audit.py data/chembl_37_id_smiles.txt data/audit.csv data/counts.csv

기본 기준은 '위반 1개 이하 유지'다. --max-violations 로 바꿀 수 있다.
"""
import argparse
import csv
import sys
import time
from multiprocessing import Pool, cpu_count

from rdkit import Chem, RDLogger
from rdkit.Chem import Crippen, Descriptors, Lipinski, QED, rdMolDescriptors
from rdkit.Chem.MolStandardize import rdMolStandardize
from rdkit.Chem.Scaffolds import MurckoScaffold

RDLogger.DisableLog("rdApp.*")

COLUMNS = ["chembl_id", "smiles", "mw", "logp", "hbd", "hba", "tpsa", "rotb",
           "heavy_atoms", "qed", "scaffold", "ro5_violations", "status",
           "exclude_reason"]

_chooser = None
_max_len = 0


def init_worker(max_len):
    global _max_len
    _max_len = max_len


def _largest_fragment(mol):
    """염·혼합물에서 가장 큰 조각만 남긴다."""
    global _chooser
    if _chooser is None:
        _chooser = rdMolStandardize.LargestFragmentChooser()
    return _chooser.choose(mol)


def evaluate(row):
    cid, smi = row

    if _max_len and len(smi) > _max_len:
        return [cid, smi, "", "", "", "", "", "", "", "", "", "",
                "fail", f"사전 제외: SMILES 길이 {len(smi)} > {_max_len}"]

    mol = Chem.MolFromSmiles(smi)
    if mol is None:
        return [cid, smi, "", "", "", "", "", "", "", "", "", "",
                "fail", "SMILES 파싱 실패"]

    if "." in smi:
        try:
            mol = _largest_fragment(mol)
        except Exception:
            mol = None
        if mol is None or mol.GetNumAtoms() == 0:
            return [cid, smi, "", "", "", "", "", "", "", "", "", "",
                    "fail", "염·혼합물에서 주 조각 추출 실패"]

    mw = Descriptors.MolWt(mol)
    logp = Crippen.MolLogP(mol)
    hbd = Lipinski.NumHDonors(mol)
    hba = Lipinski.NumHAcceptors(mol)

    broken = []
    if mw > 500:
        broken.append("MW>500")
    if logp > 5:
        broken.append("logP>5")
    if hbd > 5:
        broken.append("HBD>5")
    if hba > 10:
        broken.append("HBA>10")

    try:
        scaffold = MurckoScaffold.MurckoScaffoldSmiles(mol=mol)
    except Exception:
        scaffold = ""
    try:
        qed = round(QED.qed(mol), 4)
    except Exception:
        qed = ""

    return [cid, Chem.MolToSmiles(mol), round(mw, 2), round(logp, 3), hbd, hba,
            round(rdMolDescriptors.CalcTPSA(mol), 2),
            Lipinski.NumRotatableBonds(mol), mol.GetNumHeavyAtoms(), qed,
            scaffold, len(broken), "", "; ".join(broken)]


def read_rows(path):
    with open(path, encoding="utf-8") as fh:
        header = fh.readline()
        if not header.lower().startswith("chembl_id"):
            fh.seek(0)
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2 and parts[1]:
                yield parts[0], parts[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("infile")
    ap.add_argument("auditfile")
    ap.add_argument("countsfile")
    ap.add_argument("--max-violations", type=int, default=1,
                    help="유지할 Ro5 위반 수 상한 (기본 1 = '위반 1개 이하 유지')")
    ap.add_argument("--max-smiles-len", type=int, default=0,
                    help="이 길이를 넘는 SMILES는 파싱 전 제외 (0 = 사용 안 함)")
    ap.add_argument("--workers", type=int, default=max(1, cpu_count() - 1))
    args = ap.parse_args()

    stats = {
        "입력 전체": 0,
        "SMILES 파싱 실패": 0,
        "염·혼합물 처리 실패": 0,
        "사전 제외(SMILES 길이)": 0,
        f"Ro5 통과 (위반 <= {args.max_violations})": 0,
        f"Ro5 탈락 (위반 > {args.max_violations})": 0,
    }
    start = time.time()

    with open(args.auditfile, "w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(COLUMNS)

        with Pool(args.workers, initializer=init_worker,
                  initargs=(args.max_smiles_len,)) as pool:
            for rec in pool.imap_unordered(evaluate, read_rows(args.infile),
                                           chunksize=500):
                stats["입력 전체"] += 1
                reason = rec[13]

                if rec[12] == "fail":
                    if reason.startswith("사전 제외"):
                        stats["사전 제외(SMILES 길이)"] += 1
                    elif reason == "SMILES 파싱 실패":
                        stats["SMILES 파싱 실패"] += 1
                    else:
                        stats["염·혼합물 처리 실패"] += 1
                else:
                    if rec[11] <= args.max_violations:
                        rec[12] = "pass"
                        rec[13] = ""
                        stats[f"Ro5 통과 (위반 <= {args.max_violations})"] += 1
                    else:
                        rec[12] = "fail"
                        rec[13] = f"Ro5 위반 {rec[11]}개: {reason}"
                        stats[f"Ro5 탈락 (위반 > {args.max_violations})"] += 1

                writer.writerow(rec)

                if stats["입력 전체"] % 200000 == 0:
                    done = stats["입력 전체"]
                    print(f"  {done:,}개 기록 "
                          f"({done / (time.time() - start):,.0f} mol/s)",
                          file=sys.stderr, flush=True)

    with open(args.countsfile, "w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["stage", "count"])
        for stage, count in stats.items():
            writer.writerow([stage, count])

    print(f"\n{(time.time() - start) / 60:.1f}분 소요")
    for stage, count in stats.items():
        print(f"  {stage}: {count:,}")
    print(f"\n{args.auditfile}, {args.countsfile} 저장")


if __name__ == "__main__":
    main()
