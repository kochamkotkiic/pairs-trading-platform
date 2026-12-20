"""Pair selection: candidate generation, cointegration tests, ranking. Owner: O1."""

# Importing the selector modules runs their @register decorators (contract section 11).
from ptp.pairs import coint_bh  # noqa: F401
