"""Builds the Hassan Tree SOPs for trees made with the SideFX Labs tree tools:

    otls/hassan_tree_skeleton.hda  "Hassan Tree Skeleton" (hassan::tree_skeleton)
    otls/hassan_tree_deform.hda    "Hassan Tree Deform"   (hassan::tree_deform)
    otls/hassan_tree_growth.hda    "Hassan Tree Growth"   (hassan::tree_growth)
    otls/hassan_tree_wind.hda      "Hassan Tree Wind"     (hassan::tree_wind)
    otls/hassan_tree_weight.hda    "Hassan Tree Weight"   (hassan::tree_weight)
    otls/hassan_tree_break.hda     "Hassan Tree Break"    (hassan::tree_break)
    otls/hassan_tree_season.hda    "Hassan Tree Season"   (hassan::tree_season)
    otls/hassan_tree_prune.hda     "Hassan Tree Prune"    (hassan::tree_prune)
    otls/hassan_tree_roots.hda     "Hassan Tree Roots"    (hassan::tree_roots)
    otls/hassan_forest_wind.hda    "Hassan Forest Wind"   (hassan::forest_wind)
    otls/hassan_tree_export.hda    "Hassan Tree Export"   (hassan::tree_export)

    hython tools/build_hassan_tree.py

Run it with Houdini 20.5. Tree Skeleton turns a Labs tree's curves into a KineFX skeleton (a chain
of joints along each branch, each branch's first joint parented to the joint it grows from). Tree
Deform moves a Labs tree's mesh with that skeleton once its joints are moved (Rig Pose, a Rig
Wrangle, Vellum, ...): every point follows the joints of its own branch, leaves and packed pieces
stay rigid. Tree Growth grows the tree: branches lengthen from their tips and sprout when their
parent has grown past them, wood thickens by the pipe model, leaves unfold last. Tree Wind blows
wind through the tree by the beam and drag laws: every branch bends by the load above it over the
stiffness of its wood and sways at its own frequency, leaves flutter.
"""

import os
import shutil

import hou

from build_hassan_pipeline import OTLS, _asset, _button, _p

# Shared by the wrangles that read a skeleton on their second input, prepared by LINKS_VEX:
# i@__parent (the joint above), i@__next / i@__prev (the neighbours in the same branch).
FUNCS = r'''
// The level_path of the branch a Labs branch grows from ("a//b//" -> "a//").
string parent_path(string path) {
    string parts[] = split(path, "/");
    string out = "";
    for (int i = 0; i < len(parts) - 1; i++)
        out += parts[i] + "//";
    return out;
}

// The first joint of the chain a point follows: its own branch's, or (for a branch without joints)
// the nearest ancestor's that has joints; failing both, the chain of the nearest joint.
int chain_first(int id; string path; vector pivot) {
    int f = findattribval(1, "point", "branchID", id);
    if (f >= 0)
        return f;
    string pp = path;
    while (pp != "") {
        pp = parent_path(pp);
        int cnt = findattribvalcount(1, "point", "level_path", pp);
        float best = 1e30;
        int bj = -1;
        for (int i = 0; i < cnt; i++) {
            int j = findattribval(1, "point", "level_path", pp, i);
            int jid = point(1, "branchID", j);
            if (jid < 0)
                continue;
            vector pj = point(1, "P", j);
            float d = distance2(pj, pivot);
            if (d < best) {
                best = d;
                bj = j;
            }
        }
        if (bj >= 0) {
            int bid = point(1, "branchID", bj);
            return findattribval(1, "point", "branchID", bid);
        }
    }
    int j = nearpoint(1, pivot);
    if (j < 0)
        return -1;
    int bid = point(1, "branchID", j);
    return bid < 0 ? j : findattribval(1, "point", "branchID", bid);
}

// The nearest place to q on the chain of joints starting at `first`: the segment's two joints
// and how far along it (0..1). Returns the distance.
float chain_nearest(int first; vector q; int j0, j1; float t) {
    j0 = first;
    j1 = first;
    t = 0;
    float best = 1e30;
    int a = first, guard = npoints(1);
    while (a >= 0 && guard-- > 0) {
        int b = point(1, "__next", a);
        if (b < 0 || b == a)
            break;
        vector pa = point(1, "P", a), pb = point(1, "P", b);
        vector ab = pb - pa;
        float u = clamp(dot(q - pa, ab) / max(dot(ab, ab), 1e-12), 0.0, 1.0);
        float d = distance2(q, pa + ab * u);
        if (d < best) {
            best = d;
            j0 = a;
            j1 = b;
            t = u;
        }
        a = b;
    }
    if (best >= 1e30) {
        vector pf = point(1, "P", first);
        return distance(q, pf);
    }
    return sqrt(best);
}

vector row(matrix3 m; int r) {
    return set(getcomp(m, r, 0), getcomp(m, r, 1), getcomp(m, r, 2));
}

// The rotation in a joint transform (which may carry scale, or be squashed flat by Tree Growth).
matrix3 ortho(matrix3 m) {
    vector y = row(m, 1), z = row(m, 2);
    if (length(z) < 1e-12)
        z = {0, 0, 1};
    z = normalize(z);
    if (length(y) < 1e-12)
        y = abs(z.y) < 0.9 ? {0, 1, 0} : {1, 0, 0};
    vector x = cross(y, z);
    if (length(x) < 1e-12)
        x = abs(z.x) < 0.9 ? {1, 0, 0} : {0, 1, 0};
    x = normalize(x);
    y = cross(z, x);
    return set(x, y, z);
}

// How a joint has turned from its rest frame (none for a joint squashed flat by Tree Growth).
matrix3 turned(matrix3 rest; matrix3 now) {
    if (abs(determinant(now)) < 1e-9)
        return ident();
    return transpose(ortho(rest)) * ortho(now);
}

matrix3 safe_invert(matrix3 m) {
    if (abs(determinant(m)) > 1e-18)
        return invert(m);
    return transpose(ortho(m));
}
'''

# ---------------------------------------------------------------------------------------------
# Tree Skeleton

CURVES_VEX = r'''
// Labs curves only: no leaves (their cards come through the Curve Output too), nothing too short.
string g = chs("../leaf_group");
int n = len(primpoints(0, @primnum));
if (n < 2 || (g != "" && inprimgroup(0, g, @primnum)))
    removeprim(0, @primnum, 1);
'''

SKELETON_VEX = FUNCS + r'''
// Input 1: the Labs curves, one open curve per branch with point radius, branchID,
// branch_level and level_path (the path of the branches it grows from).
float spacing = max(chf("../spacing"), 1e-4);
int limit = chi("../limit_levels"), maxlevel = chi("../max_level");

int nb = nprimitives(1);
int hasid = haspointattrib(1, "branchID"), haslevel = haspointattrib(1, "branch_level");
int haspath = haspointattrib(1, "level_path"), hasrad = haspointattrib(1, "radius");
setdetailattrib(0, "__err", (nb == 0 || !hasrad) ? 1 : 0);

matrix3 I3 = ident();
addpointattrib(0, "name", "");
addpointattrib(0, "transform", I3);
addpointattrib(0, "branchID", -1);
addpointattrib(0, "branch_level", 0);
addpointattrib(0, "level_path", "");
addpointattrib(0, "radius", 0.0);
addpointattrib(0, "branch_u", 0.0);

// Parents first: by branch level, then in the order the Labs nodes made them.
int lv[], keys[];
for (int i = 0; i < nb; i++) {
    int p0 = primpoint(1, i, 0);
    int l = 0;
    if (haslevel)
        l = point(1, "branch_level", p0);
    append(lv, l);
    append(keys, l * nb + i);
}
int order[] = argsort(keys);

// Several trunks share one root joint between their bases.
int trunks = 0;
vector base = 0;
for (int i = 0; i < nb; i++)
    if (lv[i] == 0) {
        vector p = point(1, "P", primpoint(1, i, 0));
        base += p;
        trunks++;
    }

vector jpos[];
matrix3 jframe[];
int root = -1;
if (trunks > 1) {
    root = addpoint(0, base / trunks);
    setpointattrib(0, "name", root, "root");
    setpointattrib(0, "branch_level", root, -1);
    append(jpos, base / trunks);
    append(jframe, I3);
}

// The branches made so far: their path, level and joints (consecutive point numbers).
string bpath[];
int blevel[], bfirst[], bcount[];

foreach (int pr; order) {
    int l = lv[pr];
    if (limit && l > maxlevel)
        continue;
    int pts[] = primpoints(1, pr);
    int n = len(pts);
    float acc[];
    append(acc, 0.0);
    for (int k = 1; k < n; k++) {
        vector a = point(1, "P", pts[k - 1]), b = point(1, "P", pts[k]);
        append(acc, acc[k - 1] + distance(a, b));
    }
    float L = acc[n - 1];
    if (L <= 1e-6)
        continue;
    int id = pr;
    if (hasid)
        id = point(1, "branchID", pts[0]);
    string path = "";
    if (haspath)
        path = point(1, "level_path", pts[0]);

    // Joints evenly along the curve, at least two.
    int segs = max(1, int(rint(L / spacing)));
    vector jp[];
    float jr[];
    int seg = 0;
    for (int k = 0; k <= segs; k++) {
        float s = L * k / segs;
        while (seg < n - 2 && acc[seg + 1] < s)
            seg++;
        float f = clamp((s - acc[seg]) / max(acc[seg + 1] - acc[seg], 1e-9), 0.0, 1.0);
        vector a = point(1, "P", pts[seg]), b = point(1, "P", pts[seg + 1]);
        append(jp, lerp(a, b, f));
        float ra = 0, rb = 0;
        if (hasrad) {
            ra = point(1, "radius", pts[seg]);
            rb = point(1, "radius", pts[seg + 1]);
        }
        append(jr, lerp(ra, rb, f));
    }

    // The joint it grows from: the start of the nearest segment of the branch its level_path
    // names (or, failing that, of any branch made before it).
    int parent = l > 0 ? -1 : root;
    if (l > 0) {
        string pp = parent_path(path);
        for (int pass = 0; pass < 2 && parent < 0; pass++) {
            float best = 1e30;
            for (int c = 0; c < len(bpath); c++) {
                if (blevel[c] >= l || (pass == 0 && bpath[c] != pp))
                    continue;
                for (int q = bfirst[c]; q < bfirst[c] + bcount[c] - 1; q++) {
                    vector ab = jpos[q + 1] - jpos[q];
                    float u = clamp(dot(jp[0] - jpos[q], ab) / max(dot(ab, ab), 1e-12), 0.0, 1.0);
                    float d = distance2(jp[0], jpos[q] + ab * u);
                    if (d < best) {
                        best = d;
                        parent = q;
                    }
                }
            }
        }
        if (parent < 0)
            parent = root;
    }

    // Frames: +Z down the branch, carried on from the parent's frame without twist.
    vector z[];
    for (int k = 0; k <= segs; k++)
        append(z, normalize(k < segs ? jp[k + 1] - jp[k] : jp[k] - jp[k - 1]));
    matrix3 F;
    if (parent >= 0 && parent != root) {
        F = ortho(jframe[parent]);
        F = F * dihedral(row(F, 2), z[0]);
    } else {
        vector a = abs(z[0].x) < 0.9 ? {1, 0, 0} : {0, 0, 1};
        vector y = normalize(cross(z[0], a));
        F = set(cross(y, z[0]), y, z[0]);
    }

    int first = len(jpos);
    for (int k = 0; k <= segs; k++) {
        if (k > 0)
            F = F * dihedral(z[k - 1], z[k]);
        int pt = addpoint(0, jp[k]);
        append(jpos, jp[k]);
        append(jframe, F);
        setpointattrib(0, "name", pt, sprintf("b%d_%d", id, k));
        setpointattrib(0, "transform", pt, F);
        setpointattrib(0, "branchID", pt, id);
        setpointattrib(0, "branch_level", pt, l);
        setpointattrib(0, "level_path", pt, path);
        setpointattrib(0, "radius", pt, jr[k]);
        setpointattrib(0, "branch_u", pt, float(k) / segs);
        int from = k == 0 ? parent : pt - 1;
        if (from >= 0)
            addprim(0, "polyline", from, pt);
    }
    append(bpath, path);
    append(blevel, l);
    append(bfirst, first);
    append(bcount, segs + 1);
}
'''

# ---------------------------------------------------------------------------------------------
# Tree Deform (also inside Tree Growth)

LINKS_INIT_VEX = r'''
i@__parent = -1;
i@__next = -1;
i@__prev = -1;
i@__root = @ptnum;
i@__an = -1;
f@__au = 0;
'''

# Every polyline runs from parent to child; joints of one branch link as next / prev.
LINKS_VEX = r'''
int pts[] = primpoints(0, @primnum);
int hasid = haspointattrib(0, "branchID");
for (int i = 1; i < len(pts); i++) {
    int a = pts[i - 1], b = pts[i];
    setpointattrib(0, "__parent", b, a);
    int ia = point(0, "branchID", a), ib = point(0, "branchID", b);
    if (hasid && ia == ib) {
        setpointattrib(0, "__next", a, b);
        setpointattrib(0, "__prev", b, a);
    }
}
'''

# Parents before children (i[]@__order), whatever the point order; each joint's branch root
# (i@__root); where each branch root sits on the wood it grows from: between joint i@__parent and
# its next joint i@__an, f@__au along.
ORDER_VEX = r'''
int n = npoints(0);
int par[];
resize(par, n);
for (int i = 0; i < n; i++)
    par[i] = point(0, "__parent", i);
int byp[] = argsort(par);
int cstart[], ccount[];
resize(cstart, n);
resize(ccount, n);
for (int k = 0; k < n; k++) {
    int p = par[byp[k]];
    if (p >= 0) {
        if (ccount[p] == 0)
            cstart[p] = k;
        ccount[p]++;
    }
}
int order[];
for (int i = 0; i < n; i++)
    if (par[i] < 0)
        append(order, i);
for (int q = 0; q < len(order); q++) {
    int p = order[q];
    for (int k = 0; k < ccount[p]; k++)
        append(order, byp[cstart[p] + k]);
}
setdetailattrib(0, "__order", order);

int root[];
resize(root, n);
foreach (int j; order) {
    int pv = point(0, "__prev", j);
    root[j] = pv >= 0 ? root[pv] : j;
    setpointattrib(0, "__root", j, root[j]);
    int p = par[j];
    if (root[j] != j || p < 0)
        continue;
    int lp = point(0, "branch_level", p);
    int ip = point(0, "branchID", p), ij = point(0, "branchID", j);
    if (lp < 0 || ip == ij)
        continue;
    int q = point(0, "__next", p);
    if (q >= 0) {
        vector a = point(0, "P", j), pa = point(0, "P", p), pb = point(0, "P", q);
        vector ab = pb - pa;
        setpointattrib(0, "__an", j, q);
        setpointattrib(0, "__au", j, clamp(dot(a - pa, ab) / max(dot(ab, ab), 1e-12), 0.0, 1.0));
    }
}
'''

# Input 0: the joints as they are now (aimed), input 1: the rest skeleton with its links. In a
# KineFX hierarchy a branch hangs from the joint below where it grows out, so turning the joint
# above leaves it behind while the wood it grows from turns. Each branch (with all it carries)
# is moved on to follow that wood: its root put where the wood is (the two joints around it
# blended), turned as the wood there turns, its own pose kept on top.
ATTACH_VEX = FUNCS + r'''
int n = npoints(0);
int order[] = detail(1, "__order");
vector Gc[];
matrix3 Xc[], Rc[], Lc[];
vector cc[];
resize(Gc, n);
resize(Xc, n);
resize(Rc, n);
resize(Lc, n);
resize(cc, n);
foreach (int j; order) {
    int r = point(1, "__root", j);
    if (r == j) {
        matrix3 L = ident();
        vector c = 0;
        int p = point(1, "__parent", j), q = point(1, "__an", j);
        if (p >= 0 && q >= 0) {
            float u = point(1, "__au", j);
            vector a = point(1, "P", j);
            vector Prp = point(1, "P", p), Prq = point(1, "P", q);
            vector ap = (a - Prp) * Rc[p] + Gc[p];
            vector aq = (a - Prq) * Rc[q] + Gc[q];
            matrix3 Rb = qconvert(slerp(quaternion(Rc[p]), quaternion(Rc[q]), u));
            vector ab = lerp(ap, aq, u);
            // the root onto that wood, the branch turned by how the wood there turns
            // beyond the joint it hangs from
            matrix3 Xrp = point(1, "transform", p), Xp = point(0, "transform", p);
            vector Gr = point(0, "P", j);
            L = transpose(turned(Xrp, Xp)) * Rb;
            c = ab - Gr * L;
        }
        Lc[j] = L;
        cc[j] = c;
    } else {
        Lc[j] = Lc[r];
        cc[j] = cc[r];
    }
    if (haspointattrib(0, "broken")) {
        int b = point(0, "broken", j);
        if (b >= 0 && (b == j || point(0, "broken", r) != b)) {
            Lc[j] = ident();
            cc[j] = 0;
        }
    }
    vector G = point(0, "P", j);
    matrix3 X = point(0, "transform", j), Xr = point(1, "transform", j);
    Gc[j] = G * Lc[j] + cc[j];
    Xc[j] = X * Lc[j];
    Rc[j] = turned(Xr, Xc[j]);
}
for (int j = 0; j < n; j++) {
    setpointattrib(0, "P", j, Gc[j]);
    setpointattrib(0, "transform", j, Xc[j]);
}
'''

RIGID_VEX = r'''
// Leaves and packed pieces move as a whole, held where they attach. A piece is the rigid
// primitives joined by shared points; a point the wood shares (a leaf fused onto its twig)
// stays with the wood.
int uf_root(int par[]; int i) {
    int r = i;
    while (par[r] != r)
        r = par[r];
    while (par[i] != r) {
        int nx = par[i];
        par[i] = r;
        i = nx;
    }
    return r;
}

string g = chs("../leaf_group");
int np = npoints(0), npr = nprimitives(0);
int isr[];
resize(isr, npr);
for (int pr = 0; pr < npr; pr++) {
    string tn = primintrinsic(0, "typename", pr);
    isr[pr] = (g != "" && inprimgroup(0, g, pr)) || startswith(tn, "Packed");
}
int par[];
resize(par, np);
for (int i = 0; i < np; i++)
    par[i] = i;
for (int pr = 0; pr < npr; pr++) {
    if (!isr[pr])
        continue;
    int pts[] = primpoints(0, pr);
    int r0 = uf_root(par, pts[0]);
    foreach (int pt; pts) {
        int r = uf_root(par, pt);
        if (r != r0)
            par[r] = r0;
    }
}
for (int pt = 0; pt < np; pt++) {
    int prs[] = pointprims(0, pt);
    int rigid = len(prs) > 0;
    foreach (int pr; prs)
        if (!isr[pr])
            rigid = 0;
    setpointattrib(0, "__piece", pt, rigid ? uf_root(par, pt) : -1);
    if (rigid)
        setpointgroup(0, "__rigid", pt, 1);
}
'''

CHAIN_VEX = FUNCS + r'''
// Which chain of joints (input 1, the rest skeleton) each point follows.
int id = -999999;
if (haspointattrib(0, "branchID"))
    id = point(0, "branchID", @ptnum);
string path = point(0, "level_path", @ptnum);
vector pivot = @P;
if (haspointattrib(0, "pivot_pos"))
    pivot = point(0, "pivot_pos", @ptnum);
int first = findattribval(1, "point", "branchID", id);
int own = first >= 0;
if (!own)
    first = chain_first(id, path, pivot);
i@__first = first;
i@__own = own;
// A branch without joints moves as a whole with the branch it grows from, held at its base.
int rigid = inpointgroup(0, "__rigid", @ptnum) || !own;
i@__rigid = rigid;
v@__A = own ? @P : pivot;
f@__ld = 0;
if (rigid && own && first >= 0) {
    int a, b;
    float u;
    f@__ld = chain_nearest(first, @P, a, b, u);
}
'''

# A leaf is held at its point nearest its branch, and every point of the piece is bound like
# that point, so the piece can only turn and scale as a whole.
ANCHOR_VEX = r'''
int np = npoints(0);
int best[];
float bd[];
resize(best, np);
resize(bd, np);
for (int i = 0; i < np; i++) {
    best[i] = -1;
    bd[i] = 1e30;
}
for (int pt = 0; pt < np; pt++) {
    int pc = point(0, "__piece", pt);
    if (pc < 0)
        continue;
    int own = point(0, "__own", pt);
    float d = own ? point(0, "__ld", pt) : 1e20;
    if (best[pc] < 0 || d < bd[pc]) {
        best[pc] = pt;
        bd[pc] = d;
    }
}
for (int pt = 0; pt < np; pt++) {
    int pc = point(0, "__piece", pt);
    if (pc < 0)
        continue;
    int q = best[pc];
    int own = point(0, "__own", q), first = point(0, "__first", q);
    vector A = point(0, "__A", q);
    if (own)
        A = point(0, "P", q);
    setpointattrib(0, "__A", pt, A);
    setpointattrib(0, "__first", pt, first);
    setpointattrib(0, "__own", pt, own);
}
'''

BIND_VEX = FUNCS + r'''
// Each point in the frames of the two joints around it (input 1: the rest skeleton).
int first = i@__first;
i@__j0 = -1;
f@__w = 1;
if (first >= 0) {
    int j0, j1;
    float t;
    vector q = i@__rigid ? v@__A : @P;
    chain_nearest(first, q, j0, j1, t);
    matrix3 X0 = point(1, "transform", j0), X1 = point(1, "transform", j1);
    vector P0 = point(1, "P", j0), P1 = point(1, "P", j1);
    i@__j0 = j0;
    i@__j1 = j1;
    f@__t = t;
    v@__o0 = (q - P0) * safe_invert(X0);
    v@__o1 = (q - P1) * safe_invert(X1);
    if (i@__rigid) {
        vector4 qr = slerp(quaternion(ortho(X0)), quaternion(ortho(X1)), t);
        p@__qr = qr;
        v@__d = (@P - q) * transpose(qconvert(qr));
    } else {
        // A branch's collar, where it joins its parent, also follows the parent's wood there:
        // it hands over from the parent's surface to its own joints within a few parent radii,
        // so the joint never opens when the parent bends next to it.
        int p = point(1, "__parent", first);
        int pid = p >= 0 ? point(1, "branchID", p) : -1;
        int lp = p >= 0 ? point(1, "branch_level", p) : -1;
        if (p >= 0 && lp >= 0 && pid != point(1, "branchID", first)) {
            float rp = point(1, "radius", p);
            vector root = point(1, "P", first);
            float w = smooth(rp, 2.5 * rp, distance(lerp(P0, P1, t), root));
            if (w < 1) {
                int k0, k1;
                float u;
                int pfirst = findattribval(1, "point", "branchID", pid);
                chain_nearest(pfirst, @P, k0, k1, u);
                matrix3 Y0 = point(1, "transform", k0), Y1 = point(1, "transform", k1);
                vector Q0 = point(1, "P", k0), Q1 = point(1, "P", k1);
                f@__w = w;
                i@__k0 = k0;
                i@__k1 = k1;
                f@__u = u;
                v@__q0 = (@P - Q0) * safe_invert(Y0);
                v@__q1 = (@P - Q1) * safe_invert(Y1);
            }
        }
    }
}
'''

