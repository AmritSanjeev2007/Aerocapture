""" The air density of Titan's atmosphere at any altitude, interpolated from ``titan_height_density.csv``. """

import numpy as np
from numba import njit

from calc.constants import TITAN_AIR_DENSITY_PATH

_TABLE = np.loadtxt(TITAN_AIR_DENSITY_PATH, delimiter=",", dtype=np.float64)
assert _TABLE.ndim == 2 and _TABLE.shape[1] == 2, "Could not load Titan's air density data correctly."

ALTITUDES_M = np.ascontiguousarray(_TABLE[:, 0])
""" The altitudes (m) of the density data, in increasing order. """
DENSITIES_KG_M3 = np.ascontiguousarray(_TABLE[:, 1])
""" The air density (kg/m^3) at each of ``ALTITUDES_M``. """
TOP_ALTITUDE_M = float(ALTITUDES_M[-1])
""" The top of the atmosphere: the table's last row has zero density, so there's no air from here up. """


@njit(cache=True)
def density(altitude: float) -> float:
    """ The air density (kg/m^3) at an altitude (m), by linear interpolation of the table. Below the table's first
    altitude it's the first density, and above its last it's the last (zero). (Like ``np.interp``, which is much
    slower in compiled code.) """

    if altitude <= ALTITUDES_M[0]: return DENSITIES_KG_M3[0]
    if altitude >= ALTITUDES_M[-1]: return DENSITIES_KG_M3[-1]

    above = np.searchsorted(ALTITUDES_M, altitude)  # The first row at or above the altitude.
    fraction = (altitude - ALTITUDES_M[above - 1]) / (ALTITUDES_M[above] - ALTITUDES_M[above - 1])
    return DENSITIES_KG_M3[above - 1] + fraction * (DENSITIES_KG_M3[above] - DENSITIES_KG_M3[above - 1])


# Test code (run using "py -m calc.atmosphere").
if __name__ == "__main__":
    print("Altitude (m) | Density (kg/m^3)")
    for height in (-1.0, 0.0, 0.1, 1.0, 10.0, 100.0, 1e3, 1e4, 1e5, 1e6, 1e7):
        print(f"{height:12.1e} | {density(height):.3e}")
