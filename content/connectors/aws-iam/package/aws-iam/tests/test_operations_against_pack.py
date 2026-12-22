"""Every operation runs against the connector's own mockpack pack.

The ok-normal case of each of the 29 operations replays through the connector code
(real boto3, real XML parsing, the pack's stubs served locally) and the result is
validated against the typed model in ``typed/aws_iam.py`` - so a stub, a model and the
code that connects them cannot drift apart silently. Error-class cases prove the
refusals surface as ConnectorError with the vendor's code in the message.
"""
import importlib.util
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from conftest import ERROR_CASES, OK_PARAMS, PackServer, _config_for

PACKAGE_DIR = Path(__file__).resolve().parent.parent


def _typed_models():
    import sys
    spec = importlib.util.spec_from_file_location(
        'aws_iam_typed', PACKAGE_DIR / 'typed' / 'aws_iam.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['aws_iam_typed'] = module
    spec.loader.exec_module(module)
    return module.OPERATION_MODELS


OPERATION_MODELS = _typed_models()


def _run(package, config, operation, params):
    """Through the connector's own execute(): that is what a box runs, and it is
    where botocore's ClientError becomes the ConnectorError playbooks see."""
    return package.AWSIAM().execute(config, operation, params)


def _info_operations():
    return json.loads((PACKAGE_DIR / 'info.json').read_text())['operations']


def test_all_operations_have_a_typed_model_and_ok_params():
    ops = {o['operation'] for o in _info_operations()}
    assert ops == set(OPERATION_MODELS), 'info.json and OPERATION_MODELS disagree'
    assert ops == set(OK_PARAMS), 'the ok-normal params table and info.json disagree'


@pytest.mark.parametrize('operation', sorted(OK_PARAMS))
def test_ok_normal_matches_the_typed_model(operation, package, case_server):
    server = case_server('ok-normal', operation)
    result = _run(package, _config_for(server), operation, dict(OK_PARAMS[operation]))
    model = OPERATION_MODELS[operation]
    model.model_validate(result)


def test_health_check_against_the_pack(package, config):
    assert package.check_health(config) is True


@pytest.mark.parametrize('operation,case,want',
                         [(op, c, w) for op, cases in ERROR_CASES.items() for c, w in cases])
def test_error_cases_raise_connector_error(operation, case, want, package, case_server):
    server = case_server(case, operation)
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError) as err:
        _run(package, _config_for(server), operation, dict(OK_PARAMS[operation]))
    assert want in str(err.value), '%s %s: unexpected message %r' % (operation, case, err.value)


def test_disable_console_login_when_already_disabled(package, case_server):
    server = case_server('ok-already-disabled', 'disable_console_login')
    result = _run(package, _config_for(server), 'disable_console_login', {'user_name': 'alice'})
    assert result['Changed'] is False
    assert result['status'] == 'Success'


def test_delete_user_force_walks_the_cleanup_chain(package, case_server):
    server = case_server('ok-force', 'delete_user')
    result = _run(package, _config_for(server), 'delete_user', {'user_name': 'alice', 'force': True})
    assert result['status'] == 'Success'
    assert len(result['CleanupSteps']) >= 5
    # every AWS call the force cleanup makes was answered by the pack, in order
    actions = [b.split('Action=', 1)[1].split('&', 1)[0] for b in server.requests]
    assert actions[0] == 'DeleteLoginProfile' and actions[-1] == 'DeleteUser'
    assert len(actions) == 18


def test_list_users_reports_unknown_names(package, case_server):
    server = case_server('ok-with-missing', 'list_users')
    result = _run(package, _config_for(server), 'list_users', {'user_names': 'alice,ghost'})
    assert [u['UserName'] for u in result['Users']] == ['alice']
    assert result['NotFound'] == ['ghost']


def test_typed_models_reject_a_broken_shape():
    with pytest.raises(ValidationError):
        OPERATION_MODELS['list_users'].model_validate({'Users': 'not-a-list'})
