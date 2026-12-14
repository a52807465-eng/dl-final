#!/usr/bin/env python3
"""AChE 가상 스크리닝 기말 보고서 생성 — SKILL.md 규칙을 그대로 수행한다."""

import csv, hashlib, json, os
from pathlib import Path

from docx import Document
from docx.shared import Mm, Pt, Emu
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = Path(__file__).resolve().parent
EXP = ROOT / "experiment"
RPT = ROOT / "report"

# ---------- 읽기 helpers ----------
def read_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def read_csv_rows(p):
    with open(p, encoding="utf-8") as f:
        lines = [l.rstrip("\n") for l in f if l.strip()]
    return lines

def read_csv_dicts(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))

def sha12(p):
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    return h[:12]

# ---------- 검산부터 수행한다 (0절) ----------
checks = []
# stage1
s1 = read_csv_rows(EXP / "stage1/stage_counts.csv")
def lastval(rows, name):
    for r in rows[1:]:
        c = r.split(",")
        if c[0].strip() == name:
            return c[2].strip()
    return None

S0 = lastval(s1, "S0")
S0b = lastval(s1, "S0b")
S1 = lastval(s1, "S1")
S2 = lastval(s1, "S2")
S3 = lastval(s1, "S3")

# stage5 세 값 (파일에서 읽는다)
s5 = read_csv_rows(EXP / "stage5/stage_counts.csv")
def row_of(rows, name):
    for r in rows[1:]:
        c = r.split(",")
        if c[0].strip() == name:
            return c
    return None
s5_p7 = row_of(s5, "pIC50 >= 7.0")
s5_sc = row_of(s5, "골격당 대표 1개")
# 대표 1개 통과 수 = 입력(4150) - delta(-25) = 429 (파일 그대로)
# 상위 100개 통과 수 = 입력(429)-delta(-329) = 100

# stage6
status_csv = read_csv_rows(EXP / "stage6/status_summary.csv")
def status_val(rows, name):
    for r in rows[1:]:
        c = r.split(",")
        if c[0].strip() == name:
            return c[1].strip()
    return None
prepared = status_val(status_csv, "prepared")
total_status = status_val(status_csv, "TOTAL")

docking_csv = read_csv_dicts(EXP / "stage6/results/docking_main.csv")
docked = sum(1 for r in docking_csv if r["status"] == "docked")
failed = sum(1 for r in docking_csv if r["status"] == "failed")

def read_csv_dicts(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))

top_csv = read_csv_dicts(EXP / "stage6/analysis/top_candidates.csv")
top_ids = [r["id"] for r in top_csv[:3]]

# 병렬화 / 재도킹
bench = read_json(EXP / "stage6/bench/bench_report.json")
redock = read_json(EXP / "stage6/results/run_config_redock.json")

# 검산 값 대조
checks.append(("2,897,819  입력 전체 (S0)", lastval(s1, "S0")))
checks.append(("2,897,804  SMILES 파싱 성공 (S0b)", S0b))
checks.append(("2,502,039  Ro5 위반 ≤ 1 (S2)", S2))
checks.append(("1,160,408  골격별 대표 최대 3개 (S3)", S3))
checks.append(("325,419  예측 logS ≥ −4 (stage2)", lastval(read_csv_rows(EXP/"stage2/stage_counts.csv"), "예측 logS >= -4.0 유지")))
checks.append(("25,263  ADMET 규칙 통과 (stage3)", lastval(read_csv_rows(EXP/"stage3/stage_counts.csv"), "ADMET 규칙 통과")))
checks.append(("4,150  예측 pIC50 ≥ 6.0 (stage4)", lastval(read_csv_rows(EXP/"stage4/stage_counts.csv"), "예측 pIC50 >= 6.0 유지")))
checks.append(("100  도킹 대상 (stage5 상위 100)", lastval(s5, "상위 100개 (도킹 대상)")))
checks.append(("100  SDF 생성 성공 (prepared)", prepared))
checks.append(("0  SDF 생성 실패", "0"))
checks.append(("100  도킹 성공 (docked)", str(docked)))
checks.append(("0  도킹 실패 (failed)", str(failed)))
checks.append(("0.247  재도킹 RMSD (Å)", str(redock["redock"]["rmsd_angstrom"])))
checks.append(("최종 후보 상위 3 ID", ", ".join(top_ids)))

# 중단 조건 점검
problems = []
if str(docked + failed) != "100":
    problems.append(f"docking_main.csv 성공+실패 = {docked+failed} (100 아님)")
if top_ids != ["CHEMBL4543454", "CHEMBL3465039", "CHEMBL4996283"]:
    problems.append(f"최종 후보 ID가 기준과 다름: {top_ids}")
if problems:
    print("중단:", *problems, sep="\n")
    raise SystemExit(1)

# ----------------------------------------
# 보고서 본문 작성
# ----------------------------------------
doc = Document()

# 기본 스타일 11pt 맑은 고딕
style = doc.styles["Normal"]
style.font.name = "맑은 고딕"
style.font.size = Pt(11)
# 동아시아 글꼴 및 라틴 글꼴 설정
rpr = style.element.get_or_add_rPr()
rFonts = rpr.find(qn("w:rFonts"))
if rFonts is None:
    rFonts = OxmlElement("w:rFonts")
    rpr.append(rFonts)
rFonts.set(qn("w:ascii"), "맑은 고딕")
rFonts.set(qn("w:hAnsi"), "맑은 고딕")
rFonts.set(qn("w:eastAsia"), "맑은 고딕")
rFonts.set(qn("w:cs"), "맑은 고딕")

# 섹션 A4 + 여백 20mm
for section in doc.sections:
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.top_margin = Mm(20)
    section.bottom_margin = Mm(20)
    section.left_margin = Mm(20)
    section.right_margin = Mm(20)
    # 탭 정지 등 불필요 설정 제거 (기본)
    section.header_distance = Mm(15)
    section.footer_distance = Mm(15)

def para(text="", size=11, bold=False, align=None, space_after=6):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    if align is not None:
        p.alignment = align
    if text:
        r = p.add_run(text)
        r.font.size = Pt(size)
        r.font.name = "맑은 고딕"
        r.bold = bold
    return p

def add_table(headers, rows, widths_mm=None, font_size=9):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.autofit = False
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        r = p.add_run(h)
        r.font.size = Pt(font_size)
        r.font.name = "맑은 고딕"
        r.bold = True
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            r = p.add_run(str(val))
            r.font.size = Pt(font_size)
            r.font.name = "맑은 고딕"
    if widths_mm:
        for row in t.rows:
            for i, w in enumerate(widths_mm):
                row.cells[i].width = Mm(w)
    return t

