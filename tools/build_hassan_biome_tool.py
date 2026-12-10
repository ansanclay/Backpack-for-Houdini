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

_CORAL = dict(coral_height=1, coral_width=0.8, coral_thickness=0.04, coral_taper=0.45, coral_attractors=400,
              coral_step=0.03, coral_reach=7, coral_upward=0.5, coral_wiggle=0.15, coral_iterations=60,
              coral_corallites=0.7, coral_corallitesize=0.35, coral_links=0, coral_curve=0.15, coral_tubes=7,
              coral_wall=0.8, coral_dome=0.6, coral_meander=0.08, coral_ridge=0.35, coral_septa=0.6, coral_polyps=0,
              coral_polypscale=150, coral_detail=0.004,
              coral_color_base=(0.5, 0.38, 0.28), coral_color_tip=(0.9, 0.85, 0.75))

_PLANT = dict(plant_count=35, plant_height=0.5, plant_width=0.012, plant_leafsize=0.2, plant_bend=1.2, plant_spread=0.6,
              plant_leafangle=50, plant_stem=0.007, plant_petiole=0.35, plant_serration=0, plant_veins=0, plant_ruffle=0,
              plant_dry=0.4, plant_heads=0.3, plant_attractors=700, plant_iterations=60, plant_current=0.4,
              plant_bladders=1, plant_segments=10, plant_color_base=(0.16, 0.26, 0.08),
              plant_color_tip=(0.42, 0.55, 0.2), plant_color_stem=(0.2, 0.3, 0.1))

_COVER = dict(cover_amount=0.7, cover_patchscale=3, cover_thickness=0.02, cover_lumps=0.5, cover_lumpscale=12,
              cover_detail=0.02, cover_habitat=0.8, cover_wind=0.5, cover_winddir=0, cover_shelter=2,
              cover_fuzz=1, cover_fuzzdensity=1500, cover_fuzzlength=0.008, cover_sporophytes=0.06,
              cover_color1=(0.13, 0.25, 0.05), cover_color2=(0.35, 0.45, 0.1), slopemax=70)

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
    "branching": dict(_CORAL),
    "brain": dict(_CORAL, coral_width=1, coral_dome=0.55, coral_meander=0.07, coral_ridge=0.3, coral_septa=0.6,
                  coral_color_base=(0.4, 0.34, 0.2), coral_color_tip=(0.74, 0.68, 0.44)),
    "fan": dict(_CORAL, coral_width=0.75, coral_thickness=0.014, coral_taper=0.3, coral_attractors=6000,
                coral_step=0.01, coral_reach=5, coral_upward=0.1, coral_wiggle=0.1, coral_corallites=0,
                coral_links=0.9, coral_polyps=0.15, coral_polypscale=250, coral_detail=0.0025, coral_iterations=170,
                coral_color_base=(0.5, 0.1, 0.3), coral_color_tip=(0.78, 0.32, 0.55)),
    "tube": dict(_CORAL, coral_height=0.8, coral_thickness=0.08, coral_upward=0.6, coral_wiggle=0.2,
                 coral_polyps=0.25, coral_polypscale=60, coral_detail=0.006,
                 coral_color_base=(0.45, 0.25, 0.5), coral_color_tip=(0.72, 0.52, 0.8)),
    "grass": dict(_PLANT),
    "leafy": dict(_PLANT, plant_count=14, plant_height=0.35, plant_width=0.08, plant_leafsize=0.2, plant_bend=0.8,
                  plant_leafangle=50, plant_stem=0.007, plant_petiole=0.35, plant_serration=0.6, plant_veins=0.6,
                  plant_ruffle=0.15, plant_dry=0.3, plant_segments=10, plant_color_base=(0.1, 0.26, 0.07),
                  plant_color_tip=(0.3, 0.52, 0.15), plant_color_stem=(0.22, 0.32, 0.1)),
    "shrub": dict(_PLANT, plant_count=3, plant_height=0.8, plant_width=0.022, plant_leafsize=0.05, plant_bend=0.3,
                  plant_spread=0.8, plant_leafangle=50, plant_stem=0.02, plant_petiole=0.2, plant_serration=0,
                  plant_veins=0.3, plant_ruffle=0, plant_dry=0.2, plant_segments=5, plant_color_base=(0.1, 0.24, 0.06),
                  plant_color_tip=(0.3, 0.45, 0.12), plant_color_stem=(0.27, 0.2, 0.14)),
    "seaweed": dict(_PLANT, plant_count=5, plant_height=1.2, plant_width=0.07, plant_bend=0.5, plant_spread=0.3,
                    plant_ruffle=0.6, plant_dry=0, plant_segments=24, plant_color_base=(0.17, 0.13, 0.04),
                    plant_color_tip=(0.38, 0.3, 0.09), plant_color_stem=(0.2, 0.15, 0.05)),
    "moss": dict(_COVER),
    "lichen": dict(_COVER, cover_amount=0.45, cover_patchscale=8, cover_thickness=0.002, cover_lumps=0.5,
                   cover_lumpscale=40, cover_detail=0.01, cover_fuzz=0, cover_habitat=0.7,
                   cover_color1=(0.58, 0.62, 0.54), cover_color2=(0.68, 0.7, 0.42), slopemax=90),
    "snow": dict(_COVER, cover_amount=0.9, cover_patchscale=0.8, cover_thickness=0.06, cover_lumps=0.3,
                 cover_lumpscale=3, cover_detail=0.025, cover_fuzz=0, cover_wind=0.5,
                 cover_color1=(0.93, 0.95, 0.98), cover_color2=(0.72, 0.78, 0.88), slopemax=50),
    "sand": dict(_COVER, cover_amount=0.85, cover_patchscale=0.8, cover_thickness=0.04, cover_lumps=0.8,
                 cover_lumpscale=8, cover_detail=0.015, cover_fuzz=0, cover_wind=0.6,
                 cover_color1=(0.78, 0.7, 0.52), cover_color2=(0.6, 0.52, 0.38), slopemax=34),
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

# Space colonization (Runions et al.): nodes grow toward the attractors that mark free room; an
# attractor is used up once a node reaches it. Shared by corals and shrubs. The geometry carries
# nodes (group "node", i@parent) and attractors (group "att"); the detail attributes sc_* steer it.
SC_ATTRACT_VEX = r'''
// Each attractor pulls on its nearest node, or is used up when a node has reached it (it leaves
// the group rather than being deleted: deleting would renumber the points i@parent refers to).
int n = nearpoint(0, "node", @P, detail(0, "sc_infl"));
if (n >= 0 && distance(@P, point(0, "P", n)) < detail(0, "sc_kill")) {
    setpointgroup(0, "att", @ptnum, 0);
    i@target = -1;
    return;
}
i@target = n;
'''

SC_GROW_VEX = r'''
// A node pulled by attractors grows one step toward their mean direction (plus tropism and its
// own heading). A leader with nothing pulling keeps growing straight, to reach the room.
float step = detail(0, "sc_step");
int cnt = findattribvalcount(0, "point", "target", @ptnum);
vector d;
if (cnt > 0) {
    vector sum = 0;
    for (int i = 0; i < cnt; i++) {
        int a = findattribval(0, "point", "target", @ptnum, i);
        sum += normalize(point(0, "P", a) - @P);
    }
    d = normalize(sum);
} else if (i@lead) {
    d = v@dir;
} else {
    return;
}
vector w = vector(noise(@P * 7.3 / step * 0.1 + @ptnum * 0.01)) - 0.5;
d = normalize(d + vector(detail(0, "sc_tropism")) + v@dir * detail(0, "sc_inertia") + w * detail(0, "sc_wiggle"));
vector np = @P + d * step;
if (nearpoint(0, "node", np, step * 0.45) >= 0) return;   // grown there already
int pt = addpoint(0, np);
setpointgroup(0, "node", pt, 1);
setpointattrib(0, "parent", pt, @ptnum);
setpointattrib(0, "dir", pt, d);
setpointattrib(0, "variant", pt, i@variant);
setpointattrib(0, "target", pt, -1);
setpointattrib(0, "lead", pt, cnt == 0 && i@lead);
if (i@lead) i@lead = 0;
'''

CORAL_COMMON = FUNCS + r'''
float coral_seed(int v) { return ch("../seed") * 101.3 + v * 17.17 + 5; }
// Variations grow side by side, this far apart along X.
float coral_pitch() { return 4 * max(ch("../coral_height"), ch("../coral_width")) + 1; }
'''

CORAL_SEED_VEX = CORAL_COMMON + r'''
// Space colonization per variation: the attractors mark the room the colony grows into (a dome for
// a branching colony, a flat half disc for a sea fan), the roots start at its foot.
int style = chi("../coral_style");
float H = ch("../coral_height");
float step = H * ch("../coral_step");
addpointattrib(0, "target", -1);
addpointattrib(0, "parent", -1);
addpointattrib(0, "dir", {0, 1, 0});
addpointattrib(0, "lead", 0);
addpointattrib(0, "variant", 0);
// A sea fan's branches end up closer together (a finer net) than a bushy colony's.
float infl = step * ch("../coral_reach"), kill = step * (style == 2 ? 1.5 : 2.2), inertia = 0.5, wiggle = ch("../coral_wiggle");
vector trop = set(0.0, ch("../coral_upward") * 0.4, 0.0);
setdetailattrib(0, "sc_step", step);
setdetailattrib(0, "sc_infl", infl);
setdetailattrib(0, "sc_kill", kill);
setdetailattrib(0, "sc_tropism", trop);
setdetailattrib(0, "sc_inertia", inertia);
setdetailattrib(0, "sc_wiggle", wiggle);
if (style != 0 && style != 2) return;
float pitch = coral_pitch();
int fan = style == 2;
for (int v = 0; v < max(chi("../variations"), 1); v++) {
    float seed = coral_seed(v);
    vector c = set(v * pitch, 0, 0);
    float vh = H * fit01(rand(seed + 0.5), 0.8, 1.15);
    float vw = ch("../coral_width") * vh * fit01(rand(seed + 0.6), 0.8, 1.2);
    int na = int(chi("../coral_attractors") * fit01(rand(seed + 0.7), 0.8, 1.2));
    for (int i = 0; i < na; i++) {
        float k = seed + i * 0.618;
        vector p;
        if (fan) {
            // a half disc, wider than tall, on a short stalk
            float a = fit01(rand(k + 0.1), 0.06, 0.94) * PI;
            float r = sqrt(fit01(rand(k + 0.2), 0.04, 1.0));
            p = set(cos(a) * vw * r, vh * (0.12 + 0.88 * sin(a) * r), (rand(k + 0.3) - 0.5) * step * 0.6);
        } else {
            // a dome, denser toward its skin, so branches radiate out to it
            vector d = sample_direction_uniform(set(rand(k + 0.1), rand(k + 0.2)));
            d.y = abs(d.y);
            float rr = rand(k + 0.3);
            p = d * pow(rr, 0.4) * set(vw, vh, vw);
            p.y = max(p.y, vh * 0.08);
        }
        int pt = addpoint(0, c + p);
        setpointgroup(0, "att", pt, 1);
        setpointattrib(0, "variant", pt, v);
    }
    int roots = fan ? 1 : 2 + int(rand(seed + 0.3) * 4);
    for (int i = 0; i < roots; i++) {
        float k = seed + i * 3.3;
        float az = (i + rand(k)) / roots * 2 * PI;
        vector out = set(cos(az), 0, sin(az));
        vector p = fan ? {0, 0, 0} : out * ch("../coral_thickness") * fit01(rand(k + 0.7), 0.5, 2.5);
        vector d = fan ? {0, 1, 0} : normalize(set(0, 1, 0) + out * fit01(rand(k + 1.3), 0.2, 0.8));
        int pt = addpoint(0, c + p);
        setpointgroup(0, "node", pt, 1);
        setpointattrib(0, "variant", pt, v);
        setpointattrib(0, "dir", pt, d);
        setpointattrib(0, "lead", pt, 1);
    }
}
'''

