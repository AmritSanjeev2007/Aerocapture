# pyright: standard

""" The Runge-Kutta methods which step the spacecraft's state forward in time: the classical 4th-order Runge-Kutta
(RK4) with a fixed time step, and the Runge-Kutta-Fehlberg method (RKF45) with an adaptive one. A ``Solver`` says
which, and ``advance`` takes a step with either, so everything which flies the spacecraft (``calc/trajectory.py``)
works with both.

RKF45 evaluates the acceleration six times per step and combines the results in two ways: a 4th- and a 5th-order
estimate of the next state. Their difference estimates the error of the step: if it's larger than the tolerance,
the step is retried with a shorter time step. Either way, the next time step is scaled by
``SAFETY * (tolerance / error)^(1/5)``, so the steps are short in the atmosphere, where the drag changes quickly, and
long in the vacuum outside it. The 5th-order estimate is the one kept (local extrapolation). The error is the larger
of the position error (m) and the velocity error (m/s): like a single absolute tolerance on the state.

The step sequence of RKF45 changes slightly with the initial angle, so the apoapsis is a slightly noisy function of
it. The secant method stops at 1 m, so it needs that noise to be well under 1 m, i.e. a tolerance of about 1e-7 or
tighter (see ``calc/solver_comparison.py``). """

import math
from typing import NamedTuple

from numba import njit

from calc.physics import Spacecraft, State, acceleration
from calc.vectors import magnitude

SAFETY = 0.9
""" The next time step is scaled by a little less than the error estimate suggests, so fewer steps are rejected. """
MIN_SCALE, MAX_SCALE = 0.2, 5.0
""" The time step shrinks or grows by at most these factors per step. """
MIN_TIME_STEP = 1e-6
""" Steps this short (s) are accepted whatever their error, so a discontinuity can't stall the integration. """


class Solver(NamedTuple):
    """ How the state is stepped forward. Make one with ``rk4`` or ``rkf45``. """

    adaptive: bool
    """ RKF45 with an adaptive time step if true, otherwise RK4 with a fixed one. """
    time_step: float
    """ The time step (s), or the first one tried if ``adaptive``. """
    tolerance: float
    """ The largest error of a step (m, and m/s for the velocity) if ``adaptive``. """
    max_time_step: float
    """ The longest time step (s) if ``adaptive``. """


def rk4(time_step: float) -> Solver:
    """ The classical 4th-order Runge-Kutta, with a fixed ``time_step`` (s). """
    return Solver(False, float(time_step), 0.0, math.inf)


def rkf45(tolerance: float, max_time_step: float = math.inf, initial_time_step: float = 1.0) -> Solver:
    """ The Runge-Kutta-Fehlberg method, with adaptive steps whose estimated error is at most ``tolerance`` (m, and
    m/s for the velocity), and at most ``max_time_step`` (s) long. """
    return Solver(True, float(initial_time_step), float(tolerance), float(max_time_step))


# ---- The steps, compiled with Numba -------------------------------------------------------------------------------

@njit(cache=True)
def rk4_step(state: State, dt: float, spacecraft: Spacecraft) -> State:
    """ One step of the classical 4th-order Runge-Kutta: the state at step n + 1 from the state at step n. """
    position, velocity = state.position, state.velocity

    k_1pos = dt * velocity
    k_1vel = dt * acceleration(position, velocity, spacecraft)

    k_2pos = dt * (velocity + 0.5*k_1vel)
    k_2vel = dt * acceleration(position + 0.5*k_1pos, velocity + 0.5*k_1vel, spacecraft)

    k_3pos = dt * (velocity + 0.5*k_2vel)
    k_3vel = dt * acceleration(position + 0.5*k_2pos, velocity + 0.5*k_2vel, spacecraft)

    k_4pos = dt * (velocity + k_3vel)
    k_4vel = dt * acceleration(position + k_3pos, velocity + k_3vel, spacecraft)

    return State(position + (1/6)*(k_1pos + 2*k_2pos + 2*k_3pos + k_4pos),
                 velocity + (1/6)*(k_1vel + 2*k_2vel + 2*k_3vel + k_4vel), state.time + dt)


