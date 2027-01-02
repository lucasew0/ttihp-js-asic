"""A correct device at the slow end of what TASK.md allows. Shows that the judge is fair."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import reference
from reference import US, MS


class Reference(reference.Reference):
    REACT = 49.9 * US, 49.95 * US
    REST = 199 * US, 199.9 * US
    ANSWER = 4.9 * MS, 4.99 * MS
    HANG = 109.9 * MS
