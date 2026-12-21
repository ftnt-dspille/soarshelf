"""The base-URL override fields: empty keeps the real Microsoft hosts, a URL sends every call to a stub server."""

import importlib

import pytest

BASE = {'tenant_id': 'tenant-1', 'client_id': 'app', 'client_secret': 'secret-1', 'resource': 'https://graph.microsoft.com'}


def _mod(package, name):
    return importlib.import_module(package.__name__ + '.' + name)


def test_defaults_unchanged_without_override_fields(package):
    auth = _mod(package, 'auth')
    for config in ({}, dict(BASE), {**BASE, 'auth_base_url': '', 'api_base_url': '  '}):
        assert auth.login_base(config) == 'https://login.microsoftonline.com'
        assert auth.graph_base(config) == 'https://graph.microsoft.com'
    # the token cache key is the same as before for configurations without the override
    assert auth._key(dict(BASE)) == auth._key({**BASE, 'auth_base_url': ''})


def test_operation_reaches_stub_server(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/deviceManagement/managedDevices', {'value': [{'id': 'd1', 'deviceName': 'LAB-1'}]})
    config = {**BASE, 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph/'}
    result = ops.operations['list_managed_devices'](config, {})
    assert result['count'] == 1
    assert ('POST', '/login/tenant-1/oauth2/v2.0/token') in stub.paths()
    assert ('GET', '/graph/v1.0/deviceManagement/managedDevices') in stub.paths()


def test_error_from_stub_surfaces(package, stub):
    ops = _mod(package, 'operations')
    stub.route('GET', r'/graph/v1\.0/deviceManagement/managedDevices', {'error': {'code': 'ResourceNotFound', 'message': 'no'}}, status=404)
    config = {**BASE, 'client_id': 'app-err', 'auth_base_url': stub.url + '/login', 'api_base_url': stub.url + '/graph'}
    with pytest.raises(Exception, match='ResourceNotFound'):
        ops.operations['list_managed_devices'](config, {})


@pytest.mark.parametrize('bad', ['ftp://host', 'http://user' + ':pw@host', 'http://host/?a=b', 'not a url', 'http://host/#x'])
def test_malformed_override_rejected(package, bad):
    auth = _mod(package, 'auth')
    with pytest.raises(Exception):
        auth.graph_base({'api_base_url': bad})