CORAL_SKELETON_VEX = CORAL_COMMON + r'''
// The grown skeleton as particles (pscale; group "outer", or "inner" for hollows), per variation:
//   branching: radius grows with the distance to the tips; radial corallites (small leaning cups)
//              along the branches and an open axial corallite at each tip;
//   sea fan:   pipe-model radii (r^e = sum of the children's), branches that meet fuse into a net;
//   tube:      tubes that bud from each other, hollow, with flared thin rims.
void emit(vector p; float r; float t; float tip; int v; int inner) {
    int pt = addpoint(geoself(), p);
    setpointattrib(geoself(), "pscale", pt, r);
    setpointattrib(geoself(), "t", pt, t);
    setpointattrib(geoself(), "tip", pt, tip);
    setpointattrib(geoself(), "variant", pt, v);
    setpointgroup(geoself(), inner ? "inner" : "outer", pt, 1);
}
void bone(vector a; vector b; float ra; float rb; float ta; float tb; float pa; float pb; int v; float minr) {
    float L = distance(a, b);
    int n = clamp(int(ceil(L / max(min(ra, rb) * 0.35, minr * 0.5))), 1, 400);
    for (int i = 1; i <= n; i++) {
        float f = float(i) / n;
        emit(lerp(a, b, f), max(lerp(ra, rb, f), minr), lerp(ta, tb, f), lerp(pa, pb, f), v, 0);
    }
}

int style = chi("../coral_style");
float H = ch("../coral_height");
float R0 = ch("../coral_thickness");
float voxel = max(ch("../coral_detail"), 1e-4);
float minr = voxel * 1.2;   // thinner than this breaks up when meshed
float pitch = coral_pitch();
vector UP = {0, 1, 0};
int n = npoints(0);
for (int i = 0; i < n; i++) removepoint(geoself(), i);

if (style == 0 || style == 2) {
    int fan = style == 2;
    float step = detail(0, "sc_step");
    int nodes[];
    int id[];   // point -> node index
    resize(id, n);
    for (int i = 0; i < n; i++) {
        id[i] = -1;
        if (inpointgroup(0, "node", i)) {
            id[i] = len(nodes);
            append(nodes, i);
        }
    }
    int N = len(nodes);
    vector P[];
    int par[], kids[], var[];
    resize(P, N); resize(par, N); resize(kids, N); resize(var, N);
    for (int k = 0; k < N; k++) {
        P[k] = point(0, "P", nodes[k]);
        int pp = point(0, "parent", nodes[k]);
        par[k] = pp >= 0 ? id[pp] : -1;
        var[k] = point(0, "variant", nodes[k]);
    }
    for (int k = 0; k < N; k++) if (par[k] >= 0) kids[par[k]]++;
    // Smooth the zigzag of the growth steps (tips and forks stay put).
    for (int pass = 0; pass < 3; pass++) {
        vector acc[];
        int cnt[];
        resize(acc, N); resize(cnt, N);
        for (int k = 0; k < N; k++) if (par[k] >= 0) {
            acc[par[k]] += P[k]; cnt[par[k]]++;
            acc[k] += P[par[k]]; cnt[k]++;
        }
        for (int k = 0; k < N; k++)
            if (kids[k] == 1 && par[k] >= 0) P[k] = lerp(P[k], acc[k] / cnt[k], 0.5);
    }
    // Distance to the farthest tip, and the tips in each subtree (children come after parents).
    float reach[];
    int tips[];
    resize(reach, N); resize(tips, N);
    for (int k = N - 1; k >= 0; k--) {
        if (kids[k] == 0) tips[k] = 1;
        if (par[k] >= 0) {
            reach[par[k]] = max(reach[par[k]], reach[k] + distance(P[k], P[par[k]]));
            tips[par[k]] += tips[k];
        }
    }
    float rtip = R0 * ch("../coral_taper");
    float rad[];
    resize(rad, N);
    for (int k = 0; k < N; k++) {
        if (fan) rad[k] = min(rtip * pow(tips[k], 1 / 2.6), R0);
        else rad[k] = lerp(rtip, R0, smooth(0, H * 0.45, reach[k]));
        rad[k] = max(rad[k], minr);
    }
    float tipness[];
    resize(tipness, N);
    for (int k = 0; k < N; k++) tipness[k] = 1 - smooth(0, step * 5, reach[k]);
    // The fan's gentle curve.
    if (fan) {
        for (int k = 0; k < N; k++) {
            float seed = coral_seed(var[k]);
            vector q = P[k] - set(var[k] * pitch, 0, 0);
            q.z += ch("../coral_curve") * q.x * q.x / max(H, 1e-3) + 0.03 * H * noise(q * 2 / H + seed);
            P[k] = q + set(var[k] * pitch, 0, 0);
        }
    }
    for (int k = 0; k < N; k++) {
        float ht = clamp((P[k].y) / max(H, 1e-3), 0, 1);
        if (par[k] < 0) {
            emit(P[k], rad[k] * 1.3, 0, 0, var[k], 0);   // a foot where it is cemented down
            continue;
        }
        int q = par[k];
        bone(P[q], P[k], rad[q], rad[k], clamp(P[q].y / H, 0, 1), ht, tipness[q], tipness[k], var[k], minr);
        if (kids[k] == 0 && !fan) {
            // the axial corallite: an open cup at the tip
            vector d = normalize(P[k] - P[q]);
            emit(P[k] + d * rad[k] * 0.55, rad[k] * 0.42, ht, 1, var[k], 1);
        }
    }
    // Radial corallites: small cups along the branches, leaning toward the tip.
    float dens = ch("../coral_corallites");
    if (!fan && dens > 0) {
        float rc0 = max(rtip * ch("../coral_corallitesize"), minr);
        for (int k = 0; k < N; k++) {
            if (par[k] < 0) continue;
            vector a = P[par[k]], b = P[k];
            vector d = normalize(b - a);
            float r = rad[k];
            float area = 2 * PI * r * distance(a, b);
            float count = dens * area / (9 * rc0 * rc0);
            int m = int(count) + (rand(k * 1.37 + 0.5) < count - int(count));
            vector x = abs(d.y) < 0.9 ? normalize(cross(d, UP)) : normalize(cross(d, {1, 0, 0}));
            vector y = cross(d, x);
            for (int j = 0; j < m; j++) {
                float kk = k * 3.1 + j * 0.77;
                float az = rand(kk) * 2 * PI;
                vector out = x * cos(az) + y * sin(az);
                float along = rand(kk + 0.3);
                vector base = lerp(a, b, along) + out * r * 0.8;
                vector cd = normalize(out + d * 0.9);
                float rc = rc0 * fit01(rand(kk + 0.5), 0.8, 1.2);
                float lc = rc * fit01(rand(kk + 0.6), 1.6, 2.6);
                float tp = tipness[k];
                emit(base, rc * 1.1, b.y / H, tp, var[k], 0);
                emit(base + cd * lc * 0.5, rc, b.y / H, tp, var[k], 0);
                emit(base + cd * lc, rc * 0.95, b.y / H, tp, var[k], 0);
                emit(base + cd * lc * 1.15, rc * 0.55, b.y / H, tp, var[k], 1);
            }
        }
    }
    // Anastomosis: a sea fan's branch tips fuse with the nearest branch of another lineage.
    float links = ch("../coral_links");
    if (fan && links > 0) {
        for (int k = 0; k < N; k++) {
            if (kids[k] != 0 || rand(k * 2.71) > links) continue;
            int anc[];
            int a = k;
            for (int s = 0; s < 8 && a >= 0; s++) { append(anc, a); a = par[a]; }
            float best = step * 4;
            int pick = -1;
            for (int j = 0; j < N; j++) {
                if (var[j] != var[k] || j == k) continue;
                float dd = distance(P[j], P[k]);
                if (dd >= best) continue;
                int b = j, related = 0;
                for (int s = 0; s < 8 && b >= 0; s++) {
                    if (find(anc, b) >= 0) { related = 1; break; }
                    b = par[b];
                }
                if (!related) { best = dd; pick = j; }
            }
            if (pick >= 0) bone(P[k], P[pick], rad[k], rad[pick], P[k].y / H, P[pick].y / H, 0, 0, var[k], minr);
        }
    }
} else if (style == 3) {
    // Tubes: each buds from the side of an older one near its foot, leans out, then grows up.
    // Hollow (inner particles run past the rim), with a thin, flared, wavy rim.
    for (int v = 0; v < max(chi("../variations"), 1); v++) {
        float seed = coral_seed(v);
        vector c = set(v * pitch, 0, 0);
        float vh = H * fit01(rand(seed + 0.5), 0.8, 1.15);
        int nt = max(1, int(chi("../coral_tubes") * fit01(rand(seed + 1.1), 0.75, 1.3)));
        float wall = clamp(ch("../coral_wall"), 0.1, 0.95);
        vector bp[], bd[];
        float bl[], br[];
        append(bp, c); append(bd, UP); append(bl, vh); append(br, R0);
        for (int i = 1; i < nt; i++) {
            float k = seed + i * 7.31;
            int from = int(rand(k) * len(bp));
            float az = rand(k + 0.2) * 2 * PI;
            vector out = set(cos(az), 0, sin(az));
            float r = max(br[from] * fit01(rand(k + 0.5), 0.6, 1.0), minr * 2);
            vector p = bp[from] + bd[from] * bl[from] * fit01(rand(k + 0.4), 0.0, 0.25) + out * (br[from] + r) * 0.75;
            p.y = max(p.y, 0);
            append(bp, p);
            append(bd, normalize(out * fit01(rand(k + 0.6), 0.6, 1.4) + UP * 0.6));
            append(bl, vh * fit01(rand(k + 0.7), 0.35, 0.9));
            append(br, r);
        }
        // Walk each tube first; then hollow it, keeping its cavity clear of its neighbours' walls
        // (a cavity cutting into another tube would open a slit in it).
        vector sp[];
        float sr[], sf[], sd[];
        int st[];
        float wig = ch("../coral_wiggle");
        for (int i = 0; i < len(bp); i++) {
            float k = seed + i * 7.31;
            vector p = bp[i], d = bd[i];
            float L = bl[i], r = br[i], dist = 0;
            while (dist < L + r * 2) {
                float f = dist / L;
                float bulge = 1 + 0.18 * (noise(set(dist / r * 0.25, k, 0)) - 0.5) * 2;
                float rr = r * bulge * (1 + 0.35 * smooth(0.82, 1.0, f));
                append(sp, p); append(sr, rr); append(sf, f); append(st, i);
                append(sd, dist <= L * (1 + 0.04 * (noise(set(k, dist, 3)) - 0.5)));
                float step = max(rr * (1 - wall) * 0.6, voxel * 0.4);
                vector w = vector(noise(p * 3 / H + k)) - 0.5;
                d = normalize(d + w * wig * step * 4 / H + UP * ch("../coral_upward") * step * 3 / H);
                p += d * step;
                dist += step;
            }
        }
        float keep = voxel * 3;   // the thinnest wall that meshes whole
        for (int j = 0; j < len(sp); j++) {
            float rim = smooth(0.85, 1.0, sf[j]);
            if (sd[j] > 0.5) emit(sp[j], sr[j], clamp(sf[j], 0, 1), rim, v, 0);
            if (sf[j] <= 0.1) continue;
            float ri = min(sr[j] * lerp(wall, lerp(wall, 0.95, 0.6), rim), sr[j] - keep);
            for (int m = 0; m < len(sp); m++) {
                if (st[m] == st[j] || sd[m] < 0.5) continue;
                ri = min(ri, distance(sp[j], sp[m]) - sr[m] - keep);
            }
            if (ri > minr) emit(sp[j], ri, 0, 0, v, 1);
        }
    }
}
'''

