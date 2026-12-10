"""Builds otls/hassan_biome_tool.hda: SOP "Hassan Biome Tool" (hassan::biome_tool).

    hython tools/build_hassan_biome_tool.py

Run it with Houdini 20.5. Hassan Biome Tool makes natural things procedurally:
rocks, corals, plants, or a cover (moss, lichen, snow, sand) over what comes
in. Chained, each node grows on what the nodes before it made: the pieces
carry s@biome_kind, which the next node's Grow On and Avoid read.
"""

import os
import shutil

import hou

from build_hassan_pipeline import OTLS, _asset, _callback, _p

TYPES = (("rock", "Rock"), ("coral", "Coral"), ("plant", "Plant"), ("cover", "Cover (moss, lichen, snow, sand)"))
STYLES = {
    "rock": (("boulder", "Boulder"), ("pebble", "Pebble"), ("slab", "Slab"), ("layered", "Layered")),
    "coral": (("branching", "Branching"), ("brain", "Brain"), ("fan", "Sea Fan"), ("tube", "Tube")),
    "plant": (("grass", "Grass Tuft"), ("leafy", "Leafy Plant"), ("shrub", "Shrub"), ("seaweed", "Seaweed")),
    "cover": (("moss", "Moss"), ("lichen", "Lichen"), ("snow", "Snow"), ("sand", "Sand")),
}
KINDS = (("*", "Everything"), ("ground", "Ground (not made by a Biome Tool)"), ("rock", "Rock"),
         ("coral", "Coral"), ("plant", "Plant"), ("cover", "Cover"))

# Parameter values a style sets when it is picked; the first style of each
# type is also what the parameters start at.
# Every rock style sets all the rock parameters, so nothing is left over from another style.
_ROCK = dict(rock_prop=(1, 0.72, 0.88), rock_propvar=0.2, rock_jitter=18, rock_facets=4, rock_weather=0.5,
             rock_cornerwear=0.5,
             rock_breaks=3, rock_breakdepth=0.3, rock_undulation=0.04, rock_undscale=1.8, rock_spall=0.35,
             rock_steps=0, rock_stepdepth=0.2, rock_strata=0, rock_stratadepth=0.1, rock_stratatilt=8,
             rock_cavities=0, rock_cavityscale=4, rock_rough=0.004, rock_roughscale=40, rock_detail=0.009,
             rock_color=(0.46, 0.44, 0.41), rock_colorvar=0.12, rock_speckle=0.6, rock_stain=0.4, rock_veins=0)

PRESETS = {
    "boulder": dict(_ROCK),
    "pebble": dict(_ROCK, rock_prop=(1, 0.45, 0.72), rock_propvar=0.25, rock_jitter=25, rock_facets=3, rock_weather=0.92,
                   rock_cornerwear=0.8, rock_breaks=0, rock_undulation=0.015, rock_spall=0, rock_rough=0.0015,
                   rock_color=(0.42, 0.4, 0.37), rock_colorvar=0.45, rock_speckle=0.15, rock_stain=0.1, rock_veins=0.5),
    "slab": dict(_ROCK, rock_prop=(1.3, 0.24, 0.95), rock_jitter=12, rock_facets=2, rock_weather=0.12, rock_cornerwear=0.3,
                 rock_breaks=4, rock_breakdepth=0.35, rock_undulation=0.012, rock_spall=0, rock_steps=3,
                 rock_stepdepth=0.22, rock_strata=8, rock_stratadepth=0.04, rock_stratatilt=1, rock_rough=0.003,
                 rock_color=(0.3, 0.31, 0.33), rock_colorvar=0.1, rock_speckle=0, rock_stain=0.3, rock_veins=0.08),
    "layered": dict(_ROCK, rock_prop=(1.1, 0.85, 0.95), rock_jitter=8, rock_facets=2, rock_weather=0.3, rock_breaks=2,
                    rock_breakdepth=0.25, rock_undulation=0.02, rock_spall=0, rock_strata=9, rock_stratadepth=0.07,
                    rock_stratatilt=4, rock_cavities=0.3, rock_cavityscale=2.8, rock_color=(0.62, 0.46, 0.33), rock_speckle=0.05, rock_stain=0.5),
    "branching": dict(coral_height=1, coral_thickness=0.05, coral_taper=0.55, coral_generations=3,
                      coral_split=3.5, coral_angle=35, coral_wiggle=0.3, coral_upward=0.5, coral_detail=0.008,
                      coral_polyps=0.4, coral_polypscale=60, coral_color_base=(0.55, 0.42, 0.33),
                      coral_color_tip=(0.88, 0.78, 0.62)),
    "brain": dict(coral_dome=0.6, coral_grooves=3.5, coral_groovedepth=0.03, coral_detail=0.012, coral_polyps=0,
                  coral_color_base=(0.42, 0.37, 0.22), coral_color_tip=(0.78, 0.72, 0.45)),
    "fan": dict(coral_height=1, coral_thickness=0.012, coral_taper=0.5, coral_generations=5, coral_split=6,
                coral_angle=40, coral_wiggle=0.15, coral_upward=0.05, coral_detail=0.004, coral_polyps=0.2,
                coral_polypscale=120, coral_color_base=(0.55, 0.12, 0.22), coral_color_tip=(0.92, 0.38, 0.45)),
    "tube": dict(coral_tubes=7, coral_height=0.8, coral_thickness=0.07, coral_wall=0.6, coral_wiggle=0.15,
                 coral_upward=0.6, coral_detail=0.008, coral_polyps=0.15, coral_polypscale=50,
                 coral_color_base=(0.48, 0.28, 0.45), coral_color_tip=(0.78, 0.52, 0.72)),
    "grass": dict(plant_count=40, plant_height=0.5, plant_width=0.015, plant_bend=0.9, plant_spread=0.5,
                  plant_segments=6, plant_color_base=(0.12, 0.25, 0.07), plant_color_tip=(0.45, 0.6, 0.2)),
    "leafy": dict(plant_count=12, plant_height=0.35, plant_width=0.07, plant_leafsize=0.22, plant_bend=0.6,
                  plant_leafangle=55, plant_stem=0.008, plant_segments=8, plant_color_base=(0.1, 0.3, 0.08),
                  plant_color_tip=(0.25, 0.5, 0.15), plant_color_stem=(0.2, 0.3, 0.1)),
    "shrub": dict(plant_count=6, plant_height=0.8, plant_width=0.03, plant_leafsize=0.06, plant_generations=3,
                  plant_spread=0.6, plant_stem=0.015, plant_bend=0.3, plant_leafangle=45, plant_segments=6,
                  plant_color_base=(0.12, 0.28, 0.08), plant_color_tip=(0.3, 0.45, 0.12),
                  plant_color_stem=(0.25, 0.18, 0.12)),
    "seaweed": dict(plant_count=6, plant_height=1.2, plant_width=0.06, plant_bend=0.5, plant_spread=0.3,
                    plant_ruffle=0.5, plant_segments=30, plant_color_base=(0.25, 0.22, 0.06),
                    plant_color_tip=(0.45, 0.42, 0.12)),
    "moss": dict(cover_amount=0.7, cover_patchscale=1.5, cover_thickness=0.02, cover_lumps=0.8,
                 cover_lumpscale=12, cover_detail=0.02, cover_fuzz=1, cover_fuzzdensity=1500,
                 cover_fuzzlength=0.008, cover_color1=(0.13, 0.25, 0.05), cover_color2=(0.35, 0.45, 0.1),
                 slopemax=70),
    "lichen": dict(cover_amount=0.5, cover_patchscale=3, cover_thickness=0.002, cover_lumps=0.5,
                   cover_lumpscale=20, cover_detail=0.015, cover_fuzz=0, cover_color1=(0.55, 0.6, 0.45),
                   cover_color2=(0.75, 0.55, 0.25), slopemax=80),
    "snow": dict(cover_amount=0.9, cover_patchscale=0.8, cover_thickness=0.05, cover_lumps=0.3, cover_lumpscale=3,
                 cover_detail=0.03, cover_fuzz=0, cover_color1=(0.92, 0.94, 0.97), cover_color2=(0.82, 0.86, 0.92),
                 slopemax=45),
    "sand": dict(cover_amount=0.85, cover_patchscale=0.8, cover_thickness=0.03, cover_lumps=0.4, cover_lumpscale=4,
                 cover_detail=0.03, cover_fuzz=0, cover_color1=(0.76, 0.68, 0.5), cover_color2=(0.68, 0.6, 0.42),
                 slopemax=35),
}

# --------------------------------------------------------------------------- VEX

FUNCS = r'''
float band(float v; float lo; float hi; float soft) {
    if (soft <= 0) return v >= lo && v <= hi;
    return smooth(lo - soft, lo, v) * (1 - smooth(hi, hi + soft, v));
}
float fbm(vector p; int oct; float lac; float gain) {
    float n = 0, a = 1, f = 1, norm = 0;
    for (int i = 0; i < oct; i++) {
        n += a * (noise(p * f) - 0.5) * 2;
        norm += a;
        a *= gain;
        f *= lac;
    }
    return n / norm;
}
float ridged(vector p; int oct) {
    float n = 0, a = 1, f = 1, norm = 0;
    for (int i = 0; i < oct; i++) {
        float r = 1 - abs((noise(p * f) - 0.5) * 2);
        n += a * r * r;
        norm += a;
        a *= 0.5;
        f *= 2.03;
    }
    return n / norm;
}
// Slope band and mask: where this node may grow (0..1).
float where(vector N; float m) {
    vector up = normalize(chv("../up"));
    float slope = degrees(acos(clamp(dot(normalize(N), up), -1, 1)));
    return band(slope, ch("../slopemin"), ch("../slopemax"), ch("../slopesoft")) * clamp(m, 0, 1);
}
float mask_value(int input; int pt) {
    string mask = chs("../mask");
    if (mask == "" || !haspointattrib(input, mask)) return 1;
    float m = point(input, mask, pt);
    return chi("../maskinvert") ? 1 - m : m;
}
'''

KIND_FILTER = r'''
// Keeps the primitives whose s@biome_kind matches the pattern (no kind = "ground").
string kind = prim(0, "biome_kind", @primnum);
if (kind == "") kind = "ground";
int keep = 0;
foreach (string pattern; split(chs("../%s"))) {
    if (match(pattern, kind)) keep = 1;
}
if (!keep) removeprim(0, @primnum, 1);
'''

DENSITY_VEX = FUNCS + r'''
f@__dens = where(v@N, mask_value(0, @ptnum));
'''

STANDALONE_VEX = r'''
// Nothing to grow on: every variation in a row, for a look at them.
int V = max(chi("../variations"), 1);
float size = ch("../size");
for (int i = 0; i < V; i++) {
    int pt = addpoint(0, set((i - (V - 1) * 0.5) * size * 1.5, 0, 0));
    setpointattrib(0, "variant", pt, i);
    setpointattrib(0, "__standalone", pt, 1);
}
'''

