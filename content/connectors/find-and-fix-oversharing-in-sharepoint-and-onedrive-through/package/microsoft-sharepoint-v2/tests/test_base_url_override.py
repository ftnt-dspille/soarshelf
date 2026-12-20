"""The base-URL override fields: empty keeps the real Microsoft hosts, a URL sends every call to a stub server."""

import importlib

import pytest

BASE = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1'}


def _mod(package, name):
    return importlib.import_module(package.__name__ + '.' + name)


def test_defaults_unchanged_without_override_fields(package):
    auth, graph = _mod(package, 'auth'), _mod(package, 'graph')
    for config in (None, {}, dict(BASE), {**BASE, 'auth_base_url': '', 'api_base_url': '  '}):
        assert auth.login_base(config) == 'https://login.microsoftonline.com'
        assert auth.graph_base_for(config) == 'https://graph.microsoft.com/v1.0'
        assert graph.GraphClient(config or {}).graph_base == 'https://graph.microsoft.com/v1.0'


def test_operation_reaches_stub_server(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/sites/root', {'id': 'site-1', 'webUrl': 'https://contoso.example/'})
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph/'}
    result = ops.health_check(config, {})
    assert result['site_id'] == 'site-1'
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('GET', '/graph/v1.0/sites/root') in stub.paths()


def test_error_from_stub_surfaces(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/sites/root', {'error': {'code': 'accessDenied', 'message': 'nope'}}, status=403)
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph'}
    with pytest.raises(Exception, match='accessDenied'):
        ops.health_check(config, {})


def test_bad_token_response_surfaces(package, stub):
    ops = _mod(package, 'operations')
    stub.routes.clear()
    stub.route('POST', r'.*/oauth2/v2\.0/token', {'error': 'invalid_client', 'error_description': 'bad secret'}, status=401)
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph'}
    with pytest.raises(Exception, match='rejected'):
        ops.health_check(config, {})


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, bad):
    auth = _mod(package, 'auth')
    with pytest.raises(Exception):
        auth.graph_base_for({'api_base_url': bad})
