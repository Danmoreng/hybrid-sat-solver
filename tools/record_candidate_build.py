"""Record the candidate binary, linked backend and build input hashes."""
import argparse
import json
from pathlib import Path

from build_deps import ROOT, capture, sha256

INPUTS = ("CMakeLists.txt", "CMakePresets.json",
          *(path.relative_to(ROOT).as_posix() for path in sorted((ROOT / "src").rglob("*"))
            if path.suffix in {".cpp", ".hpp"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("build_type")
    parser.add_argument("crypto", type=Path)
    args = parser.parse_args()
    record = {
        "source_commit_at_build": capture(["git", "rev-parse", "HEAD"]),
        "build_type": args.build_type,
        "binary_sha256": sha256(args.binary),
        "cadical_library_sha256": sha256(args.library),
        "openssl_library": {"path": str(args.crypto), "sha256": sha256(args.crypto)},
        "source_files": {name: sha256(ROOT / name) for name in INPUTS},
    }
    output = args.binary.with_name("candidate-build.json")
    temporary = output.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(output)


if __name__ == "__main__":
    main()
