#!/usr/bin/env python3
"""Guarded in-place Arabic subtitle replacement for ACB root + multi Forge archives.

No backup is created. A same-directory temporary staging archive is used for an
atomic replacement and removed on failure. The script refuses to write unless
all LocalizationPackage directory records correlate uniquely and the French
payload matches the audited source baseline.
"""
from pathlib import Path
import hashlib, mmap, os, struct, sys

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
ARCHIVES = [GAME / "DataPC.forge", GAME / "multi" / "DataPC.forge"]
CANDIDATE = ROOT / "roundtrip_tests" / "Arabic_Translation_Compressed_Candidate.bin"
TARGET = "LocalizationPackage_French_Subtitles"
SOURCE_SHA = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
CANDIDATE_SHA = "a5043442b31257449c192e122bc23d302ed729354ad4c2c5349d1d7765141563"
HEADER = 444
ID_OFFSET = 391
RECORD = 16
OVERHEAD = 440
DIRECTORY_LIMIT = 2 * 1024 * 1024
CHUNK = 8 * 1024 * 1024

def digest_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()

def all_hits(mm, needle, limit):
    out, pos = [], 0
    while True:
        pos = mm.find(needle, pos, min(limit, len(mm)))
        if pos < 0:
            return out
        out.append(pos)
        pos += 1

def inspect_archive(path):
    if not path.is_file():
        raise RuntimeError(f"Archive missing: {path}")
    headers = []
    records = []
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        pos = 0
        while True:
            pos = mm.find(b"FILEDATA", pos)
            if pos < 0:
                break
            if pos + HEADER <= len(mm):
                h = mm[pos:pos + HEADER]
                nul = h.find(b"\0", 8)
                if nul > 8:
                    name = h[8:nul].decode("ascii", "replace")
                    if name.startswith("LocalizationPackage_"):
                        rid = h[ID_OFFSET:ID_OFFSET + 4]
                        hits = []
                        for q in all_hits(mm, rid, DIRECTORY_LIMIT):
                            if q + RECORD > min(DIRECTORY_LIMIT, len(mm)):
                                continue
                            size, end, reserved = struct.unpack_from("<III", mm, q + 4)
                            if end - (size + OVERHEAD) == pos:
                                hits.append((q, size, end, reserved))
                        headers.append({"name": name, "start": pos, "id": rid,
                                        "matches": hits})
            pos += 1
        if not headers:
            raise RuntimeError(f"No LocalizationPackage FILEDATA headers found in {path.name}")
        if len({x["start"] for x in headers}) != len(headers):
            raise RuntimeError(f"Duplicate resource header starts in {path.name}")
        seen = set()
        for h in headers:
            if len(h["matches"]) != 1:
                raise RuntimeError(f"{path.name}: {h['name']} at {h['start']} has "
                                   f"{len(h['matches'])} directory matches; refusing")
            off, size, end, reserved = h["matches"][0]
            if off in seen:
                raise RuntimeError(f"{path.name}: directory record reused at {off}")
            seen.add(off)
            if off + RECORD > h["start"]:
                raise RuntimeError(f"{path.name}: directory record is not before resource {h['name']}")
            if end > len(mm) or size < 4:
                raise RuntimeError(f"{path.name}: invalid span for {h['name']}")
            h["record"] = {"offset": off, "size": size, "end": end, "reserved": reserved}
            h["resource_end"] = end
        targets = [h for h in headers if h["name"] == TARGET]
        if len(targets) != 1:
            raise RuntimeError(f"{path.name}: expected exactly one {TARGET}, got {len(targets)}")
        target = targets[0]
        payload_start = target["start"] + HEADER
        old_payload_bytes = target["record"]["size"] - 4
        if payload_start + old_payload_bytes != target["resource_end"]:
            raise RuntimeError(f"{path.name}: target package framing mismatch")
        old_payload = mm[payload_start:payload_start + old_payload_bytes]
        target["payload_sha256"] = hashlib.sha256(old_payload).hexdigest()
        target["payload_bytes"] = len(old_payload)
        return {"path": path, "bytes": len(mm), "sha256": digest_file(path),
                "headers": headers, "target": target}