SURFACE_N_VEX = r'''
// The surface normal at each point, and the point lifted off the surface a hair for the Avoid test.
vector n = normalize(chv("../up"));
if (haspointattrib(0, "N") && length(v@N) > 1e-6) {
    n = normalize(v@N);
} else if (nprimitives(1) > 0) {
    int pr;
    vector uv;
    xyzdist(1, @P, pr, uv);
    n = normalize(prim_normal(1, pr, uv));
}
v@__n = n;
v@__p = @P;
@P += n * 0.001;
'''

PLACE_VEX = r'''
// Where each piece goes: orientation, size, variation, sink.
int V = max(chi("../variations"), 1);
@P = v@__p;
if (haspointattrib(0, "__standalone")) {
    f@pscale = ch("../size");
    p@orient = {0, 0, 0, 1};
    return;
}
// Avoid: no piece inside the pieces it should avoid (winding number of the lifted point;
// with nothing to avoid it is not set reliably).
if (nprimitives(1) > 0 && f@__inside > 0.5) {
    removepoint(0, @ptnum);
    return;
}
float k = @ptnum * 1.6180339 + ch("../seed") * 7.31;
vector up = normalize(chv("../up"));
vector n = v@__n;
vector axis = normalize(lerp(up, n, ch("../align")));
vector perp = cross(axis, vector(rand(set(k, 0.5, 0.9))) - 0.5);
if (length(perp) > 1e-6)
    axis = qrotate(quaternion(radians(ch("../tilt")) * rand(k + 0.3), normalize(perp)), axis);
vector4 q = qmultiply(dihedral({0, 1, 0}, axis), quaternion(rand(k + 0.7) * 2 * PI, {0, 1, 0}));
if (haspointattrib(0, "orient")) q = p@orient;
float var = ch("../sizevar");
float ps = ch("../size") * fit01(rand(k + 1.1), 1 - var, 1 + var);
if (haspointattrib(0, "pscale")) ps *= f@pscale;
f@pscale = ps;
p@orient = q;
if (haspointattrib(0, "variant")) i@variant = abs(i@variant) % V;
else i@variant = int(rand(k + 1.7) * V) % V;
@P -= qrotate(q, {0, 1, 0}) * ch("../sink") * ps;
'''

VARIANTS_VEX = r'''
// One point per variation, at the origin.
for (int i = 0; i < max(chi("../variations"), 1); i++) addpoint(0, {0, 0, 0});
'''

ROCK_SDF = FUNCS + r'''
float smax(float a; float b; float k) {
    if (k <= 1e-6) return max(a, b);
    float h = max(k - abs(a - b), 0) / k;
    return max(a, b) + h * h * k * 0.25;
}
float rock_seed(int v) { return ch("../seed") * 101.3 + v * 17.17; }
// Half the block's width, height and depth.
vector rock_half(int v) {
    float seed = rock_seed(v);
    vector s = chv("../rock_prop") * (1 + ch("../rock_propvar") * (vector(rand(set(seed, 0.37, 0.71))) * 2 - 1));
    return max(s, 0.05) * 0.5;
}
// The box a variation's field is worked out in: tilted joints reach past the half extents.
vector rock_bound(int v) {
    vector h = rock_half(v);
    return h * 1.08 + tan(radians(ch("../rock_jitter"))) * 0.6 * (h.x + h.y + h.z) + 0.03;
}
// Variations are built side by side, this far apart along X.
float rock_pitch() {
    vector p = chv("../rock_prop");
    return 3.5 * max(p.x, max(p.y, p.z)) + 0.5;
}
// Weathering radius: corners and edges of the joint block round off by this much.
float rock_round(vector q; int v) {
    vector h = rock_half(v);
    float hmin = min(h.x, min(h.y, h.z));
    float w = ch("../rock_weather") * hmin * (0.75 + 0.5 * noise(q * 2.3 / max(h.x, h.z) + rock_seed(v)));
    w *= lerp(0.7, 1.25, smooth(-h.y, h.y, q.y));   // the exposed top weathers more than the base
    return clamp(w, 0, hmin * 0.75);   // more would turn the shrunk block inside out
}
// The jointed block (six fracture planes a little off square, and more joints across its corners),
// weathered round: the distance to the block shrunk by r, minus r. A power below 2 wears corners
// more than edges (spheroidal weathering).
float rock_joints(vector q; int v) {
    float seed = rock_seed(v);
    vector h = rock_half(v);
    float jit = tan(radians(ch("../rock_jitter")));
    float r = rock_round(q, v);
    float pw = 2 - 0.8 * ch("../rock_cornerwear");
    float o = 0, inner = -1e9;
    for (int i = 0; i < 6; i++) {
        int ax = i / 2;
        vector n = set(ax == 0, ax == 1, ax == 2) * ((i % 2) ? -1 : 1);
        float j = i == 3 ? jit * 0.25 : jit;   // it rests on its base, which stays flatter
        n = normalize(n + (vector(rand(set(seed + i * 1.7, 0.3, 0.9))) - 0.5) * 2 * j);
        float pl = dot(q, n) - h[ax] * fit01(rand(seed + i * 2.3), 0.9, 1.05) + r;
        o += pow(max(pl, 0), pw);
        inner = max(inner, pl);
    }
    for (int i = 0; i < chi("../rock_facets"); i++) {
        float k = seed + i * 4.13 + 50;
        vector n = sample_direction_uniform(set(rand(k + 0.5), rand(k + 0.9)));
        n.y = max(n.y, -0.3);
        n = normalize(n);
        float support = abs(n.x) * h.x + abs(n.y) * h.y + abs(n.z) * h.z;
        float pl = dot(q, n) - support * fit01(rand(k + 0.3), 0.72, 0.92) + r;
        o += pow(max(pl, 0), pw);
        inner = max(inner, pl);
    }
    return pow(o, 1 / pw) + min(inner, 0) - r;
}

// The bedding coordinate: layers of uneven thickness are whole numbers apart. soft: 0 hard .. 1 soft.
float rock_layer(vector q; int v; export float soft) {
    float seed = rock_seed(v);
    vector h = rock_half(v);
    float hmax = max(h.x, max(h.y, h.z));
    int n = chi("../rock_strata");
    float tilt = radians(ch("../rock_stratatilt")) * rand(seed + 9.1);
    float az = rand(seed + 9.7) * 2 * PI;
    vector a = set(sin(tilt) * cos(az), cos(tilt), sin(tilt) * sin(az));
    float y = dot(q, a) / (2 * h.y) + 0.5 + 0.03 * fbm(q * 1.7 / hmax + seed + 5, 2, 2.0, 0.5);
    float total = 0;
    for (int i = 0; i < n; i++) total += fit01(rand(seed + i * 1.37 + 0.2), 0.3, 1.7);
    float acc = 0, t = n;
    for (int i = 0; i < n; i++) {
        float w = fit01(rand(seed + i * 1.37 + 0.2), 0.3, 1.7) / total;
        if (y < acc + w || i == n - 1) {
            t = i + clamp((y - acc) / w, 0, 0.999);
            break;
        }
        acc += w;
    }
    soft = rand(seed + floor(t) * 1.37 + 0.5);
    return t;
}

// The rock as a signed distance, in its own frame (base down). fresh: 1 on fresh breaks,
// 0 on weathered faces; layer: the bedding coordinate (layers are whole numbers apart).
float rock_sdf(vector q; int v; export float fresh; export float layer) {
    float seed = rock_seed(v);
    vector h = rock_half(v);
    float hmin = min(h.x, min(h.y, h.z)), hmax = max(h.x, max(h.y, h.z));
    float d = rock_joints(q, v);
    // Joint faces are never flat: a slow undulation.
    d += ch("../rock_undulation") * hmax * fbm(q * ch("../rock_undscale") / hmax + seed, 3, 2.0, 0.5);

    // Fresh breaks: later fractures with sharp edges, which have not weathered yet.
    float best = -1e9;
    float r = rock_round(q, v);
    for (int c = 0; c < chi("../rock_breaks"); c++) {
        float k = seed + c * 3.17;
        vector n = sample_direction_uniform(set(rand(k + 0.5), rand(k + 0.9)));
        n.y = max(n.y, -0.2);
        n = normalize(n);
        float support = abs(n.x) * max(h.x - r, 0) + abs(n.y) * max(h.y - r, 0) + abs(n.z) * max(h.z - r, 0) + r;
        float pl = dot(q, n) - support * (1 - ch("../rock_breakdepth") * fit01(rand(k + 0.3), 0.25, 1.0));
        pl += 0.004 * hmax * fbm(q * 9 / hmax + k, 2, 2.0, 0.5);   // conchoidal ripple
        best = max(best, pl);
    }
    fresh = smooth(-0.01 * hmax, 0.01 * hmax, best - d);
    d = smax(d, best, 0.015 * hmin);

    // Cleavage steps: the top splits along the layers, broken off along straight lines.
    for (int s = 0; s < chi("../rock_steps"); s++) {
        float k = seed + s * 5.1;
        float a = rand(k) * 2 * PI;
        float across = q.x * cos(a) + q.z * sin(a) - (rand(k + 0.4) - 0.5) * max(h.x, h.z);
        float level = h.y - ch("../rock_stepdepth") * h.y * (s + 1) * fit01(rand(k + 0.7), 0.6, 1.3);
        float cut = min(q.y - level, across + 0.003 * hmax * noise(q * 20 / hmax + k));
        if (cut > d) fresh = max(fresh, smooth(-0.005 * hmax, 0.005 * hmax, cut - d));
        d = max(d, cut);
    }

    // Strata: soft layers wear back further than hard ones (more in some places than others), and
    // some bedding planes open into grooves.
    layer = 0;
    if (chi("../rock_strata") > 0) {
        float soft;
        layer = rock_layer(q, v, soft);
        float fr = layer - floor(layer);
        float along = noise(set(q.x, 0, q.z) * 3 / hmax + floor(layer) * 7.1 + seed);
        float notch = (1 - smooth(0.0, 0.15, fr) * (1 - smooth(0.85, 1.0, fr))) * (rand(seed + floor(layer) * 2.9) < 0.35);
        d += ch("../rock_stratadepth") * hmin * (0.9 * soft * soft * lerp(0.3, 1.4, along) + 0.15 * notch) * (1 - fresh);
    }

    // Cavities (tafoni): pits weathered into the sides, side by side like a honeycomb.
    float cav = ch("../rock_cavities");
    if (cav > 0) {
        float fc = ch("../rock_cavityscale") / hmax;
        float f1, f2;
        vector p1, p2;
        int sd = 3;
        vnoise(q * fc + seed, {0.9, 0.9, 0.9}, sd, f1, f2, p1, p2);
        vector c = (p1 - seed) / fc;
        float soft = 1;
        if (chi("../rock_strata") > 0) rock_layer(c, v, soft);
        if (rand(p1 * 1.37) < cav * soft * 1.5) {
            // A hollow wider than tall, centred inside the face so its rim overhangs.
            float rc = fit01(rand(p1 * 2.11), 0.45, 0.7) / fc;
            float dc = rock_joints(c, v);
            vector out = normalize(c / h);
            vector dq = q - c;
            if (dc > -rc * 0.7 && dc < 0 && abs(out.y) < 0.75)
                d = smax(d, rc - length(set(dq.x, dq.y * 1.5, dq.z)), rc * 0.35);
        }
    }

    // Spalling: thin weathered sheets that have flaked off, leaving sharp steps.
    float sp = ch("../rock_spall");
    if (sp > 0) {
        float m = fbm(q * 2.5 / hmax + seed + 9, 3, 2.0, 0.5);
        d += 0.035 * hmin * smooth(0.55 - sp * 0.7, 0.58 - sp * 0.7, m) * (1 - fresh);
    }
    // Never past the box the field is worked out in (that would leave a hole).
    vector e = abs(q) - (rock_bound(v) - ch("../rock_detail") * 2);
    return max(d, length(max(e, 0)) + min(max(e.x, max(e.y, e.z)), 0));
}
'''

