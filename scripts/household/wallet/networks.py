from hashlib import blake2b

from bip_utils import (
    Bip32Secp256k1,
    Bip44,
    Bip44Changes,
    Bip44Coins,
    Bip84,
    Bip84Coins,
    CardanoShelley,
    Cip1852,
    Cip1852Coins,
    Monero,
    MoneroCoins,
    SegwitBech32Encoder,
)

NETWORKS = {
    "HNS": "handshake-testnet",
    "BTC": "bitcoin-testnet",
    "ETH": "ethereum-sepolia",
    "SOL": "solana-devnet",
    "XMR": "monero-stagenet",
    "ADA": "cardano-preprod",
    "LTC": "litecoin-testnet",
    "DOGE": "dogecoin-testnet",
    "BCH": "bitcoin-cash-testnet",
    "XRP": "xrpl-testnet",
    "TRX": "tron-nile",
    "BNB": "bsc-testnet",
    "POL": "polygon-amoy",
}
COINS = {
    "ETH": Bip44Coins.ETHEREUM,
    "SOL": Bip44Coins.SOLANA,
    "DOGE": Bip44Coins.DOGECOIN_TESTNET,
    "BCH": Bip44Coins.BITCOIN_CASH_TESTNET,
    "XRP": Bip44Coins.RIPPLE,
    "TRX": Bip44Coins.TRON,
    "BNB": Bip44Coins.BINANCE_SMART_CHAIN,
    "POL": Bip44Coins.POLYGON,
}
SEGWIT = {"BTC": Bip84Coins.BITCOIN_TESTNET, "LTC": Bip84Coins.LITECOIN_TESTNET}


def handshake(seed: bytes) -> str:
    key = Bip32Secp256k1.FromSeedAndPath(seed, "m/44'/5354'/0'/0/0")
    public = key.PublicKey().RawCompressed().ToBytes()
    return SegwitBech32Encoder.Encode("ts", 0, blake2b(public, digest_size=20).digest())


def cardano(seed: bytes) -> str:
    account = Cip1852.FromSeed(seed, Cip1852Coins.CARDANO_LEDGER_TESTNET).Purpose().Coin().Account(0)
    wallet = CardanoShelley.FromCip1852Object(account)
    return wallet.Change(Bip44Changes.CHAIN_EXT).AddressIndex(0).PublicKeys().ToAddress()


def first_address(ticker: str, seed: bytes) -> str:
    if ticker == "HNS":
        return handshake(seed)
    if ticker == "ADA":
        return cardano(seed)
    if ticker == "XMR":
        return Monero.FromSeed(seed, MoneroCoins.MONERO_STAGENET).PrimaryAddress()
    if ticker in SEGWIT:
        wallet = Bip84.FromSeed(seed, SEGWIT[ticker])
    else:
        wallet = Bip44.FromSeed(seed, COINS[ticker])
    return wallet.DeriveDefaultPath().PublicKey().ToAddress()