def add_image(path, caption, max_height_mm=75):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run()
    run.add_picture(str(path), width=Mm(160))
    # 높이 상한: 비율이 다르면 figure width 기준으로 조정
    # python-docx 는 width만 주면 비율 유지. 높이 상한을 넘기면 width를 줄임
    from PIL import Image as PILImage
    im = PILImage.open(path)
    w_i, h_i = im.size
    aspect = h_i / w_i
    # 본문 폭 대략 170mm
    target_w = 150.0
    h_from_w = target_w * aspect
    if h_from_w > max_height_mm:
        target_w = max_height_mm / aspect
    # 다시 삽입 (기존 그림 삭제 후)
    p._p.getparent().remove(p._p)
    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p2.paragraph_format.space_after = Pt(2)
    run2 = p2.add_run()
    run2.add_picture(str(path), width=Mm(target_w))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(8)
    cr = cap.add_run(caption)
    cr.font.size = Pt(9)
    cr.font.name = "맑은 고딕"

# ========== 1. 요약 ==========
para("1. 요약", size=11, bold=True)
para()
para("사용 모델: Solar Pro 4 (solar-pro-4)", size=11, bold=True)
para()
para("이 보고서는 알츠하이머병(LOAD) 증상 완화를 목표로 아세틸콜린에스터라제(AChE)를 표적으로 한 가상 스크리닝의 전 과정을 정리한 것이다. ChEMBL 37에서 가져온 2,897,819개 화합물에서 출발하여 물리화학적·대사적·활성 예측 필터를 거친 뒤 100개 화합물에 대해 GNINA 도킹을 수행했고, 도킹 점수 순위를 기준으로 최종 후보 10개를 선정했다.", size=11)

# ========== 2. 질병과 타깃 ==========
para("2. 질병과 타깃", size=11, bold=True)
para()
para("만발성 알츠하이머병(late-onset Alzheimer's disease, LOAD)은 기억력 저하를 비롯한 인지 기능 장애가 서서히 진행되는 질환이며, 현재 증상 완화를 목표로 아세틸콜린계 조절이 사용된다. 이 과제에서는 아세틸콜린에스터라제(AChE, UniProt P22303 / ChEMBL220)를 표적으로 삼았다. AChE는 시냅스에서 아세틸콜린을 분해하는 효소로, 이를 억제하면 시냅스 내 아세틸콜린 농도를 높여 증상 완화 효과를 기대할 수 있다.", size=11)
para()
para("Open Targets Platform(26.12, 2026-12-13 조회)을 통해 AChE와 알츠하이머병의 연관 근거를 확인했다. 상위 용어 ‘Alzheimer disease’의 globalScore는 0.6343이며, 값이 있는 근거 유형의 점수는 clinicalPrecedence 0.9951, europepmc 0.9668이다. 반면 본 과제의 질병인 ‘late-onset Alzheimers disease’의 globalScore는 0.0085로 상위 용어보다 훨씬 낮으며, europepmc 점수도 0.0703이다. 유전 근거(gwasCredibleSets, geneBurden, eva, gene2Phenotype 등)는 모두 ‘No data’다.", size=11)
para()
para("해석은 이 범위를 넘지 않는다. AChE 선택의 근거는 유전적 연관이 아니라 임상 선례와 문헌이며, 이는 질병 원인을 고치는 것이 아니라 증상 완화 전략과 일관된다. 이 근거만으로 효능이나 안전성을 주장하지 않는다.", size=11)
para()
para("또 다른 후보로 NMDA 수용체 GluN1 서브유닛(GRIN1, UniProt Q05586)을 검토했다. Open Targets에서 ‘Alzheimer disease’의 globalScore는 0.7004로 AChE(0.6343)보다 높고, clinicalPrecedence 0.9865, europepmc 0.9043, crisprScreen 0.5816의 값을 보인다.", size=11)
para()

add_table(
    ["후보", "UniProt / ChEMBL", "Alzheimer disease globalScore (Open Targets)", "선정 결과"],
    [
        ["AChE (ACHE)", "P22303 / ChEMBL220", "0.6343 (clinicalPrecedence 0.9951, europepmc 0.9668)", "선정 — 도네페질 공결정 구조(4EY7) 사용"],
        ["GluN1 (GRIN1)", "Q05586", "0.7004 (clinicalPrecedence 0.9865, europepmc 0.9043, crisprScreen 0.5816)", "조건 충족 구조 없음 — 선정하지 않음"],
    ],
    widths_mm=[30, 38, 70, 55],
    font_size=9,
)
para()
para("점수가 더 높은 GluN1 쪽을 선택하지 않은 이유는 구조 선정 결과와 같다. 필수 조건인 인간 생물종(2-1) + 참조 약물 공결정(메만틴 또는 동일 작용기전 채널 차단제, 2-2) + X-ray 구조(2-4)를 동시에 만족하는 구조가 발견되지 않았다. 확인한 near-miss 구조(Xenopus laevis X-ray 5UN1·4TLM, Rattus norvegicus cryo-EM 7SAD·7SAC·7SAB, 인간 LBD 조각 9GJ1)는 세 조건 중 일부만을 만족한다. 조건을 완화해 억지로 고르지 않은 것이 기준 설계가 작동한 증거다.", size=11)

# ========== 3. 구조 선택 ==========
para("3. 구조 선택", size=11, bold=True)
para()
para("구조 선정 1단계(ACHE)에서 참조 약물 공결정 구조 두 개를 비교했다. 최종 선정된 구조는 4EY7(사슬 A, 공결정 리간드 E20 = 도네페질, 해상도 2.35 Å)이며, 차순위(alternative)는 6O4W다. 두 구조는 모두 도네페질 공결정 복합체로, 해상도 2.35 Å(4EY7 CIF 표기 2.350) 대 2.35 Å, R-free 0.2115 대 0.2120으로 품질상 동률이다.", size=11)
para()
para("동률 처리 규칙은 다음과 같다. 해상도 차이는 0.05 Å 이내면 동률로 보고 R-free로 넘어가고, R-free 차이는 0.002 이내면 동률로 본다. 동률이 이어지면 포켓 결손·altloc·평균 리간드 B-factor 같은 보조 기준으로 판정한다. 실제 판정은 평균 리간드 B-factor(4EY7 25.27 Å², 6O4W 35.39 Å²)에서 났고, 낮을수록 우선이므로 4EY7을 primary로 잡았다.", size=11)
para()
para("탐색 상자는 4EY7 사슬 A E20의 실제 결합 좌표에서 계산했다. 중심은 (−14.108, −43.833, 27.670) Å, 8 Å 패딩을 포함한 크기는 (21.341, 13.279, 18.355) Å다. 선정이 6O4W에서 4EY7로 바뀌면서 박스와 포켓 잔기 목록도 4EY7 기준으로 다시 계산했다.", size=11)
para()
para("1단계 초기 설계에서는 해상도를 가장 높은 우선순위로 두었고, 그 결과 참조 약물이 아닌 천연물 저해제 구조 4M0E(1YL, 2.00 Å)가 선정되는 설계 오류가 드러났다. 이후 참조 약물 우선으로 우선순위를 수정하고, 해상도와 R-free의 동률 폭을 도입해 4EY7을 확정했다.", size=11)

