# pyright: standard

""" The initial pitch or yaw which gives the orbit after the first atmospheric pass the desired apoapsis (see the
"Optimal Angle" section of report.typ).

The apoapsis after the first pass is calculated from the state at atmospheric exit (``calc/orbit.py``), so only the
pass itself is integrated, and the free angle is found with the secant method. All quantities are in SI units (m,
m/s, s, rad). """

import math
from typing import Callable

from calc.constants import TITAN_RADIUS_M
from calc.integrators import Solver, rk4
from calc.orbit import apoapsis_radius
from calc.physics import Spacecraft, State, initial_state
from calc.trajectory import leave_atmosphere

FIRST_PASS_SOLVER = rk4(1.0)
""" The solver of the first atmospheric pass, by default. """
FIRST_PASS_MAX_TIME = 86_400.0
""" The longest the first pass is simulated for (s), as a safety net. """
MAX_HALVINGS = 20
""" How many times a secant step is halved back towards the last good guess when it lands on a trajectory with no
apoapsis (it misses the atmosphere, crashes or escapes). """


def apoapsis_after_first_pass(initial: State, solver: Solver = FIRST_PASS_SOLVER, spacecraft: Spacecraft = Spacecraft()) -> float | None:
    """ The apoapsis distance (m, from Titan's centre) of the orbit just after the first atmospheric pass, or ``None``
    if there's no such orbit (it misses the atmosphere, crashes or escapes). """

    came_out, exit_state, _ = leave_atmosphere(initial, solver, spacecraft, FIRST_PASS_MAX_TIME)
    radius = apoapsis_radius(exit_state) if came_out else math.nan
    return None if math.isnan(radius) else float(radius)


def halve_back_until_defined(f: Callable[[float], float | None], good: float, x: float, error: Exception):
    """ ``(x, f(x))``, with ``x`` moved halfway back towards ``good`` (where ``f`` has a value) until ``f(x)`` has a
    value too. Raises ``error`` if it still has none after ``MAX_HALVINGS`` halvings. """

    value = f(x)
    for _ in range(MAX_HALVINGS):
        if value is not None: return x, value
        x = 0.5 * (good + x)
        value = f(x)

    if value is None: raise error
    return x, value


def secant_method(f: Callable[[float], float | None], x_0: float, x_1: float, tolerance: float, max_iterations: int = 50) -> float:
    """ The root of ``f`` near the guesses ``x_0`` and ``x_1``, to within ``|f| < tolerance``. ``f`` returns
    ``None`` where it has no value (here, where there's no captured orbit): ``x_0`` must have one, and a step that
    lands where there's none is halved back towards the previous guess. That range can be narrower than the gap
    between the guesses, so ``x_1`` is pulled back towards ``x_0`` in the same way. """

    f_0 = f(x_0)
    not_captured = ValueError("The first guess, and a second guess near it, must give a captured orbit (no miss, "
                              "crash or escape).")
    if f_0 is None: raise not_captured
    x_1, f_1 = halve_back_until_defined(f, x_0, x_1, not_captured)

    for _ in range(max_iterations):
        if abs(f_1) < tolerance: return x_1
        if f_1 == f_0: raise ArithmeticError("The secant is flat, so the method can't continue. Try other guesses.")

        x_2 = x_1 - f_1 * (x_1 - x_0) / (f_1 - f_0)
        x_2, f_2 = halve_back_until_defined(f, x_1, x_2, ArithmeticError("The secant method left the range of captured orbits."))
        x_0, f_0, x_1, f_1 = x_1, f_1, x_2, f_2

    raise ArithmeticError(f"The secant method didn't converge within {max_iterations} iterations.")


def calculate_optimal_angle(
    desired_altitude_m: float,
    position,
    speed: float,
    guesses: tuple[float, float],
    pitch: float | None = None,
    yaw: float | None = None,
    spacecraft: Spacecraft = Spacecraft(),
    solver: Solver = FIRST_PASS_SOLVER,
    tolerance_m: float = 1.0,
) -> tuple[float, float]:
    """ The initial (pitch, yaw) giving an apoapsis ``desired_altitude_m`` above Titan's surface after the first
    atmospheric pass, to within ``tolerance_m``, from the initial ``position`` (m) and ``speed`` (m/s). Exactly one of
    ``pitch`` and ``yaw`` is given and held constant, and the other is solved for with the secant method, starting
    from the two ``guesses`` (in rad) for it. """

    if (pitch is None) == (yaw is None):
        raise ValueError("Give exactly one of the pitch and yaw, as the other is solved for.")

    def angles(free_angle: float) -> tuple[float, float]:
        return (free_angle, yaw) if pitch is None else (pitch, free_angle)  # type: ignore[return-value]

    def apoapsis_error(free_angle: float) -> float | None:
        """ How far short of the desired apoapsis the achieved one falls (m), or ``None`` if there's none. """
        radius = apoapsis_after_first_pass(initial_state(position, speed, *angles(free_angle)), solver, spacecraft)
        return None if radius is None else TITAN_RADIUS_M + desired_altitude_m - radius

    return angles(secant_method(apoapsis_error, *guesses, tolerance=tolerance_m))


# Test code (run using "py -m calc.optimal_angle"). Both should find a pitch of 4.884167 deg and a yaw of 10.833173 deg.
if __name__ == "__main__":
    import time

    position = (-12_000_000.0, 2_000_000.0, 0.0)
    for name, fixed, guesses in (("pitch", {"yaw": 0.0}, (4.875, 4.8875)), ("yaw", {"pitch": 0.0}, (10.825, 10.83))):
        start = time.perf_counter()
        pitch, yaw = calculate_optimal_angle(9_000_000, position, 6_500, tuple(map(math.radians, guesses)), **fixed)
        elapsed = time.perf_counter() - start

        radius = apoapsis_after_first_pass(initial_state(position, 6_500, pitch, yaw)) or 0.0
        print(f"Solving for the {name}: pitch = {math.degrees(pitch):.6f} deg, yaw = {math.degrees(yaw):.6f} deg, "
              f"apoapsis altitude = {radius - TITAN_RADIUS_M:,.1f} m ({elapsed * 1000:.1f} ms, including compiling on "
              f"the first run)")
