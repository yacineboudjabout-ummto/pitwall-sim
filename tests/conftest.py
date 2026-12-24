"""Test setup."""

import os

# Parallel test workers would otherwise fight over cores. Must be set before numpy loads.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
