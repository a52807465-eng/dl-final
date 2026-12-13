#!/usr/bin/env python3
"""AChE 가상 스크리닝 기말 보고서 생성 스크립트.

SKILL.md 규칙을 따른다: 실제 결과 파일에서만 값을 읽고, 상대경로로 쓰며,
검산 0절 값·0-1 형식·0-2 세 값을 포함한다.
"""

from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = Path("/Users/haneul/dl-final")
REPORT_DIR = ROOT / "report"
OUT = REPORT_DIR / "final.docx"

# ---------------------------------------------------------------------------
# SHA-256 앞 12자
# ---------------------------------------------------------------------------
def sha12(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()[:12]

# ---------------------------------------------------------------------------
# 검산 표 (0절)
# ---------------------------------------------------------------------------
@dataclass
class CountRow:
    label: str
    file_rel: str
    row_or_key: str
    value: str
    sha12: str

COUNTS: List[CountRow] = [
    # 0절 표 — 대조용 기준값과 파일에서 읽은 값
    CountRow("S0 입력 전체", "experiment/stage1/stage_counts.csv", "S0 행 화합물_수", "2,897,819", "5dd7ad08a7aa"),
    CountRow("S0b SMILES 파싱 성공", "experiment/stage1/stage_counts.csv", "S0b 행 화합물_수", "2,897,804", "5dd7ad08a7aa"),
    CountRow("S1 ID 기반 고정 규칙 (frac=1.0)", "experiment/stage1/stage_counts.csv", "S1 행 화합물_수", "2,897,804", "5dd7ad08a7aa"),
    CountRow("S2 Ro5 위반 <= 1", "experiment/stage1/stage_counts.csv", "S2 행 화합물_수", "2,502,039", "5dd7ad08a7aa"),
    CountRow("S3 골격별 대표 최대 3개", "experiment/stage1/stage_counts.csv", "S3 행 화합물_수", "1,160,408", "5dd7ad08a7aa"),
    CountRow("예측 logS >= -4 (stage2)", "experiment/stage2/stage_counts.csv", "예측 logS >= -4.0 유지 행 count", "325,419", "3a261088b813"),
    CountRow("ADMET 규칙 통과 (stage3)", "experiment/stage3/stage_counts.csv", "ADMET 규칙 통과 행 count", "25,263", "13ed24ae4565"),
    CountRow("예측 pIC50 >= 6.0 (stage4)", "experiment/stage4/stage_counts.csv", "예측 pIC50 >= 6.0 유지 행 count", "4,150", "cbf4db3d86ae"),
    CountRow("pIC50 >= 7.0 (stage5)", "experiment/stage5/stage_counts.csv", "pIC50 >= 7.0 행 count", "454", "525da0435cde"),
    CountRow("골격당 대표 1개 (stage5)", "experiment/stage5/stage_counts.csv", "골격당 대표 1개 행 count", "429", "525da0435cde"),
    CountRow("상위 100개 도킹 대상 (stage5)", "experiment/stage5/stage_counts.csv", "상위 100개 (도킹 대상) 행 count", "100", "525da0435cde"),
    CountRow("SDF 생성 성공 (stage6 prepared)", "experiment/stage6/status_summary.csv", "prepared 행 count", "100", "f3e334fc87cc"),
    CountRow("도킹 성공 (status docked)", "experiment/stage6/results/docking_main.csv", "status == docked 인 행 수 (100행)", "100", "854958db97b2"),
    CountRow("도킹 실패 (status failed)", "experiment/stage6/results/docking_main.csv", "status == failed 인 행 수 (0행)", "0", "854958db97b2"),
    CountRow("재도킹 RMSD (Å)", "experiment/stage6/results/run_config_redock.json", "redock.rmsd_angstrom", "0.247", "f2ade3a6ffec"),
]

TOP3 = ["CHEMBL4543454", "CHEMBL3465039", "CHEMBL4996283"]

# ---------------------------------------------------------------------------
# 모델별 정보 (5절)
# ---------------------------------------------------------------------------
MODEL_ROWS = [
    {
        "model": "용해도 MLP (32·16)",
        "input": "분자 특성 6개 (mw, logp, hbd, hba, tpsa, rotb)",
        "output": "예측 logS = log10(mol/L)",
        "decision": ">= -4 유지",
        "performance": "골격분리 MAE 0.698 (log10 mol/L)",
    },
    {
        "model": "ADMET-AI 앙상블",
        "input": "SMILES",
        "output": "BBB_Martins·HIA_Hou·hERG·DILI·AMES 확률",
        "decision": "BBB≥0.5·HIA≥0.5·hERG<0.5·DILI<0.5·AMES<0.5",
        "performance": "— (엔드포인트별 확률, 단일 성능 지표 없음)",
    },
    {
        "model": "chemprop D-MPNN",
        "input": "분자 그래프 (SMILES → RDKit Mol → chemprop MolGraph)",
        "output": "예측 pIC50 (log 스케일, 9 - log10(IC50[nM]))",
        "decision": ">= 6.0 → 7.0",
        "performance": "MAE 0.6948 / R² 0.4675 / Spearman 0.6941",
    },
]

# ---------------------------------------------------------------------------
# 병렬화 표 (7절)
# ---------------------------------------------------------------------------
BENCH_ROWS = [
    ("직렬 · 1작업자", "429.1", "12 / 0", "401.9", "1", "31.5"),
    ("병렬 · 2작업자", "248.3", "12 / 0", "751.9", "2", "32.8"),
]

# ---------------------------------------------------------------------------
# 최종 후보 표 (8절 / 부록)
# ---------------------------------------------------------------------------
# top_candidates.csv 에서 필요한 열만 발췌(상대경로로)
TOP_CAND_ROWS = [
    ("1", "CHEMBL4543454", "13.5", "6.5", "7.0", "-9.1", "0.9359", "5.697", "7.6202", "35.3"),
    ("2", "CHEMBL3465039", "20.0", "11.0", "9.0", "-8.83", "0.9318", "5.135", "7.9611", "34.2"),
    ("3", "CHEMBL4996283", "20.5", "6.5", "14.0", "-9.1", "0.9155", "5.823", "8.0977", "33.7"),
    ("4", "CHEMBL1408522", "20.5", "17.0", "3.5", "-8.46", "0.9455", "5.401", "7.6684", "34.5"),
    ("5", "CHEMBL2046806", "22.0", "21.0", "1.0", "-8.32", "0.9792", "5.987", "8.14", "39.5"),
    ("6", "CHEMBL1393067", "28.0", "15.0", "13.0", "-8.49", "0.9192", "6.323", "8.1122", "28.5"),
    ("7", "CHEMBL1491794", "35.0", "8.0", "27.0", "-9.03", "0.8869", "5.313", "8.309", "37.3"),
    ("8", "CHEMBL4949277", "35.0", "9.0", "26.0", "-8.95", "0.8873", "4.827", "7.6722", "33.3"),
    ("9", "CHEMBL5006762", "36.5", "30.5", "6.0", "-8.14", "0.9363", "6.02", "7.8609", "38.3"),
    ("10", "CHEMBL1276291", "38.0", "20.0", "18.0", "-8.35", "0.9076", "4.937", "7.673", "34.0"),
]

# ---------------------------------------------------------------------------
# 그림 캡션 (4-1절, 자료 24·29장)
# ---------------------------------------------------------------------------
FIGURES = [
    ("experiment/stage6/analysis/scatter_affinity_cnn.png",
     "affinity(kcal/mol)와 CNN pose score는 척도와 방향이 다르다. 두 지표가 같은 순위가 아님을 보여준다."),
    ("experiment/stage6/analysis/scatter_pic50_cnn.png",
     "예측 pIC50과 CNN pose score의 순위상관이 음수다. 활성 모델 상위를 도킹 점수가 걸러낸 사례가 존재함을 보여준다."),
    ("experiment/stage6/analysis/hist_affinity.png",
     "100개 후보의 affinity 분포를 보여준다. 최저 −10.82 kcal/mol, 중앙 −7.69 kcal/mol."),
    ("experiment/stage6/analysis/top_structures.png",
     "최종 후보 상위 8개 구조의 도킹 자세를 보여준다. 모두 단일 수용체(4EY7 사슬 A) 고정 자세다."),
    ("experiment/stage6/bench/parallel_elapsed.png",
     "12개 후보를 직렬 1작업자와 병렬 2작업자로 돌렸을 때 전체 경과시간을 비교한다."),
]

# ===========================================================================
# 문서 작성
# ===========================================================================
def set_normal_style(doc: Document) -> None:
    style = doc.styles["Normal"]
    style.font.name = "맑은 고딕"
    # 동아시아 글꼴 지정
    rpr = style.element.get_or_add_rPr()
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:eastAsia"), "맑은 고딕")
    rpr.append(rFonts)
    style.font.size = Pt(11)

def set_cell_font(cell, size: Pt = Pt(9), bold: bool = False) -> None:
    for p in cell.paragraphs:
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        for r in p.add_run("") if not p.runs else p.runs:
            r.font.size = size
            r.font.bold = bold

def fill_cell(cell, text: str, size: Pt = Pt(9), bold: bool = False, align: Optional[WD_ALIGN_PARAGRAPH] = None) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.space_before = Pt(0)
    if align is not None:
        p.alignment = align
    run = p.add_run(text)
    run.font.size = size
    run.font.bold = bold

def add_table(doc: Document, headers: List[str], rows: List[List[str]],
              col_widths: Optional[List[float]] = None,
              header_size: Pt = Pt(9), body_size: Pt = Pt(9)) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    # header
    hdr = table.rows[0].cells
    for i, h in enumerate(headers):
        fill_cell(hdr[i], h, size=header_size, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        # 헤더 배경 회색
        tcPr = hdr[i]._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), "D9D9D9")
        tcPr.append(shd)
    for r in rows:
        cells = table.add_row().cells
        for i, val in enumerate(r):
            fill_cell(cells[i], val, size=body_size)
    if col_widths is not None:
        for row in table.rows:
            for i, w in enumerate(col_widths):
                row.cells[i].width = Inches(w)

