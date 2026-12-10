#!/usr/bin/env python3
"""
6단계 · GNINA 도킹 실행 (자료 17·18·19장)

세 가지 방식으로 쓴다.
  ① 재도킹 검증 (17장)   : --redock
       공결정 리간드 E20 을 같은 상자에 다시 도킹해 알려진 자세가 재현되는지 RMSD 로 확인.
  ② 본 도킹 (18장)       : --ids-from-prep           (prep 이 성공한 후보 전부)
  ③ 병렬 비교용 부분 실행 : --ids-file <파일> --workers N --label <이름>

규칙 (공통)
  - 후보 1개당 docker 컨테이너 1개, 출력 파일명에 후보 ID.
  - worker 별로 다른 CSV 에 기록한 뒤 ID 로 합친다 (19장).
  - 입력 ID 집합 == 성공 ID + 실패 ID, 중복 0 을 검산한다. 불일치면 exit 1.
  - GNINA 시드는 난수가 아니라 prep 이 기록한 etkdg_seed 를 그대로 쓴다
    (같은 후보는 직렬·병렬에서 같은 시드 → 20장 통과 조건).
  - 실패는 삼키지 않는다. 종료코드·stderr·타임아웃을 ID별로 남긴다.

대표 자세 규칙 (18장)
  CNN pose score 최대 → 동점이면 affinity(kcal/mol) 최소.
  두 지표는 방향이 반대다. affinity 는 낮을수록, CNN pose score 는 높을수록 선호.

실행 예
  python3 experiment/dock_run.py --redock
  python3 experiment/dock_run.py --ids-from-prep --workers 2 --label main
"""

import argparse
import csv
import glob
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

DONEPEZIL_SMILES = "O=C1c2cc(OC)c(OC)cc2CC1CC1CCN(Cc2ccccc2)CC1"
RESULT_COLS = ["id", "status", "affinity_kcal_mol", "cnn_pose_score", "cnn_affinity",
               "n_modes", "pose_rank", "seed", "elapsed_sec", "worker", "exit_code",
               "pose_file", "log_file", "error"]
# gnina 표의 데이터 줄:  mode  affinity  intramol  CNNpose  CNNaffinity
MODE_RE = re.compile(r"^\s*(\d+)\s+(-?\d+\.?\d*)\s+(-?\d+\.?\d*)\s+(-?\d+\.?\d*)\s+(-?\d+\.?\d*)\s*$")


def log(msg, err=False):
    print(msg, file=sys.stderr if err else sys.stdout, flush=True)


def parse_modes(text):
    """gnina stdout 에서 (mode, affinity, intramol, cnn_pose, cnn_affinity) 목록을 뽑는다."""
    modes = []
    for line in text.splitlines():
        m = MODE_RE.match(line)
        if m:
            modes.append((int(m.group(1)), float(m.group(2)), float(m.group(3)),
                          float(m.group(4)), float(m.group(5))))
    return modes


def pick_representative(modes):
    """대표 자세: CNN pose score 최대 → 동점이면 affinity 최소."""
    return sorted(modes, key=lambda r: (-r[3], r[1]))[0]


