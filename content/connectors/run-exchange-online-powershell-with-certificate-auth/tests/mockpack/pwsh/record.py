#!/usr/bin/env python3
"""Record Exchange Online PowerShell fixtures for the fake pwsh (see docs/MOCKS.md).

Runs the connector's real operations against a live tenant through the real `pwsh`, wraps
subprocess.run inside runner.py to keep what each call sent and got back, sanitizes it with the
mockpack sanitizer and writes one JSON fixture per case into cases/. Read-only: write operations
are never called, and the one write-shaped probe uses -WhatIf.

Environment (never printed, never written to a fixture):
  EXO_APP_ID, EXO_ORGANIZATION       the Entra app (client) id and the tenant primary domain
  EXO_CERT_PATH                      PEM with the certificate and private key
  EXO_BAD_CERT_PATH                  PEM of a certificate that is NOT uploaded to the app (error case)
  EXO_MAILBOXES                      comma list of mailbox addresses to read (first one is the main subject)
  EXO_SANITIZE_TERMS                 optional: "Real Name=person-a,Other=person-b" display names to rewrite
  MOCKPACK_SRC                       path to a mockpack checkout's src/ (for the sanitizer)
  MOCKPACK_SANITIZE_SALT             optional salt for the placeholders
"""
import importlib
import json
import os
import re
import subprocess
import sys
import types
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG_DIR = HERE.parents[2] / 'package' / 'exchange-online-powershell'
CASES = HERE / 'cases'


def _stub_connector_core():
    core = types.ModuleType('connectors.core.connector')

    class ConnectorError(Exception):
        pass

    class Connector:
        pass

    import logging
    core.ConnectorError, core.Connector = ConnectorError, Connector
    core.get_logger = lambda name: logging.getLogger(name)
    for name in ('connectors', 'connectors.core'):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules['connectors.core.connector'] = core


def load_package():
    _stub_connector_core()
    pkg = types.ModuleType('exo_pkg')
    pkg.__path__ = [str(PKG_DIR)]
    sys.modules['exo_pkg'] = pkg
    return (importlib.import_module('exo_pkg.operations'), importlib.import_module('exo_pkg.runner'))


class Tape:
    """Wraps subprocess.run so every pwsh call is kept."""

    def __init__(self, runner):
        self.calls = []
        self._real = subprocess.run
        runner.subprocess = types.SimpleNamespace(
            run=self.run, TimeoutExpired=subprocess.TimeoutExpired)

    def run(self, argv, **kw):
        proc = self._real(argv, **kw)
        env = kw.get('env') or {}
        self.calls.append({
            'params': json.loads(env.get('EXO_PARAMS') or '{}'),
            'command': env.get('EXO_COMMAND') or None,
            'script': argv[-1],
            'stdout': proc.stdout, 'stderr': proc.stderr, 'exit_code': proc.returncode,
        })
        return proc


def first_body_line(body):
    for line in body.splitlines():
        if line.strip():
            return line.strip()
    return ''


