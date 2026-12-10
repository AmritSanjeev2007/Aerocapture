# pyright: standard

""" The equations of motion of the spacecraft: its state, and its acceleration under Titan's gravity and the drag
and lift of Titan's atmosphere.

All quantities are in SI units (m, m/s, s, rad), in the calculations' frame: the origin is Titan's centre, +x
(roughly) points away from the Sun and +y is Titan's axis of rotation. The axes are left-handed. Vectors are double
precision NumPy arrays of 3 components: single precision only resolves positions of ~1e7 m to ~1 m, which adds up over
a long simulation.

The functions marked ``@njit`` are compiled to machine code by Numba the first time they're called, and
``cache=True`` saves the compiled code in ``__pycache__``, so later runs start straight away. To run them as normal
(slow) Python, e.g. to step through them in a debugger, set the environment variable ``NUMBA_DISABLE_JIT=1``. """

import math
from typing import NamedTuple

import numpy as np
from numba import njit
from numpy.typing import NDArray

from calc import atmosphere
from calc.constants import (
    GRAVITATIONAL_CONSTANT, SPACECRAFT_CROSSSECTIONAL_AREA, SPACECRAFT_DRAG_COEFFICIENT, SPACECRAFT_LIFT_COEFFICIENT,
    SPACECRAFT_MASS_KG, TITAN_MASS_KG, TITAN_RADIUS_M,
)
from calc.vectors import cross, dot, magnitude

TITAN_GM = GRAVITATIONAL_CONSTANT * TITAN_MASS_KG
""" Titan's standard gravitational parameter GM (m^3/s^2). """
ATMOSPHERE_RADIUS_M = TITAN_RADIUS_M + atmosphere.TOP_ALTITUDE_M
""" The distance from Titan's centre to the top of the atmosphere. """


class State(NamedTuple):
    """ Where the spacecraft is, how fast it's going, and when. Numba compiles named tuples like this one, so the
    compiled functions pass states around too. """

    position: NDArray[np.float64]
    """ The position (m). """
    velocity: NDArray[np.float64]
    """ The velocity (m/s). """
    time: float
    """ The time since the start (s). """


class Spacecraft(NamedTuple):
    """ The properties of the spacecraft which the forces on it depend on. """

    drag_coefficient: float = SPACECRAFT_DRAG_COEFFICIENT
    lift_coefficient: float = SPACECRAFT_LIFT_COEFFICIENT
    mass_kg: float = float(SPACECRAFT_MASS_KG)
    area_m2: float = float(SPACECRAFT_CROSSSECTIONAL_AREA)
    """ The cross-sectional area, which the drag and lift act on (m^2). """


def initial_velocity(speed: float, pitch: float, yaw: float) -> NDArray[np.float64]:
    """ The velocity from (speed, pitch, yaw). The pitch is the angle between the velocity vector and the XZ plane.
    The yaw is the clockwise angle between the +ve X-axis and the projection of the velocity onto the XZ plane. """
    return speed * np.array([math.cos(pitch) * math.cos(yaw), math.sin(pitch), -math.cos(pitch) * math.sin(yaw)])


def initial_state(position, speed: float, pitch: float, yaw: float) -> State:
    """ The state at t = 0 from a position (m) and (speed, pitch, yaw) (see ``initial_velocity``). """
    return State(np.array(position, dtype=np.float64), initial_velocity(speed, pitch, yaw), 0.0)


# ---- The forces, compiled with Numba ------------------------------------------------------------------------------

@njit(cache=True)
def is_inside_titan(position: NDArray[np.float64]) -> bool:
    """ Whether a position is at or below Titan's surface. """
    return magnitude(position) <= TITAN_RADIUS_M


@njit(cache=True)
def radial_speed(state: State) -> float:
    """ How fast the spacecraft is moving away from Titan's centre (negative when it's coming closer). """
    return dot(state.position, state.velocity) / magnitude(state.position)


@njit(cache=True)
def gravity_acceleration(position: NDArray[np.float64]) -> NDArray[np.float64]:
    """ The acceleration due to Titan's gravity, GM/r^2 towards Titan's centre. """
    distance = magnitude(position)
    return (-TITAN_GM / (distance * distance * distance)) * position


@njit(cache=True)
def aerodynamic_factor(position: NDArray[np.float64], coefficient: float, spacecraft: Spacecraft) -> float:
    """ rho * C * A / 2m, which times the speed squared is the acceleration due to the drag (``coefficient`` = C_D)
    or the lift (C_L). """
    altitude = magnitude(position) - TITAN_RADIUS_M
    return 0.5 * atmosphere.density(altitude) * coefficient * spacecraft.area_m2 / spacecraft.mass_kg


@njit(cache=True)
def drag_acceleration(position: NDArray[np.float64], velocity: NDArray[np.float64], spacecraft: Spacecraft) -> NDArray[np.float64]:
    """ The acceleration due to the drag, (rho * C_D * A / 2m) |v|^2, against the velocity. """
    # Written as |v| v rather than |v|^2 v / |v|, which would be division-by-zero when the speed is 0.
    return (-aerodynamic_factor(position, spacecraft.drag_coefficient, spacecraft) * magnitude(velocity)) * velocity


@njit(cache=True)
def lift_acceleration(position: NDArray[np.float64], velocity: NDArray[np.float64], spacecraft: Spacecraft) -> NDArray[np.float64]:
    """ The acceleration due to the lift, (rho * C_L * A / 2m) |v|^2, perpendicular to the velocity, in the plane of
    the position and the velocity, pointing away from Titan for a positive lift coefficient. That direction is
    v^ x (r^ x v^): r^ x v^ is the orbit normal, so crossing it with v^ gives the direction in the orbital plane at
    right angles to the velocity, on the side away from Titan. (It equals r^ - (r^ . v^) v^.) """
    speed = magnitude(velocity)
    if speed == 0.0: return np.zeros(3)

    radial = position / magnitude(position)
    along = velocity / speed
    # Built from unit vectors, so its magnitude is sin(angle between r and v) and the threshold below is scale-free.
    perpendicular = cross(along, cross(radial, along))
    if magnitude(perpendicular) < 1e-12:
        return np.zeros(3)  # Flying straight up or down: there's no side "away from Titan" to lift towards.

    lift = aerodynamic_factor(position, spacecraft.lift_coefficient, spacecraft) * speed * speed
    return (lift / magnitude(perpendicular)) * perpendicular


@njit(cache=True)
def acceleration(position: NDArray[np.float64], velocity: NDArray[np.float64], spacecraft: Spacecraft) -> NDArray[np.float64]:
    """ The total acceleration of the spacecraft: the sum of the forces (weight, drag and lift) divided by its mass. """
    total = gravity_acceleration(position) + drag_acceleration(position, velocity, spacecraft)
    if spacecraft.lift_coefficient != 0.0:  # Skipped when there's no lift, as it's the slowest to calculate.
        total += lift_acceleration(position, velocity, spacecraft)
    return total
