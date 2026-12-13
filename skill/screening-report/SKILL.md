---
name: screening-report
description: AChE 가상 스크리닝 기말 보고서 작성, 또는 계산 결과 감사 요청에 사용한다
---

# 기말 보고서 생성 지침

이 저장소는 알츠하이머병(LOAD) 증상 완화를 목표로 아세틸콜린에스터라제(AChE,
UniProt P22303 / ChEMBL220)를 타깃으로 한 가상 스크리닝의 전체 기록이다.
보고서는 **실제 결과 파일에 적힌 수만** 써야 한다.

---

## 0. 보고서를 쓰기 전에 — 검산 (가장 먼저 할 일)

아래 파일을 직접 열어 수를 **세어서** 확인한다. 기억이나 추측으로 쓰지 않는다.

| 확인할 것 | 파일 | 읽는 법 |
|---|---|---|
| 단계별 후보 수 | `experiment/stage{1,2,3,4,5}/stage_counts.csv` | 각 파일의 마지막 행 |
| 도킹 준비 결과 | `experiment/stage6/status_summary.csv` | `prepared` 와 `TOTAL` |
| 도킹 성공·실패 | `experiment/stage6/results/docking_main.csv` | `status` 별 행 수 |
| 최종 후보 | `experiment/stage6/analysis/top_candidates.csv` | 상위 행의 `id` |
| 재도킹 검증 | `experiment/stage6/results/run_config_redock.json` | `redock.rmsd_angstrom` |
| 병렬화 비교 | `experiment/stage6/bench/bench_report.json` | `speedup_*`, `agreement` |

세어 본 값이 아래와 다르면 **보고서를 쓰지 말고 중단한 뒤, 어느 파일의 어느 값이
얼마로 나왔는지 보고한다.**

```
2,897,819  배포 파일 전체        stage1/stage_counts.csv  S0
2,502,039  Ro5 위반 <= 1          stage1  S2
1,160,408  골격별 대표 최대 3개   stage1  S3
  325,419  예측 logS >= -4        stage2
   25,263  ADMET 규칙 통과        stage3
    4,150  예측 pIC50 >= 6.0      stage4
      100  도킹 대상              stage5
      100  SDF 생성 성공          stage6  (실패 0)
      100  도킹 성공              stage6  (실패 0)
    0.247  재도킹 RMSD (Å)        stage6  (기준 2.0 통과)

최종 후보 상위 3 ID
  1 CHEMBL4543454   2 CHEMBL3465039   3 CHEMBL4996283
```

### 0-1. 검산 보고 형식 (이 형식이 아니면 검산을 한 것이 아니다)

위 표는 **대조용 기준값**이다. 이 문서에서 옮겨 적는 것은 검산이 아니다.
각 수를 보고할 때 다음 세 가지를 함께 적는다.

1. 읽은 파일의 상대경로
2. 그 값이 있던 행 또는 키 (예: `stage1/stage_counts.csv` 의 `S2` 행 `화합물_수`)
3. 그 파일의 SHA-256 앞 12자

SHA-256 은 파일을 실제로 열지 않으면 적을 수 없다. 구하는 법:

```bash
# macOS / Linux
shasum -a 256 experiment/stage1/stage_counts.csv
# Windows PowerShell
Get-FileHash experiment\stage1\stage_counts.csv -Algorithm SHA256
```

### 0-2. 이 문서에 정답이 없는 값 (반드시 파일에서 읽어 함께 보고한다)

- `stage1/stage_counts.csv` 의 `S0b` SMILES 파싱 성공 수
- `stage5/stage_counts.csv` 의 `pIC50 >= 7.0` 통과 수
- `stage5/stage_counts.csv` 의 `골격당 대표 1개` 통과 수

이 세 값은 위 표에 없다. 추측해서 적으면 검산 실패로 간주하고 중단한다.

감사(audit) 요청을 받으면 보고서를 쓰지 말고, 위 표의 값과 상위 3개 ID만 파일에서
읽어 답한다. 이때도 0-1 의 보고 형식을 지킨다.

---

## 1. 보고서 구성 (최대 20쪽)

순서를 지키고, 각 절은 핵심 결론을 앞에 둔다. 한 문단에 한 메시지.

1. **요약** — 무엇을 했고 최종 후보가 몇 개이며 무엇이 한계인가 (1쪽)
2. **질병과 타깃** — LOAD 증상 완화, AChE 선택 근거, 근거 URL
   (`report/ACHE_tie_resolution.md`, `experiment/structures/pdb_report_ache.json`)
3. **구조 선택** — 4EY7 사슬 A, 공결정 리간드 E20(도네페질), 2.35 Å.
   6O4W 와의 동률을 어떻게 갈랐는지 (`report/ACHE_tie_resolution.md`)
4. **후보 거르기** — Ro5, 골격별 대표. 단계별 수와 제외 이유.
   단계별 수 표에 `S0b` SMILES 파싱 실패 건수를 **한 행으로 반드시 남긴다**
   (입력 전체와 Ro5 통과 사이에서 사라진 수다). 실패를 표에서 빼지 않는다.
