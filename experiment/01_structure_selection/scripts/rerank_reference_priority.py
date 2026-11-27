#!/usr/bin/env python3
"""Rerank cached eligible structures using reference-drug priority (no network)."""
import json, pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
R=ROOT/'raw'
report=json.loads((ROOT/'target_structure_ACHE.json').read_text())
geometry=json.loads((ROOT/'ligand_geometry.json').read_text())
e20=json.loads((R/'chemcomp_E20.json').read_text())

# Cached primary records show three qualifying exact-donepezil complexes.
exact=[
 {'pdb_id':'4EY7','resolution_A':2.3509,'r_free':0.2115,'ligand_id':'E20'},
 {'pdb_id':'6O4W','resolution_A':2.35,'r_free':0.2120,'ligand_id':'E20'},
 {'pdb_id':'7E3H','resolution_A':2.45,'r_free':0.2242,'ligand_id':'E20'}]
selected=min(exact,key=lambda x:x['resolution_A'])
assert selected['pdb_id']=='6O4W'
entry=json.loads((R/'6O4W_entry.json').read_text())
poly=json.loads((R/'6O4W_polymer_1.json').read_text())
assert entry['rcsb_entry_info']['experimental_method']=='X-ray'
assert poly['rcsb_polymer_entity_container_identifiers']['uniprot_ids']==['P22303']
assert poly['entity_poly']['pdbx_seq_one_letter_code_can'][3:] == ''.join(
    ''.join(c for c in line if c.isalpha()) for line in (R/'uniprot_P22303.txt').read_text().split('SQ   SEQUENCE',1)[1].split('//',1)[0].splitlines()[1:] if line.startswith('     ')
)[31:578]

