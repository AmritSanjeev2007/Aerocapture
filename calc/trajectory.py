# pyright: standard

""" The module responsible for calculating the spacecraft's trajectory.

The physics (the accelerations and the 4th-order Runge-Kutta step) and the loop which repeats the step are plain
Python functions on NumPy arrays, compiled to machine code by Numba (``@njit``) the first time they're called.
``cache=True`` saves the compiled code in ``__pycache__``, so later runs start straight away. To run them as normal
(slow) Python, e.g. to step through them in a debugger, set the environment variable ``NUMBA_DISABLE_JIT=1``.

All quantities are in SI units (m, m/s, s, rad), in the calculations' frame: +x (roughly) points away from the Sun
and +y is Titan's axis of rotation. The axes are left-handed. Vectors are double precision NumPy arrays of 3
components: single precision only resolves positions of ~1e7 m to ~1 m, which adds up over a long simulation. """

import math

from dataclasses import dataclass

import numpy as np
from numba import njit
from numpy.typing import NDArray

from calc.atmosphere import Atmosphere
from calc.constants import (
    GRAVITATIONAL_CONSTANT, SPACECRAFT_CROSSSECTIONAL_AREA, SPACECRAFT_DRAG_COEFFICIENT, SPACECRAFT_LIFT_COEFFICIENT,
    SPACECRAFT_MASS_KG, TITAN_MASS_KG, TITAN_RADIUS_M,
)

_DENSITY_TABLE = Atmosphere().densities
ALTITUDES_M = np.ascontiguousarray(_DENSITY_TABLE[:, 0])
""" The altitudes (m) of the atmosphere's density data, in increasing order. """
DENSITIES = np.ascontiguousarray(_DENSITY_TABLE[:, 1])
""" The air density (kg/m^3) at each of ``ALTITUDES_M``. """
ATMOSPHERE_RADIUS_M = TITAN_RADIUS_M + float(ALTITUDES_M[-1])
""" The distance from Titan's centre to the top of the atmosphere (the density data stops there, and is 0 above). """


@dataclass(frozen=True)
class TrajectoryArrays:
    """ The spacecraft's states every time step, starting at t = 0. """

    positions: NDArray[np.float64]
    """ (N, 3) positions in m. """
    velocities: NDArray[np.float64]
    """ (N, 3) velocities in m/s. """
    times: NDArray[np.float64]
    """ (N,) times in s. """
    impacted: bool
    """ Whether it stopped by hitting Titan's surface (otherwise at ``max_time`` or ``max_points``). """
    impact_position: NDArray[np.float64] | None = None
    """ Where it hit Titan's surface, in m (``None`` if it didn't). It's between the last two time steps, so it
    isn't one of the ``positions``. """
    impact_time: float | None = None
    """ When it hit Titan's surface, in s (``None`` if it didn't). """

    def __len__(self) -> int:
        return len(self.times)


def initial_velocity(speed: float, pitch: float, yaw: float) -> NDArray[np.float64]:
    """ The velocity from (speed, pitch, yaw). The pitch is the angle between the velocity vector and the XZ plane.
    The yaw is the clockwise angle between the +ve X-axis and the projection of the velocity onto the XZ plane. """

    vel_x: float = speed * np.cos(pitch) * np.cos(yaw)
    vel_y: float = speed * np.sin(pitch)
    vel_z: float = speed * np.cos(pitch) * -np.sin(yaw)

    return np.array([vel_x, vel_y, vel_z], dtype=np.float64)


# ----------------------------------------------------------------------------------------------------------------
# The physics, compiled with Numba
# ----------------------------------------------------------------------------------------------------------------

@njit(cache=True)
def length(vector: NDArray[np.float64]) -> float:
    """ The length of a 3D vector. """
    return math.sqrt(vector[0] * vector[0] + vector[1] * vector[1] + vector[2] * vector[2])


@njit(cache=True)
def air_density(altitude: float) -> float:
    """ The air density (kg/m^3) at an ``altitude`` (m), by linear interpolation of the density data (like
    ``Atmosphere.density``). Above the highest altitude in the data, the density is 0. """

    if altitude > ALTITUDES_M[-1]:
        return 0.0
    if altitude <= ALTITUDES_M[0]:
        return DENSITIES[0]

    # The row at or below the altitude.
    low = np.searchsorted(ALTITUDES_M, altitude, side="right") - 1
    if low == len(ALTITUDES_M) - 1:
        return DENSITIES[low]  # Exactly the highest altitude in the data.

    slope = (DENSITIES[low + 1] - DENSITIES[low]) / (ALTITUDES_M[low + 1] - ALTITUDES_M[low])
    return slope * (altitude - ALTITUDES_M[low]) + DENSITIES[low]


