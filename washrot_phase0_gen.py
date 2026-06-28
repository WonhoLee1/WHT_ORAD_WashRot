#!/usr/bin/env python3
"""
washrot_phase0_gen.py
Phase 0: Drum RBODY (fixed) + long wash cloth in S-zigzag shape, gravity drop only.
Self-contact (TYPE25) prevents cloth self-penetration.

Units: kg / mm / ms
  stress = GPa = kg/(mm*ms^2)
  gravity = mm/ms^2  (9810 mm/s^2 = 9810/1e6 mm/ms^2 = 9.81e-3 mm/ms^2)

Output:
  washrot_phase0_0000.rad  (starter)
  washrot_phase0_0001.rad  (engine)
"""
import math
import os

# ------------------------------------------------------------
# PARAMETERS
# ------------------------------------------------------------
R_DRUM     = 250.0   # drum inner radius [mm]
L_DRUM     = 500.0   # drum length [mm]
N_THETA    = 80      # circumferential divisions
N_Z        = 25      # axial divisions
N_R_CAP    = 5       # radial rings in bottom cap

# Cloth: long zigzag S-shape (above drum, no interference)
W_CLOTH         = 300.0   # cloth width (X) [mm]
H_CLOTH_SECTION = 400.0   # each fold section length (Y) [mm]
N_SECTIONS      = 3       # number of S-fold sections
H_CLOTH_TOTAL   = H_CLOTH_SECTION * N_SECTIONS  # total cloth length 1200mm
Z_CLOTH_BASE    = 600.0   # lowest Z of cloth [mm] (100mm above drum top L_DRUM=500)
FOLD_HEIGHT     = 100.0   # Z offset between fold layers [mm]
NX_CLOTH        = 30      # cloth X divisions per section
NY_CLOTH        = 40      # cloth Y divisions per section
T_CLOTH         = 0.5     # cloth shell thickness [mm]

GAP_25          = 1.0     # TYPE7 contact gap (drum-cloth) [mm]
GAP_SELF        = 0.5     # TYPE25 self-contact gap [mm]
FRIC_25         = 0.0     # friction coefficient (0 for Phase 0; 0.3 for Phase 1+)

DT_SCALE   = 0.90
DT_MIN     = 1.0e-5  # [ms]
T_STOP_P0  = 500.0   # Phase 0 stop time [ms]
T_STOP_P1  = 3500.0  # Phase 1 stop time [ms]

GRAV_Z     = -9.81e-3   # [mm/ms^2]  (9810 mm/s^2 / 1e6 ms^2/s^2)
OMEGA_MAX  = 0.012566   # max angular velocity [rad/ms] = 2 rev/s

# Phase selector: 0 = gravity drop only; 1 = add RBODY rotation (ramp 500-1500ms)
PHASE      = 0

OUT_DIR    = os.path.dirname(os.path.abspath(__file__))

# ------------------------------------------------------------
# MESH GENERATION
# ------------------------------------------------------------