ROCK_PROXY_VEX = ROCK_SDF + r'''
// One point per variation: the box its distance field is worked out in.
float pitch = rock_pitch();
for (int v = 0; v < max(chi("../variations"), 1); v++) {
    int pt = addpoint(0, set(v * pitch, 0, 0));
    setpointattrib(0, "scale", pt, rock_bound(v) * 2);
}
'''

ROCK_VOLUME_VEX = ROCK_SDF + r'''
float pitch = rock_pitch();
int v = int(floor(@P.x / pitch + 0.5));
float fresh, layer;
if (v < 0 || v >= max(chi("../variations"), 1)) @surface = 1;
else @surface = rock_sdf(@P - set(v * pitch, 0, 0), v, fresh, layer);
'''

ROCK_FINISH_VEX = ROCK_SDF + r'''
// Grain, veins and colour, read off the rock's own shape; then its turn about Y.
float pitch = rock_pitch();
int v = clamp(int(floor(@P.x / pitch + 0.5)), 0, max(chi("../variations"), 1) - 1);
i@variant = v;
vector cell = set(v * pitch, 0, 0);
vector q = @P - cell;
float seed = rock_seed(v);
vector h = rock_half(v);
float hmax = max(h.x, max(h.y, h.z));
float fresh, layer, f2, l2;
rock_sdf(q, v, fresh, layer);

// Convexity: the mean distance on a small sphere around the point (> 0 on edges, < 0 in hollows).
float rr = 0.04 * hmax, conv = 0;
vector dirs[] = array({1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1});
foreach (vector dd; dirs) conv += rock_sdf(q + dd * rr, v, f2, l2);
conv /= 6 * rr;

// Quartz veins: thin sheets through the rock, harder, so they stand a little proud.
float vein = 0;
float vn = ch("../rock_veins");
for (int k = 0; k < 3; k++) {
    float kk = seed + k * 9.1;
    if (rand(kk) >= vn) continue;
    vector vd = normalize(vector(rand(set(kk, 1.3, 2.7))) - 0.5);
    float off = (rand(kk + 3.3) - 0.5) * hmax * 0.8;
    float w = hmax * fit01(rand(kk + 4.4), 0.008, 0.03);
    float dv = abs(dot(q, vd) - off + 0.03 * hmax * noise(q * 6 / hmax + kk));
    vein = max(vein, 1 - smooth(w * 0.6, w, dv));
}

// Grain: fine roughness, crisper on fresh breaks.
float gs = ch("../rock_roughscale") / hmax;
float g = fbm(q * gs + seed, 4, 2.1, 0.55) * 0.6 + (ridged(q * gs * 0.5 + seed + 3, 3) - 0.5) * 0.8;
@P += v@N * (ch("../rock_rough") * hmax * g * lerp(1.0, 0.6, fresh) + 0.004 * hmax * vein);

// Colour: minerals, bedding, iron stain on old faces, clean fresh breaks, dark hollows, damp base.
vector col = chv("../rock_color");
float cv = ch("../rock_colorvar");
col *= 1 + cv * (vector(rand(set(seed, 1.3, 2.9))) - 0.5) * 1.2;
col *= 1 + cv * 0.8 * fbm(q * 3 / hmax + seed, 3, 2.0, 0.5);
float sp = ch("../rock_speckle");
if (sp > 0) {
    float f1, ff2;
    vector p1, p2;
    int sd = 7;
    vnoise(q * 30 / hmax + seed, {0.9, 0.9, 0.9}, sd, f1, ff2, p1, p2);
    float r = rand(p1);
    vector m = r < 0.16 ? {0.07, 0.07, 0.07} : (r < 0.42 ? {0.85, 0.83, 0.79} : (r < 0.5 ? {0.7, 0.52, 0.45} : col));
    col = lerp(col, m, sp * smooth(0.0, 0.12, ff2 - f1));
}
if (chi("../rock_strata") > 0) {
    col *= lerp(0.8, 1.18, rand(seed + floor(layer) * 1.37 + 0.2));
    col *= 1 + 0.05 * sin(layer * 2 * PI * 7 + 4 * fbm(q * 2 / hmax + seed, 2, 2.0, 0.5));
}
float stain = ch("../rock_stain");
float streak = smooth(0.55, 0.8, noise(set(q.x * 14, q.y * 1.2, q.z * 14) / hmax + seed));
float patch = smooth(0.45, 0.7, noise(q * 2.5 / hmax + seed + 2));
col = lerp(col, col * {1.05, 0.78, 0.55}, stain * (1 - fresh) * max(streak * 0.7, patch * 0.6));
col *= lerp({0.88, 0.86, 0.82}, {1.12, 1.12, 1.1}, fresh);
col = lerp(col, {0.86, 0.85, 0.82}, vein);
col *= lerp(0.6, 1.1, smooth(-0.12, 0.12, conv));
col *= lerp(0.72, 1.0, smooth(0.0, 0.2, (q.y + h.y) / (2 * h.y)));
v@Cd = clamp(col, 0, 1);
f@fresh = fresh;
f@convexity = clamp(conv * 4 + 0.5, 0, 1);
f@layer = layer;

@P = cell + qrotate(quaternion(rand(seed + 4.4) * 2 * PI, {0, 1, 0}), @P - cell);
'''

SEAT_VEX = r'''
// Each variation stands on y = 0, centred on its footprint.
int V = max(chi("../variations"), 1);
vector mn[], mx[];
resize(mn, V);
resize(mx, V);
for (int i = 0; i < V; i++) {
    mn[i] = {1e9, 1e9, 1e9};
    mx[i] = {-1e9, -1e9, -1e9};
}
int n = npoints(0);
for (int pt = 0; pt < n; pt++) {
    int v = point(0, "variant", pt);
    vector p = point(0, "P", pt);
    mn[v] = min(mn[v], p);
    mx[v] = max(mx[v], p);
}
for (int pt = 0; pt < n; pt++) {
    int v = point(0, "variant", pt);
    vector a = mn[v], b = mx[v];
    vector p = point(0, "P", pt);
    setpointattrib(0, "P", pt, p - set((a.x + b.x) * 0.5, a.y, (a.z + b.z) * 0.5));
}
'''

