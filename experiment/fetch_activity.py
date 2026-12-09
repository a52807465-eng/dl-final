#!/usr/bin/env python3
"""
타겟 활성 모델용 측정 데이터 수집 (자료 13장 ② 타겟 활성)

목적 : 동일 단백질·동일 측정 조건의 활성 데이터를 ChEMBL 웹서비스에서 받아
       pIC50 학습셋을 만든다. (13장: "동일 단백질·측정 조건에 맞춘 모델 필요")

단백질 지정은 UniProt accession 으로 한다 (타깃 ID를 손으로 추측하지 않음).
  사람 아세틸콜린에스터라제 (ACHE)  : P22303
  사람 NMDA 수용체 GluN1 (GRIN1)   : Q05586

측정 조건 필터 (모두 run_report.json 에 기록)
  standard_type      == IC50 (기본, --standard-type 으로 변경)
  standard_units     == nM
  standard_relation  == '='        (> , < 같은 한계값 제외)
  standard_value     >  0
  data_validity_comment 없음
  assay_type         == 'B'        (binding, --assay-type 으로 변경/해제)
  potential_duplicate != 1
변환 : pIC50 = 9 - log10(IC50[nM])
집계 : 분자당 중앙값. 측정 간 편차(max-min)가 1 log 넘으면 조건 불일치로 제외.

사용:
  python3 experiment/fetch_activity.py --accession P22303 --label ache
  python3 experiment/fetch_activity.py --accession P22303 --label ache --standard-type Ki
"""

import argparse
import json
import math
import os
import ssl
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE = "https://www.ebi.ac.uk/chembl/api/data"
UA = "dl-final-coursework/1.0 (python-urllib)"
PAGE = 1000


def get_json(url, tries=5, pause=3.0, fatal=True):
    """실패하면 (fatal=True) 중단, (fatal=False) None 반환. 5xx·타임아웃은 재시도."""
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (404, 400):          # 없는 자원·잘못된 필터는 재시도 의미 없음
                break
            if attempt < tries - 1:
                time.sleep(pause * (attempt + 1))
        except (urllib.error.URLError, ssl.SSLError, TimeoutError) as exc:
            last = exc
            if attempt < tries - 1:
                time.sleep(pause * (attempt + 1))
    if fatal:
        raise SystemExit(f"[중단] 요청 실패: {url}\n  원인: {last}")
    print(f"  [실패] {url}\n     원인: {last}", file=sys.stderr)
    return None


def api_status():
    """ChEMBL DB·API 버전 확인 (13장이 요구하는 '버전' 기록용). 실패해도 진행."""
    data = get_json(f"{BASE}/status.json", tries=2, pause=2.0, fatal=False)
    if not data:
        return {"reachable": False}
    info = {
        "reachable": True,
        "chembl_db_version": data.get("chembl_db_version"),
        "chembl_release_date": data.get("chembl_release_date"),
        "api_version": data.get("api_version"),
        "status": data.get("status"),
    }
    print(f"[ChEMBL] DB {info['chembl_db_version']} · API {info['api_version']} · {info['status']}")
    return info


def _target_row(t):
    return {
        "target_chembl_id": t.get("target_chembl_id"),
        "pref_name": t.get("pref_name"),
        "organism": t.get("organism"),
        "target_type": t.get("target_type"),
    }


