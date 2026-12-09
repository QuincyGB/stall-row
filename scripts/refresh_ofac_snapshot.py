#!/usr/bin/env python3
"""Refresh the Solana section of app/data/ofac_crypto_addresses.json
from the official OFAC SDN advanced XML (sdn_advanced.xml).

Why the advanced XML and NOT sdn.csv: the CSV's remarks fields
truncate on long entries — entry 57978 (RASHEVSKYI, Dmytro) ends
mid-field at "Digital Currency Address - " in the CSV, silently
dropping his two Solana addresses. The advanced XML carries Solana
addresses as structured features (FeatureType "Digital Currency
Address - SOL"), so nothing is lost. Verified 2026-12-06 (Round 2
item 17 research): exactly 4 Solana features across 3 SDN entries.

The XML is ~129 MB, so it is streamed with iterparse (never loaded
as a DOM, never regexed) in two passes:
  pass 1 — the publication date (DateOfIssue), the FeatureType ID
           whose label is "Digital Currency Address - SOL" (resolved
           from the file's own reference list, not hard-coded), and
           each SanctionsEntry's program (the SanctionsMeasure with
           SanctionsTypeID="1" carries the program in its Comment).
  pass 2 — every DistinctParty carrying a SOL feature: the address
           (VersionDetail text, case preserved — base58 is
           case-significant), the party's primary documented name,
           and its program from pass 1.

Fail-loud contract: on a non-200 download, unparseable XML, a
missing SOL FeatureType, or ZERO extracted SOL features, the script
exits non-zero and leaves the data file untouched — an empty
extraction is an upstream change to investigate, never "no Solana
addresses are sanctioned". The diff against the previously bundled
set (added / dropped addresses) is always printed before writing.

Usage:
  python3 scripts/refresh_ofac_snapshot.py [--xml sdn_advanced.xml]
          [--data app/data/ofac_crypto_addresses.json]
Without --xml the file is downloaded from SOURCE_URL (free, no key).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

SOURCE_URL = "https://www.treasury.gov/ofac/downloads/sanctions/1.0/sdn_advanced.xml"
SOL_LABEL = "Digital Currency Address - SOL"

NS = "{https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ADVANCED_XML}"


def _text(el, tag):
    child = el.find(NS + tag)
    return child.text.strip() if child is not None and child.text else None


def pass1(source) -> tuple[str, str, dict[str, str]]:
    """(publication_date, sol_feature_type_id, {profile_id: program})."""
    pub_date = None
    sol_ft_id = None
    programs: dict[str, str] = {}
    for _event, el in ET.iterparse(source, events=("end",)):
        if el.tag == NS + "DateOfIssue" and pub_date is None:
            y, m, d = _text(el, "Year"), _text(el, "Month"), _text(el, "Day")
            if y and m and d:
                pub_date = f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
            el.clear()
        elif el.tag == NS + "FeatureType":
            if (el.text or "").strip() == SOL_LABEL:
                sol_ft_id = el.get("ID")
            el.clear()
        elif el.tag == NS + "SanctionsEntry":
            profile_id = el.get("ProfileID")
            program = None
            for measure in el.iter(NS + "SanctionsMeasure"):
                if measure.get("SanctionsTypeID") == "1":
                    comment = measure.find(NS + "Comment")
                    if comment is not None and comment.text:
                        program = comment.text.strip()
                        break
            if profile_id and program:
                programs[profile_id] = program
            el.clear()
    if pub_date is None:
        raise RuntimeError("sdn_advanced.xml: no DateOfIssue found")
    if sol_ft_id is None:
        raise RuntimeError(
            f"sdn_advanced.xml: no FeatureType labelled {SOL_LABEL!r} — "
            "upstream schema change; refusing to guess an ID"
        )
    return pub_date, sol_ft_id, programs


def _primary_name(party) -> str:
    """The party's primary documented name, formatted as the SDN
    search site shows it: SURNAME, Given for multi-part names."""
    for identity in party.iter(NS + "Identity"):
        if identity.get("Primary") != "true":
            continue
        for alias in identity.iter(NS + "Alias"):
            if alias.get("Primary") != "true":
                continue
            parts = [
                (v.text or "").strip()
                for v in alias.iter(NS + "NamePartValue")
                if (v.text or "").strip()
            ]
            if not parts:
                return "unknown"
            if len(parts) == 1:
                return parts[0].upper()
            return f"{parts[0].upper()}, {' '.join(parts[1:])}"
    return "unknown"


def pass2(source, sol_ft_id: str, programs: dict[str, str]) -> list[dict]:
    records: dict[str, dict] = {}
    for _event, el in ET.iterparse(source, events=("end",)):
        if el.tag != NS + "DistinctParty":
            continue
        addresses = []
        for feature in el.iter(NS + "Feature"):
            if feature.get("FeatureTypeID") != sol_ft_id:
                continue
            for detail in feature.iter(NS + "VersionDetail"):
                if detail.text and detail.text.strip():
                    addresses.append(detail.text.strip())
        if addresses:
            entry_id = el.get("FixedRef")
            name = _primary_name(el)
            program = programs.get(entry_id)
            for addr in addresses:
                rec = records.setdefault(
                    addr,
                    {"address": addr, "entry_name": name, "program": program,
                     "entry_id": entry_id},
                )
                # Keep every attribution if an address is ever shared.
                if rec["entry_name"] != name and name not in rec["entry_name"]:
                    rec["entry_name"] = f"{rec['entry_name']}; {name}"
        el.clear()
    return [records[a] for a in sorted(records)]


def extract(source_factory) -> tuple[str, list[dict]]:
    pub_date, sol_ft_id, programs = pass1(source_factory())
    records = pass2(source_factory(), sol_ft_id, programs)
    return pub_date, records


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--xml", help="local sdn_advanced.xml (default: download)")
    ap.add_argument(
        "--data",
        default=str(Path(__file__).resolve().parent.parent / "app" / "data" / "ofac_crypto_addresses.json"),
        help="snapshot JSON to update (only its Solana section is rewritten)",
    )
    args = ap.parse_args()

    if args.xml:
        xml_path = Path(args.xml)
        if not xml_path.exists():
            print(f"error: {xml_path} not found", file=sys.stderr)
            return 1
        factory = lambda: open(xml_path, "rb")  # noqa: E731
    else:
        tmp = Path("/tmp/sdn_advanced.xml")
        print(f"downloading {SOURCE_URL} …", file=sys.stderr)
        req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "stall-row-snapshot-refresh"})
        with urllib.request.urlopen(req, timeout=300) as resp:
            if resp.status != 200:
                print(f"error: download returned HTTP {resp.status}", file=sys.stderr)
                return 1
            with open(tmp, "wb") as fh:
                while chunk := resp.read(1 << 20):
                    fh.write(chunk)
        factory = lambda: open(tmp, "rb")  # noqa: E731

    try:
        pub_date, records = extract(factory)
    except (ET.ParseError, RuntimeError) as e:
        print(f"error: extraction failed: {e}", file=sys.stderr)
        return 1
    if not records:
        print(
            "error: ZERO Solana features extracted — treating this as an "
            "upstream change to investigate, NOT as an empty sanctions "
            "list. Data file left untouched.",
            file=sys.stderr,
        )
        return 1

    data_path = Path(args.data)
    data = json.loads(data_path.read_text())
    old = {r["address"] for r in data.get("solana_addresses", []) if isinstance(r, dict)}
    new = {r["address"] for r in records}
    for addr in sorted(new - old):
        print(f"ADDED   {addr}")
    for addr in sorted(old - new):
        print(f"DROPPED {addr}  <-- previously listed; eyeball before committing")
    for r in records:
        print(f"  {r['address']}  {r['entry_name']} ({r['program']}, entry {r['entry_id']})")

    data["solana_addresses"] = records
    data["solana_source_url"] = SOURCE_URL
    data["solana_snapshot_date"] = pub_date
    data_path.write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {len(records)} Solana addresses, snapshot date {pub_date}, to {data_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