def build_drum(start_nid=1):
    """
    Parametric drum mesh: cylindrical wall + bottom cap.
    Returns:
      nodes      : list of (x, y, z), node ID = index + start_nid
      wall_quads : list of (n1,n2,n3,n4) 1-based IDs
      cap_trias  : list of (n1,n2,n3)   1-based IDs
      cap_quads  : list of (n1,n2,n3,n4) 1-based IDs
      n_nodes    : total number of nodes added
    """
    nodes = []

    # ------------------------------------------------------------ cylindrical wall ------------------------------------------------------------
    for iz in range(N_Z + 1):
        z = iz * L_DRUM / N_Z
        for it in range(N_THETA):
            theta = 2.0 * math.pi * it / N_THETA
            nodes.append((R_DRUM * math.cos(theta),
                          R_DRUM * math.sin(theta), z))

    # wall_nid: returns absolute 1-based node ID
    def wall_nid(iz, it):
        return start_nid + iz * N_THETA + (it % N_THETA)

    wall_quads = []
    for iz in range(N_Z):
        for it in range(N_THETA):
            wall_quads.append((wall_nid(iz,   it),
                               wall_nid(iz,   it + 1),
                               wall_nid(iz+1, it + 1),
                               wall_nid(iz+1, it)))

    # ------------------------------------------------------------ bottom cap ------------------------------------------------------------
    n_wall = (N_Z + 1) * N_THETA   # nodes used so far

    cap_center_id = start_nid + n_wall
    nodes.append((0.0, 0.0, 0.0))  # center

    # Inner rings (r=R_DRUM*ir/N_R_CAP, ir=1..N_R_CAP-1)
    inner_ring_base = []   # start_nid of each inner ring
    for ir in range(1, N_R_CAP):
        r = R_DRUM * ir / N_R_CAP
        ring_base = start_nid + len(nodes)
        inner_ring_base.append(ring_base)
        for it in range(N_THETA):
            theta = 2.0 * math.pi * it / N_THETA
            nodes.append((r * math.cos(theta), r * math.sin(theta), 0.0))

    def cap_ring_nid(ir, it):
        """ir=0: center, ir=1..N_R_CAP-1: inner rings, ir=N_R_CAP: wall Z=0"""
        it = it % N_THETA
        if ir == 0:
            return cap_center_id
        elif ir < N_R_CAP:
            return inner_ring_base[ir - 1] + it
        else:                             # ir == N_R_CAP
            return wall_nid(0, it)        # reuse wall Z=0 nodes

    cap_trias = []
    for it in range(N_THETA):
        cap_trias.append((cap_ring_nid(0, it),
                          cap_ring_nid(1, it),
                          cap_ring_nid(1, it + 1)))

    cap_quads = []
    for ir in range(1, N_R_CAP):
        for it in range(N_THETA):
            cap_quads.append((cap_ring_nid(ir,   it),
                              cap_ring_nid(ir,   it + 1),
                              cap_ring_nid(ir+1, it + 1),
                              cap_ring_nid(ir+1, it)))

    return nodes, wall_quads, cap_trias, cap_quads, len(nodes)


def build_cloth(start_nid):
    """
    Long cloth in S-zigzag shape: N_SECTIONS folded panels alternating Z.
    Section layout (side view, Y-Z plane):
      Section 0: Y=[0, H_CLOTH_SECTION], Z = Z_CLOTH_BASE
      Section 1: Y=[H, 2H],              Z = Z_CLOTH_BASE + FOLD_HEIGHT
      Section 2: Y=[2H, 3H],             Z = Z_CLOTH_BASE
    Returns: nodes, quads, n_nodes
    """
    nodes = []
    nx1 = NX_CLOTH + 1
    ny1 = NY_CLOTH + 1

    for sec in range(N_SECTIONS):
        z_sec = Z_CLOTH_BASE + (FOLD_HEIGHT if sec % 2 == 1 else 0.0)
        y_base = sec * H_CLOTH_SECTION
        for iy in range(ny1):
            y = y_base + iy * H_CLOTH_SECTION / NY_CLOTH
            for ix in range(nx1):
                x = -W_CLOTH / 2.0 + ix * W_CLOTH / NX_CLOTH
                nodes.append((x, y, z_sec))

    def cloth_nid(ix, iy, sec):
        offset = sec * ny1 * nx1
        return start_nid + offset + iy * nx1 + ix

    quads = []
    for sec in range(N_SECTIONS):
        for iy in range(NY_CLOTH):
            for ix in range(NX_CLOTH):
                quads.append((cloth_nid(ix,   iy,   sec),
                              cloth_nid(ix+1, iy,   sec),
                              cloth_nid(ix+1, iy+1, sec),
                              cloth_nid(ix,   iy+1, sec)))

    return nodes, quads, len(nodes)


# ------------------------------------------------------------
# RAD FORMAT HELPERS
# ------------------------------------------------------------

def fmt_node(nid, x, y, z):
    return f"{nid:10d}{x:20.9E}{y:20.9E}{z:20.9E}"

def fmt_quad(eid, n1, n2, n3, n4):
    return f"{eid:10d}{n1:10d}{n2:10d}{n3:10d}{n4:10d}"

def fmt_tria(eid, n1, n2, n3):
    return f"{eid:10d}{n1:10d}{n2:10d}{n3:10d}"

