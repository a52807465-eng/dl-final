#!/usr/bin/env python3
"""Audit co-crystal ligand contacts and unresolved-residue metadata for eligible CIFs."""
import json, pathlib, sys
sys.path.insert(0,str(pathlib.Path(__file__).parent))
from ligand_geometry import calculate, loops
ROOT=pathlib.Path(__file__).resolve().parents[1]
ligands={'4BDT':'HUW','4EY6':'GNT','4EY7':'E20','4M0E':'1YL','4M0F':'1YK','6F25':'CVZ','6O4W':'E20','6O50':'EBW','6O52':'EBW','6ZWE':'QRH','7D9O':'H0L','7D9P':'H0R','7D9Q':'H1R','7E3H':'E20','8AEV':'LWU'}
out={}
for pdb,comp in ligands.items():
    path=ROOT/'raw'/f'{pdb}.cif'; geometry=calculate(pdb,comp)
    rows=list(loops(path)); missing=[]
    for row in rows:
        if '_pdbx_unobs_or_zero_occ_residues.auth_seq_id' in row and row.get('_pdbx_unobs_or_zero_occ_residues.polymer_flag')=='Y':
            missing.append({'chain':row.get('_pdbx_unobs_or_zero_occ_residues.auth_asym_id'),'residue_number':row.get('_pdbx_unobs_or_zero_occ_residues.auth_seq_id'),'residue':row.get('_pdbx_unobs_or_zero_occ_residues.auth_comp_id')})
    out[pdb]={'ligand_id':comp,'chain_geometry':geometry,'unobserved_polymer_residues':missing,'ligand_atoms_found':sum(x['atom_count'] for x in geometry.values()),'protein_contact_residue_count':sum(len(x['pocket_residues']) for x in geometry.values())}
(ROOT/'eligible_cif_audit.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps({p:{'ligand':v['ligand_id'],'atoms':v['ligand_atoms_found'],'contact_residues':v['protein_contact_residue_count'],'unobserved_count':len(v['unobserved_polymer_residues'])} for p,v in out.items()},indent=2))
