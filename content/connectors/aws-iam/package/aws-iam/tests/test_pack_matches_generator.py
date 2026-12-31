"""The committed pack must be exactly what tests/mockpack/generate.py writes.

The pack is derived, not recorded: generate.py renders every stub from botocore's IAM
and CloudTrail service models. If this test fails, the committed stubs and the
generator have drifted apart - re-run `python3 tests/mockpack/generate.py` from the
package dir and commit the result together with whatever changed the pack.
"""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

PACKAGE_DIR = Path(__file__).resolve().parent.parent
PACK_DIR = PACKAGE_DIR / 'tests' / 'mockpack'


def _generator():
    spec = importlib.util.spec_from_file_location('aws_iam_pack_generator', PACK_DIR / 'generate.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['aws_iam_pack_generator'] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def regenerated(tmp_path_factory):
    """Run the generator against a copy of the package in a temp dir."""
    gen = _generator()
    pkg = tmp_path_factory.mktemp('package')
    shutil.copy(PACKAGE_DIR / 'info.json', pkg / 'info.json')
    gen.main(str(pkg))
    return pkg / 'tests' / 'mockpack'


def test_regenerated_pack_matches_the_committed_pack(regenerated):
    committed = sorted((PACK_DIR / 'mappings').glob('*.json'))
    fresh = sorted((regenerated / 'mappings').glob('*.json'))
    assert [f.name for f in fresh] == [f.name for f in committed], (
        'the generator and the committed mappings disagree on the file set - '
        're-run tests/mockpack/generate.py and commit the result')
    for new, old in zip(fresh, committed):
        assert new.read_bytes() == old.read_bytes(), (
            f'{old.name} differs from what generate.py writes - '
            're-run tests/mockpack/generate.py and commit the result')
    assert (regenerated / 'pack.json').read_bytes() == (PACK_DIR / 'pack.json').read_bytes(), (
        'pack.json differs from what generate.py writes - '
        're-run tests/mockpack/generate.py and commit the result')