def fmt_grnod_line(ids):
    return "".join(f"{i:10d}" for i in ids)


# ------------------------------------------------------------
# STARTER FILE WRITER
# ------------------------------------------------------------

def write_starter(path,
                  drum_nodes, drum_wall_quads, drum_cap_trias, drum_cap_quads,
                  cloth_nodes, cloth_quads,
                  drum_start_nid, cloth_start_nid,
                  cap_center_id, drum_master_grnod_id=2):
    """
    Write washrot_phase0_0000.rad (starter file).

    Part IDs:
      1 = drum wall    (MAT 2, PROP 2)
      2 = drum cap     (MAT 2, PROP 2)
      3 = wash cloth   (MAT 1, PROP 1)

    GRNOD 1 = all drum nodes (via /GRNOD/PART parts 1+2)
    GRNOD 2 = cap center node only (for BCS: fix drum RBODY)

    RBODY 1  = drum (Grnod=1, master=cap_center_id at 0,0,0)
    BCS 1    = fix all 6 DOF of drum master node (Grnod=2)

    SURF 1 = drum (parts 1+2)
    SURF 2 = cloth (part 3)

    INTER TYPE25/1 = surf1 (drum master) vs surf2 (cloth slave)
    """

    # All nodes: drum first, then cloth
    all_drum_nids_start = drum_start_nid
    all_drum_nids_end   = drum_start_nid + len(drum_nodes) - 1
    all_cloth_nids_start = cloth_start_nid
    all_cloth_nids_end   = cloth_start_nid + len(cloth_nodes) - 1

    total_nodes = len(drum_nodes) + len(cloth_nodes)

    # Element ID ranges
    wall_eid_start = 1
    wall_eid_end   = len(drum_wall_quads)
    cap_tria_start = wall_eid_end + 1
    cap_tria_end   = cap_tria_start + len(drum_cap_trias) - 1
    cap_quad_start = cap_tria_end + 1
    cap_quad_end   = cap_quad_start + len(drum_cap_quads) - 1
    cloth_eid_start = cap_quad_end + 1
    cloth_eid_end   = cloth_eid_start + len(cloth_quads) - 1

    lines = []
    W = lines.append  # shorthand

    # ------------------------------------------------------------ header ------------------------------------------------------------
    W("#RADIOSS STARTER")
    W("#")
    W("# WashRot Phase 0: drum RBODY + cloth, gravity drop only")
    W("# Units: kg / mm / ms")
    W("#")
    W("/BEGIN")
    W("WashRot_Phase0")
    W("      2022         0")
    W("                  kg                  mm                  ms")
    W("                  kg                  mm                  ms")

    # ------------------------------------------------------------ control ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  CONTROL CARDS")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/ANALY")
    W("#    N2D3D     INTEG   IPARITH      ISUB")
    W("         0         0         0         0")
    W("/DEF_SHELL")
    W("#  S_HOURG   S_SSTRN   S_THICK   S_PLAST    S_STRN    I_SH3N")
    W("         0         0         0         0         0         0")
    W("/DT/NODA/CST")
    W(f"#{' Tscale':>19} {'DTmin':>20}")
    W(f"  {DT_SCALE:18.3f}  {DT_MIN:18.6E}")

    # ------------------------------------------------------------ functions (stress-strain for LAW158) ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  FUNCTIONS")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/FUNCT/1")
    W("Warp_stress_vs_strain")
    W("# strain     stress[GPa]")
    fabric_curve = [
        (0.000,  0.00000E+00),
        (0.020,  3.00000E-06),
        (0.050,  5.00000E-05),
        (0.100,  5.00000E-04),
        (0.150,  2.00000E-03),
        (0.200,  8.00000E-03),
        (0.250,  3.00000E-02),
    ]
    for s, sig in fabric_curve:
        W(f"{s:20.6f}{sig:20.6E}")

    W("/FUNCT/2")
    W("Weft_stress_vs_strain")
    W("# strain     stress[GPa]")
    for s, sig in fabric_curve:
        W(f"{s:20.6f}{sig:20.6E}")

    W("/FUNCT/3")
    W("Shear_stress_vs_angle")
    W("# angle[rad]  shear_stress[GPa]")
    shear_curve = [
        (0.000,  0.00000E+00),
        (0.262,  5.00000E-06),
        (0.524,  1.00000E-05),
        (0.785,  5.00000E-05),
        (1.047,  2.00000E-04),
    ]
    for a, tau in shear_curve:
        W(f"{a:20.6f}{tau:20.6E}")

    # Ramp function (for Phase 1 rotation, defined here for completeness)
    W("/FUNCT/10")
    W("Rotation_Ramp_Phase1")
    W("# time[ms]   factor")
    for t, f in [(0.0, 0.0), (500.0, 0.0), (1500.0, 1.0), (3500.0, 1.0)]:
        W(f"{t:20.6f}{f:20.6f}")

    # ------------------------------------------------------------ materials ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  MATERIALS")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")

    # MAT 1: ELAST (wash cloth for Phase 0 gravity-drop only)
    # FABR_A/LAW158 both cause engine EOF in RST read; use ELAST to confirm engine works.
    # LAW158 will be restored for Phase 1 after engine compatibility is confirmed.
    W("/MAT/ELAST/1")
    W("Wash_Cloth_Cotton")
    W("#              RHO")
    W("      8.00000E-07")
    W("#                E                NU")
    W("      1.00000E-04      3.00000E-01")

    # MAT 2: ELAST (drum steel - RBODY, property irrelevant but required)
    W("/MAT/ELAST/2")
    W("Steel_Drum_RBODY")
    W("#              RHO")
    W("      7.83000E-06")
    W("#                E                NU")
    W("      2.00000E-01      3.00000E-01")

    # ------------------------------------------------------------ properties ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  PROPERTIES")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")

    # PROP 1: SHELL (cloth - using same prop as drum for Phase 0 ELAST test)
    W("/PROP/SHELL/1")
    W("Wash_Cloth_Prop")
    W("#   Ishell    Ismstr     Ish3n")
    W("         4         0         0")
    W("#                 hm                  hf                  hr                  dm                  dn")
    W("                   0                   0                   0                   0                   0")
    W(f"#{'N':>8}{'Istrain':>10}{'Thick':>20}{'Ashear':>20}{'Ithick':>10}{'Iplas':>6}")
    W(f"{'1':>9}{'0':>10}{T_CLOTH:20.4f}{'0.833':>20}{'0':>10}{'0':>6}")

    # PROP 2: SHELL (drum - RBODY, standard shell compatible with ELAST)
    W("/PROP/SHELL/2")
    W("Drum_Shell_Prop")
    W("#   Ishell    Ismstr     Ish3n")
    W("         4         0         0")
    W("#                 hm                  hf                  hr                  dm                  dn")
    W("                   0                   0                   0                   0                   0")
    W("#        N   Istrain               Thick              Ashear              Ithick     Iplas")
    W(f"{'1':>9}{'0':>10}{'3.0':>20}{'0.833':>20}{'0':>14}{'0':>6}")

    # ------------------------------------------------------------ nodes ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  NODES")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/NODE")
    W(f"#{'Node ID':>9}{'X':>20}{'Y':>20}{'Z':>20}")

    # Drum nodes
    for i, (x, y, z) in enumerate(drum_nodes):
        W(fmt_node(drum_start_nid + i, x, y, z))

    # Cloth nodes
    for i, (x, y, z) in enumerate(cloth_nodes):
        W(fmt_node(cloth_start_nid + i, x, y, z))

    # ------------------------------------------------------------ parts + elements ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  PARTS AND ELEMENTS")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")

    # PART 1: Drum wall (QUAD4)
    W("/PART/1")
    W("Drum_Wall")
    W("#  Prop_ID   Mat_ID  Subsets_ID")
    W("         2         2         0")
    W("/SHELL/1")
    W("#  Elem_ID      N1      N2      N3      N4")
    for eid, (n1, n2, n3, n4) in enumerate(drum_wall_quads, start=wall_eid_start):
        W(fmt_quad(eid, n1, n2, n3, n4))

    # PART 2: Drum bottom cap
    W("/PART/2")
    W("Drum_Cap")
    W("#  Prop_ID   Mat_ID  Subsets_ID")
    W("         2         2         0")
    # Cap TRIA3 (SH3N)
    W("/SH3N/2")
    W("#  Elem_ID      N1      N2      N3")
    for eid, (n1, n2, n3) in enumerate(drum_cap_trias, start=cap_tria_start):
        W(fmt_tria(eid, n1, n2, n3))
    # Cap QUAD4
    W("/SHELL/2")
    W("#  Elem_ID      N1      N2      N3      N4")
    for eid, (n1, n2, n3, n4) in enumerate(drum_cap_quads, start=cap_quad_start):
        W(fmt_quad(eid, n1, n2, n3, n4))

    # PART 3: Wash cloth
    W("/PART/3")
    W("Wash_Cloth")
    W("#  Prop_ID   Mat_ID  Subsets_ID")
    W("         1         1         0")
    W("/SHELL/3")
    W("#  Elem_ID      N1      N2      N3      N4")
    for eid, (n1, n2, n3, n4) in enumerate(cloth_quads, start=cloth_eid_start):
        W(fmt_quad(eid, n1, n2, n3, n4))

    # ------------------------------------------------------------ node groups ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  NODE GROUPS")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")

    # GRNOD 1: all drum nodes (via parts)
    W("/GRNOD/PART/1")
    W("Drum_All_Nodes")
    W("         1         2")

    # GRNOD 2: drum cap center node only (for BCS)
    W("/GRNOD/NODE/2")
    W("Drum_Master_Node")
    W(f"{cap_center_id:10d}")

    # ------------------------------------------------------------ rigid body ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  RIGID BODY")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/RBODY/1")
    W("Drum_RBODY")
    W("#     RBID     ISENS     NSKEW    ISPHER                MASS   Gnod_id     IKREM      ICOG   Surf_id")
    W(f"{cap_center_id:10d}{'0':>10}{'0':>10}{'0':>10}{'0':>20}{'1':>10}{'0':>10}{'0':>10}{'0':>10}")
    W("#                Jxx                 Jyy                 Jzz")
    W("                   0                   0                   0")
    W("#                Jxy                 Jyz                 Jxz")
    W("                   0                   0                   0")
    W("#  Ioptoff               Ifail")
    W("         0                   0")

    # ------------------------------------------------------------ boundary conditions ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  BOUNDARY CONDITIONS (Phase 0: drum fixed)")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/BCS/1")
    W("Drum_Fixed" + ("_Phase0" if PHASE == 0 else "_Phase1_no_Rz"))
    W("#  Tra rot   skew_ID  grnod_ID")
    # Phase 0: all 6 DOFs fixed.  Phase 1: allow Rz (rot digit = 110)
    bcs_rot = "111" if PHASE == 0 else "110"
    W(f"   111 {bcs_rot}         0         2")

    # ------------------------------------------------------------ surfaces for contact ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  SURFACES")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/SURF/PART/1")
    W("Drum_Surface")
    W("         1         2")

    W("/SURF/PART/2")
    W("Cloth_Surface")
    W("         3")

    # ------------------------------------------------------------ contact ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  CONTACT (TYPE7: cloth slave nodes vs drum master surface)")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/INTER/TYPE7/1")
    W("Drum_Cloth_Contact")
    W("#  Slav_id   Mast_id      Istf      Ithe      Igap     Multi      Ibag      Idel     Icurv      Iadm")
    W(f"{'2':>10}{'1':>10}{'4':>10}{'0':>10}{'0':>10}{'0':>10}{'0':>10}{'0':>10}{'0':>10}{'0':>10}")
    W("#          GAP_SCALE             GAP_MAX             FPENMAX")
    W(f"{'1':>20}{'0':>20}{'0':>20}")
    W("#              STMIN               STMAX")
    W(f"{'0':>20}{'0':>20}{'0':>20}")
    W(f"#              STFAC                FRIC             GAP_MIN              Tstart               Tstop")
    W(f"{'0':>20}{FRIC_25:>20.2f}{GAP_25:>20.4f}{'0':>20}{'0':>20}")
    W("#     I_BC                        INACTI               VIS_S               VIS_F              BUMULT")
    W(f"{'000':>10}{'5':>30}{'0':>20}{'0':>20}{'0':>20}")
    W("#    Ifric    Ifiltr               Xfreq     Iform")
    W(f"{'0':>10}{'0':>10}{'0':>20}{'0':>10}")

    # TYPE25 self-contact: surf_ID1 == surf_ID2 → automatic self-contact
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  SELF-CONTACT (TYPE25: cloth self-contact)")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/INTER/TYPE25/2")
    W("Cloth_Self_Contact")
    W("# surf_ID1  surf_ID2      Istf      Ithe      Igap   Irem_i2                Idel     Iedge")
    W(f"{'2':>10}{'2':>10}{'4':>10}{'0':>10}{'2':>10}{'1':>10}{' ':>10}{'1000':>10}{'1000':>10}")
    W("# grnd_IDs                     Gap_scale          %mesh_size           Gap_max_s           Gap_max_m")
    W(f"{'0':>10}{' ':>10}{1.0:>20.10E}{0.4:>20.10E}{1.0E30:>20.10E}{1.0E30:>20.10E}")
    W("#              Stmin               Stmax     Igap0    Ishape          Edge_angle")
    W(f"{0.0:>20.10E}{0.0:>20.10E}{'0':>10}{'1':>10}{135.0:>20.10E}")
    W("#              Stfac                Fric                                  Tstart               Tstop")
    W(f"{0.0:>20.10E}{FRIC_25:>20.10E}{' ':>20}{0.0:>20.10E}{1.0E30:>20.10E}")
    W("#      IBC               IVIS2    Inacti                VISs    Ithick                          Pmax")
    W(f"{' ':>7}{'0':>1}{'0':>1}{'0':>1}{' ':>10}{'0':>10}{'5':>10}{0.05:>20.10E}{'0':>10}{' ':>10}{1.0E30:>20.10E}")
    W("#    Ifric    Ifiltr               Xfreq             sens_ID                                 fric_ID")
    W(f"{'0':>10}{'0':>10}{1.0:>20.10E}{' ':>10}{'0':>10}{' ':>30}{'0':>10}")

    # ------------------------------------------------------------ gravity ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  GRAVITY FUNCTION (constant -Z acceleration in mm/ms^2)")
    W("/FUNCT/100")
    W("Gravity_Z_constant")
    W("#                  X                   Y")
    W(f"{'0.0':>20}  {GRAV_Z:>18.6f}")
    W(f"{'5000.0':>20}  {GRAV_Z:>18.6f}")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  GRAVITY (new format: DIR=Z, Ifunct=100, Gnod_id=0=all nodes)")
    W("/GRAV/1")
    W("Gravity")
    W("#   Ifunct       DIR     Iskew   Isensor   Gnod_id                       Scale_x             Scale_y")
    W(f"{'100':>10}{'Z':>10}{'0':>10}{'0':>10}{'0':>10}{'1':>30}{'1':>20}")

    if PHASE >= 1:
        # ------------------------------------------------------------------ imposed velocity for RBODY rotation (Phase 1+) --
        W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
        W("#  IMPOSED VELOCITY on RBODY master node (Phase 1): Rz = OMEGA_MAX * funct10(t)")
        W("/IMPVEL/1")
        W("RBODY_Rotation_Z")
        W("#funct_IDT       Dir   skew_ID sensor_ID  grnod_ID  frame_ID     Icoor")
        W(f"{'10':>10}{'ZZ':>10}{'0':>10}{'0':>10}{'2':>10}{'0':>10}{'0':>10}")
        W("#           Ascale_x            Fscale_Y              Tstart               Tstop")
        W(f"{'0':>20}{OMEGA_MAX:>20.6f}{'0':>20}{'0':>20}")

    # ------------------------------------------------------------ time-history output requests ------------------------------------------------------------
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("#  TIME-HISTORY OUTPUT")
    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/TH/PART/1")
    W("Energy_TH")
    W("#     var1      var2      var3      var4")
    W("IE        KE        HE")
    W("#     Obj1      Obj2      Obj3")
    W("         1         2         3")

    W("/TH/INTER/1")
    W("Drum_Cloth_TH")
    W("#     var1")
    W("DEF")
    W("#     Obj1")
    W("         1")

    W("/TH/INTER/2")
    W("Cloth_Self_TH")
    W("#     var1")
    W("DEF")
    W("#     Obj1")
    W("         2")

    W("#---1----|----2----|----3----|----4----|----5----|----6----|----7----|")
    W("/END")

    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print(f"Starter written: {path}")
    print(f"  Nodes: {len(drum_nodes) + len(cloth_nodes)}")
    print(f"  Elements: {len(drum_wall_quads) + len(drum_cap_trias) + len(drum_cap_quads) + len(cloth_quads)}")