def resolve_targets(accession, organism):
    """UniProt accession -> ChEMBL 타깃. 경로를 순서대로 시도하고 성공한 경로를 기록한다."""
    attempts = []
    rows = []
    used = None

    # 경로 A: 공식 문서 형식
    url_a = f"{BASE}/target.json?target_components__accession={accession}&limit=50"
    data = get_json(url_a, fatal=False)
    attempts.append({"strategy": "target?target_components__accession", "url": url_a,
                     "ok": bool(data)})
    if data and data.get("targets"):
        rows = [_target_row(t) for t in data["targets"]]
        used = url_a

    # 경로 B: target_component -> 연결된 타깃 ID들을 개별 조회
    if not rows:
        url_b = f"{BASE}/target_component.json?accession={accession}&limit=50"
        data = get_json(url_b, fatal=False)
        ok = False
        for comp in (data or {}).get("target_components", []):
            for t in comp.get("targets", []) or []:
                tid = t.get("target_chembl_id")
                if not tid:
                    continue
                det = get_json(f"{BASE}/target/{tid}.json", fatal=False)
                if det:
                    rows.append(_target_row(det))
                    ok = True
        attempts.append({"strategy": "target_component?accession -> target/{id}",
                         "url": url_b, "ok": ok})
        if rows:
            used = url_b

    # 경로 C: 전문 검색
    if not rows:
        url_c = f"{BASE}/target/search.json?q={accession}&limit=50"
        data = get_json(url_c, fatal=False)
        attempts.append({"strategy": "target/search?q", "url": url_c, "ok": bool(data)})
        if data and data.get("targets"):
            rows = [_target_row(t) for t in data["targets"]]
            used = url_c

    if not rows:
        raise SystemExit(
            "[중단] ChEMBL 타깃 조회가 모든 경로에서 실패했습니다.\n"
            "  ChEMBL 서버 장애일 수 있습니다. 브라우저에서 아래 URL이 열리는지 확인해 보세요.\n"
            f"    {url_a}\n"
            "  서버가 정상인데도 안 되면, 타깃 ID를 직접 지정해 우회할 수 있습니다.\n"
            "    python3 experiment/fetch_activity.py --label ache --target-chembl-id CHEMBL220"
        )

    # 중복 제거
    seen, uniq = set(), []
    for r in rows:
        if r["target_chembl_id"] in seen:
            continue
        seen.add(r["target_chembl_id"])
        uniq.append(r)

    chosen = [r for r in uniq
              if r["target_type"] == "SINGLE PROTEIN"
              and (organism is None or r["organism"] == organism)]
    return uniq, chosen, used, attempts


def fetch_activities(target_id, standard_type):
    """해당 타깃·측정종류의 활성 레코드 전체를 페이지 단위로 받아 온다."""
    params = urllib.parse.urlencode({
        "target_chembl_id": target_id,
        "standard_type": standard_type,
        "limit": PAGE,
    })
    url = f"{BASE}/activity.json?{params}"
    urls_used = [url]
    records = []
    while url:
        data = get_json(url)
        records.extend(data.get("activities", []))
        nxt = (data.get("page_meta") or {}).get("next")
        total = (data.get("page_meta") or {}).get("total_count")
        print(f"  받음 {len(records):,}" + (f" / {total:,}" if total else ""), end="\r", flush=True)
        if not nxt:
            break
        url = "https://www.ebi.ac.uk" + nxt if nxt.startswith("/") else nxt
        urls_used.append(url)
    print()
    return records, urls_used


def passes_filters(rec, standard_type, assay_type):
    """(통과여부, 제외사유)"""
    if rec.get("standard_type") != standard_type:
        return False, "type_mismatch"
    if rec.get("standard_units") != "nM":
        return False, "units_not_nM"
    if rec.get("standard_relation") != "=":
        return False, "relation_not_equal"
    val = rec.get("standard_value")
    try:
        val = float(val)
    except (TypeError, ValueError):
        return False, "value_missing"
    if not (val > 0):
        return False, "value_not_positive"
    if rec.get("data_validity_comment"):
        return False, "data_validity_comment"
    if assay_type and rec.get("assay_type") != assay_type:
        return False, "assay_type_mismatch"
    if rec.get("potential_duplicate") in (1, "1", True):
        return False, "potential_duplicate"
    if not rec.get("canonical_smiles"):
        return False, "smiles_missing"
    if not rec.get("molecule_chembl_id"):
        return False, "molecule_id_missing"
    return True, None


def to_pvalue(value_nM):
    return 9.0 - math.log10(float(value_nM))


