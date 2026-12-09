#!/usr/bin/env python3
"""
타겟 → PDB 구조 선택 (자료 7·17장)

목적 : 타깃 단백질의 공결정 구조 후보를 모아, 7장이 요구하는 네 가지를 표로 만든다.
         ① 사람 단백질인가  ② 변이(mutation)가 있는가
         ③ 공결정 리간드가 무엇인가  ④ 그 리간드의 실제 결합 좌표
방법 : UniProt 상호참조로 PDB 목록을 받고(해상도·사슬 포함), 각 구조의 PDB 파일을
       직접 받아 헤더와 HETATM 을 파싱한다. JSON 스키마에 의존하지 않는다.

출력 : experiment/structures/pdb_candidates.csv  (후보 표)
       experiment/structures/pdb_report.json     (근거 URL 포함)
       experiment/structures/raw/<ID>.pdb        (받은 원본)

실행:
  python3 experiment/find_pdb.py --accession P22303 --label ache --top 10
"""

import argparse
import csv
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

UNIPROT = "https://rest.uniprot.org/uniprotkb"
PDB_FILES = "https://files.rcsb.org/download"
UA = "dl-final-coursework/1.0 (python-urllib)"

# 결정화 완충액·동결보호제·당사슬 등 — 공결정 리간드로 보지 않는다
NON_LIGAND = {
    "HOH", "DOD", "GOL", "EDO", "PEG", "PG4", "1PE", "2PE", "P6G", "PGE", "TRS",
    "SO4", "PO4", "ACT", "DMS", "MES", "EPE", "CIT", "FMT", "ACY", "MPD", "BME",
    "NO3", "CO3", "SCN", "AZI", "IOD", "CL", "BR", "F", "NA", "K", "MG", "CA",
    "ZN", "MN", "NI", "CD", "CU", "FE", "HG", "CS", "RB", "SR", "BA",
    "NAG", "NDG", "BMA", "MAN", "FUC", "GAL", "BGC", "SIA", "XYP", "A2G",
    "ACE", "NH2", "UNX", "UNL", "PCA", "EOH", "IPA", "TAM", "BU3", "FLC",
    # 폴리에틸렌글리콜·세제 계열 (결정화 첨가물)
    "PE8", "7PE", "PG0", "P33", "12P", "15P", "XPE", "N8E", "C8E", "DIO",
    "LDA", "LMT", "BOG", "OGA", "SDS", "TRT", "BNG", "F09", "JEF", "MYR",
}

# HETNAM 화학명에 이 표현이 있으면 결정화 첨가물로 본다 (코드 목록에 의존하지 않는 2차 판정)
ADDITIVE_NAME_PATTERNS = [
    "POLYETHYLENE GLYCOL", "OXYETHYLENE", "ETHYLENE GLYCOL", "GLYCEROL",
    "SULFATE", "PHOSPHATE ION", "NITRATE", "ACETATE ION", "CITRATE",
    "DETERGENT", "OCTYL", "DODECYL", "MONOOLEIN", "TRIS BUFFER",
    "HEPTAOXA", "HEXAOXA", "PENTAOXA", "TETRAOXA", "TRIOXA", "DIOXA",
    "CRYOPROTECTANT", "DIMETHYL SULFOXIDE", "FORMIC ACID", "PROPANEDIOL",
]


def get(url, binary=False, tries=4, pause=2.0, fatal=True):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as resp:
                raw = resp.read()
            val = raw if binary else raw.decode("utf-8", errors="replace")
            return val if fatal else (val, None)
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (404, 400):
                break
            if attempt < tries - 1:
                time.sleep(pause * (attempt + 1))
        except (urllib.error.URLError, ssl.SSLError, TimeoutError) as exc:
            last = exc
            if attempt < tries - 1:
                time.sleep(pause * (attempt + 1))
    if fatal:
        raise SystemExit(f"[중단] 요청 실패: {url}\n  원인: {last}")
    return None, last


