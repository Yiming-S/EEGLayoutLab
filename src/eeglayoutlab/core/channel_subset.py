"""Channel-subset selection from recorded EEG covariance (``webapp/lib/channel-subset.ts``, phase 3 slice 12): the
public names of before. The module is ``eeglayoutlab.core.recordings.channel_subset``; new code imports from there.
"""
from __future__ import annotations

from .recordings.channel_subset import (CHANNEL_PRESENCE, DEFAULT_COUNTS, PRIOR_SCHEMA, RANDOM_DRAWS, SUBSET_SCHEMA,
                                        SUMMARY_SCHEMA, TEN_TWENTY, Matrix, channel_subsets, covariance_matrix,
                                        generator, greedy_order, reconstruction_error, restrict, stats)

__all__ = [
    'SUBSET_SCHEMA', 'SUMMARY_SCHEMA', 'PRIOR_SCHEMA',
    'DEFAULT_COUNTS', 'RANDOM_DRAWS', 'CHANNEL_PRESENCE', 'TEN_TWENTY',
    'Matrix', 'stats', 'covariance_matrix', 'restrict',
    'reconstruction_error', 'greedy_order', 'generator', 'channel_subsets',
]
