"""Refresh-script extraction tests (Round 3 item 11): the Solana
section of the OFAC snapshot must come from sdn_advanced.xml
features, never from sdn.csv (whose truncated remarks drop 2 of the
4 listed Solana addresses). Fixture XML mirrors the advanced
schema's real shape, including a Rashevskyi-shaped entry carrying
two SOL features."""

import importlib.util
import json
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "refresh_ofac_snapshot.py"
_spec = importlib.util.spec_from_file_location("refresh_ofac_snapshot", _SCRIPT)
refresh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(refresh)

NS = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ADVANCED_XML"

FIXTURE = f"""<?xml version="1.0" encoding="utf-8"?>
<Sanctions xmlns="{NS}" Version="3">
  <DateOfIssue CalendarTypeID="1"><Year>2026</Year><Month>12</Month><Day>8</Day></DateOfIssue>
  <ReferenceValueSets>
    <FeatureTypeValues>
      <FeatureType ID="1167" FeatureTypeGroupID="1">Digital Currency Address - SOL</FeatureType>
      <FeatureType ID="999" FeatureTypeGroupID="1">Digital Currency Address - XBT</FeatureType>
    </FeatureTypeValues>
  </ReferenceValueSets>
  <DistinctParties>
    <DistinctParty FixedRef="57978">
      <Profile ID="57978" PartySubTypeID="4">
        <Identity ID="49477" FixedRef="57978" Primary="true" False="false">
          <Alias FixedRef="57978" AliasTypeID="1403" Primary="true" LowQuality="false">
            <DocumentedName ID="90305" FixedRef="57978" DocNameStatusID="1">
              <DocumentedNamePart><NamePartValue NamePartGroupID="1" ScriptID="215" ScriptStatusID="1" Acronym="false">Rashevskyi</NamePartValue></DocumentedNamePart>
              <DocumentedNamePart><NamePartValue NamePartGroupID="2" ScriptID="215" ScriptStatusID="1" Acronym="false">Dmytro</NamePartValue></DocumentedNamePart>
            </DocumentedName>
          </Alias>
        </Identity>
        <Feature ID="98893" FeatureTypeID="1167">
          <FeatureVersion ID="96448" ReliabilityID="1"><Comment /><VersionDetail DetailTypeID="1432">Fc1EwQUZyTEagaDvA1utHXCcZNyG1x2PLt2DfNu1cJdH</VersionDetail></FeatureVersion>
          <IdentityReference IdentityID="49477" IdentityFeatureLinkTypeID="1" />
        </Feature>
        <Feature ID="98904" FeatureTypeID="1167">
          <FeatureVersion ID="96459" ReliabilityID="1"><Comment /><VersionDetail DetailTypeID="1432">FuCC7GoYwt5TsNTjWL23Xx9UKCvC18chjMEFPL3vJDCC</VersionDetail></FeatureVersion>
          <IdentityReference IdentityID="49477" IdentityFeatureLinkTypeID="1" />
        </Feature>
        <Feature ID="99000" FeatureTypeID="999">
          <FeatureVersion ID="96500" ReliabilityID="1"><Comment /><VersionDetail DetailTypeID="1432">bc1qnotsolana</VersionDetail></FeatureVersion>
          <IdentityReference IdentityID="49477" IdentityFeatureLinkTypeID="1" />
        </Feature>
      </Profile>
    </DistinctParty>
  </DistinctParties>
  <SanctionsEntries>
    <SanctionsEntry ID="57978" ProfileID="57978" ListID="1550">
      <SanctionsMeasure ID="1" SanctionsTypeID="1705"><DatePeriod CalendarTypeID="1" /></SanctionsMeasure>
      <SanctionsMeasure ID="2" SanctionsTypeID="1"><Comment>CYBER4</Comment><DatePeriod CalendarTypeID="1" /></SanctionsMeasure>
    </SanctionsEntry>
  </SanctionsEntries>
</Sanctions>
"""

EMPTY_FIXTURE = FIXTURE.replace('FeatureTypeID="1167"', 'FeatureTypeID="999"')


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_extracts_both_sol_features_from_one_entry(tmp_path):
    xml = _write(tmp_path, "sdn_advanced.xml", FIXTURE)
    pub_date, records = refresh.extract(lambda: open(xml, "rb"))
    assert pub_date == "2026-12-08"
    addrs = {r["address"] for r in records}
    assert addrs == {
        "Fc1EwQUZyTEagaDvA1utHXCcZNyG1x2PLt2DfNu1cJdH",
        "FuCC7GoYwt5TsNTjWL23Xx9UKCvC18chjMEFPL3vJDCC",
    }
    assert all(r["entry_name"] == "RASHEVSKYI, Dmytro" for r in records)
    assert all(r["program"] == "CYBER4" for r in records)


def test_zero_sol_features_fails_loud_and_leaves_data_untouched(tmp_path, monkeypatch):
    xml = _write(tmp_path, "sdn_advanced.xml", EMPTY_FIXTURE)
    data = tmp_path / "snapshot.json"
    original = json.dumps({"addresses": [], "solana_addresses": [{"address": "keepme"}]})
    data.write_text(original)
    monkeypatch.setattr(
        "sys.argv",
        ["refresh_ofac_snapshot.py", "--xml", str(xml), "--data", str(data)],
    )
    assert refresh.main() == 1
    assert data.read_text() == original


def test_bundled_snapshot_has_exactly_the_four_verified_addresses():
    from app.services import verdict as verdict_svc

    solana = verdict_svc.SNAPSHOT["solana_addresses"]
    assert set(solana) == {
        "42RLPACwZPx3vYYmxSueqsogfynBDqXK298EDsNoyoHi",
        "Fc1EwQUZyTEagaDvA1utHXCcZNyG1x2PLt2DfNu1cJdH",
        "FuCC7GoYwt5TsNTjWL23Xx9UKCvC18chjMEFPL3vJDCC",
        "6wjqWWra8ombzaw6VHrG5xpQ972jCYF6bbHiFCbWmr4U",
    }
    assert solana["42RLPACwZPx3vYYmxSueqsogfynBDqXK298EDsNoyoHi"]["program"] == "ILLICIT-DRUGS-EO14059"
    assert solana["6wjqWWra8ombzaw6VHrG5xpQ972jCYF6bbHiFCbWmr4U"]["program"] == "SDGT"
    assert verdict_svc.SNAPSHOT["solana_snapshot_date"] == "2026-12-08"
    # EVM section untouched.
    assert verdict_svc.SNAPSHOT["count"] == 91
