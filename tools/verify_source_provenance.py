#!/usr/bin/env python3
"""Read-only local verification of source archive, OpenFAST and campaign manifests.

Requires the original project, source archive, source input tree and executable.
No solver start, modifications or transfer of large files. The result is a statement
about bytes examined, not proof of when the deck was executed or physical validity.
"""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import sys
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from audit_v091 import audit, read_json
from benchmark import setup
from paired import CASE
from surrogate_pilot_v081 import changes as pilot_changes
from surrogate_campaign_v091 import changes as campaign_changes

TRAIN = ("surrogate_smoke_v081","surrogate_remaining_v081")
CAMPAIGN = ("cal_smoke_v091","cal_rest_v091","test_v091")

def need(condition,message):
    if not condition: raise ValueError(message)

def sha(path):
    with Path(path).open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def validate_path(root,name):
    p=Path(name)
    need(not p.is_absolute() and ".." not in p.parts, f"Unsafe manifest path: {name}")
    actual=(root/p).resolve()
    need(actual.is_relative_to(root.resolve()), f"Path escapes root: {name}")
    return actual

def verify_file(root,name,h):
    p=validate_path(root,name)
    need(p.is_file(), f"Missing: {p}")
    need(sha(p)==h,f"SHA-256 mismatch: {p}")

def run(project,archive,exe,source,verify_work=False):
    audit(ROOT)
    reports={name:read_json(ROOT/"results"/name/"report.json") for name in TRAIN+CAMPAIGN}
    archive_ids={r["archive_sha256"] for r in reports.values()}
    exe_ids={r["exe_sha256"] for r in reports.values()}
    need(len(archive_ids)==len(exe_ids)==1,"Inconsistent archive or executable IDs")
    archive_hash=sha(archive);exe_hash=sha(exe)
    need(archive_hash in archive_ids,"Source archive hash mismatch")
    need(exe_hash in exe_ids,"OpenFAST executable hash mismatch")
    original,manifest,files,_=setup(archive)
    need(original["exe_sha256"]==exe_hash,"Executable differs from v0.3 report")
    need(manifest and all(re.fullmatch(r"[a-f0-9]{64}",h) for h in manifest.values()),"Invalid base manifest")
    for n,h in manifest.items():verify_file(source,n,h)
    result={"status":"PASS","source_archive_sha256":archive_hash,"executable_sha256":exe_hash,
            "source_manifest_entries_verified":len(manifest),"case_manifests_verified":0,
            "patched_input_files_verified":0,"full_work_decks_verified":0,"full_work_decks_unavailable":[]}
    for campaign,rep in reports.items():
        get_patch=pilot_changes if campaign in TRAIN else campaign_changes
        for row in rep["runs"]:
            case=row["case"]
            folder=project/"results"/campaign/case
            patch=get_patch(files,row)
            expected=dict(manifest)
            for name,b in patch.items():
                key=CASE+"/"+name
                need(key in manifest,f"Unexpected patch file: {key}")
                expected[key]=hashlib.sha256(b).hexdigest()
            actual=read_json(folder/"input_hashes.json")
            need(actual==expected,f"Manifest mismatch: {campaign}/{case}")
            result["case_manifests_verified"]+=1
            for name,b in patch.items():
                verify_file(folder,name,hashlib.sha256(b).hexdigest())
                result["patched_input_files_verified"]+=1
            work=project/"work"/campaign/case
            if verify_work and work.is_dir():
                for name,h in actual.items():verify_file(work,name,h)
                result["full_work_decks_verified"]+=1
            elif verify_work:
                result["full_work_decks_unavailable"].append(campaign+"/"+case)
    need(result["case_manifests_verified"]==204,"Unexpected case count")
    result["qualification"]=(
        "Original source bytes, executable and all archived manifest entries plus saved changed-file bytes matched. "
        "Full per-case work-deck bytes are independently checked only for work decks counted above. "
        "This is byte consistency, not execution-time provenance or physical validation."
    )
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project-root",type=Path,required=True)
    p.add_argument("--archive",type=Path,help="Defaults to PROJECT/MOOR-SAFE_results_v03.zip")
    p.add_argument("--exe",default="openfast",help="Executable path or command available on PATH")
    p.add_argument("--source",type=Path,help="Defaults to PROJECT/work/openfast_01")
    p.add_argument("--verify-work-decks",action="store_true",help="Also hash all available original work decks")
    p.add_argument("--json",type=Path,help="Optional NEW report file, never overwrite")
    a=p.parse_args()
    project=a.project_root.resolve()
    try:
        exe=shutil.which(a.exe) or (a.exe if Path(a.exe).is_file() else None)
        need(exe is not None, "OpenFAST executable not found")
        result=run(project,a.archive or project/"MOOR-SAFE_results_v03.zip",Path(exe),
                   a.source or project/"work/openfast_01",a.verify_work_decks)
    except (OSError,ValueError,KeyError,TypeError) as e:
        result={"status":"FAIL","error":str(e),"qualification":"No provenance claim established."}
    raw=json.dumps(result,indent=2)+"\n"
    if a.json:
        with a.json.open("x",encoding="utf-8") as f:f.write(raw)
    print(raw,end="")
    return 0 if result["status"]=="PASS" else 2
if __name__=="__main__": raise SystemExit(main())