# ------------------------------------------------------------
# ENGINE FILE WRITER
# ------------------------------------------------------------

def write_engine(path):
    lines = []
    W = lines.append

    W("#RADIOSS ENGINE")
    W("#")
    W("# WashRot Phase 0 Engine: gravity drop, 0 to 500 ms")
    W("#")
    T_STOP = T_STOP_P0 if PHASE == 0 else T_STOP_P1
    phase_tag = f"Phase{PHASE}"
    W(f"/RUN/WashRot_{phase_tag}/1/")
    W(f"  {T_STOP:.3f}")
    W("/DT/NODA/CST")
    W(f"  {DT_SCALE:.2f}  {DT_MIN:.1E}")
    W("/PRINT/-1000")
    W("/TFILE")
    W("       1.0")
    W("/ANIM/DT")
    W("       0.0      10.0")
    W("/ANIM/VECT/DISP")
    W("/ANIM/SHELL/EPSP")
    W("/ANIM/SHELL/VONM")
    W("/END")

    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print(f"Engine written:  {path}")


# ------------------------------------------------------------
# MAIN
# ------------------------------------------------------------

def main():
    print("=== WashRot Phase 0 Deck Generator ===")
    print(f"Drum: R={R_DRUM}mm, L={L_DRUM}mm, N_THETA={N_THETA}, N_Z={N_Z}")
    print(f"Cloth: S-zigzag {N_SECTIONS} sections, {W_CLOTH}x{H_CLOTH_TOTAL}mm")
    print(f"  Z base={Z_CLOTH_BASE}mm, fold height={FOLD_HEIGHT}mm, mesh={W_CLOTH/NX_CLOTH:.1f}mm")
    print(f"  Self-contact: TYPE25, gap={GAP_SELF}mm")

    # Build drum mesh (node IDs start at 1)
    drum_nodes, wall_quads, cap_trias, cap_quads, n_drum = build_drum(start_nid=1)
    cap_center_id = (N_Z + 1) * N_THETA + 1   # first cap node = cap center

    # Build cloth mesh (node IDs start after drum)
    cloth_start = 1 + n_drum
    cloth_nodes, cloth_quads, n_cloth = build_cloth(start_nid=cloth_start)

    print(f"\nMesh summary:")
    print(f"  Drum nodes:  {n_drum:6d}  (IDs 1..{n_drum})")
    print(f"  Cloth nodes: {n_cloth:6d}  (IDs {cloth_start}..{cloth_start+n_cloth-1})")
    print(f"  Total nodes: {n_drum + n_cloth:6d}")
    print(f"  Drum wall QUAD4: {len(wall_quads)}")
    print(f"  Drum cap TRIA3:  {len(cap_trias)}")
    print(f"  Drum cap QUAD4:  {len(cap_quads)}")
    print(f"  Cloth QUAD4:     {len(cloth_quads)}")
    print(f"  Cap center node ID: {cap_center_id}")

    starter_path = os.path.join(OUT_DIR, "washrot_phase0_0000.rad")
    engine_path  = os.path.join(OUT_DIR, "washrot_phase0_0001.rad")

    write_starter(
        path=starter_path,
        drum_nodes=drum_nodes,
        drum_wall_quads=wall_quads,
        drum_cap_trias=cap_trias,
        drum_cap_quads=cap_quads,
        cloth_nodes=cloth_nodes,
        cloth_quads=cloth_quads,
        drum_start_nid=1,
        cloth_start_nid=cloth_start,
        cap_center_id=cap_center_id,
    )

    write_engine(engine_path)
    print("\nDone. Run: python run_phase0.py")


if __name__ == "__main__":
    main()
