import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, x) for x in ("../silicon", "../relations", "../fuzz", "../../sw", "..")]
