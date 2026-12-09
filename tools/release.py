"""Build a Moseng's Hassan release: the zip and its SHA256SUMS.txt, named as
Moseng's Backpack's updater expects them.

    python tools/release.py               # → dist/v<version>/
    python tools/release.py --publish     # … then gh release create

The version is package.json's "version"; the release is tagged v<version>.
The zip holds the committed files of the tag (or of HEAD before tagging) under
Moseng_Hassan/ (`git archive`): uncommitted changes are not in it. Steps:

  1. bump "version" in package.json, commit
  2. git tag -a v<version> -m "Moseng's Hassan <version>" ; git push origin <branch> v<version>
  3. python tools/release.py --publish   (needs the GitHub CLI, `gh auth login`)

--publish refuses unless the tag exists locally and on origin; it never pushes.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "ansanclay/Backpack-for-Houdini"
VERSION = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?$")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--publish", action="store_true", help="create the GitHub release with gh")
    ap.add_argument("--notes", type=Path, help="release notes (Markdown); default: GitHub's generated notes")
    args = ap.parse_args()

    version = str(json.loads((ROOT / "package.json").read_text(encoding="utf-8")).get("version") or "")
    if not VERSION.match(version):
        sys.exit("package.json has no MAJOR.MINOR.PATCH version")
    tag = "v" + version
    tagged = bool(git("tag", "-l", tag))
    if args.publish:
        if not tagged:
            sys.exit("tag %s doesn't exist: git tag -a %s -m \"…\"" % (tag, tag))
        if not git("ls-remote", "--tags", "origin", "refs/tags/%s" % tag):
            sys.exit("tag %s isn't on origin: git push origin %s" % (tag, tag))
    ref = tag if tagged else "HEAD"
    archived = json.loads(git("show", "%s:package.json" % ref)).get("version")
    if archived != version:
        sys.exit("%s's package.json says %s, not %s: commit the version first" % (ref, archived, version))
    if git("status", "--porcelain"):
        print("note: uncommitted changes are not in the zip (it is %s)" % ref)

    out = ROOT / "dist" / tag
    out.mkdir(parents=True, exist_ok=True)
    zip_path = out / ("MosengsHassan-%s.zip" % version)
    git("archive", "--format=zip", "--prefix=Moseng_Hassan/", "-o", str(zip_path), ref)
    sums = out / "SHA256SUMS.txt"
    sums.write_text("%s  %s\n" % (sha256(zip_path), zip_path.name), encoding="ascii", newline="\n")
    print("%s (from %s)\n%s" % (zip_path, ref, sums.read_text(encoding="ascii")))

    if args.publish:
        cmd = ["gh", "release", "create", tag, str(zip_path), str(sums), "--repo", REPO, "--verify-tag",
               "--title", "Moseng's Hassan %s" % version]
        cmd += ["--notes-file", str(args.notes)] if args.notes else ["--generate-notes"]
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