@njit(cache=True)
def gravity_acceleration(position: NDArray[np.float64]) -> NDArray[np.float64]:
    """ Calculates the acceleration of the spacecraft due to Titan's gravity, -GM/r^2 towards Titan's centre. """

    distance_from_titan = length(position)
    acceleration_magnitude = (-GRAVITATIONAL_CONSTANT * TITAN_MASS_KG) / (distance_from_titan * distance_from_titan)

    return acceleration_magnitude * ((1.0 / distance_from_titan) * position)


@njit(cache=True)
def drag_acceleration(position: NDArray[np.float64], velocity: NDArray[np.float64],
                      drag_coefficient: float) -> NDArray[np.float64]:
    """ Calculates the acceleration of the spacecraft due to the drag from Titan's atmosphere,
        -(rho * Cd * A / 2m) * |v| * v, against the velocity. """

    speed = length(velocity)
    altitude = length(position) - TITAN_RADIUS_M  # The density data is indexed by the altitude in m.

    drag_factor = 0.5 * air_density(altitude) * SPACECRAFT_CROSSSECTIONAL_AREA * drag_coefficient / SPACECRAFT_MASS_KG

    # Written as |v| * v rather than |v|^2 * normalize(v), which would be NaN when the speed is 0.
    return (-drag_factor * speed) * velocity


@njit(cache=True)
def lift_acceleration(position: NDArray[np.float64], velocity: NDArray[np.float64],
                      lift_coefficient: float) -> NDArray[np.float64]:
    """ Calculates the acceleration of the spacecraft due to the lift from Titan's atmosphere,
        (rho * Cl * A / 2m) * |v|^2, perpendicular to the velocity, in the plane of the position and the velocity,
        pointing away from Titan for a positive ``lift_coefficient``. That direction is the part of the radial
        direction r^ perpendicular to the velocity's direction v^, normalised: r^ - (r^ . v^) v^. """

    speed = length(velocity)
    distance = length(position)
    if speed == 0.0:
        return np.zeros(3)

    radial = (1.0 / distance) * position
    along = (1.0 / speed) * velocity
    perpendicular = radial - (radial[0] * along[0] + radial[1] * along[1] + radial[2] * along[2]) * along
    if length(perpendicular) < 1e-12:
        return np.zeros(3)  # Flying straight up or down: there's no side "away from Titan" to lift towards.

    lift_factor = (0.5 * air_density(distance - TITAN_RADIUS_M) * SPACECRAFT_CROSSSECTIONAL_AREA * lift_coefficient
                   / SPACECRAFT_MASS_KG)
    return (lift_factor * speed * speed / length(perpendicular)) * perpendicular


@njit(cache=True)
def acceleration(position: NDArray[np.float64], velocity: NDArray[np.float64], drag_coefficient: float,
                 lift_coefficient: float) -> NDArray[np.float64]:
    """ The total acceleration of the spacecraft, i.e. the sum of the forces (weight, drag and lift) divided by its
    mass. """
    total = gravity_acceleration(position) + drag_acceleration(position, velocity, drag_coefficient)
    if lift_coefficient != 0.0:
        total = total + lift_acceleration(position, velocity, lift_coefficient)
    return total


@njit(cache=True)
def runge_kutta(position: NDArray[np.float64], velocity: NDArray[np.float64], time: float, dt: float,
                drag_coefficient: float, lift_coefficient: float):
    """ One step of the (classical) 4th-order Runge-Kutta: the state (position, velocity, time) at step n + 1 from
    the state at step n, for a spacecraft with the given drag and lift coefficients. """

    cd, cl = drag_coefficient, lift_coefficient

    k_1pos = dt * velocity
    k_1vel = dt * acceleration(position, velocity, cd, cl)

    k_2pos = dt * (velocity + 0.5*k_1vel)
    k_2vel = dt * acceleration(position + 0.5*k_1pos, velocity + 0.5*k_1vel, cd, cl)

    k_3pos = dt * (velocity + 0.5*k_2vel)
    k_3vel = dt * acceleration(position + 0.5*k_2pos, velocity + 0.5*k_2vel, cd, cl)

    k_4pos = dt * (velocity + k_3vel)
    k_4vel = dt * acceleration(position + k_3pos, velocity + k_3vel, cd, cl)

    position_next = position + (1.0/6)*(k_1pos + 2*k_2pos + 2*k_3pos + k_4pos)
    velocity_next = velocity + (1.0/6)*(k_1vel + 2*k_2vel + 2*k_3vel + k_4vel)
    time_next = time + dt

    return position_next, velocity_next, time_next