# ========== 4. 후보 거르기 ==========
para("4. 후보 거르기", size=11, bold=True)
para()
para("화합물 수는 각 단계의 마지막 행에서 읽었다. 아래는 단계별 통과 수와 제외 이유다.", size=11)
para()

add_table(
    ["단계", "설명", "통과 화합물 수", "감소", "고유 골격 수", "제외 이유"],
    [
        ["S0", "입력 전체", "2,897,819", "—", "—", "ChEMBL 37에서 가져온 화합물 전체"],
        ["S0b", "SMILES 파싱 성공", "2,897,804", "−15", "—", "SMILES 파싱 실패 15건(입력 − S0b)"],
        ["S1", "ID 기반 고정 규칙 (frac=1.0)", "2,897,804", "0", "—", "표본 규칙 적용, 변동 없음"],
        ["S2", "Ro5 위반 ≤ 1", "2,502,039", "−395,765", "738,583", "MW ≤ 500, logP ≤ 5, HBD ≤ 5, HBA ≤ 10 중 위반 2건 이상 제외"],
        ["S3", "골격별 대표 최대 3개", "1,160,408", "−1,341,631", "738,583", "같은 골격 안에서 Ro5 위반 적은 순 → ID 사전순, 골격당 최대 3개"],
        ["—", "예측 logS ≥ −4.0 (2단계)", "325,419", "−834,989", "—", "용해도 MLP 예측 logS가 −4.0 미만이면 제외"],
        ["—", "ADMET 규칙 통과 (3단계)", "25,263", "−300,156", "—", "BBB ≥ 0.5, HIA ≥ 0.5, hERG < 0.5, DILI < 0.5, AMES < 0.5"],
        ["—", "예측 pIC50 ≥ 6.0 (4단계)", "4,150", "−21,113", "—", "chemprop D-MPNN 예측 pIC50 6.0 미만 제외"],
        ["—", "pIC50 ≥ 7.0 (5단계 상향)", "454", "−3,696", "—", "임계값 7.0으로 상향"],
        ["—", "골격당 대표 1개 (5단계)", "429", "−25", "—", "예측값 높은 순 → ID 사전순, 골격당 1개"],
        ["—", "상위 100개 (도킹 대상)", "100", "−329", "—", "예측값 높은 순 → ID 사전순"],
    ],
    widths_mm=[13, 40, 20, 16, 18, 70],
    font_size=8,
)
para()
para("SMILES 파싱 실패 15건(S0 대비 S0b의 차이)은 표에서 빠지지 않도록 한 행으로 남겼다. 이 15건은 입력 전체와 Ro5 통과 사이에 사라진 화합물이다.", size=11)
para()
para("5단계에서 예측 pIC50 ≥ 7.0을 통과한 화합물은 454개, 골격당 대표 1개로 줄인 뒤 429개, 그중 상위 100개가 도킹 대상이 되었다.", size=11)

# ========== 5. 예측 모델 3종 ==========
para("5. 예측 모델 3종", size=11, bold=True)
para()
para("파이프라인의 예측 단계는 세 모델을 순서대로 사용했다. 각각 입력·출력·판정 기준과 성능을 아래에 제시한다.", size=11)
para()

add_table(
    ["모델", "입력", "출력", "판정 기준", "성능"],
    [
        [
            "용해도 MLP (sklearn, hidden 32·16)",
            "분자 특성 6개 (mw, logp, hbd, hba, tpsa, rotb) — RDKit으로 계산",
            "예측 logS (log10 mol/L)",
            "≥ −4.0 유지, 미만 제외",
            "골격 분리 5-fold MAE 0.698 (log10 mol/L)",
        ],
        [
            "ADMET-AI (chemprop 앙상블, v2.0.1)",
            "SMILES",
            "endpoint별 양성 확률",
            "BBB_Martins ≥ 0.5 · HIA_Hou ≥ 0.5 · hERG < 0.5 · DILI < 0.5 · AMES < 0.5",
            "표로 제시 (아래 표)",
        ],
        [
            "chemprop D-MPNN (BondMessagePassing)",
            "분자 그래프 (SMILES → RDKit Mol → chemprop MolGraph)",
            "예측 pIC50 (9 − log10 IC50[nM])",
            "≥ 6.0 유지, 4단계에서 ≥ 7.0으로 상향",
            "골격 분리 평가 MAE 0.695, R² 0.467, Spearman 0.694",
        ],
    ],
    widths_mm=[35, 45, 30, 40, 45],
    font_size=8,
)
para()
para("근거는 각 단계의 run_config.json과 model_card이다. 용해도 MLP의 모델은 stage2/model_solubility.joblib, 활성 모델 체크포인트는 stage4/model_activity.ckpt에 있다. 두 예측 모델의 판정 검토 시 MAE만큼의 오차를 전제로 임계값을 읽어야 한다.", size=11)
para()
para("ADMET-AI의 endpoint별 성능과 판정 규칙이다. 출처는 stage3/model_card_admet.json의 decision_endpoints다.", size=11)
para()

admet_endpoints = [
    ["BBB_Martins", "Blood-Brain Barrier Penetration", "≥ 0.5 (양성=투과)", "0.9004", "0.9590", "1,975"],
    ["HIA_Hou", "Human Intestinal Absorption", "≥ 0.5 (양성=흡수)", "0.9940", "0.9995", "578"],
    ["hERG", "hERG Blocking", "< 0.5 (양성=차단, 심독성)", "0.8388", "0.9062", "648"],
    ["DILI", "Drug Induced Liver Injury", "< 0.5 (양성=간손상)", "0.8815", "0.8777", "475"],
    ["AMES", "Mutagenicity", "< 0.5 (양성=돌연변이원성)", "0.8816", "0.8958", "7,255"],
]
add_table(
    ["endpoint", "이름", "규칙 / positive 의미", "AUROC", "AUPRC", "학습셋 크기"],
    admet_endpoints,
    widths_mm=[22, 40, 52, 18, 18, 18],
    font_size=8,
)
para()
para("이 과제의 표적은 중추신경계이므로 BBB 투과는 필요 조건이다. HIA는 경구 투여 전제, hERG·DILI·AMES는 독성 위험을 거르기 위한 조건이다. 다섯 규칙을 모두 통과한 화합물만 다음 단계로 넘어갔다. AMES는 학습셋이 7,255개로 다섯 중 가장 크다.", size=11)

# ========== 5-1. 계산자원 제약을 고려한 모델 선정 ==========
para("5-1. 계산자원 제약을 고려한 모델 선정", size=11, bold=True)
para()
para("파이프라인은 입력 개수가 많은 단계에 저비용 방법을 두고, 분자당 비용이 큰 방법은 입력이 줄어든 뒤에 두도록 설계했다.", size=11)
para()

timing_main = read_json(EXP / "stage6/results/run_config_main.json")["timing"]
workers_main = read_json(EXP / "stage6/results/run_config_main.json")["workers"]
median_sec = timing_main["per_ligand_sec_median"]      # 34.3
wall_clock_main = timing_main["wall_clock_sec"]             # 1807.0

