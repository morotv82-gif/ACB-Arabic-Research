#!/usr/bin/env python3
"""Build an EXPERIMENTAL Arabic DataPC.forge copy; never modify the original."""
from pathlib import Path
import json, hashlib, struct, os

ROOT=Path.home()/"ACB_AR_WORK"
GAME=(Path.home()/"storage"/"shared"/"Download"/"1DMP"/"General"/
      "Assassins-Creed-Brotherhood-apkvision"/"Assassins Creed Brotherhood")
SOURCE=GAME/"DataPC.forge"
DEST=GAME/"DataPC_ARABIC_TEST.forge"
CANDIDATE=ROOT/"roundtrip_tests"/"Arabic_Translation_Compressed_Candidate.bin"
PREFLIGHT=ROOT/"extracted"/"arabic_forge_replacement_impact_preflight.json"
PLAN=ROOT/"extracted"/"arabic_directory_patch_plan_audit.json"
OUT=ROOT/"extracted"/"arabic_forge_experimental_build.json"
TARGET="LocalizationPackage_French_Subtitles"
HEADER_BYTES=444
CHUNK=8*1024*1024

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def fail(s): raise RuntimeError(s)

def main():
    for p in (SOURCE,CANDIDATE,PREFLIGHT,PLAN):
        if not p.is_file(): fail("Missing required input: "+str(p))
    if DEST.exists(): fail("Destination already exists; refusing to overwrite: "+str(DEST))
    source_sha=sha(SOURCE)
    candidate_sha=sha(CANDIDATE)
    sim=json.loads(PREFLIGHT.read_text())
    plan=json.loads(PLAN.read_text())
    if sim.get("status")!="ARABIC_FORGE_REPLACEMENT_IMPACT_PREFLIGHT_COMPLETE" or not sim.get("read_only"):
        fail("Arabic preflight status/read-only check failed")
    if plan.get("status")!="ARABIC_DIRECTORY_PATCH_PLAN_AUDIT_PASSED" or not plan.get("read_only"):
        fail("Directory patch-plan audit did not pass")
    if plan.get("forge_sha256")!=source_sha or sim.get("source_report_forge_sha256")!=source_sha:
        fail("Original Forge SHA differs from audited source")
    if sim.get("candidate_sha256")!=candidate_sha or plan.get("candidate_sha256")!=candidate_sha:
        fail("Arabic candidate SHA differs from audited candidate")
    if sim.get("candidate_bytes")!=CANDIDATE.stat().st_size:
        fail("Candidate byte length differs from preflight")
    resources={x["name"]:x for x in sim.get("projected_resources",[])}
    if len(resources)!=56: fail("Expected 56 projected resources")
    target=resources.get(TARGET)
    if not target: fail("Replacement target missing")
    start,end=target["original_start"],target["original_end"]
    if not (0<=start<end<=SOURCE.stat().st_size): fail("Invalid original target span")
    old_span=end-start
    candidate_bytes=CANDIDATE.stat().st_size
    if old_span != (target["original_end"]-target["original_start"]):
        fail("Target span inconsistency")
    if end-start != (next(x for x in plan["patch_plan"] if x["resource"]==TARGET)["old_size"]-4+HEADER_BYTES):
        fail("Original target span does not equal directory package size + 444-byte header")
    growth=candidate_bytes-(old_span-HEADER_BYTES)
    if growth!=sim.get("candidate_growth_bytes") or growth!=plan.get("candidate_growth_bytes"):
        fail("Computed growth differs from audited growth")
    rows=plan.get("patch_plan",[])
    if len(rows)!=56: fail("Expected exactly 56 directory patch rows")
    if len({x["entry_offset"] for x in rows})!=56: fail("Duplicate directory record offsets")
    expected_size=candidate_bytes+4
    for x in rows:
        if x["resource"] not in resources: fail("Patch row has unknown resource: "+x["resource"])
        projected=resources[x["resource"]]
        if x["new_end"]!=projected["projected_end"]:
            fail("Patch end differs from preflight for "+x["resource"])
        if x["resource"]==TARGET:
            if x["new_size"]!=expected_size: fail("Target size field is not candidate bytes + 4")
        elif x["new_size"]!=x["old_size"]:
            fail("Unexpected non-target size field change: "+x["resource"])
        if x["new_end"]-(x["new_size"]+440)!=projected["projected_start"]:
            fail("Projected directory arithmetic mismatch for "+x["resource"])
        if x["entry_offset"]+16>start:
            fail("Directory entry is not before splice point")
    created=False
    try:
        with SOURCE.open("rb") as src, DEST.open("xb") as dst, CANDIDATE.open("rb") as cand:
            created=True
            remaining=start
            while remaining:
                b=src.read(min(CHUNK,remaining))
                if not b: fail("Unexpected EOF before target")
                dst.write(b); remaining-=len(b)
            header=src.read(HEADER_BYTES)
            if len(header)!=HEADER_BYTES: fail("Could not read complete 444-byte target header")
            dst.write(header)
            copied=0
            while True:
                b=cand.read(CHUNK)
                if not b: break
                dst.write(b); copied+=len(b)
            if copied!=candidate_bytes: fail("Candidate copy length mismatch")
            src.seek(end)
            while True:
                b=src.read(CHUNK)
                if not b: break
                dst.write(b)
            dst.flush(); os.fsync(dst.fileno())
        # Update only verified 16-byte directory records in the new copy.
        with DEST.open("r+b") as out:
            for x in rows:
                out.seek(x["entry_offset"])
                raw=out.read(16)
                if len(raw)!=16: fail("Truncated output directory record")
                old_size,old_end=struct.unpack("<II",raw[4:12])
                if old_size!=x["old_size"] or old_end!=x["old_end"]:
                    fail("Output original directory bytes mismatch for "+x["resource"])
                out.seek(x["entry_offset"]+4)
                out.write(struct.pack("<I",x["new_size"]))
                out.write(struct.pack("<I",x["new_end"]))
            out.flush(); os.fsync(out.fileno())
        if sha(SOURCE)!=source_sha: fail("Original Forge SHA changed during build")
        expected_file_size=SOURCE.stat().st_size+growth
        if DEST.stat().st_size!=expected_file_size: fail("Experimental Forge size mismatch")
        output_sha=sha(DEST)
        # Re-read and verify every written directory field.
        with DEST.open("rb") as out:
            for x in rows:
                out.seek(x["entry_offset"]+4)
                size,endval=struct.unpack("<II",out.read(8))
                if size!=x["new_size"] or endval!=x["new_end"]:
                    fail("Post-write directory verification failed for "+x["resource"])
        result={
          "status":"ARABIC_EXPERIMENTAL_FORGE_COPY_BUILT",
          "experimental_only":True,"runtime_tested":False,
          "original_path":str(SOURCE),"original_sha256_before":source_sha,
          "original_sha256_after":sha(SOURCE),
          "output_path":str(DEST),"output_sha256":output_sha,
          "original_bytes":SOURCE.stat().st_size,"output_bytes":DEST.stat().st_size,
          "candidate_sha256":candidate_sha,"candidate_bytes":candidate_bytes,
          "preserved_target_header_bytes":HEADER_BYTES,"growth_bytes":growth,
          "directory_records_verified":len(rows),
          "size_fields_updated":sum(x["new_size"]!=x["old_size"] for x in rows),
          "end_fields_updated":sum(x["new_end"]!=x["old_end"] for x in rows),
          "unresolved_risks":[
            "Whole-Forge byte-pattern scan found repeated offset values outside known directory records; their pointer semantics are unproven and they were not modified.",
            "Unknown hashes, checksums, signatures, secondary indexes, or compression metadata have not been ruled out.",
            "Runtime acceptance of the replacement package and its five-table layout is untested."
          ],
          "safety":"Original DataPC.forge is never opened for writing. Only the new experimental copy is modified."
        }
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,indent=2)+"\n")
        print("STATUS:",result["status"])
        print("EXPERIMENTAL COPY:",DEST)
        print("Original SHA unchanged:",result["original_sha256_before"]==result["original_sha256_after"])
        print("Output bytes:",result["output_bytes"],"| growth:",growth)
        print("Directory records verified:",len(rows),"/ 56")
        print("Size fields updated:",result["size_fields_updated"])
        print("End fields updated:",result["end_fields_updated"])
        print("Output SHA256:",output_sha)
        print("WARNING: not runtime-tested; unresolved references/checksums remain.")
        print("Report:",OUT)
        return 0
    except Exception:
        if created and DEST.exists():
            DEST.unlink()
        raise

if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as e:
        raise SystemExit("BUILD ABORTED: "+str(e))
