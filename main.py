# pyright: standard

""" The main entry point into the program: it creates the window, the scene and the control panel, and connects the
panel to the calculations.

    calc/mission.py    every calculation the app needs (trajectory, outcome, burn, optimization)
    display/scene.py   the 3D scene, made of Ursina entities
    display/gui.py     the control panel
    display/constants.py

Hold the right mouse button to orbit, the middle one to pan, and scroll to zoom. Home recentres on Titan.

The calculations are compiled by Numba the first time they run (about ten seconds), and the compiled code is cached,
so later starts are quick. """

import argparse
import os
import sys
import threading
import time
from pathlib import Path

START = time.perf_counter()

if getattr(sys, "frozen", False):
    # Packaged into an .exe (see Aerocapture.spec): cache Numba's compiled code where the user can write.
    os.environ.setdefault("NUMBA_CACHE_DIR", str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Aerocapture" / "numba"))

from panda3d.core import Filename, loadPrcFileData
loadPrcFileData("", "driver-generate-mipmaps 1")  # Let the GPU make the mipmaps of the large maps.
from ursina import Ursina

from calc import mission
from display.constants import INITIAL_WINDOW_SIZE
from display.gui import Gui
from display.scene import Scene

parser = argparse.ArgumentParser(description="Aerocapture of a spacecraft at Titan.")
parser.add_argument("--screenshot", type=Path, help="save a screenshot here once started, then quit")
args = parser.parse_args()

app = Ursina(title="Titan Aerocapture", size=INITIAL_WINDOW_SIZE, development_mode=False, vsync=True)
state = dict(mission.INITIAL_STATE, position_km=list(mission.INITIAL_STATE["position_km"]))
gui = Gui(state)
scene = Scene(gui.bottom_left)


# ---- The calculations -------------------------------------------------------------------------------------------

def simulate():
    """ Calculates and shows the trajectory for the current initial state, and describes its outcome. """
    path, burn, description = mission.simulate(state)
    scene.set_trajectory(path.positions, path.times)
    scene.set_burn(burn)
    gui.show_outcome(description)


optimiser = {"thread": None, "result": None}


def start_optimisation():
    """ Finds the free angle giving the desired apoapsis on a background thread, so the window stays responsive.
    The result is applied in ``update``. """
    if not (state["lock_pitch"] or state["lock_yaw"]):
        gui.show_status("Lock the pitch or the yaw first")
        return
    if optimiser["thread"] is not None:
        return
    gui.show_status(f"Optimizing the {'pitch' if state['lock_yaw'] else 'yaw'}...")
    snapshot = dict(state, position_km=list(state["position_km"]))

    def work():
        try:
            optimiser["result"] = mission.optimise(snapshot)
        except (ValueError, ArithmeticError) as error:
            # The secant method needs the current angle to give a captured orbit, which only happens in a narrow range.
            optimiser["result"] = f"{error}\nMove the free angle until the outcome shows an apoapsis, then retry."

    optimiser["thread"] = threading.Thread(target=work, daemon=True)
    optimiser["thread"].start()


def apply_optimisation():
    if optimiser["thread"] is None or optimiser["thread"].is_alive():
        return
    result, optimiser["thread"], optimiser["result"] = optimiser["result"], None, None
    if isinstance(result, str):
        gui.show_status(result)
        return
    name, angle = result
    state[name] = angle
    gui.show_angle(name, angle)
    gui.show_status(f"Optimal {name}: {angle:.6f} deg")
    simulate()


gui.build(scene, on_change=simulate, on_optimise=start_optimisation)


# ---- Keyboard and per-frame updates ------------------------------------------------------------------------------

def input(key):
    """ Home recentres on Titan and Escape quits. """
    if key == "home":
        scene.recentre()
    elif key == "escape":
        app.userExit()


def update():
    apply_optimisation()
    scene.update()
    gui.update(scene.camera_altitude_km)


simulate()


def first_frame(task):
    print(f"Started in {time.perf_counter() - START:.1f} s")
    if args.screenshot:
        app.win.saveScreenshot(Filename.fromOsSpecific(str(args.screenshot.resolve())))
        print(f"Saved {args.screenshot}")
        app.userExit()
    return task.done


app.taskMgr.doMethodLater(3.0 if args.screenshot else 0.0, first_frame, "first frame")
app.run()
