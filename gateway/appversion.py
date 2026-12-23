#!/usr/bin/env python3
"""One version number for the gateway and the phone app (docs/UPDATES.md, "Version numbers").

The VERSION file at the top of the repository is the only place a version is written. The gateway uses it as is.
The Android build (android/app/build.gradle.kts) asks this file for the app's versionName and versionCode, so the
app always carries the same number as the gateway release it ships in, and its versionCode only ever goes up.

versionCode = major * 10,000,000 + minor * 100,000 + patch * 1,000 + stage
  stage   dev builds      1 .. 199   (commits since the last release tag)
          alpha.N       200 + N      (N = 0 .. 199)
          beta.N        400 + N
          rc.N          600 + N
          release           900
  limits  major <= 209, minor <= 99, patch <= 99 (Android's versionCode must stay below 2,100,000,000)
  e.g.    0.5.0 -> 500900    0.5.0-beta.2 -> 500402    0.5.1-dev.3 -> 501003    1.2.3 -> 10203900

Which build is which:
  release  HEAD is exactly the commit of tag v<VERSION> and nothing is changed: versionName = VERSION.
  dev      anything else: versionName = <X.Y.Z>-dev.<N>+<sha>[.dirty], N = commits since the newest v* tag
           (1 .. 199). When v<VERSION> is already released (the file was not bumped yet), a dev build counts as the
           NEXT patch (X.Y.Z+1), so it is never older than the release it was built after.
  .dirty   uncommitted changes: the build still works but prints a loud warning; never publish such a build.

  python3 -I gateway/appversion.py [--repo DIR]            name, code, kind (human)
  python3 -I gateway/appversion.py [--repo DIR] --json     the same as JSON
  python3 -I gateway/appversion.py [--repo DIR] --gradle   key=value lines for build.gradle.kts
  python3 -I gateway/appversion.py --code VERSION          the versionCode of a version string
"""
import json, os, re, subprocess, sys

VERSION_RE = re.compile(r"^(\d{1,3})\.(\d{1,2})\.(\d{1,2})(?:-(alpha|beta|rc)\.(\d{1,3}))?$")
DEV_RE = re.compile(r"^(\d{1,3})\.(\d{1,2})\.(\d{1,2})-dev\.(\d{1,3})(?:\+[0-9A-Za-z.]+)?$")
STAGE_BASE = {"alpha": 200, "beta": 400, "rc": 600}
RELEASE_STAGE = 900
MAX_MAJOR, MAX_MINOR, MAX_PATCH, MAX_N = 209, 99, 99, 199


class VersionError(ValueError):
    """A version string this scheme cannot turn into a versionCode."""


def code_of(major, minor, patch, stage):
    """The versionCode for these parts; raises VersionError outside the limits."""
    if not (0 <= major <= MAX_MAJOR and 0 <= minor <= MAX_MINOR and 0 <= patch <= MAX_PATCH):
        raise VersionError(f"{major}.{minor}.{patch} is outside the limits (major <= {MAX_MAJOR}, minor and patch <= 99)")
    if not (1 <= stage <= RELEASE_STAGE):
        raise VersionError(f"stage {stage} is outside 1..{RELEASE_STAGE}")
    return major * 10_000_000 + minor * 100_000 + patch * 1_000 + stage


def parse(v):
    """'0.5.0' / '0.5.0-beta.2' / '0.5.1-dev.3+abc' -> (major, minor, patch, stage). Raises VersionError."""
    s = str(v).strip()
    s = s[1:] if s[:1] in ("v", "V") else s
    m = VERSION_RE.match(s)
    if m:
        major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if m.group(4):
            n = int(m.group(5))
            if n > MAX_N:
                raise VersionError(f"{s}: {m.group(4)} number must be 0..{MAX_N}")
            stage = STAGE_BASE[m.group(4)] + n
        else:
            stage = RELEASE_STAGE
        return major, minor, patch, stage
    m = DEV_RE.match(s)
    if m:
        n = int(m.group(4))
        if not 1 <= n <= MAX_N:
            raise VersionError(f"{s}: dev number must be 1..{MAX_N}")
        return int(m.group(1)), int(m.group(2)), int(m.group(3)), n
    raise VersionError(f"{s!r} is not X.Y.Z, X.Y.Z-alpha|beta|rc.N or X.Y.Z-dev.N")