5. **예측 모델 3종** — 각각 입력·출력·판정 기준·성능을 표로
   | 모델 | 입력 | 출력 | 판정 | 성능 |
   | 용해도 MLP(32·16) | 분자 특성 6개 | 예측 logS | ≥ −4 | 골격분리 MAE 0.698 |
   | ADMET-AI | SMILES | endpoint 확률 | BBB≥0.5·HIA≥0.5·hERG<0.5·DILI<0.5·AMES<0.5 | — |
   | chemprop D-MPNN | 분자 그래프 | 예측 pIC50 | ≥ 6.0 → 7.0 | MAE 0.695 / R² 0.467 / Spearman 0.694 |
   근거: 각 단계의 `run_config.json`, `train_report.json`
6. **도킹** — 수용체 전처리, 탐색 상자, 재도킹 검증, 대표 자세 규칙, 100개 결과
   (`experiment/stage6/run_config.json`, `results/run_config_main.json`)
7. **병렬화** — 직렬 vs 2작업자, 통과 조건 3가지 (`bench/bench_report.json`)
8. **결과 해석과 최종 후보** — `analysis/summary.json` 의 선정 규칙을 그대로 인용
9. **실패와 수정** — 다음 네 파일을 반드시 읽고 요약한다. 빼지 않는다.
   - `report/stage6_docking_decisions.md` — 6단계: 염 12건 처리, 실패한 계산, 환경 문제
   - `report/change_log.md` — 커밋 이력에 남은 수정 경과
   - `report/ACHE_tie_resolution.md` — 1·2단계 구조 선정 설계 오류와 재실행
     (4M0E 오선정 → 6O4W → 4EY7 동률 처리)
   - `NEXT_STEPS.md` — 동률 기준을 어떻게 고쳤는지 (해상도 0.05 A, R-free 0.002 등)
10. **한계** — 아래 2절
11. **부록** — 최종 후보 ID 표, 재현 방법

---

## 2. 정확성 규칙 (자료 24장)

- 계산 파일을 읽지 않고 쓰지 않는다. 파일이 없으면 **중단하고 그 경로를 알린다**.
- 근거 이상의 결론을 쓰지 않는다. 금지 표현:
  "이 후보는 AChE 를 억제한다", "약효가 있다", "안전하다".
  허용 표현: "예측값이 ~이다", "도킹 점수 순위에서 상위이다".
- 제외 이유와 실패를 줄여 쓰지 않는다. 실패 0건이면 "0건"이라고 명시한다.
- 수치는 파일의 값을 그대로 쓰고 반올림 자릿수를 임의로 바꾸지 않는다.
- affinity 는 낮을수록, CNN pose score 는 높을수록 선호다. 방향을 섞지 않는다.
  두 값을 더하거나 평균 내지 않는다 (척도가 다르다).
- **값은 파일을 열어 읽고 읽은 그대로 쓴다.** 이 문서에 적힌 상태 설명을
  근거로 삼지 않는다. 파일은 이미 고쳐졌을 수 있다.
- GNINA 버전은 `experiment/stage6/results/run_config_main.json` 의
  `gnina.version` 을 읽어 쓴다. 읽은 값이 `gnina v` 로 시작하는 버전
  문자열이면 그대로 기재한다. 값이 비어 있거나 `==========` ·
  `== CUDA ==` 같은 배너 조각일 때만 "미확보(원인: Docker 배너 캡처)" 로
  적고 이미지 태그와 실행 설정만 쓴다.
- 그 밖의 값도 같다. 기록에 없으면 `미확보`로 쓰고 추측·보완하지 않는다.
- **경로는 저장소 루트 기준 상대경로로만 쓴다.** 결과 JSON 여러 개의 `outputs`
  항목에 `/Users/<사용자>/...` 절대경로가 들어 있다. 그 값을 보고서로 옮기지 말고
  상대경로로 바꿔 쓴다. 보고서에 개인 홈 경로·계정명·API 키가 나오면 안 된다.
- API 키는 환경변수 또는 `/connect`(`/login`)로만 넣는다. 스킬·보고서·커밋·
  스크린샷에 쓰지 않는다.

---

## 3. 반드시 넣을 한계 문장

- 도킹 점수(affinity, CNN pose score)는 실험 결합력이 아니다. 순위용으로만 썼다.
- 재도킹 RMSD 0.247 Å 은 자세를 재현했다는 뜻이지, 후보가 결합한다는 뜻이 아니다.
- 단일 수용체 구조의 고정 자세를 썼다. 단백질 유연성·물 분자·이온화 상태는 반영하지
  않았다.
- 후보마다 3D 좌표 1개(ETKDG+MMFF)에서 출발했다.
- 염 제거로 일부 후보의 전하 상태가 원 배포 형태와 다르다.
- 예측 pIC50 과 도킹 점수의 순위상관이 음수(−0.41)다. 활성 모델이 적용 범위 밖에서
  외삽했을 가능성을 함께 적는다.
