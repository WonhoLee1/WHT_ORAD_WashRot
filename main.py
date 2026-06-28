#!/usr/bin/env python3
"""
main.py
Top-level runner for WashRot OpenRadioss simulation.

Build order (RALPLAN approved):
  Phase 0 → Phase 1 → Phase 2 → Modularization

Usage:
  python main.py --phase 0          # run Phase 0 only
  python main.py --phase 1          # run Phase 1 (requires Phase 0 pass)
  python main.py --phase 2          # run Phase 2 (requires Phase 1 pass)
  python main.py --all              # run all phases sequentially
  python main.py --generate-only    # generate decks without running solver
"""
import argparse
import sys
import os

WORK_DIR = os.path.dirname(os.path.abspath(__file__))


def phase0():
    print("\n" + "=" * 60)
    print("PHASE 0: Cloth drop under gravity (no rotation)")
    print("=" * 60)
    import run_phase0
    return run_phase0.main()


def phase1():
    print("\n" + "=" * 60)
    print("PHASE 1: TYPE25 contact + RBODY rotation")
    print("=" * 60)
    # Phase 1 generator not yet implemented
    # Will be developed after Phase 0 passes
    print("Phase 1 not yet implemented. Run Phase 0 first.")
    print("After Phase 0 passes, Phase 1 adds:")
    print("  - RBODY rotation via /IMPVEL + /FUNCT/10 ramp")
    print("  - Full TYPE25 drum-cloth contact (already in Phase 0)")
    print("  - Timeline: 0-500ms drop, 500-1500ms ramp, 1500-3500ms constant")
    return 1


def phase2():
    print("\n" + "=" * 60)
    print("PHASE 2: Add TYPE7 self-contact (gap=0.25mm)")
    print("=" * 60)
    print("Phase 2 not yet implemented. Run Phase 1 first.")
    return 1


def generate_only():
    """Generate deck files without running the solver."""
    import importlib.util
    gen_path = os.path.join(WORK_DIR, "washrot_phase0_gen.py")
    spec = importlib.util.spec_from_file_location("phase0_gen", gen_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main()
    return 0


def main():
    parser = argparse.ArgumentParser(description="WashRot OpenRadioss runner")
    grp = parser.add_mutually_exclusive_group()
    grp.add_argument("--phase", type=int, choices=[0, 1, 2],
                     help="Run specific phase")
    grp.add_argument("--all", action="store_true",
                     help="Run all phases sequentially")
    grp.add_argument("--generate-only", action="store_true",
                     help="Generate deck files only, do not run solver")
    args = parser.parse_args()

    os.chdir(WORK_DIR)

    if args.generate_only:
        return generate_only()
    elif args.all:
        rc = phase0()
        if rc != 0:
            print("\nPhase 0 failed — stopping.")
            return rc
        rc = phase1()
        if rc != 0:
            return rc
        return phase2()
    elif args.phase == 0:
        return phase0()
    elif args.phase == 1:
        return phase1()
    elif args.phase == 2:
        return phase2()
    else:
        # Default: generate + run Phase 0
        print("No phase specified. Running Phase 0 (default).")
        return phase0()


if __name__ == "__main__":
    sys.exit(main())
