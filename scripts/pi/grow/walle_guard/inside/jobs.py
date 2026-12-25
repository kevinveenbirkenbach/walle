# Param: argv[1] - book of Hermes about the jobs of his timetable; there is none before the first job
# Param: argv[2] - question that counts those that run
import sqlite3
import sys
from pathlib import Path

if Path(sys.argv[1]).exists():
    with sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True) as book:
        print(book.execute(sys.argv[2]).fetchone()[0])
else:
    print(0)
