"""NIfTI-1 statistical volumes: gzip, header, voxels, and the synthetic volume of a set of peaks
(the NIfTI reading and ``buildSyntheticFmriNifti`` of ``webapp/lib/fmri-prior.ts``).

``decompress_gzip_if_needed`` undoes a single-member gzip under a size cap; ``parse_nifti_header`` decodes the
348-byte header of either byte order with its voxel-to-MNI affine and the inverse; ``read_nifti_volume`` checks a
single-frame 3D volume and gives its voxels one at a time, scaled; ``build_synthetic_fmri_nifti`` writes the
46 x 55 x 46 FLOAT32 volume of a set of peaks. Offsets and numbers follow the interface's ``DataView`` reads, so a
malformed file fails where it fails there. Nothing here knows a cortical region or a prior.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct
from typing import Any, Mapping, Sequence
import zlib

from ...core.jsmath import exp as js_exp, js_number
from ...compat.jsvalues import UNDEFINED, js_truthy
from .fmri_peaks import DEFAULT_FWHM_MM as _DEFAULT_FWHM_MM, _nullish

__all__ = ['NIFTI_DECOMPRESSED_MAX_BYTES', 'NIFTI_DECOMPRESSED_TOO_LARGE', 'NIFTI_GZIP_CORRUPTED', 'NiftiVolume',
           'decompress_gzip_if_needed', 'parse_nifti_header', 'read_nifti_volume', 'build_synthetic_fmri_nifti']

NIFTI_DECOMPRESSED_MAX_BYTES = 128 * 1024 * 1024
NIFTI_DECOMPRESSED_TOO_LARGE = '解压后的fMRI统计图超过128 MB上限，请提供单帧3D统计图'
NIFTI_GZIP_CORRUPTED = 'fMRI压缩文件损坏或不是有效的gzip格式'

_SAFE_INTEGER = 2**53 - 1
_NIFTI_DATATYPE_BYTES: dict[int, int] = {
    2: 1,
    256: 1,
    4: 2,
    512: 2,
    8: 4,
    16: 4,
    64: 8,
}


def _invert_4x4(m: Sequence[Sequence[float]]) -> list[list[float]]:
    aug = [
        [
            float(row[0]), float(row[1]), float(row[2]), float(row[3]),
            1.0 if i == 0 else 0.0,
            1.0 if i == 1 else 0.0,
            1.0 if i == 2 else 0.0,
            1.0 if i == 3 else 0.0,
        ]
        for i, row in enumerate(m)
    ]
    for col in range(4):
        pivot = col
        for r in range(col + 1, 4):
            if abs(aug[r][col]) > abs(aug[pivot][col]):
                pivot = r
        if abs(aug[pivot][col]) < 1e-12:
            raise ValueError('NIfTI空间仿射矩阵奇异，无法映射到MNI坐标')
        aug[col], aug[pivot] = aug[pivot], aug[col]
        div = aug[col][col]
        for j in range(col, 8):
            aug[col][j] /= div
        for r in range(4):
            if r == col:
                continue
            factor = aug[r][col]
            for j in range(col, 8):
                aug[r][j] -= factor * aug[col][j]
    return [row[4:8] for row in aug]


_GZIP_IN_CHUNK = 256 * 1024
_GZIP_OUT_CHUNK = 1024 * 1024


def decompress_gzip_if_needed(
    data: bytes | bytearray | memoryview,
    max_bytes: int = NIFTI_DECOMPRESSED_MAX_BYTES,
) -> bytes | bytearray:
    """Single-member streaming gzip decompression capped strictly at ``max_bytes`` (matching ``DecompressionStream('gzip')``).

    Streams compressed input in 256 KiB slices and decompressed output in 1 MiB steps into a single ``bytearray``,
    avoiding upfront ``max_bytes`` buffer allocation in ``zlib`` and the ``chunks`` + ``b''.join`` double-buffer peak.
    """
    mv = memoryview(data)
    if mv.format != 'B' or mv.ndim != 1:
        mv = mv.cast('B')
    if mv.nbytes < 2 or mv[0] != 0x1F or mv[1] != 0x8B:
        return data if isinstance(data, bytes) else bytes(mv)
    cap = int(max_bytes)
    if cap < 0:
        raise ValueError(NIFTI_DECOMPRESSED_TOO_LARGE)
    out = bytearray()
    total = 0
    try:
        decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
        offset = 0
        nbytes = mv.nbytes
        while offset < nbytes:
            end = min(offset + _GZIP_IN_CHUNK, nbytes)
            buf: bytes | memoryview = mv[offset:end]
            offset = end
            while len(buf) > 0:
                limit = min(_GZIP_OUT_CHUNK, cap + 1 - total)
                piece = decomp.decompress(buf, limit)
                total += len(piece)
                if total > cap:
                    out.clear()
                    raise ValueError(NIFTI_DECOMPRESSED_TOO_LARGE)
                if piece:
                    out.extend(piece)
                del piece
                if decomp.eof:
                    if len(decomp.unused_data) > 0 or offset < nbytes:
                        out.clear()
                        raise ValueError(NIFTI_GZIP_CORRUPTED)
                    break
                buf = decomp.unconsumed_tail
        tail = decomp.flush()
        if tail:
            total += len(tail)
            if total > cap:
                out.clear()
                raise ValueError(NIFTI_DECOMPRESSED_TOO_LARGE)
            out.extend(tail)
        del tail
        if not decomp.eof or len(decomp.unused_data) > 0:
            out.clear()
            raise ValueError(NIFTI_GZIP_CORRUPTED)
    except ValueError:
        out.clear()
        raise
    except zlib.error:
        out.clear()
        raise ValueError(NIFTI_GZIP_CORRUPTED) from None
    return out


def parse_nifti_header(data: bytes | bytearray | memoryview) -> dict[str, Any]:
    """``parseNiftiHeader`` decoding little-endian or big-endian NIfTI-1 348-byte headers."""
    buf = memoryview(data)
    if buf.nbytes < 352:
        raise ValueError('文件过小，不是有效的NIfTI-1三维统计图')
    hdr_le = struct.unpack_from('<i', buf, 0)[0]
    hdr_be = struct.unpack_from('>i', buf, 0)[0]
    if hdr_le != 348 and hdr_be != 348:
        raise ValueError('未检测到标准NIfTI-1文件头（sizeof_hdr != 348）')
    le = hdr_le == 348
    e = '<' if le else '>'

    ndim, nx, ny, nz, raw_d4, raw_d5 = struct.unpack_from(f'{e}6h', buf, 40)
    dim4 = max(1, raw_d4) if ndim >= 4 else 1
    dim5 = max(1, raw_d5) if ndim >= 5 else 1
    nt = dim4 * dim5
    if nx <= 0 or ny <= 0 or nz <= 0:
        raise ValueError('NIfTI体素维度无效')

    datatype, bitpix = struct.unpack_from(f'{e}2h', buf, 70)
    pixdim0, pix_dx, pix_dy, pix_dz = struct.unpack_from(f'{e}4f', buf, 76)
    qfac = -1.0 if pixdim0 < 0.0 else 1.0
    dx = abs(pix_dx) if js_truthy(abs(pix_dx)) else 1.0
    dy = abs(pix_dy) if js_truthy(abs(pix_dy)) else 1.0
    dz = abs(pix_dz) if js_truthy(abs(pix_dz)) else 1.0

    raw_vox_offset, raw_slope, raw_inter = struct.unpack_from(f'{e}3f', buf, 108)
    if math.isnan(raw_vox_offset):
        vox_offset: float | int = math.nan
    elif raw_vox_offset == math.inf:
        vox_offset = math.inf
    elif raw_vox_offset == -math.inf:
        vox_offset = 352
    else:
        vox_offset = max(352, math.floor(raw_vox_offset))
    scl_slope = 1.0 if (raw_slope == 0.0 or not math.isfinite(raw_slope)) else raw_slope
    scl_inter = raw_inter if math.isfinite(raw_inter) else 0.0
    qform_code, sform_code = struct.unpack_from(f'{e}2h', buf, 252)

    if sform_code > 0:
        r0 = list(struct.unpack_from(f'{e}4f', buf, 280))
        r1 = list(struct.unpack_from(f'{e}4f', buf, 296))
        r2 = list(struct.unpack_from(f'{e}4f', buf, 312))
        vox_to_mni = [r0, r1, r2, [0.0, 0.0, 0.0, 1.0]]
    elif qform_code > 0:
        b, c, d, qx, qy, qz = struct.unpack_from(f'{e}6f', buf, 256)
        a2 = max(0.0, 1.0 - (b * b + c * c + d * d))
        a = math.sqrt(a2)
        vox_to_mni = [
            [(a * a + b * b - c * c - d * d) * dx, 2.0 * (b * c - a * d) * dy, 2.0 * (b * d + a * c) * qfac * dz, qx],
            [2.0 * (b * c + a * d) * dx, (a * a + c * c - b * b - d * d) * dy, 2.0 * (c * d - a * b) * qfac * dz, qy],
            [2.0 * (b * d - a * c) * dx, 2.0 * (c * d + a * b) * dy, (a * a + d * d - c * c - b * b) * qfac * dz, qz],
            [0.0, 0.0, 0.0, 1.0],
        ]
    else:
        vox_to_mni = [
            [dx, 0.0, 0.0, -(nx * dx) / 2.0],
            [0.0, dy, 0.0, -(ny * dy) / 2.0],
            [0.0, 0.0, dz, -(nz * dz) / 2.0],
            [0.0, 0.0, 0.0, 1.0],
        ]

    return {
        'little_endian': le,
        'dims': [nx, ny, nz, nt],
        'datatype': datatype,
        'bitpix': bitpix,
        'vox_offset': vox_offset,
        'scl_slope': scl_slope,
        'scl_inter': scl_inter,
        'vox_to_mni': vox_to_mni,
        'mni_to_vox': _invert_4x4(vox_to_mni),
    }


def _dataview_offset(byte_offset: float, elem_bytes: int, nbytes: int) -> int:
    """ECMA-262 ``DataView`` ``ToIndex(byteOffset)`` and buffer bounds check."""
    if math.isnan(byte_offset) or byte_offset == 0.0:
        idx = 0
    elif not math.isfinite(byte_offset):
        raise ValueError('Invalid DataView offset')
    else:
        trunc = math.trunc(byte_offset)
        if trunc < 0 or trunc > _SAFE_INTEGER:
            raise ValueError('Invalid DataView offset')
        idx = int(trunc)
    if idx + elem_bytes > nbytes:
        raise ValueError('Offset is outside the bounds of the DataView')
    return idx


def _read_voxel(buf: memoryview, hdr: Mapping[str, Any], index: int | float) -> float:
    e = '<' if hdr['little_endian'] else '>'
    dt = int(hdr['datatype'])
    base_off = float(hdr['vox_offset'])
    idx_f = float(index)
    if dt == 2:
        raw = float(struct.unpack_from('B', buf, _dataview_offset(base_off + idx_f, 1, buf.nbytes))[0])
    elif dt == 256:
        raw = float(struct.unpack_from('b', buf, _dataview_offset(base_off + idx_f, 1, buf.nbytes))[0])
    elif dt == 4:
        raw = float(struct.unpack_from(f'{e}h', buf, _dataview_offset(base_off + idx_f * 2.0, 2, buf.nbytes))[0])
    elif dt == 512:
        raw = float(struct.unpack_from(f'{e}H', buf, _dataview_offset(base_off + idx_f * 2.0, 2, buf.nbytes))[0])
    elif dt == 8:
        raw = float(struct.unpack_from(f'{e}i', buf, _dataview_offset(base_off + idx_f * 4.0, 4, buf.nbytes))[0])
    elif dt == 16:
        raw = float(struct.unpack_from(f'{e}f', buf, _dataview_offset(base_off + idx_f * 4.0, 4, buf.nbytes))[0])
    elif dt == 64:
        raw = float(struct.unpack_from(f'{e}d', buf, _dataview_offset(base_off + idx_f * 8.0, 8, buf.nbytes))[0])
    else:
        raise ValueError(f'暂不支持该NIfTI体素数据类型（datatype={dt}），请导出为FLOAT32或INT16统计图')
    return raw * float(hdr['scl_slope']) + float(hdr['scl_inter']) if math.isfinite(raw) else 0.0


@dataclass(frozen=True)
class NiftiVolume:
    """A checked single-frame 3D volume: its header and the bytes its voxels are read from."""

    header: Mapping[str, Any]
    buffer: memoryview

    @property
    def dims(self) -> tuple[int, int, int]:
        """``(nx, ny, nz)``."""
        nx, ny, nz, _ = self.header['dims']
        return nx, ny, nz

    @property
    def mni_to_vox(self) -> Sequence[Sequence[float]]:
        """The affine from MNI millimetres to voxel indices."""
        return self.header['mni_to_vox']

    def voxel(self, index: int | float) -> float:
        """The scaled value of voxel ``index`` (0 for a non-finite raw value); ``ValueError`` outside the bytes."""
        return _read_voxel(self.buffer, self.header, index)


def read_nifti_volume(data: bytes | bytearray | memoryview) -> NiftiVolume:
    """The volume of NIfTI-1 bytes: one frame, a supported voxel type and every voxel present, else ``ValueError``."""
    buf = memoryview(data)
    hdr = parse_nifti_header(buf)
    nx, ny, nz, nt = hdr['dims']
    if nt > 1:
        raise ValueError(f'检测到4D多帧NIfTI图像（共{nt}帧），请导入单帧3D统计检验图（t/Z图）')
    bytes_per_vox = _NIFTI_DATATYPE_BYTES.get(hdr['datatype'])
    if not bytes_per_vox:
        raise ValueError(f"暂不支持该NIfTI体素数据类型（datatype={hdr['datatype']}），请导出为FLOAT32或INT16统计图")
    needed_bytes = hdr['vox_offset'] + nx * ny * nz * bytes_per_vox
    if buf.nbytes < needed_bytes:
        raise ValueError('NIfTI体素数据不完整或文件已截断')
    return NiftiVolume(hdr, buf)


def build_synthetic_fmri_nifti(peaks: Sequence[Mapping[str, Any]]) -> bytes:
    """``buildSyntheticFmriNifti`` building a byte-identical 46x55x46 4 mm MNI152 FLOAT32 NIfTI-1 volume."""
    nx, ny, nz = 46, 55, 46
    step = 4.0
    origin = (-90.0, -126.0, -72.0)
    vox_offset = 352
    total_voxels = nx * ny * nz
    buf = bytearray(vox_offset + total_voxels * 4)

    struct.pack_into('<i', buf, 0, 348)
    struct.pack_into('<5h', buf, 40, 3, nx, ny, nz, 1)
    struct.pack_into('<2h', buf, 70, 16, 32)
    struct.pack_into('<4f', buf, 76, 1.0, step, step, step)
    struct.pack_into('<3f', buf, 108, float(vox_offset), 1.0, 0.0)
    struct.pack_into('<h', buf, 254, 4)
    struct.pack_into('<f', buf, 280, step)
    struct.pack_into('<f', buf, 292, origin[0])
    struct.pack_into('<f', buf, 300, step)
    struct.pack_into('<f', buf, 308, origin[1])
    struct.pack_into('<f', buf, 320, step)
    struct.pack_into('<f', buf, 324, origin[2])
    buf[344:348] = b'n+1\x00'

    norm_peaks = [
        (
            (js_number(p['mni_mm'][0]), js_number(p['mni_mm'][1]), js_number(p['mni_mm'][2])),
            5.0 if _nullish(p.get('stat', UNDEFINED)) else js_number(p['stat']),
            _DEFAULT_FWHM_MM if _nullish(p.get('fwhm_mm', UNDEFINED)) else js_number(p['fwhm_mm']),
        )
        for p in peaks
    ]

    for iz in range(nz):
        mz = origin[2] + iz * step
        for iy in range(ny):
            my = origin[1] + iy * step
            for ix in range(nx):
                mx = origin[0] + ix * step
                val = 0.0
                for (px, py, pz), stat, fwhm in norm_peaks:
                    sigma = fwhm / 2.354820045
                    d2 = (mx - px) ** 2 + (my - py) ** 2 + (mz - pz) ** 2
                    val += stat * js_exp(-d2 / (2.0 * sigma * sigma))
                idx = ix + nx * (iy + ny * iz)
                struct.pack_into('<f', buf, vox_offset + idx * 4, val)
    return bytes(buf)