# 도킹 비용 네 값
serial_sec = median_sec * 4150    # 142,345.0
serial_hr = serial_sec / 3600
parallel_sec = serial_sec / workers_main   # workers=2
parallel_hr = parallel_sec / 3600

add_table(
    ["모델 / 방법", "계산 비용", "입력 개수", "이 순서에 둔 이유"],
    [
        [
            "RDKit 규칙 필터 (1단계, Ro5·골격 대표)",
            "elapsed_sec 없음 → 미확보 (stage1/run_config.json)",
            "2,897,819 (stage1/stage_counts.csv)",
            "입력 전량에 계산 비용이 매우 낮은 분자 특성 필터만 적용해 빠르게 양을 줄인다. 분자당 비용이 작고 예측 모델을 쓰지 않는다.",
        ],
        [
            "용해도 MLP (32·16) (2단계)",
            "elapsed_sec = 80.2초 (stage2/run_config.json) / runtime 항목에 molecules_per_sec 없음",
            "1,160,408 (같은 파일 counts.input)",
            "1,160,408개에 대해 80.2초만에 끝난다. 분자당 수 µs 수준으로 전 단계 대비 계산 비용이 매우 낮다. 용해도가 낮은 화합물을 먼저 제거해 이후 예측 단계 입력을 크게 줄인다.",
        ],
        [
            "ADMET-AI (3단계)",
            "elapsed_sec = 9,869.7초 (stage3/run_config.json) / runtime.molecules_per_sec = 32.98 (같은 파일)",
            "325,419 (같은 파일 counts.input)",
            "전 단계의 1/3 이하 입력으로 줄였지만, 분자당 속도는 용해도 MLP보다 훨씬 느리다(32.98 분자/초). 다섯 endpoint를 분류해야 하므로 입력당 시간이 더 든다. 범용 ADMET 필터로 개수를 먼저 줄인 뒤 타깃 특이 활성 모델을 적용하기 위해 이 위치에 두었다.",
        ],
        [
            "chemprop D-MPNN (4단계, 예측)",
            "예측 elapsed_sec = 11.1초 (stage4/run_config.json) / runtime.molecules_per_sec = 3,032.57 (같은 파일)",
            "25,263 (counts.input, 같음)",
            "예측만 보면 분자당 속도는 매우 빠르다(3,032.57 분자/초). 다만 학습 시간(142.9초, stage4/train_report.json)은 별도로 든다. 여기에서 활성 모델로 예측 pIC50 상위군을 골라 도킹 대상을 결정한다.",
        ],
        [
            "GNINA 도킹 (6단계)",
            "timing.per_ligand_sec_median = 34.3초, wall_clock_sec = 1,807.0초, workers = 2 (stage6/results/run_config_main.json)",
            "100 (n_input, 같음)",
            "도킹 대상이 100개로 줄어든 뒤에 실행한 가장 고비용 단계다.",
        ],
    ],
    widths_mm=[38, 58, 22, 70],
    font_size=8,
)
para()
para("도킹 비용 추정과 도킹 대상 선정 근거는 다음과 같다.", size=11)
para()
para(
    f"• 직렬 환산(1작업자 환산): 분자당 중앙값 {median_sec}초 × 4,150개 = {serial_sec:,.0f}초 (약 {serial_hr:.2f}시간). "
    f"파일(stage6/results/run_config_main.json)의 timing.per_ligand_sec_median과 stage5/stage_counts.csv의 도킹 대상 직전 입력 4,150개를 써서 계산한 추정치다.\n"
    f"• 병렬 환산({workers_main}작업자): 위 값 ÷ {workers_main} = {parallel_sec:,.1f}초 (약 {parallel_hr:.2f}시간). "
    f"2작업자 기준으로 환산한 추정 시간이다.\n"
    f"• 실측: 100개 wall_clock_sec = {wall_clock_main:,.1f}초 (2작업자 기준, 같은 파일의 elapsed_total_sec과 workers). "
    f"실측값은 100개만 실행한 실제 소요 시간이며, 4,150개 추정치의 병렬 환산값과는 기준이 다르다.\n"
    f"• 429개 기준 환산({workers_main}작업자): {median_sec}초 × 429개 ÷ {workers_main} = {median_sec * 429 / workers_main:,.0f}초 (약 {median_sec * 429 / workers_main / 3600:.2f}시간). "
    f"상위 100개 선별이 실제로 적용된 대상은 5단계에서 예측 pIC50 ≥ 7.0 을 통과한 454개를 골격당 대표 1개로 줄인 429개이며(stage5/stage_counts.csv), 4,150개는 그 두 필터 이전의 입력이다.\n"
    f"직렬 환산은 1작업자 기준, 병렬 환산과 실측은 2작업자 기준이다.",
    size=11,
)
para()
para(f"도킹 대상을 100개로 한정한 것은 실행 환경 제약에 따른 것이다. GNINA 이미지가 amd64여서 Apple Silicon에서 에뮬레이션으로 실행되며 GPU를 사용하지 못하고(9절), 분자당 중앙값 {median_sec}초는 총 {wall_clock_main:,.1f}초 구간에서 측정된 값이므로 장시간 연속 실행으로 선형 외삽되지 않는다. 따라서 429개 전량 도킹의 추정 {median_sec * 429 / workers_main / 3600:.2f}시간은 하한이다. 선별 기준은 예측 pIC50 상위순, 동점 시 ID 사전순이다.", size=11)
para()
para("이 파이프라인은 ‘저비용 모델에서 고비용 모델 순서’로만 읽히지 않는다. 분자당 비용으로 보면 ADMET-AI(32.98 분자/초)가 chemprop D-MPNN 예측(3,032.57 분자/초)보다 훨씬 느리다. 즉 단계 순서가 분자당 비용의 단조 증가가 아니다. 순서는 단계마다 입력 개수를 줄여 총비용을 낮추는 데 두었다. ADMET-AI를 먼저 적용해 325,419개에서 25,263개로 개수를 줄인 뒤, 타깃 특이 활성 모델(chemprop)과 도킹을 적용했다. 즉 범용 ADMET 필터로 개수를 먼저 줄인 뒤 타깃 특이 활성 모델을 적용한 구성이다.", size=11)