@njit(cache=True)
def rkf45_step(state: State, dt: float, spacecraft: Spacecraft):
    """ One Runge-Kutta-Fehlberg step: the 5th-order estimate of the state at step n + 1 from the state at step n,
    and the estimated error of the step (the larger of the position and velocity errors). """
    position, velocity = state.position, state.velocity

    def stage(position_change, velocity_change):
        """ (k_pos, k_vel) at the stage ``position_change`` and ``velocity_change`` away from the state, like
        ``k_2pos`` and ``k_2vel`` in ``rk4_step``. """
        return (
            dt * (velocity + velocity_change),
            dt * acceleration(position + position_change, velocity + velocity_change, spacecraft)
        )

    k_1pos, k_1vel = dt * velocity, dt * acceleration(position, velocity, spacecraft)
    k_2pos, k_2vel = stage(
        (1/4)*k_1pos,
        (1/4)*k_1vel,
    )
    k_3pos, k_3vel = stage(
        (3/32)*k_1pos + (9/32)*k_2pos,
        (3/32)*k_1vel + (9/32)*k_2vel,
    )
    k_4pos, k_4vel = stage(
        (1932/2197)*k_1pos - (7200/2197)*k_2pos + (7296/2197)*k_3pos,
        (1932/2197)*k_1vel - (7200/2197)*k_2vel + (7296/2197)*k_3vel,
    )
    k_5pos, k_5vel = stage(
        (439/216)*k_1pos - 8*k_2pos + (3680/513)*k_3pos - (845/4104)*k_4pos,
        (439/216)*k_1vel - 8*k_2vel + (3680/513)*k_3vel - (845/4104)*k_4vel,
    )
    k_6pos, k_6vel = stage(
        -(8/27)*k_1pos + 2*k_2pos - (3544/2565)*k_3pos + (1859/4104)*k_4pos - (11/40)*k_5pos,
        -(8/27)*k_1vel + 2*k_2vel - (3544/2565)*k_3vel + (1859/4104)*k_4vel - (11/40)*k_5vel,
    )

    # The 5th-order estimate: y + 16/135 k1 + 6656/12825 k3 + 28561/56430 k4 - 9/50 k5 + 2/55 k6
    position_5 = position + (16/135)*k_1pos + (6656/12825)*k_3pos + (28561/56430)*k_4pos - (9/50)*k_5pos + (2/55)*k_6pos
    velocity_5 = velocity + (16/135)*k_1vel + (6656/12825)*k_3vel + (28561/56430)*k_4vel - (9/50)*k_5vel + (2/55)*k_6vel
    # The 4th-order estimate: y + 25/216 k1 + 1408/2565 k3 + 2197/4104 k4 - 1/5 k5
    position_4 = position + (25/216)*k_1pos + (1408/2565)*k_3pos + (2197/4104)*k_4pos - (1/5)*k_5pos
    velocity_4 = velocity + (25/216)*k_1vel + (1408/2565)*k_3vel + (2197/4104)*k_4vel - (1/5)*k_5vel

    error = max(magnitude(position_5 - position_4), magnitude(velocity_5 - velocity_4))
    return State(position_5, velocity_5, state.time + dt), error


@njit(cache=True)
def runge_kutta_step(state: State, dt: float, solver: Solver, spacecraft: Spacecraft):
    """ One step of length ``dt`` (s) from ``state`` with the solver's method: the next state, and the estimated
    error of the step (0 for RK4, which doesn't estimate it). """

    if solver.adaptive: return rkf45_step(state, dt, spacecraft)
    else: return rk4_step(state, dt, spacecraft), 0.0


@njit(cache=True)
def advance(state: State, dt: float, solver: Solver, spacecraft: Spacecraft):
    """ One accepted step from ``state``, trying a time step of ``dt`` first. Returns the next state, the time step
    taken, the time step to try next and how many steps were tried (more than 1 if some were rejected). With a fixed
    time step, the step is always accepted and the time step stays the same. """

    tries = 0
    while True:
        tries += 1
        dt = min(dt, solver.max_time_step)
        next_state, error = runge_kutta_step(state, dt, solver, spacecraft)
        if not solver.adaptive:
            return next_state, dt, dt, tries

        # How many times larger than tolerable the error is (<= 1 means the step is accepted).
        relative_error = error / solver.tolerance
        scale = MAX_SCALE if relative_error == 0.0 else min(max(SAFETY * relative_error ** -0.2, MIN_SCALE), MAX_SCALE)
        if relative_error <= 1.0 or dt <= MIN_TIME_STEP:
            return next_state, dt, min(dt * scale, solver.max_time_step), tries
        dt = max(dt * scale, MIN_TIME_STEP)