CORAL_SKELETON_VEX = r'''
// Coral skeleton: particles (P, pscale, t, inner) along the branches, per variation.
void emit(vector p; float r; float t; int v; int inner) {
    int pt = addpoint(geoself(), p);
    setpointattrib(geoself(), "pscale", pt, r);
    setpointattrib(geoself(), "t", pt, t);
    setpointattrib(geoself(), "variant", pt, v);
    setpointgroup(geoself(), inner ? "inner" : "outer", pt, 1);
}

int style = chi("../coral_style");
int V = max(chi("../variations"), 1);
float H = ch("../coral_height");
float R0 = ch("../coral_thickness");
float taper = ch("../coral_taper");
int gens = chi("../coral_generations");
float split = ch("../coral_split");
float ang = radians(ch("../coral_angle"));
float wig = ch("../coral_wiggle");
float upw = ch("../coral_upward");
float voxel = max(ch("../coral_detail"), 1e-4);
float minr = voxel * 1.5;   // thinner than this breaks up when meshed
vector UP = {0, 1, 0};
int fan = style == 2;

for (int v = 0; v < V; v++) {
    float seed = ch("../seed") * 101.3 + v * 17.17 + 5;
    float vh = H * fit01(rand(seed + 0.5), 0.8, 1.15);
    if (style == 3) {
        // Tubes: an outer wall, hollowed by inner particles that run past the rim.
        int nt = max(1, int(chi("../coral_tubes") * fit01(rand(seed + 1.1), 0.75, 1.3)));
        float wall = clamp(ch("../coral_wall"), 0.1, 0.95);
        float turn = rand(seed + 1.9) * 2 * PI;
        for (int i = 0; i < nt; i++) {
            float k = seed + i * 7.31;
            // Side by side on a sunflower spiral, so no tube's hollow cuts into its neighbour.
            float az = i * radians(137.508) + turn;
            vector out = set(cos(az), 0, sin(az));
            vector p = out * R0 * 2.3 * sqrt(i + 0.3);
            vector d = normalize(UP + out * fit01(rand(k + 0.3), 0.05, 0.3));
            float L = vh * fit01(rand(k + 0.4), 0.4, 1.0);
            float r = max(R0 * fit01(rand(k + 0.5), 0.75, 1.1), minr);
            // A low mat joins the tube's foot to the middle of the cluster.
            for (float f = 0; f <= 1; f += 0.1) emit(set(p.x * f, r * 0.3, p.z * f), r * 0.8, 0, v, 0);
            float dist = 0;
            while (dist < L + r * 2) {
                float f = dist / L;
                float rr = r * (1 + 0.3 * smooth(0.75, 1.0, f));
                if (dist <= L) emit(p, rr, clamp(p.y / vh, 0, 1), v, 0);
                if (f > 0.12) emit(p, max(rr * wall, minr), 0, v, 1);
                float step = max(rr * wall * 0.35, voxel * 0.4);
                vector w = vector(noise(p * 4 + k)) - 0.5;
                d = normalize(d + w * wig * step * 4 + UP * upw * step);
                p += d * step;
                dist += step;
            }
        }
    } else if (style != 1) {
        // Branching (staghorn) or a sea fan (the same growth, flat in XY): every branch grows
        // until it reaches the outline (a dome, or a half disc for the fan), splitting on the way.
        vector sp[], sd[];
        float sr[];
        int sg[];
        int roots = fan ? 1 : 3 + int(rand(seed + 0.3) * 4);
        for (int i = 0; i < roots; i++) {
            float k = seed + i * 3.3;
            float az = (i + rand(k)) / roots * 2 * PI;
            vector out = fan ? set(rand(k + 1.1) < 0.5 ? -1 : 1, 0, 0) : set(cos(az), 0, sin(az));
            float lean = radians(fan ? fit01(rand(k + 1.3), 0, 10) : fit01(rand(k + 1.3), 10, 50));
            append(sp, fan ? {0, 0, 0} : out * R0 * fit01(rand(k + 0.7), 0.5, 2.0));
            append(sd, normalize(UP * cos(lean) + out * sin(lean)));
            append(sr, R0 * fit01(rand(k + 1.7), 0.85, 1.1));
            append(sg, 0);
        }
        vector shell = fan ? set(vh * 0.75, vh, 1e6) : set(vh * 0.8, vh, vh * 0.8);
        int count = 0, nb = 0;
        while (len(sp) > 0 && count < 200000 && nb < 3000) {
            vector p = pop(sp);
            vector d = pop(sd);
            float r = pop(sr);
            int g = pop(sg);
            nb++;
            float reach = fit01(rand(seed + nb * 3.7), 0.8, 1.0);
            float L = max(vh * (reach - length(p / shell)) * 1.2, voxel * 4);
            float r1 = max(r * taper, minr);
            float dist = 0;
            while (length(p / shell) < reach && dist < vh * 2) {
                float rr = max(lerp(r, r1, clamp(dist / L, 0, 1)), minr);
                float step = max(rr * 0.35, voxel * 0.4);
                float k = seed + count * 0.6180339 + nb * 1.37;
                vector w = vector(noise(p * 5 + seed)) - 0.5;
                if (fan) w.z *= 0.1;
                d = normalize(d + w * wig * step * 6 + UP * upw * step * 2);
                if (fan) {
                    // Spread sideways into a fan, flat in XY.
                    d += set(p.x / max(vh, 1e-3), 0, 0) * step * 3;
                    d.z *= 0.5;
                    d = normalize(d);
                }
                if (d.y < 0.15) d = normalize(set(d.x, 0.15, d.z));   // never back into the ground
                p += d * step;
                dist += step;
                vector at = fan ? p + set(0, 0, 0.25 * p.x * p.x / max(vh, 1e-3)) : p;
                emit(at, rr, clamp(p.y / vh, 0, 1), v, 0);
                if (g < gens && rand(k) < split * step) {
                    vector ax = fan ? set(0, 0, rand(k + 0.2) < 0.5 ? 1 : -1)
                                    : normalize(cross(d, vector(rand(set(k, 0.3, 0.9))) - 0.5));
                    float a = ang * fit01(rand(k + 0.4), 0.7, 1.25);
                    append(sp, p);
                    append(sd, qrotate(quaternion(a, ax), d));
                    append(sr, max(rr * 0.85, minr));
                    append(sg, g + 1);
                    d = qrotate(quaternion(-a * 0.35, ax), d);
                }
                count++;
            }
        }
    }
}
'''

CORAL_PIECE_VEX = r'''
// The mesh of one variation: its variation and the nearest particle's height.
int near = nearpoint(1, @P);
f@t = point(1, "t", near);
i@variant = point(1, "variant", near);
'''

BRAIN_VEX = FUNCS + r'''
// Brain coral: a lumpy dome with meandering grooves (contour lines of a warped noise).
int v = @ptnum / max(npoints(1), 1);
i@variant = v;
float seed = ch("../seed") * 101.3 + v * 17.17 + 5;
vector dir = normalize(@P);
float dome = ch("../coral_dome") * fit01(rand(seed + 0.5), 0.8, 1.15);
vector p = dir * (1 + 0.22 * fbm(dir * 1.4 + seed, 3, 2.0, 0.5));
p.x *= fit01(rand(seed + 0.6), 0.85, 1.15);
p.y = p.y > 0 ? p.y * dome : p.y * 0.1;
vector q = p * ch("../coral_grooves") + seed;
q += (vector(noise(q * 0.5 + 3.1)) - 0.5) * 1.5;
float ridge = smooth(0.15, 0.85, 0.5 + 0.5 * cos(2 * PI * 4 * noise(q)));
float top = smooth(-0.05, 0.15, p.y);
p += dir * ch("../coral_groovedepth") * (ridge - 0.5) * 2 * top;
f@t = ridge * top;
@P = p * 0.5;
'''

CORAL_FINISH_VEX = r'''
// Polyps (small raised dots with a pit) and colour from base to tip.
float seed = ch("../seed") * 101.3 + i@variant * 17.17;
float amount = ch("../coral_polyps") * 0.01;
if (amount > 0 && chi("../coral_style") != 1) {
    float f1, f2;
    vector p1, p2;
    int s = 1;
    vnoise(@P * ch("../coral_polypscale") + seed, {0.8, 0.8, 0.8}, s, f1, f2, p1, p2);
    float bump = 1 - smooth(0.0, 0.4, f1);
    float pit = 1 - smooth(0.0, 0.12, f1);
    @P += v@N * amount * (bump - 0.6 * pit);
}
vector col = lerp(chv("../coral_color_base"), chv("../coral_color_tip"), smooth(0.15, 1.0, f@t));
v@Cd = clamp(col * (0.9 + 0.2 * noise(@P * 8 + seed)), 0, 1);
'''

