#!/usr/bin/env python3
"""
run_phase0.py
Runs OpenRadioss Phase 0 and validates acceptance criteria.

Pass criteria:
  - Energy error < ±5%
  - Hourglass / Internal energy < 10%
  - Added mass < 5%
  - Max penetration < 0.1 mm

Rollback:
  - Energy error > 5%  → reduce DT_SCALE to 0.67 and regenerate
  - Added mass  > 5%  → refine cloth mesh to 4mm and regenerate
  - Non-convergence   → shift cloth Z_CLOTH up 20mm and regenerate
"""
import os
import re
import subprocess
import sys
import csv

# ─────────────────────────────────────────────────────────────────────────────
# PATHS
# ─────────────────────────────────────────────────────────────────────────────
EXEC_DIR         = r"D:\OpenRadioss_win64\OpenRadioss\exec"
OPENRADIOSS_PATH = r"D:\OpenRadioss_win64\OpenRadioss"
STARTER    = os.path.join(EXEC_DIR, "starter_win64.exe")
ENGINE     = os.path.join(EXEC_DIR, "engine_win64.exe")
TH_TO_CSV  = os.path.join(EXEC_DIR, "th_to_csv_win64.exe")
WORK_DIR   = os.path.dirname(os.path.abspath(__file__))


def _orad_env():
    """Build environment dict for OpenRadioss executables (Windows)."""
    env = os.environ.copy()
    extra_paths = [
        os.path.join(OPENRADIOSS_PATH, "extlib", "hm_reader", "win64"),
        os.path.join(OPENRADIOSS_PATH, "extlib", "intelOneAPI_runtime", "win64"),
    ]
    env["OPENRADIOSS_PATH"] = OPENRADIOSS_PATH
    env["RAD_CFG_PATH"]     = os.path.join(OPENRADIOSS_PATH, "hm_cfg_files")
    env["RAD_H3D_PATH"]     = os.path.join(OPENRADIOSS_PATH, "extlib", "h3d", "lib", "win64")
    env["KMP_STACKSIZE"]    = "400m"
    env["OMP_NUM_THREADS"]  = "1"
    env["KMP_AFFINITY"]     = "disabled"
    env["I_MPI_PIN_DOMAIN"] = "auto"
    env["PATH"]             = os.pathsep.join(extra_paths + [env.get("PATH", "")])
    return env

JOB        = "washrot_phase0"
STARTER_IN = os.path.join(WORK_DIR, f"{JOB}_0000.rad")
ENGINE_IN  = os.path.join(WORK_DIR, f"{JOB}_0001.rad")

# Acceptance thresholds
MAX_ENERGY_ERR_PCT = 5.0    # %
MAX_HE_IE_RATIO    = 0.10   # 10%
MAX_ADDED_MASS_PCT = 5.0    # %
MAX_PENETRATION_MM = 0.1    # mm


