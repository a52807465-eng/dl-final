#!/usr/bin/env python3
"""Build the auditable target-structure selection JSON from collected records."""
import json, pathlib, re
ROOT=pathlib.Path(__file__).resolve().parents[1]; RAW=ROOT/'raw'
load=lambda p: json.loads((RAW/p).read_text())
ids=load('../candidate_ids.json')['pdb_ids']
uniprot=(RAW/'uniprot_P22303.txt').read_text()
seq_lines=uniprot.splitlines(); sq=next(i for i,x in enumerate(seq_lines) if x.startswith('SQ '))
useq=''.join(''.join(re.findall('[A-Z]+',x)) for x in seq_lines[sq+1:] if x.startswith('     '))
ent=load('4M0E_polymer_1.json')['entity_poly']['pdbx_seq_one_letter_code_can']
assert len(useq)==614 and len(ent)==542 and useq[32:574]==ent
geom=json.loads((ROOT/'ligand_geometry.json').read_text())
chem=load('chemcomp_1YL.json'); smiles=chem['rcsb_chem_comp_descriptor']['SMILES_stereo']
search=load('rcsb_search_P22303.json'); rcids={x['identifier'] for x in search['result_set']}
assert len(ids)==79 and search['total_count']==80

# Positive set for the required pharmacology gate: RCSB co-crystal records with
# named, documented AChE inhibitor compounds; excludes apo, PEG/ions, oxime
# reactivators, covalent nerve-agent adducts, and non-human source.
positive=['4BDT','4EY6','4EY7','4M0E','4M0F','6F25','6O4W','6O50','6O52','6ZWE','7D9O','7D9P','7D9Q','7E3H','8AEV']
assert all(x in ids for x in positive)
selected='4M0E'
coords={c:{k:v for k,v in d.items() if k in ('box_center','box_size','pocket_residues')} for c,d in geom.items()}
comparisons=[
 {'pdb_id':'4M0E','resolution_A':2.0,'r_free':0.1961,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'1YL / Dihydrotanshinone I','decision':'Selected; qualifying AChE inhibitor, best resolution among eligible structures; pocket residues modeled.'},
 {'pdb_id':'4EY7','resolution_A':2.3509,'r_free':0.2115,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'E20 / Donepezil','decision':'Alternative; exact reference drug, lower resolution than selected.'},
 {'pdb_id':'4EY4','resolution_A':2.156,'r_free':0.2198,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'none (apo; PE8 is a crystallization additive)','decision':'Rejected at 2-2: no pharmacologically active co-crystal ligand.'},
 {'pdb_id':'6O69','resolution_A':2.081,'r_free':0.2215,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'none','decision':'Rejected at 2-2: apo; title and polymer sequence indicate L380R/F535K engineered mutant.'},
 {'pdb_id':'6NTO','resolution_A':2.052,'r_free':0.1970,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'L2Y / covalent A-230 adduct (194 Da)','decision':'Rejected at 2-2: covalent nerve-agent adduct is not a reversible symptomatic AChE inhibitor or donepezil-like ligand.'},
 {'pdb_id':'5HF5','resolution_A':2.152,'r_free':None,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'DEP / diethyl phosphonate (138 Da; reaction product), plus PE8','decision':'Rejected at 2-2: covalent organophosphate reaction product is not a donepezil-like inhibitor.'}
]

