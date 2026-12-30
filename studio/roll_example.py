"""Build a reusable sample from the original vendor presets, never from user slots."""
import numpy as np
import looks as L
from rolls import Roll,names


def sample():
    rows = [
        ('晨雾','MORNING HAZE','HAZE',65),
        ('日光','DAYLIGHT','DAY',72),
        ('蓝调','BLUE HOUR','BLUE',68),
        ('夜幕','AFTER DARK','DARK',78),
        ('松林','PINE WALK','PINE',80),
        ('暖纸','WARM PAPER','WARM',100),
    ]
    roll=Roll('一日光影 · 示例',[s[0] for s in rows],['']*6,names.defaults(),[None]*6)
    for i,(_,label,code,mix) in enumerate(rows):
        roll.menu['slots'][i].update(long=label,short=code)
        if i==5:
            # Warm midtones without moving black or white.
            table=L.GRID+4*L.GRID*(1-L.GRID)*np.array([.031,.006,-.026])
            credit='GFX Color Studio 1.04.00 - original warm midtone curve, sRGB.'
        else:
            table=L.adjust(L.preset(L.NAMES[i]),mix=mix)
            credit=('Emulsion (c) 2026 Gabriel Hagui dos Santos CC BY-SA 4.0; sRGB'
                    if i==3 else 'GlassMeter by Glass Works (glass-works.ai) CC BY 4.0')
            credit+=f'; renamed, mixed {mix}% with identity.'
        roll.put(i,table,credit)
    roll.metadata()
    return roll

