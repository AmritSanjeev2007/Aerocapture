# pyright: standard

""" The main entry point into the program: it creates the window, the scene and the control panel, and connects the
panel to the calculations.

    calc/mission.py      every calculation the app needs (trajectory, outcome, burn, optimization)
    display/scene.py     the 3D scene, made of Ursina entities
    display/gui.py       the control panel
    background_task.py   runs the slow calculations without freezing the window

Hold the right mouse button to orbit, the middle one to pan, and scroll to zoom. Home recentres on Titan.

The calculations are compiled by Numba the first time they run (about ten seconds), and the compiled code is cached,
so later starts are quick. """

import argparse
import os
import sys
import time
from pathlib import Path

START = time.perf_counter()

FROZEN = getattr(sys, "frozen", False)
""" Whether this is the packaged .exe (see Aerocapture.spec). """
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
""" The folder of main.py, or of the .exe. """
USER_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Aerocapture"
""" Where the packaged .exe keeps what it writes, as the folder it's in may not be writable. """
if FROZEN:
    os.environ.setdefault("NUMBA_CACHE_DIR", str(USER_DATA_DIR / "numba"))  # Before Numba is imported.

from panda3d.core import Filename, loadPrcFileData
loadPrcFileData("", "driver-generate-mipmaps 1")  # Let the GPU make the mipmaps of the large maps.
from ursina import Ursina

from background_task import BackgroundTask
from calc import mission
from calc.export import export_csv
from calc.solver_comparison import save_comparison
from display.constants import INITIAL_WINDOW_SIZE
from display.gui import Gui
from display.scene import Scene

COMPARISON_PATH = (USER_DATA_DIR if FROZEN else APP_DIR) / "solver_comparison.txt"
""" Where Compare solvers saves its tables. """
EXPORT_FOLDERS = [APP_DIR / "exports", Path.home() / "Documents" / "Aerocapture"]
""" Where Export CSV saves trajectories: the first of these it can write to. """

parser = argparse.ArgumentParser(description="Aerocapture of a spacecraft at Titan.")
parser.add_argument("--screenshot", type=Path, help="save a screenshot here once started, then quit")
args = parser.parse_args()

app = Ursina(title="Titan Aerocapture", size=INITIAL_WINDOW_SIZE, development_mode=False, vsync=True)
state = {**mission.INITIAL_STATE, "position_km": list(mission.INITIAL_STATE["position_km"])}
gui = Gui(state)
scene = Scene(gui.bottom_left)


# ---- The calculations -------------------------------------------------------------------------------------------

shown = {}
""" The trajectory on screen, its burn and the description of its outcome, for Export CSV. """


def simulate():
    """ Calculates and shows the trajectory for the current initial state, and describes its outcome. """
    trajectory, burn, description = mission.simulate(state)
    shown.update(trajectory=trajectory, burn=burn, description=description)
    scene.set_trajectory(trajectory.positions, trajectory.times)
    scene.set_burn(burn)
    gui.show_outcome(description)


def show_optimal_angle(result: tuple[str, float]):
    name, angle = result
    state[name] = angle
    gui.show_angle(name, angle)
    gui.show_status(f"Optimal {name}: {angle:.6f} deg")
    simulate()


def show_optimisation_failure(error: Exception):
    # The secant method needs the current angle to give a captured orbit, which only happens in a narrow range.
    gui.show_status(f"{error}\nMove the free angle until the outcome shows an apoapsis, then retry.")


optimiser = BackgroundTask(show_optimal_angle, show_optimisation_failure)


def start_optimisation():
    """ Finds the free angle giving the desired apoapsis, in the background. """
    if not (state["lock_pitch"] or state["lock_yaw"]):
        gui.show_status("Lock the pitch or the yaw first")
    elif not optimiser.running:
        gui.show_status(f"Optimizing the {'pitch' if state['lock_yaw'] else 'yaw'}...")
        optimiser.start(mission.optimise, {**state, "position_km": list(state["position_km"])})  # A snapshot


def show_comparison(_):
    gui.show_status(f"Saved the comparison to {COMPARISON_PATH.name}")
    print(COMPARISON_PATH.read_text(encoding="utf-8"))
    try:
        os.startfile(COMPARISON_PATH)  # Opens it in the default text editor (Windows only).
    except (AttributeError, OSError):
        pass


comparison = BackgroundTask(show_comparison, lambda error: gui.show_status(f"The comparison failed: {error}"))


def start_comparison():
    """ Compares the fixed-step RK4 with RKF45 (``calc/solver_comparison.py``) in the background. """
    if not comparison.running:
        gui.show_status("Comparing RK4 and RKF45 (about 20 s)...")
        comparison.start(save_comparison, COMPARISON_PATH)


def export_trajectory():
    """ Saves the trajectory on screen as a CSV file (see ``calc/export.py``). """
    try:
        path = export_csv(EXPORT_FOLDERS, state, shown["trajectory"], shown["burn"], shown["description"],
                          mission.TIME_STEP)
        gui.show_status(f"Exported {len(shown['trajectory']):,} points to {path.parent.name}/{path.name}")
    except OSError as error:
        gui.show_status(f"The export failed: {error}")


gui.create_panel(scene, on_change=simulate, on_optimise=start_optimisation, on_compare=start_comparison,
                 on_export=export_trajectory)


# ---- Keyboard and per-frame updates ------------------------------------------------------------------------------

def input(key):
    """ Home recentres on Titan and Escape quits. Ursina calls the module level ``input`` on every key press. """
    if key == "home":
        scene.recentre()
    elif key == "escape":
        app.userExit()


def update():
    """ Ursina calls the module level ``update`` every frame. """
    optimiser.poll()
    comparison.poll()
    scene.update()
    gui.update(scene.camera_altitude_km)


def first_frame(task):
    print(f"Started in {time.perf_counter() - START:.1f} s")
    if args.screenshot:
        app.win.saveScreenshot(Filename.fromOsSpecific(str(args.screenshot.resolve())))
        print(f"Saved {args.screenshot}")
        app.userExit()
    return task.done


simulate()
app.taskMgr.doMethodLater(3.0 if args.screenshot else 0.0, first_frame, "first frame")
app.run()
