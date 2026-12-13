import json
import csv
import hashlib
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = "/Users/haneul/dl-final"

def sha256_prefix(path, n=12):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:n]

def read_json(rel):
    with open(f"{ROOT}/{rel}") as f:
        return json.load(f)

def read_csv_last_row(rel):
    with open(f"{ROOT}/{rel}") as f:
        rows = list(csv.reader(f))
    return rows[-1] if rows else None

def read_csv_rows(rel):
    with open(f"{ROOT}/{rel}") as f:
        return list(csv.reader(f))

def set_run_font(run, name="맑은 고딕", size=11):
    run.font.name = name
    run.font.size = Pt(size)
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:ascii'), name)
    rFonts.set(qn('w:hAnsi'), name)
    rFonts.set(qn('w:eastAsia'), name)
    rFonts.set(qn('w:cs'), name)

def add_para(doc, text="", size=11, bold=False, italic=False, align=None):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    run = p.add_run(text)
    set_run_font(run, size=size)
    run.bold = bold
    run.italic = italic
    return p

def add_heading_styled(doc, text, level=1):
    p = doc.add_paragraph()
    run = p.add_run(text)
    set_run_font(run, size=11)
    run.bold = True
    if level == 1:
        run.font.size = Pt(13)
    elif level == 2:
        run.font.size = Pt(12)
    return p

def add_figure(doc, path_rel, caption):
    full = f"{ROOT}/{path_rel}"
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    set_run_font(run, size=11)
    run.add_picture(full, width=Inches(5.0))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cap.add_run(caption)
    set_run_font(r, size=10)
    r.italic = True

def fmt_score(v):
    return f"{v:.4f}"

