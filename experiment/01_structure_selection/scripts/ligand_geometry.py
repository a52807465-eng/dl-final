#!/usr/bin/env python3
"""Calculate ligand centroids, padded boxes and 4.5-A pocket residues from mmCIF."""
import json, math, pathlib, shlex

ROOT=pathlib.Path(__file__).resolve().parents[1]

def loops(path):
    lines=path.read_text().splitlines(); i=0
    while i<len(lines):
        if lines[i].strip().lower()!='loop_': i+=1; continue
        i+=1; keys=[]
        while i<len(lines) and lines[i].strip().startswith('_'):
            keys.append(lines[i].strip().split()[0]); i+=1
        vals=[]
        while i<len(lines):
            s=lines[i].strip()
            if not s or s.startswith('#') or s.lower()=='loop_' or s.startswith('_') or s.lower().startswith('data_'): break
            try: vals.extend(shlex.split(s,comments=False,posix=True))
            except ValueError:
                # Some free-text CIF categories use complex quoting. They are
                # irrelevant to atom_site and unobserved-residue extraction.
                i+=1; continue
            i+=1
        n=len(keys)
        for j in range(0,len(vals)-n+1,n): yield dict(zip(keys,vals[j:j+n]))

def calculate(pdb, comp, cif=None):
    cif=pathlib.Path(cif) if cif else ROOT/'raw'/f'{pdb}.cif'
    rows=list(loops(cif)); atoms=[r for r in rows if '_atom_site.Cartn_x' in r]
    lig=[r for r in atoms if r.get('_atom_site.auth_comp_id')==comp and r.get('_atom_site.type_symbol','').upper() not in {'H','D'}]
    bychain={}
    for a in lig: bychain.setdefault(a['_atom_site.auth_asym_id'],[]).append(a)
    protein=[a for a in atoms if a.get('_atom_site.group_PDB')=='ATOM' and a.get('_atom_site.type_symbol','').upper() not in {'H','D'}]
    result={}
    for chain,ls in bychain.items():
        xyz=[[float(a[f'_atom_site.Cartn_{axis}']) for axis in 'xyz'] for a in ls]
        mins=[min(p[k] for p in xyz) for k in range(3)]; maxs=[max(p[k] for p in xyz) for k in range(3)]
        center=[sum(p[k] for p in xyz)/len(xyz) for k in range(3)]
        near={}
        for a in protein:
            p=[float(a[f'_atom_site.Cartn_{axis}']) for axis in 'xyz']
            if min(sum((p[k]-q[k])**2 for k in range(3)) for q in xyz)<=4.5**2:
                key=(a.get('_atom_site.auth_asym_id'),a.get('_atom_site.auth_seq_id'),a.get('_atom_site.pdbx_PDB_ins_code','?'),a.get('_atom_site.auth_comp_id'))
                near[key]=True
        result[chain]={'atom_count':len(ls),'box_center':center,'box_size':[maxs[k]-mins[k]+8 for k in range(3)],'pocket_residues':[{'chain':c,'residue_number':int(n),'insertion_code':ins,'residue':res} for c,n,ins,res in sorted(near,key=lambda x:(x[0],int(x[1]),x[2]))]}
    # Distances between per-chain centroids for symmetry/duplicate complexes.
    chains=list(result)
    for i,c in enumerate(chains):
        for d in chains[i+1:]:
            result[c].setdefault('centroid_distance_to_other_chains',{})[d]=math.dist(result[c]['box_center'],result[d]['box_center'])
            result[d].setdefault('centroid_distance_to_other_chains',{})[c]=math.dist(result[c]['box_center'],result[d]['box_center'])
    return result

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument('--pdb',default='6O4W')
    ap.add_argument('--ligand',default='E20')
    ap.add_argument('--output',default='ligand_geometry.json')
    ap.add_argument('--cif',help='Read coordinates from this local CIF path')
    args=ap.parse_args()
    out=calculate(args.pdb,args.ligand,args.cif)
    output=pathlib.Path(args.output)
    if not output.is_absolute(): output=ROOT/output
    output.write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(out,indent=2))
