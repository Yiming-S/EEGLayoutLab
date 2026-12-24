"""Personal heads of a workspace (plan 0005 slice 14): identifiers, the record ``head.json``, the resolver the design
identity reads, the upload's NIfTI check and the build requirements. Blocking functions only, no HTTP and no
asyncio: ``server.personal_heads`` (the build service) and ``jobs.identity`` build on them.

A personal head lives in the workspace W, never in the scientific root R: ``W/heads/<id>/`` (P, mode 0700) holds the
record ``head.json`` (0600), the uploaded scans ``inputs/t1.nii[.gz]`` and ``inputs/t2.nii[.gz]`` (0600), charm's work
folder ``charm/``, the package and its scalp-node table under ``results/v2/heads/<id>/`` and the logs of the build
steps under ``logs/``. Its id is ``personal-`` and 12 lowercase hexadecimal digits (``PERSONAL_HEAD_ID``, fullmatch),
the one test for "personal" in the service. Every path the record holds is relative to P.

``PersonalHeadDirectory(W).directory(id)`` is the real path of a ready head's folder, or ``IdentityError(NOT_READY)``:
the design identity adds its package and table as ``workspace:heads/<id>/...`` rows (``jobs.identity``).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import gzip
import hashlib
import math
import os
import platform as platform_module
import re
import shutil
import stat
import struct
import subprocess
import sys
import time
import zlib
from typing import Any, Callable, Optional

from ..schemas import jsjson
from . import nodefs, nodepath
from .identity import IdentityError
from .queue import _parse_date

__all__ = [
    'PERSONAL_HEAD_ID', 'HEADS', 'RECORD', 'SCHEMA', 'LIST_SCHEMA', 'STATUSES', 'RUNNING', 'STAGES', 'STEPS',
    'SCAN_FILES', 'MAX_RECORD_BYTES', 'UPLOAD_LIMIT', 'DECOMPRESSED_LIMIT', 'NOT_READY', 'Damaged', 'ScanError',
    'PersonalHeadDirectory', 'is_personal', 'validate_record', 'read_record', 'inspect_scan', 'Probes',
    'Requirements', 'activity_monitor_available', 'private_text',
]

PERSONAL_HEAD_ID = re.compile(r'personal-[0-9a-f]{12}')
HEADS = 'heads'
RECORD = 'head.json'
SCHEMA = 'eeglayoutlab-personal-head/1'
LIST_SCHEMA = 'eeglayoutlab-personal-heads/1'
STATUSES = ('draft', 'running', 'cancelling', 'failed', 'cancelled', 'ready')
RUNNING = ('running', 'cancelling')
STAGES = ('check', 'charm', 'package', 'table', 'verify')
# The build's steps, each a process except the verification, and the log each appends to.
STEPS = ('check', 'package', 'table', 'verify')
SCAN_FILES = {'t1': ('t1.nii.gz', 't1.nii'), 't2': ('t2.nii.gz', 't2.nii')}
MAX_RECORD_BYTES = 256 * 1024
GIB = 1 << 30
UPLOAD_LIMIT = GIB
DECOMPRESSED_LIMIT = 2 * GIB
MEMORY_REQUIRED_GIB = 48
DISK_REQUIRED_GIB = 6
ERNIE_M2M = 'data/external/simnibs4_examples/m2m_ernie'
ERNIE_CONFIG = 'configs/ernie_fem_point_pilot.json'

# Messages (webapp/lib/i18n/catalog.json translates them; ``{n}`` values are filled in where the catalog has
# ``{{n}}``).
NOT_READY = '该个人头模不在此工作区或尚未构建完成'
R1 = '个人头模只能在 macOS 上构建（本机系统：{0}）'
R2 = '构建需要 Rosetta 2 来运行 SimNIBS 自带的 x86_64 程序；请运行 softwareupdate --install-rosetta --agree-to-license 后重试'
R3 = '缺少 SimNIBS 4.6.0 运行环境（charm）；请先运行 python3 scripts/setup_local.py'
R3B = '此安装不含 SimNIBS 4.6.0 运行环境（charm）；构建个人头模需要源码安装（见“源码安装说明”）'
R4 = ('缺少完整的 Ernie m2m 文件夹及其 MNI 变换（data/external/simnibs4_examples/m2m_ernie/toMNI）；'
      '请放入 SimNIBS 示例数据集 v4.1 的 m2m_ernie 文件夹')
R4B = 'Ernie 的 m2m 文件夹不是冻结的 Ernie 头模'
R5 = '可用内存 {0} GiB，低于构建所需的 48 GiB；请关闭其他程序后重试'
R5B = '无法读取本机可用内存'
R6 = '工作区所在磁盘剩余 {0} GiB，低于构建所需的 6 GiB'
R7 = '服务以只读缓存模式运行，不能构建个人头模'
R8 = '工作区或运行环境的路径含有空格，charm 无法处理；请移到不含空格的路径'
U4 = '不是 NIfTI 影像（需要单个 .nii 或 .nii.gz 文件）'
U5 = '不支持 .hdr/.img 成对文件；请转换为单个 .nii.gz 文件'
U6 = '影像须为三维（当前维度 {0}）'
U7 = '每个方向须有64至1024个体素（当前 {0}）'
U8 = '体素尺寸须在0.3至2.0 mm之间（当前 {0} mm）'
U9 = '视野过小（{0} mm）；需覆盖整个头部，每个方向至少100 mm'
U10 = '不支持的体素数据类型 {0}'
U11 = '影像文件不完整或已损坏'
U12 = '影像的空间单位须为毫米'
U14 = '影像解压后超过 2 GiB'

_DATETIME = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z')
_SHA256 = re.compile('[a-f0-9]{64}')
_LOG = re.compile(r'logs/(?:check|package|table|verify)\.log')
_LABEL_LIMIT = 80
_NAME_LIMIT = 255
RECORD_KEYS = ('schema', 'id', 'label', 'status', 'created_at', 'updated_at', 'finished_at', 'revision', 'scans',
               'build', 'error', 'package', 'measurements', 'disk_bytes')
SCAN_KEYS = ('file', 'name', 'bytes', 'sha256', 'format', 'gzip', 'shape', 'voxel_mm', 'datatype')
BUILD_KEYS = ('attempt', 'stage', 'step', 'step_detail', 'stage_progress', 'progress', 'started_at',
              'stage_started_at', 'forceqform', 'check', 'stages', 'process')
ERROR_KEYS = ('stage', 'code', 'message', 'detail', 'log')
MEASUREMENT_KEYS = ('circumference_mm', 'cephalic_index', 'length_mm', 'breadth_mm')
PROCESS_KEYS = ('pid', 'boot_id', 'step', 'started_at')


class Damaged(ValueError):
    """A record that fails its checks."""


class ScanError(ValueError):
    """A scan the upload refuses: ``message`` is the answer (400)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def is_personal(value: Any) -> bool:
    """Whether ``value`` is a personal head id."""
    return isinstance(value, str) and PERSONAL_HEAD_ID.fullmatch(value) is not None


