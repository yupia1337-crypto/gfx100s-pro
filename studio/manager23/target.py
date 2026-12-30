"""Procedural test negative for the Studio optical bench (no pre-baked bloom)."""
import functools
import numpy as np
from PIL import Image, ImageDraw


@functools.lru_cache(maxsize=1)
def night():
    """A backlit ring above a landscape. Controlled white and warm light sources."""
    w,h=1536,1152
    rng=np.random.default_rng(9349)
    x,y=np.arange(w)[None,:],np.arange(h)[:,None]
    u,v=x/w,y/h
    def color(above,below,t):
        a,b=np.asarray(above),np.asarray(below)
        return a+(b-a)*np.clip(t,0,1)[:,:,None]
    sky=color([13,19,36],[79,118,142],v/.6)
    sky=sky+color([0,0,0],[104,23,-22],np.exp(-((v-.59)/.135)**2))
    sky=sky+color([0,0,0],[54,38,25],np.exp(-((u-.44)/.29)**2-((v-.51)/.16)**2))
    sky=sky+np.zeros((h,w,1),dtype=np.float64)
    for n,a in ((85,4),(230,2),(5,2)):
        noise=rng.normal(0,a,size=(n,38)).astype('f')
        f=Image.fromarray(noise).resize((w,h),Image.Resampling.BICUBIC)
        sky+=np.asarray(f)[:,:,None]
    top=Image.fromarray(np.clip(sky,0,255).astype('uint8'))
    d=ImageDraw.Draw(top)
    for _ in range(530):
        xx=int(rng.random()*w)
        yy=int(rng.random()*h*.48)
        r=int(1+2*rng.random()**8)
        lum=int(rng.uniform(32,110)+r*30)
        d.ellipse((xx-r,yy-r,xx+r,yy+r),fill=(lum,lum,min(254,lum+25)))
    # A constant-white light, deliberately unsoftened. The renderer is responsible
    # for all of the spatial spill visible on the "after" side of the viewer.
    for r,c in ((252,(248,241,220)),(247,(255,254,244))):
        d.ellipse((760-r,522-r,760+r,522+r),fill=c)
    d.ellipse((530,292,990,752),fill=None,outline=(228,182,145),width=2)
    # Draw the inside from the sky, so the centre and the outside stay identical.
    circle=Image.new('L',(w,h),0)
    ImageDraw.Draw(circle).ellipse((532,294,988,750),fill=255)
    top.paste(Image.fromarray(np.clip(sky,0,255).astype('uint8')),mask=circle)
    d=ImageDraw.Draw(top)
    index=np.arange(w)
    def ridge(nodes,roughness):
        profile=np.interp(index,np.linspace(0,w-1,len(nodes)),nodes)
        for scale,amp in ((17,36),(45,21),(140,9),(350,5),(950,1.3)):
            profile+=np.interp(index,np.linspace(0,w-1,scale),rng.normal(0,amp*roughness,scale))
        return profile.astype(int)
    edge=716
    for k,(points,shade) in enumerate([
        ([445,512,415,475,574,479,566,489,367,432,512],(74,79,99)),
        ([475,582,529,603,630,552,623,566,490,579,435],(57,66,83)),
        ([421,506,615,637,680,693,654,610,506,469,322],(34,46,59)),
        ([583,645,667,704,712,732,709,679,648,574,521],(16,28,39)),
    ]):
        profile=ridge(points,.69-.11*k)
        d.polygon([(0,h),*zip(range(w),map(int,profile)),(w,h)],fill=shade)
        if k==1 or k==2:
            for i in rng.integers(0,w-60,120):
                j=int(profile[i])
                d.line((int(i),j+3,int(i+34),j+52),fill=tuple(q-5 for q in shade),width=3)
    # A small lakeside village and sub-cell lamps test the small-source shoulder.
    for cx in (215,388,1125,1310):
        for i in range(13):
            xx=int(cx+rng.normal(0,50));hh=int(rng.integers(11,40))
            d.rectangle((xx,edge-hh,xx+24,edge),fill=(16,22,29))
            for dy in range(9,hh,11):
                if rng.random()<.6:
                    d.rectangle((xx+4,edge-dy,xx+9,edge-dy+3),fill=(255,233,193))
    for i in range(37):
        xx=int(rng.integers(60,w-60))
        if 475<xx<1040: continue
        d.line((xx,edge-12,xx,edge-42),fill=(20,29,35),width=2)
        d.ellipse((xx-4,edge-47,xx+4,edge-39),fill=(255,253,226))
    # Displaced reflection. Each row samples a real point on the shoreline or sky.
    a=np.asarray(top).astype(np.float32).copy()
    for row in range(edge,h):
        p=row-edge
        dx=int(rng.normal(0,3+p*.15))
        yy=int(edge-1-.90*p+rng.normal(0,1+p*.02))
        a[row]=np.roll(a[yy],dx,axis=0)*(.64+rng.random()*.3)+np.array([1,4,8])
        if p%4==0:
            at=int(757+rng.normal(0,10+p*.13));r=int(rng.integers(10,90))
            a[row,at-r:at+r]+=np.asarray([47,33,23])*rng.random()
    a+=rng.normal(0,1.6,size=(h,w,1))
    result=Image.fromarray(np.clip(a,0,255).astype('uint8'))
    d=ImageDraw.Draw(result)
    # Pier, railings and three rows of lights, with dark neutral areas for comparison.
    d.polygon(((348,h),(673,915),(885,915),(1250,h)),fill=(16,21,28))
    for yy in np.geomspace(20,253,23):
        row=895+int(yy);dx=int((row-915)*1.4)
        d.line((673-dx,row,885+dx,row),fill=(43,46,49),width=2)
    for s in (-1,1):
        for yy in (0,32,90,185):
            xx=int(779+s*(108+yy*1.4));hh=int(67+yy*.53)
            d.rectangle((xx-10,915+yy-hh,xx+10,915+yy+4),fill=(12,16,20))
            d.rectangle((xx-8,915+yy-hh+6,xx+8,915+yy-hh+int(hh*.44)),
                        fill=(255,244,199))
    return result
