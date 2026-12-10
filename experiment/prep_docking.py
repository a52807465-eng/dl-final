#!/usr/bin/env python3
"""
6단계 · 도킹 준비 (자료 17장)

입력 : experiment/structures/raw/4EY7.pdb
       experiment/stage5/docking_set.csv (도킹 대상 100개)
수행 : ① 수용체  = 4EY7 사슬 A 의 단백질 원자만 (공결정 리간드·물·당사슬·완충액 제거)
       ② 기준 리간드 = E20(도네페질) 사슬 A → 재도킹 검증과 탐색 상자의 기준
       ③ 탐색 상자 = E20 좌표의 경계상자 + 여유 8 Å  (NEXT_STEPS.md 기록값과 대조)
       ④ 후보 100개 = SMILES → 3D 좌표(ETKDG) → MMFF 최적화 → ID별 SDF
출력 : stage6/receptor/{receptor_4EY7_A.pdb, ligand_E20_A.pdb, box.json}
       stage6/ligands/<ID>.sdf  (후보 1개당 1파일, 파일명에 후보 ID)
       stage6/prep_status.csv, stage_counts.csv, status_summary.csv, run_config.json

검산 : 화합물 1개당 status 1개 · status 합계 == 입력 수 (불일치 시 exit 1)
       포켓 잔기 19개가 수용체에 모두 있는지 확인 (하나라도 없으면 중단)
       상자 중심·크기가 기록값과 다르면 중단 (임의 좌표를 찍지 않는다)
재현성 : ETKDG 시드는 난수가 아니라 sha256("<ID>|<scaffold>") 에서 유도한다.

실행 (conda 파이썬 · RDKit):
  python3 experiment/prep_docking.py
"""

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd

# NEXT_STEPS.md 에 기록된 값 (CIF 원본에서 재계산해 검증한 좌표)
EXPECTED_CENTER = (-14.108, -43.833, 27.670)
EXPECTED_SIZE = (21.341, 13.279, 18.355)   # = 경계상자 + 여유 8 Å
BOX_PADDING = 8.0
CENTER_TOL = 0.05
SIZE_TOL = 0.05

# 1단계에서 확정한 포켓 잔기 19개 (촉매 부위 + 음이온 부위)
POCKET_RESIDUES = [
    ("TYR", 72), ("ASP", 74), ("TRP", 86), ("GLY", 120), ("GLY", 121),
    ("TYR", 124), ("GLU", 202), ("SER", 203), ("TRP", 286), ("SER", 293),
    ("VAL", 294), ("PHE", 295), ("ARG", 296), ("PHE", 297), ("TYR", 337),
    ("PHE", 338), ("TYR", 341), ("HIS", 447), ("GLY", 448),
]