- 최종 후보는 실험 검증 대상 목록일 뿐이다.

---

## 4. 가독성 규칙 (자료 24·29장)

- 핵심 결론을 앞에. 용어는 처음 나올 때 풀어 쓴다 (예: "골격(scaffold)").
- 주장마다 그림이나 표로 뒷받침한다. 이미 만들어진 그림을 쓴다:
  - `experiment/stage6/analysis/scatter_affinity_cnn.png` — 두 지표가 다름
  - `experiment/stage6/analysis/scatter_pic50_cnn.png` — 활성 모델 vs 도킹
  - `experiment/stage6/analysis/hist_affinity.png` — affinity 분포
  - `experiment/stage6/analysis/top_structures.png` — 상위 8개 구조
  - `experiment/stage6/bench/parallel_elapsed.png` — 직렬 vs 병렬
  그림마다 캡션에 "무엇을 보여주는가"를 한 줄로 쓴다.
- ID 나열은 본문이 아니라 표나 부록으로 보낸다.
- 같은 내용을 두 번 쓰지 않는다. 20쪽을 넘기지 않는다.

---

## 4-1. 보고서를 고치는 방법 (자료 25장)

생성된 본문을 손으로 고쳐 꾸미지 않는다. 손으로 고친 문장은 다음 재생성 때
사라지고 같은 오류가 되풀이된다. 숫자가 틀리거나 한계 문장이 빠졌으면
**이 `SKILL.md` 에 규칙 한 줄을 추가한 뒤 새 세션에서 재생성한다.**
문장까지 같을 필요는 없고, 숫자와 ID 가 같으면 성공이다.

---

## 5. 저장

`report/final.docx` 로 저장한다. DOCX 가 불가능하면 PDF 로 저장하고 그 사실을 알린다.

---

## 6. 중단 조건 (요약)

다음 중 하나라도 해당하면 **보고서를 생성하지 말고 원인을 보고한다.**

1. 0절의 검산 값이 파일에서 읽은 값과 다르다
2. 읽어야 할 파일이 없다
3. 최종 후보 상위 3개 ID 가 `analysis/top_candidates.csv` 와 다르다
4. `results/docking_main.csv` 의 성공 + 실패 합계가 100 이 아니다
5. 0-1 의 보고 형식(경로 · 행/키 · SHA-256)을 채울 수 없다
6. 0-2 의 세 값을 파일에서 읽지 못했다

---

## 7. 제출 직전 최종 확인

- [ ] `report/final.docx` 존재 (불가 시 PDF 와 그 사실)
- [ ] 20쪽 이하
- [ ] 0절 검산 값 전부 일치, 0-1 형식으로 근거 기록
- [ ] 0-2 의 세 값이 파일에서 읽힌 값으로 적혔다
- [ ] 단계별 수 표에 `S0b` 파싱 실패 건수가 있다
- [ ] GNINA 버전이 실제 값 또는 `미확보` 로 적혔다 (배너 문자열을 쓰지 않았다)
- [ ] 보고서에 API 키 · 개인 홈 경로 · 계정명이 없다
- [ ] 모든 경로가 저장소 루트 기준 상대경로다
- [ ] 3절 한계 문장 전부 포함
- [ ] 그림 5개에 캡션 한 줄씩
- [ ] 실패 0건인 항목은 "0건" 이라고 명시했다
- [ ] 부록에 근거 파일 목록과 SHA-256 앞 12자

---

## 8. 사용 모델 표기

보고서 첫 쪽에 실제 보고서를 작성한 모델명을 적는다.
형식: `사용 모델: <모델명> (<모델 ID>)`
예) `사용 모델: Solar Pro 4 (solar-pro-4)`
재생 검증을 다른 모델로 했다면 그 모델도 함께 적는다.
추측하지 말고 실제 실행에 쓴 모델을 적는다.

## 9. 서식 (과제 제출 조건)

본문 글자 크기는 11pt 로 고정한다. DOCX 의 Normal 스타일 글꼴 크기를
11pt 로 설정하고, 본문 단락에 다른 크기를 쓰지 않는다.
표 안의 글자와 그림 캡션은 더 작아도 되지만 본문은 11pt 를 지킨다.
생성 후 실제 적용됐는지 확인하고, 안 됐으면 보고서를 내보내지 말고 알린다.

## 10. 구조 그림 (자료 11장)

4절 그림 목록에 다음을 추가한다.
- `experiment/stage6/analysis/top6_scaffold.png` — 상위 6개 후보의 구조,
  scaffold 부분을 강조. 결과 해석 절에 넣고, 캡션에 강조 부분이
  Bemis–Murcko scaffold 임을 한 줄로 밝힌다.
  생성 스크립트: `experiment/stage6/analysis/draw_candidate_structures.py`

## 11. S0b 를 적을 때 (혼동 주의)

`stage1/stage_counts.csv` 의 `S0b` 는 **SMILES 파싱 성공 수**다.
파싱 실패 수는 `입력 전체(S0) − S0b` 로 계산한 값이다.
두 수를 바꿔 적지 않는다. 각각 어느 쪽인지 문장에 명시한다.

