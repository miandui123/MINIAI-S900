"""Restore the pinned archive on an ephemeral machine. Never log signed URLs or key material."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build
import r2

REPO = "miandui123/MINIAI-S900"
API = "https://api.github.com/repos/" + REPO
UNIT = 128 * 1024 * 1024
INDEX = json.loads((ROOT / "ci/inputs-84.json").read_bytes())


def api(path, token, binary=False):
    import requests
    headers = {"Authorization": "Bearer " + token, "Accept": "application/octet-stream" if binary else "application/vnd.github+json"}
    for delay in (0, 2, 5, 10, 20):
        time.sleep(delay)
        try:
            res = requests.get(API + path, headers=headers, allow_redirects=False, timeout=(15, 120))
            if binary and res.status_code == 302:
                link = res.headers["Location"]
                u = urlsplit(link)
                if u.scheme != "https" or not (u.hostname or "").endswith(".githubusercontent.com"):
                    raise RuntimeError("Invalid download origin")
                res = requests.get(link, timeout=(15, 180), allow_redirects=False)
            if res.status_code == 200:
                return res.content if binary else res.json()
        except requests.RequestException:
            pass
    raise RuntimeError("GitHub release request failed: " + path)


def release_map(token):
    release = api("/releases/tags/" + INDEX["tag"], token)
    if release["tag_name"] != INDEX["tag"]:
        raise RuntimeError("Unexpected dependency tag")
    assets = {}
    for page in range(1, 12):
        items = api("/releases/%d/assets?per_page=100&page=%d" % (release["id"], page), token)
        for a in items:
            if a["state"] == "uploaded":
                assets[a["name"]] = a["id"]
        if len(items) < 100:
            return assets
    raise RuntimeError("Unexpected release size")


def decrypt(entry, sealed, key):
    if len(sealed) != entry["size"] or build.sha(sealed) != entry["sha256"]:
        raise ValueError("Invalid asset " + entry["name"])
    aad = b"MINIAI-S900/1.1.84/" + entry["name"].encode("ascii")
    return AESGCM(key).decrypt(sealed[:12], sealed[12:], aad)


def reconstruct(target, work, fetch, *, development=False):
    work = work.resolve()
    if work.is_relative_to(ROOT) or work.exists():
        raise ValueError("Use a fresh external directory")
    work.mkdir(mode=0o700)
    archive = work / "original.tar.gz"
    archive.write_bytes(fetch(INDEX["package"]))
    inputs = work / "inputs"
    build.provision(archive, inputs)
    out = work / "out"
    out.mkdir()
    if not development:
        blob = build.signed_archive(inputs)
        if blob != archive.read_bytes():
            raise ValueError("Archive drift")
        (out / build.release()["filename"]).write_bytes(blob)
        print("Byte-identical signed desktop package", len(blob), flush=True)
    else:
        print("Verified signed 1.1.84 input for isolated development", flush=True)
    if target == "desktop":
        return
    r2.provision(inputs)
    selector = json.loads(fetch(INDEX["selector"]))
    if set(selector) != {"LEGACY_HOST"}:
        raise ValueError("Unexpected unit fields")
    (inputs / "unit.local.json").write_text(json.dumps(selector))
    if shutil.disk_usage(work).free < INDEX["bytes"] + 4 * 1024**3:
        raise RuntimeError("Insufficient temporary space")
    digest = hashlib.sha256()
    base = work / "verify.img.building"
    parts = INDEX["parts"]
    if len(parts) * UNIT != INDEX["bytes"]:
        raise ValueError("Unexpected shard layout")
    with base.open("xb") as f, ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(0, len(parts), 4):
            for frame in pool.map(fetch, parts[i:i+4]):
                block = subprocess.run(["zstd", "-qdc"], input=frame,
                                       stdout=subprocess.PIPE, check=True).stdout
                if len(block) != UNIT:
                    raise ValueError("Incomplete image block")
                digest.update(block)
                f.write(block)
            if (i+4) % 16 == 0:
                print("Restored blocks", i+4, flush=True)
    if digest.hexdigest() != INDEX["base_sha256"]:
        raise ValueError("Seed mismatch")
    print("Verified complete factory seed", digest.hexdigest(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=["desktop", "tf", "ssd"])
    parser.add_argument("work", type=Path)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    token = os.environ.pop("GH_TOKEN")
    key = base64.b64decode(os.environ.pop("MINIAI_KEY"), validate=True)
    ids = release_map(token)

    def download(entry):
        return decrypt(entry, api("/releases/assets/%d" % ids[entry["name"]], token, True), key)

    reconstruct(args.target, args.work, download, development=args.development)