def aggregate(records, standard_type, assay_type, max_spread):
    """레코드 -> 분자 단위 집계. (분자행 목록, 제외사유 집계, 필터통과 수)"""
    reasons = {}
    per_mol = {}
    n_pass = 0
    for rec in records:
        ok, why = passes_filters(rec, standard_type, assay_type)
        if not ok:
            reasons[why] = reasons.get(why, 0) + 1
            continue
        n_pass += 1
        mid = rec["molecule_chembl_id"]
        entry = per_mol.setdefault(mid, {"smiles": rec["canonical_smiles"], "vals": [], "assays": set()})
        entry["vals"].append(to_pvalue(rec["standard_value"]))
        if rec.get("assay_chembl_id"):
            entry["assays"].add(rec["assay_chembl_id"])

    rows = []
    for mid, e in per_mol.items():
        vals = e["vals"]
        spread = (max(vals) - min(vals)) if len(vals) > 1 else 0.0
        status = "kept" if spread <= max_spread else "dropped_inconsistent"
        rows.append({
            "molecule_chembl_id": mid,
            "canonical_smiles": e["smiles"],
            "p_value": round(statistics.median(vals), 4),
            "n_measurements": len(vals),
            "spread_log": round(spread, 4),
            "n_assays": len(e["assays"]),
            "status": status,
        })
    rows.sort(key=lambda r: r["molecule_chembl_id"])
    return rows, reasons, n_pass


