# pyright: standard

""" The calculations in ``calc/native.py``, but in pure Python, using the readable reference implementations
(``Trajectory``, ``Apoapsis`` and ``CircularBurn``). ``calc/native.py`` calls these instead of the C++ when the
program is started with ``--python-only`` (see ``native.use_python_only``). They give the same results as the C++,
but are much slower: a whole trajectory takes seconds to minutes rather than milliseconds. """

from pyglm import glm

import numpy as np

from calc.atmosphere import Atmosphere
from calc.circular_burn import CircularBurn
from calc.constants import TITAN_RADIUS_M
from calc.native import ApoapsisBurn, TrajectoryArrays
from calc.optimal_angle import Apoapsis
from calc.trajectory import RungeKuttaRecord, Trajectory


def _dvec3(vector) -> glm.dvec3:
    return glm.dvec3(*(float(component) for component in vector))


def trajectory(initial_position, initial_velocity, time_step: float, max_time: float,
               max_points: int) -> TrajectoryArrays:
    """ Like ``native.trajectory`` (``calc_trajectory`` in ``calc/trajectory.cpp``), step for step. """

    atmosphere = Atmosphere()
    step = Trajectory._runge_kutta
    radius_squared = TITAN_RADIUS_M * TITAN_RADIUS_M

    record = RungeKuttaRecord(_dvec3(initial_position), _dvec3(initial_velocity), 0.0)
    previous = record
    positions: list[tuple[float, float, float]] = []
    velocities: list[tuple[float, float, float]] = []
    times: list[float] = []
    hit = False

    while len(times) < max_points:
        if glm.dot(record.position, record.position) <= radius_squared:
            hit = True
            break
        if record.time > max_time:
            break

        positions.append(tuple(record.position))
        velocities.append(tuple(record.velocity))
        times.append(record.time)

        previous = record
        record = step(record.position, record.velocity, record.time, atmosphere, time_step)

    impact_position, impact_time = None, None
    if hit:
        # The surface was crossed during the last step, so find where by bisecting the length of that step.
        at_surface = record
        if times:
            low, high = 0.0, time_step
            for _ in range(64):
                if high - low <= 0.0:
                    break
                middle = 0.5 * (low + high)
                trial = step(previous.position, previous.velocity, previous.time, atmosphere, middle)
                if glm.dot(trial.position, trial.position) > radius_squared:
                    low = middle
                else:
                    high, at_surface = middle, trial
        impact_position, impact_time = np.array(tuple(at_surface.position)), float(at_surface.time)

    return TrajectoryArrays(np.array(positions, dtype=np.float64).reshape(-1, 3),
                            np.array(velocities, dtype=np.float64).reshape(-1, 3),
                            np.array(times, dtype=np.float64), hit, impact_position, impact_time)


def apoapsis_radius(initial_position, speed: float, pitch: float, yaw: float, time_step: float = 1.0,
                    max_time: float = 86_400.0) -> float | None:
    """ Like ``native.apoapsis_radius``. """
    apoapsis = Apoapsis(0.0, _dvec3(initial_position), speed, yaw=yaw, time_step=time_step, max_time=max_time)
    return apoapsis.apoapsis_radius(pitch)


def optimal_angle(desired_altitude_m: float, initial_position, speed: float, fixed_angle: float,
                  solve_for_pitch: bool, angle_0: float, angle_1: float, tolerance_m: float = 1.0,
                  max_iterations: int = 50, time_step: float = 1.0, max_time: float = 86_400.0) -> float:
    """ Like ``native.optimal_angle``, and raises the same errors. """
    fixed = {"yaw": fixed_angle} if solve_for_pitch else {"pitch": fixed_angle}
    apoapsis = Apoapsis(desired_altitude_m, _dvec3(initial_position), speed, **fixed, time_step=time_step,
                        max_time=max_time)
    return apoapsis.solve(angle_0, angle_1, tolerance_m, max_iterations)


def circular_burn(initial_position, initial_velocity, time_step: float, max_time: float) -> ApoapsisBurn | None:
    """ Like ``native.circular_burn``. """

    burn = CircularBurn(_dvec3(initial_position), 0.0, 0.0, 0.0, time_step, max_time)
    burn.trajectory.velocity = _dvec3(initial_velocity)  # Given as a vector rather than (speed, pitch, yaw).

    solution = burn.solve()
    if solution is None:
        return None
    record, delta_v = solution
    return ApoapsisBurn(np.array(tuple(record.position)), np.array(tuple(record.velocity)), float(record.time),
                        np.array(tuple(delta_v)))
