#!/usr/bin/env python3
"""
6단계 · 도킹 결과 분석과 최종 후보 선정 (자료 18·24·29장)

입력 : stage6/results/docking_main.csv   (도킹 결과)
       stage6/results/docking_redock.csv (E20 재도킹 = 기준선)
       stage5/docking_set.csv            (예측 pIC50)
       stage6/prep_status.csv            (염 제거 기록)
수행 : ① ID 로 합치고 수가 맞는지 검산
       ② affinity · CNN pose score 분포와 도네페질(E20) 기준선 대조
       ③ 지표끼리의 순위상관 (동점은 평균 순위로 처리한 스피어만)
          - affinity vs CNN pose score  : 두 지표가 다른 것을 보는 값 (자료 18장)
          - 예측 pIC50 vs 도킹 점수      : 활성 모델과 도킹이 일치하는지
       ④ 최종 후보 = 두 지표의 순위합 상위 (규칙을 기록한다)
       ⑤ 보고서용 그림: 산점도 2개 · 분포 1개 · 상위 후보 구조 그림
출력 : stage6/analysis/{merged.csv, top_candidates.csv, summary.json,
                        scatter_affinity_cnn.png, scatter_pic50_cnn.png,
                        hist_affinity.png, top_structures.png}

검산 : 도킹 결과 수 == 입력 후보 수, 조인 실패 0 (불일치 시 exit 1)
재현성 : 난수 없음. 정렬·순위 규칙만으로 결정된다.

실행 (conda 파이썬 · RDKit · matplotlib):
  python3 experiment/analyze_docking.py
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone

# E20(도네페질) 재도킹 기준선이 없을 때 쓰는 값은 두지 않는다. 파일에서 읽는다.
TOP_N = 10


def load_csv(path):
    if not os.path.exists(path):
        raise SystemExit(f"[중단] 파일이 없습니다: {path}")
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def ranks(values):
    """작을수록 1위. 동점은 평균 순위."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def spearman(a, b):
    """동점을 평균 순위로 처리한 순위상관. scipy 없이 계산한다."""
    n = len(a)
    if n < 3:
        return None
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((ra[i] - ma) * (rb[i] - mb) for i in range(n))
    da = sum((r - ma) ** 2 for r in ra) ** 0.5
    db = sum((r - mb) ** 2 for r in rb) ** 0.5
    return round(num / (da * db), 3) if da and db else None


