"""The base-URL override fields: empty keeps the real Microsoft hosts, a URL sends every call to a stub server."""

import importlib

import pytest

CONFIG = {'auth_type': 'Without a User - Application Permission', 'resource': 'https://graph.microsoft.com',
          'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1', 'verify_ssl': True, 'config_id': 'cfg'}
INFO = {'connector_name': 'stub', 'connector_version': '0'}


def _mod(package, name):
    return importlib.import_module(package.__name__ + '.' + name)


def test_defaults_unchanged_without_override_fields(package):
    auth = _mod(package, 'microsoft_api_auth')
    ms = auth.MicrosoftAuth(dict(CONFIG))
    assert ms.host == 'https://graph.microsoft.com'
    assert ms.token_url == 'https://login.microsoftonline.com/tenant-1/oauth2/v2.0/token'
    assert ms.auth_url == 'https://login.microsoftonline.com/tenant-1'
    blank = auth.MicrosoftAuth({**CONFIG, 'api_base_url': ' ', 'auth_base_url': None})
    assert (blank.host, blank.token_url, blank.auth_url) == (ms.host, ms.token_url, ms.auth_url)
    # a plain-http server URL is still upgraded to https when no override is set
    assert auth.MicrosoftAuth({**CONFIG, 'resource': 'http://graph.example.com'}).host == 'https://graph.example.com'


def test_operation_reaches_stub_server(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/users', {'value': [{'id': 'u1'}]})
    config = {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph/'}
    result = ops.graph_request('GET', '/v1.0/users', config, INFO)
    assert result == {'value': [{'id': 'u1'}]}
    assert stub.paths() == [('POST', '/login/tenant-1/oauth2/v2.0/token'), ('GET', '/graph/v1.0/users')]
    assert stub.requests[1]['headers']['Authorization'] == 'Bearer stub-token'


def test_error_from_stub_surfaces(package, stub):
    from connectors.core.connector import ConnectorError
    ops = _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/users', {'error': {'code': 'Forbidden', 'message': 'no access'}}, status=403)
    config = {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph'}
    with pytest.raises(ConnectorError, match='403|Forbidden'):
        ops.graph_request('GET', '/v1.0/users', config, INFO)


@pytest.mark.parametrize('field', ['api_base_url', 'auth_base_url'])
@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, field, bad):
    from connectors.core.connector import ConnectorError
    auth = _mod(package, 'microsoft_api_auth')
    with pytest.raises(ConnectorError):
        auth.MicrosoftAuth({**CONFIG, field: bad})