PLANT_VEX = r'''
// Plants: grass tufts, leafy plants, shrubs or seaweed, per variation, as polygons with UVs.
int newpt(vector p; float t; int v; vector cd) {
    int pt = addpoint(geoself(), p);
    setpointattrib(geoself(), "t", pt, t);
    setpointattrib(geoself(), "variant", pt, v);
    setpointattrib(geoself(), "Cd", pt, cd);
    return pt;
}

// A quad a-b-c-d (counter-clockwise seen from its front); Houdini winds the other way.
void face(int a; int b; int c; int d; int v; string part; vector ua; vector ub; vector uc; vector ud) {
    int pr = addprim(geoself(), "poly", a, d, c, b);
    setprimattrib(geoself(), "part", pr, part);
    setprimattrib(geoself(), "variant", pr, v);
    setvertexattrib(geoself(), "uv", pr, 0, ua);
    setvertexattrib(geoself(), "uv", pr, 1, ud);
    setvertexattrib(geoself(), "uv", pr, 2, uc);
    setvertexattrib(geoself(), "uv", pr, 3, ub);
}

// A grid of rows x cols positions (row by row) as quads.
void sheet(vector P[]; int rows; int cols; int v; string part; float t0; float t1; vector c0; vector c1) {
    int ids[];
    for (int r = 0; r < rows; r++) {
        float f = float(r) / (rows - 1);
        for (int c = 0; c < cols; c++) append(ids, newpt(P[r * cols + c], lerp(t0, t1, f), v, lerp(c0, c1, f)));
    }
    for (int r = 0; r < rows - 1; r++) {
        for (int c = 0; c < cols - 1; c++) {
            float u0 = float(c) / (cols - 1), u1 = float(c + 1) / (cols - 1);
            float v0 = float(r) / (rows - 1), v1 = float(r + 1) / (rows - 1);
            face(ids[r * cols + c], ids[r * cols + c + 1], ids[(r + 1) * cols + c + 1], ids[(r + 1) * cols + c],
                 v, part, set(u0, v0, 0), set(u1, v0, 0), set(u1, v1, 0), set(u0, v1, 0));
        }
    }
}

// A tube along pts (parallel-transported rings), closed at the tip.
void tube(vector pts[]; float rad[]; int sides; int v; string part; vector cd) {
    int n = len(pts);
    if (n < 2) return;
    vector t0 = normalize(pts[1] - pts[0]);
    vector x = abs(t0.y) < 0.95 ? normalize(cross(t0, {0, 1, 0})) : normalize(cross(t0, {1, 0, 0}));
    int ring[];
    for (int i = 0; i < n; i++) {
        vector tn = normalize(i == 0 ? pts[1] - pts[0] : (i == n - 1 ? pts[i] - pts[i - 1] : pts[i + 1] - pts[i - 1]));
        x = normalize(x - tn * dot(x, tn));
        vector y = cross(tn, x);
        float f = float(i) / (n - 1);
        for (int s = 0; s < sides; s++) {
            float a = 2 * PI * s / sides;
            append(ring, newpt(pts[i] + (x * cos(a) + y * sin(a)) * rad[i], f, v, cd));
        }
    }
    for (int i = 0; i < n - 1; i++) {
        for (int s = 0; s < sides; s++) {
            int s1 = (s + 1) % sides;
            float u0 = float(s) / sides, u1 = float(s + 1) / sides;
            float v0 = float(i) / (n - 1), v1 = float(i + 1) / (n - 1);
            face(ring[i * sides + s], ring[i * sides + s1], ring[(i + 1) * sides + s1], ring[(i + 1) * sides + s],
                 v, part, set(u0, v0, 0), set(u1, v0, 0), set(u1, v1, 0), set(u0, v1, 0));
        }
    }
    int cap[];
    for (int s = 0; s < sides; s++) append(cap, ring[(n - 1) * sides + s]);
    int pr = addprim(geoself(), "poly", cap);
    setprimattrib(geoself(), "part", pr, part);
    setprimattrib(geoself(), "variant", pr, v);
}

// Across a direction, so that the sheet's front faces up.
vector side_of(vector dir) {
    vector h = set(dir.x, 0, dir.z);
    if (length(h) < 1e-4) h = {1, 0, 0};
    return normalize(cross(normalize(h), {0, 1, 0}));
}

// A leaf: narrow stalk, widest near 40%, pointed tip, folded along the midrib, drooping.
void leaf(vector base; vector dir; vector side; float L; float W; float droop; float fold; int segs; int v; vector c0; vector c1) {
    int cols = 5;
    vector P[];
    vector c = base, d = normalize(dir);
    for (int i = 0; i <= segs; i++) {
        float f = float(i) / segs;
        float w = W * pow(max(sin(PI * pow(f, 0.75)), 0), 0.8) * smooth(0.0, 0.15, f);
        vector nrm = normalize(cross(side, d));
        for (int j = 0; j < cols; j++) {
            float u = float(j) / (cols - 1) * 2 - 1;
            append(P, c + side * u * w * 0.5 + nrm * fold * abs(u) * w * 0.5);
        }
        c += d * (L / segs);
        d = qrotate(quaternion(-droop / segs, side), d);
    }
    sheet(P, segs + 1, cols, v, "leaf", 0, 1, c0, c1);
}

// A blade (shape 0: tapering grass) or frond (shape 1: wide, ruffled seaweed).
void ribbon(vector base; vector dir; vector side; float L; float W; float bend; float twist; float ruffle;
            int shape; int segs; int cols; int v; string part; float seed; vector c0; vector c1) {
    vector P[];
    vector c = base, d = normalize(dir), s = normalize(side);
    for (int i = 0; i <= segs; i++) {
        float f = float(i) / segs;
        float w = shape == 0 ? W * pow(1 - f, 0.6) : W * smooth(0.0, 0.1, f) * pow(max(1 - pow(f, 4), 0), 0.5);
        vector nrm = normalize(cross(s, d));
        for (int j = 0; j < cols; j++) {
            float u = float(j) / (cols - 1) * 2 - 1;
            vector off = s * u * w * 0.5;
            if (ruffle > 0) off += nrm * ruffle * w * 0.5 * u * u * sin(f * 40 + u * 3 + seed);
            append(P, c + off);
        }
        c += d * (L / segs);
        float b = shape == 0 ? bend * 2.2 * f : bend * sin(f * PI * 2 + seed);
        d = normalize(qrotate(quaternion(-b / segs, s), d));
        s = qrotate(quaternion(twist / segs, d), s);
        s = normalize(s - d * dot(s, d));
    }
    sheet(P, segs + 1, cols, v, part, 0, 1, c0, c1);
}

int style = chi("../plant_style");
int V = max(chi("../variations"), 1);
int N0 = chi("../plant_count");
float H = ch("../plant_height");
float W = ch("../plant_width");
float LS = ch("../plant_leafsize");
float bend = ch("../plant_bend");
float spread = ch("../plant_spread");
float la = radians(ch("../plant_leafangle"));
int gens = chi("../plant_generations");
float ruffle = ch("../plant_ruffle");
float stem = ch("../plant_stem");
int segs = max(chi("../plant_segments"), 2);
vector cb = chv("../plant_color_base"), ct = chv("../plant_color_tip"), cs = chv("../plant_color_stem");
vector UP = {0, 1, 0};

for (int v = 0; v < V; v++) {
    float seed = ch("../seed") * 101.3 + v * 17.17 + 11;
    float vh = H * fit01(rand(seed + 0.5), 0.8, 1.15);
    int N = max(1, int(N0 * fit01(rand(seed + 1.1), 0.75, 1.25)));
    if (style == 0) {
        for (int b = 0; b < N; b++) {
            float k = seed + b * 3.7;
            float az = rand(k + 0.1) * 2 * PI;
            vector out = set(cos(az), 0, sin(az));
            vector dir = normalize(UP + out * spread * fit01(rand(k + 0.3), 0.1, 1.0));
            ribbon(out * spread * 0.08 * sqrt(rand(k + 0.2)), dir, normalize(cross(out, UP)),
                   vh * fit01(rand(k + 0.4), 0.55, 1.1), W * fit01(rand(k + 0.5), 0.7, 1.25),
                   bend * fit01(rand(k + 0.7), 0.4, 1.3), fit01(rand(k + 0.6), -0.6, 0.6), 0, 0, segs, 3, v, "blade",
                   k, cb, ct);
        }
    } else if (style == 1) {
        vector lean = set(rand(seed + 2.1) - 0.5, 0, rand(seed + 2.2) - 0.5) * 0.3;
        vector sp[];
        float sr[];
        int ns = max(segs, 4);
        for (int i = 0; i <= ns; i++) {
            float f = float(i) / ns;
            append(sp, (UP + lean * f) * vh * f);
            append(sr, stem * lerp(1.0, 0.15, f));
        }
        if (vh > stem * 4) tube(sp, sr, 6, v, "stem", cs);
        float golden = radians(137.508);
        for (int i = 0; i < N; i++) {
            float k = seed + i * 5.3;
            float f = (i + 0.5) / N;
            float h = 0.12 + 0.88 * f;
            vector base = (UP + lean * h) * vh * h;
            float az = i * golden + rand(seed) * 2 * PI;
            vector out = set(cos(az), 0, sin(az));
            float el = la * fit01(rand(k + 0.2), 0.85, 1.15) * lerp(1.0, 0.7, f);
            vector dir = normalize(out * sin(el) + UP * cos(el));
            float L = LS * lerp(1.0, 0.55, f) * fit01(rand(k + 0.3), 0.8, 1.15);
            leaf(base, dir, normalize(cross(out, UP)), L, W * L / max(LS, 1e-4), bend, 0.25, segs, v, cb, ct);
        }
    } else if (style == 2) {
        vector sp[], sd[];
        float sr[], sl[];
        int sg[];
        int roots = 1 + int(rand(seed + 0.9) * 2);
        for (int i = 0; i < roots; i++) {
            float k = seed + i * 2.9;
            append(sp, set(rand(k) - 0.5, 0, rand(k + 0.3) - 0.5) * stem * 4);
            append(sd, normalize(UP + set(rand(k + 0.5) - 0.5, 0, rand(k + 0.7) - 0.5) * 0.5));
            append(sr, stem);
            append(sg, 0);
            append(sl, vh * 0.55);
        }
        int guard = 0;
        while (len(sp) > 0 && guard < 400) {
            guard++;
            vector p = pop(sp);
            vector d = pop(sd);
            float r = pop(sr);
            int g = pop(sg);
            float L = pop(sl);
            vector pts[];
            float rads[];
            append(pts, p);
            append(rads, r);
            int nseg = max(3, int(segs * L / max(vh, 1e-3) * 2));
            float step = L / nseg;
            for (int i = 1; i <= nseg; i++) {
                float k = seed + guard * 13.1 + i * 0.77;
                vector w = vector(rand(set(k, 1, 2))) - 0.5;
                vector outward = set(p.x, 0, p.z);
                if (length(outward) > 1e-5) outward = normalize(outward);
                d = normalize(d + w * 0.6 * step / max(vh * 0.1, 1e-3) + outward * spread * 0.1 + UP * 0.08);
                p += d * step;
                float rr = r * lerp(1.0, 0.35, float(i) / nseg);
                append(pts, p);
                append(rads, rr);
                if (g < gens && i < nseg && rand(k + 0.3) < 0.45) {
                    vector ax = normalize(cross(d, vector(rand(set(k, 4, 5))) - 0.5));
                    vector cd = normalize(qrotate(quaternion(radians(30 + 25 * rand(k + 0.6)), ax), d) + outward * spread * 0.5);
                    append(sp, p);
                    append(sd, cd);
                    append(sr, rr * 0.75);
                    append(sg, g + 1);
                    append(sl, L * fit01(rand(k + 0.7), 0.45, 0.75));
                }
            }
            tube(pts, rads, 5, v, "stem", cs);
            if (g >= gens - 1) {
                for (int q = 0; q < N0; q++) {
                    float k = seed + guard * 7.7 + q * 1.3;
                    int at = 1 + int(rand(k) * (len(pts) - 1));
                    vector dir = normalize(vector(rand(set(k, 0.2, 0.4))) - 0.5 + d * 0.3 + UP * 0.4);
                    float L2 = LS * fit01(rand(k + 0.5), 0.7, 1.2);
                    leaf(pts[at], dir, side_of(dir), L2, W * L2 / max(LS, 1e-4), bend, 0.2, 4, v, cb, ct);
                }
            }
        }
    } else {
        for (int b = 0; b < N; b++) {
            float k = seed + b * 4.1;
            float az = rand(k + 0.1) * 2 * PI;
            vector out = set(cos(az), 0, sin(az));
            vector dir = normalize(UP + out * spread * 0.4 * rand(k + 0.3));
            vector side = qrotate(quaternion(rand(k + 0.8) * 2 * PI, dir), normalize(cross(out, UP)));
            ribbon(out * spread * 0.05 * sqrt(rand(k + 0.2)), dir, side, vh * fit01(rand(k + 0.4), 0.6, 1.1),
                   W * fit01(rand(k + 0.5), 0.7, 1.3), bend, fit01(rand(k + 0.6), -1, 1), ruffle, 1, segs, 4, v,
                   "frond", k, cb, ct);
        }
    }
}
'''

SPECIMEN_PRIMS_VEX = r'''
// Every primitive knows its variation (Copy to Points picks pieces by it).
if (!hasprimattrib(0, "variant") || i@variant < 0) i@variant = point(0, "variant", primpoint(0, @primnum, 0));
'''

TAG_VEX = r'''
// What made each piece, for the next Biome Tool (Grow On, Avoid) and for Solaris.
string kind = chs("../type");
string style = chs("../" + kind + "_style");
string tool = split(opfullpath(".."), "/")[-1];
s@biome_kind = kind;
s@biome_style = style;
s@biome_tool = tool;
i@biome_id = @primnum;
s@name = kind == "cover" ? sprintf("%s_%s", tool, style) : sprintf("%s_%s_%d", tool, style, @primnum);
'''

COVER_PRE_VEX = FUNCS + r'''
f@__cov = where(v@N, mask_value(0, @ptnum));
'''

COVER_KEEP_VEX = r'''
// Only the primitives that may be covered are remeshed.
float mx = 0;
foreach (int pt; primpoints(0, @primnum)) mx = max(mx, point(0, "__cov", pt));
if (mx <= 0.001) removeprim(0, @primnum, 1);
'''

COVER_SHAPE_VEX = FUNCS + r'''
// The cover: how much (slope, mask, patches), then raised along N by style.
float m = 1;
string mask = chs("../mask");
if (mask != "" && haspointattrib(1, mask)) {
    int pr;
    vector uv;
    xyzdist(1, @P, pr, uv);
    m = primuv(1, mask, pr, uv);
    if (chi("../maskinvert")) m = 1 - m;
}
float seed = ch("../seed") * 101.3;
float cov = ch("../cover_amount");
float n = fbm(@P * ch("../cover_patchscale") + seed, 4, 2.0, 0.5) * 0.5 + 0.5;
float patch = cov >= 0.999 ? 1 : smooth(1 - cov - 0.08, 1 - cov + 0.08, n);
float a = where(v@N, m) * patch;

int style = chi("../cover_style");
float thick = ch("../cover_thickness");
float lumps = ch("../cover_lumps");
float lsc = ch("../cover_lumpscale");
float h;
if (style == 0) {
    float f1, f2;
    vector p1, p2;
    int s = 3;
    vnoise(@P * lsc + seed, {0.8, 0.8, 0.8}, s, f1, f2, p1, p2);
    float cushion = 1 - smooth(0.0, 0.6, f1);
    h = thick * pow(a, 0.6) * lerp(1.0, 0.4 + 0.9 * cushion, lumps) * (0.85 + 0.3 * noise(@P * lsc * 4));
} else if (style == 1) {
    h = thick * smooth(0.05, 0.3, a) * (1 + lumps * (noise(@P * lsc * 3 + seed) - 0.5));
} else if (style == 2) {
    h = thick * smooth(0.0, 0.6, a) * (1 + lumps * 0.6 * (noise(@P * lsc + seed) - 0.5));
} else {
    h = thick * smooth(0.0, 0.5, a) * (1 + lumps * 0.25 * sin(dot(@P, {1, 0, 0.3}) * lsc * 6 + noise(@P * lsc) * 4));
}
@P += v@N * (h + thick * 0.02 * (a > 0));
f@cover = a;

vector col = lerp(chv("../cover_color1"), chv("../cover_color2"), smooth(0.3, 0.7, noise(@P * lsc * 0.3 + seed + 7)));
if (style == 0) col *= lerp(0.6, 1.0, smooth(0.0, max(thick, 1e-5), h));
v@Cd = col;
'''