CORAL_PIECE_VEX = CORAL_COMMON + r'''
// The mesh: its variation, base-to-top height and tip closeness from the nearest particle.
int near = nearpoint(1, @P);
f@t = point(1, "t", near);
f@tip = point(1, "tip", near);
i@variant = point(1, "variant", near);
'''

BRAIN_SHAPE_VEX = CORAL_COMMON + r'''
// Brain coral: a lumpy dome, one per variation side by side; u starts as noise for the pattern.
float pitch = coral_pitch();
int v = int(floor(@P.x / pitch + 0.5));
i@variant = v;
float seed = coral_seed(v);
vector c = set(v * pitch, 0, 0);
vector dir = normalize(@P - c);
float dome = ch("../coral_dome") * fit01(rand(seed + 0.5), 0.8, 1.15);
vector p = dir * (1 + 0.18 * fbm(dir * 1.4 + seed, 3, 2.0, 0.5));
p.x *= fit01(rand(seed + 0.6), 0.85, 1.15);
p.y = p.y > 0 ? p.y * dome : p.y * 0.1;
@P = c + p * 0.5 * ch("../coral_width");
f@u = rand(@ptnum * 1.37 + seed);
'''

# Young's activator-inhibitor model of Turing patterns: a cell turns on when its near neighbours
# (activator, radius r1) outweigh the ring around them (inhibitor, r1..r2). On a brain coral it
# leaves the meandering valleys.
BRAIN_TURING_VEX = r'''
float lambda = ch("../coral_meander") * ch("../coral_width");
float r1 = lambda * 0.3, r2 = lambda * 0.62;
int near[] = nearpoints(0, @P, r2, 160);
float a = 0, b = 0, na = 0, nb = 0;
foreach (int j; near) {
    if (point(0, "variant", j) != i@variant) continue;
    float d = distance(@P, point(0, "P", j));
    float u = point(0, "u", j);
    if (d < r1) { a += u; na++; } else { b += u; nb++; }
}
float act = a / max(na, 1), inh = b / max(nb, 1);
f@u = smooth(-0.04, 0.04, act - inh + (f@u - 0.5) * 0.02);
'''

BRAIN_FINISH_VEX = CORAL_COMMON + r'''
// Valleys (u = 1) between rounded ridges with a groove along each crest; septa, the fine plates
// across the valleys, run square to the valley.
float lambda = ch("../coral_meander") * ch("../coral_width");
vector g = 0;
int near[] = nearpoints(0, @P, lambda * 0.25, 24);
foreach (int j; near) {
    vector dp = point(0, "P", j) - @P;
    float l2 = dot(dp, dp);
    if (l2 > 1e-12) g += (point(0, "u", j) - f@u) * dp / l2;
}
vector N = normalize(v@N);
vector along = cross(N, g);
along = length(along) > 1e-6 ? normalize(along) : {1, 0, 0};
float u = smooth(0.2, 0.8, f@u);
float top = smooth(-0.02, 0.1, (@P.y) / max(ch("../coral_width"), 1e-3));
float ridge = ch("../coral_ridge") * lambda;
float h = (1 - u) - 0.18 * (1 - smooth(0.0, 0.12, f@u));
float septa = cos(2 * PI * dot(@P, along) / (lambda * 0.16)) * smooth(0.1, 0.4, f@u) * ch("../coral_septa");
@P += N * ridge * (h + 0.12 * septa) * top;
f@t = (1 - u) * top;
f@tip = 0;
'''

CORAL_FINISH_VEX = CORAL_COMMON + r'''
// Pores (small pits) on sea fans and tubes, and colour: base to tip (pale growing tips on a
// branching colony), ridges lighter than valleys on a brain coral.
int style = chi("../coral_style");
float seed = coral_seed(i@variant);
float amount = ch("../coral_polyps") * 0.01;
if (amount > 0 && (style == 2 || style == 3)) {
    float f1, f2;
    vector p1, p2;
    int s = 1;
    vnoise(@P * ch("../coral_polypscale") / ch("../coral_height") + seed, {0.8, 0.8, 0.8}, s, f1, f2, p1, p2);
    @P -= v@N * amount * (1 - smooth(0.0, 0.3, f1)) * (1 - f@tip * 0.7);
}
float k = style == 0 ? f@tip : f@t;
vector col = lerp(chv("../coral_color_base"), chv("../coral_color_tip"), smooth(0.05, 1.0, k));
col *= 1 + 0.25 * (vector(rand(set(seed, 2.1, 3.7))) - 0.5);
v@Cd = clamp(col * (0.9 + 0.2 * noise(@P * 8 / ch("../coral_height") + seed)), 0, 1);
'''

PLANT_COMMON = FUNCS + r'''
float plant_seed(int v) { return ch("../seed") * 101.3 + v * 17.17 + 11; }
// Shrubs grow side by side, this far apart along X (moved back to the origin when built).
float plant_pitch() { return 3 * ch("../plant_height") * max(ch("../plant_spread"), 0.5) + 1; }
'''

PLANT_SEED_VEX = PLANT_COMMON + r'''
// Space colonization for shrubs: attractors fill the crown (thinned in places, so it has gaps);
// one to three stems start at the foot.
int style = chi("../plant_style");
float H = ch("../plant_height");
float step = H * 0.03;
addpointattrib(0, "target", -1);
addpointattrib(0, "parent", -1);
addpointattrib(0, "dir", {0, 1, 0});
addpointattrib(0, "lead", 0);
addpointattrib(0, "variant", 0);
float infl = step * 9, kill = step * 2, inertia = 0.6, wiggle = 0.3;
vector trop = {0.0, 0.12, 0.0};
setdetailattrib(0, "sc_step", step);
setdetailattrib(0, "sc_infl", infl);
setdetailattrib(0, "sc_kill", kill);
setdetailattrib(0, "sc_tropism", trop);
setdetailattrib(0, "sc_inertia", inertia);
setdetailattrib(0, "sc_wiggle", wiggle);
if (style != 2) return;
float pitch = plant_pitch();
float spread = ch("../plant_spread");
for (int v = 0; v < max(chi("../variations"), 1); v++) {
    float seed = plant_seed(v);
    vector c = set(v * pitch, 0, 0);
    float vh = H * fit01(rand(seed + 0.5), 0.8, 1.15);
    float rx = vh * 0.55 * spread * fit01(rand(seed + 0.6), 0.85, 1.2);
    float rz = vh * 0.55 * spread * fit01(rand(seed + 0.7), 0.85, 1.2);
    vector rad = set(rx, vh * 0.48, rz);
    vector mid = set((rand(seed + 0.8) - 0.5) * 0.15 * vh, vh * 0.5, (rand(seed + 0.9) - 0.5) * 0.15 * vh);
    int na = int(chi("../plant_attractors") * fit01(rand(seed + 1.1), 0.8, 1.2));
    int made = 0;
    for (int i = 0; i < na * 3 && made < na; i++) {
        float k = seed + i * 0.618;
        vector d = sample_direction_uniform(set(rand(k + 0.1), rand(k + 0.2)));
        float rr = rand(k + 0.3);
        vector p = mid + d * pow(rr, 0.33) * rad;
        if (p.y < vh * 0.08) continue;
        if (noise(p * 2.5 / vh + seed) < 0.38) continue;
        int pt = addpoint(0, c + p);
        setpointgroup(0, "att", pt, 1);
        setpointattrib(0, "variant", pt, v);
        made++;
    }
    // A shrub: several stems from the foot, leaning apart.
    int roots = 2 + int(rand(seed + 0.3) * 4);
    for (int i = 0; i < roots; i++) {
        float k = seed + i * 3.3;
        float az = (i + 0.6 * rand(k)) / roots * 2 * PI;
        vector out = set(cos(az), 0, sin(az));
        float lean = fit01(rand(k + 1.3), 0.25, 0.7) * spread;
        vector d = normalize(set(0.0, 1.0, 0.0) + out * lean);
        float off = step * fit01(rand(k + 0.4), 1.0, 3.0);
        int pt = addpoint(0, c + out * off);
        setpointgroup(0, "node", pt, 1);
        setpointattrib(0, "variant", pt, v);
        setpointattrib(0, "dir", pt, d);
        setpointattrib(0, "lead", pt, 1);
    }
}
'''