def median(v):
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def pick_korean_font(matplotlib):
    from matplotlib import font_manager
    have = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("AppleSDGothicNeo", "Apple SD Gothic Neo", "AppleGothic",
                 "Malgun Gothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR"):
        if name in have:
            return name
    return None


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage6", default=f"{home}/dl-final/experiment/stage6")
    ap.add_argument("--docking-set", default=f"{home}/dl-final/experiment/stage5/docking_set.csv")
    ap.add_argument("--label", default="main")
    ap.add_argument("--top-n", type=int, default=TOP_N)
    ap.add_argument("--no-figures", action="store_true")
    args = ap.parse_args()

    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    stage6 = os.path.abspath(os.path.expanduser(args.stage6))
    outdir = os.path.join(stage6, "analysis")
    os.makedirs(outdir, exist_ok=True)

    dock = load_csv(os.path.join(stage6, "results", f"docking_{args.label}.csv"))
    dset = {r["id"]: r for r in load_csv(os.path.expanduser(args.docking_set))}
    prep = {r["id"]: r for r in load_csv(os.path.join(stage6, "prep_status.csv"))}

    # ---------- 기준선: E20 재도킹 ----------
    redock_path = os.path.join(stage6, "results", "docking_redock.csv")
    baseline = None
    if os.path.exists(redock_path):
        rr = [r for r in load_csv(redock_path) if r["status"] == "docked"]
        if rr:
            cfg_path = os.path.join(stage6, "results", "run_config_redock.json")
            rmsd = None
            if os.path.exists(cfg_path):
                with open(cfg_path, encoding="utf-8") as fh:
                    rmsd = ((json.load(fh).get("redock") or {}).get("rmsd_angstrom"))
            baseline = {"id": rr[0]["id"], "affinity": float(rr[0]["affinity_kcal_mol"]),
                        "cnn_pose_score": float(rr[0]["cnn_pose_score"]),
                        "redock_rmsd_angstrom": rmsd,
                        "note": "공결정 리간드 E20(도네페질)을 같은 조건으로 재도킹한 값"}
    if baseline is None:
        print("[경고] E20 재도킹 결과가 없어 기준선 없이 분석합니다 (dock_run.py --redock).",
              file=sys.stderr)

    # ---------- ① 합치고 검산 ----------
    ok = [r for r in dock if r["status"] == "docked"]
    fail = [r for r in dock if r["status"] != "docked"]
    merged, missing = [], []
    for r in ok:
        src = dset.get(r["id"])
        if src is None:
            missing.append(r["id"])
            continue
        merged.append({
            "id": r["id"],
            "pred_pic50": float(src["pred_pic50"]),
            "affinity_kcal_mol": float(r["affinity_kcal_mol"]),
            "cnn_pose_score": float(r["cnn_pose_score"]),
            "cnn_affinity": float(r["cnn_affinity"]) if r["cnn_affinity"] else "",
            "smiles_docked": (prep.get(r["id"], {}) or {}).get("smiles_docked", src["smiles"]),
            "salt_removed": (prep.get(r["id"], {}) or {}).get("salt_removed", ""),
            "scaffold": src.get("scaffold", ""),
            "elapsed_sec": float(r["elapsed_sec"]) if r["elapsed_sec"] else "",
            "pose_file": r["pose_file"],
        })

    problems = []
    if missing:
        problems.append(f"docking_set.csv 에서 찾지 못한 ID {len(missing)}개: {missing[:5]}")
    if len(dock) != len(dset):
        problems.append(f"도킹 결과 {len(dock)}개 != 도킹 대상 {len(dset)}개")
    if len(merged) + len(fail) + len(missing) != len(dock):
        problems.append("합계가 맞지 않습니다")
    print(f"[입력] 도킹 결과 {len(dock)}개 (성공 {len(ok)} · 실패 {len(fail)}) · "
          f"예측값 조인 {len(merged)}개")

    # ---------- ③ 순위상관 ----------
    aff = [r["affinity_kcal_mol"] for r in merged]
    cnn = [r["cnn_pose_score"] for r in merged]
    pic = [r["pred_pic50"] for r in merged]
    # 방향을 맞춘다: affinity 는 낮을수록, CNN·pIC50 은 높을수록 선호
    corr = {
        "affinity_vs_cnn_pose": spearman([-a for a in aff], cnn),
        "pred_pic50_vs_affinity": spearman(pic, [-a for a in aff]),
        "pred_pic50_vs_cnn_pose": spearman(pic, cnn),
        "note": "선호 방향을 맞춘 뒤의 스피어만. +1 이면 두 지표가 같은 순서, 0 이면 무관, "
                "음수면 서로 반대 방향.",
    }

    # ---------- ④ 최종 후보: 두 지표의 순위합 ----------
    r_aff = ranks(aff)                       # affinity 낮을수록 1위
    r_cnn = ranks([-c for c in cnn])         # CNN 높을수록 1위
    for i, r in enumerate(merged):
        r["rank_affinity"] = r_aff[i]
        r["rank_cnn_pose"] = r_cnn[i]
        r["rank_sum"] = r_aff[i] + r_cnn[i]
        r["better_than_e20_affinity"] = bool(baseline and r["affinity_kcal_mol"] < baseline["affinity"])
        r["better_than_e20_cnn"] = bool(baseline and r["cnn_pose_score"] > baseline["cnn_pose_score"])
    merged.sort(key=lambda r: (r["rank_sum"], r["affinity_kcal_mol"], r["id"]))
    for i, r in enumerate(merged, 1):
        r["final_rank"] = i
    top = merged[:args.top_n]

    cols = ["final_rank", "id", "rank_sum", "rank_affinity", "rank_cnn_pose",
            "affinity_kcal_mol", "cnn_pose_score", "cnn_affinity", "pred_pic50",
            "better_than_e20_affinity", "better_than_e20_cnn", "salt_removed",
            "scaffold", "smiles_docked", "elapsed_sec", "pose_file"]
    for path, rows in ((os.path.join(outdir, "merged.csv"), merged),
                       (os.path.join(outdir, "top_candidates.csv"), top)):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)

    # ---------- ⑤ 그림 ----------
    figures = {}
    if not args.no_figures and merged:
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            font = pick_korean_font(matplotlib)
            if font:
                matplotlib.rcParams["font.family"] = font
                matplotlib.rcParams["axes.unicode_minus"] = False
                L = {"aff": "affinity (kcal/mol) · 낮을수록 선호",
                     "cnn": "CNN pose score · 높을수록 선호",
                     "pic": "예측 pIC50 (chemprop)",
                     "s1": f"후보 {len(merged)}개 · 두 지표는 다르다",
                     "s2": "활성 모델 예측 vs 도킹 자세 점수",
                     "s3": "affinity 분포", "cnt": "후보 수", "e20": "도네페질(E20) 재도킹"}
            else:
                print("[경고] 한글 폰트를 찾지 못해 영어 라벨로 그립니다.", file=sys.stderr)
                L = {"aff": "affinity (kcal/mol, lower is better)",
                     "cnn": "CNN pose score (higher is better)",
                     "pic": "predicted pIC50 (chemprop)",
                     "s1": f"{len(merged)} ligands - two different metrics",
                     "s2": "activity model vs docking pose score",
                     "s3": "affinity distribution", "cnt": "count", "e20": "donepezil (E20) redock"}

            def scatter(x, y, xl, yl, title, name, bx=None, by=None):
                fig, ax = plt.subplots(figsize=(5.2, 4), dpi=200)
                ax.scatter(x, y, s=18, alpha=0.75, color="#3b6ea5", edgecolor="none")
                if bx is not None:
                    ax.axvline(bx, color="#c0392b", lw=1, ls="--")
                if by is not None:
                    ax.axhline(by, color="#c0392b", lw=1, ls="--")
                if bx is not None and by is not None:
                    ax.scatter([bx], [by], marker="*", s=180, color="#c0392b", zorder=5)
                    ax.annotate(L["e20"], (bx, by), textcoords="offset points",
                                xytext=(10, -4), fontsize=8, color="#c0392b", zorder=6)
                elif by is not None:
                    ax.annotate(L["e20"], (max(x), by), textcoords="offset points",
                                xytext=(-4, 5), ha="right", fontsize=8, color="#c0392b")
                ax.set_xlabel(xl)
                ax.set_ylabel(yl)
                ax.set_title(title, fontsize=11)
                ax.spines[["top", "right"]].set_visible(False)
                fig.tight_layout()
                path = os.path.join(outdir, name)
                fig.savefig(path)
                plt.close(fig)
                figures[name] = path
                return path

            scatter(aff, cnn, L["aff"], L["cnn"],
                    f"{L['s1']}  (스피어만 {corr['affinity_vs_cnn_pose']})"
                    if font else f"{L['s1']} (spearman {corr['affinity_vs_cnn_pose']})",
                    "scatter_affinity_cnn.png",
                    baseline["affinity"] if baseline else None,
                    baseline["cnn_pose_score"] if baseline else None)
            scatter(pic, cnn, L["pic"], L["cnn"],
                    f"{L['s2']}  (스피어만 {corr['pred_pic50_vs_cnn_pose']})"
                    if font else f"{L['s2']} (spearman {corr['pred_pic50_vs_cnn_pose']})",
                    "scatter_pic50_cnn.png", None,
                    baseline["cnn_pose_score"] if baseline else None)

            fig, ax = plt.subplots(figsize=(5.2, 3.4), dpi=200)
            ax.hist(aff, bins=16, color="#8a8f98", edgecolor="white")
            if baseline:
                ax.axvline(baseline["affinity"], color="#c0392b", lw=1.2, ls="--",
                           label=f"{L['e20']} {baseline['affinity']}")
                ax.legend(fontsize=8, frameon=False)
            ax.set_xlabel(L["aff"])
            ax.set_ylabel(L["cnt"])
            ax.set_title(L["s3"], fontsize=11)
            ax.spines[["top", "right"]].set_visible(False)
            fig.tight_layout()
            fig.savefig(os.path.join(outdir, "hist_affinity.png"))
            plt.close(fig)
            figures["hist_affinity.png"] = os.path.join(outdir, "hist_affinity.png")
        except Exception as exc:                               # noqa: BLE001
            print(f"[경고] 그림 생성 실패 ({exc}). 숫자는 CSV 에 있습니다.", file=sys.stderr)

        # 상위 후보 구조 그림 (자료 11장 방식)
        try:
            from rdkit import Chem, RDLogger
            from rdkit.Chem import Draw
            RDLogger.DisableLog("rdApp.*")
            mols, legends = [], []
            for r in top[:min(8, len(top))]:
                m = Chem.MolFromSmiles(r["smiles_docked"])
                if m is None:
                    continue
                mols.append(m)
                legends.append(f"{r['id']}\naff {r['affinity_kcal_mol']} · CNN {r['cnn_pose_score']}")
            if mols:
                img = Draw.MolsToGridImage(mols, molsPerRow=4, subImgSize=(300, 260),
                                           legends=legends, returnPNG=False)
                path = os.path.join(outdir, "top_structures.png")
                img.save(path)
                figures["top_structures.png"] = path
        except Exception as exc:                               # noqa: BLE001
            print(f"[경고] 구조 그림 생성 실패 ({exc}).", file=sys.stderr)

    # ---------- 기록 ----------
    summary = {
        "stage": "6 · 도킹 결과 분석과 최종 후보 선정 (자료 18·24·29장)",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "n_docking_targets": len(dset),
        "n_docked": len(ok),
        "n_failed": len(fail),
        "failed_ids": [r["id"] for r in fail],
        "baseline_e20": baseline,
        "distribution": {
            "affinity_kcal_mol": {"min": min(aff), "median": median(aff), "max": max(aff)},
            "cnn_pose_score": {"min": min(cnn), "median": median(cnn), "max": max(cnn)},
            "pred_pic50": {"min": min(pic), "median": median(pic), "max": max(pic)},
        } if merged else None,
        "vs_baseline": {
            "n_better_affinity_than_e20": sum(1 for r in merged if r["better_than_e20_affinity"]),
            "n_better_cnn_than_e20": sum(1 for r in merged if r["better_than_e20_cnn"]),
            "ids_better_cnn_than_e20": [r["id"] for r in merged if r["better_than_e20_cnn"]],
        } if baseline else None,
        "rank_correlation": corr,
        "final_selection_rule": {
            "rule": "affinity 순위(낮을수록 1위) + CNN pose score 순위(높을수록 1위) 의 합이 작은 순 "
                    "→ 동점이면 affinity 낮은 순 → ID 사전순",
            "reason": "두 지표는 방향과 의미가 다르다(자료 18장). 한쪽만 쓰면 다른 쪽이 나쁜 후보가 "
                      "상위로 올라오므로 두 순위의 합으로 합의를 본다.",
            "top_n": args.top_n,
            "top_ids": [r["id"] for r in top],
        },
        "limits": [
            "affinity 와 CNN pose score 는 실험 결합력이 아니다. 순위를 매기는 용도로만 썼다.",
            "도킹은 단일 수용체 구조(4EY7 사슬 A)의 고정 자세를 쓴다. 단백질 유연성·물 분자·"
            "이온화 상태는 반영하지 않았다.",
            "후보는 분자당 1개의 3D 좌표(ETKDG+MMFF)에서 출발했다. 여러 conformer 를 쓰면 "
            "점수가 달라질 수 있다.",
            "예측 pIC50 과 도킹 점수의 순위상관이 낮거나 음수라면, 두 모델 중 하나가 적용 범위 "
            "밖의 후보를 상위로 올렸을 가능성을 함께 보고해야 한다.",
            "최종 후보는 실험 검증 대상 목록일 뿐, 활성·안전성이 확인된 것이 아니다.",
        ],
        "verification": {"problems": problems},
        "outputs": {"merged": os.path.join(outdir, "merged.csv"),
                    "top_candidates": os.path.join(outdir, "top_candidates.csv"),
                    "figures": figures},
    }
    with open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)

    # ---------- 화면 출력 ----------
    print()
    if baseline:
        print(f"[기준선] E20 재도킹  affinity {baseline['affinity']} · "
              f"CNN {baseline['cnn_pose_score']} · RMSD {baseline['redock_rmsd_angstrom']} Å")
    print(f"[분포]   affinity  중앙값 {median(aff):.2f}  범위 {min(aff)} ~ {max(aff)}")
    print(f"         CNN pose  중앙값 {median(cnn):.3f}  범위 {min(cnn)} ~ {max(cnn)}")
    if baseline:
        print(f"[기준선 대비] affinity 가 E20 보다 낮은 후보 "
              f"{summary['vs_baseline']['n_better_affinity_than_e20']}개 · "
              f"CNN 이 더 높은 후보 {summary['vs_baseline']['n_better_cnn_than_e20']}개")
    print(f"[순위상관] affinity vs CNN {corr['affinity_vs_cnn_pose']} · "
          f"pIC50 vs affinity {corr['pred_pic50_vs_affinity']} · "
          f"pIC50 vs CNN {corr['pred_pic50_vs_cnn_pose']}")
    print(f"\n최종 후보 상위 {len(top)} (순위합 규칙)")
    print(f"  {'순위':<4}{'ID':<17}{'순위합':>7}{'affinity':>10}{'CNN':>9}{'pIC50':>8}")
    for r in top:
        print(f"  {r['final_rank']:<4}{r['id']:<17}{r['rank_sum']:>7.1f}"
              f"{r['affinity_kcal_mol']:>10.2f}{r['cnn_pose_score']:>9.4f}{r['pred_pic50']:>8.2f}")
    print(f"\n[저장] {outdir}/merged.csv · top_candidates.csv · summary.json")
    for name in figures:
        print(f"[저장] {outdir}/{name}")

    if problems:
        print("\n[검산 실패]", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        sys.exit(1)
    print("\n[검산 통과] 도킹 결과 수 == 도킹 대상 수 · 조인 실패 0")


if __name__ == "__main__":
    main()
