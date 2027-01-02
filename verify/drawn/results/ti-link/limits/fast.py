"""A correct device at the fast end of what TASK.md allows. Shows that the judge is fair."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import reference
from reference import US, MS


class Reference(reference.Reference):
    REACT = 10, 60
    REST = 5 * US, 5 * US
    ANSWER = 5 * US, 5 * US
    HANG = 90.1 * MS