# Input 0: the joints as they are now, input 1: the rest skeleton with its links. A joint moved
# without its transform (Vellum, a wrangle that only sets P) first turns with the joint above it,
# then every joint turns to aim at its next joint again, so the wood bends instead of shearing;
# a turned transform (Rig Pose) already does.
AIM_VEX = FUNCS + r'''
int n = npoints(0);
int order[] = detail(1, "__order");
int hasx = haspointattrib(0, "transform");
matrix3 D[], Xo[];
resize(D, n);
resize(Xo, n);
foreach (int j; order) {
    matrix3 Xr = point(1, "transform", j);
    matrix3 X = Xr;
    if (hasx)
        X = point(0, "transform", j);
    int p = point(1, "__parent", j);
    matrix3 dx = X - Xr;
    float diff = 0;
    for (int r = 0; r < 3; r++)
        for (int c = 0; c < 3; c++)
            diff = max(diff, abs(getcomp(dx, r, c)));
    if (p >= 0 && diff < 1e-6)
        X = Xr * D[p];
    int nx = point(1, "__next", j), pv = point(1, "__prev", j);
    vector d = 0, dr = 0;
    vector P = point(0, "P", j), Pr = point(1, "P", j);
    if (nx >= 0) {
        vector pn = point(0, "P", nx), pnr = point(1, "P", nx);
        d = pn - P;
        dr = pnr - Pr;
    } else if (pv >= 0) {
        vector pp = point(0, "P", pv), ppr = point(1, "P", pv);
        d = P - pp;
        dr = Pr - ppr;
    }
    if (length(d) > 1e-7 && length(dr) > 1e-7 && abs(determinant(X)) > 1e-9) {
        // Where the transform now sends the bone's rest direction.
        vector aim = (normalize(dr) * transpose(ortho(Xr))) * ortho(X);
        X = X * dihedral(normalize(aim), normalize(d));
    }
    Xo[j] = X;
    D[j] = turned(Xr, X);
}
for (int j = 0; j < n; j++)
    setpointattrib(0, "transform", j, Xo[j]);
'''

DEFORM_VEX = FUNCS + r'''
// Input 1: the joints as they are now (aimed), input 2: the rest skeleton.
int j0 = i@__j0;
// Tree Break: points that stay with the tree follow the tree as it is without the break
int tg = 1, fly = -1;
if (npoints(3) > 0) {
    fly = point(0, "__fly", @ptnum);
    if (fly < 0)
        tg = 3;
    setpointattrib(0, "broken", @ptnum, fly);
    float bt = -1;
    if (fly >= 0)
        bt = point(tg, "break_time", fly);
    setpointattrib(0, "break_time", @ptnum, bt);
}
if (j0 >= 0) {
    int j1 = i@__j1;
    float t = f@__t;
    // Tree Growth's attributes, from the joints the point follows
    foreach (string an; {"birth", "age", "light", "dead", "stress"}) {
        if (haspointattrib(tg, an)) {
            float a0 = point(tg, an, j0), a1 = point(tg, an, j1);
            setpointattrib(0, an, @ptnum, lerp(a0, a1, t));
        }
    }
    vector G0 = point(tg, "P", j0), G1 = point(tg, "P", j1);
    matrix3 X0 = point(tg, "transform", j0), X1 = point(tg, "transform", j1);
    vector A = lerp(G0 + v@__o0 * X0, G1 + v@__o1 * X1, t);
    matrix3 Mn = ident();
    // a point of a broken piece that follows joints left standing moves with the piece's root
    if (fly >= 0 && (point(1, "broken", j0) != fly || point(1, "broken", j1) != fly)) {
        vector Gb = point(1, "P", fly), Gb0 = point(2, "P", fly);
        matrix3 Xb = point(1, "transform", fly), Xb0 = point(2, "transform", fly);
        matrix3 M = safe_invert(Xb0) * Xb;
        @P = Gb + (@P - Gb0) * M;
        if (abs(determinant(M)) > 1e-12)
            Mn = transpose(invert(M));
        if (i@__rigid)
            3@__R = M;
    } else if (i@__rigid) {
        float s0 = 1, s1 = 1;
        if (haspointattrib(tg, "attach_scale")) {
            s0 = point(tg, "attach_scale", j0);
            s1 = point(tg, "attach_scale", j1);
        }
        float ls = lerp(s0, s1, t);
        matrix3 Q = qconvert(slerp(quaternion(ortho(X0)), quaternion(ortho(X1)), t));
        matrix3 R = transpose(qconvert(p@__qr)) * Q;
        // Leaf flutter (Tree Wind): each piece twists on its own, faster in stronger wind.
        matrix3 F = ident();
        float fl = 0;
        if (hasdetailattrib(1, "wind_flutter"))
            fl = detail(1, "wind_flutter");
        if (fl > 0 && i@__piece >= 0) {
            int pc = i@__piece;
            float tw = detail(1, "wind_time"), uw = detail(1, "wind_speed");
            vector wd = detail(1, "wind_dir");
            float h = random(pc * 0.6180339 + 0.31);
            // vortex shedding off a card some 10 cm across (Strouhal 0.2), kept below 6 Hz
            float freq = clamp(0.2 * uw / 0.1, 0.5, 6.0) * (0.7 + 0.6 * h);
            float amp = fl * 0.3 * min(uw * uw / 64.0, 2.0);
            vector ax = normalize(cross(wd, {0, 1, 0}) + 0.8 * (vector(random(set(pc, 7.1, 1.3))) - 0.5));
            float ang = amp * (onoise(set(h * 91.7, tw * freq, pc * 0.013, 0.0)) +
                               0.5 * onoise(set(h * 53.3, tw * freq * 2.3, pc * 0.029, 3.0)));
            rotate(F, ang, ax);
        }
        @P = A + v@__d * Q * F * ls;
        Mn = R * F;
        3@__R = R * F * ls;
    } else {
        matrix3 Xr0 = point(2, "transform", j0), Xr1 = point(2, "transform", j1);
        matrix3 M = safe_invert(Xr0) * X0 * (1 - t) + safe_invert(Xr1) * X1 * t;
        float w = f@__w;
        // a falling piece leaves the wood it grew from behind
        if (fly >= 0 && w < 1 && (point(1, "broken", i@__k0) != fly || point(1, "broken", i@__k1) != fly))
            w = 1;
        if (w < 1) {
            // the collar: blended with where the parent's wood takes it
            int k0 = i@__k0, k1 = i@__k1;
            float u = f@__u;
            vector H0 = point(tg, "P", k0), H1 = point(tg, "P", k1);
            matrix3 Y0 = point(tg, "transform", k0), Y1 = point(tg, "transform", k1);
            matrix3 Yr0 = point(2, "transform", k0), Yr1 = point(2, "transform", k1);
            vector B = lerp(H0 + v@__q0 * Y0, H1 + v@__q1 * Y1, u);
            matrix3 Mp = safe_invert(Yr0) * Y0 * (1 - u) + safe_invert(Yr1) * Y1 * u;
            A = lerp(B, A, w);
            M = Mp * (1 - w) + M * w;
        }
        @P = A;
        if (abs(determinant(M)) > 1e-12)
            Mn = transpose(invert(M));
    }
    3@__Mn = Mn;
    if (haspointattrib(0, "N")) {
        vector n = point(0, "N", @ptnum);
        if (length(n) > 0)
            setpointattrib(0, "N", @ptnum, normalize(n * Mn));
    }
}
'''

VERTEX_N_VEX = r'''
if (hasvertexattrib(0, "N")) {
    matrix3 Mn = point(0, "__Mn", @ptnum);
    vector n = vertex(0, "N", @vtxnum);
    if (length(n) > 0)
        setvertexattrib(0, "N", -1, @vtxnum, normalize(n * Mn));
}
'''

PACKED_VEX = r'''
string tn = primintrinsic(0, "typename", @primnum);
if (startswith(tn, "Packed")) {
    matrix3 R = point(0, "__R", primpoint(0, @primnum, 0));
    matrix3 tf = primintrinsic(0, "transform", @primnum);
    setprimintrinsic(0, "transform", @primnum, tf * R);
}
'''

# Input 0: the mesh, 1: the rest skeleton, 2: the skeleton as it is now.
DEFORM_CHECK_VEX = r'''
int n = npoints(1);
i@__err = n == 0 ? 1 : (npoints(2) != n ? 2 : 0);
'''

# ---------------------------------------------------------------------------------------------
# Tree Growth

# Where two branches that do not grow from one another cross, the Labs mesh may share points
# between them (a polygon of one with a few points of the other). Each polygon belongs to the
# branch most of its points are on; a vertex on a point of a branch that is neither that branch
# nor one it grows from or carries is marked for that owner, so the point is split and each
# branch takes its own copy: they grow, sway and bend on their own.
OWNER_VEX = r'''
int pts[] = primpoints(0, @primnum);
int hasid = haspointattrib(0, "branchID");
int haspath = haspointattrib(0, "level_path"), haspiv = haspointattrib(0, "pivot_pos");
int n = len(pts);
int ids[];
resize(ids, n);
for (int k = 0; k < n; k++)
    ids[k] = hasid ? point(0, "branchID", pts[k]) : 0;
int best = 0, bestc = -1;
for (int k = 0; k < n; k++) {
    int c = 0;
    foreach (int x; ids)
        if (x == ids[k])
            c++;
    if (c > bestc) {
        bestc = c;
        best = k;
    }
}
int owner = n > 0 ? ids[best] : 0;
string opath = "";
vector opiv = 0;
if (n > 0) {
    if (haspath)
        opath = point(0, "level_path", pts[best]);
    if (haspiv)
        opiv = point(0, "pivot_pos", pts[best]);
}
for (int k = 0; k < n; k++) {
    string path = "";
    vector piv = 0;
    if (haspath)
        path = point(0, "level_path", pts[k]);
    if (haspiv)
        piv = point(0, "pivot_pos", pts[k]);
    int related = ids[k] == owner || (haspath && (startswith(path, opath) || startswith(opath, path)));
    int vtx = vertexindex(0, @primnum, k);
    setvertexattrib(0, "__vid", -1, vtx, related ? ids[k] : owner);
    setvertexattrib(0, "__vpath", -1, vtx, related ? path : opath);
    setvertexattrib(0, "__vpiv", -1, vtx, related ? piv : opiv);
}
'''

# After the split every point's vertices agree: the point takes their branch.
OWNER_POINT_VEX = r'''
int vs[] = pointvertices(0, @ptnum);
if (len(vs) > 0 && haspointattrib(0, "branchID")) {
    int id = vertex(0, "__vid", vs[0]);
    int was = point(0, "branchID", @ptnum);
    if (id != was) {
        setpointattrib(0, "branchID", @ptnum, id);
        if (haspointattrib(0, "level_path")) {
            string path = vertex(0, "__vpath", vs[0]);
            setpointattrib(0, "level_path", @ptnum, path);
        }
        if (haspointattrib(0, "pivot_pos")) {
            vector piv = vertex(0, "__vpiv", vs[0]);
            setpointattrib(0, "pivot_pos", @ptnum, piv);
        }
    }
}
'''

# Light from the sky at each of `pos` through the leaf (and wood) area `area` around them: the
# area is binned into cells, and each point looks up through a cone of cells above it (as in the
# shadow-propagation tree models); the area it sees, spread over each layer, is a leaf area index,
# and the light that gets through is exp(-0.5 LAI) (Beer-Lambert). Each layer is summed in one
# step from its prefix sums.
LIGHT_FUNCS = r'''
function float[] sky_light(vector pos[]; float area[]) {
    int n = len(pos);
    float out[];
    resize(out, n);
    vector lo = {1e30, 1e30, 1e30}, hi = {-1e30, -1e30, -1e30};
    for (int i = 0; i < n; i++) {
        lo = min(lo, pos[i]);
        hi = max(hi, pos[i]);
        out[i] = 1;
    }
    vector ext = hi - lo;
    float cell = max(max(ext.x, ext.y), ext.z) / 24.0;
    if (n == 0 || cell <= 1e-9)
        return out;
    int nx = int(ext.x / cell) + 1, ny = int(ext.y / cell) + 1, nz = int(ext.z / cell) + 1;
    int sx = nx + 1, sz = nz + 1;
    float grid[];
    resize(grid, nx * ny * nz);
    for (int i = 0; i < n; i++) {
        vector c = (pos[i] - lo) / cell;
        int ix = min(int(c.x), nx - 1), iy = min(int(c.y), ny - 1), iz = min(int(c.z), nz - 1);
        grid[(iy * nz + iz) * nx + ix] += area[i];
    }
    // prefix sums of each layer: ps[y][z + 1][x + 1] = sum over x' <= x, z' <= z
    float ps[];
    resize(ps, ny * sz * sx);
    for (int y = 0; y < ny; y++)
        for (int z = 0; z < nz; z++)
            for (int x = 0; x < nx; x++)
                ps[(y * sz + z + 1) * sx + x + 1] = grid[(y * nz + z) * nx + x]
                    + ps[(y * sz + z) * sx + x + 1] + ps[(y * sz + z + 1) * sx + x]
                    - ps[(y * sz + z) * sx + x];
    float ca = cell * cell;
    for (int i = 0; i < n; i++) {
        vector c = (pos[i] - lo) / cell;
        int ix = min(int(c.x), nx - 1), iy = min(int(c.y), ny - 1), iz = min(int(c.z), nz - 1);
        float lai = 0;
        for (int q = 1; iy + q < ny; q++) {
            int w = int(floor(q * 0.6));
            int x0 = max(ix - w, 0), x1 = min(ix + w, nx - 1);
            int z0 = max(iz - w, 0), z1 = min(iz + w, nz - 1);
            int y = iy + q;
            float sum = ps[(y * sz + z1 + 1) * sx + x1 + 1] - ps[(y * sz + z0) * sx + x1 + 1]
                      - ps[(y * sz + z1 + 1) * sx + x0] + ps[(y * sz + z0) * sx + x0];
            lai += sum / ((2 * w + 1) * (2 * w + 1) * ca);
        }
        out[i] = exp(-0.5 * lai);
    }
    return out;
}

// The area that shades on the finished tree: each joint's leaves and its segment of wood seen
// from the side.
function float[] shading_area(int geo; float la[]) {
    int n = npoints(geo);
    float a[];
    resize(a, n);
    for (int j = 0; j < n; j++) {
        int nx = point(geo, "__next", j);
        float r = point(geo, "radius", j);
        float l = 0;
        if (nx >= 0) {
            vector pa = point(geo, "P", j), pb = point(geo, "P", nx);
            l = distance(pa, pb);
        }
        a[j] = la[j] + 2 * r * l;
    }
    return a;
}
'''

# Input 0: the rest skeleton with its links. When each joint is reached, in tree time: a shoot
# lengthens at its own speed (thinner shoots slower, Apical Dominance), a branch starts from its
# bud once its parent's tip has passed it and the bud has waited (Bud Delay).
TIMING_VEX = LIGHT_FUNCS + r'''
int n = npoints(0);
float dom = chf("../dominance"), bud = chf("../bud_delay"), var = chf("../delay_variation");
int seed = chi("../seed");

int par[];
resize(par, n);
for (int i = 0; i < n; i++)
    par[i] = point(0, "__parent", i);
int order[] = detail(0, "__order");

// The trunk's length sets the time scale; the thickest base the speed scale.
float rmax = 1e-9, trunk = 0;
int trunks = 0;
for (int i = 0; i < n; i++) {
    float r = point(0, "radius", i);
    rmax = max(rmax, r);
    int l = point(0, "branch_level", i);
    float bu = point(0, "branch_u", i);
    int p = par[i];
    int ip = p >= 0 ? point(0, "branchID", p) : -2, ii = point(0, "branchID", i);
    if (l == 0 && p >= 0 && ip == ii) {
        vector a = point(0, "P", i), b = point(0, "P", p);
        trunk += distance(a, b);
    }
    if (l == 0 && bu == 0)
        trunks++;
}
trunk /= max(trunks, 1);

// Light on the finished tree: shaded shoots get fewer resources and grow slower (Light).
float infl = chf("../light_influence");
vector pos[];
float la[];
resize(pos, n);
resize(la, n);
for (int i = 0; i < n; i++) {
    pos[i] = point(0, "P", i);
    la[i] = point(0, "__leafA", i);
}
float lit[] = sky_light(pos, shading_area(0, la));

float birth[];
resize(birth, n);
foreach (int j; order) {
    int p = par[j];
    if (p < 0)
        continue;
    int lp = point(0, "branch_level", p), lj = point(0, "branch_level", j);
    if (lp < 0)
        continue;
    int bj = point(0, "branchID", j), bp = point(0, "branchID", p);
    vector a = point(0, "P", j), b = point(0, "P", p);
    float len = distance(a, b);
    // A shoot's speed comes from the radius at its base.
    int base = findattribval(0, "point", "branchID", bp);
    float rb = point(0, "radius", base);
    float speed = pow(max(rb / rmax, 1e-3), dom) * lerp(1.0, max(lit[p], 0.05), infl);
    birth[j] = birth[p] + len / speed;
    if (bj != bp && lj > 0) {
        float rr = rand(set(bj, seed, 7.31));
        birth[j] += bud * trunk * max(0.0, 1 + var * (2 * rr - 1));
    }
}
float T = 0;
for (int i = 0; i < n; i++) {
    setpointattrib(0, "__birth", i, birth[i]);
    T = max(T, birth[i]);
}

// How much shoot each joint carries once grown (the pipe model thickens wood by it).
float A[];
resize(A, n);
for (int q = len(order) - 1; q >= 0; q--) {
    int j = order[q], p = par[j];
    if (p >= 0) {
        vector a = point(0, "P", j), b = point(0, "P", p);
        A[p] += A[j] + distance(a, b);
    }
}
for (int i = 0; i < n; i++)
    setpointattrib(0, "__afinal", i, A[i]);
setdetailattrib(0, "__T", max(T, 1e-6));
setdetailattrib(0, "__trunk", max(trunk, 1e-6));
'''

# The radius at the tip of each joint's branch: the thinnest a young shoot is.
TIP_VEX = r'''
int c = findattribvalcount(0, "point", "branchID", i@branchID);
float rt = f@radius;
for (int i = 0; i < c; i++) {
    int q = findattribval(0, "point", "branchID", i@branchID, i);
    float r = point(0, "radius", q);
    rt = min(rt, r);
}
f@__rtip = rt;
'''

# The skeleton at the Growth time: joints not reached yet wait at the growing tip with no
# thickness (the tip is a cone), reached wood has the thickness the pipe model gives it for the
# shoots it carries by then, leaves and joint-less branches unfold after their joint is reached.
POSE_VEX = LIGHT_FUNCS + r'''
int n = npoints(0);
float T = detail(0, "__T"), trunk = detail(0, "__trunk");
float tau = chf("../leaf_unfold") * T;
float t = chf("../growth") * (T + tau);
float thick = chf("../thickening");
int order[] = detail(0, "__order");

vector G[];
resize(G, n);
foreach (int j; order) {
    int p = point(0, "__parent", j);
    vector Pj = point(0, "P", j);
    float bj = point(0, "__birth", j);
    if (p < 0 || t >= bj) {
        G[j] = Pj;
    } else {
        float bp = point(0, "__birth", p);
        vector Pp = point(0, "P", p);
        G[j] = t > bp ? lerp(Pp, Pj, (t - bp) / max(bj - bp, 1e-9)) : G[p];
    }
}

float A[];
resize(A, n);
for (int q = len(order) - 1; q >= 0; q--) {
    int j = order[q];
    int p = point(0, "__parent", j);
    if (p >= 0)
        A[p] += A[j] + distance(G[j], G[p]);
}

float eps = 1e-3 * trunk;
float start = smooth(0.0, 0.01 * T, t);
float rad[], asc[];
resize(rad, n);
resize(asc, n);
for (int j = 0; j < n; j++) {
    float bj = point(0, "__birth", j);
    float R = point(0, "radius", j), rtip = point(0, "__rtip", j), af = point(0, "__afinal", j);
    float s = 0;
    if (t >= bj) {
        float pipe = sqrt((A[j] + eps) / (af + eps));
        pipe = min(1.0, max(pipe, rtip / max(R, 1e-9)));
        s = lerp(1.0, pipe, thick) * start;
    }
    matrix3 S = ident();
    scale(S, set(s, s, 1));
    matrix3 X = point(0, "transform", j);
    setpointattrib(0, "P", j, G[j]);
    setpointattrib(0, "transform", j, S * X);
    setpointattrib(0, "radius", j, R * s);
    rad[j] = R * s;
    float unfold = t >= bj ? 1.0 : 0.0;
    if (tau > 0)
        unfold = smooth(0.0, 1.0, (t - bj) / tau);
    asc[j] = unfold * start;
    setpointattrib(0, "attach_scale", j, asc[j]);
    // when the joint is reached, as a Growth value, and how long ago
    float tb = bj / (T + tau);
    setpointattrib(0, "birth", j, tb);
    setpointattrib(0, "age", j, max(chf("../growth") - tb, 0.0));
}

// The light now, through the leaves and wood that are out by now, where they will stand (so the
// shade only deepens as the tree grows). A branch dies when even the best lit part of it and of
// all it carries has fallen too deep in the shade of the crown above (Self Pruning): it sheds its
// leaves and stays a bare snag, with everything that grows from it. The trunk never dies.
vector rp[];
float lav[];
resize(rp, n);
resize(lav, n);
for (int j = 0; j < n; j++) {
    rp[j] = point(0, "P", j);
    int nx = point(0, "__next", j);
    float l = 0;
    if (nx >= 0) {
        vector pn = point(0, "P", nx);
        l = distance(rp[j], pn);
    }
    lav[j] = point(0, "__leafA", j) * asc[j] * asc[j] + 2 * rad[j] * l;
}
float litn[] = sky_light(rp, lav);
float prune = chf("../self_pruning");
float best[], dead[];
resize(best, n);
resize(dead, n);
for (int j = 0; j < n; j++) {
    float bj = point(0, "__birth", j);
    best[j] = t >= bj ? litn[j] : 0.0;
}
// the best light over each joint and all above it, then over the whole branch from its root
for (int q = len(order) - 1; q >= 0; q--) {
    int j = order[q];
    int p = point(0, "__parent", j);
    if (p >= 0)
        best[p] = max(best[p], best[j]);
}
foreach (int j; order) {
    int r = point(0, "__root", j);
    int lv = point(0, "branch_level", j);
    float d = 0;
    if (prune > 0 && lv > 0 && t >= point(0, "__birth", r))
        d = 1 - smooth(0.6 * prune, prune, best[r]);
    int p = point(0, "__parent", r);
    if (p >= 0)
        d = max(d, dead[p]);
    dead[j] = d;
}
for (int j = 0; j < n; j++) {
    setpointattrib(0, "light", j, litn[j]);
    setpointattrib(0, "dead", j, dead[j]);
    if (dead[j] > 0)
        setpointattrib(0, "attach_scale", j, asc[j] * (1 - dead[j]));
}
'''

