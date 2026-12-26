"""Develop native linear frames through the same hue-preserving shoulder as SDR playback."""
import argparse, math
from pathlib import Path
import subprocess
import numpy as np
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[1]

def tone(c,midtone,peak):
    m=np.maximum(1.e-8,c.max(axis=2,keepdims=True))
    gain=np.where(m<=midtone,1,(midtone+(peak-midtone)*(-np.expm1(np.minimum(0,(midtone-m)/(peak-midtone)))))/m)
    return c*gain

def develop(raw,w,h,linear=True):
    src=np.frombuffer(raw,dtype='<f2').reshape(h,w,4)[:,:,:3].astype(np.float32)
    assert np.isfinite(src).all(), "invalid floating-point pixels in readback"
    c=np.maximum(0.,src)
    if linear:
        c=tone(tone(c,1,1000./203),.4,1.)
        c=np.where(c<=.0031308,12.92*c,1.055*c**(1./2.4)-.055)
    return Image.fromarray((np.clip(c,0,1)*255+.5).astype(np.uint8)), src

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('times',type=float,nargs='+')
    p.add_argument('--renderer',type=Path,default=ROOT/'build/native/LastTrainBelow.exe')
    p.add_argument('--api',choices=['dx12','vulkan'],default='vulkan')
    p.add_argument('--width',type=int,default=1280)
    p.add_argument('--height',type=int,default=720)
    p.add_argument('--samples',type=int,default=1)
    p.add_argument('--out',type=Path,default=ROOT/'build/frames')
    p.add_argument('--source',default='scene')
    p.add_argument('--grid',type=int,default=0)
    p.add_argument('--flags',nargs=argparse.REMAINDER,default=[])
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    grid=None
    if a.grid:
        tw,th=480,round(480*a.height/a.width)
        grid=Image.new('RGB',(tw*a.grid,th*math.ceil(len(a.times)/a.grid)))
    for index,t in enumerate(a.times):
        frame=min(4319,max(0,round(60*t)))
        cmd=[str(a.renderer),'--api',a.api,'--width',str(a.width),'--height',str(a.height),
             '--film','--start',str(frame),'--frames','1','--capture','-','--samples',str(a.samples),
             '--capture-source',a.source,*a.flags]
        r=subprocess.run(cmd,capture_output=True,timeout=240)
        log=r.stderr.decode('utf-8','replace')
        file=a.out/f'{frame:04}_{a.source}.png'
        file.with_suffix('.log').write_text(log,encoding='utf-8')
        if r.returncode or len(r.stdout)!=a.width*a.height*8:
            raise RuntimeError(f'{r.returncode}, returned {len(r.stdout)} bytes. '+log[-1200:])
        image,values=develop(r.stdout,a.width,a.height,a.source!='present')
        image.save(file)
        print(f'{frame:04} {image.width} x {image.height}   mean {values.mean():.4f}    peak {values.max():.3f}',flush=True)
        if grid:
            cell=image.resize((tw,th),Image.Resampling.LANCZOS)
            ImageDraw.Draw(cell).text((8,8),f'{frame/60:.2f}s',fill='white',stroke_width=1,stroke_fill='black')
            grid.paste(cell,(index%a.grid*tw,index//a.grid*th))
    if grid:grid.save(a.out/'grid.jpg',quality=96,subsampling=0)
if __name__=='__main__':main()