# --- The record ------------------------------------------------------------------------------------------------------

def _number(value: Any) -> bool:
    return jsjson.is_number(value) and math.isfinite(jsjson.to_number(value))


def _integer(value: Any, low: int = 0) -> bool:
    return jsjson.is_integer(value) and jsjson.to_number(value) >= low


def _date(value: Any) -> bool:
    return isinstance(value, str) and _DATETIME.fullmatch(value) is not None and _parse_date(value) is not None


def _exact(value: Any, keys: tuple) -> bool:
    return isinstance(value, dict) and set(value) == set(keys) and len(value) == len(keys)


def valid_label(value: Any) -> bool:
    """A name: 1 to 80 characters once trimmed, without control characters."""
    return (isinstance(value, str) and value == value.strip() and 1 <= len(value) <= _LABEL_LIMIT
            and not any(ord(c) < 32 or 0x7f <= ord(c) < 0xa0 or c in '\u2028\u2029' for c in value))


def _check_scan(role: str, scan: Any) -> None:
    if scan is None:
        return
    if (not _exact(scan, SCAN_KEYS) or scan['file'] not in SCAN_FILES[role]
            or not (scan['name'] is None or (isinstance(scan['name'], str) and len(scan['name']) <= _NAME_LIMIT))
            or not _integer(scan['bytes'], 1) or not (isinstance(scan['sha256'], str) and _SHA256.fullmatch(scan['sha256']))
            or scan['format'] not in ('nifti1', 'nifti2') or not isinstance(scan['gzip'], bool)
            or scan['gzip'] != scan['file'].endswith('.gz')
            or not (isinstance(scan['shape'], list) and len(scan['shape']) == 3 and all(_integer(v, 1) for v in scan['shape']))
            or not (isinstance(scan['voxel_mm'], list) and len(scan['voxel_mm']) == 3
                    and all(_number(v) for v in scan['voxel_mm']))
            or not isinstance(scan['datatype'], str)):
        raise Damaged()