GROWTH_CHECK_VEX = r'''
i@__err = npoints(1) == 0 ? 1 : 0;
'''

# ---------------------------------------------------------------------------------------------
# Tree Wind

# Input 0 (and 1): the rest skeleton with its links, input 2: the mesh. The leaf area each joint
# carries: every leaf card's area goes to the two joints of its branch around it.
LEAF_AREA_VEX = FUNCS + r'''
addpointattrib(0, "__leafA", 0.0);
string g = chs("../leaf_group");
if (g != "" && npoints(2) > 0 && haspointattrib(2, "branchID")) {
    int haspath = haspointattrib(2, "level_path"), haspiv = haspointattrib(2, "pivot_pos");
    int prs[] = expandprimgroup(2, g);
    foreach (int pr; prs) {
        int pts[] = primpoints(2, pr);
        if (len(pts) < 3)
            continue;
        float a = primintrinsic(2, "measuredarea", pr);
        if (a <= 0)
            continue;
        int id = point(2, "branchID", pts[0]);
        string path = "";
        if (haspath)
            path = point(2, "level_path", pts[0]);
        vector c = primuv(2, "P", pr, {0.5, 0.5, 0});
        vector piv = c;
        if (haspiv)
            piv = point(2, "pivot_pos", pts[0]);
        int first = chain_first(id, path, piv);
        if (first < 0)
            continue;
        int j0, j1;
        float t;
        chain_nearest(first, c, j0, j1, t);
        setpointattrib(0, "__leafA", j0, a * (1 - t), "add");
        setpointattrib(0, "__leafA", j1, a * t, "add");
    }
}
'''

# Input 0: the rest skeleton with its links and leaf areas, input 1: the skeleton to blow on
# (Tree Growth's, or nothing for the rest pose). Wind on a tree, by the beam and drag laws:
#  - the wind is a mean flow growing with height (log profile, Speed at 10 m) carrying gusts with
#    it: turbulence of the Gust Size length scale, swept downwind at the wind speed (frozen
#    turbulence), so a gust runs through the crown;
#  - every segment feels drag on the flow across it (2 r L, Cd 1), every leaf card its area,
#    streamlining as the wind rises (Vogel exponent -0.7: leaves fold and roll up);
#  - each joint bends by the moment of everything above it over the stiffness of its wood,
#    E I with I = pi r^4 / 4: thin twigs bend far, the trunk a little; wood carrying leaves is at
#    least as thick as the pipe model asks; a branch bends at most until it lies along the wind;
#  - the bend does not follow the wind at once: each branch is a damped oscillator at the
#    cantilever's first frequency (0.56 sqrt(E I / m) / L^2, heavier with its crown), so the trunk
#    sways slowly and twigs quiver. The response is the convolution of the bend the wind asks for
#    with that oscillator, over the last seconds: nothing is simulated, any frame can be
#    evaluated on its own (scrub, render farm).
WIND_VEX = r'''
// How far the air has travelled from t0 to t1 (x, z: along its way; w: how far, taking at least
// 0.5 m/s), summed on a fixed grid of time so every frame adds up the same steps: animated Speed
// and Direction carry the gusts along the way the wind really blew.
function vector4 air_path(float t0; float t1) {
    float h = 0.1, sg = 1, a = t0, b = t1;
    if (b < a) {
        a = t1;
        b = t0;
        sg = -1;
    }
    vector4 s = {0, 0, 0, 0};
    float c = floor(a / h) * h;
    while (c < b) {
        float lo = max(c, a), hi = min(c + h, b);
        if (hi > lo) {
            float tm = 0.5 * (lo + hi);
            float u = chf("../speed", tm);
            float az = radians(chf("../direction", tm));
            s += set(u * cos(az), 0, -u * sin(az), max(u, 0.5)) * (hi - lo);
        }
        c += h;
    }
    return s * sg;
}

// A vector of the tree's own space turned a about Y into the world's (0 keeps +X, 90 to -Z).
function vector yaw_rot(vector v; float a) {
    return set(v.x * cos(a) + v.z * sin(a), v.y, -v.x * sin(a) + v.z * cos(a));
}

int n = npoints(0);
int order[] = detail(0, "__order");
int posed = npoints(1) == n;
int hasr = posed && haspointattrib(1, "radius");
int hass = posed && haspointattrib(1, "attach_scale");
float U = chf("../speed");
float az = radians(chf("../direction"));
vector dir = set(cos(az), 0, -sin(az));
float gust = chf("../gustiness");
float Lg = max(chf("../gust_size"), 1e-3);
float E = 1e9 * max(chf("../stiffness"), 1e-6);
float zeta = clamp(chf("../damping"), 0.01, 0.95);
int seed = chi("../seed");
vector off = set(seed * 17.31, seed * 5.71, seed * 11.13);
// Where the tree stands and how it is turned (Forest Wind): the gusts are those of the world
// there, the wind turned into the tree's own space.
vector woff = {0, 0, 0};
float wyaw = 0, wsc = 1;
if (hasdetailattrib(0, "__woff")) {
    woff = detail(0, "__woff");
    wyaw = radians(detail(0, "__wyaw"));
    wsc = detail(0, "__wscale");
}
dir = yaw_rot(dir, -wyaw);
float now = @Time;
float rho = 1.225, rhow = 750.0;
int hascol = npoints(2) > 0 || nprimitives(2) > 0;
float margin = chf("../collision_margin");

vector G[];
matrix3 X[];
float R[], S[], La[], L[], f[];
vector B[];
resize(G, n); resize(X, n); resize(R, n); resize(S, n); resize(La, n); resize(L, n);
resize(f, n); resize(B, n);
float ground = 1e30, rmax = 0;
for (int j = 0; j < n; j++) {
    G[j] = point(posed, "P", j);
    X[j] = point(posed, "transform", j);
    R[j] = point(0, "radius", j);
    if (hasr)
        R[j] = point(1, "radius", j);
    S[j] = 1;
    if (hass)
        S[j] = point(1, "attach_scale", j);
    La[j] = point(0, "__leafA", j) * S[j] * S[j];
    ground = min(ground, G[j].y);
    rmax = max(rmax, R[j]);
}
float rmin = 0.002 * max(rmax, 1e-6);
// Wood that carries leaves is at least as thick as the pipe model asks (wood cross-section in
// proportion to the leaf area it feeds, 3e-4 m2 per m2 of leaf): real shoots are, a mesh may
// draw them thinner.
float Labove[];
resize(Labove, n);
for (int i = n - 1; i >= 0; i--) {
    int j = order[i];
    Labove[j] += La[j];
    int pj = point(0, "__parent", j);
    if (pj >= 0)
        Labove[pj] += Labove[j];
}
float R0[] = R;
for (int j = 0; j < n; j++)
    R[j] = max(R[j], sqrt(3e-4 * Labove[j] / M_PI));
for (int j = 0; j < n; j++) {
    int nx = point(0, "__next", j);
    B[j] = {0, 1, 0};
    L[j] = 0;
    if (nx >= 0) {
        vector d = G[nx] - G[j];
        L[j] = length(d);
        if (L[j] > 1e-9)
            B[j] = d / L[j];
    }
}
// Each branch's first frequency, shared by its joints: a tapered cantilever loaded by its crown.
float blen[];
resize(blen, n);
for (int j = 0; j < n; j++)
    blen[point(0, "__root", j)] += L[j];
for (int j = 0; j < n; j++) {
    int r = point(0, "__root", j);
    float rb = max(R[r], rmin), lb = max(blen[r], 1e-3);
    float fb = 0.56 * 0.5 * sqrt(E / rhow) * rb / (lb * lb) * 0.45;
    f[j] = clamp(fb, 0.12, 4.0);
}

// The bend each joint is asked for at the times before now, convolved as it goes.
int K = 64;
float a = 1.0 / 40.0, b = (6.0 - a * (K - 1)) / ((K - 1) * (K - 1));
vector th[];
float wsum[];
resize(th, n);
resize(wsum, n);
float zref = 10.0, z0 = 0.3;
float lref = log(zref / z0 + 1);
vector4 D = air_path(0, now);
float tprev = now;
for (int k = 0; k < K; k++) {
    float tau = a * k + b * k * k;
    float dtau = a + b * (2 * k + 1);
    float tk = now - tau;
    D -= air_path(tk, tprev);
    tprev = tk;
    float Uk = chf("../speed", tk);
    float azk = radians(chf("../direction", tk));
    vector dirk = set(cos(azk), 0, -sin(azk));
    vector Dk = set(D.x, D.y, D.z);
    vector SF[], SM[];
    resize(SF, n);
    resize(SM, n);
    for (int j = 0; j < n; j++) {
        float z = max(G[j].y - ground, 0.0);
        float prof = log(z / z0 + 1) / lref;
        float uz = Uk * prof;
        vector p = (yaw_rot(G[j] * wsc, wyaw) + woff - Dk * prof) / Lg + off;
        vector4 q = set(p.x, p.y, p.z, D.w * prof / Lg * 0.3);
        vector nz = vector(onoise(q)) + 0.5 * vector(onoise(q * 2.03 + {5.2, 1.3, 7.7, 2.9}));
        nz.y *= 0.5;
        vector u = yaw_rot(dirk * uz + nz * (uz * gust * 1.6), -wyaw);
        vector up = u - B[j] * dot(u, B[j]);
        float wa = 2 * max(R[j], rmin) * L[j];
        vector Fw = 0.5 * rho * 1.0 * wa * length(up) * up;
        float um = length(u);
        float vog = um > 2.0 ? pow(um / 2.0, -0.7) : 1.0;
        vector Fl = 0.5 * rho * 0.4 * La[j] * vog * um * u;
        vector mid = G[j] + B[j] * (0.5 * L[j]);
        SF[j] = Fw + Fl;
        SM[j] = cross(mid, Fw) + cross(G[j], Fl);
    }
    for (int i = n - 1; i >= 0; i--) {
        int j = order[i];
        int pj = point(0, "__parent", j);
        if (pj >= 0) {
            SF[pj] += SF[j];
            SM[pj] += SM[j];
        }
    }
    for (int j = 0; j < n; j++) {
        if (L[j] <= 1e-9)
            continue;
        vector tq = SM[j] - cross(G[j], SF[j]);
        tq -= B[j] * dot(tq, B[j]);
        float r = max(R[j], rmin);
        float I = M_PI * r * r * r * r / 4;
        vector want = tq * L[j] / (E * I);
        float w = 2 * M_PI * f[j];
        float wd = w * sqrt(1 - zeta * zeta);
        float h = w * w / wd * exp(-zeta * w * tau) * sin(wd * tau) * dtau;
        th[j] += want * h;
        wsum[j] += h;
    }
}

// Every joint turns its segment and all above it; the turns add up from the root out. A branch
// can bend at most until it lies along the wind (where the flow no longer pushes it across), so
// thin shoots stream downwind in a gale instead of folding over.
matrix3 C[];
vector N[];
float sig[];
resize(C, n);
resize(N, n);
resize(sig, n);
foreach (int j; order) {
    int pj = point(0, "__parent", j);
    vector t = wsum[j] > 1e-9 ? th[j] / wsum[j] : {0, 0, 0};
    matrix3 Cp = ident();
    if (pj >= 0)
        Cp = C[pj];
    vector wl = dir * transpose(Cp);
    float room = acos(clamp(dot(B[j], wl), -1.0, 1.0));
    float lim = min(0.6, 0.9 * room);
    float ang = length(t);
    if (ang > lim)
        t *= lim / ang;
    // the bending stress at the wood's surface: E r times the curvature
    if (L[j] > 1e-9)
        sig[j] = E * max(R[j], rmin) * length(t) / L[j] * 1e-6;
    matrix3 W = ident();
    if (length(t) > 1e-9)
        rotate(W, length(t), normalize(t));
    if (pj < 0) {
        N[j] = G[j];
        C[j] = W;
    } else {
        N[j] = N[pj] + (G[j] - G[pj]) * C[pj];
        C[j] = W * C[pj];
    }
    // A segment whose end would go into a collider turns back out of it (to Collision Margin
    // off its surface); all above it turns with it.
    int nx = point(0, "__next", j);
    for (int it = 0; hascol && nx >= 0 && it < 6; it++) {
        vector e = N[j] + (G[nx] - G[j]) * C[j];
        int hp;
        vector huv;
        xyzdist(2, e, hp, huv);
        if (hp < 0)
            break;
        vector hpos = primuv(2, "P", hp, huv);
        vector hn = prim_normal(2, hp, huv);
        float side = dot(e - hpos, hn);
        if (side >= margin)
            break;
        vector v = e - N[j];
        vector v2 = e + hn * (margin - side) - N[j];
        if (length(v2) <= 1e-9)
            break;
        C[j] = C[j] * dihedral(v, normalize(v2) * length(v));
    }
}
for (int j = 0; j < n; j++) {
    setpointattrib(0, "P", j, N[j]);
    setpointattrib(0, "transform", j, X[j] * C[j]);
    setpointattrib(0, "radius", j, R0[j]);
    float s0 = 0;
    if (posed && haspointattrib(1, "stress"))
        s0 = point(1, "stress", j);
    setpointattrib(0, "stress", j, s0 + sig[j]);
    if (hass)
        setpointattrib(0, "attach_scale", j, S[j]);
    if (posed)
        foreach (string an; {"birth", "age", "light", "dead"})
            if (haspointattrib(1, an)) {
                float v = point(1, an, j);
                setpointattrib(0, an, j, v);
            }
}
setdetailattrib(0, "wind_flutter", chf("../flutter"));
setdetailattrib(0, "wind_time", now);
setdetailattrib(0, "wind_speed", U);
setdetailattrib(0, "wind_dir", dir);
'''

# ---------------------------------------------------------------------------------------------
# Tree Weight

# Input 0: the rest skeleton with its links and leaf areas, input 1: the skeleton to load (Tree
# Growth's or Tree Wind's, or nothing for the rest pose). The tree under its own weight and snow,
# by the beam law: every joint bends by the moment of the weight above it (wood, leaves, the snow
# on their upper sides) over the stiffness of its wood, E I with I = pi r^4 / 4 (wood carrying
# leaves at least as thick as the pipe model asks). A branch that sags shortens its own lever, so
# the bend is worked out on the bent shape again a few times (large deflection), and no joint
# bends past hanging straight down.
WEIGHT_VEX = r'''
int n = npoints(0);
int order[] = detail(0, "__order");
int posed = npoints(1) == n;
int hasr = posed && haspointattrib(1, "radius");
int hass = posed && haspointattrib(1, "attach_scale");
float self = chf("../self_weight");
float E = 1e9 * max(chf("../stiffness"), 1e-6);
float rhow = chf("../wood_density");
float lma = chf("../leaf_mass");
float snow = chf("../snow_depth"), rhos = chf("../snow_density");
float gacc = 9.81;
vector down = {0, -1, 0};

vector G[], B[];
matrix3 X[];
float R[], Rs[], S[], La[], L[];
resize(G, n); resize(B, n); resize(X, n); resize(R, n); resize(Rs, n); resize(S, n);
resize(La, n); resize(L, n);
float rmax = 0;
for (int j = 0; j < n; j++) {
    G[j] = point(posed, "P", j);
    X[j] = point(posed, "transform", j);
    R[j] = point(0, "radius", j);
    if (hasr)
        R[j] = point(1, "radius", j);
    S[j] = 1;
    if (hass)
        S[j] = point(1, "attach_scale", j);
    La[j] = point(0, "__leafA", j) * S[j] * S[j];
    rmax = max(rmax, R[j]);
}
float rmin = 0.002 * max(rmax, 1e-6);
float Labove[];
resize(Labove, n);
for (int i = n - 1; i >= 0; i--) {
    int j = order[i];
    Labove[j] += La[j];
    int pj = point(0, "__parent", j);
    if (pj >= 0)
        Labove[pj] += Labove[j];
}
for (int j = 0; j < n; j++) {
    Rs[j] = max(max(R[j], rmin), sqrt(3e-4 * Labove[j] / M_PI));
    int nx = point(0, "__next", j);
    B[j] = {0, 1, 0};
    if (nx >= 0) {
        vector d = G[nx] - G[j];
        L[j] = length(d);
        if (L[j] > 1e-9)
            B[j] = d / L[j];
    }
}

vector N[], T[];
matrix3 C[];
resize(N, n); resize(T, n); resize(C, n);
for (int j = 0; j < n; j++) {
    N[j] = G[j];
    C[j] = ident();
}
for (int it = 0; it < 5; it++) {
    vector SF[], SM[], Tw[];
    resize(SF, n); resize(SM, n); resize(Tw, n);
    for (int j = 0; j < n; j++) {
        vector b = B[j] * C[j];
        // wood, and the snow lying on it (its width seen from above)
        float mw = self * rhow * M_PI * R[j] * R[j] * L[j];
        float aw = 2 * R[j] * L[j] * sqrt(max(1 - b.y * b.y, 0.0));
        float ml = self * lma * La[j];
        float al = 0.5 * La[j];
        vector Fw = down * (gacc * (mw + rhos * snow * aw));
        vector Fl = down * (gacc * (ml + rhos * snow * al));
        vector mid = N[j] + b * (0.5 * L[j]);
        SF[j] = Fw + Fl;
        SM[j] = cross(mid, Fw) + cross(N[j], Fl);
    }
    for (int i = n - 1; i >= 0; i--) {
        int j = order[i];
        int pj = point(0, "__parent", j);
        if (pj >= 0) {
            SF[pj] += SF[j];
            SM[pj] += SM[j];
        }
    }
    for (int j = 0; j < n; j++) {
        if (L[j] <= 1e-9)
            continue;
        vector b = B[j] * C[j];
        vector tq = SM[j] - cross(N[j], SF[j]);
        tq -= b * dot(tq, b);
        float I = M_PI * pow(Rs[j], 4) / 4;
        Tw[j] = tq * L[j] / (E * I);
    }
    foreach (int j; order) {
        int pj = point(0, "__parent", j);
        matrix3 Cp = ident();
        if (pj >= 0)
            Cp = C[pj];
        // the turn in the frame before the joints below turned
        vector tl = Tw[j] * transpose(Cp);
        T[j] = it == 0 ? tl : lerp(T[j], tl, 0.5);
        vector dl = down * transpose(Cp);
        float room = acos(clamp(dot(B[j], dl), -1.0, 1.0));
        float lim = min(1.2, 0.9 * room);
        float ang = length(T[j]);
        if (ang > lim)
            T[j] *= lim / ang;
        matrix3 W = ident();
        if (length(T[j]) > 1e-9)
            rotate(W, length(T[j]), normalize(T[j]));
        if (pj < 0) {
            N[j] = G[j];
            C[j] = W;
        } else {
            N[j] = N[pj] + (G[j] - G[pj]) * Cp;
            C[j] = W * Cp;
        }
    }
}
for (int j = 0; j < n; j++) {
    setpointattrib(0, "P", j, N[j]);
    setpointattrib(0, "transform", j, X[j] * C[j]);
    setpointattrib(0, "radius", j, R[j]);
    float s0 = 0;
    if (posed && haspointattrib(1, "stress"))
        s0 = point(1, "stress", j);
    float sg = L[j] > 1e-9 ? E * Rs[j] * length(T[j]) / L[j] * 1e-6 : 0.0;
    setpointattrib(0, "stress", j, s0 + sg);
    if (hass)
        setpointattrib(0, "attach_scale", j, S[j]);
    if (posed)
        foreach (string an; {"birth", "age", "light", "dead"})
            if (haspointattrib(1, an)) {
                float v = point(1, an, j);
                setpointattrib(0, an, j, v);
            }
}
'''

# Where snow lies on the loaded mesh, for shading: its depth on the sides that face up.
SNOW_VEX = r'''
float depth = chf("../snow_depth");
if (depth > 0) {
    vector n = {0, 1, 0};
    if (haspointattrib(0, "N"))
        n = normalize(v@N);
    f@snow = depth * clamp(n.y, 0.0, 1.0);
}
'''

# ---------------------------------------------------------------------------------------------
# Tree Break

