# pyright: standard

""" Properties of the orbit through a state when only Titan's gravity acts (outside the atmosphere), from the
conservation of energy and angular momentum. All quantities are in SI units. """

import math

import numpy as np
from numba import njit
from numpy.typing import NDArray

from calc.physics import TITAN_GM, State
from calc.vectors import cross, dot, magnitude


@njit(cache=True)
def specific_energy(state: State) -> float:
    """ The orbital energy per unit mass, v^2 / 2 - GM / r (J/kg). It's negative for a closed orbit, and zero or
    positive if the spacecraft escapes. """
    return 0.5 * dot(state.velocity, state.velocity) - TITAN_GM / magnitude(state.position)


@njit(cache=True)
def apoapsis_radius(state: State) -> float:
    """ The apoapsis distance (m, from Titan's centre) of the orbit through ``state``, or NaN if it escapes. """
    energy = specific_energy(state)
    if energy >= 0:
        return math.nan
    angular_momentum = magnitude(cross(state.position, state.velocity))  # per unit mass

    # At the apsides the velocity is perpendicular to the position, so energy = h^2 / 2r^2 - GM / r there, i.e.
    # energy r^2 + GM r - h^2 / 2 = 0. As the energy is negative, the larger root takes the minus sign.
    discriminant = max(TITAN_GM * TITAN_GM + 2 * energy * angular_momentum * angular_momentum, 0.0)
    return (-TITAN_GM - math.sqrt(discriminant)) / (2 * energy)


def circularising_delta_v(state: State) -> NDArray[np.float64]:
    """ The change of velocity which makes the orbit through ``state`` circular: to the circular speed sqrt(GM / r),
    along the velocity without its radial part (which is ~0 at an apoapsis). """
    distance = magnitude(state.position)
    radial_direction = state.position / distance
    tangential = state.velocity - dot(radial_direction, state.velocity) * radial_direction
    circular_velocity = (math.sqrt(TITAN_GM / distance) / magnitude(tangential)) * tangential
    return circular_velocity - state.velocity
