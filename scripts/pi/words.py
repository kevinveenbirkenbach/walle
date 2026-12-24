"""Args:
    a script and its arguments.

Returns:
    What the script module of Ansible takes to hand each argument to the shell of the Pi as one word: JSON, because
    Ansible reads options out of plain text, and no two braces in a row, because they would begin a template.
"""

import json
import shlex
import sys

print(json.dumps({"_raw_params": shlex.join(sys.argv[1:]).replace("{", "{''")}))