report.update({
 'pdb_id':'6O4W','resolution':2.35,'method':'X-ray diffraction','organism':'Homo sapiens',
 'sequence_status':'engineered',
 'sequence_differences':[
  {'type':'expression_tag/insertion','residues':'GPL','entity_sequence_positions':[1,2,3],'pdb_auth_residue_numbers':[-2,-1,0],'chain_ids':['A','B'],'struct_ref_seq_dif_details':'expression tag','disease_related':False,'polymorphism':False,'classification':'expression tag for recombinant protein'},
  {'type':'N-terminal truncation','uniprot_positions_absent':{'start':1,'end':31},'chain_ids':['A','B'],'classification':'expression/crystallization construct; reference alignment begins at UniProt 32','disease_related':False,'polymorphism':False},
  {'type':'C-terminal truncation','uniprot_positions_absent':{'start':579,'end':614},'chain_ids':['A','B'],'classification':'expression/crystallization construct; reference alignment ends at UniProt 578','disease_related':False,'polymorphism':False}
 ],
 'subtype_assessment':'LOAD 증상 완화 표적에는 병적 변이가 없는 사람 ACHE 서열이 적절하다. 6O4W에는 GPL 발현 태그와 촉매 도메인 절단이 있으므로 wild type이 아닌 engineered 구조다.',
 'ligand_id':'E20','ligand_name':'1-BENZYL-4-[(5,6-DIMETHOXY-1-INDANON-2-YL)METHYL]PIPERIDINE',
 'ligand_smiles':e20['rcsb_chem_comp_descriptor']['SMILES_stereo'],
 'chain_used':'A; E20 is present in chains A and B. Chain A is used for box and pocket calculations; chain B coordinates are recorded in ligand_geometry.json.',
 'box_center':{k:round(v,3) for k,v in zip('xyz',geometry['A']['box_center'])},
 'box_size':{k:round(v,3) for k,v in zip('xyz',geometry['A']['box_size'])},
 'pocket_residues':[f"{x['residue']}:{x['residue_number']}" for x in geometry['A']['pocket_residues']],
 'alternative_pdb_id':'4EY7',
 'reference_drug_comparison':{'reference':'donepezil','reference_smiles':json.loads((R/'pubchem_donepezil.json').read_text())['PropertyTable']['Properties'][0]['SMILES'],'pdb_component':'E20','pdb_component_smiles':e20['rcsb_chem_comp_descriptor']['SMILES_stereo'],'same_compound':True,'comparison':'The selected E20 component name and structure match donepezil; PubChem donepezil and RCSB E20 are both C24H29NO3. The cached 1YL ligand from previous selection 4M0E is C18H14O3 and is a different AChE inhibitor.'},
 'funnel_log':[
  {'stage':'UniProt DR PDB starting set','count':79,'note':'Cached full UniProt cross-reference list; no new lookup.'},
  {'stage':'RCSB Search API cross-check','count':80,'note':'Cached result: RCSB-only 13CO and 13CP; UniProt-DR-only 5FOQ.'},
  {'stage':'2-1 Homo sapiens','count':77,'excluded':2,'excluded_ids':['5FOQ','9F6R']},
  {'stage':'2-2 donepezil or same-mechanism reversible AChE inhibitor','count':15,'passing_ids':report['funnel_log'][3]['passing_ids'],'note':'Reused the cached ligand/entity classification.'},
  {'stage':'2-3 no missing pocket residues','count':15,'note':'Reused eligible_cif_audit.json; ligand-contact residues in all 15 CIFs are modeled.'},
  {'stage':'2-4 X-ray diffraction','count':15,'note':'All 15 eligible candidates are X-ray entries.'},
  {'stage':'2-5 reference drug itself prioritized','count':3,'passing_ids':['4EY7','6O4W','7E3H'],'note':'All three contain the exact E20/donepezil component; all other 12 eligible structures rank below this tier regardless of resolution.'},
  {'stage':'2-6 best resolution within exact-reference tier','count':1,'selected':'6O4W','note':'6O4W 2.35 Å; 4EY7 2.3509 Å; 7E3H 2.45 Å. 2-7 is not needed to break the resolution ranking.'}
 ],
 'rejected_higher_resolution':[
  {'pdb_id':'4M0E','resolution':2.0,'ligand_id':'1YL','failed_required_condition':None,'rejected_at':'2-5 ranking','reason':'Passes mandatory conditions and is higher resolution, but 1YL is a different AChE inhibitor. Exact donepezil E20 structures rank above it under revised 2-5.'},
  {'pdb_id':'6NTO','resolution':2.052,'ligand_id':'L2Y','failed_required_condition':'2-2','reason':'Covalent A-230 nerve-agent adduct; not donepezil or the specified reversible AChE-inhibitor mechanism.'},
  {'pdb_id':'6O69','resolution':2.081,'ligand_id':None,'failed_required_condition':'2-2','reason':'Apo structure with no pharmacologically active co-crystal ligand.'},
  {'pdb_id':'5HF5','resolution':2.152,'ligand_id':'DEP','failed_required_condition':'2-2','reason':'Covalent organophosphate reaction-product complex; DEP is 138 Da and not a donepezil-like reversible inhibitor.'},
  {'pdb_id':'4EY4','resolution':2.156,'ligand_id':None,'failed_required_condition':'2-2','reason':'Apo structure; PE8 is a crystallization additive, not an active-site drug ligand.'}
 ],
 'higher_resolution_check':{'result':'Five higher-resolution structures are reported above. 4M0E is retained because it passes mandatory conditions but loses at the revised 2-5 ligand-preference rank; the others fail 2-2.'},
 'comparison_table':[
  {'pdb_id':'6O4W','resolution_A':2.35,'r_free':0.2120,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'E20 / Donepezil','decision':'Selected; exact reference drug and best resolution among exact-drug complexes.'},
  {'pdb_id':'4EY7','resolution_A':2.3509,'r_free':0.2115,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'E20 / Donepezil','decision':'Alternative; exact reference drug, 0.0009 Å lower resolution; lower R-free does not break the higher-priority resolution ranking.'},
  {'pdb_id':'7E3H','resolution_A':2.45,'r_free':0.2242,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'E20 / Donepezil','decision':'Exact-reference tier; lower resolution than selected.'},
  {'pdb_id':'4M0E','resolution_A':2.0,'r_free':0.1961,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'1YL / Dihydrotanshinone I','decision':'Higher resolution but ranked below exact donepezil complexes at 2-5.'},
  {'pdb_id':'6NTO','resolution_A':2.052,'r_free':0.1970,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'L2Y / covalent A-230 adduct','decision':'Rejected at 2-2.'},
  {'pdb_id':'6O69','resolution_A':2.081,'r_free':0.2215,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'none (apo; L380R/F535K mutant)','decision':'Rejected at 2-2.'},
  {'pdb_id':'5HF5','resolution_A':2.152,'r_free':None,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'DEP / diethyl phosphonate reaction product','decision':'Rejected at 2-2.'},
  {'pdb_id':'4EY4','resolution_A':2.156,'r_free':0.2198,'method':'X-ray diffraction','organism':'Homo sapiens','ligand':'none (apo)','decision':'Rejected at 2-2.'}
 ],
 'pocket_missing_residue_check':{'method':'Reused 6O4W CIF and eligible_cif_audit.json; compare ligand-contact residues within 4.5 Å against unobserved-polymer-residue records.','result':'No unresolved residue overlaps the E20 contact shell in chains A or B.'},
 'chain_comparison':{'chain_A_center':geometry['A']['box_center'],'chain_B_center':geometry['B']['box_center'],'centroid_distance_A':round(geometry['A']['centroid_distance_to_other_chains']['B'],3),'note':'Both E20 copies are in the deposited coordinate frame; chain A defines the box.'},
 'source_urls':{
  'uniprot_record':'https://rest.uniprot.org/uniprotkb/P22303.txt','rcsb_search':'https://search.rcsb.org/rcsbsearch/v2/query','selected_entry':'https://data.rcsb.org/rest/v1/core/entry/6O4W','selected_polymer_entity':'https://data.rcsb.org/rest/v1/core/polymer_entity/6O4W/1','selected_ligand_entity':'https://data.rcsb.org/rest/v1/core/nonpolymer_entity/6O4W/3','selected_coordinate_file':'https://files.rcsb.org/download/6O4W.cif','ligand_component':'https://data.rcsb.org/rest/v1/core/chemcomp/E20','donepezil_structure':'https://pubchem.ncbi.nlm.nih.gov/compound/3152','alternative_entry':'https://data.rcsb.org/rest/v1/core/entry/4EY7','alternative_coordinate_file':'https://files.rcsb.org/download/4EY7.cif','previous_selection_entry':'https://data.rcsb.org/rest/v1/core/entry/4M0E','previous_selection_coordinate_file':'https://files.rcsb.org/download/4M0E.cif'},
 'raw_data_directory':'raw/','coordinate_script':'scripts/ligand_geometry.py','coordinate_calculation':'scripts/ligand_geometry.py --pdb 6O4W --ligand E20','eligible_candidate_coordinate_audit':'eligible_cif_audit.json',
 'limitations':['All ranking and sequence evidence were read from existing raw/ files; no new network queries were made.','Resolution values distinguish 6O4W (2.35 Å) from 4EY7 (2.3509 Å); R-free is lower for 4EY7 but is subordinate to resolution under the revised order.']
})
(ROOT/'target_structure_ACHE.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
