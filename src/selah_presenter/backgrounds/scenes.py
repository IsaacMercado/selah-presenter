"""Escenas GLSL de los fondos.

Contrato de una escena: el cuerpo define ``void main()`` y usa el ``sceneUV()``
del encabezado. Todas las animaciones dependen de ``u_phase`` (0..1) y de
funciones periódicas (``sin``/``cos`` de ``TAU * u_phase`` o ruido muestreado
sobre un círculo), así que el frame ``u_phase = 1`` es idéntico al ``0`` y el
video queda en bucle perfecto sin crossfade.
"""

from __future__ import annotations

from dataclasses import dataclass, field

VERTEX_SHADER = """
#version 330 core

void main() {
    // Triángulo que cubre la pantalla sin buffers de vértices.
    vec2 corner = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(corner * 2.0 - 1.0, 0.0, 1.0);
}
"""

HEADER = """
#version 330 core

out vec4 fragColor;

uniform vec2  u_resolution;
uniform float u_phase;      // 0..1, una vuelta completa del bucle
uniform float u_seed;
uniform vec3  u_c0;
uniform vec3  u_c1;
uniform vec3  u_c2;
uniform vec3  u_c3;
uniform float u_zoom;
uniform float u_detail;
uniform float u_safe;
uniform float u_vignette;
uniform float u_grain;

#define TAU 6.283185307179586
#define PI  3.141592653589793

float hash21(vec2 p) {
    p = fract(p * vec2(127.1, 311.7) + u_seed * 0.6180339887);
    p += dot(p, p + 34.23);
    return fract(p.x * p.y);
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm(vec2 p, int octaves) {
    const mat2 rotation = mat2(0.8, 0.6, -0.6, 0.8);
    float total = 0.0;
    float amplitude = 0.5;
    for (int i = 0; i < 6; i++) {
        if (i >= octaves) break;
        total += amplitude * vnoise(p);
        p = rotation * p * 2.03;
        amplitude *= 0.5;
    }
    return total;
}

// Traslación sobre un círculo: vuelve exactamente al punto de partida.
vec2 loopOffset(float radius, float turns) {
    float angle = TAU * u_phase * turns;
    return vec2(cos(angle), sin(angle)) * radius;
}

// uv con (0,0) abajo-izquierda y (1,1) arriba-derecha, ya con zoom aplicado.
vec2 sceneUV() {
    vec2 uv = gl_FragCoord.xy / u_resolution;
    uv.y = 1.0 - uv.y;   // el framebuffer se lee de abajo hacia arriba
    return (uv - 0.5) / max(u_zoom, 0.01) + 0.5;
}

// Viñeta, zona segura para el texto y grano periódico.
vec3 finish(vec3 color, vec2 uv) {
    vec2 vignetteUV = (uv - 0.5) * vec2(1.0, 0.92);
    color *= 1.0 - u_vignette * dot(vignetteUV, vignetteUV) * 2.2;

    vec2 safeUV = (uv - vec2(0.5, 0.52)) * vec2(0.95, 1.45);
    float openArea = smoothstep(0.26, 0.80, length(safeUV));
    // Aplana el centro hacia el color medio de la paleta: oscurece en paletas
    // oscuras y aclara en las claras, siempre a favor de la legibilidad.
    color = mix(color, u_c1 * 0.85, 0.55 * u_safe * (1.0 - openArea));

    float angle = TAU * u_phase;
    float grain = hash21(floor(uv * u_resolution) + vec2(cos(angle), sin(angle)) * 1777.0);
    color += (grain - 0.5) * u_grain;

    return clamp(color, 0.0, 1.0);
}
"""