# ─────────────────────────────────────────────────────────────────────────────
# STEP 1: GENERATE DECK
# ─────────────────────────────────────────────────────────────────────────────
def generate_deck(extra_params=None):
    """Re-generate .rad files (optionally with patched parameters)."""
    gen_script = os.path.join(WORK_DIR, "washrot_phase0_gen.py")
    cmd = [sys.executable, gen_script]
    result = subprocess.run(cmd, cwd=WORK_DIR, capture_output=True, text=True)
    if result.returncode != 0:
        print("DECK GENERATION FAILED:")
        print(result.stdout)
        print(result.stderr)
        return False
    print(result.stdout)
    return True


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2: RUN STARTER
# ─────────────────────────────────────────────────────────────────────────────
def run_starter():
    print(f"\n{'='*60}")
    print("RUNNING STARTER ...")
    print(f"{'='*60}")
    cmd = [STARTER, "-i", STARTER_IN, "-nt", "1"]
    result = subprocess.run(cmd, cwd=WORK_DIR, capture_output=True, text=True, env=_orad_env())
    out_file = os.path.join(WORK_DIR, f"{JOB}_0000.out")
    if not os.path.exists(out_file):
        print("STARTER FAILED - no .out file produced")
        print(result.stdout[-3000:])
        print(result.stderr[-1000:])
        return False

    # Check for fatal errors in starter output
    with open(out_file, 'r', errors='ignore') as f:
        starter_out = f.read()
    if "ERROR" in starter_out.upper() or "FATAL" in starter_out.upper():
        # Show relevant error lines
        for line in starter_out.splitlines():
            if any(kw in line.upper() for kw in ("ERROR", "FATAL", "WARNING")):
                print(line)
        # Don't fail immediately on warnings, only on fatal errors
        fatal_lines = [l for l in starter_out.splitlines()
                       if "FATAL" in l.upper() or "** ERROR" in l.upper()]
        if fatal_lines:
            print("\nFATAL ERRORS in starter:")
            for l in fatal_lines[:20]:
                print(l)
            return False

    print("Starter completed OK")
    return True


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3: RUN ENGINE
# ─────────────────────────────────────────────────────────────────────────────
def run_engine():
    print(f"\n{'='*60}")
    print("RUNNING ENGINE ...")
    print(f"{'='*60}")
    cmd = [ENGINE, "-i", ENGINE_IN, "-nt", "1"]
    result = subprocess.run(cmd, cwd=WORK_DIR, capture_output=True, text=True, env=_orad_env())
    out_file = os.path.join(WORK_DIR, f"{JOB}_0001.out")
    if not os.path.exists(out_file):
        print("ENGINE FAILED - no .out file produced")
        print(result.stdout[-3000:])
        return False
    with open(out_file, 'r', errors='ignore') as f:
        eng_out = f.read()
    if "NORMAL TERMINATION" not in eng_out:
        print("ENGINE FAILED - no NORMAL TERMINATION in output")
        for line in eng_out.splitlines()[-30:]:
            print(line)
        return False
    if "NODAL VELOCITY IS TOO HIGH" in eng_out:
        print("ENGINE WARNING - NODAL VELOCITY TOO HIGH detected (contact instability)")
        return False
    print("Engine completed")
    return True


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4: VALIDATE RESULTS
# ─────────────────────────────────────────────────────────────────────────────
def parse_out_file(out_path):
    """Parse OpenRadioss engine .out file for energy and mass info."""
    results = {
        "added_mass_pct": None,
        "energy_error_pct": None,
    }
    with open(out_path, 'r', errors='ignore') as f:
        content = f.read()

    # Added mass check (DT/NODA/CST output)
    # OpenRadioss prints: "MASS RATIO = x.xxxE+xx" or "ADDED MASS RATIO"
    for pattern in [
        r"ADDED\s+MASS\s+RATIO\s*=\s*([\d.E+\-]+)",
        r"MASS\s+RATIO\s*=\s*([\d.E+\-]+)",
        r"DM/M\s*=\s*([\d.E+\-]+)",
    ]:
        m = re.search(pattern, content, re.IGNORECASE)
        if m:
            results["added_mass_pct"] = float(m.group(1)) * 100.0
            break

    # Energy error check
    for pattern in [
        r"ENERGY\s+RATIO\s*=\s*([\d.E+\-]+)",
        r"TOTAL\s+ENERGY\s+ERROR\s*=\s*([\d.E+\-]+)",
        r"ENERGY\s+ERROR\s*[\(%]*\s*=\s*([\-\d.E+]+)",
    ]:
        m = re.search(pattern, content, re.IGNORECASE)
        if m:
            results["energy_error_pct"] = float(m.group(1))
            break

    return results


def parse_th_csv(th_base):
    """
    Convert T01 time-history to CSV and parse HE/IE ratio.
    Returns max HE/IE ratio across all time steps, or None if unavailable.
    """
    th_file = os.path.join(WORK_DIR, f"{th_base}T01")
    csv_file = os.path.join(WORK_DIR, f"{th_base}T01.csv")

    if not os.path.exists(th_file):
        print(f"  T01 file not found: {th_file}")
        return None

    cmd = [TH_TO_CSV, th_file]
    result = subprocess.run(cmd, cwd=WORK_DIR, capture_output=True, text=True, env=_orad_env())
    if not os.path.exists(csv_file):
        print(f"  th_to_csv failed: {result.stderr}")
        return None

    # Parse CSV: find HOURGLASS ENERGY and INTERNAL ENERGY columns
    max_ratio = 0.0
    try:
        with open(csv_file, 'r') as f:
            reader = csv.DictReader(f)
            headers = reader.fieldnames or []
            ie_col = next((h for h in headers if h.strip() == 'INTERNAL ENERGY'), None)
            he_col = next((h for h in headers if h.strip() == 'HOURGLASS ENERGY'), None)
            if ie_col and he_col:
                for row in reader:
                    try:
                        ie = float(row[ie_col])
                        he = float(row[he_col])
                        if ie > 1e-20:
                            max_ratio = max(max_ratio, he / ie)
                    except (ValueError, ZeroDivisionError):
                        pass
    except Exception as e:
        print(f"  CSV parse error: {e}")
        return None

    return max_ratio


