"""Lockfile install verdict — OSV advisories joined to CISA KEV.

Stdlib only. Parses exact pinned versions from common lockfiles, then
joins caller-fetched OSV advisory records + a CISA KEV catalog snapshot.
Fail-closed rules (company-lookup pattern: named sources, no invented
pick, upstream failure != clean):
- unpinned / URL / VCS / local entries are "unresolved", never guessed;
- a package with no OSV result supplied is "not_checked", never clean;
- "no_known_advisories" requires an OSV check that returned empty AND
  a KEV snapshot to join against;
- restricted-licence OSV sources (Chainguard/Wolfi, CC-BY-NC-ND) are
  dropped and counted, and their presence makes the package
  "indeterminate" rather than clean;
- HTTP 429, or 403 indicating rate limiting/automated access, is a
  hard stop: RateLimitStop, no retry, no lower-rate continuation.

deps.dev is an adapter that is OFF by default (see README terms gate:
Google API Terms prohibit a substantially-same API / selling API
content unless permitted; only deps.dev-generated data is CC-BY 4.0,
aggregated registry data keeps upstream terms).
"""
from __future__ import annotations
import asyncio, json, re, time, tomllib
from datetime import datetime, timezone

from ..rpc import UpstreamError
from urllib.parse import quote

MAX_BYTES = 2_000_000
MAX_PACKAGES = 2000
OSV_ECOSYSTEM = {"npm": "npm", "pypi": "PyPI", "cargo": "crates.io",
                 "go": "Go", "rubygems": "RubyGems"}
# Per OSV data-sources page (read 2026-12-16): licence is per source.
ADVISORY_LICENCE = {"GHSA": ("GitHub Advisory Database", "CC-BY 4.0"),
                    "PYSEC": ("PyPI Advisory Database", "CC-BY 4.0"),
                    "GO": ("Go Vulnerability Database", "CC-BY 4.0"),
                    "RUSTSEC": ("Rust Advisory Database", "CC0 1.0"),
                    "CVE": ("NVD/CVEListV5 via OSV", "CC-BY 4.0")}
RESTRICTED_PREFIXES = ("CGA-",)  # Chainguard/Wolfi CC-BY-NC-ND 4.0

class RateLimitStop(UpstreamError): pass

def _check_status(status, body=""):
    if status == 429:
        raise RateLimitStop("upstream 429: hard stop, no retry")
    if status == 403 and re.search(r"rate|automat|bot|limit|blocked", str(body), re.I):
        raise RateLimitStop("upstream 403 rate/automation block: hard stop")
    if status != 200:
        raise UpstreamError(f"upstream answered {status}")

def _pkg(eco, name, version, resolved=True, reason=None):
    d = {"ecosystem": eco, "name": name, "version": version, "resolved": resolved}
    if reason: d["unresolved_reason"] = reason
    return d

def parse_lockfile(filename: str, text: str) -> dict:
    if len(text.encode()) > MAX_BYTES: raise ValueError("lockfile too large")
    fn = filename.lower().rsplit("/", 1)[-1]
    parsers = {"package-lock.json": _npm, "requirements.txt": _requirements,
               "cargo.lock": _cargo, "poetry.lock": _poetry,
               "go.mod": _gomod, "gemfile.lock": _gemfile,
               "pipfile.lock": _pipfile}
    if fn not in parsers: raise ValueError(f"unsupported lockfile: {fn}")
    pkgs = parsers[fn](text)
    seen, out = set(), []
    for p in pkgs:  # keep distinct versions; drop exact duplicates only
        k = (p["ecosystem"], p["name"], p["version"], p["resolved"])
        if k not in seen: seen.add(k); out.append(p)
    if len(out) > MAX_PACKAGES: raise ValueError("too many packages")
    return {"format": fn, "packages": out,
            "unresolved_count": sum(1 for p in out if not p["resolved"])}

