"""Offline test support for the aws-iam connector package.

- A stand-in for the FortiSOAR connector runtime (``connectors.core.connector``), so the
  package imports without a box.
- A stub HTTP server that serves the connector's own mockpack pack
  (``tests/mockpack/mappings``): the same stubs the grader and a ``mockpack serve``
  instance read. AWS's query protocol is POST to ``/`` with a form body, so matching is
  method + path + ``contains`` on the body (the subset these stubs use), plus WireMock
  scenario states for the multi-step cases.
"""
import importlib.util
import json
import logging
import re
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

PACKAGE_DIR = Path(__file__).resolve().parent.parent
PACK_DIR = PACKAGE_DIR / 'tests' / 'mockpack'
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


_install_sdk_stub()


@pytest.fixture(scope='session')
def package():
    """The connector package imported under a fixed name (its folder name has dashes)."""
    spec = importlib.util.spec_from_file_location(
        ALIAS, PACKAGE_DIR / 'connector.py', submodule_search_locations=[str(PACKAGE_DIR)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[ALIAS] = module
    spec.loader.exec_module(module)
    return module


class PackServer:
    """Serves the pack's stubs: AWS query protocol (POST /, form body).

    Matching = method + urlPath + every bodyPattern (contains). Scenario state follows
    WireMock: a stub with requiredScenarioState only matches while the scenario is in
    that state; answering moves it to newScenarioState.

    ``case`` pins the server to one case of the pack and ``operation`` to one
    connector operation (a replay knows which outcome it wants), which keeps
    ok and error stubs - and different operations' chains - from crossing."""

    def __init__(self, mappings_dir=PACK_DIR / 'mappings', case=None, operation=None):
        self.stubs = []
        self.state = {}           # scenarioName -> current state
        self.requests = []
        for f in sorted(Path(mappings_dir).glob('*.json')):
            stub = json.loads(f.read_text(encoding='utf-8'))
            meta = (stub.get('metadata') or {}).get('mockpack') or {}
            if case and meta.get('case') != case:
                continue
            if operation and meta.get('operation') not in (operation, '_common'):
                continue
            stub['_file'] = f.name
            self.stubs.append(stub)

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get('Content-Length') or 0)
                body = self.rfile.read(length).decode('utf-8', 'replace') if length else ''
                outer.requests.append(body)
                want_case = self.headers.get('x-mockpack-case')
                stub = outer.match(body, want_case)
                if stub is None:
                    self.send_response(404)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                resp = stub['response']
                if 'jsonBody' in resp:
                    payload = json.dumps(resp['jsonBody']).encode()
                    ctype = (resp.get('headers') or {}).get('Content-Type', 'application/json')
                else:
                    payload = resp.get('body', '').encode()
                    ctype = (resp.get('headers') or {}).get('Content-Type')
                self.send_response(resp.get('status', 200))
                if ctype:
                    self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def match(self, body, want_case=None):
        cands = []
        for stub in self.stubs:
            req = stub['request']
            if req.get('method', 'ANY') not in ('ANY', 'POST'):
                continue
            if req.get('urlPath', '/') != '/':
                continue
            pats = req.get('bodyPatterns') or []
            if not all(p.get('contains') in body for p in pats if 'contains' in p):
                continue
            scen = stub.get('scenarioName')
            if scen:
                need = stub.get('requiredScenarioState')
                if need and self.state.get(scen, 'Started') != need:
                    continue
            cands.append(stub)
        if not cands:
            return None
        cands.sort(key=lambda s: (s.get('priority', 5), s['_file']))
        chosen = cands[0]
        scen = chosen.get('scenarioName')
        if scen and chosen.get('newScenarioState'):
            self.state[scen] = chosen['newScenarioState']
        return chosen

    def reset(self):
        self.state.clear()
        self.requests.clear()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


CONFIG = {
    'config_type': 'Access Credentials',
    'aws_region': 'us-east-1',
    'aws_access_key': 'AKIAIOSFODNN7EXAMPLE',
    'aws_secret_access_key': 'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY',
}


@pytest.fixture
def pack_server():
    server = PackServer()
    yield server
    server.close()


@pytest.fixture
def case_server():
    """A pack server pinned to one case (and operation): case_server('err-404') etc."""
    made = []

    def make(case, operation=None):
        server = PackServer(case=case, operation=operation)
        made.append(server)
        return server

    yield make
    for server in made:
        server.close()


def _config_for(server):
    cfg = dict(CONFIG)
    cfg['api_base_url'] = server.url
    return cfg


@pytest.fixture
def config(pack_server):
    return _config_for(pack_server)


# the params each operation needs for its ok-normal case (matches the stubs' case_meta)
OK_PARAMS = {
    'list_users': {},
    'get_user': {'user_name': 'alice'},
    'delete_user': {'user_name': 'alice'},
    'disable_console_login': {'user_name': 'alice'},
    'enable_console_login': {'user_name': 'alice', 'password': 'REDACTED'},
    'list_access_keys': {'user_name': 'alice'},
    'inactive_access_key': {'user_name': 'alice', 'access_key_id': 'AKIAIOSFODNN7EXAMPLE'},
    'activate_access_key': {'user_name': 'alice', 'access_key_id': 'AKIAIOSFODNN7EXAMPLE'},
    'delete_access_key': {'user_name': 'alice', 'access_key_id': 'AKIAIOSFODNN7EXAMPLE'},
    'create_access_key': {'user_name': 'alice'},
    'list_mfa_devices': {'user_name': 'alice'},
    'deactivate_mfa_device': {'user_name': 'alice', 'serial_number': 'arn:aws:iam::123456789012:mfa/alice'},
    'list_roles': {},
    'get_role': {'role_name': 'ec2-instance-role'},
    'delete_role': {'role_name': 'ec2-instance-role'},
    'list_groups': {},
    'get_group': {'group_name': 'soc-analysts'},
    'list_groups_for_user': {'user_name': 'alice'},
    'add_user_to_group': {'user_name': 'alice', 'group_name': 'soc-analysts'},
    'remove_user_from_group': {'user_name': 'alice', 'group_name': 'soc-analysts'},
    'attach_policy': {'entity_type': 'User', 'entity_name': 'alice',
                      'policy_arns': 'arn:aws:iam::aws:policy/ViewOnlyAccess'},
    'detach_policy': {'entity_type': 'User', 'entity_name': 'alice',
                      'policy_arns': 'arn:aws:iam::aws:policy/ViewOnlyAccess'},
    'list_attached_policies': {'entity_type': 'User', 'entity_name': 'alice'},
    'attach_deny_all_policy': {'entity_type': 'User', 'entity_name': 'alice'},
    'set_permissions_boundary': {'entity_type': 'User', 'entity_name': 'alice',
                                 'policy_arn': 'arn:aws:iam::aws:policy/ViewOnlyAccess'},
    'remove_permissions_boundary': {'entity_type': 'User', 'entity_name': 'alice'},
    'get_credential_report': {},
    'isolate_user': {'user_name': 'alice'},
    'get_events': {},
}

# error-class cases: (case, what the error message must contain)
ERROR_CASES = {
    'list_users': [('err-accessdenied', 'AccessDenied')],
    'get_user': [('err-noentity', 'cannot be found')],
    'delete_user': [('err-noentity', 'cannot be found')],
    'disable_console_login': [('err-accessdenied', 'AccessDenied')],
    'enable_console_login': [('err-accessdenied', 'AccessDenied')],
    'list_access_keys': [('err-noentity', 'cannot be found')],
    'inactive_access_key': [('err-noentity', 'cannot be found')],
    'activate_access_key': [('err-noentity', 'cannot be found')],
    'delete_access_key': [('err-noentity', 'cannot be found')],
    'create_access_key': [('err-accessdenied', 'AccessDenied')],
    'list_mfa_devices': [('err-noentity', 'cannot be found')],
    'deactivate_mfa_device': [('err-noentity', 'cannot be found')],
    'list_roles': [('err-accessdenied', 'AccessDenied')],
    'get_role': [('err-noentity', 'cannot be found')],
    'delete_role': [('err-noentity', 'cannot be found')],
    'list_groups': [('err-accessdenied', 'AccessDenied')],
    'get_group': [('err-noentity', 'cannot be found')],
    'list_groups_for_user': [('err-noentity', 'cannot be found')],
    'add_user_to_group': [('err-noentity', 'cannot be found')],
    'remove_user_from_group': [('err-noentity', 'cannot be found')],
    'attach_policy': [('err-noentity', 'cannot be found')],
    'detach_policy': [('err-noentity', 'cannot be found')],
    'list_attached_policies': [('err-noentity', 'cannot be found')],
    'attach_deny_all_policy': [('err-noentity', 'cannot be found')],
    'set_permissions_boundary': [('err-noentity', 'cannot be found')],
    'remove_permissions_boundary': [('err-noentity', 'cannot be found')],
    'get_credential_report': [('err-accessdenied', 'AccessDenied')],
    'isolate_user': [('err-noentity', 'cannot be found')],
    'get_events': [('err-accessdenied', 'AccessDenied')],
}
