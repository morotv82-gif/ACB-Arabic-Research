#!/usr/bin/env python3
"""Read-only AArch64 direct-call cross-reference scan for ACB Recomp helpers."""
from __future__ import annotations
import json, struct, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
TARGET_NAMES = ["tm_gwstrdup_utf8", "tm_u2w", "tm_utf8_to_utf16"]
MASK64 = (1 << 64) - 1

def parse_elf(data):
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("Expected ELF64 little-endian")
    eh = struct.unpack_from("<16sHHIQQQIHHHHHH", data, 0)
    phoff, shoff = eh[5], eh[6]
    phentsize, phnum = eh[9], eh[10]
    shentsize, shnum, shstrndx = eh[11], eh[12], eh[13]
    segments = []
    for i in range(phnum):
        off = phoff + i * phentsize
        p_type, p_flags, p_offset, p_vaddr, _, p_filesz, _, _ = struct.unpack_from("<IIQQQQQQ", data, off)
        if p_type == 1 and (p_flags & 1) and p_filesz:
            segments.append((p_offset, p_vaddr, p_filesz))
    sections = []
    for i in range(shnum):
        off = shoff + i * shentsize
        sections.append(struct.unpack_from("<IIQQQQIIQQ", data, off))
    names_sec = sections[shstrndx]
    names = data[names_sec[4]:names_sec[4] + names_sec[5]]
    def cstr(buf, pos):
        end = buf.find(b"\0", pos)
        return buf[pos:end if end >= 0 else len(buf)].decode("utf-8", "replace")
    funcs = []
    for sec in sections:
        sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, sh_entsize = sec[1], sec[2], sec[3], sec[4], sec[5], sec[6], sec[9]
        if sh_type not in (2, 11) or not sh_entsize or sh_link >= len(sections):
            continue
        strsec = sections[sh_link]
        strtab = data[strsec[4]:strsec[4] + strsec[5]]
        for pos in range(sh_offset, sh_offset + sh_size, sh_entsize):
            if pos + 24 > len(data): break
            st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from("<IBBHQQ", data, pos)
            if (st_info & 0xf) == 2 and st_value and st_size:
                funcs.append((st_value, st_value + st_size, cstr(strtab, st_name), st_shndx))
    return segments, funcs

def main():
    out = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_helper_direct_call_xrefs.json"
    with zipfile.ZipFile(APK) as z:
        data = z.read(LIB)
    segments, funcs = parse_elf(data)
    targets = {}
    for name in TARGET_NAMES:
        matches = [f for f in funcs if f[2] == name]
        if not matches:
            raise RuntimeError("Target symbol not found: " + name)
        targets[name] = matches[0][0]
    hits = {name: [] for name in TARGET_NAMES}
    for fileoff, vaddr, size in segments:
        blob = data[fileoff:fileoff + size]
        aligned = (4 - (fileoff % 4)) % 4
        for rel in range(aligned, len(blob) - 3, 4):
            insn = struct.unpack_from("<I", blob, rel)[0]
            if (insn & 0xfc000000) != 0x94000000:
                continue
            imm = insn & 0x03ffffff
            if imm & 0x02000000:
                imm -= 0x04000000
            pc = vaddr + rel
            dest = (pc + (imm << 2)) & MASK64
            for name, target in targets.items():
                if dest == target:
                    caller = next((f for f in funcs if f[0] <= pc < f[1]), None)
                    hits[name].append({
                        "call_site": hex(pc), "caller": caller[2] if caller else None,
                        "caller_start": hex(caller[0]) if caller else None,
                        "instruction": hex(insn), "target": hex(target)
                    })
    report = {
        "status": "ACB_HELPER_DIRECT_CALL_XREF_SCAN_COMPLETE",
        "read_only": True, "apk_members_written": False,
        "architecture": "AArch64", "library_bytes": len(data),
        "executable_load_segments": len(segments),
        "function_symbols": len(funcs), "targets": {k: hex(v) for k, v in targets.items()},
        "direct_call_counts": {k: len(v) for k, v in hits.items()},
        "direct_calls": hits,
        "limitation": "Finds direct AArch64 BL calls only; does not resolve BLR, PLT indirection, function pointers, tail branches, or stripped/inlined callers."
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", report["status"], "| function symbols:", len(funcs),
          "| executable segments:", len(segments))
    for name in TARGET_NAMES:
        print("\nTARGET:", name, targets[name], "| direct callers:", len(hits[name]))
        for h in hits[name][:100]:
            print(" ", h["call_site"], "caller=", h["caller"], "caller_start=", h["caller_start"])
    print("\nReport:", out)
    print("APK and game files were not modified.")

if __name__ == "__main__":
    main()
