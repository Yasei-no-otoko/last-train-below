"""Build the import-free SIMD scene module with upstream Clang + wasm-ld."""
from pathlib import Path
import argparse, os, shutil, subprocess
root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument('--clang', default=os.getenv('CXX_WASM') or shutil.which('clang++'))
opts=p.parse_args()
if not opts.clang or not shutil.which('wasm-ld'):
    p.error('Add clang++ and wasm-ld to PATH')
out=root/'web/assets/scene.wasm'
out.parent.mkdir(exist_ok=True,parents=True)
subprocess.run([opts.clang,'--target=wasm32','-std=c++20','-O3','-msimd128','-mbulk-memory',
    '-fno-exceptions','-fno-rtti','-ffreestanding','-fno-builtin','-nostdlib','-ffp-contract=off',
    '-Wl,--no-entry,--export-memory,--strip-all,-z,stack-size=2097152',
    str(root/'core/module.cpp'),'-o',str(out)],check=True)
print('scene.wasm',out.stat().st_size,'bytes')
