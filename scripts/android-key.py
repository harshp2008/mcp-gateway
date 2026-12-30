#!/usr/bin/env python3
"""The phone app's signing key: make the 2026 release key once, and check the key files (docs/RELEASING.md,
"Signing key"). Main laptop only. It never prints, logs or copies a password anywhere but the files named here.

  python3 -I scripts/android-key.py create   ONCE: new key + rotation lineage old -> new + backups. Refuses to run
                                             when any of the files already exists (a second key would lock phones
                                             out: they accept only the key that signed their installed app).
  python3 -I scripts/android-key.py check    the files exist, are private (0600), the passwords open the keystores,
                                             the lineage goes old -> new, and the backups are identical copies.

Files (all chmod 600, outside the repository):
  ~/.config/mcpgw-android/signing.keystore          the OLD key (0.2 .. 0.4.1; a copy of a debug key, so its password
                                                    is Android's public debug default, alias androiddebugkey). Kept:
                                                    it signs the lineage and the v2 block of every rotated APK.
                                                    `create` reads that password from MCPGW_OLD_STORE_PASS (it is
                                                    not written in this repository); `check` reads it from the
                                                    properties file.
  ~/.config/mcpgw-android/release-2026.keystore     the NEW key: PKCS12, RSA 4096, 100 years, alias mcpgw-release-2026
  ~/.config/mcpgw-android/release-2026.properties   the NEW key's password (random, 64 characters) and the paths of
                                                    both keys and the lineage; the Android build reads only this
  ~/.config/mcpgw-android/release-2026.lineage      proof of rotation: the old key signed "the new key replaces me"
  ~/mcp-gateway-backups/mcpgw-android-release-2026.{keystore,properties,lineage}   the backups
"""
import hashlib, os, secrets, shutil, subprocess, sys

CFG = os.path.expanduser("~/.config/mcpgw-android")
BACKUP = os.path.expanduser("~/mcp-gateway-backups")
OLD_KS = os.path.join(CFG, "signing.keystore")
OLD_ALIAS = "androiddebugkey"
# The old key's password is the public Android debug default (audit D7: the reason for the new key). Not written here.
OLD_PASS = os.environ.get("MCPGW_OLD_STORE_PASS", "")
NEW_KS = os.path.join(CFG, "release-2026.keystore")
PROPS = os.path.join(CFG, "release-2026.properties")
LINEAGE = os.path.join(CFG, "release-2026.lineage")
NEW_ALIAS = "mcpgw-release-2026"
DNAME = "CN=MCP Gateway app release key 2026, O=harshp2008"
FILES = {NEW_KS: "mcpgw-android-release-2026.keystore", PROPS: "mcpgw-android-release-2026.properties",
         LINEAGE: "mcpgw-android-release-2026.lineage"}


# Print an error and exit.
def die(msg):
    print(f"android-key: {msg}", file=sys.stderr)
    sys.exit(1)


# The newest Android SDK build-tools folder.
def build_tools():
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or os.path.expanduser("~/Android/Sdk")
    bt = os.path.join(sdk, "build-tools")
    try:
        best = sorted(os.listdir(bt), key=lambda v: [int(x) if x.isdigit() else 0 for x in v.split(".")])[-1]
    except (OSError, IndexError):
        die(f"no Android SDK build-tools under {sdk} (set ANDROID_HOME)")
    tool = os.path.join(bt, best, "apksigner")
    if not os.access(tool, os.X_OK):
        die(f"{tool} missing")
    return tool


def run(cmd, env_extra):
    """Passwords go only through the child's environment (never argv, never output)."""
    env = dict(os.environ, **env_extra)
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        # keytool and apksigner never echo a password; still show only their last lines
        die(f"{os.path.basename(cmd[0])} failed: " + (r.stderr or r.stdout).strip().splitlines()[-1][:300])
    return r.stdout


# The key's properties file.
def read_props(path=PROPS):
    p = {}
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            p[k.strip()] = v.strip()
    return p


# The fingerprint of a key's certificate.
def cert_sha256(ks, alias, pw_env, pw):
    out = run(["keytool", "-exportcert", "-keystore", ks, "-alias", alias, "-storepass:env", pw_env, "-rfc"],
              {pw_env: pw})
    import base64
    der = base64.b64decode("".join(l for l in out.splitlines() if l and "CERTIFICATE" not in l))
    return hashlib.sha256(der).hexdigest()


# Make a file readable by the owner only.
def private(path):
    os.chmod(path, 0o600)