PLANT_VEX = PLANT_COMMON + r'''
// Plants, each variation at the origin, as polygons with UVs and s@part:
//   grass:   tillers of distichous blades that arch under their own weight (an elastica), dry
//            tips, nodding seed heads;
//   leafy:   leaves in a golden-angle spiral up a stem, old and large below, young above, each
//            on a petiole, with a serrate margin fed by pinnate veins, drooping under its weight;
//   shrub:   branches grown by space colonization, thickened by the pipe model, leafy twigs;
//   seaweed: a holdfast, buoyant stipes leaning with the current, blades streaming from gas
//            bladders, their margins ruffled by excess growth.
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

void grid(int ids[]; int rows; int cols; int v; string part) {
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
void tube(vector pts[]; float rad[]; int sides; int v; string part; vector c0; vector c1) {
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
        vector cd = lerp(c0, c1, f);
        for (int s = 0; s <= sides; s++) {
            float a = 2 * PI * s / sides;
            append(ring, newpt(pts[i] + (x * cos(a) + y * sin(a)) * rad[i], f, v, cd));
        }
    }
    grid(ring, n, sides + 1, v, part);
    int cap[];
    for (int s = 0; s < sides; s++) append(cap, ring[(n - 1) * (sides + 1) + s]);
    int pr = addprim(geoself(), "poly", cap);
    setprimattrib(geoself(), "part", pr, part);
    setprimattrib(geoself(), "variant", pr, v);
}

// The centre line of a strand bending under its own weight: a planar elastica in the vertical
// plane of d0, relaxed a few times (curvature = bending moment of the weight beyond / stiffness).
// w: weight per segment, stiff: stiffness per segment (both relative), tip: a weight at the end.
// flex is about the droop in radians of a straight, even strand held out level.
void elastica(vector base; vector d0; float L; int n; float w[]; float stiff[]; float flex; float tip; export vector P[]) {
    vector UP = {0, 1, 0};
    vector s = cross(d0, UP);
    if (length(s) < 1e-4) s = {0, 0, 1};
    s = normalize(s);
    vector hd = normalize(cross(UP, s));
    float ds = L / n;
    float th[];
    resize(th, n);
    resize(P, n + 1);
    float total = tip;
    for (int i = 0; i < n; i++) total += w[i];
    for (int it = 0; it < 8; it++) {
        float acc = 0;
        P[0] = base;
        for (int i = 0; i < n; i++) {
            acc += th[i];
            P[i + 1] = P[i] + qrotate(quaternion(-acc, s), d0) * ds;
        }
        if (it == 7) break;
        for (int i = 0; i < n; i++) {
            float M = tip * dot(P[n] - P[i], hd);
            for (int j = i; j < n; j++) M += w[j] * dot((P[j] + P[j + 1]) * 0.5 - P[i], hd);
            M /= max(total, 1e-6) * L;
            th[i] = lerp(th[i], clamp(flex * 6 * M / max(stiff[i], 1e-3) / n, -0.5, 0.5), 0.5);
        }
    }
}

// A blade along the centre line P (widths wid): folded along the midrib, cupped, its margin
// ruffled (excess growth at the edge), with serrate teeth and pinnate veins that run from the
// midrib toward the tip, one into each tooth (colour, and the blade puckers between them).
void lamina(vector P[]; float wid[]; vector side0; float twist; float fold; float cup; float ruffle; float rfreq;
            float serr; int teeth; float veins; float L; int cols; int v; string part; float seed;
            vector c0; vector c1; vector cvein; float dry; vector cdry) {
    int rows = len(P);
    int ids[];
    vector s = side0;
    float ph0 = rand(seed + 3.3);
    for (int r = 0; r < rows; r++) {
        float f = float(r) / (rows - 1);
        vector t = normalize(P[min(r + 1, rows - 1)] - P[max(r - 1, 0)]);
        s = normalize(s - t * dot(s, t));
        if (r > 0) s = qrotate(quaternion(twist / (rows - 1), t), s);
        vector nrm = normalize(cross(s, t));
        float w = wid[r];
        float tooth = 0;
        if (serr > 0 && teeth > 0) {
            float ph = f * teeth + ph0;
            tooth = (1 - (ph - floor(ph))) * smooth(0.06, 0.2, f) * (1 - smooth(0.85, 1.0, f));
        }
        vector col = lerp(c0, c1, f);
        col = lerp(col, cdry, smooth(1 - dry, min(1 - dry + 0.12, 1.0), f) * (dry > 0));
        for (int c = 0; c < cols; c++) {
            float u = float(c) / (cols - 1) * 2 - 1;
            float au = abs(u);
            float ww = w * (1 - serr * 0.16 * tooth * au * au * au);
            vector off = s * u * ww * 0.5 + nrm * (fold * au + cup * u * u) * ww * 0.5;
            if (ruffle > 0) off += nrm * ruffle * ww * 0.3 * au * au * sin(f * rfreq * 2 * PI + u * 1.3 + seed);
            vector cd = col;
            if (veins > 0) {
                float reach = w * 0.5 / max(L * 1.1, 1e-5) * teeth;
                float ph = f * teeth + ph0 + (1 - au) * reach;
                float lateral = 1 - smooth(0.0, 0.09, abs(ph - floor(ph + 0.5)));
                float vein = max(lateral * (1 - smooth(0.8, 1.0, au)), 1 - smooth(0.0, 0.12, au));
                vein *= smooth(0.0, 0.05, f) * (1 - smooth(0.9, 1.0, f));
                off -= nrm * veins * w * 0.025 * (1 - vein) * (1 - au * au);
                cd = lerp(cd, cvein, vein * veins * 0.55);
            }
            append(ids, newpt(P[r] + off, f, v, cd));
        }
    }
    grid(ids, rows, cols, v, part);
}

// A grass blade: tapering to a point, channelled, arching under its weight.
void grass_blade(vector base; vector d0; float L; float W; float flex; float twist; float dry; int segs;
                 int v; float seed; vector c0; vector c1; vector cdry) {
    float w[], st[], wid[];
    float fold = 0.35;
    for (int i = 0; i <= segs; i++) {
        float f = float(i) / segs;
        append(wid, W * lerp(0.55, 1.0, smooth(0.0, 0.1, f)) * pow(max(1 - f, 0), 0.7));
    }
    for (int i = 0; i < segs; i++) {
        float f = (i + 0.5) / segs;
        float wi = (wid[i] + wid[i + 1]) * 0.5;
        append(w, wi);
        append(st, wi / W * pow((0.3 + fold * (1 - f)) / (0.3 + fold), 2));
    }
    vector P[];
    elastica(base, d0, L, segs, w, st, flex, 0, P);
    vector side = cross(d0, {0, 1, 0});
    side = length(side) < 1e-4 ? {1, 0, 0} : normalize(side);
    lamina(P, wid, side, twist, fold * 0.6, 0, 0, 0, 0, 0, 0, L, 3, v, "blade", seed, c0, c1, c1, dry, cdry);
}

// A herb or shrub leaf: a petiole, then an ovate blade turned toward level that droops.
void herb_leaf(vector node; vector dp; float L; float W; float petiole; float pr; float flex; float serr;
               float veins; float ruffle; int segs; int cols; int v; float seed; vector c0; vector c1;
               vector cpet; float dry; vector cdry) {
    vector UP = {0, 1, 0};
    vector out = set(dp.x, 0, dp.z);
    out = length(out) < 1e-4 ? {1, 0, 0} : normalize(out);
    vector base = node;
    float Lp = L * petiole;
    if (Lp > 1e-4) {
        vector pts[];
        float rr[];
        for (int i = 0; i <= 3; i++) {
            float f = i / 3.0;
            append(pts, node + dp * Lp * f + UP * Lp * 0.15 * sin(PI * f));
            append(rr, pr * lerp(1.0, 0.7, f));
        }
        tube(pts, rr, 4, v, "stem", cpet, cpet);
        base = pts[3];
    }
    vector d0 = normalize(dp + out * 0.7);
    int teeth = serr > 0 ? int(fit01(rand(seed + 7.1), 7, 13)) : 0;
    int n = max(segs, teeth * 3);
    float w[], st[], wid[];
    for (int i = 0; i <= n; i++) {
        float f = float(i) / n;
        append(wid, W * pow(max(sin(PI * pow(f, 0.65)), 0), 0.85));
    }
    for (int i = 0; i < n; i++) {
        float wi = (wid[i] + wid[i + 1]) * 0.5;
        append(w, wi + W * 0.05);
        append(st, 0.4 + 0.6 * wi / W);
    }
    vector P[];
    elastica(base, d0, L, n, w, st, flex, 0, P);
    vector side = cross(d0, UP);
    side = length(side) < 1e-4 ? {1, 0, 0} : normalize(side);
    lamina(P, wid, side, fit01(rand(seed + 7.7), -0.3, 0.3), 0.08, 0.18, ruffle, teeth * 0.5 + 1.5, serr, teeth,
           veins, L, cols, v, "leaf", seed, c0, c1, lerp(c1, {0.85, 0.9, 0.6}, 0.35), dry, cdry);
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
float stem = ch("../plant_stem");
float dryness = ch("../plant_dry");
float serr = ch("../plant_serration");
float veins = ch("../plant_veins");
float ruffle = ch("../plant_ruffle");
float petiole = ch("../plant_petiole");
int segs = max(chi("../plant_segments"), 2);
vector cb = chv("../plant_color_base"), ct = chv("../plant_color_tip"), cs = chv("../plant_color_stem");
vector CDRY = {0.62, 0.52, 0.34};
vector UP = {0, 1, 0};
float golden = radians(137.508);
int nin = npoints(0);
for (int i = 0; i < nin; i++) removepoint(geoself(), i);

if (style == 2) {
    // Shrub: the colonized skeleton, smoothed; radii by the pipe model; leaves on the twigs.
    int nodes[];
    int id[];
    resize(id, nin);
    for (int i = 0; i < nin; i++) {
        id[i] = -1;
        if (inpointgroup(0, "node", i)) {
            id[i] = len(nodes);
            append(nodes, i);
        }
    }
    int N = len(nodes);
    float pitch = plant_pitch();
    vector P[];
    int par[], kids[], var[], child[];
    resize(P, N); resize(par, N); resize(kids, N); resize(var, N); resize(child, N);
    for (int k = 0; k < N; k++) {
        var[k] = point(0, "variant", nodes[k]);
        P[k] = point(0, "P", nodes[k]) - set(var[k] * pitch, 0, 0);
        int pp = point(0, "parent", nodes[k]);
        par[k] = pp >= 0 ? id[pp] : -1;
        child[k] = -1;
    }
    for (int k = 0; k < N; k++) if (par[k] >= 0) { kids[par[k]]++; child[par[k]] = k; }
    for (int pass = 0; pass < 3; pass++) {
        vector acc[];
        int cnt[];
        resize(acc, N); resize(cnt, N);
        for (int k = 0; k < N; k++) if (par[k] >= 0) {
            acc[par[k]] += P[k]; cnt[par[k]]++;
            acc[k] += P[par[k]]; cnt[k]++;
        }
        for (int k = 0; k < N; k++)
            if (kids[k] == 1 && par[k] >= 0) P[k] = lerp(P[k], acc[k] / cnt[k], 0.5);
    }
    float reach[];
    int tips[];
    resize(reach, N); resize(tips, N);
    for (int k = N - 1; k >= 0; k--) {
        if (kids[k] == 0) tips[k] = 1;
        if (par[k] >= 0) {
            reach[par[k]] = max(reach[par[k]], reach[k] + distance(P[k], P[par[k]]));
            tips[par[k]] += tips[k];
        }
    }
    float rtip = stem * 0.1;
    float rad[];
    resize(rad, N);
    for (int k = 0; k < N; k++) rad[k] = min(rtip * pow(tips[k], 1 / 2.4), stem);
    for (int k = 0; k < N; k++) {
        if (par[k] >= 0 && kids[par[k]] == 1) continue;
        // a branch: from its fork along single children to the next fork or tip
        vector pts[];
        float rr[];
        if (par[k] >= 0) { append(pts, P[par[k]]); append(rr, rad[k]); }
        int a = k;
        while (a >= 0) {
            append(pts, P[a]);
            append(rr, rad[a]);
            a = kids[a] == 1 ? child[a] : -1;
        }
        if (len(pts) < 2) continue;
        float seed = plant_seed(var[k]);
        tube(pts, rr, rr[0] > stem * 0.3 ? 6 : 4, var[k], "stem", cs * 0.75, cs);
    }
    float vh_leaf = H * 0.3;
    for (int k = 0; k < N; k++) {
        if (par[k] < 0 || reach[k] > vh_leaf) continue;
        float seed = plant_seed(var[k]);
        vector d = normalize(P[k] - P[par[k]]);
        vector x = abs(d.y) < 0.9 ? normalize(cross(d, UP)) : normalize(cross(d, {1, 0, 0}));
        vector y = cross(d, x);
        int nl = max(1, N0);
        for (int j = 0; j < nl; j++) {
            float kk = k * 1.37 + j * 0.71;
            if (rand(kk + seed) > 0.85) continue;
            float az = (k * 2 + j) * golden;
            vector perp = x * cos(az) + y * sin(az);
            vector dp = normalize(d * cos(la) + perp * sin(la) + UP * 0.25);
            float L = LS * fit01(rand(kk + 0.3), 0.7, 1.2);
            float young = 1 - smooth(0, vh_leaf, reach[k]);
            vector c0 = lerp(cb, ct, young * 0.7) * fit01(rand(kk + 0.5), 0.85, 1.1);
            herb_leaf(P[k], dp, L, W * L / max(LS, 1e-4), petiole, rad[k] * 0.5, bend, serr, veins, ruffle,
                      segs, 5, var[k], seed + kk, c0, lerp(c0, ct, 0.4), cs, dryness * (rand(kk + 0.9) < 0.15), CDRY);
        }
    }
} else {
    for (int v = 0; v < V; v++) {
        float seed = plant_seed(v);
        float vh = H * fit01(rand(seed + 0.5), 0.8, 1.15);
        int N = max(1, int(N0 * fit01(rand(seed + 1.1), 0.75, 1.25)));
        if (style == 0) {
            // Grass: tillers from a crown, the outer ones leaning out; each carries two to four
            // blades in one plane, alternating sides, the oldest lowest and most spread.
            float crown = vh * 0.05 * (0.4 + spread);
            for (int b = 0; b < N; b++) {
                float k = seed + b * 3.7;
                float az = rand(k + 0.1) * 2 * PI;
                vector out = set(cos(az), 0, sin(az));
                float rr = sqrt(rand(k + 0.2));
                vector base = out * crown * rr;
                float lean = spread * (0.1 + 0.6 * rr) * fit01(rand(k + 0.3), 0.6, 1.3);
                vector td = normalize(UP + out * lean);
                float pa = rand(k + 0.9) * PI;
                vector pn = set(cos(pa), 0, sin(pa));
                int nb = 2 + int(rand(k + 1.7) * 3);
                for (int j = 0; j < nb; j++) {
                    float kk = k + j * 0.53;
                    float age = 1 - float(j) / nb;
                    float a = (0.12 + 0.3 * age) * fit01(rand(kk + 0.4), 0.7, 1.3) * spread * ((j % 2) * 2 - 1);
                    vector d0 = normalize(qrotate(quaternion(a, pn), td));
                    vector b0 = base + td * vh * 0.03 * j;
                    float L = vh * fit01(rand(kk + 0.5), 0.6, 1.05) * lerp(0.75, 1.0, age);
                    float dry = dryness > 0 ? dryness * fit01(rand(kk + 0.8), 0.05, 0.5) * lerp(0.4, 1.2, age) : 0;
                    vector c1 = ct * fit01(rand(kk + 0.6), 0.85, 1.1);
                    grass_blade(b0, d0, L, W * fit01(rand(kk + 0.7), 0.75, 1.2), bend * fit01(rand(kk + 0.9), 0.6, 1.4) * lerp(0.8, 1.3, age),
                                fit01(rand(kk + 1.1), -0.8, 0.8), clamp(dry, 0, 0.9), segs, v, kk, cb, c1, CDRY);
                }
            }
            // Seed heads: a culm taller than the leaves, nodding under its spikelets.
            int heads = int(N * ch("../plant_heads") * 0.3 + rand(seed + 9.1) * ch("../plant_heads"));
            for (int h = 0; h < heads; h++) {
                float k = seed + h * 5.9 + 40;
                float az = rand(k) * 2 * PI;
                vector out = set(cos(az), 0, sin(az));
                vector d0 = normalize(UP + out * spread * fit01(rand(k + 0.2), 0.05, 0.35));
                float L = vh * fit01(rand(k + 0.3), 1.1, 1.5);
                int n = max(segs, 6);
                float w[], st[], rr[];
                for (int i = 0; i < n; i++) { append(w, 0.3); append(st, 1.0); }
                vector P[];
                elastica(out * crown * 0.5 * rand(k + 0.4), d0, L, n, w, st, bend * 0.35, 1.5, P);
                for (int i = 0; i <= n; i++) append(rr, W * 0.12 * lerp(1.0, 0.5, float(i) / n));
                vector straw = lerp(cb, CDRY, 0.6 + 0.4 * dryness);
                tube(P, rr, 4, v, "stem", lerp(cb, straw, 0.5), straw);
                int ns = 14 + int(rand(k + 0.5) * 12);
                float ls = vh * 0.028;
                for (int s = 0; s < ns; s++) {
                    float ks = k + s * 0.37;
                    float f = fit01(rand(ks), 0.7, 1.0) * n;
                    int i0 = min(int(f), n - 1);
                    vector p = lerp(P[i0], P[i0 + 1], f - i0);
                    vector t = normalize(P[i0 + 1] - P[i0]);
                    vector r = normalize(vector(rand(set(ks, 1.1, 2.3))) - 0.5);
                    vector sd = normalize(t + normalize(r - t * dot(r, t)) * fit01(rand(ks + 0.4), 0.3, 0.9));
                    vector sp[];
                    float sw[];
                    append(sp, p); append(sp, p + sd * ls * 0.5); append(sp, p + sd * ls);
                    append(sw, ls * 0.12); append(sw, ls * 0.38); append(sw, 0.0);
                    lamina(sp, sw, normalize(cross(sd, r)), 0, 0.5, 0, 0, 0, 0, 0, 0, ls, 3, v, "seed", ks,
                           lerp(straw, cb, 0.3), straw, straw, 0, CDRY);
                }
            }
        } else if (style == 1) {
            // Leafy plant: a stem leaning a little toward the light; leaves at golden-angle
            // nodes, packed near the ground (a rosette) and spreading up the stem.
            vector lean = set(rand(seed + 2.1) - 0.5, 0, rand(seed + 2.2) - 0.5) * 0.35;
            vector sp[];
            float sr[];
            int ns = max(segs, 6);
            for (int i = 0; i <= ns; i++) {
                float f = float(i) / ns;
                append(sp, UP * vh * f + lean * vh * f * f);
                append(sr, stem * lerp(1.0, 0.3, f));
            }
            if (vh > stem * 4) tube(sp, sr, 6, v, "stem", cs * 0.8, cs);
            float phase = rand(seed) * 2 * PI;
            for (int i = 0; i < N; i++) {
                float k = seed + i * 5.3;
                float f = (i + 0.5) / N;
                float h = 0.03 + 0.92 * pow(f, 1.4);
                vector node = UP * vh * h + lean * vh * h * h;
                float age = 1 - f;
                float az = i * golden + phase + (rand(k + 0.1) - 0.5) * 0.1;
                vector out = set(cos(az), 0, sin(az));
                float el = la * lerp(0.6, 1.3, age) * fit01(rand(k + 0.2), 0.9, 1.1);
                vector dp = normalize(out * sin(el) + UP * cos(el));
                float L = LS * lerp(0.45, 1.0, smooth(0.0, 0.7, age)) * fit01(rand(k + 0.3), 0.85, 1.15);
                vector c0 = lerp(ct, cb, age) * fit01(rand(k + 0.4), 0.9, 1.08);
                if (age > 0.75 && rand(k + 0.5) < 0.5) c0 = lerp(c0, {0.55, 0.5, 0.18}, 0.35 * (age - 0.75) * 4);
                herb_leaf(node, dp, L, W * L / max(LS, 1e-4), petiole, stem * 0.45, bend * lerp(0.7, 1.3, age),
                          serr, veins, ruffle, segs, 9, v, k, c0, lerp(c0, ct, 0.35), cs, dryness * age * age, CDRY);
            }
        } else {
            // Seaweed: haptera grip the ground; stipes float up on their gas bladders and lean
            // with the current; blades stream from the bladders, ruffled by excess margin growth.
            float caz = rand(seed + 3.1) * 2 * PI;
            vector cur = set(cos(caz), 0, sin(caz)) * ch("../plant_current");
            float hh = W * 1.2;
            int nh = 7 + int(rand(seed + 3.3) * 5);
            for (int i = 0; i < nh; i++) {
                float k = seed + i * 1.91;
                float az = (i + rand(k)) / nh * 2 * PI;
                vector out = set(cos(az), 0, sin(az));
                float rh = W * fit01(rand(k + 0.2), 1.2, 2.4);
                vector pts[];
                float rr[];
                for (int j = 0; j <= 6; j++) {
                    float f = j / 6.0;
                    append(pts, out * rh * sin(f * PI * 0.5) + UP * hh * (1 - f) * (1 - f) + set(0, 0.004, 0));
                    append(rr, W * 0.13 * lerp(1.0, 0.45, f));
                }
                tube(pts, rr, 5, v, "holdfast", cs * 0.7, cs * 0.8);
            }
            float sway = bend;
            for (int b = 0; b < N; b++) {
                float k = seed + b * 4.1;
                float az = rand(k + 0.1) * 2 * PI;
                vector out = set(cos(az), 0, sin(az));
                float Ls = vh * fit01(rand(k + 0.4), 0.6, 1.1);
                int n = max(segs, 8);
                float ds = Ls / n;
                vector p = set(0, hh, 0) + out * W * 0.3 * rand(k + 0.2);
                vector side = normalize(cross(out, UP));
                vector pts[];
                float rr[];
                for (int i = 0; i <= n; i++) {
                    float f = float(i) / n;
                    append(pts, p);
                    append(rr, W * 0.09 * lerp(1.0, 0.6, f));
                    vector d = normalize(UP + out * spread * 0.3 * (1 - f) + cur * (0.4 + 0.8 * f)
                                         + side * sway * 0.25 * sin(f * 2 * PI * 1.3 + k));
                    p += d * ds;
                }
                tube(pts, rr, 5, v, "stem", cs * 0.8, cs);
                // blades along the stipe, alternating sides, each on a bladder
                float gap = vh * 0.1;
                int nb = max(1, int(Ls / gap));
                for (int j = 0; j <= nb; j++) {
                    float kk = k + j * 0.83;
                    float f = j == nb ? 1.0 : fit01((j + 0.3 + 0.4 * rand(kk)) / nb, 0.08, 0.97);
                    int i0 = min(int(f * n), n - 1);
                    vector q = lerp(pts[i0], pts[i0 + 1], f * n - i0);
                    vector t = normalize(pts[i0 + 1] - pts[i0]);
                    float sa = j * PI + (rand(kk + 0.1) - 0.5) * 1.8;
                    vector x = normalize(cross(t, side));
                    vector sv = normalize(side * cos(sa) + x * sin(sa));
                    vector bd = normalize(sv * 0.8 + t * 0.6);
                    vector start = q;
                    float bl = W * 0.55 * ch("../plant_bladders");
                    if (bl > 1e-4 && j < nb) {
                        vector bp[];
                        float br[];
                        for (int i = 0; i <= 6; i++) {
                            float g = i / 6.0;
                            append(bp, q + bd * bl * g);
                            append(br, bl * 0.38 * pow(max(sin(PI * g), 0.08), 0.7));
                        }
                        tube(bp, br, 8, v, "bladder", lerp(cs, ct, 0.6), lerp(cs, ct, 0.8));
                        start = q + bd * bl;
                    }
                    // The blade is limp: within a few steps it turns into the flow (downstream, floating
                    // up a little; straight up in still water) and sways across it.
                    float Lb = vh * fit01(rand(kk + 0.4), 0.25, 0.42) * (j == nb ? 1.2 : 1.0);
                    float rf = fit01(rand(kk + 0.7), 3, 5);
                    int m = max(segs, int(rf * 7));
                    vector flow = normalize(cur + UP * 0.35 + (vector(rand(set(kk, 0.3, 0.9))) - 0.5) * 0.3);
                    vector d = normalize(bd * 0.8 + t * 0.2);
                    vector bs = normalize(cross(d, sv));
                    vector cp[];
                    float wid[];
                    vector c = start;
                    for (int i = 0; i <= m; i++) {
                        float g = float(i) / m;
                        vector across = normalize(cross(d, bs));
                        append(cp, c + across * sway * Lb * 0.06 * sin(g * 2 * PI * 1.2 + kk) * g);
                        append(wid, W * smooth(0.0, 0.06, g) * pow(max(sin(PI * pow(g, 0.7)), 0), 0.7));
                        d = normalize(lerp(d, flow, clamp(6.0 / m, 0, 1)));
                        c += d * Lb / m;
                    }
                    lamina(cp, wid, bs, fit01(rand(kk + 0.6), -1.2, 1.2), 0, 0.05, ruffle, rf,
                           0, 0, 0, Lb, 5, v, "frond", kk, cb, ct, ct, 0, CDRY);
                }
            }
        }
    }
}
'''

