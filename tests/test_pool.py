"""Kept so `python tests/test_pool.py` still works: runs every test (see run.py)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run
sys.exit(run.main(sys.argv[1:]))
