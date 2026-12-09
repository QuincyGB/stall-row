"""Next-20 #3/#4: multichain Counterparty Report — Ethereum mainnet
and Solana subjects on the existing report routes.

Offline: one MockTransport plays the Ethereum RPC + eth Blockscout
+ GoPlus (recording the chain_id it was screened with), the public
Solana JSON-RPC (balance / account / token accounts / signatures /
parsed transactions), the base fixtures, and the fleet siblings.
"""

import json

import httpx
import pytest

import app.main as main
from app.blockscout import Blockscout
from app.config import load_settings
from app.rpc import Rpc
from app.services import counterparty, counterparty_deep, counterparty_solana, flaglist, indexfeed
from tests.fixtures import ADDR, OTHER, _blockscout_v2, _rpc_result, make_handler

S = load_settings()

ETH_RPC_URL = "https://ethereum-rpc.publicnode.com"
ETH_SCOUT_URL = "https://eth.blockscout.com"
SOL_RPC_URL = "https://api.mainnet-beta.solana.com"

SOL_ADDR = "FeyyAfoCbn1psQ6x8gxN8YQbXZVpTSibZwP6mkXckXUJ"
FUNDER = "DDucv2DeUsTsg1rfAcWAnUSUVpqfdHEzxX66ARB2JYVg"
OTHER_SOL = "6BYHTZHFPuhFjKSCmtGtkKbRmhfEhNc57ENPqGyzqqRB"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
SYSTEM_PROGRAM = "11111111111111111111111111111111"

GOPLUS_CLEAN = {
    "code": 1,
    "message": "ok",
    "result": {
        "cybercrime": "0",
        "phishing_activities": "0",
        "sanctioned": "0",
        "number_of_malicious_contracts_created": "0",
        "contract_address": "0",
        "data_source": "",
    },
}

SIGS = [
    {"signature": "sig-newest", "blockTime": 1796013694, "err": None},
    {"signature": "sig-oldest", "blockTime": 1700000000, "err": None},
]


def _sol_tx(sig: str):
    if sig == "sig-newest":
        # FUNDER -> subject: +10_000_000 lamports and +12_500_000 USDC raw.
        return {
            "blockTime": 1796013694,
            "transaction": {
                "message": {
                    "accountKeys": [
                        {"pubkey": FUNDER},
                        {"pubkey": SOL_ADDR},
                        {"pubkey": SYSTEM_PROGRAM},
                    ],
                    "instructions": [],
                }
            },
            "meta": {
                "preBalances": [10_000_000_000, 30_563_438, 1],
                "postBalances": [9_985_000_000, 40_563_438, 1],
                "preTokenBalances": [
                    {"accountIndex": 3, "mint": USDC_MINT, "owner": FUNDER,
                     "uiTokenAmount": {"amount": "20000000", "decimals": 6}},
                ],
                "postTokenBalances": [
                    {"accountIndex": 3, "mint": USDC_MINT, "owner": FUNDER,
                     "uiTokenAmount": {"amount": "7500000", "decimals": 6}},
                    {"accountIndex": 4, "mint": USDC_MINT, "owner": SOL_ADDR,
                     "uiTokenAmount": {"amount": "12500000", "decimals": 6}},
                ],
            },
        }
    # subject -> OTHER_SOL: -5_000_000 lamports out.
    return {
        "blockTime": 1700000000,
        "transaction": {
            "message": {
                "accountKeys": [{"pubkey": SOL_ADDR}, {"pubkey": OTHER_SOL}],
                "instructions": [],
            }
        },
        "meta": {
            "preBalances": [40_563_438, 1_000],
            "postBalances": [35_563_438, 5_001_000],
            "preTokenBalances": [],
            "postTokenBalances": [],
        },
    }


