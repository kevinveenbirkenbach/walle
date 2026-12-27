"""Args:
    a script and its arguments.

Returns:
    What the script module of Ansible takes to hand each argument to the shell of the Pi as one word: JSON, because
    Ansible reads options out of plain text, and no two signs in a row that would begin a template. A single brace
    stays, because Ansible looks for the path of the script as it is written.
"""

import json
import re
import shlex
import sys

print(json.dumps({"_raw_params": re.sub(r"\{(?=[{%#])", "{''", shlex.join(sys.argv[1:])), "executable": "/bin/bash"}))