# Make the release signing key once, with its rotation record and a backup.
def create():
    for f in (NEW_KS, PROPS, LINEAGE) + tuple(os.path.join(BACKUP, b) for b in FILES.values()):
        if os.path.exists(f):
            die(f"{f} already exists: refusing to make a second key (it would lock phones out). "
                "To check the existing one: python3 -I scripts/android-key.py check")
    if not OLD_PASS:
        die("set MCPGW_OLD_STORE_PASS to the old key's password (Android's debug default) for the rotation")
    if not os.path.isfile(OLD_KS):
        die(f"the old key {OLD_KS} is missing: it must sign the rotation (copy it back from "
            f"{BACKUP}/mcpgw-android-signing.keystore)")
    apksigner = build_tools()
    os.makedirs(CFG, mode=0o700, exist_ok=True)
    os.makedirs(BACKUP, mode=0o700, exist_ok=True)
    old_umask = os.umask(0o077)
    try:
        pw = secrets.token_urlsafe(48)          # 64 characters, 384 bits; never printed
        with open(PROPS, "x") as f:
            f.write("# mcp-gateway phone app release signing. SECRET: chmod 600, never commit, never paste anywhere.\n"
                    "# Made by scripts/android-key.py create; read by android/app/build.gradle.kts (docs/RELEASING.md).\n"
                    f"storeFile={NEW_KS}\nstorePassword={pw}\nkeyAlias={NEW_ALIAS}\nkeyPassword={pw}\n"
                    f"oldStoreFile={OLD_KS}\noldStorePassword={OLD_PASS}\noldKeyAlias={OLD_ALIAS}\n"
                    f"oldKeyPassword={OLD_PASS}\nlineageFile={LINEAGE}\n")
        private(PROPS)
        run(["keytool", "-genkeypair", "-keystore", NEW_KS, "-storetype", "PKCS12", "-alias", NEW_ALIAS,
             "-keyalg", "RSA", "-keysize", "4096", "-sigalg", "SHA256withRSA", "-validity", "36500",
             "-dname", DNAME, "-storepass:env", "MCPGW_NEW_PASS", "-keypass:env", "MCPGW_NEW_PASS"],
            {"MCPGW_NEW_PASS": pw})
        private(NEW_KS)
        run([apksigner, "rotate", "--out", LINEAGE,
             "--old-signer", "--ks", OLD_KS, "--ks-key-alias", OLD_ALIAS, "--ks-pass", "env:MCPGW_OLD_PASS",
             "--key-pass", "env:MCPGW_OLD_PASS",
             "--new-signer", "--ks", NEW_KS, "--ks-key-alias", NEW_ALIAS, "--ks-pass", "env:MCPGW_NEW_PASS",
             "--key-pass", "env:MCPGW_NEW_PASS"],
            {"MCPGW_OLD_PASS": OLD_PASS, "MCPGW_NEW_PASS": pw})
        private(LINEAGE)
        for src, name in FILES.items():
            dst = os.path.join(BACKUP, name)
            shutil.copyfile(src, dst)
            private(dst)
    finally:
        os.umask(old_umask)
    print("made the 2026 release key (no secret is shown):")
    check()


# Check that the key files are present, private and consistent.
def check():
    problems = []
    for f in (OLD_KS, NEW_KS, PROPS, LINEAGE):
        if not os.path.isfile(f):
            problems.append(f"missing: {f}")
        elif os.stat(f).st_mode & 0o077:
            problems.append(f"not private (chmod 600): {f}")
    if problems:
        die("; ".join(problems))
    p = read_props()
    for k in ("storeFile", "storePassword", "keyAlias", "keyPassword", "oldStoreFile", "oldStorePassword",
              "oldKeyAlias", "oldKeyPassword", "lineageFile"):
        if not p.get(k):
            die(f"{PROPS} has no {k}")
    old = cert_sha256(p["oldStoreFile"], p["oldKeyAlias"], "MCPGW_OLD_PASS", p["oldStorePassword"])
    new = cert_sha256(p["storeFile"], p["keyAlias"], "MCPGW_NEW_PASS", p["storePassword"])
    apksigner = build_tools()
    out = run([apksigner, "lineage", "--in", p["lineageFile"], "--print-certs"], {})
    chain = [l.split(":", 1)[1].strip().lower() for l in out.splitlines() if "certificate SHA-256 digest" in l]
    print(f"old key cert SHA-256  {old}")
    print(f"new key cert SHA-256  {new}")
    print(f"lineage               {' -> '.join(c[:12] for c in chain)}")
    if chain != [old, new]:
        die(f"the lineage is not old -> new ({chain})")
    for src, name in FILES.items():
        dst = os.path.join(BACKUP, name)
        if not os.path.isfile(dst):
            die(f"backup missing: {dst}")
        if os.stat(dst).st_mode & 0o077:
            die(f"backup not private (chmod 600): {dst}")
        if open(src, "rb").read() != open(dst, "rb").read():
            die(f"backup differs from the file in use: {dst}")
    print(f"backups               {BACKUP}/mcpgw-android-release-2026.* (identical, 0600)")
    print("check ok")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "create":
        create()
    elif cmd == "check":
        check()
    else:
        print(__doc__)
        sys.exit(2)
