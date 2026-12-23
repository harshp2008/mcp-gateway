#!/usr/bin/env python3
"""Who signed a phone-app APK: reads the APK Signing Block (schemes v2, v3, v3.1) and the v3 proof-of-rotation
lineage, with no Android SDK and nothing outside Python's standard library.

Used by `mcp-gateway app install` (gateway/app_install.py) to PIN the signer before an APK goes to a phone, and
checked against apksigner by scripts/release.sh. It does NOT verify the cryptographic signatures: Android does that
itself at install and refuses a broken one. What this adds is the pin: an APK whose signatures (whichever scheme
Android picks) are by any key other than the project's own is refused before it reaches the phone. That matters most
for a FIRST install, where Android has no earlier app to compare the key with.

  python3 -I gateway/apksig.py FILE.apk        print the signers per scheme and the lineage (SHA-256 of each cert)
  python3 -I gateway/apksig.py --pin OLD NEW FILE.apk   check_pin() below; prints "ok <signer> <lineage...>"

Format (all integers little-endian; "lp" = uint32 length prefix):
  ... [APK Signing Block] [Central Directory] [End of Central Directory]
  block: uint64 size | (uint64 len, uint32 id, value)* | uint64 size | "APK Sig Block 42"
  v2/v3/v3.1 value: lp( lp(signer)* )
  signer: lp(signed data) [v3: uint32 minSdk, uint32 maxSdk] lp(signatures) lp(public key)
  signed data: lp(lp(digest)*) lp(lp(cert DER)*) [v3: uint32 minSdk, uint32 maxSdk] lp(lp(uint32 id, value)*)
  lineage attribute 0x3ba06f8c: uint32 version, then lp(node)*; node: lp(lp(cert DER), uint32 alg) uint32 flags
                                uint32 alg lp(signature); oldest key first
"""
import hashlib, struct, sys

BLOCK_MAGIC = b"APK Sig Block 42"
V2, V3, V31 = 0x7109871A, 0xF05368C0, 0x1B93AD61
SCHEMES = {V2: "v2", V3: "v3", V31: "v3.1"}
LINEAGE_ATTR = 0x3BA06F8C
MAX_EOCD_SEARCH = 65535 + 22


class ApkSigError(ValueError):
    """The file is not an APK with a readable signing block."""


def _u32(b, o):
    if o + 4 > len(b):
        raise ApkSigError("truncated")
    return struct.unpack_from("<I", b, o)[0], o + 4


def _lp(b, o):
    n, o = _u32(b, o)
    if o + n > len(b):
        raise ApkSigError("length prefix runs past the data")
    return b[o:o + n], o + n


def _seq(b):
    """A sequence of length-prefixed items filling all of b."""
    out, o = [], 0
    while o < len(b):
        item, o = _lp(b, o)
        out.append(item)
    return out


def signing_block(f):
    """The raw id -> value pairs of the APK Signing Block of open binary file f."""
    f.seek(0, 2)
    size = f.tell()
    tail_len = min(size, MAX_EOCD_SEARCH)
    f.seek(size - tail_len)
    tail = f.read(tail_len)
    i = tail.rfind(b"PK\x05\x06")
    while i >= 0 and i + 22 + struct.unpack_from("<H", tail, i + 20)[0] != len(tail):
        i = tail.rfind(b"PK\x05\x06", 0, i)
    if i < 0:
        raise ApkSigError("not a ZIP file (no end of central directory)")
    cd_offset = struct.unpack_from("<I", tail, i + 16)[0]
    if cd_offset < 32 or cd_offset > size:
        raise ApkSigError("bad central directory offset")
    f.seek(cd_offset - 24)
    footer = f.read(24)
    if footer[8:] != BLOCK_MAGIC:
        raise ApkSigError("no APK Signing Block (not signed with v2 or later)")
    bsize = struct.unpack_from("<Q", footer, 0)[0]
    start = cd_offset - bsize - 8
    if bsize < 24 or start < 0 or bsize > 64 * 1024 * 1024:
        raise ApkSigError("bad APK Signing Block size")
    f.seek(start)
    blk = f.read(bsize + 8)
    if struct.unpack_from("<Q", blk, 0)[0] != bsize:
        raise ApkSigError("APK Signing Block sizes disagree")
    pairs, o, end = {}, 8, len(blk) - 24
    while o < end:
        if o + 12 > end:
            raise ApkSigError("truncated pair in the signing block")
        ln = struct.unpack_from("<Q", blk, o)[0]
        if ln < 4 or o + 8 + ln > end:
            raise ApkSigError("bad pair length in the signing block")
        pid = struct.unpack_from("<I", blk, o + 8)[0]
        pairs[pid] = blk[o + 12:o + 8 + ln]
        o += 8 + ln
    return pairs


def _sha(der):
    return hashlib.sha256(der).hexdigest()


def parse_lineage(value):
    """Proof-of-rotation attribute value -> [cert SHA-256, oldest first]."""
    _, o = _u32(value, 0)
    chain = []
    for node in _seq(value[o:]):
        signed, _ = _lp(node, 0)
        cert, _ = _lp(signed, 0)
        chain.append(_sha(cert))
    return chain


