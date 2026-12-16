"""The members of the public values, as their constructors check them, and the writer's annotation (the adversarial
round of plan 0006: T45 and T12; ``eeglayoutlab.plugins``, "Values").

- A boolean is no number: an array given as nested sequences that mixes booleans (``True``, ``numpy.True_``, a
  boolean array as a row) with numbers is refused with ``TypeError`` naming the member, as an array of booleans
  alone is and as the host's check of a covariance refuses the same rows (``running._host_array``); numpy would
  otherwise make the booleans ``1`` and ``0``. So is one given as any other sequence than a list or a tuple (a
  ``UserList``: T12 of 1.0's whole-surface round). Arrays of numbers, numpy's or Python's, given either way, are
  taken.
- A writer returns a ``list`` or a ``tuple`` of ``TextFile``, which the host reads by exact type
  (``adapters/extensions/formats.py``); the protocol says so.
"""
from __future__ import annotations

from collections import UserList
from fractions import Fraction
import typing

import numpy as np
import pytest

from eeglayoutlab import plugins
from eeglayoutlab.adapters.extensions import formats, running

XYZ = [[1.5, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 9.0]]


def _points(**changes):
    members = {'names': ['Fp1', 'Fp2', 'Cz'], 'xyz': XYZ, 'unit': 'mm', 'frame': 'ernie_native', 'regions': None,
               **changes}
    return plugins.HeadPoints(**members)


@pytest.mark.parametrize('changes, member', [
    ({'xyz': [[True, 2.0, 3.0], *XYZ[1:]]}, 'xyz'),
    ({'xyz': [[1, 2, 3], [4, 5, 6], [7, 8, False]]}, 'xyz'),
    ({'xyz': [[np.True_, 1.5, 2.0], *XYZ[1:]]}, 'xyz'),
    ({'xyz': [np.array([True, False, True]), *XYZ[1:]]}, 'xyz'),
    ({'xyz': ((True, 2.0, 3.0), *map(tuple, XYZ[1:]))}, 'xyz'),
    ({'regions': [False, 1, 1]}, 'regions'),
    ({'regions': [0, np.True_, 1]}, 'regions'),
    ({'regions': [0, 1, 1.0]}, 'regions'),
    ({'xyz': [[np.array(True), 2.0, 3.0], *XYZ[1:]]}, 'xyz'),
    ({'regions': [0, np.array(1.0), 1]}, 'regions'),
    ({'frame': 'head', 'landmarks': {'NAS': [0, 1, True], 'LPA': [1, 0, 0], 'RPA': [-1, 0, 0]}}, 'NAS'),
    ({'xyz': UserList([[1, True, 3], *XYZ[1:]])}, 'xyz'),
    ({'xyz': UserList([UserList([1.5, 2.0, False]), *XYZ[1:]])}, 'xyz'),
    ({'xyz': [UserList([1.5, np.True_, 3.0]), *XYZ[1:]]}, 'xyz'),
    ({'regions': UserList([True, 0, 1])}, 'regions'),
    ({'frame': 'head', 'landmarks': {'NAS': UserList([0, 1, True]), 'LPA': [1, 0, 0], 'RPA': [-1, 0, 0]}}, 'NAS'),
])
def test_booleans_among_numbers_are_refused_by_their_member(changes, member):
    with pytest.raises(TypeError, match=member):
        _points(**changes)


def test_the_host_refuses_the_same_rows_in_a_covariance():
    assert running._host_array([[True, 2.0, 3.0], *XYZ[1:]]) is None
    assert running._host_array(XYZ) is not None


@pytest.mark.parametrize('xyz', [
    XYZ, np.array(XYZ), np.array(XYZ, dtype=np.float32), np.array([[1, 2, 3], [4, 5, 6], [7, 8, 9]], dtype=np.int16),
    [[np.float64(1.5), np.int32(2), 3], [np.float32(4), 5.0, np.uint8(6)], [7, 8, 9]],
    [np.array([1.5, 2.0, 3.0]), [4, 5, 6], (7, 8, 9)], [[Fraction(3, 2), 2, 3], [4, 5, 6], [7, 8, 9]],
    # 0-d arrays among the members, as taken before the round's fix (review of the fix round).
    [[np.array(1.5), np.array(2), 3], [4, 5, 6], [7, 8, 9]], [np.array(row) for row in XYZ],
    UserList(XYZ), UserList([UserList(row) for row in XYZ]),
])
def test_numbers_of_python_and_numpy_are_taken_either_way(xyz):
    points = _points(xyz=xyz, regions=[np.int64(0), 1, np.uint8(1)])
    assert points.xyz.dtype == np.float64 and points.xyz.tolist() == np.asarray(xyz, dtype=np.float64).tolist()
    assert points.regions.dtype == np.int64 and points.regions.tolist() == [0, 1, 1]


class _ArrayOfItsOwnDtype:
    """An array-like that numpy reads by ``__array__`` alone and that cannot give its members as objects, as an h5py
    ``Dataset`` (review of 1.0's whole-surface round): its dtype is its own."""

    def __init__(self, rows, dtype):
        self.rows, self.dtype = rows, dtype

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        raise OSError('no conversion path')

    def __array__(self, dtype=None, copy=None):
        if dtype is not None and np.dtype(dtype) == object:
            raise OSError('no conversion path')
        return np.asarray(self.rows, dtype=self.dtype)


def test_an_array_like_of_its_own_dtype_is_read_as_numpy_reads_it():
    """An object numpy reads by ``__array__`` is taken by its dtype, not member by member (the members' check is for
    sequences, which numpy would read with a boolean among numbers as 1 or 0); one of booleans is refused."""
    points = _points(xyz=_ArrayOfItsOwnDtype(XYZ, np.float64), regions=_ArrayOfItsOwnDtype([0, 1, 1], np.int64))
    assert points.xyz.tolist() == XYZ and points.regions.tolist() == [0, 1, 1]
    with pytest.raises(TypeError, match='regions'):
        _points(regions=_ArrayOfItsOwnDtype([True, False, True], np.bool_))


def test_a_noise_scene_given_as_lists_refuses_a_boolean_too():
    """The same check for every value: ``_floats`` and ``_indices`` are shared."""
    weights = [1.0] * 4
    weights[2] = True
    with pytest.raises(TypeError, match='source_weights'):
        plugins.NoiseScene(xyz_mm=np.zeros((8, 3)) + np.arange(8)[:, None], field=np.ones((8, 4)),
                           source_weights=weights, variance_v2=1.0, source_moment_am=1e-8, is_reference=False,
                           reference_xyz_mm=np.zeros((64, 3)), reference_field=np.ones((64, 4)))


def test_a_writer_returns_a_list_or_a_tuple_of_text_files():
    hint = typing.get_type_hints(plugins.CoordinateWriter.write)['return']
    assert hint == typing.Union[list[plugins.TextFile], tuple[plugins.TextFile, ...]]
    assert 'list or tuple' in ' '.join(plugins.CoordinateWriter.write.__doc__.split())
    # What the host reads, by exact type.
    one = plugins.TextFile('one.qa', 'ok')
    assert formats._copy_files([one]) == ([{'name': 'one.qa', 'text': 'ok'}], None)
    assert formats._copy_files((one,)) == ([{'name': 'one.qa', 'text': 'ok'}], None)
    assert formats._copy_files(UserList([one]))[0] is None