def _npm(text):
    data = json.loads(text); out = []
    packages = data.get("packages")
    if isinstance(packages, dict) and packages:
        for path, meta in packages.items():
            if not path or not isinstance(meta, dict): continue
            name = meta.get("name") or path.rsplit("node_modules/", 1)[-1]
            ver, resolved = meta.get("version"), meta.get("resolved") or ""
            if meta.get("link") or resolved.startswith(("file:", "git", "http")) and "registry" not in resolved and ".tgz" not in resolved:
                out.append(_pkg("npm", name, ver, False, "non-registry source"))
            elif not ver: out.append(_pkg("npm", name, None, False, "no version"))
            else: out.append(_pkg("npm", name, str(ver)))
        return out
    for name, meta in (data.get("dependencies") or {}).items():
        ver = (meta or {}).get("version")
        out.append(_pkg("npm", name, str(ver) if ver else None, bool(ver),
                        None if ver else "no version"))
    return out

def _requirements(text):
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip().rstrip("\\").strip()
        if not line or line.startswith("-"): continue
        line = line.split(";")[0].strip()  # drop environment marker
        line = re.sub(r"\s*--hash=\S+", "", line)
        m = re.fullmatch(r"([A-Za-z0-9_.-]+)(\[[^\]]*\])?\s*==\s*([^\s,]+)", line)
        if m: out.append(_pkg("pypi", re.sub(r"[-_.]+", "-", m.group(1)).lower(), m.group(3)))
        else:
            name = re.split(r"[\s<>=!~\[@]", line)[0] or line[:40]
            out.append(_pkg("pypi", name.lower(), None, False, "not exactly pinned (==)"))
    return out

def _cargo(text):
    out = []
    for p in tomllib.loads(text).get("package", []):
        src = p.get("source") or ""
        if src.startswith("git+") or not src:
            out.append(_pkg("cargo", p["name"], p.get("version"), False, "git/local source"))
        else: out.append(_pkg("cargo", p["name"], str(p["version"])))
    return out

def _poetry(text):
    out = []
    for p in tomllib.loads(text).get("package", []):
        src = (p.get("source") or {}).get("type")
        if src in ("git", "directory", "file", "url"):
            out.append(_pkg("pypi", p["name"].lower(), p.get("version"), False, f"{src} source"))
        else: out.append(_pkg("pypi", p["name"].lower(), str(p["version"])))
    return out

def _pipfile(text):
    data, out = json.loads(text), []
    for section in ("default", "develop"):
        for name, meta in (data.get(section) or {}).items():
            ver = str((meta or {}).get("version") or "")
            if ver.startswith("=="): out.append(_pkg("pypi", name.lower(), ver[2:]))
            else: out.append(_pkg("pypi", name.lower(), None, False, "not exactly pinned"))
    return out

def _gomod(text):
    out, in_block = [], False
    for line in text.splitlines():
        s = line.split("//")[0].strip()
        if s.startswith("replace"):  # replaced modules are not registry versions
            m = re.search(r"replace\s+(\S+)", s)
            if m: out.append(_pkg("go", m.group(1), None, False, "replace directive"))
            continue
        if s == "require (": in_block = True; continue
        if in_block and s == ")": in_block = False; continue
        m = re.fullmatch(r"(?:require\s+)?(\S+)\s+(v\S+)", s)
        if m and (in_block or s.startswith("require")):
            out.append(_pkg("go", m.group(1), m.group(2)))
    replaced = {p["name"] for p in out if not p["resolved"]}
    return [p for p in out if p["name"] not in replaced or not p["resolved"]]

def _gemfile(text):
    out, in_specs = [], False
    for line in text.splitlines():
        if line.strip() == "specs:": in_specs = True; continue
        if in_specs and line and not line.startswith(" "): in_specs = False
        m = re.fullmatch(r"    ([A-Za-z0-9_.-]+) \(([^)]+)\)", line)
        if in_specs and m: out.append(_pkg("rubygems", m.group(1), m.group(2)))
    return out

