import re
from dataclasses import dataclass

from .problem import Refused, WrongAddress

PRACTICE = "practice"
REAL = "real"


@dataclass(frozen=True)
class Network:
    """Args:
        coin: bitcoin or handshake.
        name: how the wallet program calls the network.
        stage: practice or real.
        title: how a person calls it.
        address: what an address of this network looks like.
        invoice: what a Lightning invoice of this network starts with, or None.
    """

    coin: str
    name: str
    stage: str
    title: str
    address: re.Pattern
    invoice: str | None


BASE58 = "[1-9A-HJ-NP-Za-km-z]"
BECH32 = "[02-9ac-hj-np-z]"
BITCOIN_TEST = rf"tb1{BECH32}{{39,87}}|[mn2]{BASE58}{{25,39}}"
BITCOIN_PRIVATE = rf"bcrt1{BECH32}{{39,87}}|[mn2]{BASE58}{{25,39}}"

BITCOIN_REAL = rf"bc1{BECH32}{{39,87}}|[13]{BASE58}{{25,39}}"
SHAPES = {
    "bitcoin": {"mainnet": (BITCOIN_REAL, "lnbc"), "signet": (BITCOIN_TEST, "lntbs"), "regtest": (BITCOIN_PRIVATE, "lnbcrt")},
    "handshake": {
        "main": (rf"hs1{BECH32}{{39,87}}", None),
        "testnet": (rf"ts1{BECH32}{{39,87}}", None),
        "regtest": (rf"rs1{BECH32}{{39,87}}", None),
    },
}
TITLES = (
    ("bitcoin", "mainnet", REAL, "the real Bitcoin network"),
    ("bitcoin", "signet", PRACTICE, "a test network of Bitcoin"),
    ("bitcoin", "regtest", PRACTICE, "a private practice network of Bitcoin"),
    ("handshake", "main", REAL, "the real Handshake network"),
    ("handshake", "testnet", PRACTICE, "the test network of Handshake"),
    ("handshake", "regtest", PRACTICE, "a private practice network of Handshake"),
)


def known(coin, name, stage, title):
    address, invoice = SHAPES[coin][name]
    return Network(coin, name, stage, title, re.compile(address), invoice)


NETWORKS = tuple(known(*each) for each in TITLES)
INVOICE = re.compile(r"(ln[a-z]+)([0-9]+[munp]?)?1[02-9ac-hj-np-z]{100,}")


def network(coin, name, stage):
    """Args:
        coin: bitcoin or handshake.
        name: the name in the settings.
        stage: practice or real, as the settings say.

    Returns:
        The network. One of the other stage is refused.
    """
    for each in NETWORKS:
        if (each.coin, each.name) == (coin, name):
            if each.stage != stage:
                raise Refused(f"The settings say {stage}, but {name} is {each.title}.")
            return each
    raise Refused(f"The settings name '{name}', and this wallet knows no such network for {coin}.")


def check_address(own, address):
    """Args:
        own: the network of the wallet that shall pay.
        address: where the money shall go.
    """
    if own.address.fullmatch(address):
        return
    others = [each for each in NETWORKS if each.address.fullmatch(address)]
    if others:
        raise WrongAddress(f"This address belongs to {others[0].title}, and this wallet lives in {own.title}. Nothing was paid.")
    raise WrongAddress(f"This is no address of {own.title}. Nothing was paid.")


def check_invoice(own, invoice):
    """Args:
        own: the network of the Bitcoin wallet that shall pay.
        invoice: what the receiver wants, in the letters of Lightning.
    """
    found = INVOICE.fullmatch(invoice)
    if found is None:
        raise WrongAddress("This is no Lightning invoice. It starts with ln and is long. Nothing was paid.")
    if found[1] != own.invoice:
        raise WrongAddress(f"This invoice belongs to another network than {own.title}. Nothing was paid.")
