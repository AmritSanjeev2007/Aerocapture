# Aerocapture
Python simulation of aerocapture at Titan. Solves the 2-D equations of motion with a Runge-Kutta integrator and an atmospheric density model, uses the secant method to find the entry angle β that gives a 9,000 km apoapsis after one atmospheric pass, then follows the decaying orbit to find where the spacecraft impacts the surface.

The scene (Titan, Saturn and its rings, the Sun and the stars) is shown in a 3D window made with [Ursina](https://www.ursinaengine.org/) (on Panda3D), out of ordinary Ursina entities. The Sun, Titan and Saturn never move, so their lighting and shadows are baked into their textures.

## Requirements

+ Python 3.14 (or 3.10 to 3.13). Panda3D, which Ursina runs on, has no Python 3.15 version yet.
+ A graphics card and driver that support OpenGL 3.3, which almost all made since 2010 do.
+ [Git LFS](https://git-lfs.com), since the textures in `assets/` are stored with it.
+ About 0.5 GB of free video memory for the textures.

## Setup

1. Clone the repository and download the textures:

   ```bash
   git lfs install
   git clone https://github.com/AmritSanjeev2007/Aerocapture.git
   cd Aerocapture
   git lfs pull
   ```

   If `assets/starmap.jpg` is only a few hundred bytes, the LFS files haven't been downloaded yet. Run `git lfs pull` again.

2. Create a virtual environment and install the dependencies.

   Windows (PowerShell):

   ```powershell
   py -3.14 -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

   macOS / Linux:

   ```bash
   python3.14 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

## Running

From the root of the repository, with the virtual environment activated:

```bash
python main.py
```

It starts in a few seconds. The very first start takes about ten seconds longer, while Numba compiles the calculations (see below).

### Controls

| Input                                  | Action                         |
| -------------------------------------- | ------------------------------ |
| Right mouse drag                       | Orbit                          |
| Middle mouse drag                      | Pan                            |
| Scroll wheel                           | Zoom                           |
| Home                                   | Recentre the view on Titan     |
| Escape                                 | Quit                           |

The camera is Ursina's `EditorCamera`. Type a value into a field and press Enter to apply it.

### Panel

The panel on the right has the same size in pixels in any window. **Display** toggles Saturn, the starfield, the trajectory, the axes gizmo and the citations, changes the brightness of the stars, shows the camera's altitude and the frame rate, and recentres the view on Titan. **Trajectory** sets the spacecraft's initial position, speed, drag coefficient C_D (1.2 by default), lift coefficient C_L (0 by default, as in the brief; positive lifts it away from Titan), pitch and yaw. Lock one angle and press **Optimize** to find the other one giving the desired apoapsis altitude. **Circularise at the apoapsis** adds the burn that makes the orbit circular, drawn as a green arrow along the thrust. The outcome (the apoapsis after the first pass, where and when it impacts, and the burn) is written underneath. The gizmo in the bottom left corner shows the directions of the calculations' x (red), y (green, north) and z (blue) axes.

### Trajectory

`calculate_trajectory` (in `calc/trajectory.py`) steps the spacecraft's state forward from its initial state with a `Solver`, either the fixed-step RK4 (`rk4`) or the adaptive RKF45 (`rkf45`), and returns a `Trajectory` of NumPy arrays (positions, velocities and times, plus where it impacted). `calc/mission.py` makes every calculation the app needs, and `Scene.set_trajectory` draws the result. The line is coloured by time, from blue to red, and Titan and Saturn hide the parts behind them:

```python
initial = initial_state(initial_position, speed, pitch, yaw)
trajectory = calculate_trajectory(initial, rk4(time_step=1.0), max_time=86_400)
scene.set_trajectory(trajectory.positions, trajectory.times)
```

The calculation stops when the spacecraft hits Titan or `max_time` is reached. If it hit Titan, `trajectory.impact` is the state (position in m, time in s) at which it reached the surface, found by bisecting the last time step.

### Compiled calculations (Numba)

The physics is written once, in Python: the accelerations, the Runge-Kutta steps (`calc/integrators.py`, which turn the state at step n into the state at step n + 1) and the loops which repeat them (`calc/trajectory.py`). The functions marked `@njit` are compiled to machine code by [Numba](https://numba.pydata.org/) the first time they're called, so a whole trajectory takes milliseconds. They work on NumPy arrays of doubles, grouped into named tuples (`State`, `Spacecraft`, `Solver`), which Numba compiles too.

The compiled code is cached in `calc/__pycache__` (`cache=True`), and recompiled automatically when a function changes. To run the same functions as normal, slow Python, for example to step through them in a debugger, set `NUMBA_DISABLE_JIT=1`:

```powershell
$env:NUMBA_DISABLE_JIT = "1"; python main.py
```

To check the optimization (it should find a pitch of 4.884167° and a yaw of 10.833173°):

```bash
python -m calc.optimal_angle
```

To compare RK4 with RKF45 (the panel's **Compare solvers**):

```bash
python -m calc.solver_comparison
```

## Building a standalone .exe

The app can be packaged into a single Windows executable, with the textures bundled in:

```powershell
pip install pyinstaller
pyinstaller Aerocapture.spec
```

The result is `dist/Aerocapture.exe` (about 270 MB). It runs on any Windows PC with OpenGL 3.3, without Python installed. It caches Numba's compiled calculations in `%LOCALAPPDATA%\Aerocapture\numba`, so its first start takes about ten seconds longer. It takes a few extra seconds to start, as the bundled files are unpacked first. To see printed messages and errors in a terminal, set `console=True` in `Aerocapture.spec`.

## Project layout

+ `main.py`: the entry point: creates the window, the scene and the panel, and connects the panel to the calculations.
+ `background_task.py`: runs the slow calculations (Optimize, Compare solvers) on another thread, so the window stays responsive.
+ `display/`: the 3D scene and the panel. It doesn't import anything from `calc/`.
  + `scene.py`: the Ursina entities: Titan, Saturn and its rings, the starfield and the Sun, the trajectory and the burn's arrow, the axes gizmo and the camera.
  + `titan_haze.py` and `shaders/`: Titan's atmospheric haze.
  + `gui.py`: the control panel, the camera's altitude and frame rate, and the citations, kept the same size in pixels in any window.
  + `constants.py`: file paths, window and camera settings, and the sizes of the bodies.
+ `calc/`: the calculations.
  + `physics.py`: the spacecraft's state and the equations of motion (gravity, drag and lift).
  + `integrators.py`: the RK4 and RKF45 steps, behind one `Solver`.
  + `trajectory.py`: the loops which fly the spacecraft until something happens (it hits Titan, leaves the atmosphere or reaches the apoapsis), and the bisection which pins down when.
  + `orbit.py`: the orbit through a state when only gravity acts: its energy, its apoapsis, and the burn which makes it circular.
  + `optimal_angle.py`: the apoapsis after the first atmospheric pass, and the secant method for the pitch or yaw giving the desired apoapsis.
  + `circular_burn.py`: the burn at the apoapsis which makes the orbit circular, and the trajectory with it.
  + `solver_comparison.py`: the tables comparing RK4 with RKF45.
  + `mission.py`: every calculation the app makes, from the panel's state.
  + `export.py`: saves a trajectory as a CSV file (Export CSV).
  + `atmosphere.py` and `titan_height_density.csv`: the atmospheric density model of Titan.
  + `vectors.py`: dot and cross products and magnitudes, compiled with Numba.
  + `constants.py`: the physical constants.
+ `assets/`: the meshes, textures and their citations. `body.bam` is the unit sphere used for Titan, Saturn (both drawn as spheres, as in the calculations) and the starfield, and `saturn_rings.bam` is the rings' annulus. Titan's (`titan_lit.jpg`) and Saturn's (`saturn_lit.png`) maps have the sunlight baked in, and Saturn's also has the rings' shadow. The rings are a polar map (`saturn_rings.png`) with Saturn's shadow baked in, the starmap (`starmap.jpg`) is already turned to line up with Saturn's pole, and `sun_glare.png` is the Sun's glare.

References:

Check ``assets/CITATIONS`` for more information.

+ *"Titan Enhanced Color Map (11K)"* by Askaniy Anpilogov
+ *"Saturn 2011 Texture Map"* by Askaniy Anpilogov
+ *"Deep Star Maps 2020"* by Ernie Wright/NASA