COVER_TRIM_VEX = r'''
float mx = 0;
foreach (int pt; primpoints(0, @primnum)) mx = max(mx, point(0, "cover", pt));
if (mx < 0.03) removeprim(0, @primnum, 1);
else s@part = "cover";
'''

FUZZ_VEX = r'''
// Moss fuzz: a short, leaning strand (polyline with a width) per point.
float k = @ptnum * 1.37 + ch("../seed") * 3.1;
float len = ch("../cover_fuzzlength") * fit01(rand(k), 0.5, 1.3);
vector d = normalize(normalize(v@N) + (vector(rand(set(k, 0.7, 0.2))) - 0.5) * 0.8);
vector bow = (vector(rand(set(k, 1.1, 0.5))) - 0.5) * len * 0.2;
vector col = v@Cd;
int a = addpoint(0, @P);
int b = addpoint(0, @P + d * len * 0.5 + bow);
int c = addpoint(0, @P + d * len);
float w = len * 0.12;
setpointattrib(0, "width", a, w);
setpointattrib(0, "width", b, w * 0.7);
setpointattrib(0, "width", c, w * 0.25);
setpointattrib(0, "Cd", a, col * 0.8);
setpointattrib(0, "Cd", b, col * 1.1);
setpointattrib(0, "Cd", c, col * 1.35);
int pr = addprim(0, "polyline", a, b, c);
setprimattrib(0, "part", pr, "fuzz");
removepoint(0, @ptnum);
'''

# Which input the placement points come from: points (input 2), else scattered
# on the surface (input 1), else every variation in a row.
POINTS_SWITCH = ("1 if hou.pwd().parent().input(1) else (0 if hou.pwd().parent().input(0) else 2)")
SURFACE_SWITCH = "0 if hou.pwd().parent().input(0) else 1"
NO_COVER_INPUT = ("1 if hou.pwd().parent().evalParm('type') == 3 and hou.pwd().parent().input(0) is None else 0")

MODULE = '''import hou

PRESETS = %r


def style_changed(node):
    """Picking a style sets the parameters to that style's values."""
    kind = node.parm("type").evalAsString()
    style = node.parm(kind + "_style").evalAsString()
    for name, value in PRESETS.get(style, {}).items():
        parm = node.parmTuple(name)
        if parm is not None:
            parm.set(value if isinstance(value, tuple) else (value,))
''' % (PRESETS,)

HELP = """= Hassan Biome Tool =

#type: node
#context: sop
#internal: hassan::biome_tool

\"\"\"Rocks, corals, plants, or moss / lichen / snow / sand over the input; chain them to build a biome.\"\"\"

Pick a __Type__ and a __Style__; the style fills in its parameters, which you
can then change. Each node makes __Variations__ different pieces and places
copies of them:

* Nothing connected: every variation in a row, to look at (set Variations to 1 for one asset).
* __Surface__ (first input): __Count__ pieces scattered over it, where __Grow On__, the slope band
  and the __Mask Attribute__ allow.
* __Points__ (second input): one piece per point (their `N`, `orient`, `pscale` and `variant` are used).

== Types ==

Rock:
    Boulder (granite), Pebble, Slab (slate), Layered (sandstone). Each is a block cut by joint planes
    a little off square, then weathered: edges and corners wear round (corners faster), later
    fresh breaks stay sharp and clean, soft strata wear back between hard ones, the sides pit into
    honeycomb cavities, thin sheets flake off. Colour comes from the same shape: mineral grains,
    iron stain on old faces, light fresh breaks, dark hollows, a damp base. `f@fresh`,
    `f@convexity` and `f@layer` are kept for shading.

Coral:
    Branching (staghorn), Brain (meandering grooves), Sea Fan, Tube. Branches are joined as one
    mesh (VDB); __Mesh Detail__ is the voxel size for a piece of size 1.

Plant:
    Grass Tuft, Leafy Plant, Shrub, Seaweed. Polygons with UVs and `s@part` (`blade`, `leaf`,
    `stem`, `frond`).

Cover:
    Moss, Lichen, Snow, Sand: a layer raised over the input where it faces up (slope band),
    in patches (__Coverage__). Needs the first input. Its sizes are in scene units; __Mesh Detail__
    is the edge length the covered part is remeshed to. Moss can add fuzz (curves with `width`).

== Building a biome ==

Chain the nodes: each one outputs its input plus what it made (__Keep Input__). Every piece has
`s@biome_kind` (`rock`, `coral`, `plant`, `cover`), `s@biome_style`, `s@biome_tool` (the node's
name) and `s@name`, so the next node can choose:

* __Grow On__: what to grow on. `ground` is everything not made by a Biome Tool, e.g. `rock` puts
  corals on the rocks only.
* __Avoid__: no piece inside these (rocks and corals by default), so grass does not grow
  under the boulders.

Hassan Biome's layer masks (`f@grass`, `f@rocks`, ...) work as the __Mask Attribute__.

== Output ==

Pieces are packed copies of the variations (__Pack Output__) - light to draw and to send to
Solaris. Turn it off for polygons. `f@t` runs from a piece's base (0) to its tips (1) for shading.
"""

# --------------------------------------------------------------------------- parameters


def _hide_type(index):
    return "{ type != %d }" % index


def _style_menu(kind):
    tokens = tuple(t for t, _ in STYLES[kind])
    labels = tuple(label for _, label in STYLES[kind])
    t = hou.MenuParmTemplate(kind + "_style", "Style", tokens, labels, default_value=0,
                             help="Sets this style's parameter values.")
    return _callback(t, "style_changed")


def _float(name, label, default, lo, hi, hide=None, help_text=""):
    return _p(hou.FloatParmTemplate, name, label, 1, default_value=(default,), min=lo, max=hi, hide_when=hide,
              help=help_text)


def _int(name, label, default, lo, hi, hide=None, help_text=""):
    return _p(hou.IntParmTemplate, name, label, 1, default_value=(default,), min=lo, max=hi, min_is_strict=True,
              hide_when=hide, help=help_text)


def _color(name, label, default, hide=None):
    return _p(hou.FloatParmTemplate, name, label, 3, default_value=default, look=hou.parmLook.ColorSquare,
              naming_scheme=hou.parmNamingScheme.RGBA, hide_when=hide)


def _defaults(templates, preset):
    """The first style's values as the parameters' defaults."""
    for t in templates:
        value = PRESETS[preset].get(t.name())
        if value is not None:
            t.setDefaultValue(value if isinstance(value, tuple) else (value,))
    return templates


def _rock():
    f = hou.FolderParmTemplate("rock_folder", "Rock", folder_type=hou.folderType.Tabs)
    f.setConditional(hou.parmCondType.HideWhen, _hide_type(0))
    for t in _defaults([
        _style_menu("rock"),
        _p(hou.FloatParmTemplate, "rock_prop", "Proportions", 3, default_value=(1, 0.72, 0.88),
           help="Width, height, depth of the jointed block it breaks from."),
        _float("rock_propvar", "Proportion Variation", 0.2, 0, 1),
        _float("rock_jitter", "Joint Angle Jitter", 18, 0, 45, help_text="How far its faces are off square."),
        _int("rock_facets", "Corner Joints", 4, 0, 12, help_text="More joint planes, across the block's corners."),
        _float("rock_weather", "Weathering", 0.5, 0, 1,
               help_text="How far the block's edges and corners have worn round (1 = a pebble)."),
        _float("rock_cornerwear", "Corner Wear", 0.5, 0, 1, help_text="Corners wear faster than edges."),
        _int("rock_breaks", "Fresh Breaks", 3, 0, 12, help_text="Later fractures with sharp edges."),
        _float("rock_breakdepth", "Break Depth", 0.3, 0, 0.6),
        _float("rock_undulation", "Face Undulation", 0.04, 0, 0.15),
        _float("rock_undscale", "Undulation Scale", 1.8, 0.5, 10),
        _float("rock_spall", "Spalling", 0.35, 0, 1, help_text="Thin sheets flaked off the surface."),
        _int("rock_steps", "Cleavage Steps", 0, 0, 8, help_text="Layers broken off the top along straight lines."),
        _float("rock_stepdepth", "Step Depth", 0.2, 0, 0.5, hide="{ rock_steps == 0 }"),
        _int("rock_strata", "Strata", 0, 0, 30, help_text="Bedding layers (0 = none)."),
        _float("rock_stratadepth", "Differential Erosion", 0.1, 0, 0.4, hide="{ rock_strata == 0 }",
               help_text="How far the soft layers wear back."),
        _float("rock_stratatilt", "Strata Tilt", 8, 0, 60, hide="{ rock_strata == 0 }"),
        _float("rock_cavities", "Cavities", 0, 0, 1, help_text="Honeycomb pits (tafoni) in the sides."),
        _float("rock_cavityscale", "Cavity Scale", 4, 1, 12, hide="{ rock_cavities == 0 }"),
        _float("rock_rough", "Grain Roughness", 0.004, 0, 0.03),
        _float("rock_roughscale", "Grain Scale", 40, 5, 150),
        _float("rock_detail", "Mesh Detail", 0.009, 0.003, 0.05,
               help_text="Voxel size for a rock of size 1 (smaller = finer, slower)."),
        _color("rock_color", "Color", (0.46, 0.44, 0.41)),
        _float("rock_colorvar", "Color Variation", 0.12, 0, 1),
        _float("rock_speckle", "Mineral Speckle", 0.6, 0, 1, help_text="Grains of dark and light minerals (granite)."),
        _float("rock_stain", "Weathering Stain", 0.4, 0, 1, help_text="Iron streaks on the old faces."),
        _float("rock_veins", "Quartz Veins", 0, 0, 1),
    ], "boulder"):
        f.addParmTemplate(t)
    return f