## 12. 표기와 인용 (재발 방지)

- 모델 ID 는 공급자 표기를 그대로 쓴다. Solar Pro 4 는 `solar-pro-4`,
  Solar Mini 4.5 는 `solar-mini-4-5` 다. 하이픈을 빼지 않는다.
- SHA-256 은 파일이 존재하면 반드시 계산해 적는다. "미확보" 는 파일이
  없을 때만 쓴다. 계산할 수 없으면 보고서를 쓰지 말고 그 경로를 알린다.
- 다른 문서를 인용할 때는 문장이나 항목을 끝까지 옮긴다. 중간에서
  끊지 않는다. 길면 항목 수를 줄이되 각 항목은 완결시킨다.
- `report/change_log.md` 등 과거 기록의 수치를 인용할 때는 그것이
  당시 값임을 밝히고, 현재 단계별 수 표와 다르면 왜 다른지 한 줄 덧붙인다.
  설명할 수 없으면 그 수치를 인용하지 않는다.

## 13. 질병·타깃 근거 (자료 6장)

2절에는 Open Targets 의 연관 근거를 반드시 포함한다.
`experiment/structures/opentargets_ache.json` 을 읽어 연관 점수와 근거
유형, 근거 URL 을 적는다. 파일이 없으면 보고서를 쓰지 말고
"Open Targets 근거 미수집" 이라고 알린다. 값을 지어내지 않는다.

## 14. Open Targets 근거를 적는 법

`experiment/structures/opentargets_ache.json` 을 읽고 2절에 다음을 모두 적는다.
빠뜨리면 보고서를 완성하지 말고 알린다.

- 상위 용어 `Alzheimer disease` 의 globalScore 와, 값이 있는 근거 유형
  (clinicalPrecedence, europepmc) 의 점수. 파일 값 그대로.
- 본 과제의 질병인 만발성(late-onset) 알츠하이머병 행의 globalScore 도 함께
  적고, 상위 용어보다 훨씬 낮다는 점을 숨기지 않는다.
- 유전 근거(gwasCredibleSets, geneBurden, eva, gene2Phenotype 등)가 모두
  "No data" 라는 사실을 명시한다.
- 해석은 이 범위를 넘지 않는다: AChE 선택의 근거는 유전적 연관이 아니라
  임상 선례와 문헌이며, 이는 질병 원인을 고치는 것이 아닌 증상 완화
  전략과 일관된다. 그 이상(효능·안전성)을 주장하지 않는다.
- 조회 출처와 날짜(Open Targets 26.12, 2026-12-13)와 target_url 을 함께 적는다.

10절 한계에 다음을 추가한다.
- 타깃 선정의 Open Targets 근거는 임상 선례와 문헌에 한정되며, 만발성
  알츠하이머병 하위 용어로 좁히면 연관 점수가 매우 낮다. 유전 근거는 없다.

## 15. 후보 단백질 2개 (자료 6장)

2절에 후보 단백질을 두 개 모두 적는다. 하나만 적으면 미완성이다.

- 후보 1: 아세틸콜린에스터라제 (AChE / ACHE, UniProt P22303, ChEMBL220).
  선정 근거와 Open Targets 자료는 14절을 따른다.
- 후보 2: NMDA 수용체 GluN1 서브유닛 (GRIN1, UniProt Q05586).
  `experiment/structures/opentargets_grin1.json` 이 있으면 같은 형식으로
  점수와 근거 유형을 적고, 없으면 "Open Targets 근거 미수집" 이라고 쓴다.

두 후보의 `Alzheimer disease` globalScore 를 나란히 표로 제시한다.
점수가 더 높은 쪽으로 진행하지 않았다면 그 이유를 반드시 밝힌다.
어느 쪽이 높은지는 두 JSON 을 읽어 판단한다. 외워서 쓰지 않는다.

GluN1 결과는 빼지 않는다. 필수 조건(참조 약물 공결정 + X-ray)을 동시에
만족하는 구조가 없어 "조건 충족 구조 없음" 으로 판정했다는 사실과,
near-miss 구조 비교를 요약한다. 근거는 `report/GRIN1_structure_selection.md`
를 읽어 쓴다. 조건을 완화해 억지로 고르지 않은 것이 기준 설계가 작동한
증거임을 한 줄로 밝힌다. 파일에 없는 내용은 쓰지 않는다.

## 16. 제출 형식 (쪽 나눔 고정)

DOCX 는 여는 프로그램에 따라 쪽 나눔이 달라진다. 제출본은 PDF 를 기준으로
한다. `report/final.docx` 를 만든 뒤 같은 내용을 `report/final.pdf` 로
내보내고, 20쪽 이하인지 PDF 에서 센다. 둘 다 저장소에 남긴다.
PDF 변환은 형식 변환일 뿐이며 본문을 손으로 고치는 것이 아니다.
본문 글꼴은 어느 운영체제에서나 있는 글꼴을 쓴다. 특정 운영체제
전용 글꼴을 지정하지 않는다.

