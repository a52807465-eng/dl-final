#!/usr/bin/env python3
"""
6단계 · 직렬 vs 2작업자 비교 (자료 19·20장)

수행
  ① 분리 : prepared 후보 12개를 고르고, 같은 12개를 두 방식으로 돌린다.
           수용체·포켓·설정·후보별 시드는 모두 같다. 출력 파일명에는 후보 ID 가 들어간다.
  ② 비교 : 전체 경과시간 · 컨테이너 메모리 최대치 · 실패 수를 적는다.
  ③ 통과 조건 : 12개 입력 == 성공 ID + 실패 ID, 중복 0,
               같은 후보의 affinity 가 허용 오차 안에서 일치.
               속도만 빨라진 것은 성공이 아니다.

두 번의 도킹은 dock_run.py 를 그대로 호출한다 (같은 코드 경로 → 공정한 비교).

출력 : stage6/bench/{ids_12.txt, summary.csv, bench_report.json, parallel_elapsed.png}
       stage6/results/docking_bench_serial.csv, docking_bench_parallel2.csv

실행
  python3 experiment/bench_parallel.py                 # 12개, 직렬 → 2작업자
  python3 experiment/bench_parallel.py --n 12 --workers 2 --tolerance 0.1
"""

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone


def load_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def load_json(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def pick_korean_font(matplotlib):
    """한글이 □ 로 깨지지 않게 시스템에 있는 한글 폰트를 고른다."""
    from matplotlib import font_manager
    have = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("AppleSDGothicNeo", "Apple SD Gothic Neo", "AppleGothic",
                 "Malgun Gothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR"):
        if name in have:
            return name
    return None


def draw_figure(report_rows, ids, fig_path, args):
    """직렬 vs 병렬 경과시간 막대그래프 (보고서용)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        font = pick_korean_font(matplotlib)
        if font:
            matplotlib.rcParams["font.family"] = font
            matplotlib.rcParams["axes.unicode_minus"] = False
            labels = [r["title"] for r in report_rows]
            ylab = "전체 경과시간 (초)"
            title = f"후보 {len(ids)}개 도킹 · 직렬 vs 병렬"
        else:
            print("[경고] 한글 폰트를 찾지 못해 영어 라벨로 그립니다.", file=sys.stderr)
            labels = ["serial (1 worker)" if r["workers"] == 1
                      else f"parallel ({r['workers']} workers)" for r in report_rows]
            ylab = "wall-clock time (s)"
            title = f"{len(ids)} ligands · serial vs parallel"

        vals = [r["wall_clock_sec"] for r in report_rows]
        fig, ax = plt.subplots(figsize=(5, 3.4), dpi=200)
        bars = ax.bar(labels, vals, color=["#8a8f98", "#3b6ea5"])
        ax.set_ylabel(ylab)
        ax.set_title(title)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.0f}s", ha="center", va="bottom")
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fig.savefig(fig_path)
        print(f"[저장] {fig_path}")
    except Exception as exc:                                   # noqa: BLE001
        print(f"[경고] 그림을 만들지 못했습니다 ({exc}). 숫자는 summary.csv 에 있습니다.",
              file=sys.stderr)


def fmt(sec):
    return f"{int(sec // 60)}분 {sec % 60:.0f}초" if sec >= 60 else f"{sec:.0f}초"


def main():
    home = os.path.expanduser("~")
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage6", default=f"{home}/dl-final/experiment/stage6")
    ap.add_argument("--dock-run", default=os.path.join(here, "dock_run.py"))
    ap.add_argument("--n", type=int, default=12, help="비교에 쓸 후보 수")
    ap.add_argument("--workers", type=int, default=2, help="병렬 쪽 작업자 수")
    ap.add_argument("--tolerance", type=float, default=0.1,
                    help="같은 후보 affinity 허용 오차 (kcal/mol)")
    ap.add_argument("--timeout", type=int, default=1800, help="후보 1개당 초")
    ap.add_argument("--exhaustiveness", type=int, default=8)
    ap.add_argument("--cpu", type=int, default=1, help="컨테이너 1개가 쓰는 CPU 수")
    ap.add_argument("--skip-serial", action="store_true", help="직렬 결과를 재사용한다")
    ap.add_argument("--no-figure", action="store_true")
    ap.add_argument("--figure-only", action="store_true",
                    help="도킹을 다시 돌리지 않고 bench_report.json 의 숫자로 그림만 다시 그린다")
    args = ap.parse_args()

    stage6 = os.path.abspath(os.path.expanduser(args.stage6))
    bench = os.path.join(stage6, "bench")
    os.makedirs(bench, exist_ok=True)
    dock_run = os.path.expanduser(args.dock_run)
    if not os.path.exists(dock_run):
        raise SystemExit(f"[중단] dock_run.py 를 찾을 수 없습니다: {dock_run}")

    if args.figure_only:
        rep = load_json(os.path.join(bench, "bench_report.json"))
        rows = rep.get("runs") or []
        if len(rows) < 2:
            raise SystemExit("[중단] bench_report.json 에 비교할 실행 기록이 없습니다. 먼저 비교를 돌리세요.")
        ids = rep.get("candidate_ids") or []
        draw_figure(rows, ids, os.path.join(bench, "parallel_elapsed.png"), args)
        return

    # ---------- ① 분리: 같은 12개 ----------
    prep = load_csv(os.path.join(stage6, "prep_status.csv"))
    if not prep:
        raise SystemExit(f"[중단] {stage6}/prep_status.csv 가 없습니다. prep_docking.py 를 먼저 실행하세요.")
    prepared = sorted(r["id"] for r in prep if r["status"] == "prepared")
    if len(prepared) < args.n:
        raise SystemExit(f"[중단] prepared 후보가 {len(prepared)}개뿐입니다 (필요 {args.n}개).")
    ids = prepared[:args.n]                       # ID 사전순 앞에서부터 (난수 없음)
    ids_file = os.path.join(bench, f"ids_{args.n}.txt")
    with open(ids_file, "w", encoding="utf-8") as fh:
        fh.write(f"# 비교용 후보 {args.n}개 · 규칙: prep_status.csv 의 prepared 를 ID 사전순 정렬 후 앞에서부터\n")
        fh.write("\n".join(ids) + "\n")
    print(f"[분리] 후보 {len(ids)}개 · {ids_file}")
    print(f"       같은 수용체·포켓·상자·설정 · 후보별 같은 시드 (prep 의 etkdg_seed)")

    common = ["--stage6", stage6, "--ids-file", ids_file, "--timeout", str(args.timeout),
              "--exhaustiveness", str(args.exhaustiveness), "--cpu", str(args.cpu)]
    runs = []
    if not args.skip_serial:
        runs.append(("bench_serial", 1, "직렬 · 1작업자"))
    runs.append((f"bench_parallel{args.workers}", args.workers, f"병렬 · {args.workers}작업자"))

    started = datetime.now(timezone.utc).isoformat()
    measured = {}
    for label, workers, title in runs:
        print(f"\n===== {title} =====")
        t0 = time.time()
        p = subprocess.run([sys.executable, dock_run, *common,
                            "--label", label, "--workers", str(workers)])
        wall = round(time.time() - t0, 1)
        measured[label] = {"workers": workers, "title": title, "exit_code": p.returncode,
                           "wall_clock_sec": wall}
        print(f"[{title}] 경과 {fmt(wall)} · 종료코드 {p.returncode}")

    # ---------- ② 비교 ----------
    report_rows, results = [], {}
    for label, info in measured.items():
        rows = load_csv(os.path.join(stage6, "results", f"docking_{label}.csv"))
        cfg = load_json(os.path.join(stage6, "results", f"run_config_{label}.json"))
        ok = [r for r in rows if r["status"] == "docked"]
        fail = [r for r in rows if r["status"] != "docked"]
        results[label] = {r["id"]: r for r in rows}
        mem = (cfg.get("memory") or {}).get("max_container_memory_mib")
        per_worker = sorted({r["worker"] for r in rows})
        info.update({
            "n_input": len(ids), "n_docked": len(ok), "n_failed": len(fail),
            "failed_ids": [r["id"] for r in fail],
            "gnina_wall_clock_sec": cfg.get("elapsed_total_sec"),
            "max_container_memory_mib": mem,
            "max_concurrent_containers": (cfg.get("memory") or {}).get("max_concurrent_containers"),
            "per_ligand_sec_median": (cfg.get("timing") or {}).get("per_ligand_sec_median"),
            "worker_ids": per_worker,
            "worker_split": {w: sorted(r["id"] for r in rows if r["worker"] == w) for w in per_worker},
            "id_set_ok": set(r["id"] for r in rows) == set(ids),
            "no_duplicate_ids": len(rows) == len(set(r["id"] for r in rows)),
        })
        report_rows.append(info)

    problems = []
    for label, info in measured.items():
        if not info["id_set_ok"]:
            problems.append(f"{label}: 입력 12개 ID 집합과 결과 ID 집합이 다르다")
        if not info["no_duplicate_ids"]:
            problems.append(f"{label}: 결과에 중복 ID 가 있다")
        if info["n_docked"] + info["n_failed"] != len(ids):
            problems.append(f"{label}: 성공 {info['n_docked']} + 실패 {info['n_failed']} != 입력 {len(ids)}")

    # 예측값 일치 (속도만 빨라진 것은 성공이 아니다)
    agreement = None
    if len(results) == 2:
        a_label, b_label = list(results)
        diffs = []
        for cid in ids:
            ra, rb = results[a_label].get(cid), results[b_label].get(cid)
            if not ra or not rb or ra["status"] != "docked" or rb["status"] != "docked":
                continue
            d = abs(float(ra["affinity_kcal_mol"]) - float(rb["affinity_kcal_mol"]))
            dc = abs(float(ra["cnn_pose_score"]) - float(rb["cnn_pose_score"]))
            diffs.append({"id": cid, "affinity_diff": round(d, 4), "cnn_diff": round(dc, 4),
                          f"affinity_{a_label}": float(ra["affinity_kcal_mol"]),
                          f"affinity_{b_label}": float(rb["affinity_kcal_mol"])})
        worst = max(diffs, key=lambda r: r["affinity_diff"]) if diffs else None
        over = [d["id"] for d in diffs if d["affinity_diff"] > args.tolerance]
        agreement = {
            "compared_labels": [a_label, b_label], "n_compared": len(diffs),
            "tolerance_kcal_mol": args.tolerance,
            "max_affinity_diff": worst["affinity_diff"] if worst else None,
            "worst_id": worst["id"] if worst else None,
            "ids_over_tolerance": over, "within_tolerance": not over,
            "per_id": diffs,
        }
        if over:
            problems.append(f"affinity 가 허용 오차 {args.tolerance} 를 넘은 후보 {len(over)}개: "
                            f"{', '.join(over[:5])} → 병렬화를 적용하면 안 된다")
        if len(diffs) < len(ids):
            problems.append(f"두 방식 모두 성공한 후보가 {len(diffs)}개뿐이다 (입력 {len(ids)}개). "
                            f"실패 원인을 먼저 보라")

    speedup = None
    if len(report_rows) == 2:
        s = next((r for r in report_rows if r["workers"] == 1), None)
        p = next((r for r in report_rows if r["workers"] != 1), None)
        if s and p and p["wall_clock_sec"]:
            speedup = round(s["wall_clock_sec"] / p["wall_clock_sec"], 2)

    # ---------- 저장 ----------
    cols = ["title", "workers", "n_input", "n_docked", "n_failed", "wall_clock_sec",
            "per_ligand_sec_median", "max_container_memory_mib", "max_concurrent_containers",
            "id_set_ok", "no_duplicate_ids", "exit_code"]
    summary_path = os.path.join(bench, "summary.csv")
    with open(summary_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in report_rows:
            w.writerow(r)

    report = {
        "stage": "6 · 병렬화 적용 판단 (자료 19·20장)",
        "started_utc": started,
        "n_candidates": len(ids),
        "candidate_ids": ids,
        "selection_rule": "prep_status.csv 의 prepared 를 ID 사전순 정렬 후 앞에서부터 (난수 없음)",
        "fixed_across_runs": ["수용체", "포켓·탐색 상자", "exhaustiveness·num_modes",
                              "후보별 시드(etkdg_seed)", "컨테이너당 CPU"],
        "runs": report_rows,
        "speedup_serial_over_parallel": speedup,
        "agreement": agreement,
        "pass_conditions": {
            "input_equals_success_plus_failure": all(r["n_docked"] + r["n_failed"] == len(ids)
                                                     for r in report_rows),
            "no_duplicates": all(r["no_duplicate_ids"] for r in report_rows),
            "predictions_within_tolerance": (agreement or {}).get("within_tolerance"),
        },
        "verification": {"problems": problems},
        "notes": [
            "이상적인 2작업자 가속은 2배지만, 준비·파일 저장·자원 경쟁 때문에 실제로는 더 걸린다.",
            "GPU 가 이미 바쁘면 작업자를 늘리지 말고 배치 크기를 조정한다 (자료 20장).",
            "Apple Silicon 에서는 amd64 GNINA 가 에뮬레이션으로 돌아 CPU 경쟁이 가속을 크게 깎는다.",
            "속도만 빨라진 것은 성공이 아니다. ID 집합과 예측값이 먼저 맞아야 한다.",
        ],
        "outputs": {"summary": summary_path, "ids_file": ids_file},
    }
    report_path = os.path.join(bench, "bench_report.json")
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    # 보고서용 그림 (선택)
    if not args.no_figure and len(report_rows) >= 2:
        draw_figure(report_rows, ids, os.path.join(bench, "parallel_elapsed.png"), args)

    print("\n===== 비교 =====")
    for r in report_rows:
        print(f"  {r['title']:<16} 경과 {fmt(r['wall_clock_sec']):<12} "
              f"성공 {r['n_docked']:>2} 실패 {r['n_failed']:>2} "
              f"메모리 최대 {r['max_container_memory_mib'] or '-'} MiB "
              f"동시 컨테이너 {r['max_concurrent_containers'] or '-'}")
    if speedup:
        print(f"  가속 {speedup}배 (이상적으로는 {args.workers}배)")
    if agreement:
        print(f"  예측값 일치: {agreement['n_compared']}개 비교 · affinity 최대 차이 "
              f"{agreement['max_affinity_diff']} kcal/mol (허용 {args.tolerance})")
    for r in report_rows:
        for w, wids in (r["worker_split"] or {}).items():
            print(f"  {r['title']} · worker {w}: {len(wids)}개")
    print(f"\n[저장] {summary_path}")
    print(f"[저장] {report_path}")

    if problems:
        print("\n[판단] 병렬화를 그대로 적용하면 안 된다", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        sys.exit(1)
    print("\n[통과] 입력 12개 = 성공 + 실패 · 중복 0 · 예측값 허용 오차 안 → 병렬화 적용 가능")


if __name__ == "__main__":
    main()
