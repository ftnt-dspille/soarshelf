"""Server URL (API) and Authority Base URL (override): empty keeps the real hosts, a URL goes to a stub server."""

import importlib

import pytest

BASE = {'auth_type': 'Without a User - Application Permission', 'tenant_id': 'tenant-1', 'client_id': 'app',
        'client_secret': 'secret-1', 'verify_ssl': False, 'config_id': 'cfg', 'resource': 'https://graph.microsoft.com'}


@pytest.fixture
def mods(package):
    return (importlib.import_module(package.__name__ + '.microsoft_api_auth'),
            importlib.import_module(package.__name__ + '.operations'))


def test_defaults_unchanged(mods):
    auth_mod, _ = mods
    for extra in ({}, {'auth_base_url': ''}, {'auth_base_url': None}):
        auth = auth_mod.MicrosoftAuth({**BASE, **extra})
        assert auth.authority_url == 'https://login.microsoftonline.com/tenant-1'
        assert auth.scope == ['https://graph.microsoft.com/.default']
        assert auth.msal_extra == {}


def _signed_in(auth_mod, config):
    """Health check mints the token through the authority and stores it on the configuration."""
    assert auth_mod._check_health(config) is True
    config.pop('connector_info', None)
    return config


def test_operation_reaches_stub_server(mods, stub):
    auth_mod, ops = mods
    stub.route('GET', r'/graph/v1\.0/users', {'value': [{'userPrincipalName': 'user@example.com'}]})
    config = {**BASE, 'auth_base_url': stub.url + '/login/', 'resource': stub.url + '/graph',
              'connector_info': {'connector_name': 'microsoft-graph-mail-v2', 'connector_version': '0.0.0'}}
    _signed_in(auth_mod, config)
    assert ops.list_mailbox_users(config, {}) == ['user@example.com']
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('GET', '/graph/v1.0/users') in stub.paths()
    assert stub.requests[-1]['headers']['Authorization'] == 'Bearer stub-token'


def test_error_from_stub_surfaces(mods, stub):
    auth_mod, ops = mods
    from connectors.core.connector import ConnectorError
    stub.route('GET', r'/graph/v1\.0/users/missing/messages', {'error': {'code': 'ErrorItemNotFound', 'message': 'gone'}}, status=404)
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'resource': stub.url + '/graph',
              'connector_info': {'connector_name': 'microsoft-graph-mail-v2', 'connector_version': '0.0.0'}}
    _signed_in(auth_mod, config)
    with pytest.raises(ConnectorError, match='ErrorItemNotFound'):
        ops.execute_api_request(config, {'endpoint': '/v1.0/users/missing/messages', 'method': 'GET'})


@pytest.mark.parametrize('bad', ['http://host/login', 'ftp://host', 'https://user' + ':pw@host', 'https://host/?a=b'])
def test_malformed_override_rejected(mods, bad):
    from connectors.core.connector import ConnectorError
    with pytest.raises(ConnectorError):
        mods[0].MicrosoftAuth({**BASE, 'auth_base_url': bad})
