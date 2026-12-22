"""The base-URL override fields: empty keeps the real Microsoft hosts, a URL sends Graph and login calls to a stub server.
The Bot Framework token host is not covered by the override."""

import importlib

import pytest

CONFIG = {'auth_type': 'Without a User - Application Permission', 'resource': 'https://graph.microsoft.com',
          'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1', 'verify_ssl': True, 'config_id': 'cfg'}
INFO = {'connector_name': 'stub', 'connector_version': '0'}


def _mod(package, name):
    return importlib.import_module(package.__name__ + '.' + name)


def _with_token(auth, config):
    token = auth.MicrosoftAuth(config).generate_token(False)
    return {**config, 'accessToken': token['accessToken'], 'expiresOn': token['expiresOn'],
            'refresh_token': token.get('refresh_token')}


def test_defaults_unchanged_without_override_fields(package):
    auth = _mod(package, 'microsoft_api_auth')
    ms = auth.MicrosoftAuth(dict(CONFIG))
    assert ms.host == 'https://graph.microsoft.com'
    assert ms.token_url == 'https://login.microsoftonline.com/tenant-1/oauth2/v2.0/token'
    assert ms.auth_url == 'https://login.microsoftonline.com/tenant-1'
    blank = auth.MicrosoftAuth({**CONFIG, 'api_base_url': '', 'auth_base_url': '  '})
    assert (blank.host, blank.token_url, blank.auth_url) == (ms.host, ms.token_url, ms.auth_url)


def test_operation_reaches_stub_server(package, stub):
    auth, ops = _mod(package, 'microsoft_api_auth'), _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/teams', {'value': [{'id': 't1'}]})
    config = _with_token(auth, {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph/'})
    assert ops.api_request('GET', '/teams', INFO, config) == {'value': [{'id': 't1'}]}
    assert stub.paths() == [('POST', '/login/tenant-1/oauth2/v2.0/token'), ('GET', '/graph/v1.0/teams')]
    assert stub.requests[1]['headers']['Authorization'] == 'Bearer stub-token'


def test_error_from_stub_surfaces(package, stub):
    from connectors.core.connector import ConnectorError
    auth, ops = _mod(package, 'microsoft_api_auth'), _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/teams', {'error': {'code': 'Forbidden', 'message': 'no access'}}, status=403)
    config = _with_token(auth, {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph'})
    with pytest.raises(ConnectorError, match='403|Forbidden'):
        ops.api_request('GET', '/teams', INFO, config)


@pytest.mark.parametrize('field', ['api_base_url', 'auth_base_url'])
@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, field, bad):
    from connectors.core.connector import ConnectorError
    auth = _mod(package, 'microsoft_api_auth')
    with pytest.raises(ConnectorError):
        auth.MicrosoftAuth({**CONFIG, field: bad})