STATUS_ORDER = ["prepared", "failed_parse", "failed_embed", "failed_optimize", "failed_write"]


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def derive_seed(cid, scaffold):
    """난수를 임의로 고정하지 않고 ID·골격의 sha256 에서 유도한다."""
    digest = hashlib.sha256(f"{cid}|{scaffold}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % (2 ** 31 - 1)


def strip_salts(Chem, mol):
    """여러 조각이면 가장 무거운 조각만 남긴다 (염·공형성체 제거).

    ChEMBL 배포 SMILES 에는 염산염·옥살산염·나트륨염이 '.' 로 붙어 있다.
    그대로 도킹하면 리간드가 아닌 짝이온까지 포켓에 넣게 되므로 본체만 남긴다.
    제거한 조각은 버리지 않고 기록한다.
    """
    from rdkit.Chem import Descriptors
    frags = Chem.GetMolFrags(mol, asMols=True, sanitizeFrags=True)
    if len(frags) <= 1:
        return mol, ""
    ranked = sorted(frags,
                    key=lambda m: (m.GetNumHeavyAtoms(), round(Descriptors.MolWt(m), 4),
                                   Chem.MolToSmiles(m)),
                    reverse=True)
    return ranked[0], ".".join(Chem.MolToSmiles(f) for f in ranked[1:])


def split_pdb(pdb_path, lig_resname, chain):
    """4EY7.pdb 를 (수용체 줄, 리간드 줄, 리간드 좌표) 로 가른다."""
    receptor, ligand, coords = [], [], []
    with open(pdb_path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            rec = line[:6]
            if rec not in ("ATOM  ", "HETATM"):
                continue
            altloc = line[16]
            resname = line[17:20].strip()
            ch = line[21]
            if ch != chain:
                continue
            if altloc not in (" ", "A"):     # altloc 은 첫 번째(A)만 쓴다
                continue
            if rec == "ATOM  ":
                receptor.append(line)
            elif resname == lig_resname:
                ligand.append(line)
                coords.append((float(line[30:38]), float(line[38:46]), float(line[46:54])))
            # 그 밖의 HETATM (HOH·NAG·FUC·EDO·NO3) 은 버린다
    return receptor, ligand, coords


def box_from_coords(coords, padding):
    xs, ys, zs = zip(*coords)
    center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2)
    # 중심은 기하 중심(경계상자 중심)이 아니라 기록과 같은 원자 평균으로 맞춘다
    mean = (sum(xs) / len(xs), sum(ys) / len(ys), sum(zs) / len(zs))
    size = (max(xs) - min(xs) + padding, max(ys) - min(ys) + padding, max(zs) - min(zs) + padding)
    return mean, size, center


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdb", default=f"{home}/dl-final/experiment/structures/raw/4EY7.pdb")
    ap.add_argument("--docking-set", default=f"{home}/dl-final/experiment/stage5/docking_set.csv")
    ap.add_argument("--outdir", default=f"{home}/dl-final/experiment/stage6")
    ap.add_argument("--chain", default="A")
    ap.add_argument("--ligand-resname", default="E20")
    ap.add_argument("--padding", type=float, default=BOX_PADDING)
    ap.add_argument("--keep-salts", action="store_true",
                    help="염·공형성체를 제거하지 않고 SMILES 를 그대로 쓴다 (권장하지 않음)")
    ap.add_argument("--skip-box-check", action="store_true",
                    help="기록된 상자 좌표와의 대조를 건너뛴다 (권장하지 않음)")
    args = ap.parse_args()

    # OMP Error #15 회피 (RDKit/torch 가 같은 환경에 있을 때)
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    from rdkit import Chem, RDLogger
    from rdkit.Chem import AllChem
    RDLogger.DisableLog("rdApp.warning")

    pdb_path = os.path.expanduser(args.pdb)
    set_path = os.path.expanduser(args.docking_set)
    outdir = os.path.expanduser(args.outdir)
    for p, label in ((pdb_path, "PDB 구조"), (set_path, "도킹 대상 목록")):
        if not os.path.exists(p):
            raise SystemExit(f"[중단] {label} 파일이 없습니다: {p}")

    rec_dir = os.path.join(outdir, "receptor")
    lig_dir = os.path.join(outdir, "ligands")
    os.makedirs(rec_dir, exist_ok=True)
    os.makedirs(lig_dir, exist_ok=True)

    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()

    # ---------- ① 수용체 · ② 기준 리간드 ----------
    receptor, ligand, coords = split_pdb(pdb_path, args.ligand_resname, args.chain)
    if not receptor:
        raise SystemExit(f"[중단] 사슬 {args.chain} 의 단백질 원자(ATOM)를 찾지 못했습니다.")
    if not ligand:
        raise SystemExit(f"[중단] 사슬 {args.chain} 에서 리간드 {args.ligand_resname} 를 찾지 못했습니다. "
                         f"HET 기록을 확인하세요.")

    present = {(l[17:20].strip(), int(l[22:26])) for l in receptor}
    missing = [f"{n}{i}" for n, i in POCKET_RESIDUES if (n, i) not in present]
    if missing:
        raise SystemExit(f"[중단] 포켓 잔기가 수용체에 없습니다: {', '.join(missing)}\n"
                         f"       사슬({args.chain})이나 PDB 파일이 1단계에서 선정한 구조와 다릅니다.")

    receptor_path = os.path.join(rec_dir, f"receptor_4EY7_{args.chain}.pdb")
    with open(receptor_path, "w", encoding="utf-8") as fh:
        fh.writelines(receptor)
        fh.write("TER\nEND\n")
    ligand_path = os.path.join(rec_dir, f"ligand_{args.ligand_resname}_{args.chain}.pdb")
    with open(ligand_path, "w", encoding="utf-8") as fh:
        fh.writelines(ligand)
        fh.write("TER\nEND\n")

    print(f"[수용체] 사슬 {args.chain} 단백질 원자 {len(receptor):,}개 · 잔기 {len(present):,}개 "
          f"→ {os.path.basename(receptor_path)}")
    print(f"         공결정 리간드·물·당사슬·완충액 제거 · altloc 은 A 만 사용")
    print(f"[포켓]   기록된 포켓 잔기 19개 모두 관측 (결손 0개)")
    print(f"[기준 리간드] {args.ligand_resname} 원자 {len(ligand)}개 → {os.path.basename(ligand_path)}")

    # ---------- ③ 탐색 상자 ----------
    center, size, bbox_center = box_from_coords(coords, args.padding)
    box_problems = []
    for axis, got, want in zip("xyz", center, EXPECTED_CENTER):
        if abs(got - want) > CENTER_TOL:
            box_problems.append(f"중심 {axis}: 계산 {got:.3f} vs 기록 {want:.3f}")
    for axis, got, want in zip("xyz", size, EXPECTED_SIZE):
        if abs(got - want) > SIZE_TOL:
            box_problems.append(f"크기 {axis}: 계산 {got:.3f} vs 기록 {want:.3f}")
    print(f"[탐색 상자] 중심 ({center[0]:.3f}, {center[1]:.3f}, {center[2]:.3f}) · "
          f"크기 ({size[0]:.3f}, {size[1]:.3f}, {size[2]:.3f})  [여유 {args.padding} Å]")
    if box_problems:
        msg = "[중단] 탐색 상자가 기록값과 다릅니다:\n  - " + "\n  - ".join(box_problems)
        if args.skip_box_check:
            print(msg.replace("[중단]", "[경고]"))
        else:
            raise SystemExit(msg + "\n       임의 좌표를 찍지 말고 구조·사슬·리간드를 다시 확인하세요.")
    else:
        print(f"            기록값(NEXT_STEPS.md)과 일치 · 허용오차 {CENTER_TOL} Å")

    box = {
        "center": {"x": round(center[0], 3), "y": round(center[1], 3), "z": round(center[2], 3)},
        "size": {"x": round(size[0], 3), "y": round(size[1], 3), "z": round(size[2], 3)},
        "padding_angstrom": args.padding,
        "basis": f"{args.ligand_resname}(도네페질) 사슬 {args.chain} 의 실제 결합 좌표",
        "bbox_center": [round(v, 3) for v in bbox_center],
        "matches_recorded_values": not box_problems,
    }
    with open(os.path.join(rec_dir, "box.json"), "w", encoding="utf-8") as fh:
        json.dump(box, fh, ensure_ascii=False, indent=2)

    # ---------- ④ 후보 100개 → SDF ----------
    df = pd.read_csv(set_path, dtype={"id": str, "smiles": str, "scaffold": str})
    n_input = len(df)
    for col in ("id", "smiles"):
        if col not in df.columns:
            raise SystemExit(f"[중단] {col} 컬럼이 없습니다. 실제: {list(df.columns)}")
    if df["id"].duplicated().any():
        raise SystemExit(f"[중단] 입력에 중복 ID 가 {int(df['id'].duplicated().sum())}개 있습니다.")
    print(f"\n[후보] {n_input}개 · SMILES → 3D 좌표 생성 (ETKDG + MMFF)")

    rows = []
    for i, r in enumerate(df.itertuples(index=False), 1):
        cid = str(r.id)
        scaffold = getattr(r, "scaffold", "") or ""
        seed = derive_seed(cid, scaffold)
        status, err, sdf_path, n_atoms, energy = None, "", "", "", ""

        smiles_in = str(r.smiles)
        smiles_used, salt_removed = smiles_in, ""
        mol = Chem.MolFromSmiles(smiles_in)
        if mol is None:
            status, err = "failed_parse", "RDKit 이 SMILES 를 읽지 못했습니다"
        elif not args.keep_salts and "." in smiles_in:
            try:
                mol, salt_removed = strip_salts(Chem, mol)
                smiles_used = Chem.MolToSmiles(mol)
            except Exception as exc:                          # noqa: BLE001
                status, err, mol = "failed_salt_strip", f"조각 분리 실패: {exc}", None
        if mol is not None and status is None:
            molh = Chem.AddHs(mol)
            params = AllChem.ETKDGv3()
            params.randomSeed = seed
            if AllChem.EmbedMolecule(molh, params) != 0:
                status, err = "failed_embed", "ETKDGv3 3D 좌표 생성 실패"
            else:
                try:
                    ff = AllChem.MMFFGetMoleculeForceField(
                        molh, AllChem.MMFFGetMoleculeProperties(molh))
                    if ff is None:
                        raise ValueError("MMFF 파라미터를 얻지 못했습니다")
                    ff.Minimize(maxIts=500)
                    energy = round(ff.CalcEnergy(), 3)
                except Exception as exc:                      # noqa: BLE001
                    status, err = "failed_optimize", f"MMFF 최적화 실패: {exc}"
                if status is None:
                    molh.SetProp("_Name", cid)
                    molh.SetProp("chembl_id", cid)
                    molh.SetProp("scaffold", scaffold)
                    molh.SetProp("pred_pic50", str(getattr(r, "pred_pic50", "")))
                    molh.SetProp("etkdg_seed", str(seed))
                    molh.SetProp("smiles_docked", smiles_used)
                    molh.SetProp("smiles_original", smiles_in)
                    if salt_removed:
                        molh.SetProp("salt_removed", salt_removed)
                    sdf_path = os.path.join(lig_dir, f"{cid}.sdf")
                    try:
                        w = Chem.SDWriter(sdf_path)
                        w.write(molh)
                        w.close()
                        status = "prepared"
                        n_atoms = molh.GetNumAtoms()
                    except Exception as exc:                  # noqa: BLE001
                        status, err, sdf_path = "failed_write", f"SDF 저장 실패: {exc}", ""

        rows.append({
            "id": cid, "status": status, "etkdg_seed": seed, "n_atoms": n_atoms,
            "mmff_energy": energy, "scaffold": scaffold,
            "smiles_original": smiles_in, "smiles_docked": smiles_used,
            "salt_removed": salt_removed,
            "sdf": os.path.relpath(sdf_path, outdir) if sdf_path else "",
            "error": err,
        })
        if status != "prepared":
            print(f"  [{i:3d}/{n_input}] {cid:<16} {status}: {err}", file=sys.stderr)
        elif salt_removed:
            print(f"  [{i:3d}/{n_input}] {cid:<16} 염 제거: {salt_removed} → {smiles_used}")
        elif i % 20 == 0:
            print(f"  [{i:3d}/{n_input}] 진행 중...")

    out = pd.DataFrame(rows)
    status_path = os.path.join(outdir, "prep_status.csv")
    out.to_csv(status_path, index=False)

    counts = {s: int((out["status"] == s).sum()) for s in STATUS_ORDER}
    for s in sorted(set(out["status"]) - set(STATUS_ORDER)):
        counts[s] = int((out["status"] == s).sum())
    total = sum(counts.values())
    n_ok = counts.get("prepared", 0)

    problems = []
    if total != n_input:
        problems.append(f"status 합계 {total} != 입력 수 {n_input}")
    if out["status"].isna().any():
        problems.append(f"status 가 비어 있는 행 {int(out['status'].isna().sum())}개")
    on_disk = len([f for f in os.listdir(lig_dir) if f.endswith(".sdf")])
    if on_disk != n_ok:
        problems.append(f"SDF 파일 수 {on_disk} != prepared {n_ok}")

    n_salt = int((out["salt_removed"].astype(str) != "").sum())
    counts_rows = [
        ("입력(5단계 도킹 대상)", n_input, "", os.path.basename(set_path)),
        ("염·공형성체 제거", n_salt, "", "가장 무거운 조각만 남김 (후보 수는 줄지 않음)"),
        ("3D 좌표·SDF 생성 성공", n_ok, n_ok - n_input, "ETKDGv3 + MMFF · ID별 1파일"),
    ]
    with open(os.path.join(outdir, "stage_counts.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["step", "count", "delta", "note"])
        w.writerows(counts_rows)
    with open(os.path.join(outdir, "status_summary.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["status", "count"])
        for s, c in counts.items():
            w.writerow([s, c])
        w.writerow(["TOTAL", total])

    run_config = {
        "stage": "6 · 도킹 준비 (자료 17장)",
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "inputs": {
            "pdb": pdb_path,
            "pdb_sha256": sha256_file(pdb_path),
            "docking_set": set_path,
            "docking_set_sha256": sha256_file(set_path),
        },
        "receptor": {
            "file": receptor_path,
            "chain": args.chain,
            "n_atoms": len(receptor),
            "n_residues": len(present),
            "removed": ["공결정 리간드(E20)", "물(HOH)", "당사슬(NAG·FUC)", "완충액·동결보호제(EDO·NO3)",
                        "사슬 B·C·D", "altloc A 이외"],
            "hydrogens": "추가하지 않음 (GNINA 가 OpenBabel 로 자체 처리) · 한계로 기록",
            "pocket_residues_checked": [f"{n}{i}" for n, i in POCKET_RESIDUES],
            "pocket_residues_missing": missing,
        },
        "reference_ligand": {
            "file": ligand_path,
            "resname": args.ligand_resname,
            "chem_name": "도네페질 (1-benzyl-4-[(5,6-dimethoxy-1-indanon-2-yl)methyl]piperidine)",
            "n_atoms": len(ligand),
            "use": "17장 재도킹 검증 + 탐색 상자 기준",
        },
        "box": box,
        "ligand_prep": {
            "salt_handling": ("여러 조각 SMILES 는 가장 무거운 조각만 남겼다 "
                              "(무거운 순 → 분자량 → SMILES 사전순). 제거한 조각은 "
                              "prep_status.csv 의 salt_removed 에 기록."
                              if not args.keep_salts else "제거하지 않음 (--keep-salts)"),
            "n_salt_stripped": n_salt,
            "salt_stripped_ids": sorted(out.loc[out["salt_removed"].astype(str) != "", "id"]),
            "embedding": "RDKit ETKDGv3",
            "optimization": "MMFF94 (maxIts=500)",
            "seed_rule": 'sha256("<ID>|<scaffold>") 앞 8자리 → int → mod (2^31-1)',
            "protonation": "SMILES 그대로 사용 · pH 7.4 양성자화 상태를 따로 조정하지 않았다 (한계)",
            "tautomers": "표준화하지 않음 (한계)",
            "conformers_per_molecule": 1,
            "output_dir": lig_dir,
            "filename_rule": "<후보 ID>.sdf (19·20장 병렬 합치기를 위해 파일명에 ID)",
        },
        "counts": counts,
        "n_input": n_input,
        "n_prepared": n_ok,
        "n_sdf_on_disk": on_disk,
        "verification": {"status_sum_equals_input": total == n_input, "problems": problems},
        "versions": {"python": sys.version.split()[0], "rdkit": Chem.rdBase.rdkitVersion,
                     "pandas": pd.__version__},
        "limits": "3D 좌표는 계산값이고 결정 구조가 아니다. 염을 제거하면 중성/이온 상태가 "
                  "원 배포 형태와 달라질 수 있다.  수소·양성자화·토토머를 조정하지 않았으므로 "
                  "도킹 점수의 절대값은 비교 기준으로만 쓴다.",
        "outputs": {"receptor": receptor_path, "reference_ligand": ligand_path,
                    "ligand_dir": lig_dir, "prep_status": status_path},
    }
    with open(os.path.join(outdir, "run_config.json"), "w", encoding="utf-8") as fh:
        json.dump(run_config, fh, ensure_ascii=False, indent=2)

    print("\n단계별 후보 수")
    for step, count, delta, _ in counts_rows:
        d = f"  ({delta:+,})" if isinstance(delta, int) and delta else ""
        print(f"  {step:<24} {count:>6}{d}")
    print("\nstatus 집계")
    for s, c in counts.items():
        print(f"  {s:<24} {c:>6}")
    print(f"  {'합계':<24} {total:>6}   (입력 {n_input})")
    print(f"\n[저장] {receptor_path}")
    print(f"[저장] {ligand_path}")
    print(f"[저장] {lig_dir}/<ID>.sdf  ({on_disk}개)")
    print(f"[저장] {status_path}")

    if problems:
        print("\n[검산 실패]", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        sys.exit(1)
    print("\n[검산 통과] 화합물 1개당 status 1개 · 합계 == 입력 수 · SDF 수 == prepared 수")
    print("다음: python3 experiment/dock_run.py --redock   (17장 재도킹 검증)")


if __name__ == "__main__":
    main()
