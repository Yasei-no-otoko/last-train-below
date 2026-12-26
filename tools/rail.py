"""Generate a texture atlas of original enamel signs and the flip-board.
Rows 0–663 hold through service, 672–871 platform identification, 880–1023
the footboards. Coordinates in station.h intentionally share this layout.
"""
from pathlib import Path
import zlib
from PIL import Image, ImageDraw, ImageFont
root=Path(__file__).resolve().parents[1]
fonts=root/'third_party'/'barlow'
scale=2
img=Image.new("RGBA",(2048*scale,1024*scale),'#061519')
d=ImageDraw.Draw(img)
def box(x,y,w,h,fill,r=0):
    d.rounded_rectangle((x*scale,y*scale,(x+w)*scale-1,(y+h)*scale-1),r*scale,fill=fill)
def poly(points,fill):
    d.polygon([(x*scale,y*scale) for x,y in points],fill=fill)
def text(x,y,txt,size,color,bold=False,anchor='lm',width=None,track=0):
    def face(px):
        return ImageFont.truetype(str(fonts/('Barlow-Bold.ttf' if bold else 'BarlowCondensed-SemiBold.ttf')),round(px*scale))
    font=face(size)
    if width:
        while font.getlength(txt)/scale+track*max(0,len(txt)-1)>width:
            size-=1; font=face(size)
    if track==0:
        d.text((x*scale,y*scale),txt,color,font=font,anchor=anchor)
    else:
        for c in txt:
            d.text((x*scale,y*scale),c,color,font=font,anchor=anchor)
            x+=font.getlength(c)/scale+track
def roundel(x,y,r,color):
    for i in range(3):
        t=y+(i-1)*r*.41
        poly([(x-r,t),(x-r*.30,t-r*.13),(x+r*.33,t-r*.13),(x+r,t),(x+r*.33,t+r*.14),(x-r*.30,t+r*.14)],color)
def arrow(x,y,r,c):
    poly([(x-r,y),(x,y-r),(x+.26*r,y-r*.74),(x-.30*r,y-r*.18),
          (x+r,y-r*.18),(x+r,y+r*.18),(x-.30*r,y+r*.18),(x+.26*r,y+r*.74),(x,y+r)],c)
ivory='#fff2c5'; white='#ecfff6';gold='#ffb64c'; peach='#ffcd78'
dark='#081519';teal='#103133';aqua='#74d5c3'
box(0,0,2048,664,dark)
box(12,12,2024,640,'#2a4240',20)
box(16,16,2016,632,'#06171b',15)
box(25,25,284,614,gold,7)
text(167,91,'TRACK',57,dark,True,'mm')
text(161,288,'1',356,dark,True,'mm')
arrow(165,522,73,dark)
roundel(398,85,42,aqua)
text(474,84,'MONTEREY BAY',58,white,True,track=4)
text(1047,84,'NORTHBOUND',48,aqua,True,track=3)
text(1983,83,'23:58',83,peach,True,'rm')
for j in range(13):
    x=348+j*127
    box(x,155,119,172,'#334748',9);box(x+2,157,115,168,'#172629',8)
    box(x+3,162,113,79,'#1d3134',5)
    box(x,240,119,4,dark)
    box(x+2,233,5,18,'#768080');box(x+112,233,5,18,'#768080')
text(350,383,'THROUGH SERVICE ON CALIFORNIA HIGH-SPEED RAIL',59,peach,True,width=1645,track=1)
for i,(x,label) in enumerate([(375,'MONTEREY BAY'),(825,'GILROY'),(1114,'SAN JOSÉ'),(1440,'MILLBRAE'),(1775,'SAN FRANCISCO')]):
    if i==0:box(375,465,1400,6,'#508b84')
    box(x-14,454,28,28,white if i else gold,14)
    box(x-6,462,12,12,dark,6)
    text(x-15,518,label,39,white if i else gold,False,track=1)
box(349,559,1647,3,'#2f4f4e')
text(352,596,'NO TRANSFERS.  NO SURFACING.',48,aqua,True,track=4)
text(1990,596,'PACIFIC   /   07',43,aqua,True,'rm')
box(0,672,2048,200,teal)
box(0,672,192,200,gold)
text(92,769,'1',155,dark,True,'mm')
roundel(306,773,55,aqua)
text(407,765,'MONTEREY  BAY',140,white,True,track=3)
text(2018,767,'−18 M',107,gold,True,'rm')
box(0,880,2048,144,'#f8aa35')
arrow(79,954,38,dark)
text(170,949,'STAND BEHIND THE LINE',84,dark,True,track=6)
text(1993,949,'C A   /   0 7',68,dark,True,'rm')
out=img.resize((2048,1024),Image.Resampling.LANCZOS)
# RGB stores the printed enamel. The alpha channel carries a separate
# monochrome alphabet for the moving split flaps. Slot 26 is blank.
mask=Image.new('L',img.size,0)
d=ImageDraw.Draw(mask)
for j,letter in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZ'):
    text(116*(j%13)+58,168*(j//13)+79,letter,148,255,True,'mm',106)
out.putalpha(mask.resize(out.size,Image.Resampling.LANCZOS))
raw=out.tobytes()
(root/'web/assets/rail.bin').write_bytes(raw)
(root/'web/assets/rail-web.bin').write_bytes(zlib.compress(raw,9))
(root/'build').mkdir(exist_ok=True)
out.convert('RGB').resize((1024,512),Image.Resampling.LANCZOS).save(root/'build/rail-layout.png')
