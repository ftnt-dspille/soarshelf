"""The base-URL override fields: empty keeps the real Microsoft hosts, one API URL routes Defender and Graph calls."""

import importlib

import pytest

CONFIG = {'auth_type': 'Without a User - Application Permission', 'resource': 'https://api.security.microsoft.com',
          'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1', 'verify_ssl': True, 'config_id': 'cfg'}
INFO = {'connector_name': 'stub', 'connector_version': '0'}


def _mod(package, name):
    return importlib.import_module(package.__name__ + '.' + name)


def test_defaults_unchanged_without_override_fields(package):
    auth = _mod(package, 'microsoft_api_auth')
    ms = auth.MicrosoftAuth(dict(CONFIG))
    assert ms.host == 'https://api.security.microsoft.com'
    assert ms.graph_host == 'https://graph.microsoft.com'
    assert ms.token_url == 'https://login.microsoftonline.com/tenant-1/oauth2/v2.0/token'
    assert ms.auth_url == 'https://login.microsoftonline.com/tenant-1'
    blank = auth.MicrosoftAuth({**CONFIG, 'api_base_url': '', 'auth_base_url': ' '})
    assert (blank.host, blank.graph_host, blank.token_url) == (ms.host, ms.graph_host, ms.token_url)


def test_operations_reach_stub_server(package, stub):
    layer = _mod(package, 'http_layer')
    layer._TOKENS.clear()
    stub.route('GET', r'/mock/api/alerts', {'value': [{'id': 'a1'}]})
    stub.route('POST', r'/mock/v1\.0/security/runHuntingQuery', {'results': []})
    config = {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/mock/'}
    assert layer.call('GET', 'defender', '/api/alerts', config, INFO) == {'value': [{'id': 'a1'}]}
    assert layer.call('POST', 'graph', '/v1.0/security/runHuntingQuery', config, INFO, body={'Query': 'x'}) == {'results': []}
    assert ('GET', '/mock/api/alerts') in stub.paths() and ('POST', '/mock/v1.0/security/runHuntingQuery') in stub.paths()
    assert {p for m, p in stub.paths() if m == 'POST'} >= {'/login/tenant-1/oauth2/v2.0/token'}


def test_error_from_stub_surfaces(package, stub):
    from connectors.core.connector import ConnectorError
    layer = _mod(package, 'http_layer')
    layer._TOKENS.clear()
    stub.route('GET', r'/mock/api/alerts', {'error': {'code': 'Forbidden', 'message': 'no access'}}, status=403)
    config = {**CONFIG, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/mock'}
    with pytest.raises(ConnectorError, match='403'):
        layer.call('GET', 'defender', '/api/alerts', config, INFO)


@pytest.mark.parametrize('field', ['api_base_url', 'auth_base_url'])
@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, field, bad):
    from connectors.core.connector import ConnectorError
    auth = _mod(package, 'microsoft_api_auth')
    with pytest.raises(ConnectorError):
        auth.MicrosoftAuth({**CONFIG, field: bad})
