#!/usr/bin/env python3
"""Lightweight Alfresco backup: PostgreSQL dump + contentstore with dummy content.

Subcommands: dump-db, copy-content, all.  No dependencies besides PyYAML;
PostgreSQL is accessed through the pg_dump/psql binaries.
"""
import argparse
import concurrent.futures as cf
import csv
import fnmatch
import os
import shutil
import subprocess
import sys
import threading
from collections import defaultdict
from pathlib import Path

import yaml

MIME_QUERY = (
    "SELECT u.content_url, m.mimetype_str "
    "FROM alf_content_url u "
    "JOIN alf_content_data d ON d.content_url_id = u.id "
    "JOIN alf_mimetype m ON m.id = d.content_mimetype_id"
)


# Hard-coded and NOT configurable: Alfresco keeps configuration and customizations (Data Dictionary,
# models, workflows, scripts, user profiles, site settings) as text/XML/JavaScript content.
# These are always copied as-is, whatever the rules say.
PROTECTED_MIMETYPES = (
    "text/*",                  # text/plain, text/xml, text/javascript, text/html, text/css, ...
    "application/xml",         # (text/xml is covered by text/*)
    "*+xml",                   # image/svg+xml, application/atom+xml, ...
    "application/javascript",
    "application/x-javascript",
    "application/ecmascript",
    "application/json",
)


def is_protected(mimetype):
    m = (mimetype or "").lower().split(";")[0].strip()
    return any(fnmatch.fnmatchcase(m, pat) for pat in PROTECTED_MIMETYPES)


# ---------------------------------------------------------------- config
def load_config(path):
    base = Path(path).resolve().parent
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    cfg.setdefault("database", {})
    cfg.setdefault("paths", {})
    cfg.setdefault("unknown_mimetype", "copy")
    cfg.setdefault("orphans", "copy")
    cfg.setdefault("rules", [])
    for r in cfg["rules"]:
        d = Path(r["dummy"])
        r["dummy"] = d if d.is_absolute() else base / d
    return cfg


def validate_rules(cfg):
    if cfg["unknown_mimetype"] != "copy":
        raise SystemExit("unknown_mimetype: only 'copy' is supported")
    if cfg["orphans"] not in ("copy", "skip"):
        raise SystemExit("orphans must be 'copy' or 'skip'")
    for r in cfg["rules"]:
        if "match" not in r or "dummy" not in r:
            raise SystemExit(f"invalid rule (needs match and dummy): {r}")
        m = str(r["match"]).lower()
        if is_protected(m) or any(fnmatch.fnmatchcase(p.replace("*", "x"), m) for p in PROTECTED_MIMETYPES):
            print(f"WARNING: rule '{r['match']}' overlaps protected text/XML/JS mimetypes; "
                  "those files are always copied unchanged", file=sys.stderr)
        if not r["dummy"].is_file():
            raise SystemExit(f"dummy not found: {r['dummy']} (run gen_dummies.py)")


class RuleSet:
    """Exact match beats glob; among globs the longest (most specific) wins; then file order."""

    def __init__(self, rules):
        self.exact = {}
        self.globs = []
        for i, r in enumerate(rules):
            m = r["match"].lower()
            if any(c in m for c in "*?["):
                self.globs.append((-len(m), i, m, r["dummy"]))
            else:
                self.exact.setdefault(m, r["dummy"])
        self.globs.sort()
        self._cache = {}

    def lookup(self, mimetype):
        if not mimetype:
            return None
        m = mimetype.lower().split(";")[0].strip()
        if m in self._cache:
            return self._cache[m]
        res = self.exact.get(m)
        if res is None:
            for _, _, pat, dummy in self.globs:
                if fnmatch.fnmatchcase(m, pat):
                    res = dummy
                    break
        self._cache[m] = res
        return res


# ---------------------------------------------------------------- database
def _pg_env(db):
    env = os.environ.copy()
    pw_env = db.get("password_env")
    if db.get("password"):
        env["PGPASSWORD"] = str(db["password"])
    elif pw_env and pw_env in os.environ:
        env["PGPASSWORD"] = os.environ[pw_env]
    return env


def _pg_args(db):
    args = ["-h", str(db.get("host", "localhost")), "-p", str(db.get("port", 5432)),
            "-U", str(db.get("user", "alfresco"))]
    return args


def dump_db(cfg, outdir):
    db = cfg["database"]
    out = Path(outdir) / "alfresco.dump"
    cmd = ["pg_dump", "-Fc", *_pg_args(db), "-f", str(out), db.get("name", "alfresco")]
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, env=_pg_env(db))
    print(f"dump written: {out} ({out.stat().st_size} bytes)")
    return out


def iter_db_mimetypes(cfg):
    """Yield (content_url, mimetype) through psql with FETCH_COUNT (streaming)."""
    db = cfg["database"]
    cmd = ["psql", "-X", "-A", "-t", "-F", "\t", "-v", "FETCH_COUNT=20000",
           *_pg_args(db), "-d", db.get("name", "alfresco"), "-c", MIME_QUERY]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, env=_pg_env(db))
    for line in p.stdout:
        url, _, mime = line.rstrip("\n").partition("\t")
        yield url, mime
    if p.wait() != 0:
        raise SystemExit("psql failed while querying mimetypes")


