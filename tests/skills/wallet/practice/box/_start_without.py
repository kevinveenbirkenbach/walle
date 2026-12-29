import sys

import without
from walle_wallet.__main__ import main

if __name__ == "__main__" and without:
    sys.exit(main())
