import base64
import http.client
import json
import sys
import time

NODE, WALLET = 15037, 15039
LIMIT = 60
STARTS_WITHIN = 60
RIPE = 3
SMALLEST = 10**6


def talk(port, verb, path, body):
    """Args:
        port: the interface of the bank or of its wallet.
        verb: GET or POST.
        path: what it is about.
        body: values.

    Returns:
        The answer.
    """
    line = http.client.HTTPConnection("127.0.0.1", port, timeout=LIMIT)
    line.request(verb, path, json.dumps(body), {"Authorization": f"Basic {base64.b64encode(b'x:play').decode()}"})
    answer = line.getresponse()
    if answer.status != http.client.OK:
        raise SystemExit(f"FAIL: the bank refuses ({answer.status}); read journalctl -u walle-wallet-bank in the box")
    return json.loads(answer.read())


def own_address():
    return talk(WALLET, "POST", "/wallet/primary/address", {"account": "default"})["address"]


def mine(blocks, address):
    done = talk(NODE, "POST", "/", {"method": "generatetoaddress", "params": [blocks, address]})
    if done["error"]:
        raise SystemExit("FAIL: the bank takes only an address of its own practice network, one that starts with rs1")


def begin():
    """Returns:
        Whether the network was empty. It has some blocks afterwards, because no wallet trusts a network without any.
    """
    deadline = time.monotonic() + STARTS_WITHIN
    while True:
        try:
            address = own_address()
            break
        except OSError:
            if time.monotonic() > deadline:
                raise SystemExit("FAIL: the bank does not start; read journalctl -u walle-wallet-bank in the box") from None
            time.sleep(1)
    empty = talk(NODE, "POST", "/", {"method": "getblockcount"})["result"] == 0
    if empty:
        mine(RIPE + 1, address)
    return empty


def main(job, *more):
    """Args:
        job: begin, give, mine, address or balance.
        more: with give the address, with mine the number of blocks.
    """
    match job, *more:
        case ("begin",):
            begin()
            print("OK: the bank is open")
        case "give", address:
            mine(1, address)
            mine(RIPE, own_address())
            print(f"OK: the bank gave play coins, and it takes them back at {own_address()}")
        case "mine", blocks:
            mine(int(blocks), own_address())
            print("OK: the network found new blocks")
        case ("address",):
            print(own_address())
        case ("balance",):
            print(talk(WALLET, "GET", "/wallet/primary/balance", {})["unconfirmed"] / SMALLEST)
        case _:
            raise SystemExit("usage: bank.sh begin | give ADDRESS | mine BLOCKS | address | balance")


if __name__ == "__main__":
    main(*sys.argv[1:])
