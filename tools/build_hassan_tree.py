"""Builds the Hassan Tree SOPs for trees made with the SideFX Labs tree tools:

    otls/hassan_tree_skeleton.hda  "Hassan Tree Skeleton" (hassan::tree_skeleton)
    otls/hassan_tree_deform.hda    "Hassan Tree Deform"   (hassan::tree_deform)
    otls/hassan_tree_growth.hda    "Hassan Tree Growth"   (hassan::tree_growth)

    hython tools/build_hassan_tree.py

Run it with Houdini 20.5. Tree Skeleton turns a Labs tree's curves into a KineFX skeleton (a chain
of joints along each branch, each branch's first joint parented to the joint it grows from). Tree
Deform moves a Labs tree's mesh with that skeleton once its joints are moved (Rig Pose, a Rig
Wrangle, Vellum, ...): every point follows the joints of its own branch, leaves and packed pieces
stay rigid. Tree Growth grows the tree: branches lengthen from their tips and sprout when their
parent has grown past them, wood thickens by the pipe model, leaves unfold last.
"""

import os
import shutil

import hou

from build_hassan_pipeline import OTLS, _asset, _p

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
// Leaves and packed pieces move as a whole, held where they attach.
string g = chs("../leaf_group");
string tn = primintrinsic(0, "typename", @primnum);
if ((g != "" && inprimgroup(0, g, @primnum)) || startswith(tn, "Packed"))
    foreach (int pt; primpoints(0, @primnum))
        setpointgroup(0, "__rigid", pt, 1);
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

# A leaf is held at its point nearest its branch.
ANCHOR_VEX = r'''
if (i@__rigid && i@__own) {
    int pc = i@__piece;
    int c = findattribvalcount(0, "point", "__piece", pc);
    float best = 1e30;
    for (int i = 0; i < c; i++) {
        int q = findattribval(0, "point", "__piece", pc, i);
        float d = point(0, "__ld", q);
        if (d < best) {
            best = d;
            v@__A = point(0, "P", q);
        }
    }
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
if (j0 >= 0) {
    int j1 = i@__j1;
    float t = f@__t;
    vector G0 = point(1, "P", j0), G1 = point(1, "P", j1);
    matrix3 X0 = point(1, "transform", j0), X1 = point(1, "transform", j1);
    vector A = lerp(G0 + v@__o0 * X0, G1 + v@__o1 * X1, t);
    matrix3 Mn = ident();
    if (i@__rigid) {
        float s0 = 1, s1 = 1;
        if (haspointattrib(1, "attach_scale")) {
            s0 = point(1, "attach_scale", j0);
            s1 = point(1, "attach_scale", j1);
        }
        float ls = lerp(s0, s1, t);
        matrix3 Q = qconvert(slerp(quaternion(ortho(X0)), quaternion(ortho(X1)), t));
        matrix3 R = transpose(qconvert(p@__qr)) * Q;
        @P = A + v@__d * Q * ls;
        Mn = R;
        3@__R = R * ls;
    } else {
        matrix3 Xr0 = point(2, "transform", j0), Xr1 = point(2, "transform", j1);
        matrix3 M = safe_invert(Xr0) * X0 * (1 - t) + safe_invert(Xr1) * X1 * t;
        float w = f@__w;
        if (w < 1) {
            // the collar: blended with where the parent's wood takes it
            int k0 = i@__k0, k1 = i@__k1;
            float u = f@__u;
            vector H0 = point(1, "P", k0), H1 = point(1, "P", k1);
            matrix3 Y0 = point(1, "transform", k0), Y1 = point(1, "transform", k1);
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

# Input 0: the rest skeleton with its links. When each joint is reached, in tree time: a shoot
# lengthens at its own speed (thinner shoots slower, Apical Dominance), a branch starts from its
# bud once its parent's tip has passed it and the bud has waited (Bud Delay).
TIMING_VEX = r'''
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
    float speed = pow(max(rb / rmax, 1e-3), dom);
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
POSE_VEX = r'''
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
    float unfold = t >= bj ? 1.0 : 0.0;
    if (tau > 0)
        unfold = smooth(0.0, 1.0, (t - bj) / tau);
    setpointattrib(0, "attach_scale", j, unfold * start);
}
'''

GROWTH_CHECK_VEX = r'''
i@__err = npoints(1) == 0 ? 1 : 0;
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

Seed:
    #id: seed
    The bud delays.

Rigid Group:
    #id: leaf_group
    Primitives that move as a whole (the Leaf Generator puts its cards in `leaf`).
"""

MODULE = "import hou\n"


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


def _deform_net(sub, mesh, rest_links, target):
    """The Tree Deform network: `mesh` moved from `rest_links` (the rest skeleton with its
    links) to `target`. Returns the deformed mesh."""
    rigid = _wrangle(sub, "rigid", "primitive", RIGID_VEX, mesh)
    pieces = sub.createNode("connectivity", "pieces")
    pieces.parm("attribname").set("__piece")
    pieces.setInput(0, rigid)
    chain = _wrangle(sub, "bind_chain", "point", CHAIN_VEX, pieces, rest_links)
    anchor = _wrangle(sub, "bind_anchor", "point", ANCHOR_VEX, chain)
    bind = _wrangle(sub, "bind", "point", BIND_VEX, anchor, rest_links)
    aim = _wrangle(sub, "target_aim", "detail", AIM_VEX, target, rest_links)
    attach = _wrangle(sub, "target_attach", "detail", ATTACH_VEX, aim, rest_links)
    deform = _wrangle(sub, "deform", "point", DEFORM_VEX, bind, attach, rest_links)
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
    timing = _wrangle(sub, "timing", "detail", TIMING_VEX, links)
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
    parms.append(_p(hou.IntParmTemplate, "seed", "Seed", 1, default_value=(0,), min=0, max=100,
                    help="The bud delays."))
    parms.append(_leaf_group())
    path = _asset(sub, "hassan::tree_growth", "hassan_tree_growth.hda", "Hassan Tree Growth",
                  "SHELF_tree_seed", parms, MODULE, HELP_GROWTH, inputs=(1, 2))
    _labels(path, "hassan::tree_growth", ["Labs Mesh Output", "Tree Skeleton"],
            ["Grown Tree", "Grown Skeleton"])
    return path


def build() -> list:
    geo = hou.node("/obj").createNode("geo", "build_hassan_tree")
    paths = [build_skeleton(geo), build_deform(geo), build_growth(geo)]
    geo.destroy()
    return paths


if __name__ == "__main__":
    for p in build():
        print("wrote", p)
    shutil.rmtree(os.path.join(OTLS, "backup"), ignore_errors=True)
