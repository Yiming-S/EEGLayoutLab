"""The three covariance summaries of ``prior-summaries/``: inputs of the data-prior fit that
``phase4_baseline.py`` repeats (phase 4 plan, slice 4).

A fit refuses a covariance the cortical source model cannot explain, so the summaries are the model's own
covariance on a root's forward fields at 29 positions of the cap, for three sets of region gains, with correlated
noise and channel noise drawn from one seeded generator. They were made once, on the scratch root of the baseline,
and are kept as files: the comparison is of the fit, not of this script. To make them again (the worker's own
interpreter, one thread):

    cd ROOT && PYTHONPATH=ROOT/src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \\
        VECLIB_MAXIMUM_THREADS=1 .runtime/simnibs-4.6.0/bin/python \\
        CHECKOUT/tests/regression/make_prior_summaries.py ROOT CHECKOUT/tests/regression/prior-summaries
"""
import json, sys
from pathlib import Path
import numpy as np
from eeglayoutlab.workflows import data_prior as dp
from eeglayoutlab.core.models import data_prior as prior_model
from eeglayoutlab.adapters.formats import eeg_recording as er

root, out = Path(sys.argv[1]), Path(sys.argv[2])
positions = json.loads((root / er.MAPPING_PATH).read_text())['labels']['positions_mm']
names = [p[0] for p in positions[:85:3]]
xyz = np.array([p[1:] for p in positions[:85:3]], dtype=float)
data, pointer, table, field, inside, distances = dp.channel_fields(root, xyz)
names = [n for n, keep in zip(names, inside) if keep]
groups, _ = dp.atlas_groups(root, data)
model = prior_model.Model(field, xyz[inside], data['source_area_weights'], groups)
rng = np.random.default_rng(20261211)
for i, gains in enumerate(([2., 1., .5, 1.5, .8, .8, .3], [1.6, 1.2, .6, 1.8, .7, .9, .4], [2.4, .9, .5, 1.3, .9, .7, .35])):
    channel = rng.uniform(.01, .06, model.size)
    c = rng.uniform(.5, 2) * sum(g * b for g, b in zip(gains, model.blocks)) + .2 * model.correlated(20) \
        + model.centring @ np.diag(channel) @ model.centring
    summary = {'schema': er.SUMMARY_SCHEMA, 'label': f'model-{i}', 'mapping_id': er.cap_lookup(root)[2], 'channels': names,
               'xyz_mm': xyz[inside].tolist(), 'covariance': c.tolist(), 'processing': {'band_hz': [8., 30.]},
               'source': {'file': f'model-{i}.edf', 'sha256': '0' * 64}, 'epochs': {'used': 100}}
    (out / f'model-{i}.summary.json').write_text(json.dumps(summary) + '\n')
print(len(names), 'channels', int(inside.sum()), 'inside')
