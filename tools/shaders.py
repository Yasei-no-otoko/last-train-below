"""Compile the browser shader manifest to native DXIL and SPIR-V."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
SHADERS=ROOT/'web/shaders'
BUILD=ROOT/'build/native/shaders'
SRC=ROOT/'native/shaderc'
def tool(name):
    exe=shutil.which(name) or shutil.which(name, path=str(Path.home()/'.cargo/bin'))
    if not exe: raise RuntimeError(f'Add {name} to PATH')
    return exe
def run(cmd,**kwargs):
    return subprocess.run(list(map(str,cmd)),check=True,**kwargs)
def build_naga():
    run([tool('cargo'),'build','--locked','--release','--manifest-path',SRC/'Cargo.toml',
         '--target-dir', ROOT/'build/shaderc'])
    return ROOT/'build/shaderc/release'/('below-shaderc.exe' if os.name=='nt' else 'below-shaderc')
def exec_logged(cmd):
    r=subprocess.run(list(map(str,cmd)),capture_output=True,text=True,encoding='utf-8',errors='replace')
    if r.returncode:
        raise RuntimeError(' '.join(map(str,cmd))+'\n'+r.stdout+r.stderr)
    return r.stdout
def compile_dx(src,stage,name,ep,vk=False):
    flags=['-T',stage+'_6_6','-E',ep,'-O3','-HV','2018','-Wno-conversion']
    if vk:
        flags+=['-spirv','-fspv-target-env=vulkan1.2','-fspv-extension=SPV_EXT_fragment_shader_interlock']
    output=BUILD/(name+('.spv' if vk else '.dxil'))
    exec_logged([tool('dxc'),*flags,'-Fo',output,src])
def validate_spirv(ep):
    exec_logged([tool('spirv-val'),'--target-env','vulkan1.2',BUILD/(ep+'.spv')])
def compile_module(compiler, name, desc,force=False):
    path=BUILD/(name+'.wgsl')
    source='\n'.join((SHADERS/(p+'.wgsl')).read_text(encoding='utf8') for p in desc['parts'])
    if desc.get('rename'):source=source.replace('fn main(', 'fn '+desc['entry'][0]+'(')
    stamp=BUILD/(name+'.stamp')
    digest=hashlib.sha256((source+str(compiler.stat().st_mtime_ns)+str(desc)
          +str(Path(__file__).stat().st_mtime_ns)+str(Path(tool('dxc')).stat().st_mtime_ns)).encode()).hexdigest()
    if not force and stamp.exists() and stamp.read_text()==digest and all(
        (BUILD/(ep+suffix)).is_file() for ep in desc['entry'] for suffix in ['.spv','.dxil']): return
    path.write_text(source,encoding='utf8')
    entries=exec_logged([compiler,path,BUILD,*desc['entry']]).splitlines()
    if set(x.split()[0] for x in entries)!=set(desc['entry']): raise ValueError(f'entry mismatch {entries} / {desc}')
    for item in entries:
        ep,stage,target=item.split()
        validate_spirv(ep)
        compile_dx(BUILD/(ep+'.hlsl'),stage,ep,target)
    stamp.write_text(digest)
    print('Compiled',name,','.join(desc['entry']),flush=True)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--native',action='store_true',help='compile all native shaders')
    p.add_argument('--force',action='store_true')
    p.add_argument('modules',nargs='*')
    args=p.parse_args()
    os.chdir(ROOT)
    BUILD.mkdir(parents=True,exist_ok=True)
    modules=json.loads((ROOT/'web/pipeline.json').read_text())
    compiler=build_naga()
    with ThreadPoolExecutor(6) as pool:
        jobs=[pool.submit(compile_module,compiler,n,d,args.force) for n,d in modules.items()
              if not d.get('webOnly') and (not args.modules or n in args.modules)]
        if not args.modules or 'oit' in args.modules:
            for vk in (False,True):
                compile_dx(ROOT/'native/oit.hlsl','ps','OitInsertPS','OitInsertPS',vk)
            validate_spirv('OitInsertPS')
        for job in jobs:job.result()
    print('DXIL and SPIR-V verified in',BUILD)
if __name__=='__main__':
    try: main()
    except (RuntimeError,ValueError) as e:
        print(e,file=sys.stderr); sys.exit(1)
