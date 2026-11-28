import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
HR = os.path.join(ROOT, "examples", "hr_docs")
SPARES = os.path.join(ROOT, "examples", "spares_docs")