GRADIENT = """
void main() {
    vec2 uv = sceneUV();

    vec2 drift = loopOffset(1.6, 1.0);
    float mottle = fbm(uv * 2.2 + drift, 4) - 0.5;

    // Base diagonal de c0 a c1, con una textura mínima para evitar bandas.
    float base = 0.55 * uv.x + 0.45 * uv.y;
    vec3 color = mix(u_c0, u_c1, smoothstep(0.05, 0.95, base + mottle * 0.10));

    // Tres luces ancladas que orbitan apenas.
    vec2 anchors[3] = vec2[3](vec2(0.24, 0.74), vec2(0.78, 0.62), vec2(0.52, 0.18));
    vec3 tints[3] = vec3[3](u_c2, u_c3, u_c2);
    for (int i = 0; i < 3; i++) {
        float fi = float(i);
        float direction = mod(fi, 2.0) < 0.5 ? 1.0 : -1.0;
        vec2 center = anchors[i] + 0.09 * vec2(
            sin(TAU * u_phase * direction + fi * 2.0 + u_seed),
            cos(TAU * u_phase + fi * 1.3 + u_seed * 0.7)
        );
        float radius = 0.30 + 0.06 * sin(fi * 2.1 + u_seed);
        vec2 delta = (uv - center) * vec2(1.0, 0.90);
        float weight = exp(-dot(delta, delta) / (radius * radius));
        color += tints[i] * weight * 0.55;
    }

    // Banda de luz en diagonal. Se evita pow() con base potencialmente negativa.
    float bandPos = 0.15 + 0.10 * sin(TAU * u_phase + u_seed);
    float bandBase = (uv.y - uv.x * 0.6 - bandPos) * 4.0;
    float band = exp(-bandBase * bandBase);
    color += u_c3 * band * 0.10;

    color = 1.0 - exp(-color * 1.25);
    fragColor = vec4(finish(color, uv), 1.0);
}
"""

AURORA = """
void main() {
    vec2 uv = sceneUV();
    float aspect = u_resolution.x / u_resolution.y;

    // Cielo: más profundo arriba.
    vec3 color = mix(u_c0 * 0.65, u_c0, smoothstep(0.0, 0.8, uv.y));
    color = mix(color, u_c1 * 0.75, smoothstep(0.30, 1.0, uv.y) * 0.45);

    // Estrellas: pocas, redondas, con parpadeo periódico.
    vec2 starUV = vec2(uv.x * aspect, uv.y) * 200.0;
    vec2 cell = floor(starUV);
    vec2 local = fract(starUV) - 0.5;
    float chance = hash21(cell);
    float star = (1.0 - smoothstep(0.0, 0.30, length(local)))
        * smoothstep(0.975, 0.999, chance);
    float twinkle = 0.65 + 0.35 * sin(TAU * u_phase * 2.0 + hash21(cell + 3.7) * TAU);
    color += vec3(0.82, 0.90, 1.0) * star * twinkle * smoothstep(0.40, 0.85, uv.y);

    // Resplandor bajo el horizonte.
    color += u_c2 * 0.10 * exp(-abs(uv.y - 0.16) * 9.0);

    // Tres cortinas de luz con copete irregular.
    for (int i = 0; i < 3; i++) {
        float fi = float(i);
        float direction = mod(fi, 2.0) < 0.5 ? 1.0 : -1.0;
        vec2 drift = loopOffset(1.1 + fi * 0.5, direction);

        float centerX = 0.15 + fi * 0.30 + 0.05 * sin(fi * 2.7 + u_seed)
            + 0.02 * sin(TAU * u_phase * direction);
        float width = 0.14;

        // La columna se curva apenas con la altura.
        float curve = 0.06 * sin(uv.y * 2.4 + fi * 2.0 + u_seed);
        float columnBase = (uv.x - centerX - curve) / width;
        float column = exp(-columnBase * columnBase);

        // Borde inferior y superior irregulares: esto es lo que la hace orgánica.
        float baseLine = 0.18 + 0.03 * sin(fi * 1.3 + u_seed);
        float topLine = 0.55 + 0.45 * (fbm(vec2(uv.x * 2.0 + fi * 4.0, 0.0) + drift, 3) - 0.30);
        float vertical = smoothstep(baseLine, baseLine + 0.10, uv.y)
            * (1.0 - smoothstep(topLine - 0.30, topLine, uv.y));

        float filaments = 0.35 + 0.65 * smoothstep(0.30, 0.80,
            fbm(vec2(uv.x * 22.0 + fi * 7.0, uv.y * 1.1) + drift * 1.2, 4));

        vec3 tint = mix(u_c2, u_c3, smoothstep(baseLine, topLine, uv.y));
        color += tint * column * vertical * filaments * (1.35 - fi * 0.18);

        // Borde inferior luminoso.
        color += mix(u_c2, u_c3, 0.20) * column * exp(-abs(uv.y - baseLine) * 14.0) * filaments * 0.45;
    }

    color = 1.0 - exp(-color * 1.30);
    fragColor = vec4(finish(color, uv), 1.0);
}
"""