report={
 'uniprot_acc':'P22303','pdb_id':selected,'resolution':2.0,'method':'X-ray diffraction','organism':'Homo sapiens',
 'sequence_status':'engineered',
 'sequence_differences':[
  {'type':'deletion/truncation','pdb_entity':'1','chain_ids':['A','B'],'pdb_seq_length':542,'uniprot_positions_absent':[{'start':1,'end':32},{'start':575,'end':614}],'classification':'expression/crystallization construct truncation; no point mutation, insertion, or disease variant found.','evidence':'Entity sequence is an exact contiguous match to UniProt P22303 positions 33-574; struct_ref_seq_dif category has no records.'}
 ],
 'subtype_assessment':'LOAD의 증상 완화용 표적에는 병적 변이체가 아닌 사람 ACHE 서열이 적절하다. 4M0E는 병적 변이는 없지만 촉매 도메인 발현 절단체이므로 wild type이 아니라 engineered로 분류한다.',
 'ligand_id':'1YL','ligand_name':'Dihydrotanshinone I','ligand_smiles':smiles,
 'reference_drug_comparison':{'reference':'donepezil','reference_pdb_component':'E20','reference_smiles':load('pubchem_donepezil.json')['PropertyTable']['Properties'][0]['SMILES'],'reference_iupac_name':load('pubchem_donepezil.json')['PropertyTable']['Properties'][0]['IUPACName'],'e20_smiles':load('chemcomp_E20.json')['rcsb_chem_comp_descriptor']['SMILES_stereo'],'same_compound':False,'comparison':'PubChem donepezil is C24H29NO3 (CID 3152); RCSB E20 is donepezil. PDB 1YL is C18H14O3 with a different stereochemical SMILES and formula; it is not donepezil. Exact donepezil complex 4EY7 is retained as the cross-validation alternative.'},
 'chain_used':'A; same ligand is present in chains A and B. Chain A is the geometry reference; chain B is reported in ligand_geometry.json.',
 'box_center':{k:round(v,3) for k,v in zip('xyz',geom['A']['box_center'])},
 'box_size':{k:round(v,3) for k,v in zip('xyz',geom['A']['box_size'])},
 'pocket_residues':[f"{x['residue']}:{x['residue_number']}" for x in geom['A']['pocket_residues']],
 'alternative_pdb_id':'4EY7',
 'funnel_log':[
  {'stage':'UniProt DR PDB starting set','count':79,'note':'Entire accession cross-reference list processed; all were collected before filtering.'},
  {'stage':'RCSB Search API cross-check','count':80,'note':'Search returned 80; RCSB-only 13CO, 13CP; UniProt-DR-only 5FOQ. Starting funnel remains the requested UniProt DR list of 79.'},
  {'stage':'2-1 Homo sapiens','count':77,'excluded':2,'excluded_ids':['5FOQ','9F6R']},
  {'stage':'2-2 donepezil or reversible AChE inhibitor co-crystal','count':15,'excluded_from_prior':62,'passing_ids':positive,'note':'Ligand identity/classification from RCSB nonpolymer entity records; additives, apo structures, oxime reactivators, and covalent nerve-agent adducts excluded.'},
  {'stage':'2-3 no missing pocket residues','count':15,'note':'All 15 qualifying CIFs were coordinate-parsed. In each, every residue within 4.5 Å of co-crystal ligand heavy atoms is modeled, and none overlaps a CIF unobserved-polymer-residue record.'},
  {'stage':'2-4 X-ray diffraction','count':15,'note':'All 15 listed eligible records are X-ray entries.'},
  {'stage':'2-5/2-6/2-7 rank','count':1,'selected':'4M0E','note':'2.00 Å, R-free 0.1961; better resolution than exact-donepezil alternative 4EY7 (2.3509 Å, R-free 0.2115).'}
 ],
 'rejected_higher_resolution':[],
 'higher_resolution_check':{'result':'No rejected structure has resolution better than selected 4M0E (2.00 Å). The closest rejected high-resolution entries are 6NTO (2.052 Å; 2-2), 6O69 (2.081 Å; 2-2), and 4EY4 (2.156 Å; 2-2); these are all lower resolution than 4M0E. The required three better-than-selected examples do not exist in the retrieved candidate set.'},
 'comparison_table':comparisons,
 'pocket_missing_residue_check':{'method':'For all 15 2-2 candidates, parsed CIF ligand heavy atoms, computed protein residues within 4.5 Å, and compared those residues with _pdbx_unobs_or_zero_occ_residues.','result':'No unresolved polymer residue overlaps any ligand-contact residue. In selected 4M0E, there are 15 unobserved polymer residues elsewhere in the dimer.'},
 'chain_comparison':{'chain_A_center':geom['A']['box_center'],'chain_B_center':geom['B']['box_center'],'centroid_distance_A':round(geom['A']['centroid_distance_to_other_chains']['B'],3),'note':'The ligand copies occupy separate crystallographic sites; coordinate frames are the same deposited unit cell.'},
 'source_urls':{
  'uniprot_record':'https://rest.uniprot.org/uniprotkb/P22303.txt','rcsb_search':'https://search.rcsb.org/rcsbsearch/v2/query','candidate_entry_template':'https://data.rcsb.org/rest/v1/core/entry/{PDB_ID}','polymer_entity_template':'https://data.rcsb.org/rest/v1/core/polymer_entity/{PDB_ID}/{ENTITY_ID}','nonpolymer_entity_template':'https://data.rcsb.org/rest/v1/core/nonpolymer_entity/{PDB_ID}/{ENTITY_ID}','selected_coordinate_file':'https://files.rcsb.org/download/4M0E.cif','selected_ligand_component':'https://data.rcsb.org/rest/v1/core/chemcomp/1YL','reference_ligand_component':'https://data.rcsb.org/rest/v1/core/chemcomp/E20','alternative_entry':'https://data.rcsb.org/rest/v1/core/entry/4EY7','alternative_coordinate_file':'https://files.rcsb.org/download/4EY7.cif','donepezil_structure':'https://pubchem.ncbi.nlm.nih.gov/compound/3152'
 },
 'raw_data_directory':'raw/','coordinate_script':'scripts/ligand_geometry.py','coordinate_calculation':'scripts/ligand_geometry.py','eligible_candidate_coordinate_audit':'eligible_cif_audit.json','limitations':['R-free for rejected structures without a CIF among the comparison examples is null; core entry JSON does not expose R-free.','RCSB Search API cross-check and UniProt DR list differ by three IDs as recorded above.','The requested rejected_higher_resolution minimum cannot be met because 4M0E has the best retrieved resolution in the 79-entry UniProt DR set.']
}
(ROOT/'target_structure_ACHE.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