# When each joint breaks (a Python SOP: input 0 the rest skeleton with its links, input 1 the
# skeleton blown on). That skeleton (the asset's third input, with `stress`) is cooked at every
# frame from Start Frame up to now, once: its stress and pose are kept in this node's cache, which
# is dropped when anything upstream changes (or with Reset Cache). A joint breaks at the first
# frame its stress passes the strength of its wood; what grows from it falls with it, unless it
# broke off on its own before.
BREAK_PY = """
import hashlib

import numpy as np

import hou

node = hou.pwd()
geo = node.geometry()
hda = node.parent()
n = geo.intrinsicValue("pointcount")


def upstream():
    for c in hda.inputConnections():
        if c.inputIndex() == 2 and c.inputNode() is not None:
            return c.inputNode(), c.outputIndex()
    return None, 0


def fingerprint():
    h = hashlib.md5()
    for nd in hda.inputAncestors():
        h.update(nd.path().encode())
        for p in nd.parms():
            ks = p.keyframes()
            if ks:
                for k in ks:
                    try:
                        v = k.expression() if k.isExpressionSet() else k.value()
                    except Exception:
                        v = None
                    h.update(repr((k.frame(), v)).encode())
            else:
                try:
                    h.update(repr(p.rawValue()).encode())
                except Exception:
                    pass
    return h.hexdigest()


def arrays(g):
    if g is None or g.intrinsicValue("pointcount") != n:
        return None
    st = np.zeros(n, np.float32)
    if g.findPointAttrib("stress") is not None:
        st = np.frombuffer(g.pointFloatAttribValuesAsString("stress"), np.float32).copy()
    P = np.frombuffer(g.pointFloatAttribValuesAsString("P"), np.float32).reshape(n, 3).copy()
    X = np.frombuffer(g.pointFloatAttribValuesAsString("transform"), np.float32).reshape(n, 9).copy()
    return st, P, X


def put(name, values, default):
    if geo.findPointAttrib(name) is None:
        geo.addAttrib(hou.attribType.Point, name, default)
    geo.setPointFloatAttribValuesFromString(name, np.ascontiguousarray(values, np.float32).tobytes())


src, out = upstream()
start = int(hda.evalParm("start_frame"))
F = int(np.floor(hou.frame() + 1e-4))
brk = np.full(n, -1, np.int64)
tbf = np.full(n, np.inf)
P0 = np.zeros((n, 3), np.float32)
P1 = np.zeros((n, 3), np.float32)
X0 = np.tile(np.eye(3, dtype=np.float32).ravel(), (n, 1))
X1 = X0.copy()
cur = arrays(src.geometry(out)) if src is not None and n else None
if cur is not None and F >= start:
    key = (src.sessionId(), out, start, n, fingerprint())
    cache = node.cachedUserData("break")
    if not cache or cache.get("key") != key:
        cache = {"key": key, "frames": {}}
    frames = cache["frames"]
    if F in frames and not np.allclose(frames[F][0], cur[0], atol=1e-4):
        cache = {"key": key, "frames": {}}
        frames = cache["frames"]
    node.setCachedUserData("break", cache)
    frames[F] = cur
    with hou.InterruptableOperation("Tree Break: the stress before this frame", open_interrupt_dialog=True) as op:
        for f in range(start - 1, F):
            if f not in frames:
                a = arrays(src.geometryAtFrame(f, out))
                frames[f] = a if a is not None else cur
                op.updateProgress((f - start + 1.0) / max(F - start + 1, 1))

    lev = np.zeros(n)
    if geo.findPointAttrib("branch_level") is not None:
        lev = np.array(geo.pointIntAttribValues("branch_level"))
    rng = np.random.RandomState(int(hda.evalParm("seed")))
    strength = hda.evalParm("strength") * (1 + hda.evalParm("strength_variation") * rng.uniform(-1, 1, n))
    dead = np.zeros(n)
    g = src.geometry(out)
    if g.findPointAttrib("dead") is not None:
        dead = np.array(g.pointFloatAttribValues("dead"))
    strength = strength * (1 - hda.evalParm("dead_weakening") * dead)
    strength[lev < hda.evalParm("min_level")] = np.inf
    S = np.stack([frames[f][0] for f in range(start, F + 1)])
    over = S > strength[None, :]
    hit = over.any(axis=0)
    tbf[hit] = start + over.argmax(axis=0)[hit]

    par = np.array(geo.pointIntAttribValues("__parent"))
    for j in geo.intListAttribValue("__order"):
        p = par[j]
        pb = brk[p] if p >= 0 else -1
        if pb >= 0 and tbf[j] >= tbf[pb]:
            brk[j] = pb
        elif tbf[j] <= F:
            brk[j] = j
    for j in np.nonzero(brk >= 0)[0]:
        f0 = int(tbf[brk[j]])
        P0[j], X0[j] = frames[f0][1][j], frames[f0][2][j]
        P1[j], X1[j] = frames[f0 - 1][1][j], frames[f0 - 1][2][j]

if geo.findPointAttrib("broken") is None:
    geo.addAttrib(hou.attribType.Point, "broken", -1)
geo.setPointIntAttribValuesFromString("broken", brk.astype(np.int32).tobytes())
tb = np.where(brk >= 0, (np.where(np.isfinite(tbf), tbf, 0)[np.maximum(brk, 0)] - 1) / hou.fps(), -1.0)
put("break_time", tb, -1.0)
put("__P0", P0, (0.0, 0.0, 0.0))
put("__P1", P1, (0.0, 0.0, 0.0))
put("__X0", X0, (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))
put("__X1", X1, (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))
if geo.findGlobalAttrib("__fps") is None:
    geo.addAttrib(hou.attribType.Global, "__fps", 24.0)
geo.setGlobalAttribValue("__fps", hou.fps())
"""

# The skeleton now: unbroken joints as blown on (input 1); a broken piece falls from where it was
# when it broke, with the speed and turn it had then, through air that slows it toward its
# falling speed and carries it downwind, until it hits the ground (the tree's lowest joint), where
# it tips over to lie flat.
FALL_VEX = FUNCS + r"""
function vector fall_pos(vector c0; vector v0; vector vt; float c; float t) {
    return c0 + vt * t + (v0 - vt) * (1 - exp(-c * t)) / c;
}
function matrix3 fall_rot(vector om; float c; float t) {
    vector th = om * (1 - exp(-c * t)) / c;
    float a = length(th);
    matrix3 R = ident();
    if (a > 1e-9)
        R = qconvert(quaternion(a, th / a));
    return R;
}

int n = npoints(0);
int posed = npoints(1) == n;
float now = @Time;
int fall = chi("../fall");
float c = max(chf("../air_drag"), 0.05);
float spin = chf("../tumble");
int seed = chi("../seed");
float fps = detail(0, "__fps");
vector g = {0, -9.81, 0};
vector w = {0, 0, 0};
if (posed && hasdetailattrib(1, "wind_speed")) {
    float ws = detail(1, "wind_speed");
    vector wd = detail(1, "wind_dir");
    w = 0.6 * ws * wd;
}
vector vt = g / c + w;

float ground = 1e30;
int brk[];
float m[];
resize(brk, n);
resize(m, n);
for (int j = 0; j < n; j++) {
    vector pr = point(0, "P", j);
    ground = min(ground, pr.y);
    brk[j] = point(0, "broken", j);
    // what a joint weighs: its wood and its leaves
    float r = point(0, "radius", j);
    int nx = point(0, "__next", j);
    float l = 0;
    if (nx >= 0) {
        vector pn = point(0, "P", nx);
        l = distance(pr, pn);
    }
    m[j] = 750 * M_PI * r * r * l + 0.15 * point(0, "__leafA", j) + 1e-6;
}
int ids[] = argsort(brk);

for (int j = 0; j < n; j++) {
    vector P = point(posed, "P", j);
    matrix3 X = point(posed, "transform", j);
    setpointattrib(0, "P", j, P);
    setpointattrib(0, "transform", j, X);
}

int at = 0;
while (at < n) {
    int r = brk[ids[at]];
    int e = at;
    while (e < n && brk[ids[e]] == r)
        e++;
    if (r >= 0) {
        vector c0 = 0, c1 = 0;
        float ms = 0;
        for (int i = at; i < e; i++) {
            int j = ids[i];
            vector p0 = point(0, "__P0", j), p1 = point(0, "__P1", j);
            c0 += p0 * m[j];
            c1 += p1 * m[j];
            ms += m[j];
        }
        c0 /= ms;
        c1 /= ms;
        vector v0 = (c0 - c1) * fps;
        matrix3 Xa = point(0, "__X0", r), Xb = point(0, "__X1", r);
        vector om = 0;
        if (abs(determinant(Xb)) > 1e-12) {
            vector4 q = quaternion(ortho(invert(Xb) * Xa));
            float ang = 2 * acos(clamp(q.w, -1.0, 1.0));
            vector ax = set(q.x, q.y, q.z);
            if (ang > M_PI)
                ang -= 2 * M_PI;
            if (length(ax) > 1e-9)
                om = normalize(ax) * ang * fps;
        }
        vector ra = vector(random(set(r, seed, 3.7))) * 2 - 1;
        if (length(ra) > 1e-6)
            om += normalize(ra) * spin * (0.5 + random(set(r, seed, 9.1)));
        float tt = fall ? max(now - point(0, "break_time", r), 0.0) : 0.0;

        // the lowest the piece comes at time t
        float low0 = 1e30;
        for (int i = at; i < e; i++) {
            vector p0 = point(0, "__P0", ids[i]);
            low0 = min(low0, p0.y);
        }
        float gr = min(ground, low0 - 1e-4);
        float tc = tt;
        float tp = 0;
        for (int k = 1; k <= 48 && tt > 0; k++) {
            float t = tt * k / 48.0;
            vector x = fall_pos(c0, v0, vt, c, t);
            matrix3 R = fall_rot(om, c, t);
            float low = 1e30;
            for (int i = at; i < e; i++) {
                vector p0 = point(0, "__P0", ids[i]);
                low = min(low, (x + (p0 - c0) * R).y);
            }
            if (low < gr) {
                float a = tp, b = t;
                for (int h = 0; h < 10; h++) {
                    float mid = 0.5 * (a + b);
                    vector xm = fall_pos(c0, v0, vt, c, mid);
                    matrix3 Rm = fall_rot(om, c, mid);
                    float lm = 1e30;
                    for (int i = at; i < e; i++) {
                        vector p0 = point(0, "__P0", ids[i]);
                        lm = min(lm, (xm + (p0 - c0) * Rm).y);
                    }
                    if (lm < gr)
                        b = mid;
                    else
                        a = mid;
                }
                tc = a;
                break;
            }
            tp = t;
        }
        vector x = fall_pos(c0, v0, vt, c, tc);
        matrix3 R = fall_rot(om, c, tc);
        // on the ground: it tips over about where it touched, until it lies flat
        matrix3 T = ident();
        vector pc = x;
        if (tc < tt) {
            float low = 1e30;
            for (int i = at; i < e; i++) {
                vector p0 = point(0, "__P0", ids[i]);
                vector q = x + (p0 - c0) * R;
                if (q.y < low) {
                    low = q.y;
                    pc = q;
                }
            }
            vector d = x - pc;
            vector flat = set(d.x, 0, d.z);
            if (length(d) > 1e-6 && length(flat) > 1e-6) {
                float s = smooth(0.0, 0.6, tt - tc);
                matrix3 Dm = dihedral(normalize(d), normalize(flat));
                vector4 qa = {0, 0, 0, 1};
                vector4 qb = quaternion(Dm);
                T = qconvert(slerp(qa, qb, s));
            }
        }
        float low = 1e30;
        for (int i = at; i < e; i++) {
            vector p0 = point(0, "__P0", ids[i]);
            vector q = pc + (x + (p0 - c0) * R - pc) * T;
            low = min(low, q.y);
        }
        vector lift = set(0, tc < tt ? max(gr - low, 0.0) : 0.0, 0);
        for (int i = at; i < e; i++) {
            int j = ids[i];
            vector p0 = point(0, "__P0", j);
            matrix3 X0 = point(0, "__X0", j);
            setpointattrib(0, "P", j, pc + (x + (p0 - c0) * R - pc) * T + lift);
            setpointattrib(0, "transform", j, X0 * R * T);
        }
    }
    at = e;
}
for (int j = 0; j < n; j++) {
    if (posed)
        foreach (string an; {"attach_scale", "birth", "age", "light", "dead", "stress"})
            if (haspointattrib(1, an)) {
                float v = point(1, an, j);
                setpointattrib(0, an, j, v);
            }
}
if (posed)
    foreach (string an; {"wind_flutter", "wind_time", "wind_speed"})
        if (hasdetailattrib(1, an)) {
            float v = detail(1, an);
            setdetailattrib(0, an, v);
        }
if (posed && hasdetailattrib(1, "wind_dir")) {
    vector wd = detail(1, "wind_dir");
    setdetailattrib(0, "wind_dir", wd);
}
"""

# The mesh breaks where its joints do: each point goes with the piece of the joint it follows,
# and a polygon goes with the piece most of its points go with (a ring across the break, half and
# half, stays with the tree); its other points split off.
FLY_POINT_VEX = r"""
int j0 = i@__j0;
int f = -1;
if (j0 >= 0)
    f = point(1, "broken", j0);
i@__fly = f;
"""

FLY_PRIM_VEX = r"""
int pts[] = primpoints(0, @primnum);
int fs[];
foreach (int p; pts) {
    int q = point(0, "__fly", p);
    append(fs, q);
}
int f = -1, best = 0;
foreach (int a; fs) {
    int c = 0;
    foreach (int b; fs)
        c += a == b;
    if (c > best || (c == best && a < f)) {
        best = c;
        f = a;
    }
}
for (int k = 0; k < len(pts); k++)
    setvertexattrib(0, "__fv", -1, vertexindex(0, @primnum, k), f);
"""

FLY_BACK_VEX = r"""
int vs[] = pointvertices(0, @ptnum);
if (len(vs) > 0)
    i@__fly = vertex(0, "__fv", vs[0]);
"""

BREAK_CHECK_VEX = r"""
int n = npoints(1);
i@__err = n == 0 ? 1 : (npoints(2) != n ? 2 : 0);
"""

# ---------------------------------------------------------------------------------------------
# Tree Prune

# Which joints go (input 0: the rest skeleton with its links, 1: the grown skeleton or nothing,
# 2: the cutter or nothing). A joint goes with the joint it grows from, or when a rule cuts it:
# above Max Level, a branch starting below Lift Crown, a branch picked by Thinning, a dead or
# shaded branch (Tree Growth's `dead` / `light`), a joint outside (or inside) the cutter, or a
# joint in the Cut Group.
PRUNE_VEX = r"""
int n = npoints(0);
int order[] = detail(0, "__order");
int maxl = chi("../max_level");
float lift = chf("../lift_crown");
float thin = chf("../thinning");
int thinl = chi("../thin_level");
int rmdead = chi("../remove_dead");
float minlight = chf("../min_light");
int seed = chi("../seed");
string grp = chs("../cut_group");
int grown = npoints(1) == n;
int hascut = nprimitives(2) > 0;
int inside = chi("../keep_inside");

float ground = 1e30;
for (int j = 0; j < n; j++) {
    vector p = point(0, "P", j);
    ground = min(ground, p.y);
}
// the best light over each joint and all that grows from it
float best[];
resize(best, n);
int haslight = grown && haspointattrib(1, "light");
for (int j = 0; j < n; j++)
    best[j] = haslight ? point(1, "light", j) : 1.0;
for (int q = len(order) - 1; q >= 0; q--) {
    int j = order[q];
    int p = point(0, "__parent", j);
    if (p >= 0)
        best[p] = max(best[p], best[j]);
}
int picked[];
resize(picked, n);
if (grp != "")
    foreach (int j; expandpointgroup(0, grp))
        picked[j] = 1;

int rm[];
resize(rm, n);
foreach (int j; order) {
    int p = point(0, "__parent", j);
    int r = point(0, "__root", j);
    int lv = point(0, "branch_level", j);
    vector pj = point(0, "P", j);
    int cut = picked[j] || lv > maxl;
    if (r == j && lv >= 1) {
        if (pj.y < ground + lift)
            cut = 1;
        if (lv >= thinl && rand(set(j, seed, 5.3)) < thin)
            cut = 1;
        if (grown && rmdead && haspointattrib(1, "dead") && point(1, "dead", j) > 0.5)
            cut = 1;
        if (minlight > 0 && best[j] < minlight)
            cut = 1;
    }
    if (hascut && lv >= 1) {
        int hp;
        vector huv;
        xyzdist(2, pj, hp, huv);
        if (hp >= 0) {
            vector hpos = primuv(2, "P", hp, huv);
            int isin = dot(pj - hpos, prim_normal(2, hp, huv)) < 0;
            if (isin != inside)
                cut = 1;
        }
    }
    rm[j] = cut || (p >= 0 && rm[p]);
    setpointattrib(0, "__cutc", j, rm[j] ? (p >= 0 && rm[p] ? -1 : j) : -1);
}
for (int j = 0; j < n; j++)
    setpointattrib(0, "__rm", j, rm[j]);
"""

# The mesh goes where its joints go, but for a stub of wood just past each cut (Stub Length
# beyond the wood a branch grows from); a polygon goes when most of its points do (a ring across
# the cut stays), and the wood points it shared with what stays mark the cut.
PRUNE_POINT_VEX = r"""
int j0 = i@__j0;
int r = 0;
if (j0 >= 0) {
    r = point(1, "__rm", j0);
    if (r && point(1, "__cutc", j0) == j0 && !inpointgroup(0, "__rigid", @ptnum)) {
        float stub = chf("../stub_length");
        int pc = point(1, "__parent", j0);
        if (point(1, "__root", j0) == j0 && pc >= 0)
            stub += point(1, "radius", pc);
        vector a = point(1, "P", j0), b = point(1, "P", i@__j1);
        if (f@__t * distance(a, b) < stub)
            r = 0;
    }
}
i@__rmp = r;
"""

PRUNE_PRIM_VEX = r"""
int pts[] = primpoints(0, @primnum);
int c = 0;
foreach (int p; pts)
    c += point(0, "__rmp", p);
int f = 2 * c > len(pts);
for (int k = 0; k < len(pts); k++)
    setvertexattrib(0, "__fv", -1, vertexindex(0, @primnum, k), f);
i@__rm = f;
"""

PRUNE_EDGE_POINT_VEX = r"""
int vs[] = pointvertices(0, @ptnum);
int a = 0, b = 0;
foreach (int v; vs) {
    int f = vertex(0, "__fv", v);
    a |= f == 0;
    b |= f == 1;
}
i@__cutb = a && b && !inpointgroup(0, "__rigid", @ptnum);
"""

PRUNE_REMOVE_VEX = r"""
if (i@__rm)
    removeprim(0, @primnum, 1);
"""

PRUNE_EDGES_VEX = r"""
for (int pr = 0; pr < nprimitives(0); pr++) {
    int pts[] = primpoints(0, pr);
    int m = len(pts);
    for (int k = 0; k < m; k++) {
        int a = pts[k], b = pts[(k + 1) % m];
        if (point(0, "__cutb", a) && point(0, "__cutb", b))
            setedgegroup(0, "__cut", a, b, 1);
    }
}
"""

# The joint at a cut stays (the stub follows it), what grew past it goes.
PRUNE_SKELETON_VEX = r"""
if (point(1, "__rm", @ptnum) && point(1, "__cutc", @ptnum) != @ptnum)
    removepoint(0, @ptnum, 1);
"""

PRUNE_CHECK_VEX = r"""
int n = npoints(1);
i@__err = n == 0 ? 1 : (npoints(2) > 0 && npoints(2) != n ? 2 : 0);
"""

# ---------------------------------------------------------------------------------------------
# Tree Export

# The binding as KineFX capture weights: Tree Deform moves a point of wood by its two joints
# (1 - t, t), and a collar point also by the two joints of the parent's wood there (1 - w of it):
# that is linear blend skinning, so the weights are exact. A leaf card follows the two joints of
# its anchor the same way (slerped in Tree Deform, blended here: the same for joints that turn
# alike, as neighbours do). A point bound to nothing follows the first joint.
EXPORT_CAPTURE_VEX = r"""
function void add_weight(int idx[]; float w[]; int j; float v) {
    if (j < 0 || v <= 1e-6)
        return;
    int k = find(idx, j);
    if (k >= 0)
        w[k] += v;
    else {
        append(idx, j);
        append(w, v);
    }
}

int idx[];
float w[];
int j0 = i@__j0;
if (j0 < 0) {
    int order[] = detail(1, "__order");
    add_weight(idx, w, order[0], 1);
} else {
    float t = f@__t, wb = i@__rigid ? 1.0 : f@__w;
    add_weight(idx, w, j0, wb * (1 - t));
    add_weight(idx, w, i@__j1, wb * t);
    if (wb < 1) {
        float u = f@__u;
        add_weight(idx, w, i@__k0, (1 - wb) * (1 - u));
        add_weight(idx, w, i@__k1, (1 - wb) * u);
    }
}
i[]@boneCapture_index = idx;
f[]@boneCapture_data = w;
"""

# The capture pose on the mesh: each joint's name and the inverse of its rest transform.
EXPORT_PCAPT_VEX = r"""
string paths[];
float data[];
for (int j = 0; j < npoints(1); j++) {
    append(paths, sprintf("joint%d", j));
    matrix3 X = point(1, "transform", j);
    vector P = point(1, "P", j);
    matrix m = matrix(X);
    translate(m, P);
    matrix mi = invert(m);
    matrix ms[] = array(mi);
    float f[] = serialize(ms);
    append(data, f);
    float region[] = {1, 1, 1, 1};
    append(data, region);
}
s[]@boneCapture_pCaptPath = paths;
f[]@boneCapture_pCaptData = data;
s@pCaptSkelRoot = "";
f@pCaptFrame = 0;
"""

# KineFX reads the capture pose as 20 floats a joint (the inverse rest transform, then the capture
# region): the attribute's tuple size says so, which VEX cannot set.
EXPORT_TUPLE_PY = """
node = hou.pwd()
geo = node.geometry()
data = geo.attribValue("boneCapture_pCaptData")
geo.findGlobalAttrib("boneCapture_pCaptData").destroy()
geo.addArrayAttrib(hou.attribType.Global, "boneCapture_pCaptData", hou.attribData.Float, 20)
geo.setGlobalAttribValue("boneCapture_pCaptData", data)
"""

# A KineFX skeleton from the tree's joints (input 1: the rest skeleton with its links): every joint
# named, joined to its parent by a two-point line.
EXPORT_SKELETON_VEX = r"""
for (int pr = nprimitives(0) - 1; pr >= 0; pr--)
    removeprim(0, pr, 0);
for (int j = 0; j < npoints(0); j++) {
    setpointattrib(0, "name", j, sprintf("joint%d", j));
    int p = point(1, "__parent", j);
    if (p >= 0)
        addprim(0, "polyline", p, j);
}
"""

