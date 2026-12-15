#!/usr/bin/env python3
"""Check whether STEP/STP files look like one importable solid, not an assembly."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def inspect_step(path: Path) -> dict[str, int | str | bool]:
    text = path.read_text(errors="ignore")
    product = text.count("PRODUCT(")
    brep = text.count("MANIFOLD_SOLID_BREP")
    assembly = text.count("NEXT_ASSEMBLY_USAGE_OCCURRENCE")
    return {
        "path": str(path),
        "PRODUCT": product,
        "MANIFOLD_SOLID_BREP": brep,
        "NEXT_ASSEMBLY_USAGE_OCCURRENCE": assembly,
        "single_object": product == 1 and brep == 1 and assembly == 0,
    }


def print_text(result: dict[str, int | str | bool]) -> None:
    print(result["path"])
    print(f"PRODUCT {result['PRODUCT']}")
    print(f"MANIFOLD_SOLID_BREP {result['MANIFOLD_SOLID_BREP']}")
    print(f"NEXT_ASSEMBLY_USAGE_OCCURRENCE {result['NEXT_ASSEMBLY_USAGE_OCCURRENCE']}")
    print(f"single_object {result['single_object']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step_files", nargs="+", help="Path(s) to .stp or .step files")
    parser.add_argument("--json", action="store_true", help="Print JSON results")
    args = parser.parse_args()

    results = []
    status = 0
    for raw_path in args.step_files:
        path = Path(raw_path).expanduser().resolve()
        if not path.exists():
            print(f"error: file not found: {path}", file=sys.stderr)
            status = 2
            continue
        result = inspect_step(path)
        results.append(result)
        if not result["single_object"]:
            status = 1

    if args.json:
        print(json.dumps(results, indent=2, sort_keys=True))
    else:
        for index, result in enumerate(results):
            if index:
                print()
            print_text(result)

    return status


if __name__ == "__main__":
    raise SystemExit(main())
