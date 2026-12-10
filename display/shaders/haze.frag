#version 330

// Titan's haze: the optical depth along the view ray through the shell (stopping at the surface), lit by the Sun.
uniform vec3 camera_pos, sun_dir, haze_color;
uniform float radius, top, scale_height, density;
in vec3 world;
out vec4 color;

vec2 sphere(vec3 o, vec3 d, float r) {  // where the ray o + t d enters and leaves a sphere at the origin (t0 > t1: misses)
    float b = dot(o, d), h = b * b - dot(o, o) + r * r;
    return h < 0.0 ? vec2(1e30, -1e30) : vec2(-b - sqrt(h), -b + sqrt(h));
}

void main() {
    vec3 d = normalize(world - camera_pos);
    vec2 shell = sphere(camera_pos, d, top), surface = sphere(camera_pos, d, radius);
    float t0 = max(shell.x, 0.0), t1 = surface.x < surface.y && surface.x > 0.0 ? surface.x : shell.y;
    float dt = (t1 - t0) / 24.0, tau = 0.0, light = 0.0;

    for (int i = 0; i < 24; i++) {
        vec3 p = camera_pos + d * (t0 + (float(i) + 0.5) * dt);
        float depth = density * exp(-(length(p) - radius) / scale_height) * dt;
        tau += depth;
        light += depth * smoothstep(-0.25, 0.35, dot(normalize(p), sun_dir));  // the night side stays dark
    }

    float forward_scattering = 0.6 + 2.0 * pow(max(dot(d, sun_dir), 0.0), 6.0);
    color = vec4(haze_color * forward_scattering * light / max(tau, 1e-9), 1.0 - exp(-tau));
}
