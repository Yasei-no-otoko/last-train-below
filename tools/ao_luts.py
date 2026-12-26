#!/usr/bin/env python3
"""Verify the checked-in CORTAO assets, or reproduce them from pinned upstream bytes."""
import argparse
import hashlib
from pathlib import Path
import re
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REV = "420b168d88dd6f9276077ba62f3711cac9d7b46c"
RAW = f"https://raw.githubusercontent.com/theagentd/CORTAO/{REV}/"
OCCLUDER = "tables/occluder/24x24x16x16_R16_UINT.bin"
NORMAL = "tables/normal/CORTAOBentNormalLookupTable16Rays.h"
INPUTS = {
    OCCLUDER: "d1796d1b1596f3681745d109940ad5f3d1b74d12ec2c8e81e0b3a077747e23b5",
    NORMAL: "355124f5ac99d6209d17ad5eda7e37aaae2760c0fb50dbda5a26e3142e31f774",
    "LICENSE": "cb4f21292c251cbcdd51dcfb6794e76bb9652596c72ea87ee5d34b3fbd1488b9",
}
OUTPUTS = {
    "web/assets/ao-occluder.bin": INPUTS[OCCLUDER],
    "web/assets/ao-bent.bin": "0e9f5f9508d88b29364f293e13e40e6d12a4ea55311621af62ffb4f73688af25",
    "web/assets/ao-license.txt": INPUTS["LICENSE"],
    "third_party/CORTAO/LICENSE": INPUTS["LICENSE"],
}


def checked(name, data, expected):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {name}")
    return data


def unpack_bent(header):
    # Only read the integer initializer. Never compile or evaluate downloaded code.
    match = re.search(rb"bentNormalLookupTable16Rays\[131072\]\s*=\s*\{([\s,\d-]+)\};", header)
    if not match:
        raise ValueError("Unexpected CORTAO 16-ray table declaration")
    values = [int(n) for n in match.group(1).split(b",") if n.strip()]
    if len(values) != 2 * 65536 or min(values) < -128 or max(values) > 127:
        raise ValueError("Unexpected size or range for signed XY values")
    return bytes(n & 255 for n in values)


def reproduce(local):
    def read(name):
        if local is not None:
            return (local / name).read_bytes()
        with urllib.request.urlopen(RAW + name, timeout=60) as response:
            return response.read(1024 * 1024)

    src = {n: checked(n, read(n), h) for n, h in INPUTS.items()}
    return {
        "web/assets/ao-occluder.bin": src[OCCLUDER],
        "web/assets/ao-bent.bin": unpack_bent(src[NORMAL]),
        "web/assets/ao-license.txt": src["LICENSE"],
        "third_party/CORTAO/LICENSE": src["LICENSE"],
    }


def verify():
    for name, digest in OUTPUTS.items():
        data = (ROOT / name).read_bytes()
        if not name.endswith(".bin"):
            data = data.replace(b"\r\n", b"\n")
        checked(name, data, digest)
        print(digest, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--fetch", action="store_true", help="download the pinned files and rebuild")
    group.add_argument("--from-dir", type=Path, help="rebuild from a byte-exact upstream source tree")
    args = parser.parse_args()
    if args.fetch or args.from_dir is not None:
        outputs = reproduce(args.from_dir)
        for name, data in outputs.items():
            checked(name, data, OUTPUTS[name])
        for name, data in outputs.items():
            target = ROOT / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    verify()


if __name__ == "__main__":
    main()
