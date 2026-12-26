import json
from io import BytesIO

from bip_utils import Bip39MnemonicGenerator, Bip39SeedGenerator, Bip39WordsNum
from pykeepass import PyKeePass
from pyrage import encrypt, x25519

from .networks import NETWORKS, first_address


SEPOLIA = {
    "USDC": "0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238",
    "EURC": "0x08210F9170F89Ab7658F0B5E3fF39b0E03C594D4",
}


def token_recipient(payload: bytes, ticker: str, chain_id: int, contract: str) -> str:
    if chain_id != 11155111 or ticker not in SEPOLIA or SEPOLIA[ticker] != contract:
        raise ValueError("unverified practice token")
    return recover(payload, "ETH")


def label(ticker: str) -> str:
    if ticker not in NETWORKS:
        raise ValueError("unsupported practice currency")
    return "practice/v1/" + NETWORKS[ticker]


def recover(payload: bytes, ticker: str) -> str:
    record = json.loads(payload)
    if record["network"] != label(ticker):
        raise ValueError("wrong practice network")
    return first_address(ticker, Bip39SeedGenerator(record["words"]).Generate())


def provision(blob: bytes, password: str, ticker: str, owner: x25519.Recipient) -> tuple[bytes, bytes, str]:
    title = label(ticker)
    db = PyKeePass(BytesIO(blob), password=password)
    if db.find_entries(title=title):
        raise RuntimeError("wallet exists; never replace it")
    words = Bip39MnemonicGenerator().FromWordsNumber(Bip39WordsNum.WORDS_NUM_24)
    payload = json.dumps({"network": title, "words": str(words)}).encode()
    expected = recover(payload, ticker)
    sealed = encrypt(payload, [owner])
    db.add_entry(db.root_group, title, "practice", payload.decode())
    output = BytesIO()
    db.save(output)
    refreshed = PyKeePass(BytesIO(output.getvalue()), password=password)
    entry, = refreshed.find_entries(title=title)
    restored = recover(entry.password.encode(), ticker)
    if restored != expected:
        raise RuntimeError("recovery mismatch")
    return output.getvalue(), sealed, restored