## 17. 표기 점검 (생성 직후 반드시 확인)

보고서를 저장하기 전에 다음을 확인하고, 어긋나면 고쳐 다시 저장한다.

용어 표기
- `공결정` 이 맞다. `공결령` 으로 쓰지 않는다 (co-crystal 리간드).
- `orphanet` 이 맞다. `orpanet` 으로 쓰지 않는다.
- Open Targets 근거 유형 이름은 JSON 의 키 이름을 그대로 옮긴다.

중복
- 같은 문단을 두 번 쓰지 않는다. 표 앞뒤로 같은 설명을 반복하지 않는다.
- 저장 전에 60자 이상인 문단 중 똑같이 반복되는 것이 있는지 점검하고,
  있으면 하나만 남긴다.

링크
- UniProt 링크는 `https://www.uniprot.org/uniprotkb/<accession>` 형식으로
  통일한다. `rest.uniprot.org` 나 `.txt` 로 끝나는 API 주소를 쓰지 않는다.

## 18. 반드시 남겨야 할 수치 (분량 때문에 빼지 않는다)

20쪽 안에만 들어가면 되므로, 아래 항목은 줄이거나 생략하지 않는다.
각 항목은 괄호 안 파일에서 읽어 적는다.

- ADMET 모델의 endpoint 별 임계값과 성능을 표로 적는다. 자료는
  `experiment/stage3/model_card_admet.json` 의 `decision_endpoints` 에 있다.
  각 항목의 `endpoint`, `rule`, `positive_means`, `AUROC`, `AUPRC`,
  `training_set_size` 를 읽어 다섯 endpoint 를 모두 적는다.
  임계값은 `experiment/stage3/run_config.json` 의 `decision_rules` 를 쓴다.
  세 모델 중 하나의 성능 근거만 빠지면 모델 비교가 성립하지 않는다.
- 도킹 결과 분포: affinity·CNN pose score·예측 pIC50 의 최소·중앙값·최대.
  (`experiment/stage6/analysis/summary.json` 의 `distribution`)
- 순위상관 세 개와 각각의 해석 한 줄.
  (`summary.json` 의 `rank_correlation`)
- 본 도킹 전체 경과시간과 작업자 수.
  (`experiment/stage6/results/run_config_main.json`)
- Open Targets 는 근거 유형 이름과 **점수를 함께** 적는다. 이름만 적지 않는다.
  late-onset 행의 europepmc 점수와 GRIN1 의 crisprScreen 점수도 포함한다.

부록의 근거 파일 표는 **세 열**을 유지한다: 상대경로 · 읽은 행이나 키 ·
SHA-256 앞 12자. 열을 줄이면 0-1 형식을 지키지 못한 것이다.

분량이 모자라면 서술 문단을 줄이고 표는 남긴다.

## 19. 숫자 표기 자릿수

0~1 사이의 점수·확률(Open Targets globalScore, 근거 유형 점수, AUROC,
AUPRC, CNN pose score 등)은 **소수 넷째 자리로 반올림해** 적는다.
예: 0.6343084084388831 → 0.6343. 처음 나올 때 "소수 넷째 자리로
반올림" 이라고 한 번 밝힌다. 원본 전체 자릿수는 적지 않는다.

그 밖의 수치(화합물 수, 경과시간, affinity, RMSD, 해상도, R-free 등)는
파일에 적힌 자릿수를 그대로 쓴다. 임의로 반올림하지 않는다.

`report/change_log.md` 의 과거 수치(예: 당시 필터링 개수)는 현재 단계별
수 표와 다르면 인용하지 않는다. 꼭 인용해야 하면 "당시 중간 집계값이며
현재 표의 수와 다르다" 를 같은 문장에 붙인다.

## 20. 그림은 실제로 삽입한다 (캡션만 쓰지 않는다)

4절과 10절에 나열된 그림 파일 6개를 DOCX 에 **이미지로 삽입**한다.
캡션 문장만 쓰고 그림을 넣지 않으면 실패다.

넣어야 할 그림:
- `experiment/stage6/analysis/scatter_affinity_cnn.png`
- `experiment/stage6/analysis/scatter_pic50_cnn.png`
- `experiment/stage6/analysis/hist_affinity.png`
- `experiment/stage6/analysis/top_structures.png`
- `experiment/stage6/analysis/top6_scaffold.png`
- `experiment/stage6/bench/parallel_elapsed.png`

저장한 뒤 DOCX 안에 들어간 이미지 개수를 세어 6개인지 확인한다.
(`unzip -l report/final.docx | grep -c media/` 로 확인 가능)
6개가 아니면 보고서를 완성했다고 보고하지 말고, 몇 개가 들어갔는지 알린다.

## 21. 본문 글꼴

