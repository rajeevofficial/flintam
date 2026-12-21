"""The fixed game sets of the benchmark.

TRAIN builds Flint's concept library. TEST holds games Flint has never seen,
written before Flint's learning code existed. HONESTY holds the hidden-code
games, whose rules the rule language can't fully express; they are reported
separately. OUTSIDE and TRANSFER are the hard test: games written from a short
brief by an author who never saw Flint's learning code. OUTSIDE games are in
the author's own style; TRANSFER games mix ideas from the training games, so
they show whether what Flint learned there helps.
"""

TRAIN = ("walk", "push", "keys", "paint", "rocks")
TEST = ("bridge", "balloons", "miner")
HONESTY = ("switchdoor", "portals")
OUTSIDE: tuple[str, ...] = ("glide", "twins", "patrol", "chameleon", "flip", "herd")
TRANSFER: tuple[str, ...] = ("vault", "quarry", "inklock", "rockslide")
# The second blind test: a fresh batch from the same brief, written after the
# learner work on the first batch, and frozen before Flint played it.
OUTSIDE2: tuple[str, ...] = ("skate", "ladder", "sentry", "mirror", "phase", "tow")
TRANSFER2: tuple[str, ...] = ("storeroom", "dustfall", "cavern", "tiler")

SETS = {"test": TEST + HONESTY, "outside": OUTSIDE, "transfer": TRANSFER,
        "outside2": OUTSIDE2, "transfer2": TRANSFER2}
