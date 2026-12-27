import base64
import http.client
import json
import subprocess
import sys
import time

NODE = "/opt/walle-wallet/hsd/node_modules/hsd/bin/spvnode"
KEY = "practice"


def talk(verb, path, body):
    line = http.client.HTTPConnection("127.0.0.1", 14039, timeout=60)
    line.request(verb, path, json.dumps(body), {"Authorization": "Basic " + base64.b64encode(f"x:{KEY}".encode()).decode()})
    return json.loads(line.getresponse().read())


def main():
    command = ["node", NODE, "--network=regtest", "--memory=true", "--only=127.0.0.1:1", "--no-dns", "--no-rs", f"--api-key={KEY}"]
    with subprocess.Popen([*command, "--log-file=false"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as hsd:
        for _ in range(300):
            try:
                talk("GET", "/", {})
                break
            except OSError:
                time.sleep(0.1)
        talk("PUT", "/wallet/home", {"mnemonic": sys.stdin.read().strip()})
        print(talk("GET", "/wallet/home/account/default", {})["receiveAddress"], end="")
        hsd.terminate()


if __name__ == "__main__":
    main()
