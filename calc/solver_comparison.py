# pyright: standard

""" Compares the fixed-step RK4 with the adaptive RKF45 (see ``calc/integrators.py``) on the brief's case: a 9,000 km
apoapsis, with the yaw held at 0. Run with "py -m calc.solver_comparison", or with the panel's Compare solvers. """

import math
import time
from pathlib import Path

import numpy as np

from calc.integrators import Solver, rk4, rkf45
from calc.optimal_angle import calculate_optimal_angle
from calc.physics import initial_state
from calc.trajectory import calculate_trajectory

POSITION = (-12_000_000.0, 2_000_000.0, 0.0)
SPEED, PITCH, DESIRED_APOAPSIS_M = 6_500.0, math.radians(4.884167), 9_000_000.0
MAX_TIME = 100 * 86_400.0


def compare(time_steps=(10.0, 1.0, 0.1), tolerances=(1e-3, 1e-5, 1e-7, 1e-9), reference_time_step: float = 0.05, repeats: int = 3) -> str:
    """ Tables comparing the solvers with each ``time_steps`` (s) and ``tolerances``:

    1. The whole trajectory, from the start to the impact after the second pass: the acceleration evaluations
       (including rejected RKF45 steps), the runtime, and the errors of the impact time and position against RK4 with
       a ``reference_time_step`` (s).
    2. The pitch the secant method converges to with each solver. """

    initial = initial_state(POSITION, SPEED, PITCH, 0.0)
    solvers: list[tuple[str, Solver]] = (
        [(f"RK4, dt = {dt:g} s", rk4(dt)) for dt in time_steps] +
        [(f"RKF45, tol = {tol:g}", rkf45(tol)) for tol in tolerances]
    )

    reference = calculate_trajectory(initial, rk4(reference_time_step), max_time=MAX_TIME, max_points=10**8).impact
    assert reference is not None, "Expected an impact."

    header = f"{'Method':<18} | {'Evaluations':>11} | {'Time (ms)':>9} | {'Impact time error (s)':>21} | {'Impact position error (m)':>25}"
    rows = ["Whole trajectory, to the impact:", header, "-" * len(header)]

    for name, solver in solvers:
        calculate_trajectory(initial, solver, max_time=MAX_TIME, max_points=10**8)  # The first call compiles it.
        start = time.perf_counter()
        for _ in range(repeats):
            path = calculate_trajectory(initial, solver, max_time=MAX_TIME, max_points=10**8)
        ms = (time.perf_counter() - start) / repeats * 1000
        errors = (f"{abs(path.impact.time - reference.time):>21.2e} | "
                  f"{np.linalg.norm(path.impact.position - reference.position):>25.2e}" if path.impact
                  else f"{'no impact':>21} |")
        rows.append(f"{name:<18} | {path.evaluations:>11,} | {ms:>9.1f} | {errors}")

    rows += ["", "Pitch from the secant method (deg):"]
    for name, solver in solvers:
        try:
            pitch, _ = calculate_optimal_angle(DESIRED_APOAPSIS_M, POSITION, SPEED,
                                               (math.radians(4.875), math.radians(4.8875)), yaw=0.0, solver=solver)
            result = f"{math.degrees(pitch):.7f}"
        except (ValueError, ArithmeticError) as error:
            result = f"failed ({error})"
        rows.append(f"{name:<18} | {result}")
    return "\n".join(rows)


def save_comparison(path: Path) -> None:
    """ Runs ``compare`` and saves its tables to ``path``, with when it ran and how long it took. """
    started = time.perf_counter()
    tables = compare()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"""Fixed-step RK4 vs adaptive RKF45, the brief's case (9,000 km apoapsis, yaw 0)
            Run {time.strftime('%Y-%m-%d %H:%M:%S')}, took {time.perf_counter() - started:.1f} s

            {tables}
            , encoding=\"utf-8\""""
    )


# Test code (run using "py -m calc.solver_comparison").
if __name__ == "__main__":
    print(compare())