def _check_build(build: Any) -> None:
    if build is None:
        return
    if (not _exact(build, BUILD_KEYS) or not _integer(build['attempt'], 1)
            or not (build['stage'] is None or build['stage'] in STAGES)
            or not (build['step'] is None or isinstance(build['step'], str))
            or not (build['step_detail'] is None or isinstance(build['step_detail'], dict))
            or not (_number(build['stage_progress']) and 0 <= build['stage_progress'] <= 1)
            or not (_number(build['progress']) and 0 <= build['progress'] <= 1)
            or not _date(build['started_at']) or not (build['stage_started_at'] is None or _date(build['stage_started_at']))
            or not (build['forceqform'] is None or isinstance(build['forceqform'], bool))
            or not (build['check'] is None or isinstance(build['check'], dict))
            or not isinstance(build['stages'], dict) or not set(build['stages']) <= set(STAGES)
            or not all(_exact(entry, ('seconds', 'finished_at')) and _number(entry['seconds'])
                       and _date(entry['finished_at']) for entry in build['stages'].values())):
        raise Damaged()
    process = build['process']
    if process is not None and (not _exact(process, PROCESS_KEYS) or not _integer(process['pid'], 1)
                                or not (process['boot_id'] is None or isinstance(process['boot_id'], str))
                                or process['step'] not in STEPS or not _date(process['started_at'])):
        raise Damaged()


def validate_record(value: Any, id: str) -> dict:
    """The record with its members in order, or ``Damaged``."""
    if not _exact(value, RECORD_KEYS):
        raise Damaged()
    if (value['schema'] != SCHEMA or value['id'] != id or not is_personal(id) or value['status'] not in STATUSES
            or not valid_label(value['label']) or not _date(value['created_at']) or not _date(value['updated_at'])
            or not (value['finished_at'] is None or _date(value['finished_at'])) or not _integer(value['revision'], 1)
            or not (value['disk_bytes'] is None or _integer(value['disk_bytes']))):
        raise Damaged()
    scans = value['scans']
    if not _exact(scans, ('t1', 't2')):
        raise Damaged()
    for role in ('t1', 't2'):
        _check_scan(role, scans[role])
    _check_build(value['build'])
    error = value['error']
    if error is not None and (not _exact(error, ERROR_KEYS) or error['stage'] not in STAGES
                              or not isinstance(error['code'], str) or not isinstance(error['message'], str)
                              or not (error['detail'] is None or isinstance(error['detail'], str))
                              or not (error['log'] is None or (isinstance(error['log'], str) and _LOG.fullmatch(error['log'])))):
        raise Damaged()
    if not (value['package'] is None or isinstance(value['package'], dict)):
        raise Damaged()
    measurements = value['measurements']
    if measurements is not None and (not _exact(measurements, MEASUREMENT_KEYS)
                                     or not all(_number(measurements[key]) for key in MEASUREMENT_KEYS)):
        raise Damaged()
    if value['status'] == 'ready' and (value['package'] is None or value['finished_at'] is None):
        raise Damaged()
    if value['status'] in RUNNING and value['build'] is None:
        raise Damaged()
    return {key: value[key] for key in RECORD_KEYS}


