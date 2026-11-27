#!/usr/bin/env python3
"""Collect P22303 cross-reference structures and RCSB entry/entity JSON."""
import json, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
uniprot = (RAW / "uniprot_P22303.txt").read_text()
ids = re.findall(r"^DR   PDB; ([A-Z0-9]{4});", uniprot, re.M)
(ROOT / "candidate_ids.json").write_text(json.dumps({"count":len(ids),"pdb_ids":ids},indent=2)+"\n")

def fetch(url, path):
    p = subprocess.run(["curl","-k","-fLsS","--retry","2","--max-time","60",url],capture_output=True)
    if p.returncode:
        (path.with_suffix(path.suffix+".error.txt")).write_text(p.stderr.decode(errors="replace"))
        return None
    path.write_bytes(p.stdout)
    try: return json.loads(p.stdout)
    except Exception: return p.stdout

for i,pdb in enumerate(ids,1):
    print(f"{i}/{len(ids)} {pdb}", flush=True)
    ent=fetch(f"https://data.rcsb.org/rest/v1/core/entry/{pdb}",RAW/f"{pdb}_entry.json")
    if not isinstance(ent,dict): continue
    pe=ent.get("rcsb_entry_container_identifiers",{}).get("polymer_entity_ids",[])
    ne=ent.get("rcsb_entry_container_identifiers",{}).get("non_polymer_entity_ids",[])
    for n in pe: fetch(f"https://data.rcsb.org/rest/v1/core/polymer_entity/{pdb}/{n}",RAW/f"{pdb}_polymer_{n}.json")
    for n in ne: fetch(f"https://data.rcsb.org/rest/v1/core/nonpolymer_entity/{pdb}/{n}",RAW/f"{pdb}_nonpolymer_{n}.json")