# ---------------------------------------------------------------------------------------------
# Forest Wind

# Each tree point: how it is turned about Y (its orient, or a random turn), and its number.
FOREST_POINTS_VEX = r"""
float yaw = 0;
if (haspointattrib(0, "orient")) {
    vector x = qrotate(p@orient, {1, 0, 0});
    yaw = degrees(atan2(-x.z, x.x));
}
if (chi("../random_yaw"))
    yaw = rand(@ptnum * 7.31 + chi("../seed") * 0.17 + 0.5) * 360;
f@__yaw = yaw;
// (Hassan Scatter leaves pscale 0 until it has a plant: no size counts as 1)
f@__scale = haspointattrib(0, "pscale") && f@pscale > 0 ? f@pscale : 1.0;
i@__id = @ptnum;
"""

# The tree of this pass stands at its point: the wind reads where (detail __woff, __wyaw).
FOREST_PLACE_VEX = r"""
vector p = point(1, "P", 0);
float yaw = point(1, "__yaw", 0), sc = point(1, "__scale", 0);
setdetailattrib(0, "__woff", p);
setdetailattrib(0, "__wyaw", yaw);
setdetailattrib(0, "__wscale", sc);
"""

FOREST_SKEL_VEX = r"""
setpointgroup(0, "__skel", @ptnum, 1);
"""

# Turned and moved to its point, numbered.
FOREST_MOVE_VEX = r"""
i@tree_id = point(1, "__id", 0);
"""

FOREST_CHECK_VEX = r"""
i@__err = npoints(1) == 0 ? 1 : (npoints(2) == 0 ? 2 : 0);
"""

# ---------------------------------------------------------------------------------------------
# Tree Roots

# The roots of a tree (a Python SOP on its skeleton), grown by space colonization (Runions et al.
# 2007) through soil: water and nutrients (the attraction points) are richest near the surface and
# thin out with depth and away from the tree; every root tip grows toward the points it is the
# nearest tip to, and a point is used up once a root reaches it, so roots spread out instead of
# crowding. Main roots leave the trunk's foot all around it; roots keep their way (Straightness),
# lean down a little (Gravitropism) and stay below the surface. Each root is as thick as the pipe
# model makes it (cross sections of what it feeds summed with exponent 2.5), the main roots as
# thick as the trunk can carry; near the trunk the thick roots heave up out of the ground (Flare).
ROOTS_PY = """
import numpy as np

import hou

node = hou.pwd()
geo = node.geometry()
hda = node.parent()


def ev(name):
    return hda.evalParm(name)


n_sk = geo.intrinsicValue("pointcount")
if n_sk:
    P = np.frombuffer(geo.pointFloatAttribValuesAsString("P"), np.float32).reshape(-1, 3).astype(float)
    R = np.ones(n_sk) * 0.1
    if geo.findPointAttrib("radius") is not None:
        R = np.frombuffer(geo.pointFloatAttribValuesAsString("radius"), np.float32).astype(float)
geo.clear()
if n_sk:
    ground = P[:, 1].min()
    low = P[:, 1] < ground + 0.05 * (P[:, 1].max() - ground) + 1e-6
    base = P[low].mean(axis=0)
    base[1] = ground
    r0 = max(R[low].max(), 1e-3)
    crown = max(np.hypot(P[:, 0] - base[0], P[:, 2] - base[2]).max(), 4 * r0)

    rng = np.random.RandomState(int(ev("seed")))
    spread = ev("spread") * crown
    depth = max(ev("depth"), 0.01)
    step = max(ev("segment_length"), 0.005)
    infl = ev("influence") * step
    kill = 2.0 * step
    grav = ev("gravitropism")
    straight = ev("straightness")
    count = int(ev("attractors"))

    # the soil: richer near the surface and the tree
    m = count * 4
    rho = spread * np.sqrt(rng.random_sample(m))
    keep = rng.random_sample(m) < np.exp(-rho / (0.45 * spread))
    rho = rho[keep][:count]
    th = rng.random_sample(len(rho)) * 2 * np.pi
    dz = np.minimum(-np.log(1 - rng.random_sample(len(rho))) * depth, 5 * depth) + 0.02
    rho = np.maximum(rho, r0 * 1.2)
    att = np.stack([base[0] + rho * np.cos(th), ground - dz, base[2] + rho * np.sin(th)], axis=1)
    if ev("tap_root"):
        k = max(count // 12, 10)
        tz = rng.random_sample(k) * ev("tap_depth")
        tr = rng.random_sample(k) * (r0 + 0.08 * tz)
        tt = rng.random_sample(k) * 2 * np.pi
        att = np.concatenate([att, np.stack([base[0] + tr * np.cos(tt), ground - 0.05 - tz,
                                             base[2] + tr * np.sin(tt)], axis=1)])

    pos, par, dirs, main = [], [], [], []

    def add(p, parent, d, mi):
        pos.append(np.asarray(p, float))
        par.append(parent)
        dirs.append(np.asarray(d, float) / max(np.linalg.norm(d), 1e-9))
        main.append(mi)
        return len(pos) - 1

    # main roots around the foot, a few steps out before they look for soil
    nm = int(ev("main_roots"))
    for k in range(nm):
        a = 2 * np.pi * (k + 0.35 * (rng.random_sample() - 0.5)) / max(nm, 1)
        d = np.array([np.cos(a), -0.25 - 0.2 * rng.random_sample(), np.sin(a)])
        i = add(base + np.array([0.5 * r0 * np.cos(a), -0.3 * r0, 0.5 * r0 * np.sin(a)]), -1, d, k)
        for s_ in range(3):
            i = add(pos[i] + step * dirs[i], i, dirs[i], k)
    if ev("tap_root"):
        i = add(base + np.array([0, -0.3 * r0, 0]), -1, [0, -1, 0], nm)
        for s_ in range(3):
            i = add(pos[i] + step * np.array([0, -1.0, 0]), i, [0, -1, 0], nm)

    A = len(att)
    alive = np.ones(A, bool)
    near = np.full(A, -1)
    nd = np.full(A, np.inf)

    def update(first):
        idx = np.arange(first, len(pos))
        if not len(idx):
            return
        live = np.nonzero(alive)[0]
        if not len(live):
            return
        Pn = np.array(pos[first:])
        d = np.linalg.norm(att[live][:, None, :] - Pn[None, :, :], axis=2)
        j = d.argmin(axis=1)
        dm = d[np.arange(len(live)), j]
        better = dm < nd[live]
        near[live[better]] = idx[j[better]]
        nd[live[better]] = dm[better]
        dead = live[d.min(axis=1) < kill]
        alive[dead] = False

    update(0)
    kids = {}
    with hou.InterruptableOperation("Tree Roots: growing", open_interrupt_dialog=True) as op:
        for it in range(int(ev("max_steps"))):
            act = alive & (nd < infl)
            if not act.any():
                break
            first = len(pos)
            src = near[act]
            u = att[act] - np.array(pos)[src]
            u /= np.maximum(np.linalg.norm(u, axis=1), 1e-9)[:, None]
            acc = {}
            for s_, v in zip(src, u):
                acc[s_] = acc.get(s_, 0) + v
            for i, v in acc.items():
                n = np.linalg.norm(v)
                if n < 1e-6 or kids.get(i, 0) >= 3:
                    continue
                d = v / n + straight * dirs[i] + grav * np.array([0, -1.0, 0])
                d /= max(np.linalg.norm(d), 1e-9)
                q = pos[i] + step * d
                if q[1] > ground - 0.02:
                    d[1] = min(d[1], -0.05)
                    d /= np.linalg.norm(d)
                    q = pos[i] + step * d
                kids[i] = kids.get(i, 0) + 1
                add(q, i, d, main[i])
            if len(pos) == first:
                break
            update(first)
            op.updateProgress(1 - alive.mean())

    N = len(pos)
    pos = np.array(pos)
    par = np.array(par)
    # roots bend smoothly: relax each node toward the middle of its parent and children
    nch = np.zeros(N)
    csum = np.zeros((N, 3))
    for i in range(N):
        if par[i] >= 0:
            nch[par[i]] += 1
    hasp = par >= 0
    for it_ in range(4):
        csum[:] = 0
        np.add.at(csum, par[hasp], pos[hasp])
        mid = np.where((nch > 0)[:, None], csum / np.maximum(nch, 1)[:, None], pos)
        tgt = 0.5 * (pos[np.maximum(par, 0)] + mid)
        move = hasp & (nch > 0)
        pos[move] += 0.5 * (tgt[move] - pos[move])
    # the pipe model, from the tips in
    gam = 2.5
    s2 = np.zeros(N)
    r = np.zeros(N)
    for i in range(N - 1, -1, -1):
        r[i] = s2[i] ** (1 / gam) if s2[i] > 0 else 1.0
        if par[i] >= 0:
            s2[par[i]] += r[i] ** gam
    roots_ = np.nonzero(par < 0)[0]
    r *= 0.45 * r0 / max(r[roots_].max(), 1e-9)
    # the flare: thick roots running just under the surface near the trunk rise out of it
    h = np.hypot(pos[:, 0] - base[0], pos[:, 2] - base[2])
    f = np.exp(-np.maximum(h - r0, 0) / (3 * r0))
    under = ground - pos[:, 1] - r
    w = f * np.clip(1 - under / (2 * r), 0, 1)
    up = ground - r + 2 * ev("flare") * r
    pos[:, 1] = np.where(up > pos[:, 1], pos[:, 1] + (up - pos[:, 1]) * w, pos[:, 1])

    # roots as curves: a root goes on through its thickest child, the others start anew
    ch = [[] for _ in range(N)]
    for i in range(1, N):
        if par[i] >= 0:
            ch[par[i]].append(i)
    chains = []
    todo = [(i, None) for i in roots_]
    while todo:
        i, start = todo.pop()
        c = [start] if start is not None else []
        while True:
            c.append(i)
            if not ch[i]:
                break
            cs = sorted(ch[i], key=lambda k: -r[k])
            for k in cs[1:]:
                todo.append((k, i))
            i = cs[0]
        if len(c) > (2 if start is not None else 1):
            chains.append(c)
    rmin = ev("min_radius")
    flat = [i for c in chains for i in c]
    pts = geo.createPoints([hou.Vector3(*pos[i]) for i in flat])
    k = 0
    polys = []
    for c in chains:
        polys.append(pts[k:k + len(c)])
        k += len(c)
    geo.createPolygons(polys, False)
    fl = np.array(flat)
    for name, vals in (("radius", r[fl]), ("pscale", np.maximum(r[fl], rmin)),
                       ("depth", np.maximum(ground - pos[fl, 1], 0))):
        geo.addAttrib(hou.attribType.Point, name, 0.0)
        geo.setPointFloatAttribValuesFromString(name, vals.astype(np.float32).tobytes())
    geo.addAttrib(hou.attribType.Point, "root_id", 0)
    geo.setPointIntAttribValuesFromString("root_id", np.array([main[i] for i in flat], np.int32).tobytes())
"""

ROOTS_CHECK_VEX = r"""
i@__err = npoints(1) == 0 ? 1 : 0;
"""

# ---------------------------------------------------------------------------------------------
# Tree Season

# Leaves and the wood they are fused to part: a point shared by a leaf and wood is split.
LEAF_SIDE_VEX = r"""
string g = chs("../leaf_group");
string tn = primintrinsic(0, "typename", @primnum);
int lf = (g != "" && inprimgroup(0, g, @primnum)) || startswith(tn, "Packed");
for (int k = 0; k < primvertexcount(0, @primnum); k++)
    setvertexattrib(0, "__lf", -1, vertexindex(0, @primnum, k), lf);
"""

# Autumn, leaf by leaf. Each leaf turns in its own time: the more exposed (Tree Growth's `light`,
# or high and outside in the crown) the earlier, with patches of the crown and single leaves out
# of step. As it turns, its chlorophyll breaks down and the yellow carotenoids it always had show;
# a leaf in the sun makes red anthocyanins on top (Red); then it browns and lets go. A fallen leaf
# drops at its own slow speed, swinging from side to side and rocking as it goes, carried by the
# wind, and lies flat where it lands. Nothing is simulated: when a leaf let go is found from the
# Autumn of the seconds before (it can be animated).
SEASON_VEX = r"""
int np = npoints(0);
float now = @Time;
float dt = 1.0 / 24.0;
int K = 1440;
float Ah[];
resize(Ah, K + 1);
for (int k = 0; k <= K; k++)
    Ah[k] = chf("../autumn", now - k * dt);
float A = Ah[0];
float order = chf("../order"), var = chf("../variation"), red = chf("../red");
float vfall = max(chf("../fall_speed"), 0.05), swing = chf("../swing");
float ws = chf("../wind_speed");
float waz = radians(chf("../wind_direction"));
vector wdir = set(cos(waz), 0, -sin(waz));
int seed = chi("../seed");
int setcd = chi("../set_color");
int keep = chi("../keep_fallen");
int haslight = haspointattrib(0, "light");
vector up = {0, 1, 0};

// the crown: its height, its axis and how far out it reaches; the ground under it
vector lo = {1e30, 1e30, 1e30}, hi = {-1e30, -1e30, -1e30};
for (int i = 0; i < np; i++) {
    vector p = point(0, "P", i);
    lo = min(lo, p);
    hi = max(hi, p);
}
float ground = lo.y;
vector axis = (lo + hi) * 0.5;
float rmax = 1e-6;
for (int i = 0; i < np; i++) {
    vector p = point(0, "P", i);
    rmax = max(rmax, length(set(p.x - axis.x, 0, p.z - axis.z)));
}

// each leaf: where it is, which way it faces, how low it reaches
int piece[];
vector cen[], nrm[];
float cnt[];
resize(piece, np);
resize(cen, np);
resize(nrm, np);
resize(cnt, np);
matrix3 one = ident();
for (int i = 0; i < np; i++) {
    piece[i] = point(0, "__piece", i);
    setpointattrib(0, "__Mn", i, one);
    if (piece[i] >= 0) {
        vector p = point(0, "P", i);
        cen[piece[i]] += p;
        cnt[piece[i]] += 1;
    }
}
for (int pr = 0; pr < nprimitives(0); pr++) {
    int p0 = primpoint(0, pr, 0);
    if (p0 >= 0 && piece[p0] >= 0)
        nrm[piece[p0]] += prim_normal(0, pr, {0.5, 0.5});
}

float sen[];
vector col[], newc[];
matrix3 rot[];
int gone[], fell[];
resize(fell, np);
resize(sen, np);
resize(col, np);
resize(newc, np);
resize(rot, np);
resize(gone, np);
for (int r = 0; r < np; r++) {
    if (cnt[r] <= 0)
        continue;
    vector c = cen[r] / cnt[r];
    float h1 = rand(set(r, seed, 1.3)), h2 = rand(set(r, seed, 2.7)), h3 = rand(set(r, seed, 4.1));
    float e;
    if (haslight)
        e = point(0, "light", r);
    else
        e = 0.5 * clamp((c.y - lo.y) / max(hi.y - lo.y, 1e-6), 0.0, 1.0)
          + 0.5 * clamp(length(set(c.x - axis.x, 0, c.z - axis.z)) / rmax, 0.0, 1.0);
    float patch = onoise(c / 2.5 + set(seed * 3.1, 0.7, 1.9));
    float st = clamp(0.08 + 0.45 * lerp(0.5, 1 - e, order) + 0.25 * var * (patch + h1 - 0.5), 0.02, 0.62);
    float ft = min(st + 0.28 + 0.08 * h2, 0.98);

    // pigments
    float prog = clamp((A - st) / 0.3, 0.0, 1.0);
    float chl = 1 - smooth(0.0, 0.45, prog);
    float anth = clamp(red * e * (0.6 + 0.8 * h3), 0.0, 1.0) * smooth(0.15, 0.55, prog);
    float brown = smooth(0.7, 1.0, prog);
    vector green = set(0.16, 0.32, 0.06) * (0.85 + 0.3 * h1);
    vector cc = lerp(set(0.80, 0.58, 0.08), green, chl);
    cc = lerp(cc, set(0.62, 0.08, 0.04), anth);
    cc = lerp(cc, set(0.30, 0.18, 0.08), brown);
    sen[r] = prog;
    col[r] = cc;
    newc[r] = c;
    rot[r] = ident();
    if (A < ft)
        continue;
    fell[r] = 1;

    // how long ago it let go
    float tf = K * dt;
    for (int k = 1; k <= K; k++)
        if (Ah[k] < ft) {
            float a = Ah[k - 1], b = Ah[k];
            tf = (k - 1 + (a - ft) / max(a - b, 1e-9)) * dt;
            break;
        }
    float vt = vfall * (0.7 + 0.6 * h2), tau = 0.2;
    float drop = c.y - ground;
    // when it lands
    float t0 = 0, t1 = drop / vt + 1;
    for (int it = 0; it < 30; it++) {
        float tm = 0.5 * (t0 + t1);
        if (vt * (tm - tau * (1 - exp(-tm / tau))) < drop)
            t0 = tm;
        else
            t1 = tm;
    }
    float tl = t1;
    float t = min(tf, tl);
    float fy = vt * (t - tau * (1 - exp(-t / tau)));
    float freq = 0.6 + 0.6 * h3, ph = 6.2832 * h1;
    vector side = normalize(cross(up, set(cos(6.2832 * h2), 0, sin(6.2832 * h2))));
    float grow = smooth(0.0, 0.6, t);
    vector pos = c + set(0, -fy, 0) + wdir * (0.8 * ws * t)
               + side * (swing * (0.15 + 0.2 * h1) * sin(6.2832 * freq * t + ph) * grow);
    matrix3 R = ident();
    if (tf < tl) {
        rotate(R, 0.7 * swing * grow * sin(6.2832 * freq * t + ph + 1.5708), cross(side, up));
        rotate(R, (1.5 + 2 * h3) * t, up);
    } else {
        // on the ground: it lies flat, face up or down as it came
        vector n = length(nrm[r]) > 1e-9 ? normalize(nrm[r]) : up;
        R = dihedral(n, n.y >= 0 ? up : -up);
        rotate(R, (1.5 + 2 * h3) * t, up);
        if (!keep && tf > tl + 1)
            gone[r] = 1;
    }
    newc[r] = pos;
    rot[r] = R;
}

for (int i = 0; i < np; i++) {
    int r = piece[i];
    if (r < 0)
        continue;
    if (gone[r]) {
        removepoint(0, i);
        continue;
    }
    vector p = point(0, "P", i);
    vector q = newc[r] + (p - cen[r] / cnt[r]) * rot[r];
    setpointattrib(0, "P", i, q);
    setpointattrib(0, "__R", i, rot[r]);
    setpointattrib(0, "__Mn", i, rot[r]);
    setpointattrib(0, "senescence", i, sen[r]);
    setpointattrib(0, "fallen", i, fell[r]);
    if (setcd)
        setpointattrib(0, "Cd", i, col[r]);
    if (haspointattrib(0, "N")) {
        vector n = point(0, "N", i);
        if (length(n) > 0)
            setpointattrib(0, "N", i, normalize(n * rot[r]));
    }
}
"""

# A fallen leaf lies on the ground, not in it: lifted by its lowest point.
SEASON_LAND_VEX = r"""
int np = npoints(0);
float ground = 1e30;
for (int i = 0; i < np; i++) {
    vector p = point(0, "P", i);
    if (point(0, "__piece", i) < 0)
        ground = min(ground, p.y);
}
float low[];
resize(low, np);
for (int i = 0; i < np; i++)
    low[i] = 1e30;
for (int i = 0; i < np; i++) {
    int r = point(0, "__piece", i);
    if (r >= 0 && point(0, "fallen", i)) {
        vector p = point(0, "P", i);
        low[r] = min(low[r], p.y);
    }
}
for (int i = 0; i < np; i++) {
    int r = point(0, "__piece", i);
    if (r >= 0 && low[r] < ground) {
        vector p = point(0, "P", i);
        setpointattrib(0, "P", i, p + set(0, ground - low[r] + 1e-3, 0));
    }
}
"""

# Input 0: the mesh, 1: the rest skeleton, 2: the skeleton to blow on (may be empty).
WIND_CHECK_VEX = r'''
int n = npoints(1);
i@__err = n == 0 ? 1 : (npoints(2) > 0 && npoints(2) != n ? 2 : 0);
'''

HELP_SKELETON = """= Hassan Tree Skeleton =

#type: node
#context: sop
#internal: hassan::tree_skeleton
#icon: SHELF/tree_branch
#tags: tree, labs, kinefx, skeleton

\"\"\"A KineFX skeleton from a SideFX Labs tree.\"\"\"

Connect the *Curve Output* (the second output) of the last Labs tree node (Trunk Generator,
Branch Generator, Branch Placer or Leaf Generator). Each branch becomes a chain of joints along
its curve, its first joint parented to the joint of the branch it grows from, so the whole tree
is one hierarchy (several trunks share a `root` joint). Joints carry `name` (`b<branchID>_<k>`),
`transform` (+Z down the branch, carried from the parent without twist), `radius`, `branchID`,
`branch_level`, `level_path` and `branch_u`.

The skeleton works with the KineFX nodes (Rig Pose, Rig Wrangle, Secondary Motion, ...) and with
[Hassan Tree Deform|Node:sop/hassan--tree_deform] and
[Hassan Tree Growth|Node:sop/hassan--tree_growth].

@parameters

Joint Spacing:
    #id: spacing
    The distance between joints along a branch; every branch gets at least two.

Limit Levels:
    #id: limit_levels
    Only branches up to Max Level get joints (0 is the trunk). Tree Deform and Tree Growth move
    the branches without joints, and leaves, as a whole with the branch they grow from.

Max Level:
    #id: max_level
    The last branch level that gets joints.

Leaf Group:
    #id: leaf_group
    Primitives that are leaves, left out (the Leaf Generator puts its cards in `leaf`).
"""