def read_record(folder: str, id: str, maximum: int = MAX_RECORD_BYTES) -> dict:
    """The checked record of the head folder ``folder``: ``head.json`` a regular file with one link and at most
    ``maximum`` bytes, read without following a link. Raises ``Damaged`` or the system error (``ENOENT`` ...)."""
    path = nodepath.join(folder, RECORD)
    info = nodefs.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > maximum:
        raise Damaged()
    try:
        fd = os.open(nodefs.encode(path), os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0))
    except OSError as error:
        raise nodefs.system_error(error, 'open', path) from None
    try:
        actual = os.fstat(fd)
        if actual.st_ino != info.st_ino or actual.st_dev != info.st_dev:
            raise Damaged()
        data = b''
        while len(data) <= maximum:
            chunk = os.read(fd, maximum + 1 - len(data))
            if not chunk:
                break
            data += chunk
    finally:
        os.close(fd)
    if len(data) > maximum:
        raise Damaged()
    try:
        value = jsjson.parse(jsjson.decode_body(data))
    except ValueError:
        raise Damaged() from None
    return validate_record(value, id)


class PersonalHeadDirectory:
    """The personal heads of the workspace ``workspace`` as the design identity sees them.

    ``workspace`` is W as configured; ``.workspace`` its real path (``realpath(3)``, taken on first use: the service
    builds this object before the queue creates W). ``directory(id)`` is the real path of ``W/heads/<id>``: a plain
    directory (not a link) inside ``W/heads``, itself a plain directory, whose ``head.json`` passes its checks with
    status ``ready``; otherwise ``IdentityError(NOT_READY)``."""

    def __init__(self, workspace: str):
        self.path = nodepath.resolve(workspace)
        self._real: Optional[str] = None

    @property
    def workspace(self) -> str:
        if self._real is None:
            self._real = nodefs.realpath(self.path)
        return self._real

    def folder(self, head_id: Any) -> str:
        """The real path of ``W/heads/<id>`` when it and ``W/heads`` are plain directories; ``IdentityError(NOT_READY)``
        otherwise. The record is not read."""
        if not is_personal(head_id):
            raise IdentityError(NOT_READY)
        try:
            heads = nodepath.join(self.workspace, HEADS)
            folder = nodepath.join(heads, head_id)
            for path in (heads, folder):
                if not stat.S_ISDIR(nodefs.lstat(path).st_mode) or nodefs.realpath(path) != path:
                    raise IdentityError(NOT_READY)
        except OSError:
            raise IdentityError(NOT_READY) from None
        return folder

    def directory(self, head_id: Any) -> str:
        folder = self.folder(head_id)
        try:
            record = read_record(folder, head_id)
        except (OSError, ValueError):
            raise IdentityError(NOT_READY) from None
        if record['status'] != 'ready':
            raise IdentityError(NOT_READY)
        return folder


def private_text(directory: Optional[PersonalHeadDirectory], text: Any) -> Any:
    """``text`` with the workspace's absolute path (as configured and real) written ``workspace:``
    (``<W>/heads/<id>/x`` becomes ``workspace:heads/<id>/x``, the spelling of the identity's rows); a value that is not
    a string, or no ``directory``, leaves ``text`` unchanged. The design jobs (slice 14) and the radius jobs of a
    personal head (slice 15) pass every text they store or show through it."""
    if not isinstance(text, str) or directory is None:
        return text
    bases = {directory.path}
    try:
        bases.add(directory.workspace)
    except OSError:
        pass
    names = '|'.join(re.escape(base) for base in sorted(bases, key=len, reverse=True) if base not in ('', '/'))
    return re.sub(f'(?:{names})(?:/|(?![\\w.-]))', 'workspace:', text) if names else text