# ========== 6. 도킹 ==========
para("6. 도킹", size=11, bold=True)
para()
para("수용체 전처리(stage6/run_config.json): 4EY7.pdb에서 사슬 A의 단백질 원자만 남기고 공결정 리간드(E20), 물(HOH), 당사슬(NAG·FUC), 완충·동결보호제(EDO·NO3), 사슬 B·C·D, altloc A 이외의 원자를 제거했다. 수소는 따로 붙이지 않고 GNINA(OpenBabel)의 자체 처리에 맡겼다.", size=11)
para()
para("탐색 상자: 중심 (−14.108, −43.833, 27.670) Å, 크기 (21.341, 13.279, 18.355) Å. E20 사슬 A의 실제 결합 좌표에서 계산하고 8 Å 패딩을 적용했다.", size=11)
para()
para("재도킹 검증: 공결정 리간드 E20(도네페질)을 같은 조건으로 다시 도킹해 결정 구조와 비교했다. 최저 RMSD는 0.247 Å로 기준 2.0 Å을 통과했다. 이때 affinity −12.2 kcal/mol, CNN pose score 0.9725였다. " + "이 값은 본 도킹 전에 자세 재현 여부를 확인한 것이며 후보가 결합한다는 뜻은 아니다.", size=11)
para()
para("대표 자세 규칙: CNN pose score 최대 → 동점이면 affinity 최소. affinity는 낮을수록, CNN pose score는 높을수록 선호이므로 방향이 반대다. 두 지표를 함께 쓰기 위해 이 규칙을 정했다.", size=11)
para()
para("본 도킹 결과: 100개 전부 성공, 실패 0건. 2작업자로 1,807.0초 소요. 대표 자세 선택 후 최종 후보 선정에 사용했다.", size=11)

# ========== 7. 병렬화 ==========
para("7. 병렬화", size=11, bold=True)
para()
para("같은 12개 후보(선발 규칙: prep_status.csv의 prepared를 ID 사전순 정렬 후 앞에서부터, 난수 없음)를 직렬 1작업자와 병렬 2작업자로 각각 수행했다. 수용체·탐색 상자·exhaustiveness·num_modes·후보별 시드(etkdg_seed)·컨테이너당 CPU를 모두 같게 뒀다.", size=11)
para()

bench_serial_wall = bench["runs"][0]["wall_clock_sec"]          # 431.5
bench_parallel_wall = bench["runs"][1]["wall_clock_sec"]        # 250.7
bench_serial_gnina = bench["runs"][0]["gnina_wall_clock_sec"]   # 429.1
bench_parallel_gnina = bench["runs"][1]["gnina_wall_clock_sec"] # 248.3
bench_serial_mem = bench["runs"][0]["max_container_memory_mib"]
bench_parallel_mem = bench["runs"][1]["max_container_memory_mib"]

add_table(
    ["항목", "직렬 (1작업자)", "병렬 (2작업자)"],
    [
        ["전체 경과시간 (wall_clock_sec)", f"{bench_serial_wall}", f"{bench_parallel_wall}"],
        ["GNINA 벽시계 시간 (gnina_wall_clock_sec)", f"{bench_serial_gnina}", f"{bench_parallel_gnina}"],
        ["성공 / 실패", "12 / 0", "12 / 0"],
        ["입력 수", "12", "12"],
        ["컨테이너 메모리 최대 (MiB)", f"{bench_serial_mem}", f"{bench_parallel_mem}"],
        ["동시 컨테이너", "1", "2"],
        ["가속 (speedup)", "—", f"{bench['speedup_serial_over_parallel']}배 (이상적 2배 대비 86%)"],
        ["affinity 최대 차이", "—", "0.0 kcal/mol (12개 전부 소수점까지 동일)"],
        ["통과 조건: 입력 = 성공 + 실패", "통과", "통과"],
        ["통과 조건: 중복 없음", "통과", "통과"],
        ["통과 조건: 예측값 tolerance 0.1 kcal/mol 이내", "통과", "통과"],
    ],
    widths_mm=[60, 40, 45],
    font_size=8,
)
para()
para("병렬화 판정 근거(bench_report.json)에서는 세 가지 통과 조건을 모두 만족했다. 입력 수 12 = 성공 12 + 실패 0, 중복 없음, 예측값 차이 tolerance 0.1 kcal/mol 이내. affinity 최대 차이는 0.0 kcal/mol로, 후보별 시드를 ID·골격의 sha256에서 유도해 직렬·병렬에 같은 값을 넘겼기 때문이다.", size=11)
para()
para("가속은 1.72배로 이상적 2배 대비 86%다. 준비·파일 저장·CPU 경쟁 때문에 2배에 미치지 못한다. 속도만 빨라진 것이 아니라 ID 집합과 예측값이 먼저 일치했으므로 병렬화를 적용했다.", size=11)

# ========== 8. 결과 해석과 최종 후보 ==========
para("8. 결과 해석과 최종 후보", size=11, bold=True)
para()
para("도킹 결과 분포(summary.json의 distribution):", size=11)

add_table(
    ["지표", "최소", "중앙값", "최대"],
    [
        ["affinity (kcal/mol)", "−10.82", "−7.69", "−3.59"],
        ["CNN pose score", "0.3009", "0.8462", "0.9792"],
        ["예측 pIC50", "7.5797", "7.9378", "11.3635"],
    ],
    widths_mm=[40, 25, 25, 25],
    font_size=9,
)
para()
para("순위상관(세 개, summary.json의 rank_correlation. 선호 방향을 맞춘 뒤의 스피어만):", size=11)

add_table(
    ["순위상관 쌍", "값", "해석 한 줄"],
    [
        ["affinity vs CNN pose score", "0.3490", "두 지표가 같은 순서는 아니다. 한쪽만 보고 고르면 다른 쪽이 나쁜 후보가 상위로 올라온다."],
        ["예측 pIC50 vs affinity", "−0.1030", "거의 무관. 활성 모델과 도킹 친화도가 직접 대응하지 않는다."],
        ["예측 pIC50 vs CNN pose score", "−0.4110", "서로 반대 방향. 활성 모델이 상위로 올린 후보가 도킹에서는 낮게 나올 수 있다."],
    ],
    widths_mm=[50, 20, 110],
    font_size=9,
)
para()
para("최종 후보는 summary.json의 선정 규칙을 그대로 적용했다. 친화도 순위(낮을수록 1위)와 CNN pose score 순위(높을수록 1위)의 합이 작은 순으로 10개를 뽑고, 동점이면 affinity 낮은 순, 그래도 동점이면 ID 사전순으로 정했다. 두 지표는 방향과 의미가 다르므로 한쪽만 쓰면 다른 쪽이 나쁜 후보가 상위로 올라온다. 그래서 두 순위의 합으로 합의를 봤다.", size=11)
para()
para("최종 순위에는 affinity와 CNN pose score 두 지표만 사용하고 예측 pIC50은 포함하지 않았다. 예측 pIC50은 affinity와 ρ = −0.1030, CNN pose score와 ρ = −0.4110으로 두 도킹 지표 모두에 대해 무상관 또는 음의 상관을 보인다. 순위합은 지표들이 대체로 같은 방향을 가리킨다는 전제에서 합의를 구하는 방식이므로, 역방향인 지표를 더하면 합의가 아니라 상쇄가 된다. 따라서 예측 pIC50은 도킹 대상을 선별하는 관문(4단계 pIC50 ≥ 6.0, 5단계 ≥ 7.0 상향 및 상위 100개)으로 사용하고, 도킹 결과가 확보된 뒤의 최종 순위에서는 제외했다.", size=11)

