#!/usr/bin/env python3
"""
screen_stage1.py — 실행 확인 (1단계): 물성/골격 기반 후보군 축소

파이프라인 (교수님 자료 순서와 동일):
    전체 라이브러리
      -> [S1] ID 기반 고정 규칙 (무작위 표본을 재현 가능하게 구현)
      -> [S2] Lipinski Ro5 위반 <= 1
      -> [S3] Bemis-Murcko 골격별 그룹화 -> 그룹당 대표 N개만

핵심 설계
  * 모든 "무작위"는 화합물 ID의 SHA-256 해시로 대체했습니다.
    난수 시드가 없어도 몇 번 돌려도 같은 결과가 나오고, OS/파이썬 버전이
    달라도 동일합니다. (파이썬 내장 hash()는 실행마다 값이 바뀌므로 안 씀)
  * 모든 입력 화합물은 정확히 하나의 최종 status를 받습니다.
    따라서 status 집계의 합 == 전체 입력 수 이고, 단계별 감소량과
    status 집계가 산술적으로 항상 일치합니다.
  * 그룹당 대표 수를 줄이는 방식이므로, 예시 숫자(512->453->442)에
    맞추는 하드코딩이 전혀 없습니다. 데이터 크기에 따라 결과 수가 결정됩니다.

출력 (--outdir)
    audit.csv            입력 화합물 전체 1행씩 — 물성, 골격, 최종 status
    stage_counts.csv     단계별 후보 수 (보고서 표용)
    status_summary.csv   status 집계
    scaffold_groups.csv  골격별 그룹 크기 / 채택된 대표 수
    candidates_final.csv 최종 후보군 (다음 단계 입력)

사용 예
    python screen_stage1.py --input ~/dl-final/data/chembl_library.csv \
                            --outdir ~/dl-final/experiment/stage1

필요 패키지: rdkit, pandas
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

try:
    from rdkit import Chem, RDLogger
    from rdkit.Chem import Crippen, Descriptors, Lipinski
    from rdkit.Chem.Scaffolds import MurckoScaffold
except ImportError:  # pragma: no cover
    sys.exit(
        "RDKit을 찾을 수 없습니다. 먼저 설치하세요:\n"
        "  conda install -c conda-forge rdkit\n"
        "  (또는) pip install rdkit"
    )

# --------------------------------------------------------------------------
# Lipinski's Rule of Five — 위반 개수를 세는 4개 기준
# --------------------------------------------------------------------------
RO5_RULES = (
    ("mw", 500.0),  # 분자량 <= 500
    ("logp", 5.0),  # cLogP  <= 5
    ("hbd", 5),  # 수소결합 공여체 <= 5
    ("hba", 10),  # 수소결합 수용체 <= 10
)

ACYCLIC_LABEL = "<acyclic>"  # 고리가 없어 Murcko 골격이 빈 화합물용 라벨

SMILES_COL_CANDIDATES = (
    "canonical_smiles",
    "smiles",
    "SMILES",
    "Smiles",
    "structure",
)
ID_COL_CANDIDATES = (
    "molecule_chembl_id",
    "chembl_id",
    "compound_id",
    "ID",
    "id",
    "name",
)


# --------------------------------------------------------------------------
# ID 기반 고정 규칙
# --------------------------------------------------------------------------
def id_score(compound_id: str) -> float:
    """화합물 ID -> [0, 1) 구간의 고정된 점수.

    같은 ID는 언제 어디서 돌려도 같은 점수를 받으므로, 이 점수로
    (1) 표본 추출과 (2) 골격 그룹 내 대표 선택을 모두 재현 가능하게 만든다.
    """
    digest = hashlib.sha256(str(compound_id).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


# --------------------------------------------------------------------------
# 1패스: 물성 + 골격 계산 (워커 프로세스에서 실행)
# --------------------------------------------------------------------------
def _init_worker() -> None:
    RDLogger.DisableLog("rdApp.*")  # SMILES 파싱 경고 억제


def compute_chunk(payload: list[tuple[str, str]]) -> list[tuple]:
    """(id, smiles) 목록 -> 계산 결과 행 목록."""
    out: list[tuple] = []
    for cid, smi in payload:
        # smi != smi -> pandas의 NaN (빈 셀) 검출
        if smi is None or smi != smi or not str(smi).strip():
            smi = "" if (smi is None or smi != smi) else smi
            out.append((cid, smi, "missing_smiles", None, None, None, None, None, None, ""))
            continue

        mol = Chem.MolFromSmiles(str(smi))
        if mol is None:
            out.append((cid, smi, "invalid_smiles", None, None, None, None, None, None, ""))
            continue

        mw = Descriptors.MolWt(mol)
        logp = Crippen.MolLogP(mol)
        hbd = Lipinski.NumHDonors(mol)
        hba = Lipinski.NumHAcceptors(mol)
        tpsa = Descriptors.TPSA(mol)

        viol = 0
        if mw > RO5_RULES[0][1]:
            viol += 1
        if logp > RO5_RULES[1][1]:
            viol += 1
        if hbd > RO5_RULES[2][1]:
            viol += 1
        if hba > RO5_RULES[3][1]:
            viol += 1

        try:
            scaffold = MurckoScaffold.MurckoScaffoldSmiles(mol=mol)
        except Exception:
            scaffold = ""
        if not scaffold:
            scaffold = ACYCLIC_LABEL

        out.append(
            (
                cid,
                smi,
                "ok",
                round(mw, 3),
                round(logp, 3),
                hbd,
                hba,
                round(tpsa, 2),
                viol,
                scaffold,
            )
        )
    return out


PASS1_COLS = [
    "id",
    "smiles",
    "parse_status",
    "mw",
    "logp",
    "hbd",
    "hba",
    "tpsa",
    "ro5_violations",
    "scaffold",
]


# --------------------------------------------------------------------------
# 입력 처리
# --------------------------------------------------------------------------
def sniff_sep(path: Path) -> str:
    """첫 줄을 실제로 읽어 구분자를 추정 (확장자가 .txt 여도 동작)."""
    opener = gzip.open if path.suffix == ".gz" else open
    try:
        with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
            line = fh.readline()
    except OSError:
        return ","
    counts = {"\t": line.count("\t"), ",": line.count(","), " ": line.count(" ")}
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] > 0 else ","


def looks_like_header(path: Path, sep: str) -> bool:
    """첫 줄이 헤더인지 판정: 필드가 SMILES/ID 열 이름과 겹치면 헤더로 본다."""
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        first = fh.readline().rstrip("\n").split(sep)
    known = {c.lower() for c in SMILES_COL_CANDIDATES + ID_COL_CANDIDATES}
    return any(f.strip().strip('"').lower() in known for f in first)


def pick_column(available: list[str], candidates: tuple[str, ...], kind: str) -> str:
    lowered = {c.lower(): c for c in available}
    for cand in candidates:
        if cand in available:
            return cand
        if cand.lower() in lowered:
            return lowered[cand.lower()]
    sys.exit(
        f"{kind} 열을 자동으로 찾지 못했습니다.\n"
        f"  파일의 열: {available}\n"
        f"  --{kind}-col 옵션으로 직접 지정하세요."
    )


def run_pass1(args, outdir: Path) -> Path:
    """전체 라이브러리를 스트리밍하며 물성/골격을 계산해 중간 파일로 저장."""
    inter = outdir / "pass1_descriptors.csv"
    meta_path = outdir / "pass1_meta.json"
    src_probe = Path(args.input).expanduser()
    fingerprint = {
        "input": str(src_probe.resolve()),
        "size": src_probe.stat().st_size if src_probe.exists() else None,
    }

    if inter.exists() and args.resume:
        # 중간 파일이 "다른 입력 파일"로 만들어진 것이면 재사용하면 안 된다.
        prev = None
        if meta_path.exists():
            try:
                prev = json.loads(meta_path.read_text())
            except (OSError, ValueError):
                prev = None
        if prev == fingerprint:
            print(f"[pass1] 기존 결과 재사용: {inter}")
            return inter
        print(
            "[pass1] 경고: 중간 파일이 다른 입력으로 만들어졌습니다 "
            f"(기록={prev.get('input') if prev else '없음'}). 다시 계산합니다."
        )

    src = Path(args.input).expanduser()
    sep = args.sep or sniff_sep(src)

    if args.no_header:
        has_header = False
    else:
        has_header = looks_like_header(src, sep)

    print(f"[pass1] 입력={src}")
    print(f"[pass1] 구분자={sep!r}  헤더={'있음' if has_header else '없음'}")

    if has_header:
        cols = list(pd.read_csv(src, sep=sep, nrows=0).columns)
        smiles_col = args.smiles_col or pick_column(
            cols, SMILES_COL_CANDIDATES, "smiles"
        )
        id_col = args.id_col or pick_column(cols, ID_COL_CANDIDATES, "id")
        print(f"[pass1] id 열='{id_col}'  smiles 열='{smiles_col}'")
        reader = pd.read_csv(
            src,
            sep=sep,
            usecols=[id_col, smiles_col],
            chunksize=args.chunksize,
            dtype=str,
        )
    else:
        # 헤더가 없으면 열 위치로 지정 (기본: 0=ID, 1=SMILES)
        id_col, smiles_col = args.id_idx, args.smiles_idx
        print(f"[pass1] id 열=#{id_col}  smiles 열=#{smiles_col} (위치 기준)")
        reader = pd.read_csv(
            src,
            sep=sep,
            header=None,
            usecols=[id_col, smiles_col],
            chunksize=args.chunksize,
            dtype=str,
        )

    tmp = inter.with_suffix(".partial")
    n_done = 0
    t0 = time.time()
    first = True

    with mp.Pool(processes=args.jobs, initializer=_init_worker) as pool, open(
        tmp, "w", newline="", encoding="utf-8"
    ) as fh:
        for chunk in reader:
            pairs = list(
                zip(
                    chunk[id_col].fillna("").tolist(),
                    chunk[smiles_col].fillna("").tolist(),
                )
            )
            # 청크를 워커 수만큼 쪼개 병렬 계산
            step = max(1, len(pairs) // (args.jobs * 4) + 1)
            batches = [pairs[i : i + step] for i in range(0, len(pairs), step)]
            rows: list[tuple] = []
            for part in pool.imap(compute_chunk, batches):
                rows.extend(part)

            pd.DataFrame(rows, columns=PASS1_COLS).to_csv(
                fh, index=False, header=first
            )
            first = False
            n_done += len(rows)
            rate = n_done / max(1e-9, time.time() - t0)
            print(
                f"[pass1] {n_done:,}개 처리  ({rate:,.0f}/초)",
                flush=True,
            )

    tmp.replace(inter)
    meta_path.write_text(json.dumps(fingerprint, ensure_ascii=False))
    print(f"[pass1] 완료: {n_done:,}개 -> {inter}")
    return inter


# --------------------------------------------------------------------------
# 2패스: 단계별 필터링 + 골격별 대표 선택
# --------------------------------------------------------------------------
def run_pass2(args, outdir: Path, inter: Path) -> None:
    df = pd.read_csv(
        inter,
        dtype={"id": str, "smiles": str, "parse_status": str, "scaffold": str},
    )
    df["scaffold"] = df["scaffold"].fillna("")
    n_input = len(df)

    # 재현 가능한 고정 점수
    n_dup = int(df["id"].duplicated().sum())
    if n_dup:
        print(f"[pass2] 경고: 중복 ID {n_dup:,}개 발견 "
              "(같은 ID는 같은 점수를 받습니다)")

    print(f"[pass2] {n_input:,}행 로드 완료, 단계별 필터링 시작", flush=True)
    df["id_score"] = df["id"].map(id_score)

    # ---- S1: ID 기반 고정 규칙 (무작위 표본의 재현 가능 버전) ----
    df["pass_id_rule"] = df["id_score"] < args.sample_frac

    # ---- S2: Ro5 위반 <= 1 ----
    df["pass_ro5"] = (
        df["parse_status"].eq("ok")
        & df["ro5_violations"].notna()
        & (df["ro5_violations"] <= args.max_ro5_violations)
    )

    # ---- S3: 골격별 그룹화 -> 그룹당 대표 N개 ----
    eligible = df[df["pass_id_rule"] & df["pass_ro5"]].copy()
    if args.drop_acyclic:
        eligible = eligible[eligible["scaffold"] != ACYCLIC_LABEL]

    # 그룹 내 대표 선택 규칙 (교수님 자료 10장: "예: 위반 수 적은 순 -> ID순")
    if args.rep_rule == "violations-then-id":
        sort_keys = ["scaffold", "ro5_violations", "id"]
    else:  # id-hash
        sort_keys = ["scaffold", "id_score", "id"]
    eligible = eligible.sort_values(sort_keys, kind="mergesort")
    eligible["rank_in_scaffold"] = eligible.groupby("scaffold").cumcount()
    eligible["is_representative"] = eligible["rank_in_scaffold"] < args.per_scaffold

    # 대표 여부를 원본 df에 반영. eligible은 df의 부분집합이라 인덱스로
    # 정렬 대입하면 되고, 중복 ID가 있어도 행이 불어나지 않는다.
    df["is_representative"] = False
    df["rank_in_scaffold"] = pd.NA
    df.loc[eligible.index, "is_representative"] = eligible["is_representative"]
    df.loc[eligible.index, "rank_in_scaffold"] = eligible["rank_in_scaffold"]
    df["is_representative"] = df["is_representative"].astype(bool)

    # ---- 최종 status: 화합물 1개 = status 1개 ----
    # 290만 행에서 apply(axis=1)은 수십 분 걸리므로 np.select로 벡터화.
    # 조건 순서가 곧 우선순위다 (앞의 조건이 먼저 적용됨).
    if args.drop_acyclic:
        acyclic_out = df["scaffold"].eq(ACYCLIC_LABEL).to_numpy()
    else:
        acyclic_out = np.zeros(len(df), dtype=bool)

    df["status"] = np.select(
        [
            df["parse_status"].ne("ok").to_numpy(),
            (~df["pass_id_rule"]).to_numpy(),
            (~df["pass_ro5"]).to_numpy(),
            acyclic_out,
            (~df["is_representative"]).to_numpy(),
        ],
        [
            df["parse_status"].to_numpy(),
            "dropped_id_rule",
            "dropped_ro5",
            "dropped_acyclic",
            "dropped_scaffold_redundant",
        ],
        default="selected",
    )

    # ---- 단계별 후보 수 ----
    n_parsed = int(df["parse_status"].eq("ok").sum())
    n_s1 = int((df["parse_status"].eq("ok") & df["pass_id_rule"]).sum())
    n_s2 = int((df["pass_id_rule"] & df["pass_ro5"]).sum())
    n_s3 = int(df["is_representative"].sum())

    n_scaffolds_s2 = eligible["scaffold"].nunique()
    n_scaffolds_s3 = (
        eligible.loc[eligible["is_representative"], "scaffold"].nunique()
    )

    stages = pd.DataFrame(
        [
            ("S0", "입력 전체", n_input, "", ""),
            ("S0b", "SMILES 파싱 성공", n_parsed, n_parsed - n_input, ""),
            (
                "S1",
                f"ID 기반 고정 규칙 (frac={args.sample_frac})",
                n_s1,
                n_s1 - n_parsed,
                "",
            ),
            (
                "S2",
                f"Ro5 위반 <= {args.max_ro5_violations}",
                n_s2,
                n_s2 - n_s1,
                n_scaffolds_s2,
            ),
            (
                "S3",
                f"골격별 대표 최대 {args.per_scaffold}개",
                n_s3,
                n_s3 - n_s2,
                n_scaffolds_s3,
            ),
        ],
        columns=["stage", "설명", "화합물_수", "증감", "고유_골격_수"],
    )

    status_summary = (
        df["status"].value_counts().rename_axis("status").reset_index(name="count")
    )
    status_summary["비율(%)"] = (status_summary["count"] / n_input * 100).round(3)

    groups = (
        eligible.groupby("scaffold")
        .agg(
            그룹_크기=("id", "size"),
            채택된_대표_수=("is_representative", "sum"),
        )
        .reset_index()
        .sort_values(["그룹_크기", "scaffold"], ascending=[False, True])
    )

    audit_cols = [
        "id",
        "smiles",
        "parse_status",
        "mw",
        "logp",
        "hbd",
        "hba",
        "tpsa",
        "ro5_violations",
        "scaffold",
        "id_score",
        "pass_id_rule",
        "pass_ro5",
        "rank_in_scaffold",
        "is_representative",
        "status",
    ]
    if args.audit_no_smiles:
        audit_cols = [c for c in audit_cols if c != "smiles"]
    audit = df[audit_cols]
    final = df[df["status"].eq("selected")][audit_cols]

    # ---- 저장 ----
    suffix = ".csv.gz" if args.gzip_audit else ".csv"
    audit_path = outdir / f"audit{suffix}"
    rule_text = {
        "violations-then-id": "골격 그룹 내 Ro5 위반 수 적은 순 -> ID 사전순",
        "id-hash": "골격 그룹 내 sha256(ID) 점수 오름차순",
    }[args.rep_rule]
    (outdir / "run_config.json").write_text(
        json.dumps(
            {
                "input": str(Path(args.input).expanduser().resolve()),
                "실행시각": time.strftime("%Y-%m-%d %H:%M:%S"),
                "표본_규칙": f"sha256(ID) 정규화 점수 < {args.sample_frac}",
                "Ro5_허용_위반수": args.max_ro5_violations,
                "Ro5_기준": "MW<=500, Crippen logP<=5, HBD<=5, HBA<=10",
                "골격_정의": "Bemis-Murcko (RDKit MurckoScaffoldSmiles)",
                "골격당_대표_수": args.per_scaffold,
                "대표_선택_규칙": rule_text,
                "고리없음_처리": "제외" if args.drop_acyclic else f"{ACYCLIC_LABEL} 한 그룹으로 유지",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    audit.to_csv(audit_path, index=False)
    stages.to_csv(outdir / "stage_counts.csv", index=False)
    status_summary.to_csv(outdir / "status_summary.csv", index=False)
    groups.to_csv(outdir / "scaffold_groups.csv", index=False)
    final.to_csv(outdir / "candidates_final.csv", index=False)

    # ---- 콘솔 리포트 ----
    print("\n" + "=" * 68)
    print("단계별 후보 수")
    print("=" * 68)
    print(stages.to_string(index=False))
    print("\n" + "=" * 68)
    print("status 집계")
    print("=" * 68)
    print(status_summary.to_string(index=False))
    total_check = int(status_summary["count"].sum())
    print(f"\n검증: status 합계 {total_check:,} == 입력 {n_input:,} -> "
          f"{'OK' if total_check == n_input else '불일치!'}")
    if len(groups):
        print(f"\n골격 그룹: {len(groups):,}개 "
              f"(최대 그룹 크기 {int(groups['그룹_크기'].max()):,})")
        print(f"평균 그룹 크기: {groups['그룹_크기'].mean():.2f}")
    print(f"\n출력 디렉터리: {outdir}")
    for p in sorted(outdir.glob("*.csv*")):
        print(f"  {p.name}  ({p.stat().st_size / 1_048_576:.1f} MB)")


# --------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(
        description="Ro5 + Murcko 골격 기반 후보군 축소 (1단계 실행 확인)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    ap.add_argument("--input", required=True, help="화합물 라이브러리 (csv/tsv/gz)")
    ap.add_argument("--outdir", default="stage1_out", help="출력 디렉터리")
    ap.add_argument("--smiles-col", default=None, help="SMILES 열 이름 (기본: 자동 탐지)")
    ap.add_argument("--id-col", default=None, help="ID 열 이름 (기본: 자동 탐지)")
    ap.add_argument("--sep", default=None, help="구분자 (기본: 첫 줄을 읽어 자동 감지)")
    ap.add_argument(
        "--no-header",
        action="store_true",
        help="첫 줄이 헤더가 아니라 데이터임을 강제 (기본: 자동 판정)",
    )
    ap.add_argument("--id-idx", type=int, default=0, help="헤더 없을 때 ID 열 위치")
    ap.add_argument(
        "--smiles-idx", type=int, default=1, help="헤더 없을 때 SMILES 열 위치"
    )
    ap.add_argument(
        "--sample-frac",
        type=float,
        default=1.0,
        help="ID 기반 고정 규칙으로 남길 비율. 1.0이면 전체 유지",
    )
    ap.add_argument(
        "--max-ro5-violations", type=int, default=1, help="허용 Ro5 위반 수"
    )
    ap.add_argument(
        "--per-scaffold", type=int, default=3, help="골격 그룹당 남길 대표 화합물 수"
    )
    ap.add_argument(
        "--rep-rule",
        choices=["violations-then-id", "id-hash"],
        default="violations-then-id",
        help="골격 그룹 내 대표 선택 규칙 (기본: Ro5 위반 수 적은 순 -> ID순)",
    )
    ap.add_argument(
        "--drop-acyclic",
        action="store_true",
        help="고리가 없어 골격이 비는 화합물을 제외 (기본: 하나의 그룹으로 묶어 유지)",
    )
    ap.add_argument("--chunksize", type=int, default=50_000, help="읽기 청크 크기")
    ap.add_argument(
        "--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1), help="워커 수"
    )
    ap.add_argument(
        "--resume", action="store_true", help="중간 파일이 있으면 1패스를 건너뜀"
    )
    ap.add_argument(
        "--gzip-audit", action="store_true", help="audit을 .csv.gz로 저장 (용량 절약)"
    )
    ap.add_argument(
        "--audit-no-smiles",
        action="store_true",
        help="audit에서 smiles 열을 빼서 용량/메모리를 줄임",
    )
    args = ap.parse_args()

    if not 0 < args.sample_frac <= 1.0:
        sys.exit("--sample-frac 은 0 초과 1.0 이하여야 합니다.")
    if args.per_scaffold < 1:
        sys.exit("--per-scaffold 은 1 이상이어야 합니다.")

    outdir = Path(args.outdir).expanduser()
    outdir.mkdir(parents=True, exist_ok=True)

    inter = run_pass1(args, outdir)
    run_pass2(args, outdir, inter)


if __name__ == "__main__":
    mp.freeze_support()
    main()