def main():
    ops, runner = load_package()
    tape = Tape(runner)
    sys.path.insert(0, os.environ['MOCKPACK_SRC'])
    from mockpack.recorder.sanitize import Sanitizer, assert_clean

    app_id, org = os.environ['EXO_APP_ID'], os.environ['EXO_ORGANIZATION']
    cert, bad_cert = os.environ['EXO_CERT_PATH'], os.environ['EXO_BAD_CERT_PATH']
    boxes = [m.strip() for m in os.environ['EXO_MAILBOXES'].split(',') if m.strip()]
    main_box, second_box = boxes[0], boxes[1] if len(boxes) > 1 else boxes[0]
    good = {'appID': app_id, 'certificatePath': cert, 'organization': org, 'timeoutSeconds': '300'}

    terms = [(t.split('=')[0], t.split('=')[1]) for t in os.environ.get('EXO_SANITIZE_TERMS', '').split(',') if '=' in t]
    terms.append((org.split('.')[0], 'contoso'))
    san = Sanitizer(salt=os.environ.get('MOCKPACK_SANITIZE_SALT'), terms=terms)
    forbidden = [app_id, org, org.split('.')[0], *boxes, *[t[0] for t in terms]]

    # (operation, case, config, params). Reads only.
    plan = [
        ('get_mailbox', 'ok-normal', good, {'identity': main_box}),
        ('get_mailbox', 'ok-list', good, {'result_size': 5}),
        ('get_mailbox', 'err-not-found', good, {'identity': 'no.such.mailbox.example'}),
        ('get_mailbox_statistics', 'ok-normal', good, {'identity': main_box}),
        ('get_mailbox_permissions', 'ok-normal', good, {'identity': main_box}),
        ('get_mailbox_forwarding', 'ok-normal', good, {'identity': main_box}),
        ('get_inbox_rules', 'ok-normal', good, {'identity': main_box}),
        ('get_inbox_rules', 'ok-hidden', good, {'identity': second_box, 'include_hidden': True}),
        ('get_transport_rules', 'ok-normal', good, {}),
        ('get_transport_rules', 'err-not-found', good, {'rule': 'No such mail flow rule'}),
        ('get_message_trace', 'ok-normal', good, {'recipient': main_box}),
        ('get_quarantine_messages', 'ok-normal', good, {'recipient': main_box}),
        ('get_distribution_groups', 'ok-normal', good, {}),
        ('get_distribution_group_members', 'err-not-found', good, {'group': 'No such group'}),
        ('search_unified_audit_log', 'err-missing-role', good, {'result_size': 5}),  # Global Reader does not expose this cmdlet
        ('get_mailbox_audit_status', 'ok-normal', good, {'identity': main_box}),
        ('get_tenant_block_list', 'ok-normal', good, {'list_type': 'Sender'}),
        ('get_accepted_domains', 'ok-normal', good, {}),
        ('get_connectors', 'ok-normal', good, {}),
        ('execute_powershell_command', 'ok-normal', good, {'powerShellCommand': 'Get-AcceptedDomain | Select-Object Name, DomainName, DomainType'}),
        ('execute_powershell_command', 'err-missing-role', good, {'powerShellCommand': "Set-Mailbox -Identity '%s' -DeliverToMailboxAndForward $false -WhatIf" % main_box}),
        ('health_check', 'ok-normal', good, {}),
        ('get_accepted_domains', 'err-bad-certificate', dict(good, certificatePath=bad_cert), {}),
        ('get_accepted_domains', 'err-bad-app-id', dict(good, appID=str(uuid.uuid4())), {}),
        ('get_accepted_domains', 'err-bad-organization', dict(good, organization='no-such-tenant-for-fixtures.onmicrosoft.com'), {}),
    ]
    only = set(sys.argv[1:])
    CASES.mkdir(exist_ok=True)
    for op, case, cfg, params in plan:
        if only and f'{op}--{case}' not in only:
            continue
        tape.calls.clear()
        try:
            if op == 'health_check':
                ops.health_check(cfg)
            else:
                ops.supported_operations[op](cfg, params)
        except Exception as exc:  # the error text is the fixture for err- cases
            if not case.startswith('err-'):
                print('UNEXPECTED ERROR', op, case, type(exc).__name__, str(exc)[:200].replace(org, '<org>'))
        if not tape.calls:
            print('no pwsh call', op, case)
            continue
        call = tape.calls[-1]
        if case == 'ok-normal' and call['exit_code'] == 0 and (call['stdout'] or '').strip() == 'EXO_RESULT:[]':
            case = 'ok-empty'
        body_line = ('' if op == 'execute_powershell_command' else first_body_line(ops.BODY_HEALTH if op == 'health_check' else ops.OPS_BY_NAME[op].body))
        match_params = {k: v for k, v in call['params'].items() if k not in ('startDate', 'endDate')}
        fixture = {
            'operation': op, 'case': case, 'provenance': 'recorded', 'module': 'ExchangeOnlineManagement 3.11.1',
            'match': {'script_contains': body_line, 'params': match_params, 'command': call['command'],
                      'global': case.startswith('err-bad-')},
            'response': {'stdout': call['stdout'], 'stderr': call['stderr'], 'exit_code': call['exit_code']},
        }
        if call['exit_code'] == 0:  # keep only the result line; retry noise from the module is not part of the contract
            fixture['response']['stdout'] = ''.join(l + '\n' for l in (call['stdout'] or '').splitlines() if l.startswith('EXO_RESULT:'))
        text = san.text(json.dumps(fixture, indent=2, sort_keys=True))
        assert_clean(text, forbidden)
        # pwsh wraps long error lines and colours them, which can split a value (an app id in a URL) across lines
        # and escape codes. The check above cannot see that, so look again at the flattened output.
        resp = json.loads(text)['response']
        flat = re.sub(r'\s+', '', re.sub(r'\x1b\[[0-9;]*m', '', resp['stdout'] + resp['stderr'])).lower()
        if any(v.lower().replace(' ', '') in flat for v in forbidden if len(v) >= 6):
            raise SystemExit('a recording-environment value survived in %s %s: not written' % (op, case))
        (CASES / f'{op}--{case}.json').write_text(text + '\n')
        print('recorded', op, case, 'exit', call['exit_code'], 'stdout bytes', len(call['stdout'] or ''))


if __name__ == '__main__':
    main()