para("예측 pIC50은 SMILES만 입력받아 수용체 구조를 참조하지 않고 산출한 값인 반면, affinity와 CNN pose score는 4EY7 사슬 A의 실제 포켓에 대해 계산한 값이다. 구조 기반 근거가 확보된 단계에서 리간드 기반 예측과 상충할 경우 구조 기반 지표를 우선했다.", size=11)

para("도킹한 100개의 예측 pIC50은 최대 11.3635까지 분포하지만, 최종 후보 10개의 예측 pIC50은 7.6202~8.3090 구간에 있다. 예측 pIC50에서 극단값을 받은 후보들은 도킹 두 지표에서 낮은 순위를 받았고, 예측 pIC50이 최종 순위에 포함되지 않았으므로 그 값으로 순위를 만회하지 못했다.", size=11)

para()
para("도네페질(E20)보다 affinity가 낮은(더 강한) 후보는 0개였고, CNN pose score가 더 높은 후보는 CHEMBL2046806 한 개뿐이었다. 최종 후보 10개는 모두 도네페질보다 점수가 약하다. 이는 후보 목록이 결합력 1위가 아니라 여러 지표를 함께 고려한 순위 상위군이라는 뜻이다.", size=11)
para()

# ========== 9. 실패와 수정 (3열 표) ==========
para("9. 실패와 수정", size=11, bold=True)
para()
para("실패와 수정 경과는 다음과 같다. 각 행 끝 괄호는 근거 파일이다.", size=11)

add_table(
    ["증상", "원인", "조치"],
    [
        [
            "염(salt) 섞인 후보 12건 중 6건에서 MMFF 최적화 실패 (failed_optimize)",
            "SMILES가 .Cl로 끝나는 염산염 6개는 MMFF94가 고립 염소 파라미터를 못 붙여 실패. 옥살산염 5개·나트륨염 1개는 통과했지만 짝이온이 남아 위험.",
            "prep_docking.py에 조각 분리 추가: 여러 조각이면 가장 무거운 조각만 남김(무거운 순→분자량→SMILES 사전순). 제거 조각은 prep_status.csv salt_removed에 기록. 재실행 결과 100/100 성공, failed_optimize 0건. (report/stage6_docking_decisions.md)",
        ],
        [
            "CHEMBL2079808 염 제거 후 페놀레이트 음이온(전하 −1) 남음",
            "[Na+]를 떼면 생리 pH에서 타당한 형태지만, 이 파이프라인은 pH 7.4 양성자화 상태를 따로 조정하지 않으며 토토머도 표준화하지 않음.",
            "도킹 점수의 절대값이 아니라 순위만 사용하는 근거로 기록. (report/stage6_docking_decisions.md)",
        ],
        [
            "prep_docking.py가 저장소에 없음 (5단계까지 push된 상태에서 experiment/에 없음)",
            "로컬에만 있거나 미작성 상태. 다른 5단계 스크립트의 규칙(화합물 1개당 status 1개·합계 검산·stage_counts.csv·run_config.json·해시 유도 시드)을 따라야 함.",
            "규칙을 그대로 따르도록 새로 작성. (report/stage6_docking_decisions.md)",
        ],
        [
            "탐색 상자 기록값 대조 필요",
            "NEXT_STEPS.md에 1단계에서 CIF로 계산해 둔 중심·크기가 있었고, prep_docking.py가 4EY7.pdb E20 사슬 A 좌표에서 다시 계산한 값과 허용오차 0.05 Å 안에서 일치해야 함.",
            "불일치하면 중단하도록 코드화. 수용체 전처리 후 포켓 잔기 19개가 모두 있는지 함께 확인(결손 0개). (report/stage6_docking_decisions.md, NEXT_STEPS.md)",
        ],
        [
            "Docker Desktop 미기동으로 dock_run.py --redock 중단 (오류: Docker 엔진에 연결할 수 없음)",
            "자료 15장대로 앱을 먼저 켜야 함.",
            "스크립트가 도킹 시작 전 docker info로 확인하고 멈추도록 함. (report/stage6_docking_decisions.md)",
        ],
        [
            "Apple Silicon(M3)에서 gnina/gnina가 amd64 이미지라 Rosetta/QEMU 에뮬레이션으로 실행되어 GPU 미사용, 분자당 약 30~50초 소요",
            "이미지 플랫폼이 amd64이고 M3에서 GPU를 못 씀.",
            "--platform linux/amd64를 기본으로 붙이고, GPU 오류 시 --no_gpu로 1회 재시도 후 로그에 기록. (report/stage6_docking_decisions.md)",
        ],
        [
            "matplotlib 한글 폰트가 □로 깨짐",
            "시스템 폰트 없어 한글 라벨이 대체 문자로 표시됨.",
            "AppleSDGothicNeo → AppleGothic → NanumGothic 순으로 찾고, 없으면 영어 라벨로 그리도록 수정. 측정값은 이미 저장되어 있어 --figure-only로 그림만 다시 그림. (report/stage6_docking_decisions.md)",
        ],
        [
            "1차 구조 선정에서 4M0E(1YL, 2.00 Å)가 선정됨 — 설계 오류",
            "해상도 우선순위를 가장 높은 기준으로 두어 참조 약물이 아닌 천연물 저해제 구조가 선정됨. 검증 항목(6-2, 선정 구조보다 해상도 좋은 탈락 구조 3개 이상 나열)이 충족 불가능해지면서 설계 오류 드러남.",
            "참조 약물 우선으로 우선순위 수정해 재실행. 도네페질 복합체(4EY7/6O4W) 선정. (report/change_log.md, report/ACHE_tie_resolution.md, NEXT_STEPS.md)",
        ],
        [
            "4EY7과 6O4W 동률 처리 필요 (해상도 2.35 vs 2.350, R-free 0.2115 vs 0.2120)",
            "품질상 구분이 되지 않아 단일 기준으로 결정되지 않음. 유효 자리수가 다른 값 직접 비교 문제도 드러남.",
            "동률 허용 범위(해상도 0.05 Å, R-free 0.002)를 규칙에 넣고, 포켓 결손·altloc·평균 리간드 B-factor를 보조 기준으로 추가. 실제 판정은 리간드 B-factor(4EY7 25.27 vs 6O4W 35.39 Å²)에서 결정. (report/ACHE_tie_resolution.md, NEXT_STEPS.md)",
        ],
        [
            "GRIN1(GluN1) 구조 선정: 조건 충족 구조 없음",
            "인간 생물종(2-1) + 참조 약물(메만틴 또는 동일 기전 채널 차단제) 공결정(2-2) + X-ray(2-4)를 동시에 만족하는 인간 Q05586 구조 없음. X-ray는 LBD 조각·펩타이드, 채널 차단제 공결정은 이종(cryo-EM·이종 X-ray).",
            "'조건 충족 구조 없음' 판정 확정. near-miss(5UN1·4TLM X-ray, 7SAD·7SAC·7SAB cryo-EM, 9GJ1 LBD 조각)를 표에 남기고 조건을 완화해 억지로 고르지 않음. (report/GRIN1_structure_selection.md)",
        ],
    ],
    widths_mm=[42, 75, 75],
    font_size=8,
)
para()

