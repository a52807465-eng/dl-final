# 2단계 구조 선정 — GluN1 (GRIN1, Q05586)

## 판정 상태

검색에서 인간 X-ray LBD/절편 구조와 이종 NMDA 수용체 채널 차단제 복합체를 확인했다. 발견된 후보 조합에는 2-1(인간), 2-2(메만틴 또는 동일 작용기전 채널 차단제), 2-4(X-ray)를 동시에 만족하는 구조가 없다. 따라서 현 단계 판정은 **조건 충족 구조 없음**이며, cryo-EM 또는 이종 구조를 primary로 승격하지 않았다.

판정에 필요한 값은 RCSB structure summary page에서 확인했다. 확보하지 못한 CIF 항목은 선정 구조가 없어 판정에 사용되지 않는다. 따라서 **조건 충족 구조 없음 / 타깃 구조적 한계** 판정은 확정이다. sequence status, `struct_ref_seq_dif`, 포켓 잔기 결손 검사, 리간드 SMILES 및 R-free 동률 판정은 선정 구조가 없어 해당 없음이다.

## 6-2 분기 검증 (b)

(a)는 적용 불가다. 개별 조건을 만족하는 구조와 근접 구조 후보는 JSON에 기록했다. 대표 near-miss는 X-ray로 채널 차단제 MK-801이 결합한 *Xenopus laevis* GluN1/GluN2B 구조 5UN1 및 4TLM이다. 두 구조는 생물종 조건 2-1에서 탈락한다. 메만틴 자체가 결합한 7SAD와 동일 기전 차단제인 ketamine/PCP 구조 7SAC/7SAB는 *Rattus norvegicus* cryo-EM 복합체로 2-1과 2-4에서 탈락한다.

현 검색 결과는 **조건 과잉 제약 아님 / 타깃의 구조적 한계**를 지지한다. 양립 불가 조합은 인간 생물종(2-1) + 채널 차단제 공결정(2-2) + X-ray(2-4)다. 인간 Q05586 X-ray 기록은 LBD 조각 또는 펩타이드 구조이며, 채널 차단제 공결정 구조는 현재 확인된 범위에서 이종 구조(cryo-EM 또는 이종 X-ray)로 나타났다.

판정에 사용한 실험 방법, 생물종, 해상도, 리간드 정체의 출처는 각 RCSB structure summary page다. 재시도 실패 내역은 [retrieval_failures.md](../experiment/02_structure_selection/raw/retrieval_failures.md)에 기록했다.

## 후보 비교

| PDB | 기록된 타깃/종 | 기법 | 공결정 물질/작용 | 결론 |
|---|---|---|---|---|
| 5UN1 | GluN1/GluN2B, *Xenopus laevis* | X-ray | MK-801, 채널 차단제 | 2-1 탈락; X-ray 근접 구조 |
| 4TLM | GluN1/GluN2B, *Xenopus laevis* (발현계 *Homo sapiens*) | X-ray, 3.77 Å; R-free 0.292 (depositor) / 0.297 (DCC) | MK-801, NMDA 채널 차단제 | 2-1 생물종에서 탈락; 리간드 무관 |
| 7SAD | GluN1a/GluN2B, *Rattus norvegicus* | cryo-EM | 메만틴 | 2-1, 2-4 탈락; 참조약물 near-miss |
| 7SAC | GluN1a/GluN2B, *Rattus norvegicus* | cryo-EM | S-(+)-ketamine | 2-1, 2-4 탈락; 동일 기전 near-miss |
| 7SAB | GluN1a/GluN2B, *Rattus norvegicus* | cryo-EM | phencyclidine (PCP) | 2-1, 2-4 탈락; 동일 기전 near-miss |
| 9GJ1 | GluN1 human Q05586 cross-reference | X-ray | LBD fragment complex; channel pore 미포함 | 2-2 및 포어 pocket 요건 미충족 후보 |

표의 실험 방법, 생물종, 해상도, 리간드 정체 및 4TLM R-free 수치는 RCSB structure summary page 기준이다.

## 원본 조회 실패 및 완료 범위

제한 사항: 값은 RCSB structure summary page 기준이며 CIF 원본 재확인은 하지 않았다.

## 출처

- [UniProt Q05586](https://rest.uniprot.org/uniprotkb/Q05586.txt)
- [RCSB 5UN1](https://www.rcsb.org/structure/5UN1), [4TLM](https://www.rcsb.org/structure/4TLM) (structure summary page)
- [RCSB 7SAA](https://www.rcsb.org/structure/7SAA), [7SAB](https://www.rcsb.org/structure/7SAB), [7SAC](https://www.rcsb.org/structure/7SAC), [7SAD](https://www.rcsb.org/structure/7SAD)
- [RCSB 9GJ1](https://www.rcsb.org/structure/9GJ1)
- [RCSB Data API](https://data.rcsb.org/rest/v1/core/entry/{PDB_ID}), [RCSB CIF download](https://files.rcsb.org/download/{PDB_ID}.cif)
