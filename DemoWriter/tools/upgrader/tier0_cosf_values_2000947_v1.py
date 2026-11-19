"""Pure bounded port of tier0 V_cosf; no DLL is loaded or called.

Only finite float inputs in[-4,4], sufficient for the85-tick planted turn.
Both installed SSE and FMA paths are retained for a discrete-domain check.
Constants are exact little-endian doubles from the installed helper.
"""
import math
import struct
from fractions import Fraction
from functools import lru_cache
from .source_aim_values_v1 import f32,finite


def d(raw):return struct.unpack('<d',bytes.fromhex(raw))[0]

ONE=1.;HALF=.5
INV=d('83c8c96d305fe43f');HI=d('00004054fb21f93f');LO=d('3163621a61b4d03d')
LO2=d('0000601a61b4d03d');LOTAIL=d('7370032e8a19a33b')
C3=d('555555555555a53f');C4=d('166cc1166cc156bf');C5=d('19a0011aa001fa3e');C6=d('5c9f78b74f7e92be')
S1=d('555555555555c5bf');S2=d('111111111111813f');S3=d('1aa0011aa0012abf');S4=d('34c756a5e31dc73e')


def fused(a,b,c):
    # Fraction -> float rounds the exact dyadic result once to binary64.
    return float(Fraction(a)*Fraction(b)+Fraction(c))


def exponent(x):return struct.unpack('<Q',struct.pack('<d',abs(x)))[0]>>52


@lru_cache(maxsize=512)
def cosf(value,*,fma=False):
    x=abs(finite(value,-4,4));n=0;r=x
    if x>math.pi/4:
        n=math.trunc(fused(x,INV,.5)if fma else x*INV+.5)
        first=fused(-float(n),HI,x)if fma else x-n*HI
        r=first-n*LO
        if not fma and exponent(x)-exponent(r)>15:
            hi=first-n*LO2;correction=(first-hi)-n*LO2
            tail=n*LOTAIL-correction;r=hi-tail
    square=r*r
    if fma:
        if n==0 and x<.0001220703125:return 1.
        if n==0 and x<.0078125:return f32(fused(-.5*x,x,1.))
        if n&1:
            poly=fused(square,S4,S3);poly=fused(poly,square,S2);poly=fused(poly,square,S1)
            result=fused(poly,r*square,r)
        else:
            base=1.-square*.5;poly=fused(square,C6,C5);poly=fused(poly,square,C4);poly=fused(poly,square,C3)
            result=fused(poly,square*square,base)
    elif x>math.pi/4 and exponent(r)<0x3f2:
        if exponent(r)<=0x3de:result=r if n&1 else 1.
        elif n&1:result=r-((1/6)*r)*square
        else:result=1.-square*.5
    elif n&1:
        fourth=square*square;poly=(S4*square+S3)*fourth+(S2*square+S1)
        result=r+poly*(r*square)
    else:
        fourth=square*square;poly=(C6*square+C5)*fourth+(C4*square+C3)
        result=(1.-.5*square)+poly*fourth
    if(n+1)&2:result=-result
    return f32(result)