class MemorySampler(threading.Thread):
    """docker stats 를 주기적으로 읽어 컨테이너 메모리 최대치를 기록한다 (19·20장 비교용)."""

    UNITS = {"b": 1, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3,
             "kb": 1000, "mb": 1000 ** 2, "gb": 1000 ** 3}

    def __init__(self, prefix, interval=3.0):
        super().__init__(daemon=True)
        self.prefix, self.interval = prefix, interval
        self.max_bytes, self.max_concurrent, self.samples = 0, 0, 0
        self._stop = threading.Event()
        self.available = shutil.which("docker") is not None

    def _to_bytes(self, token):
        m = re.match(r"([\d.]+)\s*([A-Za-z]+)", token.strip())
        if not m:
            return 0
        return int(float(m.group(1)) * self.UNITS.get(m.group(2).lower(), 1))

    def run(self):
        if not self.available:
            return
        while not self._stop.is_set():
            try:
                p = subprocess.run(
                    ["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}"],
                    capture_output=True, text=True, timeout=20)
                total, live = 0, 0
                for line in p.stdout.splitlines():
                    if "\t" not in line:
                        continue
                    name, mem = line.split("\t", 1)
                    if not name.startswith(self.prefix):
                        continue
                    live += 1
                    total += self._to_bytes(mem.split("/")[0])
                if live:
                    self.samples += 1
                    self.max_bytes = max(self.max_bytes, total)
                    self.max_concurrent = max(self.max_concurrent, live)
            except Exception:                                  # noqa: BLE001
                pass                                            # 측정 실패는 도킹을 막지 않는다
            self._stop.wait(self.interval)

    def stop(self):
        self._stop.set()
        self.join(timeout=10)

    def summary(self):
        return {
            "docker_stats_available": self.available,
            "samples": self.samples,
            "max_container_memory_bytes": self.max_bytes,
            "max_container_memory_mib": round(self.max_bytes / 1024 ** 2, 1) if self.max_bytes else None,
            "max_concurrent_containers": self.max_concurrent,
            "note": "docker stats 표본값이다. 표본 주기보다 짧은 최고점은 놓칠 수 있다.",
        }


def dock_one(cid, lig_rel, ctx, worker):
    """후보 1개를 도킹한다. 반환: RESULT_COLS 딕셔너리."""
    stage6, box, image = ctx["stage6"], ctx["box"], ctx["image"]
    pose_rel = f"poses/{ctx['label']}/{cid}_out.sdf.gz"
    log_path = os.path.join(stage6, "logs", ctx["label"], f"{cid}.log")
    os.makedirs(os.path.dirname(os.path.join(stage6, pose_rel)), exist_ok=True)
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    seed = ctx["seeds"].get(cid, 0)

    row = {c: "" for c in RESULT_COLS}
    row.update({"id": cid, "seed": seed, "worker": worker,
                "pose_file": pose_rel, "log_file": os.path.relpath(log_path, stage6)})

    if not os.path.exists(os.path.join(stage6, lig_rel)):
        row.update({"status": "failed_missing_ligand", "elapsed_sec": 0,
                    "error": f"리간드 파일이 없습니다: {lig_rel}"})
        return row

    cmd = [
        "docker", "run", "--rm", "--name", f"{ctx['prefix']}{cid}",
        *(["--platform", "linux/amd64"] if ctx["platform"] else []),
        "-v", f"{stage6}:/work", image, "gnina",
        "-r", f"/work/{ctx['receptor_rel']}",
        "-l", f"/work/{lig_rel}",
        "-o", f"/work/{pose_rel}",
        "--center_x", str(box["center"]["x"]), "--center_y", str(box["center"]["y"]),
        "--center_z", str(box["center"]["z"]),
        "--size_x", str(box["size"]["x"]), "--size_y", str(box["size"]["y"]),
        "--size_z", str(box["size"]["z"]),
        "--seed", str(seed), "--cpu", str(ctx["cpu"]),
        "--exhaustiveness", str(ctx["exhaustiveness"]), "--num_modes", str(ctx["num_modes"]),
        *ctx["extra"],
    ]

    t0 = time.time()
    attempts, p = [], None
    for attempt, extra in enumerate(([], ["--no_gpu"]) if ctx["gpu_retry"] else ([],)):
        run_cmd = cmd + extra
        try:
            p = subprocess.run(run_cmd, capture_output=True, text=True, timeout=ctx["timeout"])
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", f"{ctx['prefix']}{cid}"],
                           capture_output=True, text=True)
            row.update({"status": "failed_timeout", "exit_code": "", "elapsed_sec": round(time.time() - t0, 1),
                        "error": f"{ctx['timeout']}초 안에 끝나지 않았습니다 (--timeout 조정)"})
            with open(log_path, "w", encoding="utf-8") as fh:
                fh.write(" ".join(run_cmd) + "\n\n[타임아웃]\n")
            return row
        attempts.append({"extra": extra, "returncode": p.returncode})
        if p.returncode == 0:
            break
        if not re.search(r"gpu|cuda|nvidia", (p.stderr or "") + (p.stdout or ""), re.I):
            break
        if attempt == 0:
            log(f"  [{cid}] GPU 관련 오류 → --no_gpu 로 1회 재시도", err=True)

    elapsed = round(time.time() - t0, 1)
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write(" ".join(cmd) + "\n")
        fh.write(f"attempts: {json.dumps(attempts, ensure_ascii=False)}\n\n")
        fh.write("=== stdout ===\n" + (p.stdout or "") + "\n=== stderr ===\n" + (p.stderr or ""))

    row["exit_code"] = p.returncode
    row["elapsed_sec"] = elapsed
    if p.returncode != 0:
        tail = (p.stderr or p.stdout or "").strip().splitlines()
        row.update({"status": "failed_docker",
                    "error": (tail[-1][:300] if tail else "출력이 없습니다")})
        return row

    modes = parse_modes(p.stdout or "")
    if not modes:
        row.update({"status": "failed_no_score", "error": "stdout 에서 점수 표를 찾지 못했습니다 (로그 확인)"})
        return row
    rank, aff, _intra, cnn_pose, cnn_aff = pick_representative(modes)
    row.update({"status": "docked", "affinity_kcal_mol": aff, "cnn_pose_score": cnn_pose,
                "cnn_affinity": cnn_aff, "n_modes": len(modes), "pose_rank": rank})
    return row