본문은 한국어다. 라틴 문자 전용 글꼴(Calibri, Times New Roman 등)을
본문 글꼴로 지정하지 않는다. 본문 글꼴은 `맑은 고딕`(Malgun Gothic)으로
지정한다. Windows 와 macOS 의 Word 양쪽에 있는 글꼴이다.
동아시아 글꼴 설정도 같은 글꼴로 맞춘다. 크기는 11pt 를 유지한다.

## 22. 저장 후 자가 점검

보고서를 저장한 뒤 아래를 세어 보고한다. 하나라도 어긋나면 완성이라고
말하지 않는다.
- DOCX 안의 이미지 개수 = 6
- 본문 단락 글꼴 = 맑은 고딕 11pt
- 부록 근거 파일 표 = 3열
- 쪽수 = 20 이하

## 23. 계산자원 제약과 모델 선정 순서 (배점: 모델 다양성)

5절 뒤에 `5-4. 계산자원 제약을 고려한 모델 선정` 을 한 문단과 표 하나로 넣는다.
파이프라인은 입력 개수가 많은 단계에 값싼 방법을 두고, 분자당 비용이 큰 방법은
입력이 줄어든 뒤에 두도록 설계했다는 점을 쓴다. 수치는 모두 파일에서 읽는다.

표는 네 열을 유지한다: `모델 / 방법` · `계산 비용(파일에서 읽은 값)` ·
`입력 개수` · `이 순서에 둔 이유`.

행과 읽을 값:

| 행 | 비용 근거 | 입력 개수 근거 |
|---|---|---|
| RDKit 규칙 필터 (1단계) | `experiment/stage1/run_config.json` 에 `elapsed_sec` 가 없으면 `미확보` 로 적는다 | `stage1/stage_counts.csv` |
| 용해도 MLP(32·16) (2단계) | `stage2/run_config.json` 의 `elapsed_sec`, `runtime` | 같은 파일 `counts.input` |
| ADMET-AI (3단계) | `stage3/run_config.json` 의 `elapsed_sec`, `runtime.molecules_per_sec` | 같은 파일 `counts.input` |
| chemprop D-MPNN (4단계) | `stage4/run_config.json` 의 `elapsed_sec`, `runtime.molecules_per_sec` 와 `stage4/train_report.json` 의 `elapsed_sec`(학습) | 같은 파일 `counts.input` |
| GNINA 도킹 (6단계) | `stage6/results/run_config_main.json` 의 `timing`(`per_ligand_sec_min`·`median`·`max`, `wall_clock_sec`) 과 `workers` | 같은 파일 `n_input` |

반드시 지킬 것:

- 예측 비용과 학습 비용을 한 칸에 섞지 않는다. D-MPNN 은 둘을 나눠 적는다.
- **"싼 모델에서 비싼 모델 순서" 라고 쓰지 않는다.** 파일 값으로 보면 분자당
  비용은 단조 증가가 아니다. ADMET-AI 의 `molecules_per_sec` 가 D-MPNN 보다
  훨씬 작다(= 분자당 더 비싸다). 이 역전을 표에서 빼거나 뭉개지 않고, 순서의
  기준은 분자당 비용이 아니라 **단계마다 입력 개수를 줄여 총비용을 줄이는 것**
  이었다고 쓴다. 역전된 두 단계는 "범용 ADMET 필터로 개수를 먼저 줄인 뒤
  타깃 특이 활성 모델을 적용했다" 는 사실만 적고, 그 이상의 설계 의도를
  지어내지 않는다.
- 도킹 대상을 4,150 개에서 100 개로 줄인 판단은 분자당 실측 시간으로 환산해
  적는다. `run_config_main.json` 의 `timing.per_ligand_sec_median` 과
  `workers` 를 써서 계산하고, 식과 함께 "파일의 분자당 중앙값으로 환산한
  추정치" 라고 밝힌다. 실측값(100 개 `wall_clock_sec`)과 추정값을 구분한다.
- 비용 수치의 자릿수는 파일 그대로 쓴다(19절).

## 24. 9절 '실패와 수정' 압축 (분량)

목표 분량은 PDF 기준 12~13쪽이다(상한 20쪽은 그대로).
9절은 서술 문단 대신 **세 열 표 하나**로 쓴다: `증상` · `원인` · `조치`.

- 한 칸은 한 줄로 끝낸다. 같은 사건을 두 행으로 쪼개지 않는다.
- 1절 목차의 9절 제목과 근거 파일 네 개(`report/stage6_docking_decisions.md`,
  `report/change_log.md`, `report/ACHE_tie_resolution.md`, `NEXT_STEPS.md`)는
  그대로 유지한다. 네 파일을 다 읽고, 각 행의 끝에 어느 파일에서 온 것인지
  파일명을 괄호로 적는다.
- 표에 반드시 남길 사건: 염(salt) 섞인 후보 12건과 1차 실행 실패 6건,
  `prep_docking.py` 누락, 탐색 상자 기록값 대조, 환경 문제(Docker 미기동 ·
  Apple Silicon 에뮬레이션), 4M0E 오선정과 재실행, 동률 기준 수정
  (해상도 0.05 Å · R-free 0.002), GRIN1 '조건 충족 구조 없음' 판정.