# --- NIfTI check -----------------------------------------------------------------------------------------------------

# NIfTI datatype codes the build takes, with their bits per voxel and names.
DATATYPES = {2: (8, 'uint8'), 4: (16, 'int16'), 8: (32, 'int32'), 16: (32, 'float32'), 64: (64, 'float64'),
             256: (8, 'int8'), 512: (16, 'uint16'), 768: (32, 'uint32')}
_CHUNK = 1 << 20


def _figure(value: float) -> str:
    return f'{value:.4g}' if math.isfinite(value) else str(value)


def _times(values) -> str:
    return '×'.join(values)


def _read_header(path: str, decompressed_limit: int) -> tuple[bytes, int, bool]:
    """The first 544 bytes of the image (decompressed), its length (decompressed) and whether it was gzip."""
    with open(path, 'rb') as handle:
        magic = handle.read(2)
    if magic != b'\x1f\x8b':
        with open(path, 'rb') as handle:
            head = handle.read(544)
        return head, os.path.getsize(path), False
    head = b''
    length = 0
    try:
        with gzip.open(path, 'rb') as stream:
            while True:
                chunk = stream.read(_CHUNK)
                if not chunk:
                    break
                if len(head) < 544:
                    head += chunk[:544 - len(head)]
                length += len(chunk)
                if length > decompressed_limit:
                    raise ScanError(U14)
    except (OSError, EOFError, zlib.error):  # gzip.BadGzipFile is an OSError: a bad CRC, length or stream
        raise ScanError(U11) from None
    return head, length, True


def inspect_scan(path: str, decompressed_limit: int = DECOMPRESSED_LIMIT) -> dict:
    """``{format, gzip, shape, voxel_mm, datatype}`` of a single-file NIfTI-1 or NIfTI-2 image (gzip or not), read
    with the standard library; ``ScanError`` with the upload's message otherwise (U4–U12, U14), in the order of the
    checks: the stream, the header, the dimensions, the voxel sizes, the voxel counts, the extent, the datatype, the
    units and the data size."""
    head, length, compressed = _read_header(path, decompressed_limit)
    if len(head) < 4:
        raise ScanError(U4)
    order = next((o for o in '<>' if struct.unpack(o + 'i', head[:4])[0] in (348, 540)), None)
    if order is None:
        raise ScanError(U4)
    size = struct.unpack(order + 'i', head[:4])[0]
    if size == 348:
        if len(head) < 348:
            raise ScanError(U11)
        magic = head[344:348]
        if magic == b'ni1\0':
            raise ScanError(U5)
        if magic != b'n+1\0':
            raise ScanError(U4)
        dims = struct.unpack(order + '8h', head[40:56])
        datatype, bitpix = struct.unpack(order + '2h', head[70:74])
        pixdim = struct.unpack(order + '8f', head[76:108])
        offset = struct.unpack(order + 'f', head[108:112])[0]
        units = head[123]
        format = 'nifti1'
    else:
        if len(head) < 540:
            raise ScanError(U11)
        magic = head[4:12]
        if magic == b'ni2\0\r\n\x1a\n':
            raise ScanError(U5)
        if magic != b'n+2\0\r\n\x1a\n':
            raise ScanError(U4)
        datatype, bitpix = struct.unpack(order + '2h', head[12:16])
        dims = struct.unpack(order + '8q', head[16:80])
        pixdim = struct.unpack(order + '8d', head[104:168])
        offset = struct.unpack(order + 'q', head[168:176])[0]
        units = struct.unpack(order + 'i', head[500:504])[0]
        format = 'nifti2'
    rank = dims[0]
    if not (rank == 3 or (rank == 4 and dims[4] == 1)):
        shown = dims[1:1 + rank] if 1 <= rank <= 7 else (rank,)
        raise ScanError(U6.format(_times(str(d) for d in shown)))
    shape = dims[1:4]
    voxels = [abs(v) for v in pixdim[1:4]]
    # The voxel sizes before the voxel counts: a thick-slice scan (IXI014's T2, 256 x 256 x 28 at 4.98 mm) is
    # refused for its slices' thickness, the cause, not for its 28 slices.
    if not all(0.3 <= v <= 2.0 for v in voxels):
        raise ScanError(U8.format(_times(_figure(v) for v in voxels)))
    if not all(64 <= d <= 1024 for d in shape):
        raise ScanError(U7.format(_times(str(d) for d in shape)))
    extent = [d * v for d, v in zip(shape, voxels)]
    if not all(e >= 100 for e in extent):
        raise ScanError(U9.format(_times(_figure(e) for e in extent)))
    if datatype not in DATATYPES or DATATYPES[datatype][0] != bitpix:
        raise ScanError(U10.format(datatype))
    if units & 7 not in (0, 2):
        raise ScanError(U12)
    voxel_count = shape[0] * shape[1] * shape[2]
    if not math.isfinite(offset) or offset < size or offset + voxel_count * bitpix // 8 > length:
        raise ScanError(U11)
    return {'format': format, 'gzip': compressed, 'shape': [int(d) for d in shape],
            'voxel_mm': [float(v) for v in voxels], 'datatype': DATATYPES[datatype][1]}