def pdb_list_from_uniprot(accession):
    """UniProt 상호참조에서 PDB 목록을 받는다. (id, method, resolution, chains)"""
    url = f"{UNIPROT}/{accession}.json?fields=xref_pdb"
    data = json.loads(get(url))
    rows = []
    for xr in data.get("uniProtKBCrossReferences", []):
        if xr.get("database") != "PDB":
            continue
        props = {p.get("key"): p.get("value") for p in xr.get("properties", [])}
        res = props.get("Resolution", "")
        m = re.match(r"([\d.]+)", res or "")
        rows.append({
            "pdb_id": xr.get("id"),
            "method": props.get("Method", ""),
            "resolution_A": float(m.group(1)) if m else None,
            "chains": props.get("Chains", ""),
        })
    if not rows:
        raise SystemExit(f"[중단] UniProt {accession} 에 PDB 상호참조가 없습니다: {url}")
    return rows, url


def parse_pdb(text):
    """PDB 텍스트에서 제목·해상도·변이·리간드와 좌표를 뽑는다."""
    title_parts, organisms, mutations = [], set(), []
    het_atoms = {}   # (resname, chain, resseq) -> [(x,y,z), ...]
    het_names = {}   # comp_id -> 화학명 (HETNAM 레코드)
    formulas = {}    # comp_id -> 분자식 (FORMUL 레코드)

    for line in text.splitlines():
        rec = line[:6]
        if rec == "TITLE ":
            title_parts.append(line[10:].strip())
        elif rec == "SOURCE":
            body = line[10:].strip()
            if "ORGANISM_SCIENTIFIC" in body:
                organisms.add(body.split(":", 1)[1].strip().rstrip(";"))
        elif rec == "SEQADV":
            if "ENGINEERED MUTATION" in line.upper() or "MUTATION" in line[49:].upper():
                mutations.append(" ".join(line[7:].split()))
        elif rec == "HETNAM":
            # 컬럼 12-14 가 comp_id, 16- 이 이름. 여러 줄로 이어질 수 있다.
            comp = line[11:14].strip()
            part = line[15:].strip()
            if comp:
                het_names[comp] = (het_names.get(comp, "") + " " + part).strip()
        elif rec == "FORMUL":
            comp = line[12:15].strip()
            if comp:
                formulas[comp] = (formulas.get(comp, "") + " " + line[18:].strip()).strip()
        elif rec == "HETATM":
            resname = line[17:20].strip()
            if resname in NON_LIGAND:
                continue
            chain = line[21:22].strip()
            resseq = line[22:27].strip()
            try:
                xyz = (float(line[30:38]), float(line[38:46]), float(line[46:54]))
            except ValueError:
                continue
            het_atoms.setdefault((resname, chain, resseq), []).append(xyz)

    resolution = None
    m = re.search(r"REMARK   2 RESOLUTION\.\s+([\d.]+)\s+ANGSTROMS", text)
    if m:
        resolution = float(m.group(1))

    def is_additive_by_name(comp_id):
        name = (het_names.get(comp_id) or "").upper()
        if not name:
            return False, ""
        for pat in ADDITIVE_NAME_PATTERNS:
            if pat in name:
                return True, pat
        return False, ""

    ligands = []
    for (resname, chain, resseq), xyzs in het_atoms.items():
        n = len(xyzs)
        cx = sum(p[0] for p in xyzs) / n
        cy = sum(p[1] for p in xyzs) / n
        cz = sum(p[2] for p in xyzs) / n
        size = (
            max(p[0] for p in xyzs) - min(p[0] for p in xyzs),
            max(p[1] for p in xyzs) - min(p[1] for p in xyzs),
            max(p[2] for p in xyzs) - min(p[2] for p in xyzs),
        )
        additive, why = is_additive_by_name(resname)
        ligands.append({
            "comp_id": resname, "chain": chain, "res_seq": resseq,
            "n_atoms": n,
            "chem_name": het_names.get(resname, ""),
            "formula": formulas.get(resname, ""),
            "looks_like_additive": additive,
            "additive_reason": why,
            "center": [round(cx, 3), round(cy, 3), round(cz, 3)],
            "extent": [round(s, 2) for s in size],
        })
    ligands.sort(key=lambda d: (d["looks_like_additive"], -d["n_atoms"]))
    return {
        "title": " ".join(title_parts),
        "organisms": sorted(organisms),
        "resolution_A": resolution,
        "n_mutation_records": len(mutations),
        "mutation_records": mutations[:10],
        "ligands": ligands,
        "het_names": het_names,
    }


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--accession", required=True, help="UniProt accession (예: P22303)")
    ap.add_argument("--label", required=True, help="출력 파일 이름용 (예: ache)")
    ap.add_argument("--top", type=int, default=10, help="해상도 좋은 순으로 몇 개를 조사할지")
    ap.add_argument("--all", action="store_true",
                    help="해상도 상위만 보지 않고 모든 구조를 조사한다 (79개면 수 분)")
    ap.add_argument("--name-contains", default="",
                    help="리간드 화학명에 이 문자열이 든 구조만 결과 맨 위로 올린다 (예: DONEPEZIL)")
    ap.add_argument("--min-ligand-atoms", type=int, default=12,
                    help="이 원자 수 이상인 HETATM 그룹만 공결정 리간드 후보로 본다")
    ap.add_argument("--outdir", default=f"{home}/dl-final/experiment/structures")
    args = ap.parse_args()

    outdir = os.path.expanduser(args.outdir)
    rawdir = os.path.join(outdir, "raw")
    os.makedirs(rawdir, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()

    print(f"[타깃] UniProt {args.accession}")
    pdbs, uniprot_url = pdb_list_from_uniprot(args.accession)
    print(f"[목록] PDB 구조 {len(pdbs)}개 (근거: {uniprot_url})")

    with_res = [p for p in pdbs if p["resolution_A"] is not None]
    with_res.sort(key=lambda p: (p["resolution_A"], p["pdb_id"]))
    targets = with_res if args.all else with_res[: args.top]
    print(f"[조사] {'전체' if args.all else f'해상도 좋은 순 상위 {len(targets)}개'}"
          f" {len(targets)}개를 내려받아 확인합니다.")

    results = []
    skipped = []
    for p in targets:
        pid = p["pdb_id"]
        path = os.path.join(rawdir, f"{pid}.pdb")
        if os.path.exists(path):
            text = open(path, encoding="utf-8", errors="replace").read()
        else:
            # 최근 등록 구조는 PDB 형식 파일이 없고 mmCIF 만 있을 수 있다.
            # 한 건 실패로 전체 조사를 멈추지 않고, 건너뛴 사실을 기록한다.
            text, err = get(f"{PDB_FILES}/{pid}.pdb", fatal=False)
            if text is None:
                code = getattr(err, "code", None)
                reason = ("PDB 형식 파일 없음 (mmCIF 만 제공될 수 있음)"
                          if code == 404 else f"{type(err).__name__}: {err}")
                skipped.append({"pdb_id": pid, "reason": reason,
                                "url": f"{PDB_FILES}/{pid}.pdb"})
                print(f"  {pid}  건너뜀 — {reason}")
                continue
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        info = parse_pdb(text)
        big = [l for l in info["ligands"]
               if l["n_atoms"] >= args.min_ligand_atoms and not l["looks_like_additive"]]
        additives = [l for l in info["ligands"]
                     if l["n_atoms"] >= args.min_ligand_atoms and l["looks_like_additive"]]
        row = {
            "pdb_id": pid,
            "resolution_A": info["resolution_A"] or p["resolution_A"],
            "organisms": "; ".join(info["organisms"]),
            "is_human": any("HOMO SAPIENS" in o.upper() for o in info["organisms"]),
            "n_mutation_records": info["n_mutation_records"],
            "wild_type_guess": info["n_mutation_records"] == 0,
            "n_ligand_candidates": len(big),
            "top_ligand": big[0]["comp_id"] if big else "",
            "top_ligand_chain": big[0]["chain"] if big else "",
            "top_ligand_atoms": big[0]["n_atoms"] if big else 0,
            "top_ligand_center": ",".join(str(v) for v in big[0]["center"]) if big else "",
            "top_ligand_name": (big[0]["chem_name"][:70] if big else ""),
            "all_ligands": " ".join(f"{l['comp_id']}({l['n_atoms']})" for l in big[:6]),
            "excluded_additives": " ".join(f"{l['comp_id']}({l['n_atoms']})" for l in additives[:6]),
            "title": info["title"][:120],
            "rcsb_url": f"https://www.rcsb.org/structure/{pid}",
        }
        results.append({"row": row, "detail": info, "uniprot_entry": p})
        flag = "사람" if row["is_human"] else "사람 아님?"
        wt = "WT 추정" if row["wild_type_guess"] else f"변이 {row['n_mutation_records']}건"
        print(f"  {pid}  {str(row['resolution_A']):>5} Å  {flag:<8} {wt:<10} "
              f"리간드 {row['all_ligands'] or '없음'}")
        if big:
            print(f"         └ {big[0]['comp_id']}: {big[0]['chem_name'][:80] or '(이름 없음)'}")
        if additives:
            print(f"         └ 첨가물로 제외: {row['excluded_additives']}")

    def sort_key(r):
        row = r["row"]
        want = args.name_contains.upper()
        name_hit = 0
        if want:
            names = " ".join(l.get("chem_name", "") for l in r["detail"]["ligands"]).upper()
            name_hit = 0 if want in names else 1
        usable = 0 if (row["is_human"] and row["wild_type_guess"]
                       and row["n_ligand_candidates"] > 0) else 1
        return (name_hit, usable, row["resolution_A"] if row["resolution_A"] else 99, row["pdb_id"])

    results.sort(key=sort_key)
    usable = [r for r in results if r["row"]["is_human"] and r["row"]["wild_type_guess"]
              and r["row"]["n_ligand_candidates"] > 0]
    print(f"\n[요약] 사람 · WT 추정 · 공결정 리간드 있음 : {len(usable)}개 / 조사 {len(results)}개"
          + (f" (건너뜀 {len(skipped)}개)" if skipped else ""))
    for r in usable[:5]:
        row = r["row"]
        print(f"  {row['pdb_id']}  {row['resolution_A']} Å  {row['top_ligand']} "
              f"({row['top_ligand_atoms']}원자)  center {row['top_ligand_center']}")
        print(f"      {row['top_ligand_name'] or '(이름 없음)'}")
        print(f"      {row['rcsb_url']}")

    if not results:
        raise SystemExit("[중단] 조사에 성공한 구조가 없습니다.")
    csv_path = os.path.join(outdir, f"pdb_candidates_{args.label}.csv")
    fields = list(results[0]["row"].keys()) if results else []
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in results:
            w.writerow(r["row"])

    report = {
        "stage": "타겟 → PDB 구조 선택 (자료 7·17장)",
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "uniprot": {
            "accession": args.accession,
            "url": f"https://www.uniprot.org/uniprotkb/{args.accession}",
            "xref_api_url": uniprot_url,
            "n_pdb_structures": len(pdbs),
        },
        "method": {
            "pdb_list_source": "UniProt 상호참조 (database=PDB)",
            "structure_source": f"{PDB_FILES}/<ID>.pdb",
            "parsing": "PDB 텍스트 직접 파싱 (TITLE, REMARK 2 RESOLUTION, SOURCE, SEQADV, HETATM)",
            "why": "JSON 스키마 변경에 영향받지 않고, 결합 좌표를 같은 파일에서 바로 얻는다",
            "ligand_filter": f"완충액·동결보호제·당사슬 제외 목록 적용, 원자 수 >= {args.min_ligand_atoms}",
            "mutation_detection": "SEQADV 레코드의 ENGINEERED MUTATION 표시 (없으면 WT 로 추정)",
            "caveat": "SEQADV 가 없다고 해서 변이가 전혀 없다고 단정할 수는 없다. "
                      "선택한 구조는 RCSB 페이지에서 직접 확인해야 한다.",
        },
        "skipped": skipped,
        "candidates": [
            {**r["row"], "ligand_detail": r["detail"]["ligands"][:8],
             "mutation_records": r["detail"]["mutation_records"]}
            for r in results
        ],
        "next_step": "구조 하나를 고른 뒤 공결정 리간드를 분리하고, 그 center 를 "
                     "GNINA 탐색 상자의 기준으로 쓴다 (자료 17장).",
    }
    rpt = os.path.join(outdir, f"pdb_report_{args.label}.json")
    with open(rpt, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(f"\n[저장] {csv_path}")
    print(f"[저장] {rpt}")
    print(f"[원본] {rawdir}/<ID>.pdb")
    print("\n7장 확인 사항: 사람 단백질인가 · 변이가 있는가 · 공결정 리간드가 무엇인가 · 결합 좌표")
    print("표를 보고 구조를 고른 뒤, RCSB 페이지에서 직접 대조하세요.")


if __name__ == "__main__":
    main()