def main():
    home = os.path.expanduser("~")
    ap = argparse.ArgumentParser()
    ap.add_argument("--accession", help="UniProt accession (예: P22303)")
    ap.add_argument("--target-chembl-id", default="",
                    help="조회를 건너뛰고 타깃 ID 직접 지정 (쉼표 구분). 쓴 ID는 보고서에 기록됨")
    ap.add_argument("--label", required=True, help="출력 파일 이름에 쓸 짧은 이름 (예: ache)")
    ap.add_argument("--standard-type", default="IC50", help="IC50(기본) / Ki / Kd …")
    ap.add_argument("--assay-type", default="B", help="B=binding(기본). 해제는 --assay-type ''")
    ap.add_argument("--organism", default="Homo sapiens", help="해제는 --organism ''")
    ap.add_argument("--max-spread", type=float, default=1.0, help="분자 내 측정 편차 허용 한계(log)")
    ap.add_argument("--outdir", default=f"{home}/dl-final/data/activity")
    args = ap.parse_args()

    outdir = os.path.expanduser(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()
    organism = args.organism or None
    assay_type = args.assay_type or None

    status_info = api_status()

    if args.target_chembl_id:
        ids = [x.strip() for x in args.target_chembl_id.split(",") if x.strip()]
        print(f"[타깃] 직접 지정: {ids}")
        all_targets, attempts, target_url = [], [], None
        for tid in ids:
            det = get_json(f"{BASE}/target/{tid}.json", fatal=False)
            all_targets.append(_target_row(det) if det else
                               {"target_chembl_id": tid, "pref_name": None,
                                "organism": None, "target_type": None})
        chosen = all_targets
        for r in all_targets:
            print(f" * {r['target_chembl_id']}  {str(r['target_type']):<16} "
                  f"{r['organism']}  {r['pref_name']}")
        print("  [확인 필요] 위 단백질 이름·종이 의도한 타깃과 맞는지 직접 확인하세요.")
    else:
        if not args.accession:
            raise SystemExit("[중단] --accession 또는 --target-chembl-id 중 하나는 필요합니다.")
        print(f"[타깃] UniProt {args.accession}")
        all_targets, chosen, target_url, attempts = resolve_targets(args.accession, organism)
        for r in all_targets:
            mark = "*" if r in chosen else " "
            print(f" {mark} {r['target_chembl_id']}  {r['target_type']:<16} "
                  f"{r['organism']}  {r['pref_name']}")
        if not chosen:
            raise SystemExit("[중단] SINGLE PROTEIN 타깃이 없습니다. --organism '' 로 넓혀 보세요.")
        print(f"  → 사용할 타깃: {[r['target_chembl_id'] for r in chosen]}")

    records, urls_used = [], ([target_url] if target_url else [])
    for r in chosen:
        print(f"[수집] {r['target_chembl_id']} · {args.standard_type}")
        recs, urls = fetch_activities(r["target_chembl_id"], args.standard_type)
        records.extend(recs)
        urls_used.extend(urls)
    n_raw = len(records)

    rows, reasons, n_pass = aggregate(records, args.standard_type, assay_type, args.max_spread)
    kept = [r for r in rows if r["status"] == "kept"]
    dropped = [r for r in rows if r["status"] != "kept"]

    # ---- 저장 ----
    import csv
    out_csv = os.path.join(outdir, f"activity_{args.label}_{args.standard_type.lower()}.csv")
    fields = ["molecule_chembl_id", "canonical_smiles", "p_value", "n_measurements",
              "spread_log", "n_assays", "status"]
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    counts = [
        ("받은 활성 레코드", n_raw, "", f"ChEMBL activity · standard_type={args.standard_type}"),
        ("측정 조건 필터 통과", n_pass, -(n_raw - n_pass), "단위 nM · relation '=' · validity 정상 등"),
        ("분자 단위 집계", len(rows), "", "분자당 중앙값"),
        (f"편차 <= {args.max_spread} log 유지", len(kept), -len(dropped), "측정 간 불일치 제외"),
    ]
    with open(os.path.join(outdir, f"stage_counts_activity_{args.label}.csv"), "w",
              newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["step", "count", "delta", "note"])
        w.writerows(counts)

    pvals = [r["p_value"] for r in kept]
    report = {
        "stage": f"타겟 활성 데이터 수집 ({args.standard_type})",
        "started_utc": started,
        "elapsed_sec": round(time.time() - t0, 1),
        "chembl_api_status": status_info,
        "target_resolution_attempts": attempts,
        "target_specified_manually": bool(args.target_chembl_id),
        "protein": {
            "uniprot_accession": args.accession,
            "uniprot_url": (f"https://www.uniprot.org/uniprotkb/{args.accession}"
                            if args.accession else None),
            "organism_filter": organism,
            "chembl_targets_all": all_targets,
            "chembl_targets_used": chosen,
            "chembl_target_urls": [
                f"https://www.ebi.ac.uk/chembl/target_report_card/{r['target_chembl_id']}/"
                for r in chosen
            ],
        },
        "measurement_conditions": {
            "standard_type": args.standard_type,
            "standard_units": "nM",
            "standard_relation": "=",
            "assay_type": assay_type,
            "data_validity_comment": "없는 레코드만 사용",
            "potential_duplicate": "제외",
            "conversion": f"p{args.standard_type} = 9 - log10(값[nM])",
            "aggregation": f"분자당 중앙값, 측정 편차(max-min) > {args.max_spread} log 이면 제외",
            "note": "13장: 다른 척도의 값은 더하지 않는다. IC50 과 Ki 는 별도 파일로 둔다.",
        },
        "counts": {
            "raw_records": n_raw,
            "passed_filters": n_pass,
            "molecules": len(rows),
            "molecules_kept": len(kept),
            "molecules_dropped_inconsistent": len(dropped),
        },
        "exclusion_reasons": reasons,
        "p_value_summary_kept": (
            {
                "min": round(min(pvals), 3),
                "median": round(statistics.median(pvals), 3),
                "max": round(max(pvals), 3),
                "n": len(pvals),
            } if pvals else None
        ),
        "api_urls_used": urls_used[:50],
        "api_url_count": len(urls_used),
        "outputs": {"activity_csv": out_csv},
    }
    rpt = os.path.join(outdir, f"fetch_report_{args.label}_{args.standard_type.lower()}.json")
    with open(rpt, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print()
    print("단계별 수")
    for step, count, delta, _ in counts:
        d = f"  ({delta:+,})" if isinstance(delta, int) else ""
        print(f"  {step:<26} {count:>9,}{d}")
    if reasons:
        print("\n제외 사유")
        for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]):
            print(f"  {k:<26} {v:>9,}")
    if pvals:
        print(f"\np{args.standard_type} 범위 {min(pvals):.2f} ~ {max(pvals):.2f} "
              f"(중앙값 {statistics.median(pvals):.2f}, n={len(pvals)})")
    print(f"\n[저장] {out_csv}")
    print(f"[저장] {rpt}")
    if len(kept) < 300:
        print(f"\n[주의] 학습용 분자가 {len(kept)}개입니다. "
              f"--assay-type '' 로 조건을 넓히거나 --standard-type Ki 도 받아 보세요.", file=sys.stderr)


if __name__ == "__main__":
    main()