def write_rows(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=RESULT_COLS)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def load_rows(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def redock_rmsd(stage6, pose_rel, crystal_pdb):
    """재도킹 자세와 결정 구조 자세의 RMSD (대칭 고려, 수소 제외)."""
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    from rdkit import Chem, RDLogger
    from rdkit.Chem import AllChem, rdMolAlign
    RDLogger.DisableLog("rdApp.*")

    ref = Chem.MolFromPDBFile(crystal_pdb, removeHs=True, sanitize=False)
    if ref is None:
        return None, f"결정 구조 리간드를 읽지 못했습니다: {crystal_pdb}"
    template = Chem.MolFromSmiles(DONEPEZIL_SMILES)
    try:
        ref = AllChem.AssignBondOrdersFromTemplate(template, ref)
    except Exception as exc:                                   # noqa: BLE001
        return None, f"결합 차수 지정 실패(도네페질 템플릿): {exc}"

    path = os.path.join(stage6, pose_rel)
    opener = gzip.open if path.endswith(".gz") else open
    try:
        with opener(path, "rb") as fh:
            poses = [m for m in Chem.ForwardSDMolSupplier(fh, removeHs=True) if m is not None]
    except Exception as exc:                                   # noqa: BLE001
        return None, f"도킹 자세 파일을 읽지 못했습니다: {exc}"
    if not poses:
        return None, "도킹 자세 파일이 비어 있습니다"

    best = None
    for i, pose in enumerate(poses, 1):
        try:
            rms = rdMolAlign.GetBestRMS(Chem.RemoveHs(pose), ref)
        except Exception as exc:                               # noqa: BLE001
            return None, f"RMSD 계산 실패: {exc}"
        if best is None or rms < best[1]:
            best = (i, rms)
    return best, None


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage6", default=f"{home}/dl-final/experiment/stage6")
    ap.add_argument("--label", default=None, help="출력 폴더·CSV 이름 (기본: redock 또는 main)")
    ap.add_argument("--redock", action="store_true", help="17장 재도킹 검증")
    ap.add_argument("--ids-from-prep", action="store_true", help="prep_status.csv 의 prepared 전부")
    ap.add_argument("--ids-file", help="후보 ID 가 한 줄에 하나씩 적힌 파일")
    ap.add_argument("--ids", nargs="*", help="후보 ID 직접 지정")
    ap.add_argument("--workers", type=int, default=1, help="동시 작업자 수 (19·20장)")
    ap.add_argument("--image", default="gnina/gnina")
    ap.add_argument("--no-platform-flag", action="store_true",
                    help="--platform linux/amd64 를 붙이지 않는다")
    ap.add_argument("--cpu", type=int, default=1, help="컨테이너 1개가 쓰는 CPU 수")
    ap.add_argument("--exhaustiveness", type=int, default=8)
    ap.add_argument("--num-modes", type=int, default=9)
    ap.add_argument("--timeout", type=int, default=1800, help="후보 1개당 초 (에뮬레이션은 느리다)")
    ap.add_argument("--resume", action="store_true", help="이미 docked 인 ID 는 건너뛴다")
    ap.add_argument("--no-gpu-retry", action="store_true", help="GPU 오류 시 --no_gpu 재시도를 끈다")
    ap.add_argument("--rmsd-pass", type=float, default=2.0, help="재도킹 통과 기준 RMSD (Å)")
    ap.add_argument("--gnina-extra", nargs="*", default=[], help="gnina 에 그대로 넘길 추가 옵션")
    args = ap.parse_args()

    stage6 = os.path.abspath(os.path.expanduser(args.stage6))
    label = args.label or ("redock" if args.redock else "main")
    box_path = os.path.join(stage6, "receptor", "box.json")
    prep_path = os.path.join(stage6, "prep_status.csv")
    if not os.path.exists(box_path):
        raise SystemExit(f"[중단] {box_path} 가 없습니다. 먼저 prep_docking.py 를 실행하세요.")
    if shutil.which("docker") is None:
        raise SystemExit("[중단] docker 명령을 찾을 수 없습니다. Docker Desktop 을 켜세요 (자료 15장).")
    probe = subprocess.run(["docker", "info"], capture_output=True, text=True)
    if probe.returncode != 0:
        raise SystemExit("[중단] Docker 엔진에 연결할 수 없습니다. Docker Desktop 을 켜고 다시 실행하세요.\n"
                         f"       {(probe.stderr or '').strip().splitlines()[-1:] or ''}")
    images = subprocess.run(["docker", "images", "--format", "{{.Repository}}"],
                            capture_output=True, text=True).stdout
    if args.image.split(":")[0] not in images:
        log(f"[경고] {args.image} 이미지가 목록에 없습니다. docker pull {args.image} 가 필요할 수 있습니다 "
            f"(약 22 GB · 자료 16장).", err=True)

    with open(box_path, encoding="utf-8") as fh:
        box = json.load(fh)
    receptor_rel = next(
        (os.path.relpath(p, stage6) for p in sorted(glob.glob(os.path.join(stage6, "receptor", "receptor_*.pdb")))),
        None)
    if receptor_rel is None:
        raise SystemExit("[중단] receptor/receptor_*.pdb 가 없습니다. prep_docking.py 를 다시 실행하세요.")

    # ---------- 대상 목록 ----------
    seeds, ligands = {}, {}
    if args.redock:
        crystal = sorted(glob.glob(os.path.join(stage6, "receptor", "ligand_*.pdb")))
        if not crystal:
            raise SystemExit("[중단] receptor/ligand_*.pdb (공결정 리간드) 가 없습니다.")
        crystal = crystal[0]
        cid = os.path.splitext(os.path.basename(crystal))[0].replace("ligand_", "")
        ids = [cid]
        ligands[cid] = os.path.relpath(crystal, stage6)
        seeds[cid] = 42                     # 기준 리간드는 ID·골격이 없으므로 고정값을 기록해 둔다
    else:
        prep = load_rows(prep_path)
        if not prep:
            raise SystemExit(f"[중단] {prep_path} 를 읽을 수 없습니다. prep_docking.py 를 먼저 실행하세요.")
        prepared = {r["id"]: r for r in prep if r["status"] == "prepared"}
        if args.ids_file:
            with open(os.path.expanduser(args.ids_file), encoding="utf-8") as fh:
                ids = [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
        elif args.ids:
            ids = list(args.ids)
        elif args.ids_from_prep:
            ids = sorted(prepared)
        else:
            raise SystemExit("[중단] --redock, --ids-from-prep, --ids-file, --ids 중 하나를 주세요.")
        if len(set(ids)) != len(ids):
            dup = sorted({i for i in ids if ids.count(i) > 1})
            raise SystemExit(f"[중단] 입력 ID 에 중복이 있습니다: {', '.join(dup)}")
        unknown = [i for i in ids if i not in prepared]
        if unknown:
            raise SystemExit(f"[중단] prep 에서 prepared 가 아닌 ID {len(unknown)}개: "
                             f"{', '.join(unknown[:10])}")
        for i in ids:
            seeds[i] = int(prepared[i]["etkdg_seed"])
            ligands[i] = prepared[i]["sdf"] or f"ligands/{i}.sdf"

    input_ids = list(ids)
    results_dir = os.path.join(stage6, "results", label)
    merged_path = os.path.join(stage6, "results", f"docking_{label}.csv")
    done = {}
    if args.resume:
        done = {r["id"]: r for r in load_rows(merged_path) if r.get("status") == "docked"}
        ids = [i for i in ids if i not in done]
        if done:
            log(f"[재시작] 이미 끝난 {len(done)}개 건너뜀 · 남은 {len(ids)}개")

    n_workers = max(1, args.workers)
    buckets = [ids[k::n_workers] for k in range(n_workers)]      # 작업자별로 겹치지 않게 나눈다
    ctx = {
        "stage6": stage6, "box": box, "image": args.image, "label": label,
        "receptor_rel": receptor_rel, "seeds": seeds, "cpu": args.cpu,
        "exhaustiveness": args.exhaustiveness, "num_modes": args.num_modes,
        "timeout": args.timeout, "extra": list(args.gnina_extra),
        "platform": not args.no_platform_flag, "gpu_retry": not args.no_gpu_retry,
        "prefix": f"dock-{label}-",
    }

    log(f"[설정] 수용체 {receptor_rel} · 상자 중심 ({box['center']['x']}, {box['center']['y']}, "
        f"{box['center']['z']}) 크기 ({box['size']['x']}, {box['size']['y']}, {box['size']['z']})")
    log(f"[실행] {len(ids)}개 · 작업자 {n_workers}명 · 컨테이너당 CPU {args.cpu} · "
        f"exhaustiveness {args.exhaustiveness} · 후보당 제한 {args.timeout}초")
    if ctx["platform"]:
        log("[참고] Apple Silicon 에서는 amd64 이미지가 에뮬레이션으로 돌아 GPU 없이 느립니다. "
            "먼저 한두 개로 시간을 재 보세요.")

    started = datetime.now(timezone.utc).isoformat()
    sampler = MemorySampler(ctx["prefix"])
    sampler.start()
    t0 = time.time()
    per_worker, counter, lock = {}, [0], threading.Lock()

    def run_worker(k, bucket):
        rows = []
        for cid in bucket:
            row = dock_one(cid, ligands[cid], ctx, k + 1)
            rows.append(row)
            with lock:
                counter[0] += 1
                n = counter[0]
            mark = "" if row["status"] == "docked" else f"  ← {row['status']}: {row['error']}"
            log(f"  [{n}/{len(ids)}] w{k + 1} {cid:<18} "
                f"aff {str(row['affinity_kcal_mol']):>7}  CNN {str(row['cnn_pose_score']):>6}  "
                f"{row['elapsed_sec']}s{mark}", err=bool(mark))
        path = os.path.join(results_dir, f"worker_{k + 1}.csv")
        write_rows(path, rows)                                   # 19장: worker 별 다른 파일
        per_worker[k + 1] = {"file": os.path.relpath(path, stage6), "n": len(rows)}
        return rows

    all_rows = []
    try:
        if n_workers == 1:
            all_rows = run_worker(0, buckets[0])
        else:
            with ThreadPoolExecutor(max_workers=n_workers) as pool:
                futures = [pool.submit(run_worker, k, b) for k, b in enumerate(buckets) if b]
                for f in futures:
                    all_rows.extend(f.result())
    finally:
        sampler.stop()
    elapsed_total = round(time.time() - t0, 1)

    # ---------- ID 로 합치기 + 검산 (19장) ----------
    seen = set()
    overlap = sorted({r["id"] for r in all_rows if r["id"] in seen or seen.add(r["id"])})
    merged = {r["id"]: r for r in done.values()}
    for r in all_rows:
        merged[r["id"]] = r
    rows_sorted = [merged[i] for i in input_ids if i in merged]
    write_rows(merged_path, rows_sorted)

    ok_ids = [r["id"] for r in rows_sorted if r["status"] == "docked"]
    fail_rows = [r for r in rows_sorted if r["status"] != "docked"]
    fail_ids = [r["id"] for r in fail_rows]
    failed_path = os.path.join(stage6, "results", f"failed_{label}.csv")
    write_rows(failed_path, fail_rows)

    counts = {}
    for r in rows_sorted:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    problems = []
    if set(input_ids) != set(ok_ids) | set(fail_ids):
        missing = sorted(set(input_ids) - set(ok_ids) - set(fail_ids))
        extra = sorted((set(ok_ids) | set(fail_ids)) - set(input_ids))
        problems.append(f"입력 ID 집합 != 성공 + 실패 (누락 {len(missing)}개 {missing[:5]}, "
                        f"초과 {len(extra)}개 {extra[:5]})")
    if set(ok_ids) & set(fail_ids):
        problems.append(f"성공과 실패에 동시에 들어간 ID: {sorted(set(ok_ids) & set(fail_ids))[:5]}")
    if len(rows_sorted) != len(set(r["id"] for r in rows_sorted)):
        problems.append("합친 결과에 중복 ID 가 있습니다")
    if overlap:
        problems.append(f"작업자끼리 겹친 ID: {sorted(set(overlap))[:5]}")
    if sum(counts.values()) != len(input_ids):
        problems.append(f"status 합계 {sum(counts.values())} != 입력 수 {len(input_ids)}")

    # ---------- 재도킹 RMSD (17장) ----------
    redock_info = None
    if args.redock:
        if ok_ids:
            pose_rel = rows_sorted[0]["pose_file"]
            crystal = os.path.join(stage6, ligands[input_ids[0]])
            best, err = redock_rmsd(stage6, pose_rel, crystal)
            if best is None:
                problems.append(f"재도킹 RMSD 를 계산하지 못했습니다: {err}")
                redock_info = {"rmsd_angstrom": None, "error": err}
            else:
                mode_i, rms = best
                passed = rms <= args.rmsd_pass
                redock_info = {
                    "best_pose_index": mode_i, "rmsd_angstrom": round(rms, 3),
                    "pass_threshold_angstrom": args.rmsd_pass, "passed": passed,
                    "method": "RDKit GetBestRMS · 수소 제외 · 대칭 고려 · 도네페질 SMILES 로 결합 차수 지정",
                }
                log(f"\n[재도킹] 최저 RMSD {rms:.3f} Å (자세 {mode_i}) · 기준 {args.rmsd_pass} Å "
                    f"→ {'통과' if passed else '불통과'}")
                if not passed:
                    problems.append(f"재도킹 RMSD {rms:.3f} Å > 기준 {args.rmsd_pass} Å. "
                                    f"알려진 자세가 재현되지 않았으므로 본 도킹으로 넘어가지 마세요 "
                                    f"(상자·수용체 전처리·GNINA 설정 점검).")
        else:
            problems.append("재도킹 자체가 실패했습니다. 로그를 확인하세요.")

    # ---------- 기록 ----------
    gnina_ver = subprocess.run(
        ["docker", "run", "--rm", *(["--platform", "linux/amd64"] if ctx["platform"] else []),
         args.image, "gnina", "--version"], capture_output=True, text=True)
    aff = [float(r["affinity_kcal_mol"]) for r in rows_sorted if r["status"] == "docked"]
    cnn = [float(r["cnn_pose_score"]) for r in rows_sorted if r["status"] == "docked"]
    secs = [float(r["elapsed_sec"]) for r in rows_sorted if r["elapsed_sec"] not in ("", None)]
    run_config = {
        "stage": f"6 · GNINA 도킹 ({'17장 재도킹 검증' if args.redock else '18장 본 도킹'})",
        "label": label,
        "started_utc": started,
        "elapsed_total_sec": elapsed_total,
        "n_input": len(input_ids),
        "n_docked": len(ok_ids),
        "n_failed": len(fail_ids),
        "failed_ids": fail_ids,
        "workers": n_workers,
        "worker_files": per_worker,
        "worker_split_rule": "입력 ID 목록을 작업자 수로 번갈아 나눈다 (겹침 0)",
        "merge_rule": "worker 별 CSV → ID 로 합치기 → 입력 ID 집합과 대조 (자료 19장)",
        "representative_pose_rule": "CNN pose score 최대 → 동점이면 affinity 최소",
        "score_direction": {"affinity_kcal_mol": "낮을수록 선호", "cnn_pose_score": "높을수록 선호 (0~1)"},
        "receptor": receptor_rel,
        "box": box,
        "gnina": {
            "image": args.image,
            "version": (gnina_ver.stdout or gnina_ver.stderr or "").strip().splitlines()[:3],
            "exhaustiveness": args.exhaustiveness,
            "num_modes": args.num_modes,
            "cpu_per_container": args.cpu,
            "extra_args": list(args.gnina_extra),
            "platform_flag": "linux/amd64" if ctx["platform"] else None,
            "timeout_sec_per_ligand": args.timeout,
        },
        "seed_rule": "후보별 etkdg_seed (prep 이 sha256 에서 유도한 값) 를 gnina --seed 로 그대로 사용. "
                     "같은 후보는 직렬·병렬에서 같은 시드.",
        "timing": {"per_ligand_sec_min": min(secs) if secs else None,
                   "per_ligand_sec_median": round(sorted(secs)[len(secs) // 2], 1) if secs else None,
                   "per_ligand_sec_max": max(secs) if secs else None,
                   "wall_clock_sec": elapsed_total},
        "memory": sampler.summary(),
        "counts": counts,
        "score_summary": {
            "affinity_min": min(aff) if aff else None,
            "affinity_median": round(sorted(aff)[len(aff) // 2], 3) if aff else None,
            "cnn_pose_max": max(cnn) if cnn else None,
        },
        "redock": redock_info,
        "verification": {"input_equals_success_plus_failure": not problems, "problems": problems},
        "limits": "affinity 와 CNN pose score 는 실험 결합력이 아니다. 자세 하나가 맞았다는 것은 "
                  "그 후보가 결합한다는 뜻이 아니다.",
        "outputs": {"merged_results": merged_path, "failed": failed_path,
                    "poses": f"poses/{label}/<ID>_out.sdf.gz", "logs": f"logs/{label}/<ID>.log"},
    }
    cfg_path = os.path.join(stage6, "results", f"run_config_{label}.json")
    with open(cfg_path, "w", encoding="utf-8") as fh:
        json.dump(run_config, fh, ensure_ascii=False, indent=2)

    log("\nstatus 집계")
    for s, c in sorted(counts.items()):
        log(f"  {s:<24} {c:>6}")
    log(f"  {'합계':<24} {len(rows_sorted):>6}   (입력 {len(input_ids)})")
    log(f"\n경과 {elapsed_total}s · 성공 {len(ok_ids)} · 실패 {len(fail_ids)}"
        + (f" · 컨테이너 메모리 최대 {sampler.summary()['max_container_memory_mib']} MiB"
           if sampler.summary()["max_container_memory_mib"] else ""))
    log(f"[저장] {merged_path}")
    log(f"[저장] {failed_path}")
    log(f"[저장] {cfg_path}")

    if problems:
        log("\n[검산 실패]", err=True)
        for p in problems:
            log("  - " + p, err=True)
        sys.exit(1)
    log("\n[검산 통과] 입력 ID = 성공 + 실패 · 중복 0 · 작업자 겹침 0")


if __name__ == "__main__":
    main()
