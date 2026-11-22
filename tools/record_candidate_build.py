"""Record the candidate binary, linked backend and build input hashes."""
import argparse
import json
from pathlib import Path

from build_deps import ROOT, capture, sha256

INPUTS = ("CMakeLists.txt", "CMakePresets.json", "src/backend.cpp", "src/backend.hpp",
          "src/dimacs.cpp", "src/dimacs.hpp", "src/main.cpp")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("build_type")
    args = parser.parse_args()
    record = {
        "source_commit_at_build": capture(["git", "rev-parse", "HEAD"]),
        "build_type": args.build_type,
        "binary_sha256": sha256(args.binary),
        "cadical_library_sha256": sha256(args.library),
        "source_files": {name: sha256(ROOT / name) for name in INPUTS},
    }
    output = args.binary.with_name("candidate-build.json")
    temporary = output.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(output)


if __name__ == "__main__":
    main()