SPECIMEN_PRIMS_VEX = r'''
// Every primitive knows its variation (Copy to Points picks pieces by it).
if (!hasprimattrib(0, "variant") || i@variant < 0) i@variant = point(0, "variant", primpoint(0, @primnum, 0));
s@__piece = itoa(i@variant);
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

COVER_ENV_VEX = r'''
// What the place is like: how open the sky is (rays toward where light, or falling snow, comes
// from; none under overhangs), whether it is a hollow (its neighbours' mean lies above it) and
// whether something upwind shelters it. Rays test everything in the first input.
vector up = normalize(chv("../up"));
vector N = normalize(v@N);
int style = chi("../cover_style");
float az = radians(ch("../cover_winddir"));
vector wind = set(cos(az), 0, sin(az));
float reach = ch("../cover_shelter");
float eps = ch("../cover_detail") * 0.5;
float seed = ch("../seed") * 7.7;
vector from = style == 2 ? normalize(up - wind * ch("../cover_wind") * 0.35) : up;
float cone = style == 2 ? radians(50) : radians(85);
int nr = 16;
float open = 0;
for (int i = 0; i < nr; i++) {
    float u1 = rand(@ptnum * 0.37 + i * 1.13 + seed);
    float u2 = rand(@ptnum * 0.71 + i * 2.17 + seed + 0.5);
    vector d = sample_direction_cone(from, cone, set(u1, u2));
    if (dot(d, N) <= 0) continue;
    vector hp, huv;
    if (intersect(1, @P + N * eps, d * reach, hp, huv) < 0) open += 1;
}
f@__sky = open / nr;
float r = ch("../cover_detail") * 4;
int near[] = pcfind(0, "P", @P, r, 24);
vector avg = 0;
int cnt = 0;
foreach (int j; near) {
    if (j == @ptnum) continue;
    avg += point(0, "P", j);
    cnt++;
}
f@__concave = cnt > 0 ? dot(avg / cnt - @P, N) / r : 0;
float lee = 0;
if (style >= 2 && ch("../cover_wind") > 0) {
    for (int i = 0; i < 5; i++) {
        float u1 = rand(@ptnum * 0.53 + i * 3.1 + seed);
        float u2 = rand(@ptnum * 0.29 + i * 4.7 + seed + 0.5);
        vector d = sample_direction_cone(normalize(up * 0.2 - wind), radians(20), set(u1, u2));
        vector hp, huv;
        if (intersect(1, @P + N * eps, d * reach, hp, huv) >= 0) lee += 0.2;
    }
}
f@__lee = lee;
'''

COVER_SHAPE_VEX = FUNCS + r'''
// Colonies (moss, lichen) start at random times and spread at a speed set by how well they grow
// here; each point belongs to whichever reaches it first (a Johnson-Mehl tessellation). Returns
// the first arrival time; gap: to the second arrival (small on the line where two colonies met),
// id: the colony's random id.
float colonies(vector P; float scale; float speed; float lobes; float seed; export float gap; export float id) {
    vector q = P * scale;
    vector c0 = floor(q);
    float t1 = 1e9, t2 = 1e9;
    for (int x = -1; x <= 1; x++) {
        for (int y = -1; y <= 1; y++) {
            for (int z = -1; z <= 1; z++) {
                vector c = c0 + set(x, y, z);
                vector site = c + vector(rand(c + seed));
                float d = distance(q, site);
                d *= 1 + lobes * 0.6 * (noise(q * 3 + site * 7.1) - 0.5);
                float born = rand(c + seed + 3.3);
                float t = born + d / max(speed, 1e-3);
                if (t < t1) {
                    t2 = t1;
                    t1 = t;
                    id = rand(c + seed + 5.5);
                } else if (t < t2) {
                    t2 = t;
                }
            }
        }
    }
    gap = t2 - t1;
    return t1;
}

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
int style = chi("../cover_style");
float thick = ch("../cover_thickness");
float lumps = ch("../cover_lumps");
float lsc = ch("../cover_lumpscale");
float psc = ch("../cover_patchscale");
float habitat = ch("../cover_habitat");
vector up = normalize(chv("../up"));
vector N = normalize(v@N);
float az = radians(ch("../cover_winddir"));
vector wind = set(cos(az), 0, sin(az));
float a0 = where(N, m);
float sky = f@__sky, conc = f@__concave, lee = f@__lee;
float upf = clamp(dot(N, up), 0, 1);
vector c1 = chv("../cover_color1"), c2 = chv("../cover_color2");
float h = 0, a = 0;
vector col = c1;
f@__ground = dot(@P, up);
f@__fill = f@__ground;
f@__a0 = a0;
// 0 on the open edge of the covered part (evened out below, so depth tapers off toward it).
int he = pointhedge(0, @ptnum), edge = 0;
while (he != -1) {
    if (hedge_equivcount(0, he) == 1) {
        edge = 1;
        break;
    }
    he = pointhedgenext(0, he);
}
f@__inner = 1 - edge;
if (style == 0) {
    // Moss: where it stays damp (shade, hollows, ledges that hold water), in cushions that
    // rise steeply from their edge; drier where exposed.
    float damp = clamp(0.55 * (1 - sky) + 0.35 * smooth(-0.05, 0.3, conc) + 0.25 * upf, 0, 1);
    float suit = a0 * lerp(1.0, damp, habitat);
    float gap, id;
    float t = colonies(@P, psc, 0.25 + suit, lumps, seed, gap, id);
    float grown = clamp((cov * 2.2 - t) * 3, 0, 1) * smooth(0.05, 0.25, suit);
    float shoots = noise(@P * lsc * 6 + seed);
    a = grown;
    h = thick * pow(grown, 0.45) * (0.6 + 0.4 * suit) * (0.85 + 0.3 * shoots);
    col = lerp(c1, c2, clamp(0.25 + 0.5 * shoots * grown + 0.25 * (id - 0.5), 0, 1));
    col = lerp(col, {0.42, 0.38, 0.2}, 0.55 * sky * (1 - damp));
} else if (style == 1) {
    // Lichen: on exposed, dry surfaces; colonies spread out and stop where they meet (a dark
    // line between them), grow at a pale rim, crack into areolae inside, and some die back in
    // the middle into rings.
    float dry = clamp(sky * 1.15 - 0.1 - 0.5 * smooth(0.05, 0.3, conc), 0, 1);
    float suit = a0 * lerp(1.0, dry, habitat);
    float gap, id;
    float t = colonies(@P, psc, 0.25 + suit, lumps, seed, gap, id);
    float age = cov * 2.2 - t;
    float grown = smooth(0.0, 0.03, age) * smooth(0.05, 0.2, suit);
    if (id < 0.2) grown *= 1 - smooth(0.55, 0.7, age);
    a = grown;
    float rim = 1 - smooth(0.0, 0.08, age);
    float border = 1 - smooth(0.0, 0.035, gap);
    float f1, f2;
    vector p1, p2;
    int s = 3;
    vnoise(@P * lsc + seed, {0.9, 0.9, 0.9}, s, f1, f2, p1, p2);
    float crack = (1 - smooth(0.0, 0.07, f2 - f1)) * smooth(0.1, 0.4, age);
    h = thick * grown * (0.7 + 0.5 * rim - 0.6 * crack) * (border > 0.3 ? 0.6 : 1.0);
    vector species = id < 0.5 ? c1 : (id < 0.93 ? c2 : {0.72, 0.48, 0.22});
    col = species * (1 + 0.25 * rim) * (1 - 0.45 * crack);
    col = lerp(col, {0.08, 0.08, 0.07}, border * 0.85 * grown);
} else if (style == 2) {
    // Snow: falls from the open sky (none under overhangs), slides off slopes steeper than the
    // slope band (its angle of repose), is scoured from windward faces and drifts in the lee.
    // The depth is evened out below (it fills hollows and rounds off edges).
    vector nh = N - up * dot(N, up);
    float w = ch("../cover_wind");
    float d0 = thick * a0 * smooth(0.05, 0.6, sky) * clamp(1 + w * (0.8 * dot(nh, wind) + 0.8 * lee), 0.1, 3);
    d0 *= 1 + lumps * 0.5 * fbm(@P * lsc + seed, 3, 2.0, 0.5);
    float melt = 0.5 + 0.5 * fbm(@P * psc + seed, 3, 2.0, 0.5) + 0.3 * (sky - 0.5);
    d0 *= smooth(1 - cov - 0.15, 1 - cov + 0.15, melt);
    f@__fill = f@__ground + d0;
    a = smooth(0.0, thick * 0.05, d0);
} else {
    // Sand: settles in hollows and in the lee of obstacles, below its angle of repose (the
    // slope band); evened out below so it pools.
    float w = ch("../cover_wind");
    float d0 = thick * a0 * clamp(0.35 + 1.5 * smooth(-0.02, 0.25, conc) + w * lee, 0, 2.5);
    d0 *= smooth(1 - cov - 0.1, 1 - cov + 0.1, 0.5 + 0.5 * fbm(@P * psc + seed, 3, 2.0, 0.5));
    f@__fill = f@__ground + d0;
    a = smooth(0.0, thick * 0.05, d0);
}
f@cover = a;
f@__h = h;
v@Cd = col;
'''

COVER_FINISH_VEX = FUNCS + r'''
// Raises the cover. Snow and sand take the evened-out depth; sand gets wind ripples across the
// wind (a gentle stoss side, a steep lee, sinuous crests that fork) on its flat parts, with the
// darker heavy grains in the troughs.
int style = chi("../cover_style");
float thick = ch("../cover_thickness");
float lumps = ch("../cover_lumps");
float lsc = max(ch("../cover_lumpscale"), 1e-3);
float seed = ch("../seed") * 101.3;
vector up = normalize(chv("../up"));
vector N = normalize(v@N);
float az = radians(ch("../cover_winddir"));
vector wind = set(cos(az), 0, sin(az));
vector c1 = chv("../cover_color1"), c2 = chv("../cover_color2");
float h = f@__h;
if (style >= 2) {
    // Evening out also spreads depth onto steep faces below a ledge: the slope band (its angle
    // of repose, evened out too, so the edge of the cover is smooth) applies again, no more than
    // three times the thickness; it is raised between the normal and straight up, as it settles.
    float dh = min(max(f@__fill - f@__ground, 0), thick * 3) * smooth(0.05, 0.6, f@__a0) * smooth(0.0, 0.8, f@__inner);
    h = dh * max(dot(N, up), 0.25);
    f@cover = smooth(0.0, thick * 0.04, dh);
    N = normalize(N + up);
    if (style == 2) {
        v@Cd = lerp(c1, c2, clamp(0.7 * (1 - f@__sky) + 0.5 * smooth(0.0, 0.3, f@__concave), 0, 1));
    } else {
        float flat = smooth(cos(radians(18)), cos(radians(8)), dot(N, up));
        float ph = dot(@P, wind) * lsc + fbm(@P * lsc * 0.12 + seed, 3, 2.0, 0.5) * 2.5;
        float x = ph - floor(ph);
        float prof = x < 0.72 ? smooth(0.0, 0.72, x) : 1 - smooth(0.72, 1.0, x);
        float on = flat * smooth(thick * 0.1, thick * 0.5, dh);
        h += lumps * (prof - 0.5) / lsc / 12 * on;
        v@Cd = lerp(c2, c1, lerp(0.6, prof, on)) * (0.95 + 0.1 * noise(@P * lsc * 8 + seed));
    }
}
@P += N * (h + thick * 0.02 * (f@cover > 0));
'''

COVER_TRIM_VEX = r'''
float mx = 0;
foreach (int pt; primpoints(0, @primnum)) mx = max(mx, point(0, "cover", pt));
if (mx < 0.03) removeprim(0, @primnum, 1);
else s@part = "cover";
'''

FUZZ_VEX = r'''
// Moss: a short leafy shoot per point (a polyline with a width), or now and then a sporophyte,
// a red-brown stalk (seta) with a capsule at its tip.
float k = @ptnum * 1.37 + ch("../seed") * 3.1;
float base = ch("../cover_fuzzlength");
int spore = rand(k + 9.1) < ch("../cover_sporophytes");
float len = base * fit01(rand(k), 0.5, 1.3) * (spore ? fit01(rand(k + 2.3), 3, 5) : 1);
vector d = normalize(normalize(v@N) + (vector(rand(set(k, 0.7, 0.2))) - 0.5) * (spore ? 0.35 : 0.8));
vector bow = (vector(rand(set(k, 1.1, 0.5))) - 0.5) * len * 0.2;
vector col = v@Cd;
float w = base * 0.12;
int pr;
if (spore) {
    vector seta = {0.42, 0.17, 0.08}, capsule = {0.33, 0.27, 0.1};
    int a = addpoint(0, @P);
    int b = addpoint(0, @P + d * len * 0.5 + bow);
    int c = addpoint(0, @P + d * len * 0.88 + bow * 1.4);
    int e = addpoint(0, @P + d * len + bow * 1.6);
    setpointattrib(0, "width", a, w * 0.45);
    setpointattrib(0, "width", b, w * 0.4);
    setpointattrib(0, "width", c, w * 1.9);
    setpointattrib(0, "width", e, w * 0.8);
    setpointattrib(0, "Cd", a, seta);
    setpointattrib(0, "Cd", b, seta * 1.1);
    setpointattrib(0, "Cd", c, capsule);
    setpointattrib(0, "Cd", e, capsule * 0.8);
    pr = addprim(0, "polyline", a, b, c, e);
} else {
    int a = addpoint(0, @P);
    int b = addpoint(0, @P + d * len * 0.5 + bow);
    int c = addpoint(0, @P + d * len);
    setpointattrib(0, "width", a, w);
    setpointattrib(0, "width", b, w * 0.7);
    setpointattrib(0, "width", c, w * 0.25);
    setpointattrib(0, "Cd", a, col * 0.8);
    setpointattrib(0, "Cd", b, col * 1.1);
    setpointattrib(0, "Cd", c, col * 1.35);
    pr = addprim(0, "polyline", a, b, c);
}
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
    Branching (staghorn) and Sea Fan grow by space colonization: attractors mark the free room (a
    dome, a flat half disc), each branch tip grows toward the attractors nearest to it and uses them
    up, so branches spread out and never crowd. Branching colonies thicken with distance from their
    tips, carry small leaning cups (radial corallites) and an open cup at each tip; sea fan
    branches thicken by the pipe model and fuse where they meet, into a net. Brain coral's valleys
    are a Turing pattern (Young's activator-inhibitor model) grown on the dome, with septa across
    them. Tubes bud from one another, hollow, with thin flared rims. Branches are meshed as one
    surface (VDB); __Mesh Detail__ is its voxel size. `f@t` runs from base to top, `f@tip` is 1 at
    the growing tips.

Plant:
    Grass Tuft: tillers from a crown, each with blades in one plane (distichous); every blade
    arches under its own weight (an elastica: curvature = bending moment / stiffness), dries from
    the tip; seed heads nod on culms taller than the leaves. Leafy Plant: leaves in a golden-angle
    spiral up the stem, older and larger below, each on a stalk, with teeth fed by pinnate veins,
    drooping under their weight. Shrub: branches grown by space colonization, thickened by the
    pipe model, leaves on the twigs. Seaweed: a holdfast, buoyant stipes leaning with the
    current, blades streaming from gas bladders with margins ruffled by extra growth. Polygons
    with UVs and `s@part` (`blade`, `leaf`, `stem`, `seed`, `frond`, `bladder`, `holdfast`).

Cover:
    A layer raised over the input where it faces up (slope band), placed by what the place is
    like: rays find how open the sky is (nothing under overhangs), neighbours tell hollows, rays
    upwind find shelter. Moss grows in colonies where it stays damp (shade, hollows, ledges), as
    cushions with shoots and spore capsules (fuzz). Lichen colonies spread over open, dry rock and
    stop where they meet (a dark line between them), with pale growing rims, cracked middles and
    rings where the middle died. Snow falls from the open sky, slides off slopes steeper than the
    slope band (its angle of repose), is scoured from windward faces and drifts in the lee; sand
    settles in hollows and the lee and carries wind ripples. Both are evened out along the
    surface, so they fill hollows and round off edges. Needs the first input. Sizes are in scene
    units; __Mesh Detail__ is the edge length the covered part is remeshed to.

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
    grown = "{ coral_style == 1 } { coral_style == 3 }"
    for t in _defaults([
        _style_menu("coral"),
        _float("coral_height", "Height", 1, 0.1, 2, hide="{ coral_style == 1 }"),
        _float("coral_width", "Width", 0.8, 0.1, 2, hide="{ coral_style == 3 }",
               help_text="Of the room it grows into, over its height (brain: its diameter)."),
        _float("coral_thickness", "Thickness", 0.04, 0.002, 0.2, hide="{ coral_style == 1 }",
               help_text="Branch radius at the base (tube: the tube's radius)."),
        _float("coral_taper", "Tip Thickness", 0.45, 0.05, 1, hide=grown, help_text="Tip radius over base radius."),
        _int("coral_attractors", "Branch Density", 400, 10, 8000, hide=grown,
             help_text="Attractors marking the room it grows into (space colonization)."),
        _float("coral_step", "Segment Length", 0.03, 0.003, 0.2, hide=grown, help_text="Growth step over its height."),
        _float("coral_reach", "Reach", 7, 2, 20, hide=grown, help_text="How far a branch senses free room, in segments."),
        _int("coral_iterations", "Growth Steps", 60, 1, 400, hide=grown),
        _float("coral_upward", "Upward", 0.5, 0, 2, hide="{ coral_style == 1 }"),
        _float("coral_wiggle", "Wiggle", 0.15, 0, 2, hide="{ coral_style == 1 }"),
        _float("coral_corallites", "Corallites", 0.7, 0, 2, hide="{ coral_style != 0 }",
               help_text="Small cups along the branches."),
        _float("coral_corallitesize", "Corallite Size", 0.35, 0.1, 1, hide="{ coral_style != 0 }",
               help_text="Over the tip radius."),
        _float("coral_links", "Net", 0.7, 0, 1, hide="{ coral_style != 2 }",
               help_text="How many branch tips fuse with a neighbour into a net."),
        _float("coral_curve", "Curve", 0.15, -1, 1, hide="{ coral_style != 2 }"),
        _int("coral_tubes", "Tubes", 7, 1, 40, hide="{ coral_style != 3 }"),
        _float("coral_wall", "Hollow", 0.8, 0.1, 0.95, hide="{ coral_style != 3 }",
               help_text="Inner radius over outer radius."),
        _float("coral_dome", "Dome Height", 0.6, 0.1, 1.5, hide="{ coral_style != 1 }"),
        _float("coral_meander", "Valley Spacing", 0.08, 0.02, 0.3, hide="{ coral_style != 1 }",
               help_text="Of the Turing pattern, over its width."),
        _float("coral_ridge", "Ridge Height", 0.35, 0, 1, hide="{ coral_style != 1 }"),
        _float("coral_septa", "Septa", 0.6, 0, 1, hide="{ coral_style != 1 }"),
        _float("coral_polyps", "Pores", 0, 0, 2, hide="{ coral_style == 0 } { coral_style == 1 }"),
        _float("coral_polypscale", "Pore Scale", 150, 5, 600, hide="{ coral_style == 0 } { coral_style == 1 }"),
        _float("coral_detail", "Mesh Detail", 0.004, 0.001, 0.05, hide="{ coral_style == 1 }",
               help_text="Voxel size (smaller = finer, slower)."),
        _color("coral_color_base", "Base Color", (0.5, 0.38, 0.28)),
        _color("coral_color_tip", "Tip Color", (0.9, 0.85, 0.75)),
    ], "branching"):
        f.addParmTemplate(t)
    return f


def _plant():
    f = hou.FolderParmTemplate("plant_folder", "Plant", folder_type=hou.folderType.Tabs)
    f.setConditional(hou.parmCondType.HideWhen, _hide_type(2))
    leafy = "{ plant_style == 0 } { plant_style == 3 }"
    for t in _defaults([
        _style_menu("plant"),
        _int("plant_count", "Count", 35, 1, 200,
             help_text="Tillers (grass), leaves (leafy plant), leaves per twig node (shrub), stipes (seaweed)."),
        _float("plant_height", "Height", 0.5, 0.05, 3),
        _float("plant_width", "Width", 0.012, 0.001, 0.3, help_text="Blade, leaf or frond width."),
        _float("plant_leafsize", "Leaf Length", 0.2, 0.01, 1, hide=leafy),
        _float("plant_bend", "Droop", 1.2, 0, 4,
               help_text="How far blades and leaves bend under their own weight (seaweed: how much it sways)."),
        _float("plant_spread", "Spread", 0.6, 0, 2, hide="{ plant_style == 1 }"),
        _float("plant_leafangle", "Leaf Angle", 50, 0, 120, hide=leafy, help_text="Degrees from straight up."),
        _float("plant_stem", "Stem Thickness", 0.007, 0.001, 0.1, hide=leafy),
        _float("plant_petiole", "Leaf Stalk", 0.35, 0, 1, hide=leafy, help_text="Petiole length over leaf length."),
        _float("plant_serration", "Serration", 0, 0, 1, hide=leafy, help_text="Teeth along the leaf margin."),
        _float("plant_veins", "Veins", 0, 0, 1, hide=leafy),
        _float("plant_ruffle", "Ruffle", 0, 0, 2, hide="{ plant_style == 0 }",
               help_text="Wavy margins (extra growth at the edge)."),
        _float("plant_dry", "Dry Tips", 0.4, 0, 1, hide="{ plant_style == 3 }"),
        _float("plant_heads", "Seed Heads", 0.3, 0, 1, hide="{ plant_style != 0 }"),
        _int("plant_attractors", "Branch Density", 700, 50, 5000, hide="{ plant_style != 2 }",
             help_text="Attractors filling the crown (space colonization)."),
        _int("plant_iterations", "Growth Steps", 60, 5, 200, hide="{ plant_style != 2 }"),
        _float("plant_current", "Current", 0.4, 0, 2, hide="{ plant_style != 3 }"),
        _float("plant_bladders", "Gas Bladders", 1, 0, 3, hide="{ plant_style != 3 }"),
        _int("plant_segments", "Segments", 10, 2, 60),
        _color("plant_color_base", "Base Color", (0.16, 0.26, 0.08)),
        _color("plant_color_tip", "Tip Color", (0.42, 0.55, 0.2)),
        _color("plant_color_stem", "Stem Color", (0.2, 0.3, 0.1), hide="{ plant_style == 0 }"),
    ], "grass"):
        f.addParmTemplate(t)
    return f


def _cover():
    f = hou.FolderParmTemplate("cover_folder", "Cover", folder_type=hou.folderType.Tabs)
    f.setConditional(hou.parmCondType.HideWhen, _hide_type(3))
    for t in _defaults([
        _style_menu("cover"),
        _float("cover_amount", "Coverage", 0.7, 0, 1,
               help_text="How far colonies have spread (moss, lichen), how much has not melted or blown off."),
        _float("cover_patchscale", "Patch Scale", 3, 0.05, 30,
               help_text="Colonies (moss, lichen) or patches (snow, sand) per unit."),
        _float("cover_thickness", "Thickness", 0.02, 0, 0.3, help_text="In scene units."),
        _float("cover_lumps", "Lumps", 0.5, 0, 1,
               help_text="Cushions (moss), lobed margins (lichen), drifts (snow), ripple height (sand)."),
        _float("cover_lumpscale", "Lump Scale", 12, 0.5, 300,
               help_text="Shoots (moss), cracks (lichen), drifts (snow), ripples (sand) per unit."),
        _float("cover_habitat", "Habitat", 0.8, 0, 1, hide="{ cover_style == 2 } { cover_style == 3 }",
               help_text="How strictly it keeps to its place: moss to damp shade and hollows, lichen to "
                         "open, dry surfaces."),
        _float("cover_wind", "Wind", 0.5, 0, 2, hide="{ cover_style == 0 } { cover_style == 1 }"),
        _float("cover_winddir", "Wind Direction", 0, 0, 360, hide="{ cover_style == 0 } { cover_style == 1 }",
               help_text="Degrees around the up axis, from +X toward +Z."),
        _float("cover_shelter", "Shelter Distance", 2, 0.05, 20,
               help_text="How far it looks for overhangs and obstacles (scene units)."),
        _float("cover_detail", "Mesh Detail", 0.02, 0.002, 0.2,
               help_text="Edge length the covered part is remeshed to (scene units; smaller = slower)."),
        _p(hou.ToggleParmTemplate, "cover_fuzz", "Fuzz", default_value=True, help="Short strands (curves) on top."),
        _p(hou.FloatParmTemplate, "cover_fuzzdensity", "Fuzz Density", 1, default_value=(1500,), min=0, max=20000,
           disable_when="{ cover_fuzz == 0 }", help="Strands per square unit."),
        _p(hou.FloatParmTemplate, "cover_fuzzlength", "Fuzz Length", 1, default_value=(0.008,), min=0, max=0.1,
           disable_when="{ cover_fuzz == 0 }"),
        _float("cover_sporophytes", "Spore Capsules", 0.06, 0, 0.5, hide="{ cover_style != 0 }",
               help_text="Share of the strands that are stalks with a capsule."),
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


def _colonize(sub, prefix, seeded, iterations):
    """A space colonization loop on seeded (nodes + attractors), run iterations times."""
    begin = sub.createNode("block_begin", prefix + "_grow")
    begin.parm("method").set("feedback")
    begin.setInput(0, seeded)
    attract = _wrangle(sub, prefix + "_attract", "point", SC_ATTRACT_VEX, begin)
    attract.parm("group").set("att")
    grow = _wrangle(sub, prefix + "_branch", "point", SC_GROW_VEX, attract)
    grow.parm("group").set("node")
    end = sub.createNode("block_end", prefix + "_grow_end")
    end.parm("itermethod").set("count")
    end.parm("method").set("feedback")
    end.parm("iterations").setExpression(iterations)
    end.parm("blockpath").set("../" + begin.name())
    end.parm("templatepath").set("../" + begin.name())
    begin.parm("blockpath").set("../" + end.name())
    end.setInput(0, grow)
    return end


def _coral_net(sub):
    seeded = _wrangle(sub, "coral_seed", "detail", CORAL_SEED_VEX)
    grown = _colonize(sub, "coral", seeded, 'if(ch("../coral_style") == 0 || ch("../coral_style") == 2, ch("../coral_iterations"), 1)')
    skeleton = _wrangle(sub, "coral_skeleton", "detail", CORAL_SKELETON_VEX, grown)
    volumes = []
    for keep in ("outer", "inner"):
        # The VDB's own group parameter is for a reference VDB, so split the particles first.
        split = _wrangle(sub, "coral_%s_points" % keep, "point",
                         'if (!inpointgroup(0, "%s", @ptnum)) removepoint(0, @ptnum);' % keep, skeleton)
        vdb = sub.createNode("vdbfromparticles", "coral_" + keep)
        vdb.setInput(0, split)
        vdb.parm("voxelsize").setExpression('ch("../coral_detail")')
        vdb.parm("minvoxelradius").set(0.5)
        volumes.append(vdb)
    hollow = sub.createNode("vdbcombine", "coral_hollow")
    hollow.parm("operation").set("sdfdifference")
    hollow.setInput(0, volumes[0])
    hollow.setInput(1, volumes[1])
    smooth = sub.createNode("vdbsmoothsdf", "coral_smooth")
    # Smoothing eats features under ~2 voxels: none for the thin sea fan.
    smooth.parm("iterations").setExpression('if(ch("../coral_style") == 2, 0, 1)')
    smooth.setInput(0, hollow)
    mesh = sub.createNode("convertvdb", "coral_mesh")
    mesh.parm("conversion").set("poly")
    mesh.parm("adaptivity").set(0.05)
    mesh.setInput(0, smooth)
    piece = _wrangle(sub, "coral_piece", "point", CORAL_PIECE_VEX, mesh, skeleton)

    cells = _wrangle(sub, "brain_cells", "detail", CORAL_COMMON + '''
for (int v = 0; v < max(chi("../variations"), 1); v++) addpoint(0, set(v * coral_pitch(), 0, 0));
''')
    sphere = sub.createNode("sphere", "brain_sphere")
    sphere.parm("type").set("poly")
    sphere.parm("freq").setExpression('clamp(int(3.8 / ch("../coral_meander")), 10, 120)')
    copy = sub.createNode("copytopoints::2.0", "brain_copies")
    copy.setInput(0, sphere)
    copy.setInput(1, cells)
    shape = _wrangle(sub, "brain_shape", "point", BRAIN_SHAPE_VEX, copy)
    begin = sub.createNode("block_begin", "brain_turing")
    begin.parm("method").set("feedback")
    begin.setInput(0, shape)
    turing = _wrangle(sub, "brain_activator_inhibitor", "point", BRAIN_TURING_VEX, begin)
    end = sub.createNode("block_end", "brain_turing_end")
    end.parm("itermethod").set("count")
    end.parm("method").set("feedback")
    end.parm("iterations").set(10)
    end.parm("blockpath").set("../brain_turing")
    end.parm("templatepath").set("../brain_turing")
    begin.parm("blockpath").set("../brain_turing_end")
    end.setInput(0, turing)
    blur = sub.createNode("attribblur", "brain_soften")
    blur.parm("attributes").set("u")
    blur.parm("iterations").set(2)
    blur.setInput(0, end)
    brain = _wrangle(sub, "brain_relief", "point", BRAIN_FINISH_VEX, _normal(sub, "brain_normal", blur))

    style = _switch(sub, "coral_style", 'ch("../coral_style") == 1', [piece, brain])
    seat = _wrangle(sub, "coral_seat", "detail", SEAT_VEX, style)
    finish = _wrangle(sub, "coral_finish", "point", CORAL_FINISH_VEX, _normal(sub, "coral_normal", seat))
    clean = sub.createNode("attribdelete", "coral_clean")
    clean.parm("ptdel").set("u")
    clean.setInput(0, _normal(sub, "coral_normal2", finish))
    uv = sub.createNode("uvunwrap", "coral_uv")
    uv.setInput(0, clean)
    return uv


def _plant_net(sub):
    seeded = _wrangle(sub, "plant_seed", "detail", PLANT_SEED_VEX)
    grown = _colonize(sub, "plant", seeded, 'if(ch("../plant_style") == 2, ch("../plant_iterations"), 1)')
    plant = _wrangle(sub, "plant_make", "detail", PLANT_VEX, grown)
    clean = sub.createNode("attribdelete", "plant_clean")
    clean.parm("ptdel").set("target parent dir lead")
    clean.parm("dtldel").set("sc_*")
    clean.setInput(0, plant)
    return _normal(sub, "plant_normal", clean)


def _cover_net(sub, grow, host):
    pre = _wrangle(sub, "cover_pre", "point", COVER_PRE_VEX, grow)
    keep = _wrangle(sub, "cover_keep", "primitive", COVER_KEEP_VEX, pre)
    remesh = sub.createNode("remesh::2.0", "cover_remesh")
    remesh.parm("targetsize").setExpression('ch("../cover_detail")')
    remesh.setInput(0, keep)
    normal = _normal(sub, "cover_normal", remesh)
    env = _wrangle(sub, "cover_place", "point", COVER_ENV_VEX, normal, host)
    shape = _wrangle(sub, "cover_shape", "point", COVER_SHAPE_VEX, env, keep)
    # Snow and sand: the depth evened out along the surface (fills hollows, rounds off edges).
    fill = sub.createNode("attribblur", "cover_settle")
    fill.parm("attributes").set("__fill __a0 __inner")
    fill.parm("iterations").setExpression('if(ch("../cover_style") == 2, 16, if(ch("../cover_style") == 3, 24, 1))')
    fill.setInput(0, shape)
    raised = _wrangle(sub, "cover_raise", "point", COVER_FINISH_VEX, fill)
    trim = _wrangle(sub, "cover_trim", "primitive", COVER_TRIM_VEX, raised)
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

    specimens = _switch(sub, "specimen", 'clamp(ch("../type"), 0, 2)',
                        [_rock_net(sub), _coral_net(sub), _plant_net(sub)])
    prims = _wrangle(sub, "variant_prims", "primitive", SPECIMEN_PRIMS_VEX, specimens)
    # Pack each variation once, then copy the packed pieces: packing in Copy to Points instead
    # took a minute for a million-polygon coral.
    pack = sub.createNode("pack", "pack_variants")
    pack.setInput(0, prims)
    pack.parm("packbyname").set(1)
    pack.parm("nameattribute").set("__piece")
    pack.parm("packedfragments").set(0)
    pack.parm("transfer_attributes").set("variant")
    pack.parm("pivot").set("origin")   # each packed piece's point sits where it grows
    copy = sub.createNode("copytopoints::2.0", "copy")
    copy.setInput(0, pack)
    copy.setInput(1, place)
    copy.parm("useidattrib").set(1)
    copy.parm("idattrib").set("variant")
    copy.parm("pivot").set("origin")
    tag = _wrangle(sub, "tag", "primitive", TAG_VEX, copy)
    unpacked = sub.createNode("attribdelete", "unpacked_clean")
    unpacked.parm("primdel").set("__piece")
    unpacked.setInput(0, _unpack(sub, "unpack", tag))
    pieces = _switch(sub, "pack", 'ch("../pack")', [unpacked, tag])

    cover = _wrangle(sub, "cover_tag", "primitive", TAG_VEX, _cover_net(sub, grow, host))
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