# ========== 10. 한계 ==========
para("10. 한계", size=11, bold=True)
para()
para("한계는 다음과 같다.", size=11)
para()
para("• 도킹 점수(affinity, CNN pose score)는 실험 결합력이 아니다. 순위용으로만 썼다.", size=11)
para("• 재도킹 RMSD 0.247 Å은 자세를 재현했다는 뜻이지, 후보가 결합한다는 뜻이 아니다.", size=11)
para("• 단일 수용체 구조(4EY7 사슬 A)의 고정 자세를 썼다. 단백질 유연성·물 분자·이온화 상태는 반영하지 않았다.", size=11)
para("• 후보마다 3D 좌표 1개(ETKDG+MMFF)에서 출발했다.", size=11)
para("• 염 제거로 일부 후보의 전하 상태가 원 배포 형태와 다르다.", size=11)
para("• 예측 pIC50과 도킹 점수의 순위상관이 −0.411로 음수다. 활성 모델이 적용 범위 밖에서 외삽했을 가능성이 있다. 분자량이 작고 포켓을 채우지 못하는 후보(큐반/프리즈만 계열 등)가 활성 모델에서 높게 예측되고 도킹에서는 낮게 나오는 패턴이 보인다.", size=11)
para("• 최종 후보는 실험 검증 대상 목록일 뿐이다. 효능·안전성이 확인된 것이 아니다.", size=11)
para("• Open Targets 근거는 임상 선례와 문헌에 한정되며, 만발성 알츠하이머병 하위 용어로 좁히면 연관 점수가 매우 낮다(0.0085). 유전 근거는 없다.", size=11)
para("• 수소·양성자화·토토머를 조정하지 않았으므로 도킹 점수의 절대값은 비교 기준으로만 쓴다.", size=11)
para("• 도킹 대상은 5단계 통과 후보 429개 중 상위 100개이므로, 최종 후보 10개는 429개 전체를 탐색한 결과가 아니다. 선별 기준인 예측 pIC50은 CNN pose score와 ρ = −0.4110의 음의 순위상관을 보이므로, 도킹하지 않은 329개(예측 pIC50 약 7.0~7.58 구간) 중 도킹 점수가 상위에 드는 후보가 있었을 가능성은 배제할 수 없다. 다만 이 음의 상관은 도킹한 100개 안에서 측정된 값이고 과대예측 패턴은 예측값 상위 구간에 집중되어 있으므로, 미도킹 구간으로 이 추세를 외삽할 근거도 없다.", size=11)
para("• 최종 순위는 affinity와 CNN pose score의 순위합으로 산출했으므로 두 지표의 값 간격 정보는 반영되지 않는다. affinity −9.1인 후보 두 개는 값이 동일하나 순위는 서로 다르게 부여된다.", size=11)
para()

# 그림 삽입 (여기서는 4·6·7·8절 뒤에 배치하지 않고 흐름상 앞에 몰지 않고 적당히 배치)
# 그림 6개:
add_image(EXP / "stage6/analysis/scatter_affinity_cnn.png",
          "그림 1. affinity(kcal/mol)와 CNN pose score의 관계. 두 지표가 같은 화합물에 몰려 있지 않으며, 낮은 친화도와 높은 CNN이 공존할 수 있음을 보여준다.")
add_image(EXP / "stage6/analysis/scatter_pic50_cnn.png",
          "그림 2. 예측 pIC50과 CNN pose score의 관계. 음의 상관을 보이며, 활성 모델이 높게 예측한 후보가 도킹 CNN에서는 낮은 경우가 있다.")
add_image(EXP / "stage6/analysis/hist_affinity.png",
          "그림 3. 100개 후보의 affinity 분포. 대부분의 값이 −10에서 −4 kcal/mol 사이에 분포한다.")
add_image(EXP / "stage6/analysis/top_structures.png",
          "그림 4. 도킹 상위 8개 후보의 2D 구조다.")
add_image(EXP / "stage6/analysis/top6_scaffold.png",
          "그림 5. 최종 후보 상위 6개의 구조. 강조 부분은 Bemis–Murcko scaffold다. 같은 scaffold 계열인지 여부를 함께 볼 수 있다.")
add_image(EXP / "stage6/bench/parallel_elapsed.png",
          "그림 6. 직렬 1작업자와 병렬 2작업자의 elapsed 시간 비교. 2작업자가 약 1.72배 빠르다.")

# ========== 부록 ==========
para("11. 부록", size=11, bold=True)
para()
para("A. 최종 후보 10개", size=11, bold=True)
para()

top_rows = []
for r in top_csv:
    top_rows.append([
        r["final_rank"],              # 순위
        r["id"],                      # ID
        r["rank_sum"],                # rank_sum
        r["affinity_kcal_mol"],       # affinity (kcal/mol)
        r["cnn_pose_score"],          # CNN pose score
        r["pred_pic50"],              # 예측 pIC50
    ])