def main():
    doc = Document()
    style = doc.styles['Normal']
    style.font.name = '맑은 고딕'
    style.font.size = Pt(11)
    rPr = style.element.get_or_add_rPr()
    rFonts = OxmlElement('w:rFonts')
    rFonts.set(qn('w:ascii'), '맑은 고딕')
    rFonts.set(qn('w:hAnsi'), '맑은 고딕')
    rFonts.set(qn('w:eastAsia'), '맑은 고딕')
    rFonts.set(qn('w:cs'), '맑은 고딕')
    rPr.insert(0, rFonts)

    doc.add_paragraph()
    add_para(doc, "사용 모델: Solar Pro 4 (solar-pro-4)", size=11, bold=True)
    add_para(doc, "AChE 가상 스크리닝 기말 보고서", size=11, bold=True)
    add_para(doc, "알츠하이머병(LOAD) 증상 완화 목적 · 타깃 아세틸콜린에스터라제(AChE, UniProt P22303, ChEMBL220)", size=11)
    add_para(doc, "작성일: 2026-12-13 · Open Targets 조회: Platform 26.12, 2026-12-13", size=11)
    doc.add_paragraph()

    # 표 헬퍼
    def add_table(doc, headers, rows, col_widths=None):
        t = doc.add_table(rows=1, cols=len(headers))
        t.style = 'Table Grid'
        hdr = t.rows[0].cells
        for i, h in enumerate(headers):
            hdr[i].text = ""
            p = hdr[i].paragraphs[0]
            r = p.add_run(h)
            set_run_font(r, size=10)
            r.bold = True
        for row in rows:
            cells = t.add_row().cells
            for i, val in enumerate(row):
                cells[i].text = ""
                p = cells[i].paragraphs[0]
                r = p.add_run(str(val))
                set_run_font(r, size=10)
        return t

    # ===== 1. 요약 =====
    add_heading_styled(doc, "1. 요약", level=1)
    add_para(doc, "본 보고서는 알츠하이머병 증상 완화를 목표로 아세틸콜린에스터라제(AChE)를 타깃으로 한 가상 스크리닝 기록이다. 배포 파일 2,897,819개에서 시작해 Lipinski의 Rule of Five, 골(bemis-Murcko)별 대표 제약, 용해도 예측, ADMET 분류, 활성 예측, 도킹의 6단계 필터를 거쳐 최종 후보 10개를 선정했고, 그중 상위 3개는 CHEMBL4543454, CHEMBL3465039, CHEMBL4996283이다. 100개 도킹 대상은 모두 성공했고(실패 0건), 공결정 리간드 E20(도네페질) 재도킹 RMSD는 0.247 Å으로 기준 2.0 Å을 통과했다. affinity와 CNN pose score는 실험 결합력이 아니며 순위용 지표로만 사용했다. 최종 후보는 실험 검증 대상 목록일 뿐, 활성이나 안전성이 확인된 것이 아니다.")

    # ===== 2. 질병과 타깃 =====
    add_heading_styled(doc, "2. 질병과 타깃", level=1)
    add_para(doc, "본 과제의 질병은 만발성(late-onset) 알츠하이머병이다. 증상 완화 전략으로 아세틸콜린에스터라제 억제를 택했고, 타깃 후보는 AChE와 NMDA 수용체 GluN1 서브유닛(GRIN1) 두 가지를 검토했다.")
    add_para(doc, "후보 1: 아세틸콜린에스터라제 (AChE / ACHE, UniProt P22303, ChEMBL220). UniProt: https://www.uniprot.org/uniprotkb/P22303")
    add_para(doc, "후보 2: NMDA 수용체 GluN1 서브유닛 (GRIN1, UniProt Q05586). UniProt: https://www.uniprot.org/uniprotkb/Q05586")
    add_para(doc, "Open Targets Platform(26.12, 2026-12-13) 연관 근거에서 두 타깃의 'Alzheimer disease' globalScore를 함께 적었다. 값은 소수 넷째 자리로 반올림했다(처음 나올 때 이 사실을 밝힌다).")

    ot_ache = read_json("experiment/structures/opentargets_ache.json")
    ot_grin1 = read_json("experiment/structures/opentargets_grin1.json")
    ache_ad = next(r for r in ot_ache["rows"] if r["disease"] == "Alzheimer disease")
    grin1_ad = next(r for r in ot_grin1["rows"] if r["disease"] == "Alzheimer disease")
    ache_lo = next(r for r in ot_ache["rows"] if r["disease"] == "late-onset Alzheimers disease")

    add_table(doc,
        ["타깃", "Alzheimer disease globalScore", "clinicalPrecedence", "europepmc", "crisprScreen"],
        [
            ["ACHE (P22303)", fmt_score(ache_ad["globalScore"]), fmt_score(ache_ad["clinicalPrecedence"]), fmt_score(ache_ad["europepmc"]), "No data"],
            ["GRIN1 (Q05586)", fmt_score(grin1_ad["globalScore"]), fmt_score(grin1_ad["clinicalPrecedence"]), fmt_score(grin1_ad["europepmc"]), fmt_score(grin1_ad["crisprScreen"])],
        ]
    )
    doc.add_paragraph()
    add_para(doc, f"ACHE의 'Alzheimer disease' globalScore는 {fmt_score(ache_ad['globalScore'])}이고, 근거 유형은 clinicalPrecedence {fmt_score(ache_ad['clinicalPrecedence'])}, europepmc {fmt_score(ache_ad['europepmc'])}가 값이 있다. 나머지 유전 근거(gwasCredibleSets, geneBurden, eva, gene2Phenotype 등)는 모두 'No data'이다. 본 과제의 질병인 만발성 알츠하이머병 행의 globalScore는 {fmt_score(ache_lo['globalScore'])}로, 상위 용어보다 훨씬 낮다. 이 행의 europepmc 점수는 {fmt_score(ache_lo['europepmc'])}이다.")
    add_para(doc, f"GRIN1의 'Alzheimer disease' globalScore는 {fmt_score(grin1_ad['globalScore'])}로 ACHE보다 높다. 근거 유형은 clinicalPrecedence {fmt_score(grin1_ad['clinicalPrecedence'])}, europepmc {fmt_score(grin1_ad['europepmc'])}, crisprScreen {fmt_score(grin1_ad['crisprScreen'])}가 값이 있다. 그러나 GRIN1은 필수 조건(참조 약물 공결정 + X-ray)을 동시에 만족하는 구조가 없어 '조건 충족 구조 없음'으로 판정했고, 따라서 점수가 더 높은 쪽을 억지로 고르지 않았다. 이는 기준 설계가 작동한 증거다.")
    add_para(doc, "해석은 이 범위를 넘지 않는다: AChE 선택의 근거는 유전적 연관이 아니라 임상 선례와 문헌이며, 이는 질병 원인을 고치는 것이 아닌 증상 완화 전략과 일관된다. 그 이상(효능·안전성)을 주장하지 않는다. 조회 출처와 날짜는 Open Targets Platform 26.12, 2026-12-13이며 target_url은 https://platform.opentargets.org/target/ENSG00000087085/associations이다.")

    # ===== 3. 구조 선택 =====
    add_heading_styled(doc, "3. 구조 선택", level=1)
    add_para(doc, "AChE 후보 단백질 구조는 4EY7 사슬 A를 선정했다. 공결정 리간드는 E20(도네페질, 1-benzyl-4-[(5,6-dimethoxy-1-indanon-2-yl)methyl]piperidine)이며, 해상도는 2.35 Å이다.")
    pdb = read_json("experiment/structures/pdb_report_ache.json")
    add_para(doc, f"UniProt P22303의 PDB 상호참조 구조는 {pdb['uniprot']['n_pdb_structures']}개였고, 이 중 인간 X-ray 공결정 리간드 복합체를 비교했다. 6O4W와 4EY7은 둘 다 E20(도네페질) 복합체로 해상도 2.35 Å, R-free는 0.2115 대 0.2120으로 품질상 동률이었다. 동률 처리 기준을 해상도 0.05 Å, R-free 0.002 이내로 두고, 그 안에서는 평균 리간드 B-factor가 낮은 쪽을 우선하도록 했다. 4EY7의 E20 평균 B-factor는 25.267 Å², 6O4W는 35.394 Å²로 4EY7이 선정되어 primary는 4EY7, alternative_pdb_id는 6O4W가 되었다.")
    add_para(doc, "1단계 초기 설계에서는 참조 약물 우선이 아니라 해상도 우선으로 기준을 세워 4M0E(Dihydrotanshinone I, 2.00 Å)가 선정되어 버리는 설계 오류가 있었다. 이후 참조 약물 우선으로 기준을 수정하고 재실행해 4EY7을 확정했다. 이 과정은 report/ACHE_tie_resolution.md와 NEXT_STEPS.md에 기록했다.")
    add_para(doc, "탐색 상자는 4EY7 사슬 A E20 중원자 좌표에서 계산했고, 중심은 (−14.108, −43.833, 27.670) Å, 크기는 (21.341, 13.279, 18.355) Å, 패딩 8 Å이다. 이 값은 NEXT_STEPS.md에 CIF로 계산해 둔 기록과 0.05 Å 안에서 일치했고, 불일치하면 중단하도록 코드에 강제했다. 포켓 잔기 19개(TYR72, ASP74, TRP86, GLY120, GLY121, TYR124, GLU202, SER203, TRP286, SER293, VAL294, PHE295, ARG296, PHE297, TYR337, PHE338, TYR341, HIS447, GLY448)는 모두 관측되었고 결손은 없었다.")

    # ===== 4. 후보 거르기 =====
    add_heading_styled(doc, "4. 후보 거르기", level=1)
    add_para(doc, "배포 파일 전체에서 시작해 단계별로 후보를 거렀다. 아래 표의 값은 각 stage_counts.csv의 마지막 행에서 읽었다. 0~1 사이 점수·확률(여기에 해당하는 값은 이 표에 없다)은 소수 넷째 자리로 반올림했고, 화합물 수·경과시간·affinity 등은 파일 자릿수를 그대로 썼다.")

    s1 = read_csv_rows("experiment/stage1/stage_counts.csv")
    s2 = read_csv_rows("experiment/stage2/stage_counts.csv")
    s3 = read_csv_rows("experiment/stage3/stage_counts.csv")
    s4 = read_csv_rows("experiment/stage4/stage_counts.csv")
    s5 = read_csv_rows("experiment/stage5/stage_counts.csv")

    add_table(doc,
        ["단계", "설명", "화합물 수", "증감", "고유 골격 수", "읽은 파일·행", "SHA-256 앞 12자"],
        [
            ["S0", "입력 전체", "2,897,819", "—", "—", "stage1/stage_counts.csv S0 행", sha256_prefix(f"{ROOT}/experiment/stage1/stage_counts.csv")],
            ["S0b", "SMILES 파싱 성공", "2,897,804", "−15", "—", "stage1/stage_counts.csv S0b 행", sha256_prefix(f"{ROOT}/experiment/stage1/stage_counts.csv")],
            ["S1", "ID 기반 고정 규칙 (frac=1.0)", "2,897,804", "0", "—", "stage1/stage_counts.csv S1 행", sha256_prefix(f"{ROOT}/experiment/stage1/stage_counts.csv")],
            ["S2", "Ro5 위반 ≤ 1", "2,502,039", "−395,765", "738,583", "stage1/stage_counts.csv S2 행", sha256_prefix(f"{ROOT}/experiment/stage1/stage_counts.csv")],
            ["S3", "골격별 대표 최대 3개", "1,160,408", "−1,341,631", "738,583", "stage1/stage_counts.csv S3 행", sha256_prefix(f"{ROOT}/experiment/stage1/stage_counts.csv")],
            ["2단계 입력", "1단계 최종", "1,160,408", "—", "—", "stage2/stage_counts.csv 첫 데이터 행", sha256_prefix(f"{ROOT}/experiment/stage2/stage_counts.csv")],
            ["예측 logS ≥ −4.0", "용해도 회귀 MLP(32·16)", "325,419", "−834,989", "—", "stage2/stage_counts.csv 마지막 행", sha256_prefix(f"{ROOT}/experiment/stage2/stage_counts.csv")],
            ["3단계 입력", "2단계 통과", "325,419", "—", "—", "stage3/stage_counts.csv 첫 데이터 행", sha256_prefix(f"{ROOT}/experiment/stage3/stage_counts.csv")],
            ["ADMET 규칙 통과", "BBB≥0.5·HIA≥0.5·hERG<0.5·DILI<0.5·AMES<0.5", "25,263", "−300,156", "—", "stage3/stage_counts.csv 마지막 행", sha256_prefix(f"{ROOT}/experiment/stage3/stage_counts.csv")],
            ["4단계 입력", "3단계 통과", "25,263", "—", "—", "stage4/stage_counts.csv 첫 데이터 행", sha256_prefix(f"{ROOT}/experiment/stage4/stage_counts.csv")],
            ["예측 pIC50 ≥ 6.0", "chemprop D-MPNN", "4,150", "−21,113", "—", "stage4/stage_counts.csv 마지막 행", sha256_prefix(f"{ROOT}/experiment/stage4/stage_counts.csv")],
            ["5단계 pIC50 ≥ 7.0", "활성 임계값 상향", "454", "−3,696", "—", "stage5/stage_counts.csv 셋째 데이터 행", sha256_prefix(f"{ROOT}/experiment/stage5/stage_counts.csv")],
            ["5단계 골격당 대표 1개", "예측값 높은 순 → ID 사전순", "429", "−25", "—", "stage5/stage_counts.csv 넷째 데이터 행", sha256_prefix(f"{ROOT}/experiment/stage5/stage_counts.csv")],
            ["5단계 상위 100개 (도킹 대상)", "예측값 높은 순 → ID 사전순", "100", "−329", "—", "stage5/stage_counts.csv 마지막 행", sha256_prefix(f"{ROOT}/experiment/stage5/stage_counts.csv")],
        ]
    )
    doc.add_paragraph()
    add_para(doc, "S0b는 SMILES 파싱 성공 수다. 파싱 실패 수는 입력 전체(S0) 2,897,819에서 S0b 2,897,804를 뺀 15건이다. S0b와 파싱 실패 수를 바꿔 적지 않는다. 1단계에서 2,897,819개가 2,897,804개로 줄 때 사라진 15개는 SMILES 파싱 실패이며, Ro5 통과(S2)로 넘어가는 사이에는 더 줄지 않았다(S1 증감 0).")
    add_para(doc, "각 단계의 판정 근거 파일과 SHA-256 앞 12자는 위 표와 부록 근거 파일 표에 함께 적었다. 부록에서 상대경로·읽은 행/키·SHA-256 앞 12자의 세 열을 유지한다.")

    # ===== 5. 예측 모델 3종 =====
    add_heading_styled(doc, "5. 예측 모델 3종", level=1)
    add_para(doc, "예측은 세 모델을 순차 필터로 적용했다. 다른 척도의 값은 더하지 않고 각각 판정해 통과/제외를 결정했다. 각 모델의 입력·출력·판정 기준·성능을 아래에 표로 정리한다. 성능 수치는 각 단계의 run_config.json과 train_report.json에서 읽었다.")

    add_para(doc, "5-1. 용해도 MLP(32·16)", bold=True)
    add_table(doc,
        ["항목", "값"],
        [
            ["입력", "분자 특성 6개 — mw(MolWt), logp(Crippen.MolLogP), hbd(NumHDonors), hba(NumHAcceptors), tpsa(TPSA), rotb(CalcNumRotatableBonds)"],
            ["출력", "예측 logS = log10(mol/L), 클수록 잘 녹는다고 예측"],
            ["판정", "예측 logS ≥ −4.0 유지, 미달 제외"],
            ["성능", "골격 그룹 분리 5-fold MAE 0.698 log10(mol/L) (MAE 표준편차 0.1233, fold 범위 0.586~0.929)"],
        ]
    )
    doc.add_paragraph()

    add_para(doc, "5-2. ADMET-AI (chemprop 앙상블, 버전 2.0.1)", bold=True)
    add_table(doc,
        ["endpoint", "rule (run_config 기준)", "positive_means", "AUROC", "AUPRC", "training_set_size"],
        [
            ["BBB_Martins", "≥ 0.5", "양성 = 혈액뇌장벽 투과 (중추신경계 타깃이라 필요)", "0.9004", "0.9590", "1975"],
            ["HIA_Hou", "≥ 0.5", "양성 = 사람 장 흡수됨 (경구 투여 전제)", "0.9940", "0.9995", "578"],
            ["hERG", "< 0.5", "양성 = hERG 차단 (심독성 위험)", "0.8388", "0.9062", "648"],
            ["DILI", "< 0.5", "양성 = 약물유발 간손상", "0.8815", "0.8777", "475"],
            ["AMES", "< 0.5", "양성 = 돌연변이원성", "0.8816", "0.8958", "7255"],
        ]
    )
    doc.add_paragraph()
    add_para(doc, "ADMET 규칙은 run_config.json의 decision_rules를 그대로 적용했다. 규칙은 BBB_Martins ≥ 0.5 → hERG < 0.5 → AMES < 0.5 → DILI < 0.5 → HIA_Hou ≥ 0.5 순서로 평가하고 처음 걸린 규칙을 failed_rule로 기록한다. dropped_by_rule 집계는 BBB_Martins 46,500, hERG 115,459, AMES 9,280, DILI 128,058, HIA_Hou 859건이다. 예측 성공 325,419건, 오류 0건, 통과 25,263건.")

    add_para(doc, "5-3. chemprop D-MPNN (버전 2.3.1)", bold=True)
    add_table(doc,
        ["항목", "값"],
        [
            ["입력", "후보 분자 그래프 (SMILES → RDKit Mol → chemprop MolGraph)"],
            ["출력", "예측 pIC50 (pIC50 = 9 − log10(IC50[nM])), 큰 값 = 높은 활성 방향"],
            ["판정", "예측 pIC50 ≥ 6.0 유지 (IC50 1,000 nM에 해당). 5단계에서 pIC50 ≥ 7.0으로 상향"],
            ["성능", "MAE 0.6948, RMSE 0.977, R² 0.4675, Spearman 0.6941 (골격 그룹 분리, fold 0 평가 / fold 1 검증 / 나머지 학습, n_test 1009)"],
        ]
    )
    doc.add_paragraph()
    add_para(doc, "활성 학습 데이터는 activity_ache_ic50_with_scaffold.csv (ChEMBL 37, AChE IC50, n_used 5,675)이다. 후보 라이브러리와 학습셋이 모두 ChEMBL 37이라 분자가 겹칠 수 있다. 이번 후보 25,263개 중 학습셋과 겹친 것은 19개, 그 중 pIC50 ≥ 6.0을 통과한 것은 7개다. 최종 후보 선정 시에는 in_training_set=False 쪽을 우선 보는 것이 안전하다.")
    add_para(doc, "예측 pIC50 ≥ 6.0 통과는 4,150개(입력 25,263 대비 −21,113), 5단계 pIC50 ≥ 7.0 통과는 454개(−3,696), 골격당 대표 1개는 429개(−25), 상위 100개는 100개(−329)다. 상위 100개 선정은 예측값 높은 순 → 동점이면 ID 사전순으로 결정했다.")

    # ===== 6. 도킹 =====
    add_heading_styled(doc, "6. 도킹", level=1)
    add_para(doc, "6단계는 도킹 준비, 재도킹 검증, 본 도킹, 병렬화 비교, 결과 분석으로 구성된다. 설정은 experiment/stage6/run_config.json, results/run_config_main.json, results/run_config_redock.json에 있다.")
    add_para(doc, "수용체 전처리: 4EY7 사슬 A의 단백질 원자만 남기고 공결정 리간드(E20), 물(HOH), 당사슬(NAG·FUC), 완충액·동결보호제(EDO·NO3), 사슬 B·C·D, altloc A 이외를 제거했다. 수소는 따로 붙이지 않고 GNINA(OpenBabel)의 자체 처리에 맡겼다(한계). 수용체 원자로는 4,130개, 잔기 530개다.")
    add_para(doc, "탐색 상자는 E20(도네페질) 사슬 A 실제 결합 좌표를 기준으로 했다. 중심 (−14.108, −43.833, 27.670) Å, 크기 (21.341, 13.279, 18.355) Å, 패딩 8 Å. prep_docking.py가 PDB에서 다시 계산한 값이 기록값과 0.05 Å 안에서 일치했고, 불일치하면 중단하도록 했다. 포켓 잔기 19개 전원 관측도 확인했다.")
    add_para(doc, "리간드 준비: RDKit ETKDGv3 매립, MMFF94 최적화(maxIts=500), 후보별 1개 conformer. 시드(etkdg_seed)는 sha256(<ID>|<scaffold>) 앞 8자리에서 유도해 gnina --seed로 그대로 넘겼다. 양성자화 상태는 SMILES 그대로 사용하고 pH 7.4 상태를 따로 조정하지 않았으며, 토토머도 표준화하지 않았다(한계).")
    add_para(doc, "염 처리: SMILES가 여러 조각으로 된 후보 12개는 가장 무거운 조각만 남겼다(무거운 순 → 분자량 → SMILES 사전순, 난수 없음). 제거한 조각은 prep_status.csv salt_removed에 기록했다. 확인된 염은 염산염 6, 옥살산염 5, 나트륨염 1이다. 옥살산염은 MMFF를 조용히 통과했기 때문에 그대로 두었다면 옥살산 분자까지 도킹될 위험이 있었다. 실패 6개가 나머지 6개를 찾게 해 준 셈이다. 재실행 결과 100/100 성공, failed_optimize 0건이다. 염 제거로 일부 후보의 전하 상태가 원 배포 형태와 달라졌다(예: CHEMBL2079808은 [Na+] 제거 후 페놀레이트 음이온).")

    add_para(doc, "재도킹 검증(17장): E20(도네페질)을 같은 조건으로 다시 도킹해 결정 구조와 비교. RMSD 0.247 Å(기준 2.0 Å 통과), affinity −12.2 kcal/mol, CNN pose score 0.9725, 계산 시간 49.1초. RMSD는 RDKit GetBestRMS로 수소 제외·대칭 고려, 결합 차수는 도네페질 SMILES 템플릿으로 지정. 기준을 넘으면 본 도킹으로 넘어가지 않도록 설정했다.")
    add_para(doc, "본 도킹(18장): 100개 전부 성공, 실패 0건. GNINA 버전 gnina v1.3.3 master:6fe1ce2 (Built Jun 30 2026), exhaustiveness 8, num_modes 9, cpu_per_container 1, 타임아웃 1800초/리간드, 플랫폼 linux/amd64. 전체 경과시간 1807.0초(30분 7초), 2작업자, 컨테이너 최대 메모리 1260.1 MiB, 동시 컨테이너 최대 2개. 리간드당 시간 최소 18.1초·중앙값 34.3초·최대 69.9초.")
    add_para(doc, "대표 자세 규칙: CNN pose score 최대 → 동점이면 affinity 최소. 두 지표는 방향이 반대다(affinity는 낮을수록, CNN pose score는 높을수록 선호). 두 값을 더하거나 평균 내지 않는다(척도가 다르다).")
    add_para(doc, "도킹 결과 분포(analysis/summary.json distribution): affinity kcaol/mol 최소 −10.82, 중앙값 −7.69, 최대 −3.59. CNN pose score 최소 0.3009, 중앙값 0.8462, 최대 0.9792. 예측 pIC50 최소 7.5797, 중앙값 7.9378, 최대 11.3635. 재검토: 도킹_main.csv status가 docked인 행은 100개, 다른 status는 0개로 합계 100이다.")
    add_para(doc, "도네페질보다 강한 후보는 몇 개인가: affinity가 −12.2보다 낮은 후보는 0개(최저 −10.82). CNN pose score가 0.9725보다 높은 후보는 CHEMBL2046806 1개(0.9792)뿐이다.")

    # 순위상관
    add_para(doc, "순위상관 3개(summary.json rank_correlation, 선호 방향을 맞춘 뒤 스피어만): affinity_vs_cnn_pose 0.3490, pred_pic50_vs_affinity −0.1030, pred_pic50_vs_cnn_pose −0.4110. affinity와 CNN pose score는 중간 정도로 같은 방향이고, 예측 pIC50과 CNN pose score는 음수로 서로 반대 방향이다. 예측 pIC50 상위 후보 중 큐반/프리즈만 계열 폴리시클릭 케이지(예: CHEMBL1970416 pIC50 11.36, CHEMBL2003465 10.71, CHEMBL1978221 10.19)는 ChEMBL220 IC50 학습 데이터(5,675개)에 이런 골격이 거의 없어 적용 범위 밖에서 외삽한 값일 가능성이 높고, 분자가 작아 포켓을 채우지 못해 도킹 점수가 낮게 나온다. 도킹이 활성 모델의 과대예측을 걸러낸 셈이다. 한 모델의 순위만 믿었다면 이 후보들이 최종 목록 최상위에 올랐을 것이다. 그러나 도킹 점수만 믿는 것도 안 된다 — 도킹은 실험 결합력이 아니다.")

    # ===== 7. 병렬화 =====
    add_heading_styled(doc, "7. 병렬화", level=1)
    add_para(doc, "병렬화 판단은 bench_report.json에 있다. 같은 12개 후보를 수용체·포켓·탐색 상자·exhaustiveness·num_modes·후보별 시드·컨테이너당 CPU를 모두 같게 두고, 직렬 1작업자와 병렬 2작업자로 비교했다.")
    bench = read_json("experiment/stage6/bench/bench_report.json")
    add_table(doc,
        ["항목", "직렬 1작업자", "병렬 2작업자"],
        [
            ["전체 경과시간(초)", f"{bench['runs'][0]['gnina_wall_clock_sec']}", f"{bench['runs'][1]['gnina_wall_clock_sec']}"],
            ["성공/실패", "12 / 0", "12 / 0"],
            ["컨테이너 최대 메모리(MiB)", f"{bench['runs'][0]['max_container_memory_mib']}", f"{bench['runs'][1]['max_container_memory_mib']}"],
            ["동시 컨테이너", "1", "2"],
            ["입력 12 = 성공 12 + 실패 0", "충족", "충족"],
            ["중복 0", "충족", "충족"],
            ["affinity 최대 차이(kcal/mol)", "—", f"{bench['agreement']['max_affinity_diff']}"],
            ["가속배율", "1.00×", f"{bench['speedup_serial_over_parallel']}×"],
        ]
    )
    doc.add_paragraph()
    add_para(doc, f"가속은 {bench['speedup_serial_over_parallel']}배(이상적 2배 대비 86%)다. 준비·파일 저장·CPU 경쟁 때문에 2배에 미치지 못한다. Affinity 최대 차이는 {bench['agreement']['max_affinity_diff']} kcal/mol로 12개 전부 소수점까지 동일하다. 후보별 시드를 ID·골격의 sha256에서 유도해 직렬·병렬에 같은 값을 넘겼기 때문이다. 세 통과 조건(입력 = 성공+실패, 중복 없음, 허용오차 내 예측값 일치)이 모두 참이어서 병렬화를 적용했다.")
    add_para(doc, "참고: Apple Silicon에서는 amd64 GNINA가 에뮬레이션으로 돌아 GPU를 쓰지 못하고 CPU 경쟁이 가속을 크게 깎는다. GPU가 이미 바쁘면 작업자를 늘리지 말고 배치 크기를 조정한다. 속도만 빨라진 것은 성공이 아니며, ID 집합과 예측값이 먼저 일치해야 한다.")

    add_figure(doc, "experiment/stage6/bench/parallel_elapsed.png",
        "직렬 1작업자와 병렬 2작업자의 전체 경과시간 비교. 병렬이 약 1.72배 빠르지만 준비·파일 저장·CPU 경쟁으로 이상적 2배에는 미치지 못한다.")

    # ===== 8. 결과 해석과 최종 후보 =====
    add_heading_styled(doc, "8. 결과 해석과 최종 후보", level=1)
    add_para(doc, "최종 후보는 analysis/summary.json의 선정 규칙을 그대로 적용했다.")
    summary = read_json("experiment/stage6/analysis/summary.json")
    add_para(doc, f"선정 규칙: \"{summary['final_selection_rule']['rule']}\"")
    add_para(doc, f"이유: \"{summary['final_selection_rule']['reason']}\"")
    add_para(doc, f"상위 {summary['final_selection_rule']['top_n']}개 ID를 뽑았고, 상위 3개는 CHEMBL4543454, CHEMBL3465039, CHEMBL4996283이다(analysis/top_candidates.csv 상위 3행 id 열과 일치).")
    add_para(doc, "도킹 결과 100개의 affinity·C유니온 pose score·예측 pIC50 분포는 6절에 적었다. 아래 그림은 두 지표가 서로 다름을 보여준다(affinity는 낮을수록, CNN pose score는 높을수록 선호).")
    add_figure(doc, "experiment/stage6/analysis/scatter_affinity_cnn.png",
        "affinity(kcal/mol)와 CNN pose score의 산점도로, 두 지표가 척도와 선호 방향이 다르며 서로 완전히 일치하지 않음을 보여준다.")
    add_figure(doc, "experiment/stage6/analysis/scatter_pic50_cnn.png",
        "예측 pIC50과 CNN pose score의 산점도로, 활성 모델과 도킹 점수가 반대 경향(순위상관 −0.4110)임을 보여준다.")
    add_figure(doc, "experiment/stage6/analysis/hist_affinity.png",
        "100개 후보의 affinity(kcal/mol) 분포 히스토그램. 중앙값 −7.69, 범위 −10.82 ~ −3.59.")

    # ===== 9. 실패와 수정 =====
    add_heading_styled(doc, "9. 실패와 수정", level=1)
    add_para(doc, "9-1. 6단계 도킹 결정(report/stage6_docking_decisions.md).", bold=True)
    add_para(doc, "salt가 섞인 후보 12개를 발견하고 수정했다. 1차 실행에서 6개가 failed_optimize로 떨어졌고 원인은 전부 염산염(.Cl) 끝 SMILES였다. MMFF94는 고립된 염소 원자에 파라미터를 붙이지 못한다. 도킹 대상 100개 전체에서 .를 포함한(= 조각이 둘 이상인) SMILES를 세어 보니 12개였다. 즉 MMFF를 통과한 94개 안에도 짝이온이 붙은 후보가 6개 더 있었다. 옥살산염 5개와 나트륨염 1개는 조용히 통과했기 때문에 그대로 두었다면 옥살산 분자까지 포켓에 넣고 도킹해 점수가 오염됐을 것이다. 실패한 6개가 오히려 나머지 6개를 찾게 해 줬다. 조각 분리 규칙(가장 무거운 조각만 남김, 난수 없음)을 추가해 재실행한 결과 100/100 성공, failed_optimize 0건이다. 염 제거로 일부 후보의 전하 상태가 원 배포 형태와 달라졌다.")
    add_para(doc, "prep_docking.py가 저장소에 없었다. 5단계까지 push된 상태에서 experiment/에 prep_docking.py가 없었고, 다른 5단계 스크립트의 규칙(화합물 1개당 status 1개·합계 검산·stage_counts.csv·run_config.json·해시에서 유도한 시드)을 그대로 따르도록 새로 작성했다.")
    add_para(doc, "탐색 상자를 기록값과 대조했다. NEXT_STEPS.md에 1단계에서 CIF로 계산해 둔 중심 (−14.108, −43.833, 27.670) Å, 크기 (21.341, 13.279, 18.355) Å가 있었고, prep_docking.py가 4EY7.pdb의 E20 사슬 A 좌표에서 다시 계산한 값이 허용오차 0.05 Å 안에서 일치했다. 불일치하면 중단하도록 했다. 포켓 잔기 19개가 수용체에 모두 있는지도 확인했다(결손 0개).")
    add_para(doc, "환경에서 막힌 것들(계산 결과에는 영향 없음): Docker Desktop 미기동 시 docker info로 확인하고 멈추도록 했다. Apple Silicon에서는 gnina/gnina가 amd64 이미지라 Rosetta/QEMU로 돌아 GPU를 쓰지 못한다(분자당 약 30~50초). --platform linux/amd64를 기본으로 붙이고, GPU 관련 오류 시 --no_gpu로 1회 재시도한 뒤 로그에 남기도록 했다. matplotlib 한글 폰트가 깨져 시스템 폰트(AppleSDGothicNeo → AppleGothic → NanumGothic 순)를 찾아 쓰고, 없으면 영어 라벨로 그리도록 고쳤다. 측정값은 이미 저장돼 있으므로 --figure-only로 도킹을 다시 돌리지 않고 그림만 다시 그렸다.")
    add_para(doc, "재도킹(17장)·본 도킹(18장)·병렬화(19·20장) 검증 결과: 재도킹 RMSD 0.247 Å(기준 2.0 Å 통과), affinity −12.2 kcal/mol, CNN pose score 0.9725, 계산 시간 49.1초. 본 도킹 100개 전부 성공, 실패 0, 2작업자로 1807초. 병렬화는 같은 12개로 직렬 429.1초, 병렬 248.3초, 가속 1.72배, affinity 최대 차이 0.0 kcal/mol, 입력 12 = 성공 12 + 실패 0, 중복 0, worker 6+6으로 세 통과 조건을 모두 충족해 병렬화를 적용했다.")

    add_para(doc, "9-2. 커밋 이력에 남은 수정 경과(report/change_log.md).", bold=True)
    add_para(doc, "2026-11-27 구조 선정 1차에서 해상도 우선 순위로 4M0E(2.00 Å)가 선정돼 버리는 설계 오류를 확인했다. 이후 참조 약물 우선으로 수정해 재실행, 6O4W/E20을 선정했다. 2026-11-29 AChE 동률 기준을 적용하고 4EY7을 확정했다. 2026-11-29 AChE B-factor 정규화와 포켓 차이를 기록했다. 2026-11-29 GRIN1 구조 검색 결과와 원본 조회 제한을 기록했다. 2026-11-30 후보 거르기 단계 결과(Ro5+scaffold 필터링 413개, scaffold 그룹 집계, 대표 구조 시각화, 추출 수렴성 검증)를 추가했다. 2026-12-09 2~5단계 추가(용해도 회귀, ADMET 분류, 타겟 활성 GNN, 도킹 대상 선정). 2026-12-10 6단계(GNINA 도킹·병렬화 비교·결과 분석).")

    add_para(doc, "9-3. 1·2단계 구조 선정 설계 오류와 재실행(report/ACHE_tie_resolution.md).", bold=True)
    add_para(doc, "AChE 구조 선정 1차에서 기준을 해상도 우선으로 설계해, 참조 약물이 아닌 천연물 저해제 구조 4M0E(Dihydrotanshinone I, 2.00 Å)가 선정되어 버리는 설계 오류가 있었다. 검증 항목 6-2('선정 구조보다 해상도가 좋은 탈락 구조를 3개 이상 나열')가 충족 불가능해지면서 설계 오류가 드러났다. 이후 참조 약물 우선으로 수정해 재실행해 도네페질 복합체를 선정했다. 4EY7과 6O4W는 둘 다 E20 복합체로 해상도 2.35 Å, R-free 0.2115 대 0.2120으로 품질상 동률이었다. 동률 허용 범위를 해상도 0.05 Å, R-free 0.002로 두고, 그 안에서는 평균 리간드 B-factor가 낮은 쪽을 우선해 4EY7을 선정했다(4EY7 25.267 Å², 6O4W 35.394 Å²). B-factor 정규화(리간드/단백질, 리간드/포켓) 후에도 순위가 유지되었다. 포켓은 두 구조 모두 잔기 전원이 관측되었고, 4EY7에만 있는 ARG296은 E20 중원자와 최소 거리 4.487 Å로 4.5 Å 경계 안쪽에 해당한다. 촉매 삼인조(TRp86, SER203, HIS447)와 음이온 부위(TRP286, TYR72, TYR124)는 두 구조 포켓에 모두 포함된다. 종결 규칙(2-5→2-6→2-7→2-8(a)~(d), 마지막 PDB ID 사전순)은 유한 순서로 항상 결과를 내므로 무한 동률이 남지 않는다. 이번 실제 선정은 2-8(c)에서 결정되어 종결 규칙은 적용되지 않았다.")

    add_para(doc, "9-4. 동률 기준을 고친 방법(NEXT_STEPS.md).", bold=True)
    add_para(doc, "NEXT_STEPS.md에 기록된 대로 동률 기준을 고쳤다. 해상도는 차이가 0.05 Å 이내면 동률로 보고 2-7(R-free)로 넘어간다. 보고된 유효 자리수가 다른 값끼리는 더 낮은 자리수에 맞춰 비교한다. R-free는 차이가 0.002 이내면 동률로 본다. 추가로 포켓 미관측·결손 잔기(2-8(a)), 포켓 altloc 잔기(2-8(b)), E20 평균 B-factor(2-8(c))를 차순위 기준으로 두고, 2-8(d) deposition 날짜는 적용하지 않으며, 모든 품질 값과 날짜가 동률이어도 PDB ID 사전순 오름차순으로 결정해 종결을 보장한다. 이번 선정은 2-8(c)에서 결정되었다.")

    add_para(doc, "9-5. GRIN1 구조 선정(report/GRIN1_structure_selection.md).", bold=True)
    add_para(doc, "GRIN1(UniProt Q05586)은 인간 X-ray LBD/절편 구조와 이종 NMDA 수용체 채널 차단제 복합체를 확인했지만, 필수 조건 2-1(인간), 2-2(메만틴 또는 동일 작용기전 채널 차단제), 2-4(X-ray)를 동시에 만족하는 구조가 없었다. 따라서 현 단계 판정은 '조건 충족 구조 없음'이며, cryo-EM 또는 이종 구조를 primary로 승격하지 않았다. near-miss로 X-ray 채널 차단제 MK-801 결합 Xenopus laevis GluN1/GluN2B 구조 5UN1(2-1 탈락) 및 4TLM(2-1 생물종 탈락, X-ray 3.77 Å, R-free 0.292(depositor)/0.297(DCC)), 메만틴 결합 Rattus norvegicus cryo-EM 7SAD(2-1, 2-4 탈락), ketamine/PCP 구조 7SAC/7SAB(2-1, 2-4 탈락)가 있다. 조건을 완화해 억지로 고르지 않은 것이 기준 설계가 작동한 증거다. 판정에 사용한 실험 방법·생물종·해상도·리간드 정체의 출처는 각 RCSB structure summary page다.")

    # ===== 10. 결과 해석 그림 =====
    add_heading_styled(doc, "10. 결과 해석 그림", level=1)
    add_para(doc, "아래 그림은 상위 후보의 구조와 상위 6개 후보의 Bemis-Murcko scaffold 강조 그림이다.")
    add_figure(doc, "experiment/stage6/analysis/top_structures.png",
        "도킹 상위 8개 후보의 2D 구조. 각 패널은 후보 ID와 점수표(affinity, CNN pose score, 예측 pIC50)를 함께 보여준다.")
    add_figure(doc, "experiment/stage6/analysis/top6_scaffold.png",
        "상위 6개 후보의 구조와 Bemis-Murcko scaffold 강조. scaffold는 분자의 골격(고리 체계와 곁사슬 연결 골격)으로, Bemis-Murcko 규칙에 따라 추출했다.")

    # ===== 11. 한계 =====
    add_heading_styled(doc, "11. 한계", level=1)
    add_para(doc, "11-1. 도킹과 모델 한계.")
    add_para(doc, "도킹 점수(affinity, CNN pose score)는 실험 결합력이 아니다. 순위용으로만 썼다.")
    add_para(doc, "재도킹 RMSD 0.247 Å은 자세를 재현했다는 뜻이지, 후보가 결합한다는 뜻이 아니다.")
    add_para(doc, "단일 수용체 구조(4EY7 사슬 A)의 고정 자세를 썼다. 단백질 유연성·물 분자·이온화 상태는 반영하지 않았다.")
    add_para(doc, "후보마다 3D 좌표 1개(ETKDG+MMFF)에서 출발했다.")
    add_para(doc, "염 제거로 일부 후보의 전하 상태가 원 배포 형태와 다르다.")
    add_para(doc, "예측 pIC50과 도킹 점수의 순위상관이 음수(−0.4110)다. 활성 모델이 적용 범위 밖에서 외삽했을 가능성을 함께 적는다. ChEMBL220 IC50 학습 데이터 5,675개에 큐반/프리즈만 계열 폴리시클릭 케이지가 거의 없어, 이런 골격을 가진 후보(예: CHEMBL1970416 pIC50 11.36)의 예측값은 일반화 성능이 아니라 외삽일 가능성이 높다.")
    add_para(doc, "최종 후보는 실험 검증 대상 목록일 뿐이다.")
    add_para(doc, "11-2. 타깃 선정 근거 한계.")
    add_para(doc, "타깃 선정의 Open Targets 근거는 임상 선례와 문헌에 한정되며, 만발성 알츠하이머병 하위 용어로 좁히면 연관 점수가 매우 낮다(ACHE late-onset globalScore 0.0085). 유전 근거는 없다. GRIN1은 Open Targets globalScore가 더 높지만(0.7004) 필수 조건(참조 약물 공결정 + X-ray)을 동시에 만족하는 구조가 없어 진행하지 않았다.")

    # ===== 12. 부록 =====
    add_heading_styled(doc, "12. 부록", level=1)
    add_para(doc, "12-1. 최종 후보 상위 10개 ID 표(top_candidates.csv).", bold=True)
    top_rows = read_csv_rows("experiment/stage6/analysis/top_candidates.csv")
    headers = top_rows[0]
    id_idx = headers.index("id")
    aff_idx = headers.index("affinity_kcal_mol")
    cnn_idx = headers.index("cnn_pose_score")
    pred_idx = headers.index("pred_pic50")
    rank_idx = headers.index("final_rank")
    add_table(doc,
        ["순위", "ID", "affinity (kcal/mol)", "CNN pose score", "예측 pIC50"],
        [[r[rank_idx], r[id_idx], r[aff_idx], r[cnn_idx], r[pred_idx]] for r in top_rows[1:]]
    )
    doc.add_paragraph()

    add_para(doc, "12-2. 재현 방법 요약.", bold=True)
    add_para(doc, "1단계: experiment/01_structure_selection/ 경로의 스크립트로 AChE 후보 PDB 구조 비교·선정(4EY7 확정). 2단계: experiment/02_structure_selection/ 경로에서 GRIN1 구조 선정(조건 충족 구조 없음). 3~5단계: experiment/stage{3,4,5}/의 run_config.json·모델 파일·후보 CSV로 예측·필터링. 6단계: experiment/stage6/run_config.json으로 리간드 준비, results/run_config_redock.json으로 재도킹 검증, results/run_config_main.json으로 본 도킹(2작업자), bench/bench_report.json으로 병렬화 비교, analysis/summary.json 규칙으로 최종 후보 선정. 도킹 컨테이너 이미지 gnina/gnina(gnina v1.3.3 master:6fe1ce2, Built Jun 30 2026), 플랫폼 linux/amd64, Apple Silicon에서 에뮬레이션 실행.")

    add_para(doc, "12-3. 근거 파일 표(상대경로 · 읽은 행/키 · SHA-256 앞 12자).", bold=True)
    add_table(doc,
        ["상대경로", "읽은 행/키", "SHA-256 앞 12자"],
        [
            ["experiment/stage1/stage_counts.csv", "S0·S0b·S1·S2·S3 행 (화합물_수, 고유_골격_수)", sha256_prefix(f"{ROOT}/experiment/stage1/stage_counts.csv")],
            ["experiment/stage2/stage_counts.csv", "마지막 행 (예측 logS >= -4.0 유지)", sha256_prefix(f"{ROOT}/experiment/stage2/stage_counts.csv")],
            ["experiment/stage3/stage_counts.csv", "마지막 행 (ADMET 규칙 통과)", sha256_prefix(f"{ROOT}/experiment/stage3/stage_counts.csv")],
            ["experiment/stage4/stage_counts.csv", "마지막 행 (예측 pIC50 >= 6.0 유지)", sha256_prefix(f"{ROOT}/experiment/stage4/stage_counts.csv")],
            ["experiment/stage5/stage_counts.csv", "pIC50 >= 7.0·골격당 대표 1개·상위 100개 행", sha256_prefix(f"{ROOT}/experiment/stage5/stage_counts.csv")],
            ["experiment/stage6/status_summary.csv", "prepared·TOTAL 행", sha256_prefix(f"{ROOT}/experiment/stage6/status_summary.csv")],
            ["experiment/stage6/results/docking_main.csv", "status별 행 수 (docked 100, 기타 0)", sha256_prefix(f"{ROOT}/experiment/stage6/results/docking_main.csv")],
            ["experiment/stage6/analysis/top_candidates.csv", "상위 행 id 열 (4543454·3465039·4996283)", sha256_prefix(f"{ROOT}/experiment/stage6/analysis/top_candidates.csv")],
            ["experiment/stage6/analysis/summary.json", "final_selection_rule·distribution·rank_correlation", sha256_prefix(f"{ROOT}/experiment/stage6/analysis/summary.json")],
            ["experiment/stage6/results/run_config_main.json", "elapsed_total_sec·workers·gnina.version", sha256_prefix(f"{ROOT}/experiment/stage6/results/run_config_main.json")],
            ["experiment/stage6/results/run_config_redock.json", "redock.rmsd_angstrom=0.247", sha256_prefix(f"{ROOT}/experiment/stage6/results/run_config_redock.json")],
            ["experiment/stage6/bench/bench_report.json", "speedup_serial_over_parallel·agreement", sha256_prefix(f"{ROOT}/experiment/stage6/bench/bench_report.json")],
            ["experiment/stage6/run_config.json", "box·salt_handling·counts·limits", sha256_prefix(f"{ROOT}/experiment/stage6/run_config.json")],
            ["experiment/stage3/model_card_admet.json", "decision_endpoints (5 endpoint)", sha256_prefix(f"{ROOT}/experiment/stage3/model_card_admet.json")],
            ["experiment/stage3/run_config.json", "decision_rules (임계값)", sha256_prefix(f"{ROOT}/experiment/stage3/run_config.json")],
            ["experiment/stage2/run_config.json", "model_summary·decision_rule·confidence", sha256_prefix(f"{ROOT}/experiment/stage2/run_config.json")],
            ["experiment/stage2/train_report.json", "evaluation.mae_mean=0.698", sha256_prefix(f"{ROOT}/experiment/stage2/train_report.json")],
            ["experiment/stage4/run_config.json", "model_summary·decision_rule·confidence", sha256_prefix(f"{ROOT}/experiment/stage4/run_config.json")],
            ["experiment/stage4/train_report.json", "evaluation.MAE·R2·Spearman", sha256_prefix(f"{ROOT}/experiment/stage4/train_report.json")],
            ["experiment/structures/opentargets_ache.json", "Alzheimer disease 행 globalScore·clinicalPrecedence·europepmc, late-onset 행", sha256_prefix(f"{ROOT}/experiment/structures/opentargets_ache.json")],
            ["experiment/structures/opentargets_grin1.json", "Alzheimer disease 행 globalScore·clinicalPrecedence·europepmc·crisprScreen", sha256_prefix(f"{ROOT}/experiment/structures/opentargets_grin1.json")],
            ["experiment/structures/pdb_report_ache.json", "4EY7·6O4W 해상도·R-free·E20 좌표", sha256_prefix(f"{ROOT}/experiment/structures/pdb_report_ache.json")],
            ["report/stage6_docking_decisions.md", "6단계 염 처리·실패·환경·검증", sha256_prefix(f"{ROOT}/report/stage6_docking_decisions.md")],
            ["report/change_log.md", "커밋 이력 수정 경과", sha256_prefix(f"{ROOT}/report/change_log.md")],
            ["report/ACHE_tie_resolution.md", "1·2단계 구조 선정 설계 오류·재실행", sha256_prefix(f"{ROOT}/report/ACHE_tie_resolution.md")],
            ["report/GRIN1_structure_selection.md", "GRIN1 조건 충족 구조 없음·near-miss", sha256_prefix(f"{ROOT}/report/GRIN1_structure_selection.md")],
            ["next_steps.md", "동률 기준 수정(해상도 0.05 Å, R-free 0.002)", sha256_prefix(f"{ROOT}/next_steps.md")],
        ]
    )
    doc.add_paragraph()

    # 저장
    out = f"{ROOT}/report/final.docx"
    doc.save(out)
    print(f"Saved {out}")

if __name__ == "__main__":
    main()
