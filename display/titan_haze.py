# pyright: standard

""" Creates a custom Ursina Entity for representing Titan's atmospheric haze. """

from panda3d.core import TransparencyAttrib
from typing import Any
from ursina import Entity, Shader, Vec3

from .constants import HAZE_FRAGMENT_SHADER_PATH, HAZE_TOP_KM, HAZE_VERTEX_SHADER_PATH, TITAN_RADIUS_KM


class TitanHaze(Entity):
    """ Titan's atmospheric haze: a shell around Titan whose shader works out how much haze each pixel looks
    through. """
    def __init__(
        self,
        model: Any,
        scale: float,
        haze_color: tuple[float, float, float],
        haze_scale_height: float,
        haze_density_per_km: float,
        sun_dir: Vec3,
    ):
        vertex_src = HAZE_VERTEX_SHADER_PATH.read_text()
        fragment_src = HAZE_FRAGMENT_SHADER_PATH.read_text()

        # Made before the entity, but only set by ``super().__init__``: the entity has to exist to take a shader.
        shader = Shader(vertex=vertex_src, fragment=fragment_src)

        super().__init__(model=model, scale=scale, shader=shader)

        self.setTransparency(TransparencyAttrib.M_alpha)
        self.setDepthWrite(False)

        shader_inputs: dict[str, Any] = {
            "sun_dir": sun_dir,
            "haze_color": Vec3(*haze_color),
            "radius": TITAN_RADIUS_KM,
            "top": scale,
            "scale_height": haze_scale_height,
            "density": haze_density_per_km,
        }

        for name, value in shader_inputs.items():
            self.set_shader_input(name, value)

    def update_haze(self, camera_altitude_km: float, camera_world_position: Any):
        """ Follows the camera: called every frame. """
        # From inside the haze only the shell's far side is there to draw, and Titan would hide it, so it's drawn
        # without the depth test (the shader stops at the surface itself).
        inside_haze = camera_altitude_km < HAZE_TOP_KM
        self.setTwoSided(inside_haze)
        self.setDepthTest(not inside_haze)
        self.set_shader_input("camera_pos", camera_world_position)
