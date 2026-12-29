import os
import sys
from pathlib import Path

from walle_upstream import __main__
from walle_upstream.outside import reader

reader.PLACE = Path(os.environ["READER"])
sys.exit(__main__.main(sys.argv[4:]))