HELP_DEFORM = """= Hassan Tree Deform =

#type: node
#context: sop
#internal: hassan::tree_deform
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, kinefx, deform

\"\"\"Moves a SideFX Labs tree with its skeleton.\"\"\"

Inputs: the tree's mesh (the *Mesh Output* of the last Labs tree node), its rest skeleton
([Hassan Tree Skeleton|Node:sop/hassan--tree_skeleton]) and the same skeleton moved: through Rig
Pose, a Rig Wrangle, Secondary Motion, a Vellum hair simulation on it, or the second output of
[Hassan Tree Growth|Node:sop/hassan--tree_growth].

Every point follows the joints of its own branch (Labs `branchID`), so neighbouring branches
never pull on each other: it is held in the frames of the two joints around it and blended
between them. Leaves (Rigid Group) and packed pieces move as a whole, held where they attach,
and so do branches the skeleton has no joints for (Limit Levels), with the branch they grow
from. A branch follows the wood where it grows out, also when the joint above it turns (in the
KineFX hierarchy it hangs from the joint below), so its joint never opens. Normals turn with the
wood. A joint moved without its `transform` (Vellum, a wrangle that only sets `P`) first turns
with the joint above it, then aims at its next joint again, so the wood bends instead of
shearing.
Joints that carry `attach_scale` scale the leaves on them (Tree Growth's output).

The binding is made once from the first two inputs, so an animated third input only re-runs the
deformation.

Where two branches that do not grow from one another cross, the Labs mesh can share points
between them; those points are split so each branch moves on its own (the output then has a
few more points than the input).

@parameters

Rigid Group:
    #id: leaf_group
    Primitives that move as a whole (the Leaf Generator puts its cards in `leaf`).
"""

HELP_GROWTH = """= Hassan Tree Growth =

#type: node
#context: sop
#internal: hassan::tree_growth
#icon: SHELF/tree_seed
#tags: tree, labs, kinefx, growth, animation

\"\"\"Grows a SideFX Labs tree from a seedling to the finished tree.\"\"\"

Inputs: the tree's mesh (the *Mesh Output* of the last Labs tree node) and its skeleton
([Hassan Tree Skeleton|Node:sop/hassan--tree_skeleton]; a small Joint Spacing and every level
give the smoothest growth). Key *Growth* from 0 to 1.

The growth follows how trees grow. Each shoot lengthens from its tip (a pointed young shoot), a
branch sprouts from its bud only once its parent's tip has grown past it and the bud has waited,
and thinner shoots grow slower than the leader (apical dominance), so the crown fills in from
the trunk outward. Wood thickens by the pipe model: its cross-section follows how much shoot it
carries by then, so a young trunk is a thin whip that thickens as the crown grows. Leaves, and
branches the skeleton has no joints for, unfold after the wood they grow on is reached.

The second output is the skeleton at that Growth (joints scaled with the wood, `attach_scale`
for the leaves): pose or simulate it (wind) and feed it with the rest skeleton to
[Hassan Tree Deform|Node:sop/hassan--tree_deform] to move the growing tree.

Where two branches that do not grow from one another cross, the Labs mesh can share points
between them; those points are split so each branch moves on its own (the output then has a
few more points than the input).

Light: the light from the sky through the leaves (and wood) above is worked out on a grid of
cells (a cone looked up through from every joint, Beer-Lambert). Shoots in the shade of the
finished crown get fewer resources and grow slower (*Light*); a branch whose light falls too low
as the crown above closes dies (*Self Pruning*): it sheds its leaves and stays a bare snag, with
everything that grows from it.

The grown tree and skeleton carry point attributes for shading: `birth` (the Growth value at
which the wood or leaf appeared), `age` (Growth minus birth), `light` (0 to 1) and `dead` (0 to 1).
Tree Deform, Tree Wind and Tree Weight hand them on.

@parameters

Growth:
    #id: growth
    0 is the seed, 1 the finished tree (the input).

Apical Dominance:
    #id: dominance
    How much slower thin shoots grow than the trunk: 0 every shoot grows at the same speed.

Bud Delay:
    #id: bud_delay
    How long a bud waits once the tip has passed before its branch starts, as a part of the
    time the trunk takes to grow.

Delay Variation:
    #id: delay_variation
    How much the wait differs from bud to bud.

Thickening:
    #id: thickening
    How much wood thickens with age by the pipe model: 0 keeps the finished thickness.

Leaf Unfold:
    #id: leaf_unfold
    How long a leaf takes to unfold, as a part of the tree's growing time.

Light:
    #id: light_influence
    How much slower shoots grow in the shade of the finished crown: 0 light makes no difference.

Self Pruning:
    #id: self_pruning
    Branches whose light falls below this (a part of open sky) as the crown above them closes
    die: they shed their leaves and stay bare. 0 none die.

Seed:
    #id: seed
    The bud delays.

Rigid Group:
    #id: leaf_group
    Primitives that move as a whole (the Leaf Generator puts its cards in `leaf`).
"""

HELP_WIND = """= Hassan Tree Wind =

#type: node
#context: sop
#internal: hassan::tree_wind
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, kinefx, wind, animation

\"\"\"Blows wind through a SideFX Labs tree: the trunk sways slowly, branches bend and spring back, twigs quiver and leaves flutter.\"\"\"

Connect the Labs tree's *Mesh Output* to the first input and its skeleton ([Hassan Tree Skeleton|Node:sop/hassan--tree_skeleton]) to the second. The third input is optional: the skeleton in another pose to blow on, e.g. the second output of [Hassan Tree Growth|Node:sop/hassan--tree_growth] for a tree that grows in the wind. The first output is the tree in the wind, the second the skeleton in the wind (for [Hassan Tree Deform|Node:sop/hassan--tree_deform] or anything KineFX).

Nothing is simulated: every frame is worked out on its own from the wind of the seconds before it, so the result can be scrubbed and rendered frame by frame.

How the tree moves:

* The wind grows with height above the lowest joint (log profile; *Speed* is the speed at 10 m) and carries gusts with it: turbulence of the *Gust Size* length scale, swept downwind at the wind speed, so a gust runs through the crown.
* Every segment of wood feels drag on the flow across it, every leaf card its area; leaves streamline as the wind rises, as real leaves fold and roll up.
* Each joint bends by the moment of everything above it over the stiffness of its wood (r^4): twigs bend far, the trunk a little. A tree without leaves hardly moves.
* Each branch answers as a damped oscillator at its own first frequency (thick and short is fast, thin and long is slow, a crown makes it slower): the trunk sways slowly, twigs quiver.
* Leaves (the *Rigid Group* and packed pieces) twist on their own, faster in stronger wind.

Where two branches that do not grow from one another cross, the Labs mesh can share points
between them; those points are split so each branch moves on its own (the output then has a
few more points than the input).

@inputs

Labs Mesh Output:
    The tree's mesh (first output of the last Labs tree node).
Rest Skeleton:
    The skeleton made from the tree (Hassan Tree Skeleton).
Skeleton to Blow On:
    Optional: the same skeleton in another pose (e.g. Tree Growth's or Tree Weight's second output).
Colliders:
    Optional: polygons the branches must not go into (a wall, a rock, a closed mesh of another
    tree). A segment that would go in turns back out, with all above it.

@outputs

Tree in Wind:
    The mesh moved by the wind, with the `stress` point attribute.
Skeleton in Wind:
    The skeleton moved by the wind; it also carries the leaf flutter for Tree Deform, and
    `stress`: the bending stress at the wood's surface in MPa (E r times the curvature), added to
    the stress of the skeleton blown on (Tree Weight's). Green wood breaks at about 30 to 50 MPa.

@parameters

Speed:
    The mean wind speed at 10 m, in m/s (the tree in meters). Can be animated: gusts are carried
    along the way the air really went, and the tree answers to the wind of the seconds before.
Direction:
    Where the wind blows to, in degrees around Y: 0 is +X, 90 is -Z. Can be animated.
Gustiness:
    How strong the gusts are next to the mean wind (turbulence intensity).
Gust Size:
    How big a gust is, in meters.
Stiffness:
    The wood's Young's modulus in GPa (green wood 5 to 12). Lower bends further and sways slower.
Damping:
    How fast a swing dies down (damping ratio; trees 0.05 to 0.3).
Leaf Flutter:
    How much leaves twist on their own.
Collision Margin:
    How far branches keep off the colliders (fourth input), in meters.
Seed:
    Another wind.
Rigid Group:
    Primitives that move as a whole (the Leaf Generator puts its cards in leaf); their area is the
    leaf area the wind pushes on.
"""

HELP_WEIGHT = """= Hassan Tree Weight =

#type: node
#context: sop
#internal: hassan::tree_weight
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, kinefx, weight, snow, gravity

\"\"\"Lets a SideFX Labs tree hang under its own weight and under snow.\"\"\"

Connect the Labs tree's *Mesh Output* to the first input and its skeleton ([Hassan Tree Skeleton|Node:sop/hassan--tree_skeleton]) to the second. The third input is optional: the skeleton in another pose to load, e.g. the second output of [Hassan Tree Growth|Node:sop/hassan--tree_growth] (a young tree sags differently). The first output is the loaded tree, the second the loaded skeleton, which [Hassan Tree Wind|Node:sop/hassan--tree_wind] takes on its third input for wind on the loaded tree.

Every joint bends by the moment of the weight above it (wood, leaves and the snow lying on their upper sides) over the stiffness of its wood (r^4): long thin shoots hang, the trunk holds. Wood that carries leaves is taken at least as thick as the pipe model asks. The bend is worked out again on the bent shape (a sagging branch shortens its own lever), and no joint bends past hanging straight down.

The Labs tree is drawn without a load: *Self Weight* adds how much its own weight pulls it down (0 leaves only the snow).

Where two branches that do not grow from one another cross, the Labs mesh can share points
between them; those points are split so each branch moves on its own (the output then has a
few more points than the input).

@inputs

Labs Mesh Output:
    The tree's mesh (first output of the last Labs tree node).
Rest Skeleton:
    The skeleton made from the tree (Hassan Tree Skeleton).
Skeleton to Load:
    Optional: the same skeleton in another pose (e.g. Tree Growth's second output).

@outputs

Loaded Tree:
    The mesh under its load.
Loaded Skeleton:
    The skeleton under its load, with `stress`: the bending stress at the wood's surface in MPa
    (Tree Wind adds its own to it).

@parameters

Self Weight:
    How much the tree's own weight (wood and leaves) pulls it down; the Labs shape is unloaded.
Stiffness:
    The wood's Young's modulus in GPa (green wood 5 to 12).
Wood Density:
    kg/m3 (green wood 600 to 1000).
Leaf Mass:
    kg per m2 of leaf (fresh leaves 0.1 to 0.3).
Snow Depth:
    How deep snow lies on the upper sides of wood and leaves, in meters. The loaded tree gets a
    point attribute `snow`: the depth where the surface faces up, for shading.
Snow Density:
    kg/m3 (fresh 50 to 150, wet 300 to 500).
Rigid Group:
    Primitives that move as a whole (the Leaf Generator puts its cards in leaf); their area is
    the leaf area that weighs and holds snow.
"""

HELP_BREAK = """= Hassan Tree Break =

#type: node
#context: sop
#internal: hassan::tree_break
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, kinefx, wind, break, storm

\"\"\"Breaks the branches of a SideFX Labs tree where the wind (or snow) bends them past what their wood can take, and lets them fall.\"\"\"

Connect the Labs tree's *Mesh Output* to the first input, its skeleton ([Hassan Tree Skeleton|Node:sop/hassan--tree_skeleton]) to the second, and a skeleton that carries `stress` to the third: the second output of [Hassan Tree Wind|Node:sop/hassan--tree_wind] (in a storm) or of [Hassan Tree Weight|Node:sop/hassan--tree_weight] (under snow), or Weight's through Wind. The first output is the tree with its broken branches falling, the second the skeleton.

A joint breaks at the first frame its bending stress passes the strength of its wood (green wood about 30 to 50 MPa, less where Tree Growth's `dead` says the branch has died); everything that grows from it breaks off with it, unless it broke off on its own before.

To know when, the third input is cooked at every frame from *Start Frame* up to the frame shown, once: its stress and pose are kept in the node's cache, so playing forward costs one frame at a time, and the first frame you show far from the start takes a while. The cache is dropped when anything upstream changes; *Reset Cache* drops it by hand (e.g. after changing something the node cannot see, like a channel reference).

A broken piece falls from where it was when it broke, with the speed and turn it had then and a tumble of its own, through air that slows it toward its falling speed and carries it downwind (Tree Wind's wind); where it hits the ground (the tree's lowest joint) it tips over to lie flat. Turn *Fall* off to keep pieces where they broke, e.g. to simulate them yourself: the mesh carries `broken` (the piece, -1 for the standing tree) and `break_time` (seconds).

The tree that stands does not know its branches are gone: it keeps moving as the third input says. The mesh splits where it breaks, so its point count changes on the frames something breaks.

@inputs

Labs Mesh Output:
    The tree's mesh (first output of the last Labs tree node).
Rest Skeleton:
    The skeleton made from the tree (Hassan Tree Skeleton).
Skeleton with Stress:
    The same skeleton moved, with `stress` (Tree Wind's or Tree Weight's second output).

@outputs

Broken Tree:
    The mesh, with the broken branches falling.
Broken Skeleton:
    The skeleton, with `broken` and `break_time` on its joints.

@parameters

Strength:
    The bending stress the wood takes before it breaks, in MPa (green wood 30 to 50).
Strength Variation:
    How much it differs from joint to joint (knots, cracks): weak spots break first.
Dead Weakening:
    How much weaker dead wood (Tree Growth's `dead`) is: 0.7 takes 70% off.
Min Level:
    The lowest branch level that can break: 1 keeps the trunk standing, 0 lets it snap too.
Start Frame:
    The frame from which stress counts.
Fall:
    Broken pieces fall; off keeps them where they broke.
Air Drag:
    How fast air slows a falling piece (1/s): leafy branches drift, bare wood drops.
Tumble:
    How fast a piece turns over on its own as it falls (radians per second).
Seed:
    Another set of weak spots and tumbles.
Reset Cache:
    Drop the stress kept from earlier frames.
Rigid Group:
    Primitives that move as a whole (the Leaf Generator puts its cards in leaf).
"""

HELP_SEASON = """= Hassan Tree Season =

#type: node
#context: sop
#internal: hassan::tree_season
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, autumn, fall, leaves, season

\"\"\"Turns the leaves of a SideFX Labs tree in autumn and lets them fall.\"\"\"

Connect a tree: the Labs tree's *Mesh Output*, or the first output of any Hassan Tree node (Growth, Wind, Weight, Break). Animate *Autumn* from 0 (summer) to 1 (bare).

Each leaf turns in its own time: the more exposed it is, the earlier (Tree Growth's `light` where the tree has it, otherwise high and outside in the crown), with patches of the crown and single leaves out of step (*Order*, *Variation*). As it turns, its chlorophyll breaks down and the yellow carotenoids it always had show; a leaf in the sun makes red anthocyanins on top (*Red*); then it browns and lets go.

A fallen leaf drops at its own slow speed, swinging from side to side and rocking as it goes, carried by the wind, and lies flat where it lands (on the tree's lowest point). Nothing is simulated: when a leaf let go is found from the Autumn of the minute before, so frames can be scrubbed.

Leaves are the *Rigid Group* and packed primitives; points they share with the wood are split. The leaves get `Cd` (with *Set Color*), `senescence` (0 green to 1 brown) and `fallen`.

@parameters

Autumn:
    How far autumn has come: 0 summer, about 0.5 the most colour, 1 bare. Animate it.
Order:
    How much exposure decides when a leaf turns (0 all at random).
Variation:
    How far patches of the crown and single leaves are out of step.
Red:
    How much red sunlit leaves make (maples a lot, birches none).
Set Color:
    Write the leaf colour to Cd.
Fall Speed:
    How fast a leaf drops once it flutters, in m/s (about 1).
Swing:
    How far a falling leaf swings and rocks.
Wind Speed:
    The wind that carries falling leaves, in m/s (match Tree Wind's Speed).
Wind Direction:
    Where it blows to, in degrees around Y: 0 is +X, 90 is -Z.
Keep Fallen:
    Leaves stay where they land; off removes them a second after.
Seed:
    Another order of leaves.
Rigid Group:
    The leaves (the Leaf Generator puts its cards in leaf).
"""

HELP_PRUNE = """= Hassan Tree Prune =

#type: node
#context: sop
#internal: hassan::tree_prune
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, prune, cut, topiary

\"\"\"Prunes a SideFX Labs tree: cuts branches away and closes the cuts.\"\"\"

Connect the Labs tree's *Mesh Output* to the first input and its skeleton ([Hassan Tree Skeleton|Node:sop/hassan--tree_skeleton]) to the second. The third input is optional: the second output of [Hassan Tree Growth|Node:sop/hassan--tree_growth], whose `light` and `dead` the shade rules read. The fourth input is optional: a closed mesh to prune to (a hedge, a topiary shape, the space under a power line).

A branch goes with everything that grows from it when a rule cuts it: above *Max Level*, starting below *Lift Crown* (clearing the trunk), picked by *Thinning*, dead or too deep in the shade, outside (or inside) the cutter, or in the *Cut Group* (joints of the rest skeleton). The mesh is cut where its joints are, leaving a short stub (*Stub Length* past the wood the branch grows from), and the cut is closed with a cap in the primitive group `wound` (for a lighter, ringed wood material).

The second output is the rest skeleton without the joints cut away: use the two outputs as the mesh and rest skeleton of the other Hassan Tree nodes (Growth, Wind, Weight, Break) to move the pruned tree.

@inputs

Labs Mesh Output:
    The tree's mesh (first output of the last Labs tree node).
Rest Skeleton:
    The skeleton made from the tree (Hassan Tree Skeleton).
Grown Skeleton:
    Optional: Tree Growth's second output, for the dead and shade rules.
Cutter:
    Optional: a closed mesh; joints outside it are cut (inside with Keep Inside off).

@outputs

Pruned Tree:
    The mesh without what was cut, the cuts closed (group `wound`).
Pruned Skeleton:
    The rest skeleton without the joints cut away (the joint at each cut stays, for its stub).

@parameters

Max Level:
    Branches above this level go (0 leaves the trunk alone).
Lift Crown:
    Branches that start lower than this above the tree's foot go, in meters.
Thinning:
    The part of the branches (from Thin Level up) that goes, picked at random.
Thin Level:
    The lowest level Thinning picks from.
Remove Dead:
    Branches Tree Growth says are dead go (third input).
Min Light:
    Branches whose best lit part gets less light than this go (third input's `light`; 0 off).
Keep Inside:
    With a cutter, keep what is inside it (off: keep what is outside).
Cut Group:
    Joints of the rest skeleton to cut at (a group or point numbers).
Stub Length:
    How much of a cut branch stays past the wood it grows from, in meters (a cut just outside the
    branch collar, as arborists make it).
Close Cuts:
    Close each cut with a cap (group `wound`).
Seed:
    Another pick for Thinning.
"""

HELP_ROOTS = """= Hassan Tree Roots =

#type: node
#context: sop
#internal: hassan::tree_roots
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, roots, space colonization

\"\"\"Grows the roots of a SideFX Labs tree.\"\"\"

Connect the tree's skeleton ([Hassan Tree Skeleton|Node:sop/hassan--tree_skeleton], or Tree Prune's second output): its foot, the thickness of its trunk and the reach of its crown set where and how far the roots go. The first output is the roots as a mesh (with UVs), the second as curves with `radius`, `depth` and `root_id` (the main root each belongs to).

The roots grow by space colonization through soil: water and nutrients (*Attractors* points) are richest near the surface (*Depth* is how fast they thin out downward) and near the tree (out to *Spread* times the crown's reach); every root tip grows toward the points it is the nearest tip to, a point is used up once a root reaches it, so roots fan out instead of crowding. *Main Roots* leave the trunk's foot all around it; roots keep their way (*Straightness*), lean down (*Gravitropism*), stay below the surface, and a *Tap Root* can go straight down.

Each root is as thick as the pipe model makes it (the cross sections of all it feeds, summed with exponent 2.5), the main roots as thick as the trunk carries; near the trunk the thick roots heave up out of the ground (*Flare*).

@parameters

Main Roots:
    How many roots leave the trunk's foot.
Spread:
    How far roots reach, as a part of the crown's reach (trees: about 1 to 3).
Depth:
    How deep the soil feeds roots: the attraction points thin out by e every this many meters.
Tap Root:
    A root going straight down under the trunk.
Tap Depth:
    How deep it goes, in meters.
Attractors:
    How many attraction points: more makes more, finer roots.
Segment Length:
    How far a root tip grows at a time, in meters.
Influence:
    How far a tip feels the soil, in segments.
Straightness:
    How much a root keeps its way.
Gravitropism:
    How much roots lean down.
Flare:
    How far the thick roots near the trunk rise out of the ground (0 none, 0.5 half out).
Min Radius:
    The thinnest root the mesh draws.
Sides:
    The sides of the root tubes.
Max Steps:
    How many times the roots grow at most.
Seed:
    Another root system.
"""

HELP_FOREST = """= Hassan Forest Wind =

#type: node
#context: sop
#internal: hassan::forest_wind
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, wind, forest

\"\"\"Blows one wind through many trees.\"\"\"

Connect a tree as for [Hassan Tree Wind|Node:sop/hassan--tree_wind] (its mesh and rest skeleton, and the skeleton to blow on if it is grown, loaded or pruned) and points where trees stand (the third input: [Hassan Scatter|Node:sop/backpack--plant_scatter] on a [Hassan Biome|Node:sop/hassan--biome] layer, for one). Every point gets the tree, turned about Y by its `orient` (or a random turn) and scaled by its `pscale` (a bigger copy sways as the tree does; 0 or none counts as 1), and the tree there sways in the wind of that place: the gusts are those of one turbulent air swept over the whole ground, so a gust runs through the trees downwind one after another, neighbours sway together and trees far apart on their own. Each tree's primitives carry `tree_id`, the number of its point.

Every tree is blown on its own (the wind is worked out per tree), so the time grows with the number of trees: for a large forest, blow a few dozen hero trees here and instance the rest.

@parameters

Speed:
    The mean wind speed at 10 m, in m/s. Can be animated.
Direction:
    Where the wind blows to, in degrees around Y: 0 is +X, 90 is -Z. Can be animated.
Gustiness:
    How strong the gusts are next to the mean wind (turbulence intensity).
Gust Size:
    How big a gust is, in meters: the size of what moves trees together.
Stiffness:
    The wood's Young's modulus in GPa.
Damping:
    How fast a swing dies down.
Leaf Flutter:
    How much leaves twist on their own.
Random Turn:
    Turn every tree at random about Y instead of by its `orient`.
Seed:
    Another wind (and other random turns).
Rigid Group:
    Primitives that move as a whole.
"""