def replace_one(report, candidate):
    path = report["path"]
    target = report["target"]
    candidate_bytes = len(candidate)
    start = target["start"]
    end = target["resource_end"]
    old_package_bytes = target["payload_bytes"]
    growth = candidate_bytes - old_package_bytes
    if growth <= 0:
        raise RuntimeError(f"{path.name}: candidate is not larger than original payload; unsupported")
    # If already installed, verify and leave untouched.
    with path.open("rb") as f:
        f.seek(start + HEADER)
        existing = f.read(candidate_bytes)
    if existing == candidate:
        print(f"ALREADY_INSTALLED: {path}")
        return "already_installed"
    if target["payload_sha256"] != SOURCE_SHA:
        raise RuntimeError(f"{path.name}: French source payload SHA mismatch "
                           f"({target['payload_sha256']}); refusing to replace")
    temp = path.with_name(path.name + ".acb_inplace_staging")
    if temp.exists():
        raise RuntimeError(f"Staging file already exists: {temp}")
    rows = report["headers"]
    for h in rows:
        rec = h["record"]
        if h["start"] > start:
            new_end = rec["end"] + growth
        else:
            new_end = rec["end"]
        new_size = candidate_bytes + 4 if h is target else rec["size"]
        if new_end - (new_size + OVERHEAD) != h["start"] + (growth if h["start"] > start else 0):
            raise RuntimeError(f"{path.name}: projected span equation failed for {h['name']}")
        h["new_size"], h["new_end"] = new_size, new_end
    created = False
    try:
        with path.open("rb") as src, temp.open("xb") as dst:
            created = True
            remaining = start
            while remaining:
                block = src.read(min(CHUNK, remaining))
                if not block:
                    raise RuntimeError("Unexpected EOF before target")
                dst.write(block)
                remaining -= len(block)
            header = src.read(HEADER)
            if len(header) != HEADER:
                raise RuntimeError("Truncated target header")
            dst.write(header)
            dst.write(candidate)
            src.seek(end)
            while True:
                block = src.read(CHUNK)
                if not block:
                    break
                dst.write(block)
            dst.flush()
            os.fsync(dst.fileno())
        with temp.open("r+b") as out:
            for h in rows:
                rec = h["record"]
                out.seek(rec["offset"] + 4)
                raw = out.read(8)
                if len(raw) != 8:
                    raise RuntimeError("Directory record truncated during write")
                old_size, old_end = struct.unpack("<II", raw)
                if old_size != rec["size"] or old_end != rec["end"]:
                    raise RuntimeError(f"Directory record changed unexpectedly: {h['name']}")
                out.seek(rec["offset"] + 4)
                out.write(struct.pack("<II", h["new_size"], h["new_end"]))
            out.flush()
            os.fsync(out.fileno())
        if temp.stat().st_size != report["bytes"] + growth:
            raise RuntimeError("Staged archive length mismatch")
        with temp.open("rb") as check:
            check.seek(start + HEADER)
            if check.read(candidate_bytes) != candidate:
                raise RuntimeError("Staged Arabic payload verification failed")
            check.seek(start + HEADER + candidate_bytes)
            staged_suffix_prefix = check.read(16)
        with path.open("rb") as original:
            original.seek(end)
            original_suffix_prefix = original.read(16)
        if staged_suffix_prefix != original_suffix_prefix:
            raise RuntimeError("Staged suffix boundary verification failed")
        # Atomic same-filesystem replacement; no backup is made.
        os.replace(temp, path)
        if digest_file(path) == report["sha256"]:
            raise RuntimeError("Archive hash unexpectedly unchanged after replacement")
        print(f"REPLACED_IN_PLACE: {path}")
        print(f"  old_payload={old_package_bytes} new_payload={candidate_bytes} growth={growth}")
        print(f"  correlated_directory_records={len(rows)}")
        print(f"  new_archive_sha256={digest_file(path)}")
        return "replaced"
    except Exception:
        if created and temp.exists():
            temp.unlink()
        raise

def main():
    if not CANDIDATE.is_file():
        raise RuntimeError(f"Arabic candidate missing: {CANDIDATE}")
    candidate = CANDIDATE.read_bytes()
    if hashlib.sha256(candidate).hexdigest() != CANDIDATE_SHA:
        raise RuntimeError("Arabic candidate SHA-256 mismatch")
    reports = [inspect_archive(p) for p in ARCHIVES]
    for r in reports:
        print(f"PRECHECK {r['path'].name}: bytes={r['bytes']} sha256={r['sha256']}")
        print(f"  LocalizationPackage headers={len(r['headers'])}")
        print(f"  French payload bytes={r['target']['payload_bytes']} sha256={r['target']['payload_sha256']}")
    # Validate both archives completely before writing either.
    for r in reports:
        if r["target"]["payload_sha256"] not in (SOURCE_SHA, CANDIDATE_SHA):
            raise RuntimeError(f"{r['path'].name}: target payload is neither audited French nor Arabic candidate")
    results = []
    for r in reports:
        results.append(replace_one(r, candidate))
    print("FINAL:", ", ".join(results))
    print("NOTE: byte-level replacement verified; game runtime/rendering remains untested.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("IN-PLACE REPLACEMENT ABORTED: " + str(exc))