def version_code(v):
    """The versionCode of a version string."""
    return code_of(*parse(v))


def _git(repo, *a):
    r = subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout.strip()


def describe(repo):
    """What a build of the checkout at `repo` is: {name, code, kind, version, sha, dirty, commits, warnings}."""
    version = open(os.path.join(repo, "VERSION")).read().strip()
    major, minor, patch, stage = parse(version)
    if stage < RELEASE_STAGE and stage < STAGE_BASE["alpha"]:
        raise VersionError(f"VERSION must be a release or alpha/beta/rc number, not {version!r}")
    warnings = []
    rc, head = _git(repo, "rev-parse", "HEAD")
    if rc != 0:
        # Not a git checkout (an unpacked archive): only a dev build can be made, and it says so.
        return {"version": version, "name": f"{major}.{minor}.{patch}-dev.1+nogit", "kind": "dev",
                "code": code_of(major, minor, patch, 1), "sha": "", "dirty": False, "commits": 1,
                "warnings": ["not a git checkout: built as dev.1"]}
    sha = head[:7]
    _, porcelain = _git(repo, "status", "--porcelain")
    dirty = bool(porcelain)
    tag = f"v{version}"
    rc, tag_commit = _git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}")
    tag_commit = tag_commit if rc == 0 else ""
    if tag_commit == head and not dirty:
        return {"version": version, "name": version, "kind": "release", "code": code_of(major, minor, patch, stage),
                "sha": sha, "dirty": False, "commits": 0, "warnings": []}
    released = bool(tag_commit) and _git(repo, "merge-base", "--is-ancestor", tag_commit, head)[0] == 0
    if released:
        if patch >= MAX_PATCH:
            raise VersionError(f"{version} is released and patch {patch} cannot be bumped; set VERSION to the next minor")
        patch += 1
        warnings.append(f"VERSION {version} is already released (tag {tag}); this dev build counts as "
                        f"{major}.{minor}.{patch}. Bump VERSION before the next release.")
    rc, desc = _git(repo, "describe", "--tags", "--match", "v[0-9]*", "--long", "HEAD")
    m = re.search(r"-(\d+)-g[0-9a-f]+$", desc) if rc == 0 else None
    if m:
        n = int(m.group(1))
    else:
        n = int(_git(repo, "rev-list", "--count", "HEAD")[1] or 1)
    if n > MAX_N:
        warnings.append(f"{n} commits since the last tag; the dev number stops at {MAX_N}")
    n = min(max(n, 1), MAX_N)
    if dirty:
        warnings.append("uncommitted changes: this is a .dirty build; never publish it")
    name = f"{major}.{minor}.{patch}-dev.{n}+{sha}" + (".dirty" if dirty else "")
    return {"version": version, "name": name, "kind": "dev", "code": code_of(major, minor, patch, n), "sha": sha,
            "dirty": dirty, "commits": n, "warnings": warnings}


def main(argv):
    repo = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    if "--repo" in argv:
        repo = argv[argv.index("--repo") + 1]
    try:
        if "--code" in argv:
            print(version_code(argv[argv.index("--code") + 1]))
            return 0
        d = describe(repo)
    except (VersionError, OSError, IndexError, subprocess.SubprocessError) as e:
        print(f"appversion: {e}", file=sys.stderr)
        return 2
    if "--json" in argv:
        print(json.dumps(d, sort_keys=True))
    elif "--gradle" in argv:
        print(f"name={d['name']}\ncode={d['code']}\nkind={d['kind']}\ndirty={'true' if d['dirty'] else 'false'}")
        for w in d["warnings"]:
            print(f"warning={w}")
    else:
        print(f"{d['name']} (versionCode {d['code']}, {d['kind']} build)")
        for w in d["warnings"]:
            print(f"warning: {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