# --- Requirements --------------------------------------------------------------------------------------------------

def activity_monitor_available(memsize: int, page_size: int, internal: int, purgeable: int, wired: int,
                               compressor: int) -> int:
    """Available memory as Activity Monitor counts it: total memory less app memory (internal less purgeable
    pages), wired memory and the compressor's pages."""
    return memsize - (internal - purgeable + wired + compressor) * page_size


class _VMStatistics64(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in ('free_count', 'active_count', 'inactive_count', 'wire_count')] + [
        ('zero_fill_count', ctypes.c_uint64), ('reactivations', ctypes.c_uint64), ('pageins', ctypes.c_uint64),
        ('pageouts', ctypes.c_uint64), ('faults', ctypes.c_uint64), ('cow_faults', ctypes.c_uint64),
        ('lookups', ctypes.c_uint64), ('hits', ctypes.c_uint64), ('purges', ctypes.c_uint64),
        ('purgeable_count', ctypes.c_uint32), ('speculative_count', ctypes.c_uint32),
        ('decompressions', ctypes.c_uint64), ('compressions', ctypes.c_uint64), ('swapins', ctypes.c_uint64),
        ('swapouts', ctypes.c_uint64), ('compressor_page_count', ctypes.c_uint32), ('throttled_count', ctypes.c_uint32),
        ('external_page_count', ctypes.c_uint32), ('internal_page_count', ctypes.c_uint32),
        ('total_uncompressed_pages_in_compressor', ctypes.c_uint64)]