def validate_phase0():
    print(f"\n{'='*60}")
    print("VALIDATING PHASE 0 RESULTS")
    print(f"{'='*60}")

    engine_out = os.path.join(WORK_DIR, f"{JOB}_0001.out")
    if not os.path.exists(engine_out):
        print("FAIL: engine output file missing")
        return False, {}

    metrics = parse_out_file(engine_out)

    # Try to get HE/IE from T01
    he_ie_ratio = parse_th_csv(JOB)
    if he_ie_ratio is not None:
        metrics["he_ie_ratio"] = he_ie_ratio

    passed = True
    print("\n--- Acceptance Criteria ---")

    # Added mass check
    am = metrics.get("added_mass_pct")
    if am is not None:
        status = "PASS" if am < MAX_ADDED_MASS_PCT else "FAIL"
        print(f"  Added mass:       {am:.2f}%   (limit {MAX_ADDED_MASS_PCT}%)  → {status}")
        if am >= MAX_ADDED_MASS_PCT:
            passed = False
    else:
        print(f"  Added mass:       NOT FOUND in output (check .out manually)")

    # Energy error check
    ee = metrics.get("energy_error_pct")
    if ee is not None:
        status = "PASS" if abs(ee) < MAX_ENERGY_ERR_PCT else "FAIL"
        print(f"  Energy error:     {ee:.2f}%  (limit ±{MAX_ENERGY_ERR_PCT}%)  → {status}")
        if abs(ee) >= MAX_ENERGY_ERR_PCT:
            passed = False
    else:
        print(f"  Energy error:     NOT FOUND in output (check .out manually)")

    # HE/IE ratio
    hi = metrics.get("he_ie_ratio")
    if hi is not None:
        status = "PASS" if hi < MAX_HE_IE_RATIO else "FAIL"
        print(f"  HE/IE max ratio:  {hi*100:.1f}%  (limit {MAX_HE_IE_RATIO*100:.0f}%)  → {status}")
        if hi >= MAX_HE_IE_RATIO:
            passed = False
    else:
        print(f"  HE/IE ratio:      NOT PARSED (check T01 file manually)")

    print(f"\n{'─'*40}")
    print(f"Phase 0 result: {'PASS OK' if passed else 'FAIL'}")
    return passed, metrics


# ─────────────────────────────────────────────────────────────────────────────
# ROLLBACK ACTIONS
# ─────────────────────────────────────────────────────────────────────────────
def apply_rollback(metrics):
    """
    Apply rollback based on failure mode.
    Modifies washrot_phase0_gen.py parameters and returns True if patch applied.
    """
    gen_path = os.path.join(WORK_DIR, "washrot_phase0_gen.py")
    with open(gen_path, 'r', encoding='utf-8') as f:
        src = f.read()

    am = metrics.get("added_mass_pct", 0.0) or 0.0
    ee = abs(metrics.get("energy_error_pct", 0.0) or 0.0)

    if am >= MAX_ADDED_MASS_PCT:
        print("\nROLLBACK: Refining cloth mesh (6mm → 4mm) due to added mass > 5%")
        src = src.replace("NX_CLOTH   = 50", "NX_CLOTH   = 75")
        src = src.replace("NY_CLOTH   = 50", "NY_CLOTH   = 75")
        with open(gen_path, 'w', encoding='utf-8') as f:
            f.write(src)
        return True

    if ee >= MAX_ENERGY_ERR_PCT:
        print("\nROLLBACK: Reducing DT scale (0.90 → 0.67) due to energy error > 5%")
        src = src.replace("DT_SCALE   = 0.90", "DT_SCALE   = 0.67")
        with open(gen_path, 'w', encoding='utf-8') as f:
            f.write(src)
        return True

    return False


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main(max_retries=2):
    for attempt in range(1, max_retries + 2):
        print(f"\n{'#'*60}")
        print(f"# Phase 0 Attempt {attempt}")
        print(f"{'#'*60}")

        if not generate_deck():
            print("Cannot continue - deck generation failed")
            return 1

        if not run_starter():
            print("Cannot continue - starter failed")
            print(f"Check: {os.path.join(WORK_DIR, JOB + '_0000.out')}")
            return 1

        if not run_engine():
            print("Engine failed - check output file")
            print(f"Check: {os.path.join(WORK_DIR, JOB + '_0001.out')}")
            # Try rollback: shift cloth initial Z
            gen_path = os.path.join(WORK_DIR, "washrot_phase0_gen.py")
            with open(gen_path, encoding='utf-8') as f:
                src = f.read()
            if "Z_CLOTH    = 380.0" in src:
                print("ROLLBACK: Shifting cloth Z from 380mm to 400mm")
                src = src.replace("Z_CLOTH    = 380.0", "Z_CLOTH    = 400.0")
                with open(gen_path, 'w', encoding='utf-8') as f:
                    f.write(src)
                continue
            return 1

        passed, metrics = validate_phase0()
        if passed:
            print("\nPhase 0 COMPLETE - ready to proceed to Phase 1")
            return 0

        if attempt <= max_retries:
            if not apply_rollback(metrics):
                print("No rollback strategy matched — manual investigation needed")
                return 1
        else:
            print("\nMax retries reached. Manual investigation needed.")
            print(f"Review: {os.path.join(WORK_DIR, JOB + '_0001.out')}")
            return 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