- 수치는 줄이지 않는다. 18절의 보존 항목과 3절 한계 문장은 이 절의 압축
  대상이 아니다. 분량이 모자라면 9절 밖의 서술 문단을 더 줄이고 표는 남긴다.
- 재도킹·본 도킹·병렬화 검증 통과 결과는 6·7절에 이미 있으므로 9절에서
  되풀이하지 않는다(17절 중복 금지).

## 25. 생성 방식 한 문장 (배점: 재현성)

1절 요약 마지막과 부록 `12-2. 재현 방법 요약` 에 각각 한 문장을 넣는다.

- 요약: 본문을 손으로 고치지 않고 `skill/screening-report/SKILL.md` 의 규칙을
  고쳐 재생성하는 방식으로 작성했다는 사실을 한 문장으로 적는다.
- 12-2: 같은 사실과 함께, 재생성 명령(스킬 문서를 열어 수행 → `report/final.docx`
  저장)과 0절 검산·6절 중단 조건이 재생성마다 다시 적용된다는 점을 한 문장으로
  적는다.

문장을 꾸미지 말고 사실만 적는다. 쪽수 영향은 두 문장 이내로 제한한다.

## 26. 도킹 비용 추정치 검산 (23절 보강)

23절의 도킹 비용 추정치는 네 값을 모두 적는다. 하나라도 빠지면 미완성이다.

1. 식과 직렬 환산값: `timing.per_ligand_sec_median` × 4,150
2. 작업자 수로 나눈 병렬 환산값: 위 값 ÷ `run_config_main.json` 의 `workers`
3. 1·2 를 시간 단위로도 적는다 (소수 둘째 자리)
4. 실측값: 100 개의 `timing.wall_clock_sec` 과 그때의 `workers`

직렬 환산값만 적고 작업자 수로 나눈 값을 빼지 않는다. 실측값은 2 작업자
기준이므로, 직렬 추정치와 나란히 둘 때는 어느 쪽이 몇 작업자 기준인지
각 숫자 옆에 밝힌다.

저장하기 전에 곱셈과 나눗셈을 한 번 더 계산해 본문의 숫자와 자리마다
대조한다. 2026-12-13 재생성에서 34.3 × 4,150 을 142,435 로 적은 사례가
있다. 올바른 값은 142,345 다. 자릿수가 바뀐 수가 있으면 저장하지 말고
고친 뒤 저장한다.

## 27. 옛 PDF 처리 (16절 보강)

`report/final.docx` 를 새로 저장한 뒤 PDF 재변환을 실행하지 못했다면,
저장소에 있는 옛 `report/final.pdf` 를 그대로 두거나 커밋하지 않는다.
다음을 그대로 보고한다: DOCX 는 갱신됐고 PDF 는 이전 버전이며 몇 쪽인지,
그리고 쪽수 확인이 미완료라는 사실.

쪽수는 PDF 에서 센다(16절). 변환 도구가 없는 환경에서는 쪽수를 추정하지
않는다. DOCX 의 글자 수나 단락 수로 쪽수를 환산해 적지 않는다.

## 28. 지시문을 본문에 옮기지 않는다 (가장 자주 생기는 오류)

이 SKILL.md 의 문장은 생성 지시다. 보고서 본문은 독자에게 결과를 설명하는
글이다. 지시문을 본문에 옮기면 실패다.

- 다음 어투를 본문에 쓰지 않는다: "~라고 적는다", "~하지 않는다",
  "지어내지 않는다", "빼거나 뭉개지 않고", "한 칸에 섞지 않기 위해",
  "파일에서 읽어 적는다".
- 이 SKILL.md 의 절 번호를 본문에서 인용하지 않는다. "26절에 적는다" 처럼
  쓰지 말고 그 자리에 실제 값을 적는다. 본문에 쓰는 절 번호는 보고서 자신의
  1~12절뿐이다.
- 검산 과정과 정정 이력을 본문에 적지 않는다. "자리마다 대조 결과",
  "142,435가 아님" 같은 문장을 쓰지 않는다. 확정된 결과값만 적는다.
- 파일의 원시 표기를 그대로 노출하지 않는다. `142345.0` 은 `142,345초` 로
  적는다. 네 자리 이상 수에 천 단위 쉼표를 쓰고, 불필요한 `.0` 을 붙이지
  않는다.
- 키 이름을 값 없이 적지 않는다. `runtime 자리 있음` 같은 표기를 쓰지 않는다.
  값이 있으면 값을, 없으면 `미확보` 로 적는다.
- 표의 '이유' 칸은 설계 근거를 독자에게 설명하는 문장으로 쓴다. 생성 규칙을
  옮겨 적는 칸이 아니다.

## 29. 도킹 비용 네 값의 위치 (26절 보강)

26절의 네 값은 5-4 절 본문에 직접 적는다. 다른 절로 미루지 않는다.
아래 형태로 한 문단에 모아 적는다.

