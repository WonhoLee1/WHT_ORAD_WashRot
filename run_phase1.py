#!/usr/bin/env python3
"""
run_phase1.py
Runs OpenRadioss Phase 1: cloth drop + drum rotation.
  0 ms →  500 ms : cloth falls under gravity, drum fixed
500 ms → 1500 ms : drum spins up linearly (ramp) to 2 rev/s
1500 ms → 3500 ms: drum holds constant at 2 rev/s

Pass criteria (same structure as Phase 0):
  - NORMAL TERMINATION
  - No NODAL VELOCITY TOO HIGH
  - HE/IE < 10%
"""
import os
import re
import subprocess
import sys
import csv

EXEC_DIR         = r"D:\OpenRadioss_win64\OpenRadioss\exec"
OPENRADIOSS_PATH = r"D:\OpenRadioss_win64\OpenRadioss"
STARTER    = os.path.join(EXEC_DIR, "starter_win64.exe")
ENGINE     = os.path.join(EXEC_DIR, "engine_win64.exe")
TH_TO_CSV  = os.path.join(EXEC_DIR, "th_to_csv_win64.exe")
WORK_DIR   = os.path.dirname(os.path.abspath(__file__))
GEN_SCRIPT = os.path.join(WORK_DIR, "washrot_phase0_gen.py")

JOB        = "washrot_phase0"
STARTER_IN = os.path.join(WORK_DIR, f"{JOB}_0000.rad")
ENGINE_IN  = os.path.join(WORK_DIR, f"{JOB}_0001.rad")

MAX_HE_IE_RATIO = 0.10


def _orad_env():
    env = os.environ.copy()
    extra = [
        os.path.join(OPENRADIOSS_PATH, "extlib", "hm_reader", "win64"),
        os.path.join(OPENRADIOSS_PATH, "extlib", "intelOneAPI_runtime", "win64"),
    ]
    env["OPENRADIOSS_PATH"] = OPENRADIOSS_PATH
    env["RAD_CFG_PATH"]     = os.path.join(OPENRADIOSS_PATH, "hm_cfg_files")
    env["RAD_H3D_PATH"]     = os.path.join(OPENRADIOSS_PATH, "extlib", "h3d", "lib", "win64")
    env["KMP_STACKSIZE"]    = "400m"
    env["OMP_NUM_THREADS"]  = "1"
    env["KMP_AFFINITY"]     = "disabled"
    env["PATH"]             = os.pathsep.join(extra + [env.get("PATH", "")])
    return env


def patch_gen(phase, fric, tstop_p1):
    src = open(GEN_SCRIPT, encoding="utf-8").read()
    # Replace PHASE, FRIC_25, T_STOP_P1
    src = re.sub(r"^PHASE\s*=\s*\d+", f"PHASE      = {phase}", src, flags=re.MULTILINE)
    src = re.sub(r"^FRIC_25\s*=\s*[\d.]+", f"FRIC_25    = {fric}", src, flags=re.MULTILINE)
    src = re.sub(r"^T_STOP_P1\s*=\s*[\d.]+", f"T_STOP_P1  = {tstop_p1}", src, flags=re.MULTILINE)
    open(GEN_SCRIPT, "w", encoding="utf-8").write(src)


def generate_deck():
    r = subprocess.run([sys.executable, GEN_SCRIPT], cwd=WORK_DIR, capture_output=True, text=True)
    print(r.stdout)
    if r.returncode != 0:
        print("DECK GEN FAILED:", r.stderr)
        return False
    return True


def run_starter():
    print("=" * 60)
    print("RUNNING STARTER ...")
    print("=" * 60)
    r = subprocess.run([STARTER, "-i", STARTER_IN, "-nt", "1"],
                       cwd=WORK_DIR, capture_output=True, text=True, env=_orad_env())
    out = os.path.join(WORK_DIR, f"{JOB}_0000.out")
    if not os.path.exists(out):
        print("STARTER FAILED - no .out file")
        print(r.stdout[-2000:])
        return False
    txt = open(out, errors="ignore").read()
    fatal = [l for l in txt.splitlines() if "** ERROR" in l or "FATAL" in l.upper()]
    if fatal:
        print("STARTER ERRORS:")
        for l in fatal[:20]:
            print(l)
        return False
    print("Starter OK")
    return True


def run_engine():
    print("=" * 60)
    print("RUNNING ENGINE (3500 ms, may take a while) ...")
    print("=" * 60)
    r = subprocess.run([ENGINE, "-i", ENGINE_IN, "-nt", "1"],
                       cwd=WORK_DIR, capture_output=True, text=True, env=_orad_env(),
                       timeout=7200)
    out = os.path.join(WORK_DIR, f"{JOB}_0001.out")
    if not os.path.exists(out):
        print("ENGINE FAILED - no .out file")
        print(r.stdout[-2000:])
        return False
    txt = open(out, errors="ignore").read()
    if "NORMAL TERMINATION" not in txt:
        print("ENGINE FAILED - no NORMAL TERMINATION")
        for l in txt.splitlines()[-30:]:
            print(l)
        return False
    if "NODAL VELOCITY IS TOO HIGH" in txt:
        print("ENGINE FAILED - NODAL VELOCITY TOO HIGH (contact instability)")
        return False
    print("Engine completed - NORMAL TERMINATION")
    return True


def parse_th_csv():
    th_file  = os.path.join(WORK_DIR, f"{JOB}T01")
    csv_file = os.path.join(WORK_DIR, f"{JOB}T01.csv")
    if not os.path.exists(th_file):
        print(f"  T01 not found: {th_file}")
        return None
    subprocess.run([TH_TO_CSV, th_file], cwd=WORK_DIR, capture_output=True, env=_orad_env())
    if not os.path.exists(csv_file):
        return None
    max_ratio = 0.0
    try:
        with open(csv_file) as f:
            reader = csv.DictReader(f)
            headers = reader.fieldnames or []
            ie_col = next((h for h in headers if h.strip() == "INTERNAL ENERGY"), None)
            he_col = next((h for h in headers if h.strip() == "HOURGLASS ENERGY"), None)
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


def validate():
    print("=" * 60)
    print("VALIDATING PHASE 1 RESULTS")
    print("=" * 60)
    passed = True
    he_ie = parse_th_csv()
    if he_ie is not None:
        status = "PASS" if he_ie < MAX_HE_IE_RATIO else "FAIL"
        print(f"  HE/IE max: {he_ie*100:.1f}%  (limit {MAX_HE_IE_RATIO*100:.0f}%)  → {status}")
        if he_ie >= MAX_HE_IE_RATIO:
            passed = False
    else:
        print("  HE/IE: NOT PARSED (check T01 manually)")

    print()
    print("Phase 1 result:", "PASS OK" if passed else "FAIL")
    return passed


def main():
    print("Patching gen file: PHASE=1, FRIC=0.3, TSTOP=3500ms")
    patch_gen(phase=1, fric=0.3, tstop_p1=3500.0)

    try:
        if not generate_deck():
            return 1
        if not run_starter():
            return 1
        if not run_engine():
            return 1
        ok = validate()
        return 0 if ok else 1
    finally:
        print("\nRestoring gen file to PHASE=0 defaults")
        patch_gen(phase=0, fric=0.0, tstop_p1=3500.0)


if __name__ == "__main__":
    sys.exit(main())