HELP_EXPORT = """= Hassan Tree Export =

#type: node
#context: sop
#internal: hassan::tree_export
#icon: SOP/kinefx-jointdeform
#tags: tree, labs, export, fbx, usd, kinefx

\"\"\"A SideFX Labs tree as a KineFX character, for FBX and USD.\"\"\"

Connect the tree as for [Hassan Tree Deform|Node:sop/hassan--tree_deform]: its mesh, the rest skeleton, and the skeleton that moves it (Tree Wind's or Tree Weight's second output, a pose). The outputs are the three streams of a KineFX character:

# *Captured Mesh*: the tree with `boneCapture` weights, bound to the joints the way Tree Deform binds it (primitives without a `name` are named `tree`).
# *Capture Pose*: the rest skeleton, every joint named and joined to its parent.
# *Animated Pose*: the moving skeleton.

[Joint Deform|Node:sop/kinefx--jointdeform] (or Bone Deform) on the three moves the tree the way Tree Deform does: the wood exactly (Tree Deform's binding is linear blend skinning), leaf cards blended between their two joints instead of turned as a whole, without the leaves' flutter.

*Save FBX* writes the frame range to an FBX file (ROP FBX Character Output), for game engines and other programs; with *Copy to Library* also into a folder of the Moseng's Backpack library (`$BACKPACK/ASSETS/Models/Foliages/<name>/<name>.fbx`, with a Karma `<name>_preview.jpg`), where Backpack lists it as a model. For USD, connect the three outputs to a [SOP Character Import|Node:lop/kinefx--sopcharacterimport] LOP (a UsdSkel character).

What is not a skeleton's motion stays out: Tree Growth's growing leaves and wood, Tree Break's falling pieces and Tree Season's falling leaves (cache those as geometry).

@parameters

FBX File:
    Where Save FBX writes.
Start/End:
    The frames Save FBX writes.
Save FBX:
    Writes the tree and its motion over Start/End to the FBX file.
Copy to Library:
    Save FBX also copies the FBX into a folder of its name in the library folder.
Library Folder:
    A model folder of the Backpack library.
Render Thumbnail:
    A preview for Backpack, rendered with Karma.
Rigid Group:
    Primitives that move as a whole (leaf cards).
"""

MODULE = "import hou\n"

EXPORT_MODULE = """import hou


def save_fbx(node):
    import os
    import shutil
    from hassan_hou import messages, project, thumbnail
    title = node.type().description()
    rop = node.node("fbx")
    rop.parm("execute").pressButton()
    if rop.errors():
        raise hou.Error("FBX not saved: " + " ".join(rop.errors()))
    out = rop.parm("outputfilepath").eval()
    if not node.evalParm("library"):
        messages.status("FBX saved: " + out, title)
        return out
    if "$BACKPACK" in node.parm("library_dir").unexpandedString() and not project.variable("BACKPACK"):
        messages.warning("FBX saved: %s, but $BACKPACK is not set (send something from Moseng's "
                         "Backpack once): not copied to the library." % out, title)
        return out
    name = os.path.splitext(os.path.basename(out))[0]
    folder = os.path.join(node.evalParm("library_dir"), name)
    os.makedirs(folder, exist_ok=True)
    shutil.copy2(out, os.path.join(folder, name + ".fbx"))
    if node.evalParm("thumbnail"):
        thumbnail.render(out, thumbnail.library_preview_path(folder))
    messages.status("FBX saved: %s, and in the library: %s" % (out, folder), title)
    return out
"""

BREAK_MODULE = """import hou


def reset_cache(node):
    state = node.node("break_state")
    if state is not None and state.cachedUserData("break") is not None:
        state.destroyCachedUserData("break")
    node.cook(force=True)
"""


def _wrangle(sub, name, cls, code, *inputs):
    w = sub.createNode("attribwrangle", name)
    w.parm("class").set(cls)
    w.parm("snippet").set(code.strip() + "\n")
    for i, node in enumerate(inputs):
        if node is not None:
            w.setInput(i, node)
    return w


def _error(sub, name, node, check, messages):
    """An error on the asset when `check`'s i@__err is 1, 2, ... (one message each)."""
    e = sub.createNode("error", name)
    e.parm("numerror").set(len(messages))
    for i, text in enumerate(messages, 1):
        e.parm("errormsg%d" % i).set(text)
        e.parm("severity%d" % i).set("error")   # warnings inside an asset never reach the asset node
        e.parm("enable%d" % i).setExpression('detail("../%s", "__err", 0) == %d' % (check.name(), i))
    e.setInput(0, node)
    return e


def _clean(sub, name, node):
    a = sub.createNode("attribdelete", name)
    for p in ("ptdel", "vtxdel", "primdel", "dtldel"):
        a.parm(p).set("__*")
    a.setInput(0, node)
    g = sub.createNode("groupdelete", name + "_groups")
    g.parm("group1").set("__*")
    g.setInput(0, a)
    return g


def _links(sub, rest):
    init = _wrangle(sub, "rest_links_init", "point", LINKS_INIT_VEX, rest)
    links = _wrangle(sub, "rest_links", "primitive", LINKS_VEX, init)
    return _wrangle(sub, "rest_order", "detail", ORDER_VEX, links)


def _bind_net(sub, mesh, rest_links):
    """`mesh` bound to `rest_links` (the rest skeleton with its links): the joints each point
    follows (i@__j0, i@__j1 and how far between, f@__t)."""
    owner = _wrangle(sub, "crossing_owner", "primitive", OWNER_VEX, mesh)
    split = sub.createNode("splitpoints", "crossing_split")
    split.parm("useattrib").set(1)
    split.parm("attribname").set("__vid")
    split.parm("tol").set(0.5)
    split.setInput(0, owner)
    owned = _wrangle(sub, "crossing_points", "point", OWNER_POINT_VEX, split)
    rigid = _wrangle(sub, "rigid", "detail", RIGID_VEX, owned)
    chain = _wrangle(sub, "bind_chain", "point", CHAIN_VEX, rigid, rest_links)
    anchor = _wrangle(sub, "bind_anchor", "detail", ANCHOR_VEX, chain)
    return _wrangle(sub, "bind", "point", BIND_VEX, anchor, rest_links)


def _deform_net(sub, mesh, rest_links, target, attached=None):
    """The Tree Deform network: `mesh` moved from `rest_links` (the rest skeleton with its
    links) to `target`. Returns the deformed mesh. With `attached` (Tree Break), `target` carries
    `broken` pieces: the mesh is split between them, and what stays follows `attached`."""
    bind = _bind_net(sub, mesh, rest_links)
    aim = _wrangle(sub, "target_aim", "detail", AIM_VEX, target, rest_links)
    attach = _wrangle(sub, "target_attach", "detail", ATTACH_VEX, aim, rest_links)
    whole = None
    if attached is not None:
        fly = _wrangle(sub, "break_fly", "point", FLY_POINT_VEX, bind, target)
        flyp = _wrangle(sub, "break_fly_prims", "primitive", FLY_PRIM_VEX, fly)
        cut = sub.createNode("splitpoints", "break_split")
        cut.parm("useattrib").set(1)
        cut.parm("attribname").set("__fv")
        cut.parm("tol").set(0.5)
        cut.setInput(0, flyp)
        bind = _wrangle(sub, "break_fly_points", "point", FLY_BACK_VEX, cut)
        aim0 = _wrangle(sub, "whole_aim", "detail", AIM_VEX, attached, rest_links)
        whole = _wrangle(sub, "whole_attach", "detail", ATTACH_VEX, aim0, rest_links)
    deform = _wrangle(sub, "deform", "point", DEFORM_VEX, bind, attach, rest_links, whole)
    normals = _wrangle(sub, "deform_vertex_n", "vertex", VERTEX_N_VEX, deform)
    packed = _wrangle(sub, "deform_packed", "primitive", PACKED_VEX, normals)
    return _clean(sub, "deform_clean", packed)


def _float(name, label, default, lo, hi, help_text, strict=False, disable_when=None):
    return _p(hou.FloatParmTemplate, name, label, 1, default_value=(default,), min=lo, max=hi,
              min_is_strict=strict, max_is_strict=strict, help=help_text, disable_when=disable_when)


def _leaf_group(label="Rigid Group",
                help_text="Primitives that move as a whole (the Leaf Generator puts its cards in leaf)."):
    return hou.StringParmTemplate("leaf_group", label, 1, default_value=("leaf",), help=help_text)


def _labels(path, type_name, inputs, outputs=()):
    """Input (and output) labels, which the asset keeps in its DialogScript."""
    d = hou.hdaDefinition(hou.sopNodeTypeCategory(), type_name, path)
    if len(outputs) > 1:
        d.setMaxNumOutputs(len(outputs))
    section = d.sections()["DialogScript"]
    lines = [ln for ln in section.contents().split("\n")
             if not ln.strip().startswith(("inputlabel", "outputlabel"))]
    at = next(i for i, ln in enumerate(lines) if ln.strip().startswith("label")) + 1
    lines[at:at] = (['    inputlabel\t%d\t"%s"' % (i, s) for i, s in enumerate(inputs, 1)]
                    + ['    outputlabel\t%d\t"%s"' % (i, s) for i, s in enumerate(outputs, 1)])
    section.setContents("\n".join(lines))


def build_skeleton(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_skeleton")
    curves = _wrangle(sub, "labs_curves", "primitive", CURVES_VEX, sub.indirectInputs()[0])
    empty = sub.createNode("add", "empty")
    skel = _wrangle(sub, "skeleton", "detail", SKELETON_VEX, empty, curves)
    err = _error(sub, "needs_curves", skel, skel, [
        "Connect the Curve Output (the second output) of a Labs tree node: its curves, with "
        "radius, branchID and level_path, are what the skeleton is made from."])
    clean = sub.createNode("attribdelete", "clean")
    clean.parm("dtldel").set("__*")
    clean.setInput(0, err)
    sub.createNode("output", "output0").setInput(0, clean)
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_float("spacing", "Joint Spacing", 0.5, 0.01, 5,
                        "The distance between joints along a branch; every branch gets at least two."))
    parms.append(_p(hou.ToggleParmTemplate, "limit_levels", "Limit Levels", default_value=False,
                    join_with_next=True,
                    help="Only branches up to Max Level get joints (0 is the trunk); Tree Deform and Tree "
                         "Growth move the others, and leaves, with the branch they grow from."))
    parms.append(_p(hou.IntParmTemplate, "max_level", "Max Level", 1, default_value=(1,), min=0, max=6,
                    disable_when="{ limit_levels == 0 }", help="The last branch level that gets joints."))
    parms.append(_leaf_group("Leaf Group", "Primitives that are leaves, left out (the Leaf Generator "
                                           "puts its cards in leaf)."))
    path = _asset(sub, "hassan::tree_skeleton", "hassan_tree_skeleton.hda", "Hassan Tree Skeleton",
                  "SHELF_tree_branch", parms, MODULE, HELP_SKELETON, inputs=(1, 1))
    _labels(path, "hassan::tree_skeleton", ["Labs Curve Output"])
    return path


def build_deform(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_deform")
    mesh, rest, target = sub.indirectInputs()[:3]
    links = _links(sub, rest)
    result = _deform_net(sub, mesh, links, target)
    check = _wrangle(sub, "check", "detail", DEFORM_CHECK_VEX, mesh, rest, target)
    err = _error(sub, "needs_skeletons", result, check, [
        "Connect the rest skeleton (Hassan Tree Skeleton) to the second input.",
        "The third input needs the same skeleton moved (the same joints, e.g. through Rig Pose)."])
    sub.createNode("output", "output0").setInput(0, err)
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_deform", "hassan_tree_deform.hda", "Hassan Tree Deform",
                  "SOP_kinefx-jointdeform", parms, MODULE, HELP_DEFORM, inputs=(1, 3))
    _labels(path, "hassan::tree_deform", ["Labs Mesh Output", "Rest Skeleton", "Moved Skeleton"])
    return path


def build_growth(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_growth")
    mesh, rest = sub.indirectInputs()[:2]
    links = _links(sub, rest)
    area = _wrangle(sub, "leaf_area", "detail", LEAF_AREA_VEX, links, links, mesh)
    timing = _wrangle(sub, "timing", "detail", TIMING_VEX, area)
    tips = _wrangle(sub, "tips", "point", TIP_VEX, timing)
    pose = _wrangle(sub, "pose", "detail", POSE_VEX, tips)
    result = _deform_net(sub, mesh, links, pose)
    check = _wrangle(sub, "check", "detail", GROWTH_CHECK_VEX, mesh, rest)
    err = _error(sub, "needs_skeleton", result, check, [
        "Connect the tree's skeleton (Hassan Tree Skeleton) to the second input."])
    sub.createNode("output", "output0").setInput(0, err)
    grown = sub.createNode("attribdelete", "grown_skeleton")
    for p in ("ptdel", "dtldel"):
        grown.parm(p).set("__*")
    grown.setInput(0, pose)
    out1 = sub.createNode("output", "output1")
    out1.parm("outputidx").set(1)
    out1.setInput(0, grown)
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_float("growth", "Growth", 1, 0, 1, "0 is the seed, 1 the finished tree (the input).",
                        strict=True))
    parms.append(_float("dominance", "Apical Dominance", 0.5, 0, 1,
                        "How much slower thin shoots grow than the trunk: 0 every shoot grows at the "
                        "same speed."))
    parms.append(_float("bud_delay", "Bud Delay", 0.05, 0, 0.5,
                        "How long a bud waits once the tip has passed before its branch starts, as a "
                        "part of the time the trunk takes to grow."))
    parms.append(_float("delay_variation", "Delay Variation", 0.5, 0, 1,
                        "How much the wait differs from bud to bud.", strict=True))
    parms.append(_float("thickening", "Thickening", 1, 0, 1,
                        "How much wood thickens with age by the pipe model: 0 keeps the finished "
                        "thickness.", strict=True))
    parms.append(_float("leaf_unfold", "Leaf Unfold", 0.15, 0, 0.5,
                        "How long a leaf takes to unfold, as a part of the tree's growing time."))
    parms.append(_float("light_influence", "Light", 0.5, 0, 1,
                        "How much slower shoots grow in the shade of the finished crown: 0 light makes "
                        "no difference.", strict=True))
    parms.append(_float("self_pruning", "Self Pruning", 0, 0, 1,
                        "Branches whose light falls below this (a part of open sky) as the crown above "
                        "them closes die: they shed their leaves and stay bare. 0 none die."))
    parms.append(_p(hou.IntParmTemplate, "seed", "Seed", 1, default_value=(0,), min=0, max=100,
                    help="The bud delays."))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_growth", "hassan_tree_growth.hda", "Hassan Tree Growth",
                  "SHELF_tree_seed", parms, MODULE, HELP_GROWTH, inputs=(1, 2))
    _labels(path, "hassan::tree_growth", ["Labs Mesh Output", "Tree Skeleton"],
            ["Grown Tree", "Grown Skeleton"])
    return path


def build_wind(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_wind")
    mesh, rest, posed, col = sub.indirectInputs()[:4]
    links = _links(sub, rest)
    area = _wrangle(sub, "leaf_area", "detail", LEAF_AREA_VEX, links, links, mesh)
    wind = _wrangle(sub, "wind", "detail", WIND_VEX, area, posed, col)
    result = _deform_net(sub, mesh, links, wind)
    check = _wrangle(sub, "check", "detail", WIND_CHECK_VEX, mesh, rest, posed)
    err = _error(sub, "needs_skeleton", result, check, [
        "Connect the tree's skeleton (Hassan Tree Skeleton) to the second input.",
        "The third input needs the same skeleton (the same joints, e.g. Tree Growth's second "
        "output)."])
    sub.createNode("output", "output0").setInput(0, err)
    blown = sub.createNode("attribdelete", "skeleton_in_wind")
    for p in ("ptdel", "dtldel"):
        blown.parm(p).set("__*")
    blown.setInput(0, wind)
    out1 = sub.createNode("output", "output1")
    out1.parm("outputidx").set(1)
    out1.setInput(0, blown)
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_float("speed", "Speed", 8, 0, 40, "The mean wind speed at 10 m, in m/s."))
    parms.append(_float("direction", "Direction", 0, 0, 360,
                        "Where the wind blows to, in degrees around Y: 0 is +X, 90 is -Z."))
    parms.append(_float("gustiness", "Gustiness", 0.35, 0, 1,
                        "How strong the gusts are next to the mean wind (turbulence intensity)."))
    parms.append(_float("gust_size", "Gust Size", 6, 0.5, 50, "How big a gust is, in meters."))
    parms.append(_float("stiffness", "Stiffness", 8, 0.5, 20,
                        "The wood's Young's modulus in GPa (green wood 5 to 12): lower bends further "
                        "and sways slower."))
    parms.append(_float("damping", "Damping", 0.12, 0.01, 0.5,
                        "How fast a swing dies down (damping ratio; trees 0.05 to 0.3).", strict=True))
    parms.append(_float("flutter", "Leaf Flutter", 1, 0, 2, "How much leaves twist on their own."))
    parms.append(_float("collision_margin", "Collision Margin", 0.05, 0, 0.5,
                        "How far branches keep off the colliders (fourth input), in meters."))
    parms.append(_p(hou.IntParmTemplate, "seed", "Seed", 1, default_value=(0,), min=0, max=100,
                    help="Another wind."))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_wind", "hassan_tree_wind.hda", "Hassan Tree Wind",
                  "SOP_kinefx-jointdeform", parms, MODULE, HELP_WIND, inputs=(2, 4))
    _labels(path, "hassan::tree_wind", ["Labs Mesh Output", "Rest Skeleton", "Skeleton to Blow On",
                                        "Colliders"],
            ["Tree in Wind", "Skeleton in Wind"])
    return path


def build_weight(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_weight")
    mesh, rest, posed = sub.indirectInputs()[:3]
    links = _links(sub, rest)
    area = _wrangle(sub, "leaf_area", "detail", LEAF_AREA_VEX, links, links, mesh)
    load = _wrangle(sub, "weight", "detail", WEIGHT_VEX, area, posed)
    result = _wrangle(sub, "snow", "point", SNOW_VEX, _deform_net(sub, mesh, links, load))
    check = _wrangle(sub, "check", "detail", WIND_CHECK_VEX, mesh, rest, posed)
    err = _error(sub, "needs_skeleton", result, check, [
        "Connect the tree's skeleton (Hassan Tree Skeleton) to the second input.",
        "The third input needs the same skeleton (the same joints, e.g. Tree Growth's second "
        "output)."])
    sub.createNode("output", "output0").setInput(0, err)
    loaded = sub.createNode("attribdelete", "loaded_skeleton")
    for p in ("ptdel", "dtldel"):
        loaded.parm(p).set("__*")
    loaded.setInput(0, load)
    out1 = sub.createNode("output", "output1")
    out1.parm("outputidx").set(1)
    out1.setInput(0, loaded)
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_float("self_weight", "Self Weight", 1, 0, 2,
                        "How much the tree's own weight (wood and leaves) pulls it down; the Labs "
                        "shape is unloaded."))
    parms.append(_float("stiffness", "Stiffness", 8, 0.5, 20,
                        "The wood's Young's modulus in GPa (green wood 5 to 12)."))
    parms.append(_float("wood_density", "Wood Density", 800, 300, 1200,
                        "kg/m3 (green wood 600 to 1000)."))
    parms.append(_float("leaf_mass", "Leaf Mass", 0.15, 0, 0.5,
                        "kg per m2 of leaf (fresh leaves 0.1 to 0.3)."))
    parms.append(_float("snow_depth", "Snow Depth", 0, 0, 0.5,
                        "How deep snow lies on the upper sides of wood and leaves, in meters."))
    parms.append(_float("snow_density", "Snow Density", 120, 30, 600,
                        "kg/m3 (fresh 50 to 150, wet 300 to 500)."))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_weight", "hassan_tree_weight.hda", "Hassan Tree Weight",
                  "SOP_kinefx-jointdeform", parms, MODULE, HELP_WEIGHT, inputs=(2, 3))
    _labels(path, "hassan::tree_weight", ["Labs Mesh Output", "Rest Skeleton", "Skeleton to Load"],
            ["Loaded Tree", "Loaded Skeleton"])
    return path


def build_break(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_break")
    mesh, rest, posed = sub.indirectInputs()[:3]
    links = _links(sub, rest)
    area = _wrangle(sub, "leaf_area", "detail", LEAF_AREA_VEX, links, links, mesh)
    state = sub.createNode("python", "break_state")
    state.parm("python").set(BREAK_PY.strip() + "\n")
    state.setInput(0, area)
    state.setInput(1, posed)
    fall = _wrangle(sub, "fall", "detail", FALL_VEX, state, posed)
    result = _deform_net(sub, mesh, links, fall, attached=posed)
    check = _wrangle(sub, "check", "detail", BREAK_CHECK_VEX, mesh, rest, posed)
    err = _error(sub, "needs_skeleton", result, check, [
        "Connect the tree's skeleton (Hassan Tree Skeleton) to the second input.",
        "Connect a skeleton with stress to the third input (Tree Wind's or Tree Weight's second "
        "output, the same joints)."])
    sub.createNode("output", "output0").setInput(0, err)
    broken = sub.createNode("attribdelete", "broken_skeleton")
    for p in ("ptdel", "dtldel"):
        broken.parm(p).set("__*")
    broken.setInput(0, fall)
    out1 = sub.createNode("output", "output1")
    out1.parm("outputidx").set(1)
    out1.setInput(0, broken)
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_float("strength", "Strength", 40, 5, 100,
                        "The bending stress the wood takes before it breaks, in MPa (green wood 30 "
                        "to 50)."))
    parms.append(_float("strength_variation", "Strength Variation", 0.3, 0, 1,
                        "How much it differs from joint to joint (knots, cracks): weak spots break "
                        "first.", strict=True))
    parms.append(_float("dead_weakening", "Dead Weakening", 0.7, 0, 1,
                        "How much weaker dead wood (Tree Growth's dead) is.", strict=True))
    parms.append(_p(hou.IntParmTemplate, "min_level", "Min Level", 1, default_value=(1,), min=0,
                    max=4, help="The lowest branch level that can break: 1 keeps the trunk "
                    "standing, 0 lets it snap too."))
    parms.append(_p(hou.IntParmTemplate, "start_frame", "Start Frame", 1, default_value=(1,),
                    min=0, max=240, min_is_strict=False,
                    help="The frame from which stress counts."))
    parms.append(_p(hou.ToggleParmTemplate, "fall", "Fall", default_value=True,
                    help="Broken pieces fall; off keeps them where they broke."))
    parms.append(_float("air_drag", "Air Drag", 0.6, 0.05, 3,
                        "How fast air slows a falling piece (1/s).", disable_when="{ fall == 0 }"))
    parms.append(_float("tumble", "Tumble", 1, 0, 6,
                        "How fast a piece turns over on its own as it falls (radians per second).",
                        disable_when="{ fall == 0 }"))
    parms.append(_p(hou.IntParmTemplate, "seed", "Seed", 1, default_value=(0,), min=0, max=100,
                    help="Another set of weak spots and tumbles."))
    parms.append(_button("reset_cache", "Reset Cache", "reset_cache",
                         "Drop the stress kept from earlier frames."))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_break", "hassan_tree_break.hda", "Hassan Tree Break",
                  "SOP_kinefx-jointdeform", parms, BREAK_MODULE, HELP_BREAK, inputs=(3, 3))
    _labels(path, "hassan::tree_break", ["Labs Mesh Output", "Rest Skeleton", "Skeleton with Stress"],
            ["Broken Tree", "Broken Skeleton"])
    return path


