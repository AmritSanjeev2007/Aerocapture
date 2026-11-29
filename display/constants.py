# pyright: standard

""" This module contains all the constants that are shared among all (display) source modules. Distances are in km and directions are in the display frame (see ``scene.py``). """

import sys

from pathlib import Path

import numpy as np

# When packaged into an .exe (see Aerocapture.spec), the bundled files are unpacked into a temporary folder.
_PROJECT_PATH = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))

# ====== FILES =======

ASSETS_PATH = _PROJECT_PATH / "assets"
""" The folder containing all the textures. """
TITAN_TEXTURE_PATH = ASSETS_PATH / "titan_lit.jpg"
SATURN_TEXTURE_PATH = ASSETS_PATH / "saturn_lit.png"
""" Titan's and Saturn's maps with the sunlight (and the rings' shadow) already baked in: they and the Sun never move. """
RINGS_TEXTURE_PATH = ASSETS_PATH / "saturn_rings.png"
""" A polar map of the rings: the angle around Saturn (``atan(z, x)``) across, the radius from the inner edge of the
C ring (bottom) to the outer edge of the A ring (top) up. Its colour has Saturn's shadow baked in, its alpha is the
opacity. """
STARMAP_TEXTURE_PATH = ASSETS_PATH / "starmap.jpg"
""" The starmap, tone mapped to sRGB and already turned into the display frame (``+y`` is Saturn's north pole), mapped
like the bodies: longitude ``atan(x, z)`` and latitude ``asin(y)``. """
SUN_TEXTURE_PATH = ASSETS_PATH / "sun_glare.png"
CITATIONS_PATH = ASSETS_PATH / "CITATIONS"
""" The credits for the textures, shown in the bottom left corner. """
# ====== GUI =======

UI_REFERENCE_HEIGHT = 1000
""" The UI is laid out for a window this many pixels high, and keeps that size in pixels in any window. """
AXES_GIZMO_LENGTH = 0.05
AXES_GIZMO_POSITION = (0.08, 0.16)
""" The length of each axis of the axes gizmo, and the position of its centre from the bottom left corner, in UI
units (``UI_REFERENCE_HEIGHT`` pixels). """
AXIS_COLORS = ((0.96, 0.21, 0.32), (0.54, 0.86, 0.0), (0.17, 0.56, 1.0))
""" The colours of the x, y and z axes (red, green and blue, like Blender's). """
CALC_TO_DISPLAY = np.array([[0.0, 0.0, -1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]])
""" Transforms vectors from the frame of the calculations (``calc/*``, and Ursina's world) to the display frame
(where the maps were baked), and back, since it's its own inverse: ``x_calc = -z``, ``y_calc = y`` and
``z_calc = -x``. The frames share the y axis (Titan's axis of rotation). The axes gizmo shows the calculation
frame's axes.

Note that this is a reflection (its determinant is -1): the calculation frame is left-handed, while the display's
is right-handed, so cross products (e.g. angular momentum) point the opposite way once transformed. """

# ====== WINDOW & CAMERA =======

INITIAL_WINDOW_SIZE = (1600, 1000)
""" The initial size (width, height) of the window at its creation in pixels. """
TRAJECTORY_WIDTH = 2.0
""" The width of the trajectory's line in pixels. """
TRAJECTORY_START_COLOR = (0.35, 0.80, 1.00)
TRAJECTORY_END_COLOR = (1.00, 0.35, 0.45)
""" The trajectory is coloured by time, from its start colour (the first record) to its end colour (the last). """
TRAJECTORY_MAX_DRAWN_POINTS = 50_000
""" Longer trajectories are thinned out to this many points before being drawn. """
BURN_ARROW_COLOR = (0.55, 1.00, 0.45)
""" The colour of the arrow showing the circularising burn's thrust at the apoapsis. """
BURN_ARROW_LENGTH_KM = 3_000.0
""" The length of the burn's arrow. It's fixed (the magnitude is in the panel) so it's visible from afar. """
FIELD_OF_VIEW_DEG = 45.0
SKY_RADIUS_KM = 3.0e6
""" The radius of the sphere the starfield is drawn on, around the camera. It's drawn behind everything anyway. """

# ====== BODIES =======

TITAN_RADIUS_KM = 2574.73
SATURN_RADIUS_KM = 60268.0
""" Saturn's equatorial radius: it's drawn as a sphere, like Titan. """
RINGS_OUTER_RADIUS_KM = 136775.0
""" The outer edge of the A ring, measured from Saturn's centre. """
TITAN_ORBIT_RADIUS_KM = 1221870.0
SATURN_DIRECTION = np.array([-1.0, 0.0, 0.0])
""" The direction from Titan towards Saturn. """
SUN_DIRECTION = np.array([0.2, 0.35, 1.0]) / np.linalg.norm([0.2, 0.35, 1.0])
""" The direction from the scene towards the Sun (i.e., the opposite of the direction the sunlight travels). """
SUN_GLARE_WIDTH = 0.6
""" The width of the Sun's glare (``sun_glare.png``) across the sky, in radians. """