def _coral():
    f = hou.FolderParmTemplate("coral_folder", "Coral", folder_type=hou.folderType.Tabs)
    f.setConditional(hou.parmCondType.HideWhen, _hide_type(1))
    branchy = "{ coral_style == 1 } { coral_style == 3 }"
    for t in _defaults([
        _style_menu("coral"),
        _float("coral_height", "Height", 1, 0.1, 2, hide="{ coral_style == 1 }"),
        _float("coral_thickness", "Thickness", 0.05, 0.002, 0.2, hide="{ coral_style == 1 }",
               help_text="Radius at the base (tube: the tube's radius)."),
        _float("coral_taper", "Tip Taper", 0.55, 0.05, 1, hide=branchy),
        _int("coral_generations", "Branch Generations", 3, 0, 8, hide=branchy),
        _float("coral_split", "Branching", 3.5, 0, 20, hide=branchy, help_text="Splits per unit of length."),
        _float("coral_angle", "Branch Angle", 35, 0, 90, hide=branchy),
        _float("coral_wiggle", "Wiggle", 0.3, 0, 2, hide="{ coral_style == 1 }"),
        _float("coral_upward", "Upward", 0.5, 0, 2, hide="{ coral_style == 1 }"),
        _int("coral_tubes", "Tubes", 7, 1, 40, hide="{ coral_style != 3 }"),
        _float("coral_wall", "Hollow", 0.75, 0.1, 0.95, hide="{ coral_style != 3 }",
               help_text="Inner radius over outer radius."),
        _float("coral_dome", "Dome Height", 0.6, 0.1, 1.5, hide="{ coral_style != 1 }"),
        _float("coral_grooves", "Groove Scale", 3.5, 0.5, 12, hide="{ coral_style != 1 }"),
        _float("coral_groovedepth", "Groove Depth", 0.03, 0, 0.15, hide="{ coral_style != 1 }"),
        _float("coral_polyps", "Polyps", 0.4, 0, 2, hide="{ coral_style == 1 }"),
        _float("coral_polypscale", "Polyp Scale", 60, 5, 300, hide="{ coral_style == 1 }"),
        _float("coral_detail", "Mesh Detail", 0.008, 0.002, 0.05,
               help_text="Voxel size for a piece of size 1 (smaller = finer, slower)."),
        _color("coral_color_base", "Base Color", (0.55, 0.42, 0.33)),
        _color("coral_color_tip", "Tip Color", (0.88, 0.78, 0.62)),
    ], "branching"):
        f.addParmTemplate(t)
    return f


def _plant():
    f = hou.FolderParmTemplate("plant_folder", "Plant", folder_type=hou.folderType.Tabs)
    f.setConditional(hou.parmCondType.HideWhen, _hide_type(2))
    for t in _defaults([
        _style_menu("plant"),
        _int("plant_count", "Count", 40, 1, 200,
             help_text="Blades (grass), leaves (leafy plant), leaves per branch (shrub), fronds (seaweed)."),
        _float("plant_height", "Height", 0.5, 0.05, 3),
        _float("plant_width", "Width", 0.015, 0.001, 0.3, help_text="Blade, leaf or frond width."),
        _float("plant_leafsize", "Leaf Length", 0.22, 0.01, 1, hide="{ plant_style == 0 } { plant_style == 3 }"),
        _float("plant_bend", "Bend", 0.9, 0, 3, help_text="Blades curve out, leaves droop, fronds sway."),
        _float("plant_spread", "Spread", 0.5, 0, 2, hide="{ plant_style == 1 }"),
        _float("plant_leafangle", "Leaf Angle", 55, 0, 120, hide="{ plant_style == 0 } { plant_style == 3 }",
               help_text="Degrees from straight up."),
        _int("plant_generations", "Branch Generations", 3, 0, 5, hide="{ plant_style != 2 }"),
        _float("plant_stem", "Stem Thickness", 0.008, 0.001, 0.1, hide="{ plant_style == 0 } { plant_style == 3 }"),
        _float("plant_ruffle", "Ruffle", 0.5, 0, 2, hide="{ plant_style != 3 }"),
        _int("plant_segments", "Segments", 6, 2, 60),
        _color("plant_color_base", "Base Color", (0.12, 0.25, 0.07)),
        _color("plant_color_tip", "Tip Color", (0.45, 0.6, 0.2)),
        _color("plant_color_stem", "Stem Color", (0.2, 0.3, 0.1), hide="{ plant_style == 0 } { plant_style == 3 }"),
    ], "grass"):
        f.addParmTemplate(t)
    return f


def _cover():
    f = hou.FolderParmTemplate("cover_folder", "Cover", folder_type=hou.folderType.Tabs)
    f.setConditional(hou.parmCondType.HideWhen, _hide_type(3))
    for t in _defaults([
        _style_menu("cover"),
        _float("cover_amount", "Coverage", 0.7, 0, 1),
        _float("cover_patchscale", "Patch Scale", 1.5, 0.05, 10, help_text="Frequency of the patches."),
        _float("cover_thickness", "Thickness", 0.02, 0, 0.3, help_text="In scene units."),
        _float("cover_lumps", "Lumps", 0.8, 0, 1),
        _float("cover_lumpscale", "Lump Scale", 12, 0.5, 50),
        _float("cover_detail", "Mesh Detail", 0.02, 0.002, 0.2,
               help_text="Edge length the covered part is remeshed to (scene units; smaller = slower)."),
        _p(hou.ToggleParmTemplate, "cover_fuzz", "Fuzz", default_value=True, help="Short strands (curves) on top."),
        _p(hou.FloatParmTemplate, "cover_fuzzdensity", "Fuzz Density", 1, default_value=(1500,), min=0, max=20000,
           disable_when="{ cover_fuzz == 0 }", help="Strands per square unit."),
        _p(hou.FloatParmTemplate, "cover_fuzzlength", "Fuzz Length", 1, default_value=(0.008,), min=0, max=0.1,
           disable_when="{ cover_fuzz == 0 }"),
        _color("cover_color1", "Color 1", (0.13, 0.25, 0.05)),
        _color("cover_color2", "Color 2", (0.35, 0.45, 0.1)),
    ], "moss"):
        f.addParmTemplate(t)
    return f


def _parms():
    g = hou.ParmTemplateGroup()
    g.append(hou.MenuParmTemplate("type", "Type", tuple(t for t, _ in TYPES), tuple(label for _, label in TYPES),
                                  default_value=0))
    g.append(hou.IntParmTemplate("seed", "Seed", 1, default_value=(0,), min=0, max=100))
    g.append(_p(hou.IntParmTemplate, "variations", "Variations", 1, default_value=(6,), min=1, max=32,
                min_is_strict=True, hide_when="{ type == 3 }", help="Different pieces made, then copied."))
    g.append(_rock())
    g.append(_coral())
    g.append(_plant())
    g.append(_cover())

    where = hou.FolderParmTemplate("where_folder", "Where", folder_type=hou.folderType.Tabs)
    kinds = tuple(t for t, _ in KINDS)
    labels = tuple(label for _, label in KINDS)
    where.addParmTemplate(hou.StringParmTemplate(
        "growon", "Grow On", 1, default_value=("*",), menu_items=kinds, menu_labels=labels,
        menu_type=hou.menuType.StringToggle,
        help="What on the first input to grow on, by s@biome_kind (ground = not made by a Biome Tool)."))
    where.addParmTemplate(_p(hou.StringParmTemplate, "avoid", "Avoid", 1, default_value=("rock coral",),
                             menu_items=kinds, menu_labels=labels, menu_type=hou.menuType.StringToggle,
                             hide_when="{ type == 3 }",
                             help="No piece inside or under these (closed pieces: rocks, corals)."))
    where.addParmTemplate(hou.FloatParmTemplate("up", "Up", 3, default_value=(0, 1, 0)))
    where.addParmTemplate(_float("slopemin", "Slope Min", 0, 0, 180, help_text="Degrees from Up (0 = flat)."))
    where.addParmTemplate(_float("slopemax", "Slope Max", 70, 0, 180))
    where.addParmTemplate(_float("slopesoft", "Slope Softness", 10, 0, 45))
    where.addParmTemplate(hou.StringParmTemplate(
        "mask", "Mask Attribute", 1, default_value=("",),
        help="A 0..1 point attribute of the first input (e.g. a Hassan Biome layer)."))
    where.addParmTemplate(_p(hou.ToggleParmTemplate, "maskinvert", "Invert Mask", default_value=False,
                             disable_when='{ mask == "" }'))
    g.append(where)

    place = hou.FolderParmTemplate("placement_folder", "Placement", folder_type=hou.folderType.Tabs)
    place.setConditional(hou.parmCondType.HideWhen, "{ type == 3 }")
    place.addParmTemplate(_int("count", "Count", 20, 0, 1000, help_text="Pieces scattered on the first input."))
    place.addParmTemplate(_float("size", "Size", 1, 0.01, 10, help_text="A piece's size in scene units."))
    place.addParmTemplate(_float("sizevar", "Size Variation", 0.3, 0, 1))
    place.addParmTemplate(_float("align", "Align to Surface", 0.3, 0, 1, help_text="0 = grow along Up, 1 = along the surface normal."))
    place.addParmTemplate(_float("tilt", "Random Tilt", 10, 0, 90))
    place.addParmTemplate(_float("sink", "Sink", 0.05, -0.5, 1, help_text="How far into the surface, times Size."))
    place.addParmTemplate(hou.ToggleParmTemplate("relax", "Even Spacing", default_value=True))
    g.append(place)

    out = hou.FolderParmTemplate("output_folder", "Output", folder_type=hou.folderType.Tabs)
    out.addParmTemplate(hou.ToggleParmTemplate("keep_input", "Keep Input", default_value=True,
                                               help="Output the first input too, so nodes chain."))
    out.addParmTemplate(_p(hou.ToggleParmTemplate, "pack", "Pack Output", default_value=True,
                           hide_when="{ type == 3 }", help="Packed copies of the variations (off: polygons)."))
    g.append(out)
    return g

# --------------------------------------------------------------------------- network


def _wrangle(sub, name, cls, code, *inputs):
    w = sub.createNode("attribwrangle", name)
    w.parm("class").set(cls)
    w.parm("snippet").set(code.strip() + "\n")
    for i, node in enumerate(inputs):
        if node is not None:
            w.setInput(i, node)
    return w


def _switch(sub, name, expr, inputs, python=False):
    s = sub.createNode("switch", name)
    for i, node in enumerate(inputs):
        s.setInput(i, node)
    s.parm("input").setExpression(expr, hou.exprLanguage.Python if python else hou.exprLanguage.Hscript)
    return s


def _normal(sub, name, node, point=True):
    n = sub.createNode("normal", name)
    n.parm("type").set("typepoint" if point else "typevertex")
    n.setInput(0, node)
    return n