def _solana_rpc_result(method: str, params: list):
    if method == "getBalance":
        return {"context": {"slot": 1}, "value": 40_563_438}
    if method == "getAccountInfo":
        return {
            "context": {"slot": 1},
            "value": {
                "data": ["", "base64"],
                "executable": False,
                "lamports": 40_563_438,
                "owner": SYSTEM_PROGRAM,
                "space": 0,
            },
        }
    if method == "getTokenAccountsByOwner":
        selector = params[1] if len(params) > 1 else {}
        if selector.get("programId") == TOKEN_2022_PROGRAM:
            return {"context": {"slot": 1}, "value": []}
        return {
            "context": {"slot": 1},
            "value": [
                {
                    "pubkey": "Ata1111111111111111111111111111111111111111",
                    "account": {
                        "data": {
                            "parsed": {
                                "info": {
                                    "mint": USDC_MINT,
                                    "tokenAmount": {
                                        "amount": "12500000",
                                        "decimals": 6,
                                        "uiAmountString": "12.5",
                                    },
                                }
                            }
                        }
                    },
                }
            ],
        }
    if method == "getSignaturesForAddress":
        return SIGS
    if method == "getTransaction":
        return _sol_tx(params[0])
    raise AssertionError(f"unmocked solana method {method}")


def _client(record: dict):
    fixtures_handler = make_handler()
    siblings = {
        "token-verdict-production.up.railway.app": {"verdict": "SOLID", "score": 9.0},
        "lock-smith-production.up.railway.app": {"verdict": "SECURE"},
        "list-smith-production.up.railway.app": {"grade": "A"},
    }

    def handler(request):
        host = request.url.host
        if host == "ethereum-rpc.publicnode.com":
            body = json.loads(request.content)
            result = _rpc_result(body["method"], body.get("params", []))
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}
            )
        if host == "eth.blockscout.com":
            assert "page_size" not in str(request.url), (
                "eth Blockscout rejects page_size — the client must omit it"
            )
            data = _blockscout_v2(request.url.path)
            if data is None:
                return httpx.Response(404, json={"message": "not found"})
            return httpx.Response(200, json=data)
        if host == "api.gopluslabs.io":
            record.setdefault("goplus_chain_ids", []).append(
                request.url.params.get("chain_id")
            )
            return httpx.Response(200, json=GOPLUS_CLEAN)
        if host == "api.mainnet-beta.solana.com":
            body = json.loads(request.content)
            result = _solana_rpc_result(body["method"], body.get("params", []))
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}
            )
        if host in siblings:
            if host == "token-verdict-production.up.railway.app":
                record["token_verdict_payload"] = json.loads(request.content)
            return httpx.Response(200, json=siblings[host])
        return fixtures_handler(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _clear_goplus_cache():
    flaglist._cache.clear()
    yield
    flaglist._cache.clear()


def _store(tmp_path):
    return indexfeed.IndexStore(str(tmp_path / "idx.db"))


# --- chain vocabulary ---------------------------------------------------


def test_normalize_chain_aliases():
    assert counterparty.normalize_chain(None) == "base"
    assert counterparty.normalize_chain("") == "base"
    assert counterparty.normalize_chain("base") == "base"
    assert counterparty.normalize_chain("eip155:8453") == "base"
    assert counterparty.normalize_chain("ethereum") == "ethereum"
    assert counterparty.normalize_chain("ETH") == "ethereum"
    assert counterparty.normalize_chain("mainnet") == "ethereum"
    assert counterparty.normalize_chain("eip155:1") == "ethereum"
    assert counterparty.normalize_chain("solana") == "solana"
    assert counterparty.normalize_chain("SOL") == "solana"
    assert counterparty.normalize_chain("polygon") is None
    assert counterparty.normalize_chain("bitcoin") is None


def test_report_chain_validation_helper():
    chain, err = main._report_chain_or_422("ethereum", ADDR, None)
    assert (chain, err) == ("ethereum", None)
    chain, err = main._report_chain_or_422("solana", SOL_ADDR, USDC_MINT)
    assert (chain, err) == ("solana", None)
    # A Solana subject on an EVM report and vice versa are 422s.
    chain, err = main._report_chain_or_422("solana", ADDR, None)
    assert chain is None and err.status_code == 422
    chain, err = main._report_chain_or_422("ethereum", SOL_ADDR, None)
    assert chain is None and err.status_code == 422
    chain, err = main._report_chain_or_422("polygon", ADDR, None)
    assert chain is None and err.status_code == 422
    chain, err = main._report_chain_or_422("solana", SOL_ADDR, ADDR)
    assert chain is None and err.status_code == 422


@pytest.mark.asyncio
async def test_evm_builder_rejects_solana_chain(tmp_path):
    client = _client({})
    rpc = Rpc(client, S.rpc_url)
    scout = Blockscout(client, S.blockscout_base_url)
    async with client:
        with pytest.raises(ValueError):
            await counterparty.run_counterparty(
                client, rpc, scout, _store(tmp_path), pay_to=ADDR, chain="solana",
                secret="test-secret",
            )


# --- #3: Ethereum mainnet -----------------------------------------------


@pytest.mark.asyncio
async def test_mainnet_report_reads_mainnet(tmp_path):
    record: dict = {}
    client = _client(record)
    rpc = Rpc(client, ETH_RPC_URL)
    scout = Blockscout(client, ETH_SCOUT_URL, page_size_param=False)
    async with client:
        out = await counterparty.run_counterparty(
            client, rpc, scout, _store(tmp_path),
            pay_to=ADDR, chain="ethereum", secret="test-secret",
        )
    assert out["chain"] == "ethereum"
    assert out["network"] == "eip155:1"
    assert "Ethereum mainnet" in out["limits"]
    assert "wallet" in out["legs_ok"]
    wallet = out["legs"]["wallet"]["result"]
    assert wallet["eth_balance"] == "0.042"  # eth Blockscout / RPC fixture value
    # GoPlus was screened with the Ethereum chain id, and the cited
    # source URL names it.
    assert record["goplus_chain_ids"] == ["1"]
    sanctions = out["legs"]["sanctions"]["result"]
    assert sanctions["second_source"]["source_url"].endswith("chain_id=1")
    assert sanctions["status"] == "no_match"


@pytest.mark.asyncio
async def test_mainnet_deep_profile_screens_with_chain_id_1(tmp_path):
    record: dict = {}
    client = _client(record)
    rpc = Rpc(client, ETH_RPC_URL)
    scout = Blockscout(client, ETH_SCOUT_URL, page_size_param=False)
    async with client:
        out = await counterparty_deep.run_counterparty_deep(
            client, rpc, scout, _store(tmp_path),
            pay_to=ADDR, chain="ethereum", secret="test-secret",
        )
    assert out["chain"] == "ethereum"
    assert out["tier"] == "deep"
    cps = {c["address"]: c for c in out["deep"]["counterparties"]}
    assert OTHER.lower() in cps  # fixture transfer OTHER -> ADDR (USDC)
    assert cps[OTHER.lower()]["flagged_goplus"] is False
    assert record["goplus_chain_ids"], "goplus was consulted"
    assert set(record["goplus_chain_ids"]) == {"1"}


@pytest.mark.asyncio
async def test_base_report_still_labels_base_and_screens_8453(tmp_path):
    record: dict = {}
    client = _client(record)
    rpc = Rpc(client, S.rpc_url)
    scout = Blockscout(client, S.blockscout_base_url)
    async with client:
        out = await counterparty.run_counterparty(
            client, rpc, scout, _store(tmp_path),
            pay_to=ADDR, secret="test-secret",
        )
    assert out["chain"] == "base"
    assert out["network"] == "eip155:8453"
    assert out["limits"] == counterparty.LIMITS  # base text unchanged
    assert record["goplus_chain_ids"] == ["8453"]


# --- #4: Solana ----------------------------------------------------------


@pytest.mark.asyncio
async def test_solana_report(tmp_path):
    record: dict = {}
    client = _client(record)
    sol_rpc = Rpc(client, SOL_RPC_URL)
    async with client:
        out = await counterparty_solana.run_counterparty_solana(
            client, sol_rpc, _store(tmp_path),
            pay_to=SOL_ADDR, token_address=USDC_MINT, secret="test-secret",
        )
    assert out["chain"] == "solana"
    assert out["network"] == "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"
    assert "wallet" in out["legs_ok"]
    wallet = out["legs"]["wallet"]["result"]
    assert wallet["sol_balance"] == "0.040563438"
    assert wallet["sol_balance_lamports"] == "40563438"
    assert wallet["token_balances"][0]["mint"] == USDC_MINT
    assert wallet["token_balances"][0]["balance"] == "12.5"
    assert wallet["first_activity"] != "unknown"  # window exhausted (2 < 1000)
    # Screening: the OFAC SDN Solana section screens the address
    # (fleet payTo is the clean control -> a real no_match, leg ok);
    # GoPlus stays unavailable (no Solana endpoint).
    sanctions = out["legs"]["sanctions"]
    assert sanctions["status"] == "ok"
    assert "sanctions" not in out["legs_unavailable"]
    result = sanctions["result"]
    assert result["status"] == "no_match"
    assert result["matched"] is False
    assert result["flagged"] is False
    assert result["flagged_by"] == []
    assert [s["status"] for s in result["sources"]] == ["no_match", "unavailable"]
    assert result["snapshot_source"].endswith("sdn_advanced.xml")
    # The token leg ran against Token Verdict with chain=solana.
    assert record["token_verdict_payload"]["chain"] == "solana"
    assert record["token_verdict_payload"]["address"] == USDC_MINT
    assert "SCREENING" in out["limits"]


@pytest.mark.asyncio
async def test_solana_deep_profile_counterparties_and_funding(tmp_path):
    record: dict = {}
    client = _client(record)
    sol_rpc = Rpc(client, SOL_RPC_URL)
    async with client:
        out = await counterparty_solana.run_counterparty_solana_deep(
            client, sol_rpc, _store(tmp_path),
            pay_to=SOL_ADDR, secret="test-secret",
        )
    assert out["tier"] == "deep"
    deep = out["deep"]
    cps = {c["address"]: c for c in deep["counterparties"]}
    assert FUNDER in cps and OTHER_SOL in cps
    assert cps[FUNDER]["incoming_count"] == 1
    assert cps[FUNDER]["volumes_raw_by_asset"]["SOL"] == "15000000"
    assert cps[FUNDER]["volumes_raw_by_asset"][USDC_MINT] == "12500000"
    assert cps[OTHER_SOL]["outgoing_count"] == 1
    funders = {f["address"]: f for f in deep["funding_sources"]}
    assert FUNDER in funders
    assert funders[FUNDER]["tx_count"] == 1
    assert funders[FUNDER]["volumes_raw_by_asset"][USDC_MINT] == "12500000"
    coverage = deep["coverage"]
    assert coverage["transactions_sampled"] == 2
    assert coverage["transactions_read"] == 2
    # OFAC-Solana screening ran; GoPlus is the only unavailable part.
    assert "OFAC SDN Solana section" in coverage["screening"]
    assert "screened-and-clear" in coverage["screening"]
    # Sampled counterparties were screened against the Solana OFAC
    # set and none is listed: empty here means screened-and-clear,
    # and the limits say exactly that.
    assert deep["flagged_counterparty_links"] == []
    assert all(
        c["flagged_ofac"] is False for c in deep["counterparties"]
    )
    assert "screened-and-clear" in out["limits"]


@pytest.mark.asyncio
async def test_solana_wallet_window_not_exhausted(monkeypatch):
    monkeypatch.setattr(counterparty_solana, "SIGNATURE_WINDOW", 2)
    client = _client({})
    sol_rpc = Rpc(client, SOL_RPC_URL)
    async with client:
        snap = await counterparty_solana.solana_wallet_snapshot(
            client, sol_rpc, SOL_ADDR
        )
    # 2 signatures returned with a window of 2: the window was NOT
    # exhausted, so first activity must stay unknown.
    assert snap["signature_window_exhausted"] is False
    assert snap["first_activity"] == "unknown"
    assert snap["last_activity"] != "unknown"


SOL_FLAGGED = "42RLPACwZPx3vYYmxSueqsogfynBDqXK298EDsNoyoHi"  # SOKOLOVSKI, Rolan
SOL_FLAGGED_R1 = "Fc1EwQUZyTEagaDvA1utHXCcZNyG1x2PLt2DfNu1cJdH"  # RASHEVSKYI (sdn.csv drop)
SOL_FLAGGED_R2 = "FuCC7GoYwt5TsNTjWL23Xx9UKCvC18chjMEFPL3vJDCC"  # RASHEVSKYI (sdn.csv drop)


def test_solana_sanctions_check_flagged_and_clean():
    from app.services import verdict as verdict_svc

    hit = verdict_svc.sanctions_check_solana(SOL_FLAGGED)
    assert hit["status"] == "matched" and hit["matched"] is True
    assert "SOKOLOVSKI" in hit["detail"]
    assert "ILLICIT-DRUGS-EO14059" in hit["detail"]
    for addr in (SOL_FLAGGED_R1, SOL_FLAGGED_R2):
        hit = verdict_svc.sanctions_check_solana(addr)
        assert hit["status"] == "matched" and hit["matched"] is True
        assert "RASHEVSKYI" in hit["detail"] and "CYBER4" in hit["detail"]
    clean = verdict_svc.sanctions_check_solana(SOL_ADDR)  # fleet payTo control
    assert clean["status"] == "no_match" and clean["matched"] is False
    assert clean["snapshot_entries"] == 4


def test_solana_sanctions_check_is_case_sensitive():
    from app.services import verdict as verdict_svc

    mangled = SOL_FLAGGED.swapcase()
    assert mangled != SOL_FLAGGED
    out = verdict_svc.sanctions_check_solana(mangled)
    assert out["status"] == "no_match" and out["matched"] is False


def test_solana_screening_flagged_subject():
    leg = counterparty_solana.solana_screening(SOL_FLAGGED)
    assert leg["status"] == "ok"
    result = leg["result"]
    assert result["status"] == "matched" and result["matched"] is True
    assert result["flagged"] is True
    assert result["flagged_by"] == ["ofac_sdn"]
    assert [s["status"] for s in result["sources"]] == ["matched", "unavailable"]


def test_solana_screening_empty_snapshot_is_unavailable(monkeypatch):
    from app.services import verdict as verdict_svc

    monkeypatch.setitem(verdict_svc.SNAPSHOT, "solana_addresses", {})
    leg = counterparty_solana.solana_screening(SOL_ADDR)
    assert leg["status"] == "unavailable"
    assert leg["result"]["matched"] is None
    assert leg["result"]["flagged"] is None


@pytest.mark.asyncio
async def test_solana_deep_flags_listed_counterparty(tmp_path, monkeypatch):
    from app.services import verdict as verdict_svc

    # Pretend FUNDER (a fixture counterparty of SOL_ADDR) is SDN-listed:
    # the deep tier must surface it as a flagged counterparty link.
    monkeypatch.setitem(
        verdict_svc.SNAPSHOT, "solana_addresses",
        {FUNDER: {"entry_name": "TEST, Funder", "program": "TEST", "entry_id": "0"}},
    )
    client = _client({})
    sol_rpc = Rpc(client, SOL_RPC_URL)
    async with client:
        out = await counterparty_solana.run_counterparty_solana_deep(
            client, sol_rpc, _store(tmp_path),
            pay_to=SOL_ADDR, secret="test-secret",
        )
    flagged = {c["address"] for c in out["deep"]["flagged_counterparty_links"]}
    assert flagged == {FUNDER}
    signals = {s["signal"] for s in out["deep"]["rug_history_signals"]}
    assert "transacts_with_ofac_flagged_address" in signals


@pytest.mark.asyncio
async def test_solana_report_total_failure_raises(tmp_path, monkeypatch):
    client = _client({})
    sol_rpc = Rpc(client, SOL_RPC_URL)

    async def _boom(*a, **k):
        raise RuntimeError("solana rpc down")

    monkeypatch.setattr(counterparty_solana, "solana_wallet_snapshot", _boom)
    async with client:
        with pytest.raises(Exception):
            await counterparty_solana.run_counterparty_solana(
                client, sol_rpc, _store(tmp_path),
                pay_to=SOL_ADDR, secret="test-secret",
            )