def parse_scheme(scheme_id, value):
    """-> [ {cert, certs, min_sdk, max_sdk, lineage} ] for each signer of one scheme block."""
    v3 = scheme_id in (V3, V31)
    signers_blob, _ = _lp(value, 0)
    out = []
    for signer in _seq(signers_blob):
        signed, o = _lp(signer, 0)
        min_sdk = max_sdk = None
        if v3:
            min_sdk, o = _u32(signer, o)
            max_sdk, o = _u32(signer, o)
        _digests, so = _lp(signed, 0)
        certs_blob, so = _lp(signed, so)
        certs = [_sha(c) for c in _seq(certs_blob)]
        if not certs:
            raise ApkSigError("a signer without a certificate")
        if v3:
            _, so = _u32(signed, so)
            _, so = _u32(signed, so)
        lineage = []
        attrs, so = _lp(signed, so)
        for a in _seq(attrs):
            aid, ao = _u32(a, 0)
            if aid == LINEAGE_ATTR:
                lineage = parse_lineage(a[ao:])
        out.append({"cert": certs[0], "certs": certs, "min_sdk": min_sdk, "max_sdk": max_sdk, "lineage": lineage})
    if not out:
        raise ApkSigError(f"the {SCHEMES[scheme_id]} block has no signer")
    return out


def read(path):
    """-> {"v2": [...], "v3": [...], "v3.1": [...]} (only the schemes present)."""
    with open(path, "rb") as f:
        pairs = signing_block(f)
    res = {name: parse_scheme(sid, pairs[sid]) for sid, name in SCHEMES.items() if sid in pairs}
    if not res:
        raise ApkSigError("the signing block holds no v2/v3 signature")
    return res


def check_pin(info, old, new):
    """Is every signature of this APK by the project's key? `old` = the 0.2..0.4.1 cert, `new` = the 2026 cert
    (SHA-256 hex). Accepted, exactly:
      * every signer of every scheme is `old` with no lineage (an APK from before the rotation), or
      * signers are `old` or `new`; every `new` signer (v3/v3.1) carries the lineage [old, new] exactly; at least one
        v3/v3.1 signer is `new` (the rotated APK: v2 by the old key, v3 by the new key + proof of rotation).
    -> (ok, effective signer cert, lineage, reason). The effective signer is the one Android 9+ uses (v3.1 if present,
    else v3, else v2), with the lineage it carries."""
    old, new = old.lower(), new.lower()
    allc = [(name, s) for name, ss in info.items() for s in ss]
    for name, s in allc:
        if len(s["certs"]) != 1:
            return False, "", [], f"{name} signer has a certificate chain; refused"
        if s["cert"] not in (old, new):
            return False, s["cert"], s["lineage"], f"{name} signer {s['cert'][:16]}... is not this project's key"
        if s["cert"] == new and s["lineage"] != [old, new]:
            return False, s["cert"], s["lineage"], f"{name} signer is the new key without the lineage old -> new"
        if s["cert"] == old and s["lineage"] not in ([], [old]):
            return False, s["cert"], s["lineage"], f"{name} signer is the old key but carries a lineage; refused"
    top = info.get("v3.1") or info.get("v3") or info.get("v2")
    if len(top) != 1:
        return False, "", [], "more than one signer in the highest scheme; refused"
    eff = top[0]
    if "v3" in info or "v3.1" in info:
        if eff["cert"] == new and eff["lineage"] == [old, new]:
            return True, new, [old, new], "rotated: new key with the lineage old -> new"
    if all(s["cert"] == old for _, s in allc):
        return True, old, [old], "old key (from before the rotation)"
    return False, eff["cert"], eff["lineage"], "the signers are a mix this project never makes; refused"


def main(argv):
    if len(argv) == 4 and argv[0] == "--pin":
        # scripts/release.sh: --pin OLD NEW FILE -> "ok <effective signer> <lineage ...>" or exit 1 with the reason
        try:
            ok, eff, lineage, why = check_pin(read(argv[3]), argv[1], argv[2])
        except (ApkSigError, OSError) as e:
            print(f"apksig: {e}", file=sys.stderr)
            return 1
        if not ok:
            print(f"apksig: {why}", file=sys.stderr)
            return 1
        print("ok", eff, *lineage)
        return 0
    if len(argv) != 1:
        print(__doc__)
        return 2
    try:
        info = read(argv[0])
    except (ApkSigError, OSError) as e:
        print(f"apksig: {e}", file=sys.stderr)
        return 1
    for name, ss in info.items():
        for i, s in enumerate(ss, 1):
            rng = f" sdk {s['min_sdk']}..{s['max_sdk']}" if s["min_sdk"] is not None else ""
            print(f"{name} signer #{i}: {s['cert']}{rng}")
            for j, c in enumerate(s["lineage"], 1):
                print(f"  lineage #{j}: {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
