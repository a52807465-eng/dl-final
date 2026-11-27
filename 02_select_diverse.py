#!/usr/bin/env python3
"""
Ro5 통과 집합 -> scaffold 다양성 기반 후보 선별

scaffold별로 QED가 가장 높은 1개를 대표로 뽑고, scaffold 다양성 순으로 N개를 남긴다.
도킹에 넣을 수 있는 규모(수백~수천 개)로 줄이는 단계.

사용법:
    python 02_select_diverse.py druglike.csv candidates.csv -n 512
    python 02_select_diverse.py druglike.csv candidates.csv -n 512 --min-qed 0.6
"""
import argparse

import pandas as pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("infile")
    ap.add_argument("outfile")
    ap.add_argument("-n", "--num", type=int, default=512, help="선별할 후보 수")
    ap.add_argument("--min-qed", type=float, default=0.0,
                    help="QED 하한 (0.5 이상이면 경구 약물 유사)")
    ap.add_argument("--per-scaffold", type=int, default=1,
                    help="scaffold당 최대 대표 수")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    df = pd.read_csv(args.infile)
    print(f"입력: {len(df):,}개")

    df = df[df["qed"] >= args.min_qed]
    print(f"QED >= {args.min_qed}: {len(df):,}개")

    # scaffold가 빈 문자열인 것(비고리형)은 자기 자신을 scaffold로 둔다
    df["scaffold"] = df["scaffold"].fillna("").replace("", pd.NA)
    df["scaffold"] = df["scaffold"].fillna(df["smiles"])

    n_scaffolds = df["scaffold"].nunique()
    print(f"고유 scaffold: {n_scaffolds:,}개")

    # scaffold별 QED 상위 대표 추출
    df = df.sort_values("qed", ascending=False)
    reps = df.groupby("scaffold", sort=False).head(args.per_scaffold)
    print(f"scaffold 대표: {len(reps):,}개")

    if len(reps) > args.num:
        # QED 상위만 뽑으면 특정 화학종에 쏠리므로, 대표 집합에서 무작위 추출
        selected = reps.sample(n=args.num, random_state=args.seed)
    else:
        selected = reps
        print(f"경고: 대표가 {len(reps):,}개뿐이어서 요청한 {args.num:,}개보다 적습니다.")

    selected = selected.sort_values("qed", ascending=False)
    selected.to_csv(args.outfile, index=False)

    print(f"\n선별: {len(selected):,}개 -> {args.outfile}")
    print("\n선별 집합 요약:")
    print(selected[["mw", "logp", "hbd", "hba", "tpsa", "rotb", "qed"]]
          .describe().round(2).to_string())


if __name__ == "__main__":
    main()