def available_memory() -> Optional[int]:
    """Bytes of available memory: Activity Monitor's count on macOS (``hw.memsize``, ``hw.pagesize`` and
    ``host_statistics64``), ``MemAvailable`` elsewhere; ``None`` when it cannot be read."""
    try:
        if sys.platform == 'darwin':
            libc = ctypes.CDLL(ctypes.util.find_library('c'), use_errno=True)

            def sysctl(name: str) -> int:
                value = ctypes.c_uint64(0)
                size = ctypes.c_size_t(ctypes.sizeof(value))
                if libc.sysctlbyname(name.encode(), ctypes.byref(value), ctypes.byref(size), None,
                                     ctypes.c_size_t(0)) != 0:
                    raise OSError(ctypes.get_errno(), name)
                return value.value

            stats = _VMStatistics64()
            count = ctypes.c_uint32(ctypes.sizeof(_VMStatistics64) // 4)
            libc.mach_host_self.restype = ctypes.c_uint32
            if libc.host_statistics64(libc.mach_host_self(), 4, ctypes.byref(stats), ctypes.byref(count)) != 0:
                return None
            return activity_monitor_available(sysctl('hw.memsize'), sysctl('hw.pagesize'), stats.internal_page_count,
                                              stats.purgeable_count, stats.wire_count, stats.compressor_page_count)
        with open('/proc/meminfo', encoding='ascii') as handle:
            for line in handle:
                if line.startswith('MemAvailable:'):
                    return int(line.split()[1]) * 1024
    except (OSError, AttributeError, ValueError):
        return None
    return None


def _rosetta() -> bool:
    try:
        return subprocess.run(['/usr/bin/arch', '-x86_64', '/usr/bin/true'], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _disk_free(path: str) -> int:
    while not os.path.exists(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return shutil.disk_usage(path).free


class Probes:
    """What the requirements measure, replaceable for tests: ``platform()`` (``sys.platform``), ``machine()``,
    ``rosetta()``, ``memory()`` (available bytes or ``None``), ``disk_free(path)``, ``runtime(root, python)`` (the
    SimNIBS runtime and its charm), ``installed(root)`` (whether this is the installed application, which has no
    setup script to name) and ``clock()`` (seconds, for the Rosetta memo)."""

    def __init__(self, **replace: Callable):
        self.platform: Callable[[], str] = lambda: sys.platform
        self.machine: Callable[[], str] = platform_module.machine
        self.rosetta: Callable[[], bool] = _rosetta
        self.memory: Callable[[], Optional[int]] = available_memory
        self.disk_free: Callable[[str], int] = _disk_free
        self.runtime: Callable[[str, str], bool] = _runtime
        self.installed: Callable[[str], bool] = _installed
        self.clock: Callable[[], float] = time.monotonic
        for name, value in replace.items():
            if not hasattr(self, name):
                raise TypeError(f'unknown probe {name}')
            setattr(self, name, value)


def _runtime(root: str, python: str) -> bool:
    from ..server.routes.data_status import has_direct_fem  # the data status's own check

    charm = os.path.join(os.path.dirname(os.path.abspath(python)), 'charm')
    return has_direct_fem(root, python) and os.path.isfile(charm) and os.access(charm, os.X_OK)


def _installed(root: str) -> bool:
    from .runtime import installed_form  # the form ``doctor`` and the data status report

    return installed_form(root)


ROSETTA_PASS_SECONDS = 600.0
ROSETTA_FAIL_SECONDS = 30.0


class Requirements:
    """The build's requirements on root R, the native interpreter and the workspace W (``rows()``), in the order
    the build checks them: platform, Rosetta 2 (on Apple silicon only), the SimNIBS runtime with charm, the full
    Ernie m2m folder with its MNI transforms, paths without whitespace (SimNIBS splits CAT commands on spaces),
    available memory (Activity Monitor's count, at least 48 GiB) and the workspace disk (at least 6 GiB free). Each
    row is ``{id, ok, value?, message?}``; a cache-only service adds ``{id: 'service', ok: false, message: R7}``.
    A Rosetta pass is remembered 10 minutes and a failure 30 s; the Ernie mesh digest by the file's stat stamp.
    A missing runtime is refused with ``R3`` in a checkout and with ``R3B`` in the installed application, which has
    no setup script to run."""

    def __init__(self, root: str, python: str, workspace: str, probes: Optional[Probes] = None):
        self.root = root
        self.python = python
        self.workspace = workspace
        self.probes = probes or Probes()
        self._rosetta: Optional[tuple[bool, float]] = None
        self._mesh: Optional[tuple[tuple, str]] = None

    def _rosetta_ok(self) -> bool:
        now = self.probes.clock()
        if self._rosetta is not None:
            ok, at = self._rosetta
            if now - at < (ROSETTA_PASS_SECONDS if ok else ROSETTA_FAIL_SECONDS):
                return ok
        ok = bool(self.probes.rosetta())
        self._rosetta = (ok, now)
        return ok

    def _mesh_digest(self, path: str) -> str:
        info = os.stat(path)
        stamp = (os.path.realpath(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
        if self._mesh is not None and self._mesh[0] == stamp:
            return self._mesh[1]
        sha = hashlib.sha256()
        with open(path, 'rb') as handle:
            for chunk in iter(lambda: handle.read(_CHUNK), b''):
                sha.update(chunk)
        self._mesh = (stamp, sha.hexdigest())
        return self._mesh[1]

    def _ernie(self) -> Optional[str]:
        """``None`` when the full Ernie m2m folder is there and its mesh is the frozen one, else the message. The
        folder may be a link out of R (the builder follows it too)."""
        folder = os.path.join(self.root, ERNIE_M2M)
        mesh = os.path.join(folder, 'ernie.msh')
        if not os.path.isfile(mesh) or not os.path.isfile(os.path.join(folder, 'toMNI', 'Conform2MNI_nonl.nii.gz')):
            return R4
        try:
            from . import data_packages  # the configuration is a resource of the package (phase 4, slice 13)
            config = jsjson.parse(nodefs.decode(nodefs.read_file(data_packages.path(self.root, ERNIE_CONFIG))))
            expected = config.get('mesh_sha256') if isinstance(config, dict) else None
            if not isinstance(expected, str) or self._mesh_digest(mesh) != expected:
                return R4B
        except (OSError, ValueError):
            return R4B
        return None

    def _paths(self) -> bool:
        try:
            workspace = os.path.realpath(self.workspace)
            prefix = os.path.dirname(os.path.dirname(os.path.realpath(self.python)))
        except OSError:
            return False
        return not re.search(r'\s', workspace) and not re.search(r'\s', prefix)

    def rows(self, cache_only: bool = False) -> list[dict]:
        probes = self.probes
        rows: list[dict] = []
        system = probes.platform()
        rows.append({'id': 'platform', 'ok': system == 'darwin', 'value': system,
                     **({} if system == 'darwin' else {'message': R1.format(system)})})
        if system == 'darwin' and probes.machine() == 'arm64':
            ok = self._rosetta_ok()
            rows.append({'id': 'rosetta', 'ok': ok, **({} if ok else {'message': R2})})
        else:
            rows.append({'id': 'rosetta', 'ok': True})
        ok = bool(probes.runtime(self.root, self.python))
        # A checkout gets the runtime from its setup script; the installed application has neither.
        rows.append({'id': 'runtime', 'ok': ok,
                     **({} if ok else {'message': R3B if probes.installed(self.root) else R3})})
        message = self._ernie()
        rows.append({'id': 'ernie', 'ok': message is None, **({} if message is None else {'message': message})})
        ok = self._paths()
        rows.append({'id': 'paths', 'ok': ok, **({} if ok else {'message': R8})})
        available = probes.memory()
        if available is None:
            rows.append({'id': 'memory', 'ok': False, 'value': None, 'message': R5B})
        else:
            gib = _gib_down(available)
            ok = available >= MEMORY_REQUIRED_GIB * GIB
            rows.append({'id': 'memory', 'ok': ok, 'value': gib, **({} if ok else {'message': R5.format(f'{gib:.1f}')})})
        free = probes.disk_free(self.workspace)
        gib = _gib_down(free)
        ok = free >= DISK_REQUIRED_GIB * GIB
        rows.append({'id': 'disk', 'ok': ok, 'value': gib, **({} if ok else {'message': R6.format(f'{gib:.1f}')})})
        if cache_only:
            rows.append({'id': 'service', 'ok': False, 'message': R7})
        return rows


def _gib_down(count: float) -> float:
    """``count`` bytes in GiB rounded down to one decimal: a row below its bound never shows the bound itself (47.97
    GiB is 47.9, not 48.0)."""
    return math.floor(count * 10 / GIB) / 10


def first_refusal(rows: list[dict]) -> Optional[dict]:
    """The first failing row other than the cache-only one, or ``None``."""
    return next((row for row in rows if not row['ok'] and row['id'] != 'service'), None)
