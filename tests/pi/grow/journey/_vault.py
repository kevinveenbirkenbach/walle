import json
import os

for name in json.loads(os.environ["HERMES_VAULT_EXPORTS"]):
    print(f"{name}=key-of-the-journey")