def kev_index(catalog: dict) -> dict:
    """{CVE: entry} from a CISA KEV JSON snapshot (CC0)."""
    idx = {}
    for v in catalog.get("vulnerabilities", []):
        if v.get("cveID"): idx[v["cveID"].upper()] = v
    return idx

def assess(parsed: dict, osv_by_key: dict | None, kev: dict | None,
           depsdev_by_key: dict | None = None) -> dict:
    """osv_by_key: {(eco,name,version): [detailed OSV records]} — a key
    present with [] means checked-empty; absent means not checked."""
    rows, worst = [], "no_known_advisories"
    rank = {"no_known_advisories": 0, "indeterminate": 1, "advisories": 2, "known_exploited": 3}
    for p in parsed["packages"]:
        key = (p["ecosystem"], p["name"], p["version"])
        row = dict(p)
        if not p["resolved"]:
            row["status"] = "indeterminate"
        elif osv_by_key is None or key not in osv_by_key or kev is None:
            row["status"] = "indeterminate"
            row["reason"] = "OSV result or KEV snapshot missing — not checked, not clean"
        else:
            advs, dropped = [], 0
            for rec in osv_by_key[key]:
                rid = str(rec.get("id") or "")
                if rid.startswith(RESTRICTED_PREFIXES): dropped += 1; continue
                aliases = [a for a in rec.get("aliases", []) if isinstance(a, str)]
                cves = [x.upper() for x in [rid] + aliases if x.upper().startswith("CVE-")]
                src, lic = ADVISORY_LICENCE.get(rid.split("-")[0], ("OSV.dev (source licence unverified)", "unknown"))
                adv = {"id": rid, "aliases": aliases, "source": src, "licence": lic,
                       "modified": rec.get("modified")}
                if lic != "unknown" and rec.get("summary"): adv["summary"] = rec["summary"]
                hits = [kev[c] for c in cves if c in kev]
                adv["known_exploited"] = bool(hits)
                if hits: adv["kev"] = [{"cve": h["cveID"], "date_added": h.get("dateAdded"),
                                        "due_date": h.get("dueDate"),
                                        "ransomware": h.get("knownRansomwareCampaignUse")} for h in hits]
                advs.append(adv)
            row["advisories"] = advs
            if dropped: row["restricted_records_dropped"] = dropped
            if any(a["known_exploited"] for a in advs): row["status"] = "known_exploited"
            elif advs: row["status"] = "advisories"
            elif dropped: row["status"] = "indeterminate"
            else: row["status"] = "no_known_advisories"
        if depsdev_by_key and key in depsdev_by_key:
            d = depsdev_by_key[key]
            row["deps_dev"] = {"licenses": d.get("licenses") or [],
                               "attestations": [{"type": a.get("type"), "verified": a.get("verified"),
                                                 "source_repository": a.get("sourceRepository")}
                                                for a in d.get("attestations", [])],
                               "note": "licence data is not legal advice; verify independently"}
        rows.append(row)
        if rank[row["status"]] > rank[worst]: worst = row["status"]
    if not rows: worst = "indeterminate"
    return {"verdict": worst, "format": parsed["format"], "packages": rows,
            "counts": {s: sum(1 for r in rows if r["status"] == s) for s in rank},
            "attribution": "OSV.dev per-source advisories (see each record); CISA KEV (CC0); "
                           "deps.dev disabled pending terms review",
            "limits": "Known-advisory check only: absence of an advisory is not proof a "
                      "version is safe. KEV covers CVEs CISA lists as exploited, not all exploitation."}


KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
OSV_BASE = "https://api.osv.dev"
_kev_cache = {"at": 0.0, "etag": None, "index": None, "version": None}
_advisory_cache = {}
_kev_lock = asyncio.Lock()

def clear_cache():
    _kev_cache.update(at=0.0, etag=None, index=None, version=None)
    _advisory_cache.clear()

