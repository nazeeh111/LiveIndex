"""Select observations with low water movement."""

import itertools


def slack_water(levels, tolerance=0.03):
    for previous, current in itertools.pairwise(levels):
        if abs(current - previous) <= tolerance:
            yield current
