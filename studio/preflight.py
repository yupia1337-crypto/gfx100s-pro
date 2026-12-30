"""Numerical, local LUT preview. Report code values, not perceptual distances."""
from dataclasses import dataclass

import numpy as np
import looks as L

GRID16 = L.fit.cube_grid(16)


@dataclass(frozen=True)
class Delta:
    peak: float
    mean: float
    coverage: float

    def describe(self, label):
        return (f'{label}  ·  峰值 {self.peak:.2f}，平均 {self.mean:.2f}，'
                f'变化 ≥ 2 级占 {self.coverage:.2f}%')


def delta(a,b):
    if a.shape != b.shape or not a.size or a.shape[-1] != 3:
        raise ValueError('需要相同尺寸的 RGB 数据。')
    diff = np.abs(a.astype(np.float64)-b)*255
    if not np.isfinite(diff).all():
        raise ValueError('发现无效颜色值。')
    return Delta(float(diff.max()),float(diff.mean()),
                 float(100*np.mean(diff.max(axis=-1)>=2)))


def projected(table):
    if (table.shape != L.GRID.shape or not np.isfinite(table).all()
            or np.any((table<0)|(table>1))):
        raise ValueError('请选择有效的 sRGB 33³ 表。')
    return np.rint(L.fit.apply_lut(table,L.SIZE,GRID16)*4095)/4095


@dataclass(frozen=True)
class Check:
    full: Delta
    camera: Delta

    @property
    def status(self):
        if self.full.peak <= .00014:
            return '中性表 · 与原色一致'
        if self.camera.peak <= 1:
            if self.full.peak > 1:
                return '16³ 采样后接近中性 · 局部变化可能丢失'
            return '近中性 · 16³ 最大变化不超过 1 级'
        return '有调色 · 16³ 峰值变化 %.1f 级'%self.camera.peak

    def report(self):
        return '\n'.join((self.status,self.full.describe('33³ 输出'),self.camera.describe('16³ 估计')))


def inspect(table):
    return Check(delta(table,L.GRID),delta(projected(table),GRID16))


def photo(table,image):
    # Keep the analysis independent of preview halation and split position.
    return delta(L.apply(table,image,xp4=True),image)


def compare(table,path):
    data,n,lo,hi=L.cube_source(path)
    if n!=33 or np.any(lo!=0) or np.any(hi!=1) or np.any((data<0)|(data>1)):
        raise ValueError('目标不是标准 33³、0～1 的槽位表，请重新导入转换。')
    diff=delta(projected(table),projected(data))
    same=delta(table,data).peak <= .00014
    status='与当前输出相同' if same else (
        '与当前输出不同，16³ 估计相同' if diff.peak==0 else '与当前输出不同')
    return f'{inspect(data).status}\n{status}，16³ 最大差 {diff.peak:.2f} 级'