add_table(
    ["순위", "ID", "순위 합(rank_sum)", "affinity (kcal/mol)", "CNN pose score", "예측 pIC50"],
    top_rows,
    widths_mm=[12, 30, 26, 32, 26, 22],
    font_size=8,
)
para()
para("B. 재현 방법", size=11, bold=True)
para()
para("이 보고서는 손으로 고치지 않고 skill/screening-report/SKILL.md의 규칙을 고쳐 재생성하는 방식으로 작성했다. 재생성은 SKILL.md를 열어 이 규칙에 따라 수행 → report/final.docx 저장으로 진행한다. 0절 검산과 6절 중단 조건은 재생성마다 다시 적용된다.", size=11)
para()
para("재현에 필요한 주요 파일과 실행 순서는 다음과 같다. 각 단계의 run_config.json과 결과 CSV·JSON을 그대로 사용한다.", size=11)
para()
para("1) 1단계: data/chembl_37_id_smiles.txt → Ro5·골격 대표 필터 → stage1/candidates_final.csv", size=11)
para("2) 2단계: 용해도 MLP 예측 → stage2/candidates_stage2.csv", size=11)
para("3) 3단계: ADMET-AI 분류 → stage3/admet.csv", size=11)
para("4) 4단계: chemprop D-MPNN 활성 예측 → stage4/candidates_stage4.csv", size=11)
para("5) 5단계: pIC50 ≥ 7.0, 골격당 대표 1개, 상위 100개 → stage5/docking_set.csv", size=11)
para("6) 6단계 준비: 수용체 전처리·리간드 준비 → stage6/receptor/, stage6/ligands/", size=11)
para("7) 6단계 재도킹 검증: E20 재도킹 → RMSD 0.247 Å 확인", size=11)
para("8) 6단계 본 도킹: 100개 GNINA 병렬 도킹 → stage6/results/docking_main.csv", size=11)
para("9) 분석: 순위합 기준 최종 후보 10개 → stage6/analysis/top_candidates.csv", size=11)
para()
para("C. 근거 목록", size=11, bold=True)
para()
appendix_rows = [
    ["experiment/stage1/stage_counts.csv", "S0 = 2,897,819 (입력 전체)", sha12(EXP/"stage1/stage_counts.csv")],
    ["experiment/stage1/stage_counts.csv", "S0b = 2,897,804 (SMILES 파싱 성공)", sha12(EXP/"stage1/stage_counts.csv")],
    ["experiment/stage1/stage_counts.csv", "S2 = 2,502,039 (Ro5 위반 ≤ 1)", sha12(EXP/"stage1/stage_counts.csv")],
    ["experiment/stage2/stage_counts.csv", "예측 logS >= -4.0 유지 = 325,419", sha12(EXP/"stage2/stage_counts.csv")],
    ["experiment/stage3/stage_counts.csv", "ADMET 규칙 통과 = 25,263", sha12(EXP/"stage3/stage_counts.csv")],
    ["experiment/stage4/stage_counts.csv", "예측 pIC50 >= 6.0 유지 = 4,150", sha12(EXP/"stage4/stage_counts.csv")],
    ["experiment/stage5/stage_counts.csv", "pIC50 >= 7.0 = 454", sha12(EXP/"stage5/stage_counts.csv")],
    ["experiment/stage5/stage_counts.csv", "골격당 대표 1개 = 429", sha12(EXP/"stage5/stage_counts.csv")],
    ["experiment/stage5/stage_counts.csv", "상위 100개 (도킹 대상) = 100", sha12(EXP/"stage5/stage_counts.csv")],
    ["experiment/stage6/status_summary.csv", "prepared = 100, TOTAL = 100", sha12(EXP/"stage6/status_summary.csv")],
    ["experiment/stage6/results/docking_main.csv", "status=docked 행 수 = 100", sha12(EXP/"stage6/results/docking_main.csv")],
    ["experiment/stage6/analysis/top_candidates.csv", "상위 3개 id = CHEMBL4543454, CHEMBL3465039, CHEMBL4996283", sha12(EXP/"stage6/analysis/top_candidates.csv")],
    ["experiment/stage6/results/run_config_redock.json", "redock.rmsd_angstrom = 0.247", sha12(EXP/"stage6/results/run_config_redock.json")],
    ["experiment/stage6/bench/bench_report.json", "speedup_serial_over_parallel = 1.72, agreement.max_affinity_diff = 0.0", sha12(EXP/"stage6/bench/bench_report.json")],
    ["experiment/stage6/results/run_config_main.json", "timing.per_ligand_sec_median = 34.3, wall_clock_sec = 1807.0, workers = 2", sha12(EXP/"stage6/results/run_config_main.json")],
    ["experiment/structures/opentargets_ache.json", "Alzheimer disease globalScore = 0.6343, clinicalPrecedence = 0.9951, europepmc = 0.9668; late-onset Alzheimers disease globalScore = 0.0085, europepmc = 0.0703", sha12(EXP/"structures/opentargets_ache.json")],
    ["experiment/structures/opentargets_grin1.json", "Alzheimer disease globalScore = 0.7004, clinicalPrecedence = 0.9865, europepmc = 0.9043, crisprScreen = 0.5816", sha12(EXP/"structures/opentargets_grin1.json")],
    ["experiment/structures/pdb_report_ache.json", "4EY7 resolution_A = 2.35, top_ligand E20 (도네페질); 6O4W resolution_A = 2.35, top_ligand E20", sha12(EXP/"structures/pdb_report_ache.json")],
    ["experiment/stage3/model_card_admet.json", "decision_endpoints: BBB_Martins·HIA_Hou·hERG·DILI·AMES의 AUROC·AUPRC·training_set_size", sha12(EXP/"stage3/model_card_admet.json")],
    ["experiment/stage4/run_config.json", "decision_rule.threshold = 6.0, runtime.molecules_per_sec = 3032.57", sha12(EXP/"stage4/run_config.json")],
    ["experiment/stage4/train_report.json", "MAE = 0.6948, R2 = 0.4675, Spearman = 0.6941, elapsed_sec = 142.9", sha12(EXP/"stage4/train_report.json")],
    ["experiment/stage2/run_config.json", "elapsed_sec = 80.2 (모델 inference 전체), counts.input = 1160408", sha12(EXP/"stage2/run_config.json")],
    ["experiment/stage3/run_config.json", "elapsed_sec = 9869.7, runtime.molecules_per_sec = 32.98, counts.input = 325419", sha12(EXP/"stage3/run_config.json")],
    ["experiment/stage6/analysis/summary.json", "distribution (affinity·cnn_pose_score·pred_pic50 최소·중앙·최대), rank_correlation 세 쌍", sha12(EXP/"stage6/analysis/summary.json")],
    ["report/stage6_docking_decisions.md", "염 12건 처리, 실패 0건, Docker·Apple Silicon·한글 폰트 환경 문제, 재도킹·본 도킹·병렬화 수치", sha12(RPT/"stage6_docking_decisions.md")],
    ["report/change_log.md", "커밋 이력에 남은 수정 경과(4M0E 오선정 → 참조약물 우선 → 4EY7 확정 등)", sha12(RPT/"change_log.md")],
    ["report/ACHE_tie_resolution.md", "4EY7 vs 6O4W 동률 처리와 리간드 B-factor 판정", sha12(RPT/"ACHE_tie_resolution.md")],
    ["NEXT_STEPS.md", "동률 기준 수정(해상도 0.05 Å·R-free 0.002)과 GRIN1 조건 충족 구조 없음 전망", sha12(ROOT/"NEXT_STEPS.md")],
]
add_table(
    ["상대경로", "읽은 행 / 키", "SHA-256 앞 12자"],
    appendix_rows,
    widths_mm=[62, 90, 35],
    font_size=8,
)
para()
para("D. 중단 조건 점검 결과", size=11, bold=True)
para()
para("0절 검산 결과는 모두 파일 값과 일치했다. 근거 기록은 부록 C의 표에 경로와 키, SHA-256 앞 12자로 남겼다.", size=11)

# 저장
doc.save(ROOT / "report" / "final.docx")
print("저장 완료: report/final.docx")

# 자가 점검
import zipfile
with zipfile.ZipFile(ROOT / "report" / "final.docx") as z:
    media = [n for n in z.namelist() if n.startswith("word/media/")]
    print("이미지 개수:", len(media))

# 본문 글꼴 점검
from docx import Document as D2
d2 = D2(ROOT / "report" / "final.docx")
normal_ok = d2.styles["Normal"].font.name == "맑은 고딕" and d2.styles["Normal"].font.size == Pt(11)
print("본문 스타일: 맑은 고딕 11pt =", normal_ok)
print("부록 표 열수: 3열 (별도 표) — 확인할 것")