def _unpack(sub, name, node):
    u = sub.createNode("unpack", name)
    u.parm("transfer_attributes").set("biome_* name")
    u.setInput(0, node)
    return u


def _scatter(sub, name, node, attrib):
    s = sub.createNode("scatter::2.0", name)
    s.setInput(0, node)
    s.parm("usedensityattrib").set(1)
    s.parm("densityattrib").set(attrib)
    s.parm("pointattribs").set("N" if attrib == "__dens" else "N Cd")
    s.parm("seed").setExpression('ch("../seed")')
    return s


def _rock_net(sub):
    """Rocks: a distance field per variation (side by side in one VDB), meshed, then grain and colour."""
    centres = _wrangle(sub, "rock_cells", "detail", ROCK_PROXY_VEX)
    box = sub.createNode("box", "rock_cell_box")
    cells = sub.createNode("copytopoints::2.0", "rock_cell_boxes")
    cells.setInput(0, box)
    cells.setInput(1, centres)
    vdb = sub.createNode("vdbfrompolygons", "rock_field")
    vdb.setInput(0, cells)
    vdb.parm("voxelsize").setExpression('ch("../rock_detail")')
    vdb.parm("fillinterior").set(1)
    field = sub.createNode("volumewrangle", "rock_sdf")
    field.parm("snippet").set(ROCK_VOLUME_VEX.strip() + "\n")
    field.setInput(0, vdb)
    mesh = sub.createNode("convertvdb", "rock_mesh")
    mesh.parm("conversion").set("poly")
    mesh.parm("adaptivity").set(0)
    mesh.setInput(0, field)
    finish = _wrangle(sub, "rock_finish", "point", ROCK_FINISH_VEX, _normal(sub, "rock_mesh_normal", mesh))
    seat = _wrangle(sub, "rock_seat", "detail", SEAT_VEX, finish)
    normal = _normal(sub, "rock_normal", seat, point=False)
    uv = sub.createNode("uvunwrap", "rock_uv")
    uv.setInput(0, normal)
    return uv


def _coral_net(sub, variants):
    skeleton = _wrangle(sub, "coral_skeleton", "detail", CORAL_SKELETON_VEX)
    begin = sub.createNode("block_begin", "coral_each")
    begin.parm("method").set("piece")
    begin.setInput(0, skeleton)
    outer = sub.createNode("vdbfromparticles", "coral_outer")
    inner = sub.createNode("vdbfromparticles", "coral_inner")
    for node, keep in ((outer, "outer"), (inner, "inner")):
        # The VDB's own group parameter is for a reference VDB, so split the particles first.
        split = _wrangle(sub, "coral_%s_points" % keep, "point",
                         'if (!inpointgroup(0, "%s", @ptnum)) removepoint(0, @ptnum);' % keep, begin)
        node.setInput(0, split)
        node.parm("voxelsize").setExpression('ch("../coral_detail")')
        node.parm("minvoxelradius").set(0.5)
    hollow = sub.createNode("vdbcombine", "coral_hollow")
    hollow.parm("operation").set("sdfdifference")
    hollow.setInput(0, outer)
    hollow.setInput(1, inner)
    solid = _switch(sub, "coral_tube", 'ch("../coral_style") == 3', [outer, hollow])
    smooth = sub.createNode("vdbsmoothsdf", "coral_smooth")
    # Smoothing eats features under ~2 voxels: none for the thin sea fan, little for tube walls.
    smooth.parm("iterations").setExpression('(ch("../coral_style") == 2) ? 0 : ((ch("../coral_style") == 3) ? 1 : 2)')
    smooth.setInput(0, solid)
    mesh = sub.createNode("convertvdb", "coral_mesh")
    mesh.parm("conversion").set("poly")
    mesh.setInput(0, smooth)
    piece = _wrangle(sub, "coral_piece", "point", CORAL_PIECE_VEX, mesh, begin)
    end = sub.createNode("block_end", "coral_each_end")
    end.parm("itermethod").set("pieces")
    end.parm("method").set("merge")
    end.parm("class").set("point")
    end.parm("useattrib").set(1)
    end.parm("attrib").set("variant")
    end.parm("blockpath").set("../coral_each")
    end.parm("templatepath").set("../coral_each")
    begin.parm("blockpath").set("../coral_each_end")
    end.setInput(0, piece)

    sphere = sub.createNode("sphere", "brain_sphere")
    sphere.parm("type").set("poly")
    sphere.parm("freq").setExpression('clamp(int(0.6 / ch("../coral_detail")), 16, 90)')
    copy = sub.createNode("copytopoints::2.0", "brain_copies")
    copy.setInput(0, sphere)
    copy.setInput(1, variants)
    brain = _wrangle(sub, "brain_shape", "point", BRAIN_VEX, copy, sphere)
    seat = _wrangle(sub, "brain_seat", "detail", SEAT_VEX, brain)

    style = _switch(sub, "coral_style", 'ch("../coral_style") == 1', [end, seat])
    normal = _normal(sub, "coral_normal", style)
    finish = _wrangle(sub, "coral_finish", "point", CORAL_FINISH_VEX, normal)
    normal2 = _normal(sub, "coral_normal2", finish)
    uv = sub.createNode("uvunwrap", "coral_uv")
    uv.setInput(0, normal2)
    return uv


def _plant_net(sub):
    plant = _wrangle(sub, "plant_make", "detail", PLANT_VEX)
    return _normal(sub, "plant_normal", plant)


def _cover_net(sub, host):
    pre = _wrangle(sub, "cover_pre", "point", COVER_PRE_VEX, host)
    keep = _wrangle(sub, "cover_keep", "primitive", COVER_KEEP_VEX, pre)
    remesh = sub.createNode("remesh::2.0", "cover_remesh")
    remesh.parm("targetsize").setExpression('ch("../cover_detail")')
    remesh.setInput(0, keep)
    normal = _normal(sub, "cover_normal", remesh)
    shape = _wrangle(sub, "cover_shape", "point", COVER_SHAPE_VEX, normal, keep)
    trim = _wrangle(sub, "cover_trim", "primitive", COVER_TRIM_VEX, shape)
    normal2 = _normal(sub, "cover_normal2", trim)
    clean = sub.createNode("attribdelete", "cover_clean")
    clean.parm("ptdel").set("__*")
    clean.setInput(0, normal2)
    scatter = _scatter(sub, "fuzz_points", clean, "cover")
    scatter.parm("forcetotal").set(0)
    scatter.parm("densityscale").setExpression('ch("../cover_fuzzdensity")')
    scatter.parm("useemergencylimit").set(1)
    scatter.parm("emergencylimit").set(2000000)
    fuzz = _wrangle(sub, "fuzz", "point", FUZZ_VEX, scatter)
    merge = sub.createNode("merge", "cover_and_fuzz")
    merge.setInput(0, clean)
    merge.setInput(1, fuzz)
    return _switch(sub, "cover_fuzz", 'ch("../cover_fuzz")', [clean, merge])


def build() -> str:
    geo = hou.node("/obj").createNode("geo", "build_hassan_biome_tool")
    sub = geo.createNode("subnet", "hassan_biome_tool")
    surface = sub.indirectInputs()[0]
    points_in = sub.indirectInputs()[1]

    # An unconnected input fails whatever reads it: empty geometry instead.
    surface_in = _switch(sub, "surface_in", SURFACE_SWITCH, [surface, sub.createNode("add", "nothing")],
                         python=True)
    host = _normal(sub, "surface_normal", _unpack(sub, "surface_unpack", surface_in))
    grow = _wrangle(sub, "grow_on", "primitive", KIND_FILTER % "growon", host)
    avoid = _wrangle(sub, "avoid", "primitive", KIND_FILTER % "avoid", host)
    density = _wrangle(sub, "density", "point", DENSITY_VEX, grow)
    scatter = _scatter(sub, "scatter", density, "__dens")
    scatter.parm("forcetotal").set(1)
    scatter.parm("npts").setExpression('ch("../count")')
    scatter.parm("relaxpoints").setExpression('ch("../relax")')
    standalone = _wrangle(sub, "standalone", "detail", STANDALONE_VEX)
    points = _switch(sub, "points", POINTS_SWITCH, [scatter, points_in, standalone], python=True)
    lifted = _wrangle(sub, "surface_n", "point", SURFACE_N_VEX, points, grow)
    inside = sub.createNode("windingnumber", "inside_avoid")
    inside.setInput(0, lifted)
    inside.setInput(1, avoid)
    inside.parm("attrib").set("__inside")
    place = _wrangle(sub, "place", "point", PLACE_VEX, inside, avoid)

    variants = _wrangle(sub, "variants", "detail", VARIANTS_VEX)
    specimens = _switch(sub, "specimen", 'clamp(ch("../type"), 0, 2)',
                        [_rock_net(sub), _coral_net(sub, variants), _plant_net(sub)])
    prims = _wrangle(sub, "variant_prims", "primitive", SPECIMEN_PRIMS_VEX, specimens)
    copy = sub.createNode("copytopoints::2.0", "copy")
    copy.setInput(0, prims)
    copy.setInput(1, place)
    copy.parm("useidattrib").set(1)
    copy.parm("idattrib").set("variant")
    copy.parm("pack").set(1)
    copy.parm("pivot").set("origin")   # each packed piece's point sits where it grows
    tag = _wrangle(sub, "tag", "primitive", TAG_VEX, copy)
    pieces = _switch(sub, "pack", 'ch("../pack")', [_unpack(sub, "unpack", tag), tag])

    cover = _wrangle(sub, "cover_tag", "primitive", TAG_VEX, _cover_net(sub, grow))
    made = _switch(sub, "made", 'ch("../type") == 3', [pieces, cover])
    merge = sub.createNode("merge", "with_input")
    merge.setInput(0, surface_in)
    merge.setInput(1, made)
    result = _switch(sub, "keep_input", 'ch("../keep_input")', [made, merge])

    warn = sub.createNode("error", "needs_surface")
    warn.parm("numerror").set(1)
    warn.parm("errormsg1").set("Cover needs geometry to cover: connect it to the first input.")
    warn.parm("severity1").set("error")   # warnings inside an asset never reach the asset node
    warn.parm("enable1").setExpression(NO_COVER_INPUT, hou.exprLanguage.Python)
    warn.setInput(0, result)
    sub.createNode("output", "output0").setInput(0, warn)
    sub.layoutChildren()

    path = _asset(sub, "hassan::biome_tool", "hassan_biome_tool.hda", "Hassan Biome Tool", "SOP_lsystem", _parms(),
                  MODULE, HELP, inputs=(0, 2))
    geo.destroy()
    return path


if __name__ == "__main__":
    print("wrote", build())
    shutil.rmtree(os.path.join(OTLS, "backup"), ignore_errors=True)