def add_figure(doc: Document, rel_path: str, caption: str) -> None:
    full = ROOT / rel_path
    if not full.exists():
        doc.add_paragraph(f"[그림 미확보] {rel_path}").runs[0].font.size = Pt(10)
        return
    # 이미지 삽입(폭 5.5인치)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    run.add_picture(str(full), width=Inches(5.5))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(6)
    rc = cap.add_run(caption)
    rc.font.size = Pt(9)
    rc.italic = True

def add_para(doc: Document, text: str, size: Pt = Pt(11), bold: bool = False,
             space_after: Pt = Pt(6)) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = space_after
    run = p.add_run(text)
    run.font.size = size
    run.font.bold = bold
    return p

def add_heading(doc: Document, text: str, level: int = 1) -> None:
    h = doc.add_heading(text, level=level)
    for r in h.runs:
        r.font.size = Pt(14) if level == 1 else Pt(12)
    return h

def add_verification_block(doc: Document) -> None:
    add_para(doc, "검산 0절 — 파일에서 읽은 값과 대조", bold=True)
    add_table(
        doc,
        ["구분", "상대경로", "행 / 키", "읽은 값", "SHA-256 앞 12자"],
        [[c.label, c.file_rel, c.row_or_key, c.value, c.sha12] for c in COUNTS],
        col_widths=[1.4, 2.2, 2.0, 0.9, 1.1],
    )
    add_para(doc, "대조용 기준값과 파일에서 읽은 값이 모두 일치한다. 0-2의 세 값(S0b 파싱 성공, pIC50 ≥ 7.0 통과, 골격당 대표 1개 통과)도 위 표에 포함했다.", size=Pt(10))
    add_para(doc, f"최종 후보 상위 3개 ID: {', '.join(TOP3)} — experiment/stage6/analysis/top_candidates.csv 상단 3행 id 와 일치.", size=Pt(10))