@njit(cache=True)
def is_inside_titan(position: NDArray[np.float64]) -> bool:
    """ Whether a position is at or below Titan's surface (compared squared, to save a square root). """
    return position[0] * position[0] + position[1] * position[1] + position[2] * position[2] <= TITAN_RADIUS_M ** 2


@njit(cache=True)
def integrate(initial_position, initial_velocity, time_step, max_time, max_points, drag_coefficient,
              lift_coefficient):
    """ Repeats the Runge-Kutta step from the initial state every ``time_step`` (s), recording every state from
    t = 0 while the spacecraft is above Titan's surface and the time is at most ``max_time`` (s), up to
    ``max_points`` states, for a spacecraft with the given drag and lift coefficients. Returns the positions, velocities and times, whether it hit Titan, and (if it did) the
    position and time at which it reached the surface. """

    positions = np.empty((max_points, 3))
    velocities = np.empty((max_points, 3))
    times = np.empty(max_points)

    position, velocity, time = initial_position.copy(), initial_velocity.copy(), 0.0
    previous_position, previous_velocity, previous_time = position, velocity, time  # The last state recorded.
    count = 0
    hit = False

    while count < max_points:
        if is_inside_titan(position):
            hit = True
            break
        if time > max_time:
            break

        positions[count] = position
        velocities[count] = velocity
        times[count] = time
        count += 1

        previous_position, previous_velocity, previous_time = position, velocity, time
        position, velocity, time = runge_kutta(position, velocity, time, time_step, drag_coefficient, lift_coefficient)

    # The surface was crossed during the last step, so find where by bisecting the length of a single step from the
    # last state above it. (If it started inside, there was no step: the impact is the initial state.)
    impact_position, impact_time = position, time
    if hit and count > 0:
        low, high = 0.0, time_step  # ``impact_*`` is always the latest state found inside.
        for _ in range(64):
            if high - low <= 0.0:
                break
            middle = 0.5 * (low + high)
            trial_position, _, trial_time = runge_kutta(previous_position, previous_velocity, previous_time, middle,
                                                        drag_coefficient, lift_coefficient)
            if is_inside_titan(trial_position):
                high = middle
                impact_position, impact_time = trial_position, trial_time
            else:
                low = middle

    return positions[:count].copy(), velocities[:count].copy(), times[:count].copy(), hit, impact_position, impact_time


def calculate_trajectory(initial_position, initial_velocity, time_step: float, max_time: float,
                         max_points: int = 2_000_000, drag_coefficient: float = SPACECRAFT_DRAG_COEFFICIENT,
                         lift_coefficient: float = SPACECRAFT_LIFT_COEFFICIENT) -> TrajectoryArrays:
    """ The trajectory from an initial position (m) and velocity (m/s), as arrays (see ``integrate``). """

    # There can't be more points than time steps, so don't reserve more memory than that.
    max_points = max(min(int(max_points), int(max_time / time_step) + 2), 0)
    positions, velocities, times, hit, impact_position, impact_time = integrate(
        np.asarray(initial_position, dtype=np.float64), np.asarray(initial_velocity, dtype=np.float64),
        float(time_step), float(max_time), max_points, float(drag_coefficient), float(lift_coefficient))

    return TrajectoryArrays(positions, velocities, times, bool(hit), impact_position if hit else None,
                            float(impact_time) if hit else None)


class Trajectory:
    """ Represents the trajectory of the spacecraft in cartesian coordinates centered around Titan. It takes in an
        initial cartesian position (x, y, z); where +x is a vector (roughly) pointing away from the sun and +y
        is Titan's axis of rotation. It additionally takes in 3 arguments describing the spacecraft's initial
        velocity in the following format: (speed, pitch, yaw) (see ``initial_velocity``), and the spacecraft's
        drag and lift coefficients. This class uses left-handed coordinate axes. All quantities are in SI units
        (m, m/s, s, rad). """

    def __init__(self, initial_pos, speed: float, pitch: float, yaw: float,
                 drag_coefficient: float = SPACECRAFT_DRAG_COEFFICIENT,
                 lift_coefficient: float = SPACECRAFT_LIFT_COEFFICIENT) -> None:
        self.position = np.array(tuple(initial_pos), dtype=np.float64)
        self.velocity = initial_velocity(speed, pitch, yaw)
        self.drag_coefficient = float(drag_coefficient)
        self.lift_coefficient = float(lift_coefficient)

    def calculate_trajectory(self, time_step: float, max_time: float, max_points: int = 2_000_000) -> TrajectoryArrays:
        """ Calculates the states every ``time_step`` (s) from t = 0, while the spacecraft is above Titan's surface
            and the time is at most ``max_time``, and at most ``max_points`` states. """
        return calculate_trajectory(self.position, self.velocity, time_step, max_time, max_points,
                                    self.drag_coefficient, self.lift_coefficient)
