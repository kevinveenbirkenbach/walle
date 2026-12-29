import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ["STAND_IN"])
STORE = HOME / "reader.json"


def main(argv):
    """
    Args:
        argv: What the second reader is asked. Something else can happen while he reads.
    """
    store = json.loads(STORE.read_text(encoding="utf-8"))
    if argv[2] == "report":
        print("".join(f"{line}\n" for line in store["report"]), end="")
        return 0
    store["asked"].append(dict(word.removeprefix("--").split("=", 1) for word in argv[3:]))
    STORE.write_text(json.dumps(store), encoding="utf-8")
    time.sleep(store["seconds"])
    if store["meanwhile"]:
        subprocess.run(store["meanwhile"], check=True, capture_output=True)
    print(store["says"])
    print(store["wrong"], file=sys.stderr)
    return store["code"]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