# ---------------------------------------------------------------- contentstore
def url_to_rel(url):
    return url[len("store://"):] if url.startswith("store://") else url


def build_mime_map(pairs):
    sys_intern = sys.intern
    return {url_to_rel(u): sys_intern(m) for u, m in pairs}


def decide(rel, mime_map, rules, cfg):
    """Return (action, dummy|None, mimetype). action: copy | dummy | skip."""
    mime = mime_map.get(rel)
    if mime is None:
        return ("skip" if cfg["orphans"] == "skip" else "copy"), None, ""
    if is_protected(mime):
        return "copy", None, mime
    dummy = rules.lookup(mime)
    if dummy:
        return "dummy", dummy, mime
    return "copy", None, mime


def copy_content(cfg, outdir, mime_map, dry_run=False, workers=4, link=False, include_deleted=False):
    src = Path(cfg["paths"]["contentstore"])
    if not src.is_dir():
        raise SystemExit(f"contentstore not found: {src}")
    dst_root = Path(outdir) / "contentstore"
    rules = RuleSet(cfg["rules"])
    stats = defaultdict(lambda: {"files": 0, "orig": 0, "out": 0})
    lock = threading.Lock()
    manifest = []
    errors = []

    def work(path):
        rel = path.relative_to(src).as_posix()
        try:
            st = path.stat()
            action, dummy, mime = decide(rel, mime_map, rules, cfg)
            if action == "skip":
                out_size = 0
            elif action == "dummy":
                out_size = dummy.stat().st_size
            else:
                out_size = st.st_size
            if not dry_run and action != "skip":
                dst = dst_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if action == "dummy":
                    if dst.exists():
                        dst.unlink()
                    if link:
                        try:
                            os.link(dummy, dst)
                        except OSError:
                            shutil.copyfile(dummy, dst)
                    else:
                        shutil.copyfile(dummy, dst)
                    os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
                else:
                    shutil.copy2(path, dst)
            with lock:
                key = f"{action}:{mime or '-'}"
                s = stats[key]
                s["files"] += 1
                s["orig"] += st.st_size
                s["out"] += out_size
                manifest.append((rel, mime, action, st.st_size, out_size))
        except FileNotFoundError:
            with lock:
                errors.append((rel, "vanished during copy"))
        except OSError as e:
            with lock:
                errors.append((rel, str(e)))

    def files():
        for root, _, names in os.walk(src):
            for n in names:
                yield Path(root) / n

    with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        # submit in bounded batches to avoid materializing millions of futures
        it = files()
        pending = set()
        for p in it:
            pending.add(ex.submit(work, p))
            if len(pending) >= workers * 200:
                done, pending = cf.wait(pending, return_when=cf.FIRST_COMPLETED)
        cf.wait(pending)

    if include_deleted:
        deleted = src.parent / (src.name + ".deleted")
        if deleted.is_dir() and not dry_run:
            shutil.copytree(deleted, Path(outdir) / deleted.name, dirs_exist_ok=True)

    report(stats, errors, manifest, outdir, dry_run)
    return stats, errors


def report(stats, errors, manifest, outdir, dry_run):
    tot_o = sum(s["orig"] for s in stats.values())
    tot_n = sum(s["out"] for s in stats.values())
    print(f"\n{'action:mimetype':70} {'files':>8} {'original':>14} {'output':>14}")
    for k in sorted(stats, key=lambda k: -stats[k]["orig"]):
        s = stats[k]
        print(f"{k[:70]:70} {s['files']:8} {s['orig']:14} {s['out']:14}")
    print(f"{'TOTAL':70} {sum(s['files'] for s in stats.values()):8} {tot_o:14} {tot_n:14}")
    if tot_o:
        print(f"saved: {tot_o - tot_n} bytes ({100 * (tot_o - tot_n) / tot_o:.1f}%)"
              + (" [dry-run]" if dry_run else ""))
    for rel, msg in errors:
        print(f"WARNING {rel}: {msg}", file=sys.stderr)
    if not dry_run:
        mp = Path(outdir) / "manifest.csv"
        with open(mp, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["path", "mimetype", "action", "original_size", "output_size"])
            w.writerows(sorted(manifest))
        print(f"manifest: {mp}")


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["dump-db", "copy-content", "all"])
    ap.add_argument("-c", "--config", default="config.yaml")
    ap.add_argument("-o", "--output", help="sobrescreve paths.output")
    ap.add_argument("--dry-run", action="store_true", help="write nothing; only report")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--link", action="store_true", help="hardlink the dummies (saves space/inodes)")
    ap.add_argument("--include-deleted", action="store_true", help="also copy contentstore.deleted")
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    validate_rules(cfg)
    outdir = Path(a.output or cfg["paths"].get("output", "./backup"))
    if not a.dry_run:
        outdir.mkdir(parents=True, exist_ok=True)

    if a.command in ("dump-db", "all") and not a.dry_run:
        dump_db(cfg, outdir)
    if a.command in ("copy-content", "all"):
        print("querying mimetypes from the database...")
        mime_map = build_mime_map(iter_db_mimetypes(cfg))
        print(f"{len(mime_map)} content URLs with a mimetype")
        copy_content(cfg, outdir, mime_map, a.dry_run, a.workers, a.link, a.include_deleted)


if __name__ == "__main__":
    main()
