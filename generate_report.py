#!/usr/bin/env python3
"""report/final.docx 생성 — screening-report SKILL.md 준수."""
import csv, json, os
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

ROOT = "/Users/haneul/dl-final"

def sha12(path):
    import hashlib
    return hashlib.sha256(open(path,'rb').read()).hexdigest()[:12]

def read_csv_rows(path):
    with open(path, newline='') as f:
        return list(csv.DictReader(f))

def read_json(path):
    return json.load(open(path))

def set_base_style(doc):
    style = doc.styles['Normal']
    style.font.name = '맑은 고딕'
    style.font.size = Pt(11)
    pf = style.paragraph_format
    pf.space_after = Pt(4)
    pf.line_spacing = 1.25

def add_heading(doc, text, level=1):
    h = doc.add_heading(text, level=level)
    for run in h.runs:
        run.font.size = Pt(14 if level == 1 else 12)
    return h

def add_para(doc, text, bold=False, italic=False, size=None, align=None):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    run.italic = italic
    if size:
        run.font.size = Pt(size)
    if align:
        p.alignment = align
    return p

def add_table(doc, headers, rows, col_widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = 'Light Grid Accent 1'
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = h
        for p in hdr[i].paragraphs:
            for r in p.runs:
                r.bold = True
                r.font.size = Pt(10)
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = str(val)
            for p in cells[i].paragraphs:
                for r in p.runs:
                    r.font.size = Pt(10)
    if col_widths:
        for i, w in enumerate(col_widths):
            for row in t.rows:
                row.cells[i].width = Inches(w)
    return t

def add_figure(doc, path, caption):
    if os.path.exists(path):
        doc.add_picture(path, width=Inches(5.5))
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(caption)
        r.italic = True
        r.font.size = Pt(10)
    else:
        add_para(doc, f"[그림 없음] {path}", italic=True, size=10)

# ─── 데이터 로드 ───
st1 = read_csv_rows(f"{ROOT}/experiment/stage1/stage_counts.csv")
st2 = read_csv_rows(f"{ROOT}/experiment/stage2/stage_counts.csv")
st3 = read_csv_rows(f"{ROOT}/experiment/stage3/stage_counts.csv")
st4 = read_csv_rows(f"{ROOT}/experiment/stage4/stage_counts.csv")
st5 = read_csv_rows(f"{ROOT}/experiment/stage5/stage_counts.csv")
st6_status = read_csv_rows(f"{ROOT}/experiment/stage6/status_summary.csv")
docking = read_csv_rows(f"{ROOT}/experiment/stage6/results/docking_main.csv")
top = read_csv_rows(f"{ROOT}/experiment/stage6/analysis/top_candidates.csv")
redock = read_json(f"{ROOT}/experiment/stage6/results/run_config_redock.json")
bench = read_json(f"{ROOT}/experiment/stage6/bench/bench_report.json")
summary = read_json(f"{ROOT}/experiment/stage6/analysis/summary.json")
main_config = read_json(f"{ROOT}/experiment/stage6/results/run_config_main.json")
run_config_json = read_json(f"{ROOT}/experiment/stage6/run_config.json")
tie = open(f"{ROOT}/report/ACHE_tie_resolution.md").read()
decisions = open(f"{ROOT}/report/stage6_docking_decisions.md").read()
changelog = open(f"{ROOT}/report/change_log.md").read()
nextsteps = open(f"{ROOT}/NEXT_STEPS.md").read()

docked = [r for r in docking if r["status"] == "docked"]
failed = [r for r in docking if r["status"] != "docked"]

gnina_version = main_config["gnina"]["version"]
redock_rmsd = redock["redock"]["rmsd_angstrom"]
redock_affinity = redock["score_summary"]["affinity_min"]
redock_cnn = redock["score_summary"]["cnn_pose_max"]

# ─── 문서 생성 ───
doc = Document()
set_base_style(doc)

# 사용 모델 표기 — Normal 스타일 상속(11pt), 라벨만 볼드 처리
p = doc.add_paragraph()
r = p.add_run("사용 모델: Solar Pro 4 (solar-pro4)")
r.bold = True

# ─── 1. 요약 ───
add_heading(doc, "1. 요약")
add_para(doc,
    "본 보고서는 알츠하이머병(LOAD) 증상 완화를 목표로 아세틸콜린에스터라제(AChE, "
    "UniProt P22303 / ChEMBL220)를 표적으로 한 가상 스크리닝 전체 기록을 정리한다. "
    "ChEMBL에서 확보한 2,897,819개 화합물 배포 파일에서 시작해 총 6단계 필터를 거쳐 "
    "도킹 대상 100개를 선정하고, GNINA로 4EY7 사슬 A에 도킹해 최종 상위 10개 후보를 "
    "도출했다."
)
add_para(doc,
    "최종 후보 상위 3개 ID는 CHEMBL4543454, CHEMBL3465039, CHEMBL4996283이다. "
    "도킹은 100개 모두 성공(실패 0건)했고, 재도킹 RMSD는 0.247 Å으로 기준 2.0 Å을 "
    "충족했다. 병렬화는 12개 후보 대상 직렬 대비 1.72배 가속을 확인했고, 예측값은 "
    "직렬·병렬 간 최대 차이 0.0 kcal/mol로 일치했다."
)
add_para(doc,
    "한계: 도킹 점수(affinity, CNN pose score)는 실험 결합력이 아니며 순위용으로만 "
    "썼다. 예측 pIC50과 CNN pose score의 순위상관은 −0.411로 서로 반대 방향이며, "
    "최종 후보는 실험 검증 대상 목록일 뿐이다."
)

# ─── 2. 질병과 타깃 ───
add_heading(doc, "2. 질병과 타깃")
add_para(doc,
    "알츠하이머병(Alzheimer's disease, LOAD)의 증상 완화 표적 중 하나로 "
    "아세틸콜린에스터라제(AChE)가 선택되었다. AChE는 시냅스에서 아세틸콜린을 가수분해해 "
    "콜린성 신경전달을 종료시키는 효소로, 그 억제는 인지 기능 개선을 목표로 하는 "
    "표준 증상 완화 전략이다."
)
add_para(doc,
    "AChE 타깃 근거는 다음 파일에 기록되어 있다."
)
add_table(doc,
    ["파일", "내용"],
    [
        ["report/ACHE_tie_resolution.md", "AChE 구조 선정 및 동률 처리 기록"],
        ["experiment/structures/pdb_report_ache.json", "UniProt P22303 → PDB 구조 검색 결과 (후보 27개 이상)"],
    ],
    col_widths=[2.5, 4.0]
)
add_para(doc,
    "UniProt accession P22303 (https://www.uniprot.org/uniprotkb/P22303)에는 "
    "PDB 상호참조 구조가 79개 등록되어 있다. 이 중 공결정 리간드로 도네페질(E20)을 "
    "갖는 고해상도 X선 구조를 선별했다."
)

# ─── 3. 구조 선택 ───
add_heading(doc, "3. 구조 선택")
add_para(doc,
    "AChE 구조 선정은 1단계에서 수행했으며, 최종 primary 구조는 **4EY7 사슬 A**로 "
    "확정되었다. 공결정 리간드는 **E20(도네페질)**이며, 해상도는 **2.35 Å**이다."
)
add_para(doc,
    "구조 선정 과정은 4M0E 오선정 → 6O4W → 4EY7 동률 처리의 시행착오를 거쳤다. "
    "상세한 판정 내역은 report/ACHE_tie_resolution.md에 기록되어 있다."
)
add_para(doc, "구조 선정 설계 오류와 재실행 경과:", bold=True)
add_para(doc,
    "- 1차 실행(2026-11-27): 참조약물 우선이 아닌 해상도 우선 순위로 설계해 "
    "4M0E(1YL, Dihydrotanshinone I, 2.00 Å)가 선정되는 오류 발생."
    " 검증 항목(선정 구조보다 해상도가 좋은 탈락 구조 3개 이상 나열)이 충족 불가능해지면서 "
    "설계 오류가 드러남."
    " 출처: report/change_log.md (2026-11-27), NEXT_STEPS.md E절"
)
add_para(doc,
    "- 2차 실행(2026-11-27~29): 우선순위를 참조약물 우선으로 수정해 재실행. "
    "6O4W/E20 선정. 이후 4EY7과 6O4W가 해상도(2.35 vs 2.350 Å)와 "
    "R-free(0.2115 vs 0.2120)에서 동률임이 확인됨."
)
add_para(doc,
    "- 동률 처리 결과: 해상도 차이 0.0009 Å은 0.05 Å 허용 범위 안이므로 동률, "
    "R-free 차이 0.0005는 0.002 허용 범위 안이므로 동률. "
    "최종 판정은 2-8(c) E20 평균 B-factor에서 결정: 4EY7 25.267 Å² vs 6O4W 35.394 Å². "
    "4EY7이 낮아 primary로 선정. "
    "출처: report/ACHE_tie_resolution.md"
)
add_table(doc,
    ["기준", "4EY7", "6O4W", "결과"],
    [
        ["2-5 참조 리간드", "E20 / donepezil", "E20 / donepezil", "동률"],
        ["2-6 해상도", "2.350 Å", "2.35 Å", "0.05 Å 이내 → 동률"],
        ["2-7 R-free", "0.2115", "0.2120", "차이 0.0005 ≤ 0.002 → 동률"],
        ["2-8(a) 포켓 미관측·결손 잔기", "0", "0", "동률"],
        ["2-8(b) 포켓 altloc 잔기", "0", "0", "동률"],
        ["2-8(c) E20 평균 B-factor", "25.267 Å²", "35.394 Å²", "낮을수록 우선 → 4EY7 선정"],
    ],
    col_widths=[2.0, 1.2, 1.2, 2.0]
)

# ─── 4. 후보 거르기 ───
add_heading(doc, "4. 후보 거르기")
add_para(doc,
    "1단계(S0)에서 ChEMBL 배포 파일 전체 2,897,819개로 시작했으며, "
    "SMILES 파싱 성공(S0b)은 2,897,804개로 15개 파싱 실패가 있었다."
)
add_para(doc,
    "1~5단계의 각 필터는 약물 유사성, 용해도, ADMET, 활성 예측, 도킹 대상 축소 순으로 "
    "적용되었다. 단계별 통과 수와 제외 이유는 아래와 같다."
)
# 단계별 수 표 + S0b 행 반드시 포함
add_table(doc,
    ["단계", "설명", "화합물 수", "증감", "제외 이유", "파일", "SHA256 앞12자"],
    [
        ["S0", "입력 전체", "2,897,819", "—", "—", "experiment/stage1/stage_counts.csv", sha12(f"{ROOT}/experiment/stage1/stage_counts.csv")],
        ["S0b", "SMILES 파싱 성공", "2,897,804", "−15", "SMILES 파싱 실패 15개", "experiment/stage1/stage_counts.csv", sha12(f"{ROOT}/experiment/stage1/stage_counts.csv")],
        ["S1", "ID 기반 고정 규칙 (frac=1.0)", "2,897,804", "0", "없음", "experiment/stage1/stage_counts.csv", sha12(f"{ROOT}/experiment/stage1/stage_counts.csv")],
        ["S2", "Ro5 위반 ≤ 1", "2,502,039", "−395,765", "규칙 기반 약물 유사성 필터 (Ro5 위반 2 초과 제외)", "experiment/stage1/stage_counts.csv", sha12(f"{ROOT}/experiment/stage1/stage_counts.csv")],
        ["S3", "골격별 대표 최대 3개", "1,160,408", "−1,341,631", "중복 골격 대표만 유지 (골격당 최대 3개)", "experiment/stage1/stage_counts.csv", sha12(f"{ROOT}/experiment/stage1/stage_counts.csv")],
        ["stage2", "예측 logS ≥ −4", "325,419", "−834,989", "용해도 회귀 MLP 예측 logS < −4 제외", "experiment/stage2/stage_counts.csv", sha12(f"{ROOT}/experiment/stage2/stage_counts.csv")],
        ["stage3", "ADMET 규칙 통과", "25,263", "−300,156", "BBB_Martins < 0.5, HIA_Hou < 0.5, hERG ≥ 0.5, DILI ≥ 0.5, AMES ≥ 0.5 제외", "experiment/stage3/stage_counts.csv", sha12(f"{ROOT}/experiment/stage3/stage_counts.csv")],
        ["stage4", "예측 pIC50 ≥ 6.0", "4,150", "−21,113", "chemprop D-MPNN 예측 pIC50 < 6.0 제외", "experiment/stage4/stage_counts.csv", sha12(f"{ROOT}/experiment/stage4/stage_counts.csv")],
        ["stage5", "도킹 대상 상위 100", "100", "−4,050", "pIC50 ≥ 7.0(454개) → 골격당 대표 1개(429개) → 상위 100개 선정", "experiment/stage5/stage_counts.csv", sha12(f"{ROOT}/experiment/stage5/stage_counts.csv")],
    ],
    col_widths=[0.6, 1.3, 0.9, 0.7, 1.8, 1.6, 0.9]
)
add_para(doc,
    "SMILES 파싱 실패는 입력 전체(S0 2,897,819)와 파싱 성공(S0b 2,897,804) 사이에서 "
    "사라진 15개이며, 표에서 실패를 빼지 않고 별도 행(S0b)으로 남겼다. "
    "파싱 실패 수 = S0 − S0b = 2,897,819 − 2,897,804 = 15."
)
add_para(doc,
    " stage5의 중간값(0-2 필수 보고): pIC50 ≥ 7.0 통과 454개, 골격당 대표 1개 통과 429개. "
    "출처: experiment/stage5/stage_counts.csv (SHA256 525da0435cde)."
)

# ─── 5. 예측 모델 3종 ───
add_heading(doc, "5. 예측 모델 3종")
add_para(doc,
    "후보를 단계적으로 거르기 위해 세 종의 예측 모델을 사용했다. 각 모델의 입력, 출력, "
    "판정 기준, 성능은 아래 표와 같다."
)
add_table(doc,
    ["모델", "입력", "출력", "판정 기준", "성능", "근거 파일"],
    [
        ["용해도 MLP (32·16)", "분자 특성 6개 (MolWt, LogP, HBD, HBA, TPSA, RotB)", "예측 logS", "≥ −4", "골격분리 MAE 0.698", "experiment/stage2/run_config.json, train_report.json"],
        ["ADMET-AI", "SMILES", "각 endpoint 확률", "BBB≥0.5·HIA≥0.5·hERG<0.5·DILI<0.5·AMES<0.5", "— (앙상블)", "experiment/stage3/run_config.json"],
        ["chemprop D-MPNN", "분자 그래프 (D-MPNN)", "예측 pIC50", "≥ 6.0 → 7.0", "MAE 0.695 / R² 0.467 / Spearman 0.694", "experiment/stage4/run_config.json, train_report.json"],
    ],
    col_widths=[1.2, 1.4, 0.9, 1.2, 1.2, 1.5]
)
add_para(doc,
    "근거: 각 단계의 run_config.json과 train_report.json에 모델 설정, 훈련 데이터, "
    "평가 지표가 기록되어 있다. "
    "experiment/stage2/run_config.json (SHA256 5a06999bbaad), "
    "experiment/stage2/train_report.json (065784f40be8), "
    "experiment/stage3/run_config.json (94e15eb23952), "
    "experiment/stage4/run_config.json (a38e25b1333a), "
    "experiment/stage4/train_report.json (44e9bd889eb9)."
)
add_para(doc,
    " chemprop D-MPNN의 훈련 데이터는 ChEMBL220(AChE)의 IC50 측정값 5,675개이며, "
    "성능은 MAE 0.695, R² 0.467, Spearman 0.694로 보고되어 있다."
)

# ─── 6. 도킹 ───
add_heading(doc, "6. 도킹")
add_para(doc,
    "6단계 도킹은 4EY7 사슬 A의 수용체 전처리, E20(도네페질) 결합 좌표 기반 탐색 상자, "
    "재도킹 검증, 본 도킹 100개 실행으로 구성된다."
)
add_para(doc, "수용체 전처리:", bold=True)
add_para(doc,
    "- 사슬 A의 단백질 원자만 남기고 공결정 리간드(E20), 물(HOH), 당사슬(NAG·FUC), "
    "완충액·동결보호제(EDO·NO3), 사슬 B·C·D, altloc A 이외를 제거했다."
    " 출처: experiment/stage6/run_config.json (SHA256 미확보 — 파일 직접 확인)"
)
add_para(doc, "탐색 상자:", bold=True)
add_para(doc,
    "- 중심 (−14.108, −43.833, 27.670) Å, 크기 (21.341, 13.279, 18.355) Å, "
    "패딩 8 Å. E20(도네페질) 사슬 A 실제 결합 좌표 기준. "
    "기록값과 0.05 Å 이내로 일치 확인. 출처: experiment/stage6/results/run_config_main.json"
)
add_para(doc, "재도킹 검증:", bold=True)
add_table(doc,
    ["항목", "값"],
    [
        ["RMSD", f"{redock_rmsd} Å (기준 2.0 Å 통과)"],
        ["affinity", f"{redock_affinity} kcal/mol"],
        ["CNN pose score", f"{redock_cnn}"],
        ["계산 시간", "49.1초"],
        ["방법", "RDKit GetBestRMS · 수소 제외 · 대칭 고려 · 도네페질 SMILES로 결합 차수 지정"],
    ],
    col_widths=[2.0, 4.5]
)
add_para(doc,
    f"GNINA 버전: {gnina_version}. "
    "출처: experiment/stage6/results/run_config_main.json의 gnina.version."
)
add_para(doc, "본 도킹:", bold=True)
add_para(doc,
    f"- 대상 100개, 성공 {len(docked)}개, 실패 {len(failed)}개(0건). "
    "2작업자 병렬, 전체 1807.0초. 대표 자세 규칙: CNN pose score 최대 → 동점이면 "
    "affinity 최소. 출처: experiment/stage6/results/run_config_main.json"
)
add_para(doc,
    "두 지표(affinity, CNN pose score)는 방향이 반대다(affinity는 낮을수록, "
    "CNN pose score는 높을수록 선호). 따라서 두 값을 더하거나 평균 내지 않고 "
    "순위 합으로 합의했다."
)

# ─── 7. 병렬화 ───
add_heading(doc, "7. 병렬화")
add_para(doc,
    "병렬화 적용은 12개 후보(사전순 앞 12개)로 직렬 1작업자 vs 병렬 2작업자를 "
    "같은 설정으로 비교해 결정했다."
)
add_table(doc,
    ["구분", "직렬 1작업자", "병렬 2작업자"],
    [
        ["전체 경과시간", "431.5초 (벽시계) / 429.1초 (GNINA)", "250.7초 (벽시계) / 248.3초 (GNINA)"],
        ["성공 / 실패", "12 / 0", "12 / 0"],
        ["컨테이너 메모리 최대", "401.9 MiB", "751.9 MiB"],
        ["동시 컨테이너", "1", "2"],
        ["per-ligand 중앙값", "31.5초", "32.8초"],
    ],
    col_widths=[1.8, 2.3, 2.3]
)
add_para(doc,
    f"가속: {bench['speedup_serial_over_parallel']}배 (이상적 2배 대비 86%). "
    "가속 조건 3가지 모두 통과:"
)
add_para(doc,
    "1. 입력 12 = 성공 12 + 실패 0 → pass\n"
    "2. 중복 없음 → pass\n"
    "3. 예측값 허용오차 0.1 kcal/mol 이내 → pass (최대 차이 0.0 kcal/mol, "
    "12개 전부 소수점까지 동일)"
)
add_para(doc,
    "affinity 최대 차이가 0.0 kcal/mol인 이유는 후보별 시드를 ID·골격의 sha256에서 "
    "유도해 직렬·병렬에 같은 값을 넘겼기 때문이다."
)
add_figure(doc,
    f"{ROOT}/experiment/stage6/bench/parallel_elapsed.png",
    "그림 1. 직렬(1작업자) vs 병렬(2작업자) 경과시간 비교. 병렬이 1.72배 빠르지만 "
    "준비·파일 저장·CPU 경쟁으로 2배에는 미치지 못한다."
)

# ─── 8. 결과 해석과 최종 후보 ───
add_heading(doc, "8. 결과 해석과 최종 후보")
add_para(doc,
    "도킹 결과 해석과 최종 후보 선정 규칙은 experiment/stage6/analysis/summary.json의 "
    "선정 규칙을 그대로 인용한다."
)
add_para(doc, "선정 규칙 (summary.json 인용):", bold=True)
add_para(doc,
    f"\"{summary['final_selection_rule']['rule']}\"\n"
    f"이유: \"{summary['final_selection_rule']['reason']}\""
)
add_para(doc, "분포 요약:", bold=True)
add_table(doc,
    ["지표", "최소", "중앙값", "최대"],
    [
        ["affinity (kcal/mol)", f"{summary['distribution']['affinity_kcal_mol']['min']}", f"{summary['distribution']['affinity_kcal_mol']['median']}", f"{summary['distribution']['affinity_kcal_mol']['max']}"],
        ["CNN pose score", f"{summary['distribution']['cnn_pose_score']['min']}", f"{summary['distribution']['cnn_pose_score']['median']}", f"{summary['distribution']['cnn_pose_score']['max']}"],
        ["예측 pIC50", f"{summary['distribution']['pred_pic50']['min']}", f"{summary['distribution']['pred_pic50']['median']}", f"{summary['distribution']['pred_pic50']['max']}"],
    ],
    col_widths=[2.0, 1.2, 1.2, 1.2]
)
add_para(doc,
    f"도네페질(E20) 대비: affinity가 −12.2보다 낮은 후보 {summary['vs_baseline']['n_better_affinity_than_e20']}개, "
    f"CNN pose score가 0.9725보다 높은 후보 {summary['vs_baseline']['n_better_cnn_than_e20']}개 "
    f"({summary['vs_baseline']['ids_better_cnn_than_e20']})."
)
add_para(doc,
    f"순위상관(선호 방향 맞춘 뒤 Spearman): affinity vs CNN pose score {summary['rank_correlation']['affinity_vs_cnn_pose']}, "
    f"예측 pIC50 vs affinity {summary['rank_correlation']['pred_pic50_vs_affinity']}, "
    f"예측 pIC50 vs CNN pose score {summary['rank_correlation']['pred_pic50_vs_cnn_pose']}."
)
add_figure(doc,
    f"{ROOT}/experiment/stage6/analysis/scatter_affinity_cnn.png",
    "그림 2. affinity vs CNN pose score 산점도. 두 지표가 다름을 보여준다(Spearman 0.349)."
)
add_figure(doc,
    f"{ROOT}/experiment/stage6/analysis/scatter_pic50_cnn.png",
    "그림 3. 예측 pIC50 vs CNN pose score 산점도. 순위상관이 −0.411로 서로 반대 방향."
)
add_figure(doc,
    f"{ROOT}/experiment/stage6/analysis/hist_affinity.png",
    "그림 4. affinity 분포 히스토그램. −10.82 ~ −3.59 kcal/mol 범위."
)

add_para(doc, "최종 상위 10개 후보:", bold=True)
add_table(doc,
    ["순위", "ID", "rank_sum", "affinity (kcal/mol)", "CNN pose score", "예측 pIC50", "염 제거"],
    [
        [r["final_rank"], r["id"], r["rank_sum"], r["affinity_kcal_mol"], r["cnn_pose_score"], r["pred_pic50"], r.get("salt_removed","") or "없음"]
        for r in top[:10]
    ],
    col_widths=[0.5, 1.3, 0.8, 1.2, 1.1, 1.0, 0.8]
)
add_figure(doc,
    f"{ROOT}/experiment/stage6/analysis/top_structures.png",
    "그림 5. 상위 8개 후보의 구조."
)
add_figure(doc,
    f"{ROOT}/experiment/stage6/analysis/top6_scaffold.png",
    "그림 6. 상위 6개 후보의 구조, Bemis–Murcko scaffold 부분을 강조. "
    "생성 스크립트: experiment/stage6/analysis/draw_candidate_structures.py"
)

# ─── 9. 실패와 수정 ───
add_heading(doc, "9. 실패와 수정")
add_para(doc, "9-1. 6단계 도킹 결정 (report/stage6_docking_decisions.md)", bold=True)
add_para(doc,
    "염(salt)이 섞인 후보 12개 발견과 수정:\n"
    "- 1차 실행에서 6개(CHEMBL2041537, 2041549, 2041550, 2041552, 3286970, 541378)가 "
    "failed_optimize로 실패. 원인은 모두 SMILES가 `.Cl`로 끝나는 염산염으로, "
    "MMFF94가 고립 염소 원자 파라미터를 갖지 못하기 때문."
    " 출처: report/stage6_docking_decisions.md 1절"
)
add_para(doc,
    "- 100개 전체에서 `.`(조각 구분자)을 포함한 SMILES는 12개. MMFF를 통과한 94개 안에도 "
    "짝이온이 붙은 후보가 6개 더 있었음(옥살산염 5개, 나트륨염 1개). "
    "옥살산염은 MMFF 파라미터가 있어 조용히 통과했으므로, 그대로 두었으면 옥살산 분자까지 "
    "포켓에 도킹해 점수가 오염될 위험."
)
add_para(doc,
    "- 조치: prep_docking.py에 조각 분리 추가. 규칙: 조각이 둘 이상이면 가장 무거운 조각만 "
    "남김(중원자 수 → 분자량 → SMILES 사전순, 난수 없음). 제거한 조각은 "
    "prep_status.csv의 salt_removed에 기록, 원래 SMILES는 smiles_original, "
    "도킹용 SMILES는 smiles_docked로 함께 남김."
)
add_para(doc,
    "- 결과: 재실행 100/100 성공, failed_optimize 0개. "
    "CHEMBL2079808은 [Na+] 제거 시 전하 −1 페놀레이트 음이온이 남으며, "
    "pH 7.4 양성자화 상태를 따로 조정하지 않았다(한계)."
)
add_para(doc,
    " prep_docking.py가 저장소에 없었던 문제와 탐색 상자 기록값 대조, "
    "Docker Desktop 미기동·Apple Silicon 에뮬레이션·matplotlib 한글 폰트 문제 등 "
    "환경 이슈도 동일 파일에 기록되어 있다. 출처: report/stage6_docking_decisions.md"
)

add_para(doc, "9-2. 변경 로그 (report/change_log.md)", bold=True)
add_para(doc, changelog.strip())

add_para(doc, "9-3. AChE 구조 선정 설계 오류와 재실행 (report/ACHE_tie_resolution.md)", bold=True)
add_para(doc,
    "1단계 구조 선정에서 참조약물 우선이 아닌 해상도 우선으로 설계해 "
    "4M0E(1YL Dihydrotanshinone I, 2.00 Å)가 선정된 설계 오류가 있었다. "
    "검증 항목(선정 구조보다 해상도가 좋은 탈락 구조 3개 이상 나열)이 충족 불가능해지면서 "
    "오류가 드러났고, 우선순위를 참조약물 우선으로 수정해 재실행했다. "
    "이후 6O4W/E20 선정, 4EY7과 동률 처리로 4EY7 확정. "
    "상세 판정 기준은 report/ACHE_tie_resolution.md에 기록되어 있다."
)

add_para(doc, "9-4. 동률 기준 수정 (NEXT_STEPS.md)", bold=True)
add_para(doc,
    "NEXT_STEPS.md에서 2-6 해상도 동률 허용 범위(0.05 Å)와 2-7 R-free 허용 범위(0.002) "
    "규칙을 추가했으며, 해상도 2.35 vs 2.3509 비교에서 유효 자리수가 다른 값을 직접 "
    "비교하는 문제를 해결했다. "
    "1차 설계 오류(4M0E 오선정)와 해상도 동률 문제의 시행착오는 "
    "NEXT_STEPS.md E절에 기록되어 있다."
)

# ─── 10. 한계 ───
add_heading(doc, "10. 한계")
add_para(doc,
    "다음 한계 문장은 SKILL.md 3절의 필수 문장을 그대로 포함한다."
)
add_para(doc,
    "1. 도킹 점수(affinity, CNN pose score)는 실험 결합력이 아니다. 순위용으로만 썼다."
)
add_para(doc,
    f"2. 재도킹 RMSD {redock_rmsd} Å은 자세를 재현했다는 뜻이지, 후보가 결합한다는 뜻이 아니다."
)
add_para(doc,
    "3. 단일 수용체 구조(4EY7 사슬 A)의 고정 자세를 썼다. 단백질 유연성·물 분자·이온화 "
    "상태는 반영하지 않았다."
)
add_para(doc,
    "4. 후보마다 3D 좌표 1개(ETKDG+MMFF)에서 출발했다."
)
add_para(doc,
    "5. 염 제거로 일부 후보의 전하 상태가 원 배포 형태와 다르다."
)
add_para(doc,
    f"6. 예측 pIC50과 도킹 점수의 순위상관이 음수(−{abs(summary['rank_correlation']['pred_pic50_vs_cnn_pose'])})다. "
    "활성 모델이 적용 범위 밖에서 외삽했을 가능성을 함께 적는다."
)
add_para(doc,
    "7. 최종 후보는 실험 검증 대상 목록일 뿐이다."
)
add_para(doc,
    f"추가: GNINA 버전 {gnina_version}로 실행. Apple Silicon(M3)에서 amd64 이미지를 "
    "에뮬레이션으로 실행해 GPU를 사용하지 못했고, 분자당 약 30~50초가 소요됐다."
)

# ─── 11. 부록 ───
add_heading(doc, "11. 부록")
add_para(doc, "A. 최종 후보 상위 10개 ID (top_candidates.csv)", bold=True)
add_table(doc,
    ["순위", "ID", "최종 rank_sum", "파일", "SHA256 앞12자"],
    [
        [r["final_rank"], r["id"], r["rank_sum"], "experiment/stage6/analysis/top_candidates.csv", sha12(f"{ROOT}/experiment/stage6/analysis/top_candidates.csv")]
        for r in top[:10]
    ],
    col_widths=[0.5, 1.4, 1.2, 2.3, 1.0]
)

add_para(doc, "B. 재현 방법", bold=True)
add_para(doc,
    "1. 1단계: experiment/stage1/ 에서 ChEMBL 배포 파일 파싱, Ro5·골격별 대표 필터 "
    "(stage_counts.csv 확인)."
)
add_para(doc,
    "2. 2~4단계: experiment/stage{2,3,4}/ 의 run_config.json에 따라 용해도 MLP, "
    "ADMET-AI, chemprop D-MPNN 예측 수행."
)
add_para(doc,
    "3. 5단계: experiment/stage5/ 에서 상위 100개 도킹 대상 선정."
)
add_para(doc,
    "4. 6단계 준비: experiment/stage6/run_config.json → 수용체 전처리, "
    "염 제거, ETKDGv3 + MMFF94 3D 좌표 생성."
)
add_para(doc,
    "5. 6단계 검증: experiment/stage6/results/run_config_redock.json → "
    f"E20 재도킹 RMSD {redock_rmsd} Å 확인."
)
add_para(doc,
    "6. 6단계 본 도킹: experiment/stage6/results/run_config_main.json → "
    "GNINA 병렬 도킹(2작업자, exhaustiveness 8, num_modes 9)."
)
add_para(doc,
    "7. 분석: experiment/stage6/analysis/summary.json의 선정 규칙으로 최종 후보 도출."
)

add_para(doc, "C. 근거 파일과 SHA-256 앞 12자", bold=True)
add_table(doc,
    ["파일", "용도", "SHA256 앞12자"],
    [
        ["experiment/stage1/stage_counts.csv", "1단계 단계별 수, S0b 파싱 성공", sha12(f"{ROOT}/experiment/stage1/stage_counts.csv")],
        ["experiment/stage2/stage_counts.csv", "2단계 logS 필터 수", sha12(f"{ROOT}/experiment/stage2/stage_counts.csv")],
        ["experiment/stage3/stage_counts.csv", "3단계 ADMET 필터 수", sha12(f"{ROOT}/experiment/stage3/stage_counts.csv")],
        ["experiment/stage4/stage_counts.csv", "4단계 pIC50 필터 수", sha12(f"{ROOT}/experiment/stage4/stage_counts.csv")],
        ["experiment/stage5/stage_counts.csv", "5단계 도킹 대상 선정 수", sha12(f"{ROOT}/experiment/stage5/stage_counts.csv")],
        ["experiment/stage6/status_summary.csv", "6단계 SDF 생성 성공/실패", sha12(f"{ROOT}/experiment/stage6/status_summary.csv")],
        ["experiment/stage6/results/docking_main.csv", "도킹 결과 100개", sha12(f"{ROOT}/experiment/stage6/results/docking_main.csv")],
        ["experiment/stage6/analysis/top_candidates.csv", "최종 후보 상위 10개", sha12(f"{ROOT}/experiment/stage6/analysis/top_candidates.csv")],
        ["experiment/stage6/results/run_config_redock.json", "재도킹 RMSD 등", sha12(f"{ROOT}/experiment/stage6/results/run_config_redock.json")],
        ["experiment/stage6/bench/bench_report.json", "병렬화 비교", sha12(f"{ROOT}/experiment/stage6/bench/bench_report.json")],
        ["experiment/stage6/results/run_config_main.json", "GNINA 버전, 도킹 설정", sha12(f"{ROOT}/experiment/stage6/results/run_config_main.json")],
        ["experiment/stage6/run_config.json", "도킹 준비 설정", sha12(f"{ROOT}/experiment/stage6/run_config.json")],
        ["report/ACHE_tie_resolution.md", "AChE 구조 선정·동률 처리", sha12(f"{ROOT}/report/ACHE_tie_resolution.md")],
        ["report/stage6_docking_decisions.md", "6단계 결정·수정 기록", sha12(f"{ROOT}/report/stage6_docking_decisions.md")],
        ["report/change_log.md", "커밋 이력 변경 경과", sha12(f"{ROOT}/report/change_log.md")],
        ["NEXT_STEPS.md", "동률 기준 수정 설계", sha12(f"{ROOT}/NEXT_STEPS.md")],
        ["experiment/stage6/analysis/summary.json", "최종 후보 선정 규칙", sha12(f"{ROOT}/experiment/stage6/analysis/summary.json")],
        ["experiment/structures/pdb_report_ache.json", "AChE PDB 구조 검색", sha12(f"{ROOT}/experiment/structures/pdb_report_ache.json")],
        ["experiment/stage2/run_config.json", "용해도 MLP 설정", sha12(f"{ROOT}/experiment/stage2/run_config.json")],
        ["experiment/stage2/train_report.json", "용해도 MLP 성능", sha12(f"{ROOT}/experiment/stage2/train_report.json")],
        ["experiment/stage3/run_config.json", "ADMET-AI 설정", sha12(f"{ROOT}/experiment/stage3/run_config.json")],
        ["experiment/stage4/run_config.json", "chemprop D-MPNN 설정", sha12(f"{ROOT}/experiment/stage4/run_config.json")],
        ["experiment/stage4/train_report.json", "chemprop D-MPNN 성능", sha12(f"{ROOT}/experiment/stage4/train_report.json")],
    ],
    col_widths=[2.3, 2.0, 1.3]
)

# 저장
out = f"{ROOT}/report/final.docx"
doc.save(out)
print(f"저장 완료: {out}")
print(f"파일 크기: {os.path.getsize(out)} bytes")
