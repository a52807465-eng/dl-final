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

감사(audit) 요청을 받으면 보고서를 쓰지 말고, 위 표의 값과 상위 3개 ID만 파일에서
읽어 답한다.

---

## 1. 보고서 구성 (최대 20쪽)

순서를 지키고, 각 절은 핵심 결론을 앞에 둔다. 한 문단에 한 메시지.

1. **요약** — 무엇을 했고 최종 후보가 몇 개이며 무엇이 한계인가 (1쪽)
2. **질병과 타깃** — LOAD 증상 완화, AChE 선택 근거, 근거 URL
   (`report/ACHE_tie_resolution.md`, `experiment/structures/pdb_report_ache.json`)
3. **구조 선택** — 4EY7 사슬 A, 공결정 리간드 E20(도네페질), 2.35 Å.
   6O4W 와의 동률을 어떻게 갈랐는지 (`report/ACHE_tie_resolution.md`)
4. **후보 거르기** — Ro5, 골격별 대표. 단계별 수와 제외 이유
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

## 5. 저장

`report/final.docx` 로 저장한다. DOCX 가 불가능하면 PDF 로 저장하고 그 사실을 알린다.

---

## 6. 중단 조건 (요약)

다음 중 하나라도 해당하면 **보고서를 생성하지 말고 원인을 보고한다.**

1. 0절의 검산 값이 파일에서 읽은 값과 다르다
2. 읽어야 할 파일이 없다
3. 최종 후보 상위 3개 ID 가 `analysis/top_candidates.csv` 와 다르다
4. `results/docking_main.csv` 의 성공 + 실패 합계가 100 이 아니다
