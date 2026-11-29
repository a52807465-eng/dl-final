# GRIN1 source retrieval failures

Run date: 2026-11-29 (Asia/Seoul)

The configured shell could not resolve the public data hosts. The required retry policy was followed (initial request plus two retries); retrieval stopped after repeated failure.

| Source | Request | Result |
|---|---|---|
| UniProt REST | `https://rest.uniprot.org/uniprotkb/Q05586.txt` | 3/3 DNS failures: `Could not resolve host: rest.uniprot.org` |
| RCSB CIF | `https://files.rcsb.org/download/5UN1.cif` | 3/3 DNS failures: `Could not resolve host: files.rcsb.org` |
| RCSB CIF | `https://files.rcsb.org/download/7SAD.cif` | 3/3 DNS failures: `Could not resolve host: files.rcsb.org` |
| RCSB Data API | `https://data.rcsb.org/rest/v1/core/entry/{PDB_ID}` | Browser retrieval unavailable for API endpoint |

Therefore no raw API/CIF files were downloaded. Exact CIF resolution/R-free, ligand component IDs and SMILES, `struct_ref_seq_dif`, coordinate calculations, and residue-level missing-pocket audits remain unverified. No values were inferred into those fields.

The web search layer did provide UniProt cross-reference lines and RCSB entry summaries. Those are evidence for candidate discovery only and are not substitutes for the requested raw-source checks.

실패한 조회 항목은 선정 구조가 없어 이번 판정에 사용되지 않음. CIF 원본은 2단계 전처리(AChE)에서 필요하며 그때 로컬에서 확보한다.
