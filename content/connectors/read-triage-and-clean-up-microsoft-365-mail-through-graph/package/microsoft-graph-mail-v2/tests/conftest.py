"""Offline test support: a stand-in for the FortiSOAR connector runtime and a recording stub HTTP server."""

import importlib.util
import json
import logging
import datetime
import re
import ssl
import sys
import tempfile
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

PACKAGE_DIR = Path(__file__).resolve().parent.parent
ALIAS = 'connector_under_test'


def _install_sdk_stub():
    if 'connectors.core.connector' in sys.modules:
        return

    class ConnectorError(Exception):
        pass

    class Connector:
        def __init__(self, *args, **kwargs):
            pass

    module = types.ModuleType('connectors.core.connector')
    module.Connector = Connector
    module.ConnectorError = ConnectorError
    module.get_logger = logging.getLogger
    for name in ('connectors', 'connectors.core'):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules['connectors.core.connector'] = module


def _install_runtime_stubs():
    """The other FortiSOAR modules the connector imports; the token store is a no-op."""
    from unittest import mock
    utils = types.ModuleType('connectors.core.utils')
    utils.update_connnector_config = lambda *args, **kwargs: None
    sys.modules.setdefault('connectors.core.utils', utils)
    for name in ('connectors.cyops_utilities', 'connectors.cyops_utilities.builtins', 'django', 'django.conf',
                 'integrations', 'integrations.crudhub', 'connectors.environment', 'connectors.debug_utils',
                 'connectors.debug_utils.curl_script'):
        sys.modules.setdefault(name, mock.MagicMock())


_install_sdk_stub()
_install_runtime_stubs()


@pytest.fixture(scope='session')
def package():
    """The connector package imported under a fixed name (its folder name has dashes)."""
    spec = importlib.util.spec_from_file_location(
        ALIAS, PACKAGE_DIR / '__init__.py' if (PACKAGE_DIR / '__init__.py').exists() else PACKAGE_DIR / 'connector.py',
        submodule_search_locations=[str(PACKAGE_DIR)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = module
    spec.loader.exec_module(module)
    return module


def _self_signed_cert():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, '127.0.0.1')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    folder = tempfile.mkdtemp(prefix='stubtls')
    cert_path, key_path = folder + '/cert.pem', folder + '/key.pem'
    open(cert_path, 'wb').write(cert.public_bytes(serialization.Encoding.PEM))
    open(key_path, 'wb').write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                                 serialization.NoEncryption()))
    return cert_path, key_path


class StubServer:
    """Records every request; routes are (method, path regex) -> (status, json body)."""

    def __init__(self, tls=False):
        self.requests = []
        self.routes = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self):
                length = int(self.headers.get('Content-Length') or 0)
                body = self.rfile.read(length).decode() if length else ''
                outer.requests.append({'method': self.command, 'path': self.path.split('?')[0], 'query': self.path,
                                       'headers': dict(self.headers), 'body': body})
                for method, pattern, status, payload in outer.routes:
                    if method == self.command and re.fullmatch(pattern, self.path.split('?')[0]):
                        data = json.dumps(payload).encode()
                        self.send_response(status)
                        self.send_header('Content-Type', 'application/json')
                        self.send_header('Content-Length', str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                self.send_response(404)
                self.send_header('Content-Length', '0')
                self.end_headers()

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _serve

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        if tls:  # MSAL only accepts https authorities
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*_self_signed_cert())
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.url = '%s://127.0.0.1:%d' % ('https' if tls else 'http', self.httpd.server_address[1])
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def route(self, method, pattern, payload, status=200):
        self.routes.append((method, pattern, status, payload))

    def paths(self):
        return [(r['method'], r['path']) for r in self.requests]

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _login_routes(server, prefix='/login/tenant-1'):
    """Entra ID look-alike: OIDC discovery for MSAL plus the token endpoint."""
    server.route('GET', re.escape(prefix) + r'/v2\.0/\.well-known/openid-configuration', {
        'issuer': server.url + prefix + '/v2.0', 'authorization_endpoint': server.url + prefix + '/oauth2/v2.0/authorize',
        'token_endpoint': server.url + prefix + '/oauth2/v2.0/token'})
    server.route('POST', r'.*/oauth2/v2\.0/token', {'access_token': 'stub-token', 'expires_in': 3600, 'token_type': 'Bearer'})


@pytest.fixture
def stub():
    """HTTPS stub with Entra ID routes (tenant-1 under /login)."""
    server = StubServer(tls=True)
    _login_routes(server)
    yield server
    server.close()