async def _kev(client):
    async with _kev_lock:
        if _kev_cache["index"] is not None and time.monotonic()-_kev_cache["at"] < 86400:
            return _kev_cache["index"], _kev_cache["version"]
        headers={"User-Agent":"Verdict Row lockfile-verdict"}
        if _kev_cache["etag"]: headers["If-None-Match"]=_kev_cache["etag"]
        try: r=await client.get(KEV_URL,headers=headers,timeout=60)
        except Exception as e: raise UpstreamError("CISA KEV unreachable") from e
        if r.status_code==304 and _kev_cache["index"] is not None:
            _kev_cache["at"]=time.monotonic(); return _kev_cache["index"],_kev_cache["version"]
        _check_status(r.status_code, r.text[:500])
        data=r.json(); idx=kev_index(data)
        if not idx: raise UpstreamError("CISA KEV snapshot empty — fail closed")
        _kev_cache.update(at=time.monotonic(),etag=r.headers.get("etag"),index=idx,version=data.get("catalogVersion"))
        return idx,_kev_cache["version"]

async def _osv(client, packages):
    todo=[p for p in packages if p["resolved"]]; out={}; detail_count=0
    for i in range(0,len(todo),100):
        batch=todo[i:i+100]
        queries=[{"package":{"ecosystem":OSV_ECOSYSTEM[p["ecosystem"]],"name":p["name"]},"version":p["version"]} for p in batch]
        ids=[[] for _ in batch]; pending=list(range(len(batch))); tokens={}
        for _ in range(5):
            if not pending: break
            qs=[]
            for j in pending:
                q=dict(queries[j]);
                if j in tokens: q["page_token"]=tokens[j]
                qs.append(q)
            try: r=await client.post(f"{OSV_BASE}/v1/querybatch",json={"queries":qs},headers={"User-Agent":"Verdict Row lockfile-verdict"},timeout=60)
            except Exception as e: raise UpstreamError("OSV unreachable") from e
            _check_status(r.status_code,r.text[:500]); data=r.json(); results=(data or {}).get("results")
            if not isinstance(results,list) or len(results)!=len(pending): raise UpstreamError("OSV querybatch shape mismatch — fail closed")
            nxt=[]
            for j,res in zip(pending,results):
                ids[j]+=[v["id"] for v in (res or {}).get("vulns",[]) if v.get("id")]
                if (res or {}).get("next_page_token"): tokens[j]=res["next_page_token"]; nxt.append(j)
            pending=nxt
        if pending: raise UpstreamError("OSV pagination exceeded cap — fail closed")
        for p,pids in zip(batch,ids):
            recs=[]
            for vid in pids:
                if vid not in _advisory_cache:
                    detail_count+=1
                    if detail_count>300: raise ValueError("too many advisories in one lockfile; split the check")
                    try: r=await client.get(f"{OSV_BASE}/v1/vulns/{quote(vid,safe='')}",headers={"User-Agent":"Verdict Row lockfile-verdict"},timeout=60)
                    except Exception as e: raise UpstreamError("OSV unreachable") from e
                    _check_status(r.status_code,r.text[:500]); data=r.json()
                    if not isinstance(data,dict) or data.get("id")!=vid: raise UpstreamError("OSV vuln record mismatch — fail closed")
                    _advisory_cache[vid]=data
                recs.append(_advisory_cache[vid])
            out[(p["ecosystem"],p["name"],p["version"])]=recs
    return out

async def lockfile_verdict(client, filename, content):
    parsed=parse_lockfile(filename,content)
    kev,version=await _kev(client)
    osv=await _osv(client,parsed["packages"])
    result=assess(parsed,osv,kev)
    result["sources"]=[{"source":"osv","status":"ok"},{"source":"cisa_kev","status":"ok","catalog_version":version}]
    result["checked_at"]=datetime.now(timezone.utc).isoformat()
    return result