def build_season(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_season")
    mesh = sub.indirectInputs()[0]
    side = _wrangle(sub, "leaf_side", "primitive", LEAF_SIDE_VEX, mesh)
    split = sub.createNode("splitpoints", "leaf_split")
    split.parm("useattrib").set(1)
    split.parm("attribname").set("__lf")
    split.parm("tol").set(0.5)
    split.setInput(0, side)
    rigid = _wrangle(sub, "leaves", "detail", RIGID_VEX, split)
    season = _wrangle(sub, "season", "detail", SEASON_VEX, rigid)
    land = _wrangle(sub, "land", "detail", SEASON_LAND_VEX, season)
    normals = _wrangle(sub, "season_vertex_n", "vertex", VERTEX_N_VEX, land)
    packed = _wrangle(sub, "season_packed", "primitive", PACKED_VEX, normals)
    sub.createNode("output", "output0").setInput(0, _clean(sub, "season_clean", packed))
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_float("autumn", "Autumn", 0, 0, 1,
                        "How far autumn has come: 0 summer, about 0.5 the most colour, 1 bare. "
                        "Animate it.", strict=True))
    parms.append(_float("order", "Order", 0.7, 0, 1,
                        "How much exposure decides when a leaf turns (0 all at random).", strict=True))
    parms.append(_float("variation", "Variation", 0.4, 0, 1,
                        "How far patches of the crown and single leaves are out of step.", strict=True))
    parms.append(_float("red", "Red", 0.5, 0, 1,
                        "How much red sunlit leaves make (maples a lot, birches none).", strict=True))
    parms.append(_p(hou.ToggleParmTemplate, "set_color", "Set Color", default_value=True,
                    help="Write the leaf colour to Cd."))
    parms.append(_float("fall_speed", "Fall Speed", 1, 0.2, 3,
                        "How fast a leaf drops once it flutters, in m/s (about 1)."))
    parms.append(_float("swing", "Swing", 1, 0, 2, "How far a falling leaf swings and rocks."))
    parms.append(_float("wind_speed", "Wind Speed", 2, 0, 20,
                        "The wind that carries falling leaves, in m/s (match Tree Wind's Speed)."))
    parms.append(_float("wind_direction", "Wind Direction", 0, 0, 360,
                        "Where it blows to, in degrees around Y: 0 is +X, 90 is -Z."))
    parms.append(_p(hou.ToggleParmTemplate, "keep_fallen", "Keep Fallen", default_value=True,
                    help="Leaves stay where they land; off removes them a second after."))
    parms.append(_p(hou.IntParmTemplate, "seed", "Seed", 1, default_value=(0,), min=0, max=100,
                    help="Another order of leaves."))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_season", "hassan_tree_season.hda", "Hassan Tree Season",
                  "SOP_kinefx-jointdeform", parms, MODULE, HELP_SEASON, inputs=(1, 1))
    _labels(path, "hassan::tree_season", ["Tree"], ["Tree in Season"])
    return path


def build_prune(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_prune")
    mesh, rest, grown, cutter = sub.indirectInputs()[:4]
    links = _links(sub, rest)
    pick = _wrangle(sub, "pick", "detail", PRUNE_VEX, links, grown, cutter)
    bind = _bind_net(sub, mesh, links)
    pts = _wrangle(sub, "cut_points", "point", PRUNE_POINT_VEX, bind, pick)
    prims = _wrangle(sub, "cut_prims", "primitive", PRUNE_PRIM_VEX, pts)
    ring = _wrangle(sub, "cut_ring", "point", PRUNE_EDGE_POINT_VEX, prims)
    split = sub.createNode("splitpoints", "cut_split")
    split.parm("useattrib").set(1)
    split.parm("attribname").set("__fv")
    split.parm("tol").set(0.5)
    split.setInput(0, ring)
    gone = _wrangle(sub, "cut_away", "primitive", PRUNE_REMOVE_VEX, split)
    edges = _wrangle(sub, "cut_edges", "detail", PRUNE_EDGES_VEX, gone)
    cap = sub.createNode("polyfill", "close_cuts")
    cap.parm("group").set("__cut")
    cap.parm("fillmode").set(0)
    cap.parm("completeloops").set(1)
    cap.parm("patchgrouptoggle").set(1)
    cap.parm("patchgroup").set("wound")
    cap.setInput(0, edges)
    sw = sub.createNode("switch", "caps")
    sw.parm("input").setExpression('ch("../close_cuts")')
    sw.setInput(0, edges)
    sw.setInput(1, cap)
    result = _clean(sub, "prune_clean", sw)
    check = _wrangle(sub, "check", "detail", PRUNE_CHECK_VEX, mesh, rest, grown)
    err = _error(sub, "needs_skeleton", result, check, [
        "Connect the tree's skeleton (Hassan Tree Skeleton) to the second input.",
        "The third input needs the same skeleton (Tree Growth's second output)."])
    sub.createNode("output", "output0").setInput(0, err)
    skel = _wrangle(sub, "pruned_skeleton", "point", PRUNE_SKELETON_VEX, rest, pick)
    out1 = sub.createNode("output", "output1")
    out1.parm("outputidx").set(1)
    out1.setInput(0, skel)
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_p(hou.IntParmTemplate, "max_level", "Max Level", 1, default_value=(10,), min=0,
                    max=6, help="Branches above this level go (0 leaves the trunk alone)."))
    parms.append(_float("lift_crown", "Lift Crown", 0, 0, 10,
                        "Branches that start lower than this above the tree's foot go, in meters."))
    parms.append(_float("thinning", "Thinning", 0, 0, 1,
                        "The part of the branches (from Thin Level up) that goes, picked at random.",
                        strict=True))
    parms.append(_p(hou.IntParmTemplate, "thin_level", "Thin Level", 1, default_value=(2,), min=1,
                    max=6, help="The lowest level Thinning picks from."))
    parms.append(_p(hou.ToggleParmTemplate, "remove_dead", "Remove Dead", default_value=False,
                    help="Branches Tree Growth says are dead go (third input)."))
    parms.append(_float("min_light", "Min Light", 0, 0, 1,
                        "Branches whose best lit part gets less light than this go (third input's "
                        "light; 0 off).", strict=True))
    parms.append(_p(hou.ToggleParmTemplate, "keep_inside", "Keep Inside", default_value=True,
                    help="With a cutter, keep what is inside it (off: keep what is outside)."))
    parms.append(_p(hou.StringParmTemplate, "cut_group", "Cut Group", 1, default_value=("",),
                    help="Joints of the rest skeleton to cut at (a group or point numbers)."))
    parms.append(_float("stub_length", "Stub Length", 0.05, 0, 0.5,
                        "How much of a cut branch stays past the wood it grows from, in meters."))
    parms.append(_p(hou.ToggleParmTemplate, "close_cuts", "Close Cuts", default_value=True,
                    help="Close each cut with a cap (group wound)."))
    parms.append(_p(hou.IntParmTemplate, "seed", "Seed", 1, default_value=(0,), min=0, max=100,
                    help="Another pick for Thinning."))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_prune", "hassan_tree_prune.hda", "Hassan Tree Prune",
                  "SOP_kinefx-jointdeform", parms, MODULE, HELP_PRUNE, inputs=(2, 4))
    _labels(path, "hassan::tree_prune", ["Labs Mesh Output", "Rest Skeleton", "Grown Skeleton",
                                         "Cutter"],
            ["Pruned Tree", "Pruned Skeleton"])
    return path


def build_export(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_export")
    mesh, rest, posed = sub.indirectInputs()[:3]
    links = _links(sub, rest)
    bind = _bind_net(sub, mesh, links)
    weights = _wrangle(sub, "capture_weights", "point", EXPORT_CAPTURE_VEX, bind, links)
    pcapt = _wrangle(sub, "capture_pose_data", "detail", EXPORT_PCAPT_VEX, weights, links)
    tup = sub.createNode("python", "capture_pose_tuples")
    tup.parm("python").set(EXPORT_TUPLE_PY.strip() + "\n")
    tup.setInput(0, pcapt)
    pack = sub.createNode("captureattribpack", "capture_pack")
    pack.setInput(0, tup)
    named = _wrangle(sub, "mesh_name", "primitive", 'if (s@name == "")\n    s@name = "tree";', pack)
    captured = _clean(sub, "captured_clean", named)
    rest_k = _clean(sub, "capture_pose_clean",
                    _wrangle(sub, "capture_pose", "detail", EXPORT_SKELETON_VEX, links, links))
    aim = _wrangle(sub, "target_aim", "detail", AIM_VEX, posed, links)
    attach = _wrangle(sub, "target_attach", "detail", ATTACH_VEX, aim, links)
    anim_k = _clean(sub, "animated_pose_clean",
                    _wrangle(sub, "animated_pose", "detail", EXPORT_SKELETON_VEX, attach, links))
    check = _wrangle(sub, "check", "detail", WIND_CHECK_VEX, mesh, rest, posed)
    err = _error(sub, "needs_skeleton", captured, check, [
        "Connect the tree's skeleton (Hassan Tree Skeleton) to the second input.",
        "The third input needs the same skeleton (the same joints, e.g. Tree Wind's second "
        "output)."])
    outs = []
    for i, (name, node) in enumerate((("captured_mesh", err), ("capture_pose_out", rest_k),
                                      ("animated_pose_out", anim_k))):
        o = sub.createNode("output", name)
        o.parm("outputidx").set(i)
        o.setInput(0, node)
        outs.append(o)
    rop = sub.createNode("kinefx::rop_fbxcharacteroutput", "fbx")
    rop.parm("skingeosop").set("../" + outs[0].name())
    rop.parm("captureposesop").set("../" + outs[1].name())
    rop.parm("animatedposesop").set("../" + outs[2].name())
    rop.parm("outputfilepath").setExpression('chs("../fbx_file")', hou.exprLanguage.Hscript)
    rop.parm("cliprangemode").set(1)
    rop.parm("f1").setExpression('ch("../f1")')
    rop.parm("f2").setExpression('ch("../f2")')
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(hou.StringParmTemplate("fbx_file", "FBX File", 1, default_value=("$HIP/fbx/$OS.fbx",),
                                        string_type=hou.stringParmType.FileReference,
                                        file_type=hou.fileType.Any, help="Where Save FBX writes."))
    parms.append(hou.FloatParmTemplate("f", "Start/End", 2, default_value=(1, 240),
                                       default_expression=("$FSTART", "$FEND"),
                                       naming_scheme=hou.parmNamingScheme.Base1,
                                       help="The frames Save FBX writes."))
    parms.append(_button("save_fbx", "Save FBX", "save_fbx",
                         "Writes the tree and its motion over Start/End to the FBX file."))
    parms.append(_p(hou.ToggleParmTemplate, "library", "Copy to Library", default_value=False,
                    help="Save FBX also copies the FBX into a folder of its name in the library folder."))
    parms.append(_p(hou.StringParmTemplate, "library_dir", "Library Folder", 1,
                    default_value=("$BACKPACK/ASSETS/Models/Foliages",),
                    string_type=hou.stringParmType.FileReference, file_type=hou.fileType.Directory,
                    help="A model folder of the Backpack library.", disable_when="{ library == 0 }"))
    parms.append(_p(hou.ToggleParmTemplate, "thumbnail", "Render Thumbnail", default_value=True,
                    help="A preview for Backpack, rendered with Karma.", disable_when="{ library == 0 }"))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_export", "hassan_tree_export.hda", "Hassan Tree Export",
                  "SOP_kinefx-jointdeform", parms, EXPORT_MODULE, HELP_EXPORT, inputs=(3, 3))
    _labels(path, "hassan::tree_export", ["Labs Mesh Output", "Rest Skeleton", "Skeleton to Export"],
            ["Captured Mesh", "Capture Pose", "Animated Pose"])
    return path


def build_forest(geo) -> str:
    sub = geo.createNode("subnet", "hassan_forest_wind")
    mesh, rest, spots, posed = sub.indirectInputs()[:4]
    links = _links(sub, rest)
    area = _wrangle(sub, "leaf_area", "detail", LEAF_AREA_VEX, links, links, mesh)
    pts = _wrangle(sub, "tree_points", "point", FOREST_POINTS_VEX, spots)
    begin = sub.createNode("block_begin", "each_tree")
    begin.parm("method").set("piece")
    begin.setInput(0, pts)
    place = _wrangle(sub, "place", "detail", FOREST_PLACE_VEX, area, begin)
    wind = _wrangle(sub, "wind", "detail", WIND_VEX, place, posed)
    tree = _deform_net(sub, mesh, links, wind)
    skel = sub.createNode("attribdelete", "skeleton_in_wind")
    for q in ("ptdel", "dtldel"):
        skel.parm(q).set("__*")
    skel.setInput(0, wind)
    mark = _wrangle(sub, "mark_skeleton", "point", FOREST_SKEL_VEX, skel)
    both = sub.createNode("merge", "tree_and_skeleton")
    both.setInput(0, tree)
    both.setInput(1, mark)
    turn = sub.createNode("xform", "to_its_point")
    bp = "../" + begin.name()
    turn.parm("ry").setExpression('point("%s", 0, "__yaw", 0)' % bp)
    turn.parm("scale").setExpression('point("%s", 0, "__scale", 0)' % bp)
    for i, a in enumerate("xyz"):
        turn.parm("t" + a).setExpression('point("%s", 0, "P", %d)' % (bp, i))
    turn.setInput(0, both)
    num = _wrangle(sub, "number", "primitive", FOREST_MOVE_VEX, turn, begin)
    end = sub.createNode("block_end", "each_tree_end")
    end.parm("itermethod").set("pieces")
    end.parm("method").set("merge")
    end.parm("class").set("point")
    end.parm("useattrib").set(0)
    end.parm("blockpath").set(bp)
    end.parm("templatepath").set(bp)
    begin.parm("blockpath").set("../" + end.name())
    end.setInput(0, num)
    trees = sub.createNode("blast", "trees")
    trees.parm("group").set("__skel")
    trees.parm("grouptype").set(3)
    trees.setInput(0, end)
    skels = sub.createNode("blast", "skeletons")
    skels.parm("group").set("__skel")
    skels.parm("grouptype").set(3)
    skels.parm("negate").set(1)
    skels.setInput(0, end)
    outs = []
    for name, node in (("trees_clean", trees), ("skeletons_clean", skels)):
        g = sub.createNode("groupdelete", name)
        g.parm("group1").set("__skel")
        g.setInput(0, node)
        outs.append(g)
    check = _wrangle(sub, "check", "detail", FOREST_CHECK_VEX, mesh, rest, spots)
    err = _error(sub, "needs_inputs", outs[0], check, [
        "Connect the tree's skeleton (Hassan Tree Skeleton) to the second input.",
        "Connect points where the trees stand to the third input."])
    sub.createNode("output", "output0").setInput(0, err)
    out1 = sub.createNode("output", "output1")
    out1.parm("outputidx").set(1)
    out1.setInput(0, outs[1])
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_float("speed", "Speed", 8, 0, 40, "The mean wind speed at 10 m, in m/s."))
    parms.append(_float("direction", "Direction", 0, 0, 360,
                        "Where the wind blows to, in degrees around Y: 0 is +X, 90 is -Z."))
    parms.append(_float("gustiness", "Gustiness", 0.35, 0, 1,
                        "How strong the gusts are next to the mean wind (turbulence intensity)."))
    parms.append(_float("gust_size", "Gust Size", 12, 0.5, 80,
                        "How big a gust is, in meters: the size of what moves trees together."))
    parms.append(_float("stiffness", "Stiffness", 8, 0.5, 20,
                        "The wood's Young's modulus in GPa (green wood 5 to 12)."))
    parms.append(_float("damping", "Damping", 0.12, 0.01, 0.5,
                        "How fast a swing dies down (damping ratio; trees 0.05 to 0.3).", strict=True))
    parms.append(_float("flutter", "Leaf Flutter", 1, 0, 2, "How much leaves twist on their own."))
    parms.append(_p(hou.ToggleParmTemplate, "random_yaw", "Random Turn", default_value=False,
                    help="Turn every tree at random about Y instead of by its orient."))
    parms.append(_p(hou.IntParmTemplate, "seed", "Seed", 1, default_value=(0,), min=0, max=100,
                    help="Another wind (and other random turns)."))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::forest_wind", "hassan_forest_wind.hda", "Hassan Forest Wind",
                  "SOP_kinefx-jointdeform", parms, MODULE, HELP_FOREST, inputs=(3, 4))
    _labels(path, "hassan::forest_wind", ["Labs Mesh Output", "Rest Skeleton", "Tree Points",
                                          "Skeleton to Blow On"],
            ["Trees in Wind", "Skeletons in Wind"])
    return path


def build_roots(geo) -> str:
    sub = geo.createNode("subnet", "hassan_tree_roots")
    rest = sub.indirectInputs()[0]
    grow = sub.createNode("python", "grow_roots")
    grow.parm("python").set(ROOTS_PY.strip() + "\n")
    grow.setInput(0, rest)
    sweep = sub.createNode("sweep::2.0", "root_tubes")
    sweep.parm("surfaceshape").set(1)
    sweep.parm("radius").set(1)
    sweep.parm("cols").setExpression('ch("../sides")')
    sweep.parm("endcaptype").set(1)
    sweep.parm("computeuvs").set(1)
    sweep.setInput(0, grow)
    check = _wrangle(sub, "check", "detail", ROOTS_CHECK_VEX, rest, rest)
    err = _error(sub, "needs_skeleton", sweep, check, [
        "Connect the tree's skeleton (Hassan Tree Skeleton) to the input."])
    sub.createNode("output", "output0").setInput(0, err)
    out1 = sub.createNode("output", "output1")
    out1.parm("outputidx").set(1)
    out1.setInput(0, grow)
    sub.layoutChildren()

    parms = hou.ParmTemplateGroup()
    parms.append(_p(hou.IntParmTemplate, "main_roots", "Main Roots", 1, default_value=(7,), min=1,
                    max=16, help="How many roots leave the trunk's foot."))
    parms.append(_float("spread", "Spread", 1.5, 0.3, 4,
                        "How far roots reach, as a part of the crown's reach."))
    parms.append(_float("depth", "Depth", 0.5, 0.05, 3,
                        "How deep the soil feeds roots: attraction points thin out by e every this "
                        "many meters."))
    parms.append(_p(hou.ToggleParmTemplate, "tap_root", "Tap Root", default_value=False,
                    help="A root going straight down under the trunk."))
    parms.append(_float("tap_depth", "Tap Depth", 2, 0.2, 8, "How deep it goes, in meters.",
                        disable_when="{ tap_root == 0 }"))
    parms.append(_p(hou.IntParmTemplate, "attractors", "Attractors", 1, default_value=(2500,),
                    min=100, max=20000, help="How many attraction points: more makes more, finer "
                    "roots."))
    parms.append(_float("segment_length", "Segment Length", 0.12, 0.02, 0.5,
                        "How far a root tip grows at a time, in meters."))
    parms.append(_float("influence", "Influence", 10, 3, 30, "How far a tip feels the soil, in "
                        "segments."))
    parms.append(_float("straightness", "Straightness", 0.6, 0, 3, "How much a root keeps its way."))
    parms.append(_float("gravitropism", "Gravitropism", 0.15, 0, 2, "How much roots lean down."))
    parms.append(_float("flare", "Flare", 0.4, 0, 1,
                        "How far the thick roots near the trunk rise out of the ground.", strict=True))
    parms.append(_float("min_radius", "Min Radius", 0.004, 0.0005, 0.05,
                        "The thinnest root the mesh draws."))
    parms.append(_p(hou.IntParmTemplate, "sides", "Sides", 1, default_value=(8,), min=3, max=24,
                    help="The sides of the root tubes."))
    parms.append(_p(hou.IntParmTemplate, "max_steps", "Max Steps", 1, default_value=(250,), min=10,
                    max=2000, help="How many times the roots grow at most."))
    parms.append(_p(hou.IntParmTemplate, "seed", "Seed", 1, default_value=(0,), min=0, max=100,
                    help="Another root system."))
    path = _asset(sub, "hassan::tree_roots", "hassan_tree_roots.hda", "Hassan Tree Roots",
                  "SOP_kinefx-jointdeform", parms, MODULE, HELP_ROOTS, inputs=(1, 1))
    _labels(path, "hassan::tree_roots", ["Rest Skeleton"], ["Roots", "Root Curves"])
    return path


def build() -> list:
    geo = hou.node("/obj").createNode("geo", "build_hassan_tree")
    paths = [build_skeleton(geo), build_deform(geo), build_growth(geo), build_wind(geo),
             build_weight(geo), build_break(geo), build_season(geo),
             build_prune(geo), build_roots(geo), build_forest(geo), build_export(geo)]
    geo.destroy()
    return paths


if __name__ == "__main__":
    for p in build():
        print("wrote", p)
    shutil.rmtree(os.path.join(OTLS, "backup"), ignore_errors=True)