- 직렬 환산: 분자당 중앙값 × 4,150개 = (초), 괄호에 시간 (1작업자 환산)
- 병렬 환산: 위 값 ÷ workers = (초), 괄호에 시간
- 실측: 100개 wall_clock_sec (몇 작업자 기준인지 함께)

값은 파일에서 읽어 계산한다. 대조용 참값: 직렬 142,345초(약 39.54시간),
2작업자 71,172.5초(약 19.77시간), 실측 1,807.0초(2작업자).
세 값 중 하나라도 본문에 없으면 저장하지 않는다.

## 30. 용지 · 여백 · 그림 크기 (쪽수 관리)

- 용지는 A4(210 × 297 mm)로 설정한다. Letter(8.5 × 11 in)로 저장하지 않는다.
- 여백은 네 변 모두 20 mm 로 설정한다.
- 그림은 높이 상한 75 mm, 폭은 본문 폭 이내, 가로세로 비율 유지.
- 그림과 표 앞뒤에 빈 단락이나 쪽 나눔을 넣지 않는다. 저장 후 한 줄짜리
  쪽이나 그림 하나만 있는 쪽이 생겼으면 그림을 줄여 앞 쪽에 붙인다.
- 표의 열은 6개 이하로 한다. 병렬화 비교처럼 항목이 많으면 행과 열을 바꿔
  `항목 | 직렬(1작업자) | 병렬(2작업자)` 형태로 쓴다.
- SHA-256 앞 12자는 부록 근거 파일 표에만 적는다. 본문 표에 SHA 열을 넣지
  않고, 0절 검산 결과를 본문에 별도 표로 또 넣지 않는다. 부록 표가 그
  역할이다. 본문 표에서는 상대경로와 읽은 행/키까지만 적는다.
- 표 안의 글자와 그림 캡션은 10 pt 까지 줄일 수 있다. 본문은 11 pt 를 지킨다.

## 31. 목표 분량 정정 (24절 수정)

24절의 목표 분량 12~13쪽을 15~16쪽으로 정정한다. 18절 보존 수치와 표·그림을
유지하면서 12~13쪽에 담을 수 없음을 측정으로 확인했다. 상한 20쪽은 그대로다.
PDF 가 18쪽을 넘으면 저장은 하되, 어느 표와 그림이 늘었는지 함께 보고한다.

## 32. 생성과 점검 경로 단일화 (재현성)

보고서 생성기는 저장소에 하나만 둔다: `gen_report.py`. 자가 점검은
`check_report.py` 로 한다. 세션마다 새 생성기를 만들지 않는다. 고칠 일이
있으면 기존 `gen_report.py` 를 고친다.

- 스크립트에 절대경로를 쓰지 않는다. 저장소 루트는
  `Path(__file__).resolve().parent` 로 구한다. `/Users/<사용자>/...` 가
  스크립트에 들어가면 다른 사람이 clone 해서 돌릴 수 없다.
- 재현 절차는 두 줄이어야 한다: `python3 gen_report.py` 로 생성,
  `python3 check_report.py` 로 점검. 부록 재현 방법에도 이 두 줄을 적는다.
- `check_report.py` 가 종료 코드 1 로 끝나면 보고서를 완성했다고 보고하지
  않는다. 어긋난 항목을 그대로 보고한다.

## 33. CSV 는 열 이름으로 읽는다 (열 밀림 방지)

결과 CSV 를 위치 인덱스로 읽지 않는다. 헤더를 읽어 열 이름으로 접근한다
(`csv.DictReader` 등). 열이 하나 밀리면 숫자 자리에 `False` 같은 값이
들어가고 0절 검산에서도 걸리지 않는다.

`analysis/top_candidates.csv` 의 열 이름 순서는 다음과 같다. `pred_pic50`
바로 뒤가 `better_than_e20_affinity` 이므로 특히 주의한다.

    final_rank, id, rank_sum, rank_affinity, rank_cnn_pose,
    affinity_kcal_mol, cnn_pose_score, cnn_affinity, pred_pic50,
    better_than_e20_affinity, better_than_e20_cnn, salt_removed,
    scaffold, smiles_docked, elapsed_sec

최종 후보 표는 여섯 열로 만든다(30절의 6열 상한). affinity 순위와 CNN 순위를
따로 두지 말고 `rank_sum` 한 열로 적는다. 선정 규칙이 두 순위의 합이므로
`rank_sum` 이 규칙과 직접 대응한다.

열 구성: 순위 · ID · 순위 합 · affinity (kcal/mol) · CNN pose score · 예측 pIC50

- `final_rank` → 순위, `rank_sum` → 순위 합, `pred_pic50` → 예측 pIC50.
- `better_than_e20_affinity` · `better_than_e20_cnn` 같은 불리언 열을 숫자
  열에 넣지 않는다. 도네페질과의 비교는 6절 본문 문장으로 적는다.
- 숫자 자릿수는 파일 그대로 쓴다(19절). 예측 pIC50 은 0~1 범위가 아니므로
  넷째 자리 반올림 대상이 아니다.