CLOUDS = """
void main() {
    vec2 uv = sceneUV();
    float aspect = u_resolution.x / u_resolution.y;
    vec2 p = vec2(uv.x * aspect, uv.y) * 1.6;

    vec2 drift = loopOffset(0.9, 1.0);
    vec2 q = p + drift;

    float warpA = fbm(q * 0.7, 3);
    float warpB = fbm(q * 1.3 + vec2(4.7, 2.3) + warpA * 2.0, 4);
    float density = fbm(q * 0.60 + warpB * 2.2, int(u_detail));
    density = smoothstep(0.40, 0.72, density);

    // Más nubes abajo; cielo despejado arriba.
    density *= (1.0 - smoothstep(0.30, 1.0, uv.y)) * 0.78 + 0.22;

    // Relieve aproximado para sombrear los bordes.
    float relief = fbm(q * 0.60 + warpB * 2.2 + vec2(0.030, 0.050), 4)
        - fbm(q * 0.60 + warpB * 2.2 - vec2(0.030, 0.050), 4);

    vec3 sky = mix(u_c1, u_c0, smoothstep(0.0, 1.0, uv.y));

    // Sol bajo detrás de las nubes.
    vec2 sun = vec2(0.68, 0.28);
    float sunGlow = exp(-length((uv - sun) * vec2(1.0, 1.2)) * 2.6);

    vec3 lit = mix(u_c2, u_c3, smoothstep(0.20, 0.90, uv.y + relief * 2.0));
    lit *= 1.0 + relief * 2.5;

    vec3 color = sky;
    color += u_c3 * sunGlow * 0.55;
    color = mix(color, lit, density * 0.85);
    color += u_c3 * sunGlow * density * 0.40;   // borde iluminado
    color += u_c3 * density * density * 0.12;   // luz dispersa en las nubes

    color *= 0.96 + 0.04 * cos(TAU * u_phase);
    color = 1.0 - exp(-color * 1.10);
    fragColor = vec4(finish(color, uv), 1.0);
}
"""

RAYS = """
void main() {
    vec2 uv = sceneUV();
    vec2 origin = vec2(0.5 + 0.08 * sin(TAU * u_phase + u_seed), 1.05);
    vec2 delta = uv - origin;
    float angle = atan(delta.y, delta.x);
    float radius = length(delta);

    // Ruido muestreado sobre un círculo: periódico en el ángulo, sin costura en ±PI.
    vec2 ring = vec2(cos(angle), sin(angle));
    float beams = fbm(ring * 3.0 + loopOffset(1.0, 1.0), 5);
    float shafts = pow(max(smoothstep(0.30, 0.85, beams), 0.0), 1.6);

    vec3 color = mix(u_c0, u_c1, smoothstep(0.0, 1.0, uv.y * 0.75 + 0.25));
    vec3 tint = mix(u_c2, u_c3, smoothstep(0.10, 0.85, radius));

    float falloff = exp(-radius * 1.1);
    color += tint * shafts * falloff * 2.2;
    color += tint * exp(-radius * 2.2) * 0.18;
    color += u_c3 * exp(-radius * 4.0) * 1.10;   // núcleo de luz

    color = 1.0 - exp(-color * 1.15);
    fragColor = vec4(finish(color, uv), 1.0);
}
"""


@dataclass(frozen=True)
class Scene:
    key: str
    title: str
    description: str
    fragment: str
    defaults: dict[str, float] = field(default_factory=dict)


SCENES: dict[str, Scene] = {
    scene.key: scene
    for scene in (
        Scene(
            key="gradient",
            title="Gradiente en movimiento",
            description="Manchas suaves de color que se desplazan. El fondo más neutro.",
            fragment=GRADIENT,
            defaults={"detail": 4, "safe": 0.35, "vignette": 0.42, "grain": 0.015},
        ),
        Scene(
            key="aurora",
            title="Aurora boreal",
            description="Cortinas de luz con estrellas sobre un cielo profundo.",
            fragment=AURORA,
            defaults={"detail": 4, "safe": 0.30, "vignette": 0.55, "grain": 0.015},
        ),
        Scene(
            key="clouds",
            title="Nubes en movimiento",
            description="Cielo con nubes iluminadas por el sol; sirve claro u oscuro.",
            fragment=CLOUDS,
            defaults={"detail": 5, "safe": 0.40, "vignette": 0.35, "grain": 0.015},
        ),
        Scene(
            key="rays",
            title="Rayos de luz",
            description="Haces volumétricos desde una fuente de luz que respira.",
            fragment=RAYS,
            defaults={"detail": 4, "safe": 0.45, "vignette": 0.50, "grain": 0.015},
        ),
    )
}

DEFAULT_SCENE = "gradient"


def get_scene(key: str) -> Scene:
    try:
        return SCENES[key]
    except KeyError as exc:
        valid = ", ".join(sorted(SCENES))
        raise KeyError(f"escena desconocida {key!r}; disponibles: {valid}") from exc