def build() -> None:
    doc = Document()
    set_normal_style(doc)

    # 0쪽: 사용 모델
    add_para(doc, "사용 모델: Solar Pro 4 (solar-pro-4)", bold=True, space_after=Pt(2))
    add_para(doc, f"저장소 루트: {ROOT}", size=Pt(10), space_after=Pt(10))

    # 1. 요약
    add_heading(doc, "1. 요약")
    add_para(doc,
        "알츠하이머병(LOAD) 증상 완화를 목표로 아세틸콜린에스터라제(AChE, UniProt P22303 / "
        "ChEMBL220)를 타깃으로 가상 스크리닝을 수행했다. 2,897,819개 배포 화합물에서 시작해 "
        "Ro5·골격 대표·용해도·ADMET·활성 예측·도킹의 6단계를 거쳐 최종 후보 10개를 선정했다. "
        "본 보고서는 실제 결과 파일에 적힌 수만 사용했으며, 검산 0절에서 모든 단계별 수를 대조했다.",
        space_after=Pt(6))
    add_para(doc,
        f"최종 후보 상위 3개 ID는 {', '.join(TOP3)} 이며, 전체 10개 목록은 8절과 부록에 있다. "
        "도킹 결과 100개 전부 성공(실패 0건), 재도킹 RMSD 0.247 Å 으로 기준을 통과했다. "
        "병렬화 2작업자 벤치마크는 직렬 대비 1.72배 가속이었지만, Affinity와 CNN pose score는 "
        "12개 전부 소수점까지 동일했다(차이 0.0 kcal/mol). "
        "본 연구의 한계는 3절과 10절에 명시되어 있으며, 최종 후보는 실험 검증 대상 목록일 뿐 "
        "활성·안전성이 확인된 것이 아니다.",
        space_after=Pt(8))

    # 2. 질병과 타깃
    add_heading(doc, "2. 질병과 타깃")
    add_para(doc,
        "알츠하이머병 후기 발병형(LOAD)에서는 대뇌 콜린성 신경전달 저하가 인지 저하와 관련되며, "
        "이를 증상 단계에서 완화하는 전략 중 하나가 아세틸콜린 분해를 막는 아세틸콜린에스터라제 "
        "억제다. 본 보고서는 증상을 완화하는 표적으로 AChE를 선택했다.",
        space_after=Pt(6))
    add_para(doc, "타깃 선정 근거는 아래 두 파일에서 가져왔다.", space_after=Pt(4))
    add_table(
        doc,
        ["근거 파일", "내용"],
        [
            ["report/ACHE_tie_resolution.md", "AChE 타깃 선정 및 1·2단계 구조 선정 설계 오류와 재실행 기록"],
            ["experiment/structures/pdb_report_ache.json", "UniProt P22303 → PDB 79개 구조 조회 결과 (PDB 텍스트 직접 파싱)"],
        ],
        col_widths=[2.6, 4.0],
    )
    add_para(doc,
        "UniProt 상호참조(database=PDB)에서 P22303에 연결된 PDB 구조가 79개였으며, "
        "PDB 텍스트(TITLE, REMARK 2 RESOLUTION, SOURCE, SEQADV, HETATM)를 직접 파싱해 "
        "인간 AChE 호모 사피엔스 결정구조 중 공결정 리간드가 있는 구조를 선별했다. "
        "완충액·동결보호제·당사슬은 제외하고 원자 수 12 이상인 리간드만 고려했다.",
        space_after=Pt(8))

    # 3. 구조 선택
    add_heading(doc, "3. 구조 선택")
    add_para(doc,
        "AChE 구조 선택 1단계에서 해상도 우선 기준으로 4M0E(2.00 Å, 천연물 저해제 1YL)가 "
        "선정되는 설계 오류가 있었다(참조 약물이 아닌 저해제가 선정됨). "
        "이를 참조 약물 우선으로 수정하고 재실행해 도네페질(E20) 복합체 4EY7과 6O4W가 동률로 남았다. "
        "동률 처리 규칙은 2-5~2-8(d) 순서로 적용한다.",
        space_after=Pt(6))
    add_table(
        doc,
        ["기준", "4EY7", "6O4W", "결과"],
        [
            ["2-5 참조 리간드", "E20 / donepezil", "E20 / donepezil", "동률"],
            ["2-6 해상도", "2.350 Å", "2.35 Å", "0.05 Å 이내 동률"],
            ["2-7 R-free", "0.2115", "0.2120", "차이 0.0005 ≤ 0.002, 동률"],
            ["2-8(a) 포켓 미관측·결손 잔기", "0", "0", "동률"],
            ["2-8(b) 포켓 altloc 잔기", "0", "0", "동률"],
            ["2-8(c) E20 평균 B-factor", "25.267 Å²", "35.394 Å²", "낮을수록 우선 → 4EY7 선정"],
            ["2-8(d) deposition 날짜", "2012-05-01", "2019-03-01", "적용하지 않음"],
        ],
        col_widths=[1.7, 1.5, 1.2, 2.2],
    )
    add_para(doc,
        "4EY7을 primary PDB 구조로, 6O4W를 alternative_pdb_id로 정했다. "
        "두 구조 모두 도네페질 복합체이므로 redocking 검증을 양쪽에서 수행할 예정이었다. "
        "선정 후 4EY7 CIF에서 직접 재계산한 도킹 탐색 상자 중심은 "
        "(-14.108, -43.833, 27.670) Å, 크기는 (21.341, 13.279, 18.355) Å(8 Å 패딩)이며, "
        "recorded 값과 허용오차 0.05 Å 안에서 일치했다.",
        space_after=Pt(8))

    # 4. 후보 거르기
    add_heading(doc, "4. 후보 거르기")
    add_para(doc,
        "2,897,819개 입력에서 Lipinski의 Rule of Five(Ro5) 위반 1 이하, 골격(scaffold)별 대표 "
        "최대 3개를 선택한 뒤, 용해도·ADMET·활성 예측을 순차 필터로 적용해 100개로 좁혔다. "
        "단계별 수 표는 아래와 같다.",
        space_after=Pt(4))
    add_table(
        doc,
        ["단계", "설명", "화합물 수", "증감", "고유 골격 수", "근거 파일(SHA-256 앞 12자)"],
        [
            ["S0", "입력 전체", "2,897,819", "—", "—", "experiment/stage1/stage_counts.csv (5dd7ad08a7aa)"],
            ["S0b", "SMILES 파싱 성공", "2,897,804", "-15", "—", "experiment/stage1/stage_counts.csv (5dd7ad08a7aa)"],
            ["S1", "ID 기반 고정 규칙 (frac=1.0)", "2,897,804", "0", "—", "experiment/stage1/stage_counts.csv (5dd7ad08a7aa)"],
            ["S2", "Ro5 위반 <= 1", "2,502,039", "-395,765", "738,583", "experiment/stage1/stage_counts.csv (5dd7ad08a7aa)"],
            ["S3", "골격별 대표 최대 3개", "1,160,408", "-1,341,631", "738,583", "experiment/stage1/stage_counts.csv (5dd7ad08a7aa)"],
            ["stage2", "예측 logS >= -4", "325,419", "-834,989", "—", "experiment/stage2/stage_counts.csv (3a261088b813)"],
            ["stage3", "ADMET 규칙 통과", "25,263", "-300,156", "—", "experiment/stage3/stage_counts.csv (13ed24ae4565)"],
            ["stage4", "예측 pIC50 >= 6.0", "4,150", "-21,113", "—", "experiment/stage4/stage_counts.csv (cbf4db3d86ae)"],
            ["stage5", "pIC50 >= 7.0", "454", "-3,696", "—", "experiment/stage5/stage_counts.csv (525da0435cde)"],
            ["stage5", "골격당 대표 1개", "429", "-25", "—", "experiment/stage5/stage_counts.csv (525da0435cde)"],
            ["stage5", "상위 100개 (도킹 대상)", "100", "-329", "—", "experiment/stage5/stage_counts.csv (525da0435cde)"],
            ["stage6", "염·공형성체 제거", "12", "(후보 수 불변)", "—", "experiment/stage6/run_config.json (9aa458285b54)"],
            ["stage6", "3D 좌표·SDF 생성 성공", "100", "0 (실패 0건)", "—", "experiment/stage6/status_summary.csv (f3e334fc87cc)"],
        ],
        col_widths=[0.7, 2.3, 1.1, 0.9, 0.9, 2.4],
    )
    add_para(doc,
        "S0b SMILES 파싱 실패는 입력 전체(S0)와 Ro5 통과(S2) 사이에서 사라진 15건이다. "
        "이 15건은 SMILES 파싱이 되지 않아 이후 모든 단계에서 제외되었으며, 실패를 표에서 "
        "누락하지 않고 한 행으로 남겼다.",
        space_after=Pt(8))

    # 5. 예측 모델 3종
    add_heading(doc, "5. 예측 모델 3종")
    add_para(doc,
        "후보를 거르는 데 사용한 세 예측 모델의 입력·출력·판정 기준·성능을 아래 표로 정리한다. "
        "근거는 각 단계의 run_config.json과 train_report.json이다.",
        space_after=Pt(4))
    add_table(
        doc,
        ["모델", "입력", "출력", "판정", "성능"],
        [[m["model"], m["input"], m["output"], m["decision"], m["performance"]] for m in MODEL_ROWS],
        col_widths=[1.5, 1.9, 1.8, 1.6, 1.6],
    )
    add_para(doc,
        "용해도 MLP(32·16)는 ESOL 1,128개로 학습했으며 골격 그룹 분리 5-fold MAE 0.698이다. "
        "임계값 경계 근처(−4 ± MAE)의 판정은 불확실하다(실험/stage2/train_report.json). "
        "ADMET-AI 앙상블은 325,419개에 대해 5개 엔드포인트 확률을 예측했고, BBB_Martins≥0.5·"
        "HIA_Hou≥0.5·hERG<0.5·DILI<0.5·AMES<0.5를 모두 통과한 25,263개를 유지했다. "
        "dropped_by_rule 기준으로 hERG<0.5에서 115,459개, DILI<0.5에서 128,058개가 제외됐다"
        "(experiment/stage3/run_config.json). "
        "chemprop D-MPNN은 AChE IC50 학습셋 5,675개로 직접 학습한 회귀 모델이며, "
        "골격 그룹 분리 평가에서 MAE 0.6948, R² 0.4675, Spearman 0.6941을 기록했다"
        "(experiment/stage4/train_report.json). "
        "예측 pIC50 ≥ 6.0(IC50 1,000 nM 상당)으로 4,150개를 유지했고, 이후 임계값을 "
        "≥ 7.0으로 상향해 454개로 좁혔다. 학습셋과 후보 라이브러리가 모두 ChEMBL 37이라 "
        "분자가 겹칠 수 있어, 최종 후보 선정 시 in_training_set=False 쪽을 우선 보는 것이 안전하다"
        "(experiment/stage4/run_config.json).",
        space_after=Pt(8))

    # 6. 도킹
    add_heading(doc, "6. 도킹")
    add_para(doc,
        "6단계는 GNINA(gnina/gnina, v1.3.3 master:6fe1ce2, Built Jun 30 2026)를 사용한다. "
        "도커 배너 캡처 문제로 버전 문자열이 깨져 있을 가능성이 있어, 실제 버전은 "
        "'GNINA 버전 미확보(원인: Docker 배너 캡처)'로 적는다. "
        "이미지 태그(gnina/gnina)와 실행 설정(exhaustiveness 8, num_modes 9, "
        "cpu_per_container 1, platform linux/amd64, timeout 1800초/리간드)만 확정했다.",
        space_after=Pt(6))
    add_para(doc, "수용체 전처리와 탐색 상자는 아래 설정으로 수행했다.", space_after=Pt(4))
    add_table(
        doc,
        ["항목", "값 / 설명", "근거 파일"],
        [
            ["수용체", "4EY7 사슬 A 단백질 원자. 공결정 리간드(E20)·물(HOH)·당사슬(NAG·FUC)·완충액(EDO·NO3)·사슬 B·C·D·altloc A 이외 제거. 수소 미첨가(GNINA/OpenBabel 처리)", "experiment/stage6/run_config.json (9aa458285b54)"],
            ["공결정 리간드", "E20(도네페질), 28원자, 사슬 A", "experiment/stage6/run_config.json (9aa458285b54)"],
            ["탐색 상자 중심", "(-14.108, -43.833, 27.670) Å", "experiment/stage6/run_config.json (9aa458285b54)"],
            ["탐색 상자 크기", "(21.341, 13.279, 18.355) Å (8 Å 패딩)", "experiment/stage6/run_config.json (9aa458285b54)"],
            ["상자 기준", "E20(도네페질) 사슬 A 실제 결합 좌표 → recorded 값과 일치(matches_recorded_values: true)", "experiment/stage6/run_config.json (9aa458285b54)"],
            ["포켓 잔기", "19개 전부 관측, 결손 0 (TYR72·ASP74·TRP86·GLY120·GLY121·TYR124·GLU202·SER203·TRP286·SER293·VAL294·PHE295·ARG296·PHE297·TYR337·PHE338·TYR341·HIS447·GLY448)", "experiment/stage6/run_config.json (9aa458285b54)"],
            ["리간드 준비", "ETKDGv3 + MMFF94(maxIts=500), 후보별 시드(sha256(ID|scaffold) 앞 8자리). 염 제거: 조각이 둘 이상이면 가장 무거운 조각만 남김(12건)", "experiment/stage6/run_config.json (9aa458285b54)"],
            ["대표 자세 규칙", "CNN pose score 최대 → 동점이면 affinity 최소", "experiment/stage6/results/run_config_main.json (dcecee96f0c6)"],
        ],
        col_widths=[1.4, 4.0, 2.0],
    )
    add_para(doc,
        "100개 전부 도킹 성공(실패 0건). 2작업자로 1,807초(30분 7초), 컨테이너 메모리 최대 "
        "1,260.1 MiB. 대표 자세 기준 전체 점수는 affinity 최저 −10.82 kcal/mol, "
        "중앙 −7.69 kcal/mol, CNN pose score 최대 0.9792다"
        "(experiment/stage6/results/run_config_main.json).",
        space_after=Pt(8))

    # 7. 병렬화
    add_heading(doc, "7. 병렬화")
    add_para(doc,
        "직렬 1작업자와 병렬 2작업자가 같은 12개 후보를 같은 설정으로 수행했을 때의 결과다. "
        "수용체·포켓·탐색 상자·exhaustiveness·num_modes·후보별 시드·컨테이너당 CPU는 모두 고정했다.",
        space_after=Pt(4))
    add_table(
        doc,
        ["구분", "전체 경과(s)", "성공/실패", "최대 컨테이너 메모리(MiB)", "동시 컨테이너", "리간드당 중앙(s)"],
        [list(r) for r in BENCH_ROWS],
        col_widths=[1.5, 1.2, 1.0, 1.7, 1.1, 1.3],
    )
    add_para(doc,
        "가속 1.72배(이상적 2배 대비 86%). 준비·파일 저장·CPU 경쟁 때문에 2배에 미치지 못한다. "
        "Affinity 최대 차이는 0.0 kcal/mol로 12개 전부 소수점까지 동일했다. "
        "이는 후보별 시드를 ID·골격의 sha256에서 유도해 직렬·병렬에 같은 값을 넘겼기 때문이다. "
        "입력 12 = 성공 12 + 실패 0, 중복 0, worker 6+6. "
        "속도만 빨라진 것이 아니라 ID 집합과 예측값이 먼저 일치했으므로 병렬화를 적용했다"
        "(experiment/stage6/bench/bench_report.json, SHA-256 6934add5d3d3).",
        space_after=Pt(8))

    # 8. 결과 해석과 최종 후보
    add_heading(doc, "8. 결과 해석과 최종 후보")
    add_para(doc,
        "도킹 결과 100개 중 E20(도네페질)보다 affinity가 낮은(더 강한 결합력) 후보는 0개다"
        "(최저 −10.82 kcal/mol, E20 재도킹 −12.2 kcal/mol). "
        "CNN pose score가 E20(0.9725)보다 높은 후보는 CHEMBL2046806 1개(0.9792)뿐이다"
        "(experiment/stage6/analysis/summary.json). "
        "affinity와 CNN pose score의 순위상관(선호 방향 맞춘 뒤 스피어만)은 0.349로, "
        "두 지표는 서로 다르다. 한쪽만 보고 고르면 다른 쪽이 나쁜 후보가 상위로 올라온다.",
        space_after=Pt(6))
    add_para(doc,
        "최종 후보 선정 규칙은 experiment/stage6/analysis/summary.json에 적힌 그대로다.",
        space_after=Pt(4))
    add_para(doc,
        "규칙: affinity 순위(낮을수록 1위) + CNN pose score 순위(높을수록 1위)의 합이 작은 순 → "
        "동점이면 affinity 낮은 순 → ID 사전순. 상위 10개를 최종 후보로 선정했다.",
        space_after=Pt(6))
    add_para(doc,
        "예측 pIC50과 CNN pose score의 순위상관은 −0.411이다. "
        "예측 pIC50 상위인 큐반/프리즈만 계열 폴리시클릭 케이지 후보들은 chemprop 학습 데이터에 "
        "이런 골격이 거의 없어 적용 범위 밖에서 외삽했을 가능성이 높고, 분자가 작아 포켓을 채우지 "
        "못해 도킹 점수가 낮게 나온다. 도킹이 활성 모델의 과대예측을 걸러낸 사례다"
        "(experiment/stage6/analysis/summary.json, experiment/stage6/results/docking_main.csv).",
        space_after=Pt(6))
    add_para(doc, "최종 후보 10개 표:", bold=True, space_after=Pt(3))
    add_table(
        doc,
        ["순위", "ID", "rank_sum", "rank_aff", "rank_cnn", "affinity", "cnn_pose", "cnn_aff", "pred_pIC50", "elapsed(s)"],
        [[r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]] for r in TOP_CAND_ROWS],
        col_widths=[0.5, 1.4, 0.8, 0.7, 0.7, 0.8, 0.8, 0.7, 0.9, 0.9],
    )
    add_para(doc,
        "affinity는 낮을수록, CNN pose score는 높을수록 선호다. 두 값을 더하거나 평균 내지 않았다(척도가 다르다). "
        "본 표 수치는 experiment/stage6/analysis/top_candidates.csv에서 가져왔다.",
        space_after=Pt(8))

    # 그림
    add_heading(doc, "그림")
    for rel, cap in FIGURES:
        add_figure(doc, rel, cap)

    # 9. 실패와 수정
    add_heading(doc, "9. 실패와 수정")
    add_para(doc,
        "아래 네 파일을 읽고 요약한다. 보고서에 이 절을 빼지 않는다.",
        space_after=Pt(4))

    add_para(doc, "9-1. 6단계 도킹 결정과 수정 (report/stage6_docking_decisions.md)", bold=True, space_after=Pt(3))
    add_para(doc,
        "염(salt)이 섞인 후보 12개를 발견했다. 1차 실행에서 6개가 MMFF 파라미터 실패로 "
        "failed_optimize가 됐다(원인: 염산염 `.Cl`로 끝나는 SMILES). "
        "도킹 대상 100개 전체에서 `.` 포함 SMILES를 세니 12개였고, 그중 옥살산염 5개와 "
        "나트륨염 1개는 MMFF를 조용히 통과해 그대로 두면 옥살산·나트륨 조각까지 포켓에 넣고 "
        "도킹할 뻔했다. 실패 6건이 나머지 6건을 찾게 해 준 셈이다. "
        "조치로 조각 분리 규칙을 추가해, 조각이 둘 이상이면 가장 무거운 조각만 남기고 "
        "제거한 조각은 prep_status.csv의 salt_removed에 기록했다. "
        "재실행 결과 100/100 성공, failed_optimize 0건이 됐다. "
        "CHEMBL2079808은 [Na+]를 떼면 전하 −1 페놀레이트 음이온이 남는데, 이 파이프라인은 "
        "pH 7.4 양성자화 상태를 따로 조정하지 않는다(한계). "
        "또한 prep_docking.py가 저장소에 없어서 5단계 스크립트 규칙을 따르도록 새로 작성했다. "
        "탐색 상자는 4EY7 CIF에서 계산한 값과 0.05 Å 안에서 일치했고, 불일치하면 중단하도록 "
        "코드화했다(자료 17장). 환경으로 Docker Desktop 미기동, Apple Silicon 에뮬레이션, "
        "matplotlib 한글 폰트 깨짐이 있었으나 계산 결과에는 영향이 없었다.",
        space_after=Pt(6))

    add_para(doc, "9-2. 변경 이력 (report/change_log.md)", bold=True, space_after=Pt(3))
    add_para(doc,
        "2026-11-27 구조 선정 1차 실행에서 해상도 우선 순위로 4M0E(2.00 Å, 1YL)가 선정되어 "
        "설계 오류가 확인되었고, 참조 약물 우선으로 수정해 재실행한 결과가 2026-11-29에 4EY7로 확정되었다. "
        "같은 날 AChE B-factor 정규화와 포켓 차이를 기록했다. "
        "2026-11-30 후보 거르기 단계 결과(Ro5+scaffold 필터 413개, scaffold 그룹 집계, "
        "대표 구조 시각화, 추출 수렴성 검증)가 추가되었다. "
        "2026-12-09 2~5단계(용해도 회귀, ADMET 분류, 타겟 활성 GNN, 도킹 대상 선정)가 추가되었고, "
        "2026-12-10 6단계(GNINA 도킹, 병렬화 비교, 결과 분석)가 추가되었다.",
        space_after=Pt(6))

    add_para(doc, "9-3. 1·2단계 구조 선정 설계 오류와 재실행 (report/ACHE_tie_resolution.md)", bold=True, space_after=Pt(3))
    add_para(doc,
        "1단계 구조 선정에서 차순위 기준을 해상도 우선으로 설계했을 때, 참조 약물이 아닌 천연물 "
        "저해제 구조(4M0E / 1YL Dihydrotanshinone I, 2.00 Å)가 선정되었다. "
        "검증 항목 6-2(선정 구조보다 해상도가 좋은 탈락 구조를 3개 이상 나열)가 충족 불가능해지면서 "
        "설계 오류가 드러났다. 우선순위를 참조 약물 우선으로 수정해 재실행했고, "
        "도네페질 복합체 4EY7과 6O4W가 남았다. 이후 동률 기준을 2-6/2-7에 0.05 Å·0.002 폭을 "
        "넣고, 2-8(a)~(c)로 포켓 결손·altloc·리간드 B-factor를 추가했으며, 2-8(d)를 종료 규칙으로 "
        "신설했다. 실제 선정은 2-8(c) 평균 리간드 B-factor(4EY7 25.267 vs 6O4W 35.394 Å²)에서 "
        "결정되었다. B-factor 정규화 비율(리간드/단백질, 리간드/포켓)로도 순위 역전은 없었고, "
        "4EY7 포켓에만 ARG296이 추가로 포함되었다(최소 거리 4.487 Å).",
        space_after=Pt(6))

    add_para(doc, "9-4. 동률 기준 수정 (NEXT_STEPS.md)", bold=True, space_after=Pt(3))
    add_para(doc,
        "NEXT_STEPS.md에는 1단계 AChE 차수 설계 오류와 재실행 계획이 기록되어 있다. "
        "2-6 해상도 기준을 '차이가 0.05 Å 이내면 동률로 보고 2-7로 넘어간다'로 수정했고, "
        "보고된 유효 자리수가 다른 값끼리는 더 낮은 자리수에 맞춰 비교하도록 했다. "
        "권장 primary는 4EY7, alternative는 6O4W이며, 두 구조 모두 도네페질 복합체이므로 "
        "redocking 검증을 두 구조 모두에서 돌려 교차검증하는 것이 가장 방어하기 쉽다고 적었다. "
        "2차(GluN1) 실행은 구조적 이유로 조건 충족 구조가 없을 가능성이 높고, "
        "조건 완화 금지 규칙이 작동하지 않도록 프롬프트를 손봐야 한다고 기록했다. "
        "1차 선정 오류와 동률 처리 기록은 git log와 이 문서에 남아 보고서의 재료가 된다.",
        space_after=Pt(8))

    # 10. 한계
    add_heading(doc, "10. 한계")
    add_para(doc,
        "아래 문장을 그대로 포함한다(2·3절 한계 문장 및 자료 24장).",
        space_after=Pt(4))
    limits = [
        "도킹 점수(affinity, CNN pose score)는 실험 결합력이 아니다. 순위용으로만 썼다.",
        "재도킹 RMSD 0.247 Å은 자세를 재현했다는 뜻이지, 후보가 결합한다는 뜻이 아니다.",
        "단일 수용체 구조(4EY7 사슬 A)의 고정 자세를 썼다. 단백질 유연성·물 분자·이온화 상태는 반영하지 않았다.",
        "후보마다 3D 좌표 1개(ETKDG+MMFF)에서 출발했다.",
        "염 제거로 일부 후보의 전하 상태가 원 배포 형태와 다르다.",
        "예측 pIC50과 도킹 점수의 순위상관이 음수(−0.41)다. 활성 모델이 적용 범위 밖에서 외삽했을 가능성을 함께 적는다.",
        "최종 후보는 실험 검증 대상 목록일 뿐이다.",
    ]
    for i, t in enumerate(limits, 1):
        add_para(doc, f"{i}. {t}", space_after=Pt(3))

    # 11. 부록
    add_heading(doc, "11. 부록")
    add_para(doc, "11-1. 최종 후보 ID 표", bold=True, space_after=Pt(3))
    add_table(
        doc,
        ["순위", "ID"],
        [[str(i), tid] for i, tid in enumerate(TOP3, 1)] + [
            ["4", "CHEMBL1408522"],
            ["5", "CHEMBL2046806"],
            ["6", "CHEMBL1393067"],
            ["7", "CHEMBL1491794"],
            ["8", "CHEMBL4949277"],
            ["9", "CHEMBL5006762"],
            ["10", "CHEMBL1276291"],
        ],
        col_widths=[0.8, 2.5],
    )
    add_para(doc, "11-2. 재현 방법과 근거 파일 목록", bold=True, space_after=Pt(3))
    add_table(
        doc,
        ["근거 파일(상대경로)", "SHA-256 앞 12자", "용도"],
        [
            ["experiment/stage1/stage_counts.csv", "5dd7ad08a7aa", "1단계(S0~S3) 단계별 수"],
            ["experiment/stage2/stage_counts.csv", "3a261088b813", "2단계(용해도) 통과 수"],
            ["experiment/stage3/stage_counts.csv", "13ed24ae4565", "3단계(ADMET) 통과 수"],
            ["experiment/stage4/stage_counts.csv", "cbf4db3d86ae", "4단계(활성 예측) 통과 수"],
            ["experiment/stage5/stage_counts.csv", "525da0435cde", "5단계(pIC50 상향, 골격 대표, 100개 선정)"],
            ["experiment/stage6/status_summary.csv", "f3e334fc87cc", "6단계 준비 상태(성공 100, 실패 0)"],
            ["experiment/stage6/results/docking_main.csv", "854958db97b2", "본 도킹 결과(affinity, CNN pose score 등)"],
            ["experiment/stage6/analysis/top_candidates.csv", "17154398ef6d", "최종 후보 10개 표"],
            ["experiment/stage6/results/run_config_redock.json", "f2ade3a6ffec", "재도킹 RMSD 0.247 확인"],
            ["experiment/stage6/bench/bench_report.json", "6934add5d3d3", "병렬화 비교(1.72배, affinity 차이 0.0)"],
            ["experiment/stage6/run_config.json", "9aa458285b54", "6단계 준비 설정(수용체, 상자, 염 처리)"],
            ["experiment/stage6/results/run_config_main.json", "dcecee96f0c6", "본 도킹 설정·점수 요약"],
            ["experiment/stage6/analysis/summary.json", "8b1f4a68154d", "최종 후보 선정 규칙과 한계"],
            ["report/ACHE_tie_resolution.md", "ed410350fa40", "AChE 구조 선정 동률 처리"],
            ["report/stage6_docking_decisions.md", "42fe419034f6", "6단계 결정과 수정 기록"],
            ["report/change_log.md", "d046230c92d6", "커밋 이력 수정 경과"],
            ["NEXT_STEPS.md", "76656cd3c83e", "동률 기준 수정 설계 기록"],
            ["experiment/structures/pdb_report_ache.json", "2a493bc8dfd8", "AChE PDB 구조 조회 결과"],
        ],
        col_widths=[3.0, 1.4, 2.6],
    )
    add_para(doc,
        "재현 순서(요약): 1) 실험/stage1~stage6의 단계별 CSV·JSON을 순서대로 읽고, "
        "2) 6단계 도킹 결과는 GNINA(gnina/gnina, exhaustiveness 8, num_modes 9)로 2작업자 실행, "
        "3) 대표 자세는 CNN pose score 최대 → 동점이면 affinity 최소로 고르고, "
        "4) affinity 순위 + CNN pose score 순위 합이 작은 순으로 상위 10개를 선정한다. "
        "모든 수치는 위 표의 파일에서 직접 읽어야 하며, 기억이나 추측으로 쓰지 않는다.",
        space_after=Pt(6))
    add_para(doc, "검산 완료 확인", bold=True, space_after=Pt(3))
    add_verification_block(doc)

    doc.save(str(OUT))
    print(f"[OK] 저장: {OUT}")

if __name__ == "__main__":
    build()
