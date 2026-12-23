#!/usr/bin/env python3
"""Generate the aws-iam mockpack pack (derived stubs) from botocore's IAM service model.

For every connector operation the connector's operations.py exercises, render the AWS
query-protocol response XML exactly as the service model describes it (element names,
list wrappers, timestamps, blobs), fill it with obviously-fake identity data, validate
it with botocore's own QueryParser, and write WireMock stubs carrying the
metadata.mockpack block soarshelf's grader reads.

The whole pack is derived (provenance: "derived" on every stub) - nothing was
recorded live. Run it again whenever an operation is added to info.json or a
stub needs to change, then diff the output against the committed pack:

    cd <connector-package-dir>/tests/mockpack
    python3 generate.py            # package dir defaults to ../../..
    python3 generate.py <other-package-dir>

Needs botocore (the connector runtime already pulls it in via boto3).
"""
import base64
import json
import sys
from pathlib import Path

from botocore.loaders import Loader
from botocore.model import ServiceModel
from botocore.parsers import QueryParser, JSONParser

MODEL = Loader().load_service_model('iam', 'service-2')
SHAPES = MODEL['shapes']
# The connector's get_events operation reads AWS CloudTrail LookupEvents; merge the
# CloudTrail service model in so the same renderer/parser proves those stubs too.
CT_MODEL = Loader().load_service_model('cloudtrail', 'service-2')
for _n, _s in CT_MODEL['shapes'].items():
    SHAPES.setdefault(_n, _s)
MODEL['operations']['LookupEvents'] = CT_MODEL['operations']['LookupEvents']
SERVICE = ServiceModel(MODEL)
XMLNS = SERVICE.metadata['xmlNamespace']
CT_XMLNS = CT_MODEL.get('metadata', {}).get('xmlNamespace', XMLNS)
CT_OPS = {'LookupEvents'}
ACCOUNT = '123456789012'          # the AWS docs example account
DENY_ALL = 'arn:aws:iam::aws:policy/AWSDenyAll'
VIEW_ONLY = 'arn:aws:iam::aws:policy/ViewOnlyAccess'

CRED_REPORT_CSV = (
    'user,arn,create_date,password_enabled,password_last_used,mfa_active,'
    'access_key_1_active,access_key_1_last_used_date\n'
    'alice,arn:aws:iam::123456789012:user/alice,2026-01-15T10:00:00+00:00,true,'
    '2026-12-20T08:11:00+00:00,true,true,2026-12-21T17:02:00+00:00\n'
    'bob,arn:aws:iam::123456789012:user/bob,2026-03-02T14:45:00+00:00,false,'
    'N/A,false,true,2026-11-30T09:54:00+00:00\n'
)

# leaf values by member name (defaults at any depth); overrides in the step table win
VALUES = {
    'UserName': 'alice', 'RoleName': 'ec2-instance-role', 'GroupName': 'soc-analysts',
    'UserId': 'AIDAEXAMPLE1234ABCD', 'RoleId': 'AROAEXAMPLE1234ABCD',
    'GroupId': 'AGPAEXAMPLE1234ABCD', 'Path': '/',
    'Arn': 'arn:aws:iam::%s:user/alice' % ACCOUNT,
    'CreateDate': '2026-01-15T10:00:00Z', 'PasswordLastUsed': '2026-12-20T08:11:00Z',
    'AccessKeyId': 'MOCKACCESSKEYID0001',
    'SecretAccessKey': 'MOCKMOCKMOCKMOCKMOCKMOCKMOCKMOCKMOCKMOCK',
    'Status': 'Active', 'SerialNumber': 'arn:aws:iam::%s:mfa/alice' % ACCOUNT,
    'EnableDate': '2026-02-01T00:00:00Z',
    'PolicyName': 'ViewOnlyAccess', 'PolicyArn': VIEW_ONLY, 'PolicyId': 'ANPAEXAMPLE1234ABCD',
    'InstanceProfileName': 'ec2-instance-profile',
    'CertificateId': 'ASCAEXAMPLE1234ABCDEFGHJKLM',
    'SSHPublicKeyId': 'APKAEXAMPLE1234ABCDEFGHJK',
    'ServiceSpecificCredentialId': 'ACSAEXAMPLE1234ABCDEFGH',
    'ServiceUserName': 'alice-at-123456789012',
    'State': 'COMPLETE', 'Description': 'Mocked IAM entity for the aws-iam connector pack',
    'GeneratedTime': '2026-12-21T18:00:00Z',
    'LastUsedDate': '2026-12-21T17:02:00Z', 'ServiceName': 'ec2', 'Region': 'us-east-1',
    'AssumeRolePolicyDocument': '{"Version":"2012-10-17","Statement":[]}',
    'PermissionsBoundaryArn': VIEW_ONLY, 'PermissionsBoundaryType': 'policy',
    'EntityId': 'AIDAEXAMPLE1234ABCD', 'Type': 'AWS',
    'Key': 'team', 'Value': 'soc',
    'RequestId': '00000000-0000-5000-8000-000000000000',
    # CloudTrail LookupEvents (get_events; JSON protocol, EventTime as epoch seconds)
    'EventId': '6f6d5e4c-3b2a-5f10-9a8b-1c2d3e4f5a6b',
    'EventSource': 'iam.amazonaws.com', 'EventTimeEpoch': 1769132520.0,
    'CloudTrailEvent': '{"eventVersion":"1.08","eventSource":"iam.amazonaws.com",'
                       '"eventName":"CreateAccessKey","awsRegion":"us-east-1",'
                       '"sourceIPAddress":"203.0.113.10","eventID":"6f6d5e4c-3b2a-5f10-9a8b-1c2d3e4f5a6b"}',
}


def ct_events_body():
    """The LookupEvents JSON response (json protocol): one management event."""
    return {'Events': [{
        'EventId': VALUES['EventId'], 'EventName': 'CreateAccessKey',
        'ReadOnly': 'false', 'AccessKeyId': VALUES['AccessKeyId'],
        'EventTime': VALUES['EventTimeEpoch'], 'EventSource': VALUES['EventSource'],
        'Username': 'alice',
        'Resources': [{'ResourceType': 'AWS::IAM::User', 'ResourceName': 'alice'}],
        'CloudTrailEvent': VALUES['CloudTrailEvent'],
    }]}


def ct_validate(body, status):
    """Validate a CloudTrail JSON body with botocore's own JSON parser."""
    p = JSONParser()
    return p.parse({'body': json.dumps(body).encode(), 'status_code': status,
                    'headers': {}, 'context': {}},
                   SERVICE.operation_model('LookupEvents').output_shape)


def esc(text):
    return str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def leaf(member_name, shape_name, override):
    if member_name == 'Content' and override is None:
        return base64.b64encode(CRED_REPORT_CSV.encode()).decode()
    v = override if override is not None else VALUES.get(member_name)
    if v is None:
        shape = SHAPES.get(shape_name, {})
        t = shape.get('type')
        if t == 'boolean':
            return 'false'
        if t in ('long', 'integer'):
            return '1'
        if t == 'timestamp':
            return '2026-06-01T09:30:00Z'
        v = 'example-' + member_name.lower()
    return esc(v)


def render_shape(shape_name, overrides=None):
    """Render a structure shape to XML. `overrides` is a dict keyed by member name
    for THIS structure; a member's value is a scalar replacement, or a nested dict
    for structures / {'entry': {...}} for lists."""
    shape = SHAPES[shape_name]
    assert shape['type'] == 'structure', shape_name
    parts = []
    for name, ref in shape.get('members', {}).items():
        if name == 'Marker':
            continue  # single page: IsTruncated=false
        ov = (overrides or {}).get(name)
        mshape = ref['shape']
        elem = ref.get('locationName', name)
        parts.append(render_member(mshape, elem, ov))
    return ''.join(parts)


def render_member(shape_name, elem, ov):
    shape = SHAPES[shape_name]
    if shape['type'] == 'list':
        inner = render_member(shape['member']['shape'], shape['member'].get('locationName', 'member'),
                              (ov or {}).get('entry'))
        entries = inner  # one entry
        if shape.get('flattened'):
            return '<%s>%s</%s>' % (elem, entries, elem)
        return '<%s>%s</%s>' % (elem, entries, elem)
    if shape['type'] == 'structure':
        return '<%s>%s</%s>' % (elem, render_shape(shape_name, ov), elem)
    return '<%s>%s</%s>' % (elem, leaf(elem, shape_name, ov), elem)


def response_xml(action, overrides=None):
    op = MODEL['operations'][action]
    out = op.get('output', {}).get('shape')
    body = ''
    if out:
        # query protocol: the Response shape's members are the result members,
        # wrapped in an <ActionResult> element (the model carries resultWrapper dynamically)
        body = '<%sResult>%s</%sResult>' % (action, render_shape(out, overrides), action)
    meta = '<ResponseMetadata><RequestId>%s</RequestId></ResponseMetadata>' % VALUES['RequestId']
    ns = CT_XMLNS if action in CT_OPS else XMLNS
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<%sResponse xmlns="%s">%s%s</%sResponse>'
            % (action, ns, body, meta, action)).encode()


def error_xml(code, message, status):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<ErrorResponse xmlns="%s"><Error><Type>Sender</Type><Code>%s</Code>'
            '<Message>%s</Message></Error><RequestId>%s</RequestId></ErrorResponse>'
            % (XMLNS, code, esc(message), VALUES['RequestId'])).encode()


def validate(action, xml, status=200):
    """Parse with botocore's own query-protocol parser; fail loudly on a wrong shape."""
    p = QueryParser()
    shape = SERVICE.operation_model(action).output_shape if status < 400 else None
    parsed = p.parse({'body': xml, 'status_code': status, 'headers': {}, 'context': {}}, shape)
    if status >= 400:
        assert parsed.get('Error', {}).get('Code'), parsed
    return parsed


USER = {'UserName': 'alice'}
ROLE = {'RoleName': 'ec2-instance-role'}
GROUP = {'GroupName': 'soc-analysts'}
KEY = {'AccessKeyId': 'MOCKACCESSKEYID0001'}
ROLE_ARN = 'arn:aws:iam::%s:role/ec2-instance-role' % ACCOUNT
GROUP_ARN = 'arn:aws:iam::%s:group/soc-analysts' % ACCOUNT

STEPS = {
    # connector op -> case -> [(aws_action, request_params, xml_overrides) | (aws_action, params, code, message)]
    'list_users': {
        'ok-normal': [('ListUsers', {}, {})],
        'ok-with-missing': [('GetUser', {'UserName': 'alice'}, {}),
                            ('GetUser', {'UserName': 'ghost'}, 'NoSuchEntity', 'The user with name ghost cannot be found.')],
        'err-accessdenied': [('ListUsers', {}, 'AccessDenied', 'User arn:aws:iam::123456789012:user/mock is not authorized to perform: iam:ListUsers')],
    },
    'get_user': {
        'ok-normal': [
            ('GetUser', USER, {}), ('GetLoginProfile', USER, {}), ('ListAccessKeys', USER, {}),
            ('ListMFADevices', USER, {}), ('ListAttachedUserPolicies', USER, {}),
            ('ListUserPolicies', USER, {}), ('ListGroupsForUser', USER, {}),
        ],
        'err-noentity': [('GetUser', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'delete_user': {
        'ok-normal': [('DeleteUser', USER, {})],
        'ok-force': [
            ('DeleteLoginProfile', USER, {}), ('ListAccessKeys', USER, {}),
            ('DeleteAccessKey', dict(USER, **KEY), {}), ('ListSigningCertificates', USER, {}),
            ('DeleteSigningCertificate', {'UserName': 'alice', 'CertificateId': VALUES['CertificateId']}, {}),
            ('ListMFADevices', USER, {}), ('DeactivateMFADevice', {'UserName': 'alice', 'SerialNumber': VALUES['SerialNumber']}, {}),
            ('ListSSHPublicKeys', USER, {}), ('DeleteSSHPublicKey', {'UserName': 'alice', 'SSHPublicKeyId': VALUES['SSHPublicKeyId']}, {}),
            ('ListServiceSpecificCredentials', USER, {}),
            ('DeleteServiceSpecificCredential', {'UserName': 'alice', 'ServiceSpecificCredentialId': VALUES['ServiceSpecificCredentialId']}, {}),
            ('ListUserPolicies', USER, {}), ('DeleteUserPolicy', {'UserName': 'alice', 'PolicyName': VALUES['PolicyName']}, {}),
            ('ListAttachedUserPolicies', USER, {}), ('DetachUserPolicy', {'UserName': 'alice', 'PolicyArn': VIEW_ONLY}, {}),
            ('ListGroupsForUser', USER, {}), ('RemoveUserFromGroup', {'UserName': 'alice', 'GroupName': 'soc-analysts'}, {}),
            ('DeleteUser', USER, {}),
        ],
        'err-noentity': [('DeleteUser', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'disable_console_login': {
        'ok-normal': [('DeleteLoginProfile', USER, {})],
        'ok-already-disabled': [('DeleteLoginProfile', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
        'err-accessdenied': [('DeleteLoginProfile', USER, 'AccessDenied', 'Not authorized to perform: iam:DeleteLoginProfile')],
    },
    'enable_console_login': {
        'ok-normal': [('GetLoginProfile', USER, 'NoSuchEntity', 'The user with name alice cannot be found.'),
                      ('CreateLoginProfile', USER, {})],
        'err-accessdenied': [('GetLoginProfile', USER, 'AccessDenied', 'Not authorized to perform: iam:GetLoginProfile')],
    },
    'list_access_keys': {
        'ok-normal': [('ListAccessKeys', USER, {}), ('GetAccessKeyLastUsed', KEY, {})],
        'err-noentity': [('ListAccessKeys', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'inactive_access_key': {
        'ok-normal': [('UpdateAccessKey', dict(USER, **KEY, Status='Inactive'), {})],
        'err-noentity': [('UpdateAccessKey', dict(USER, **KEY, Status='Inactive'), 'NoSuchEntity',
                          'The Access Key with id MOCKACCESSKEYID0001 cannot be found.')],
    },
    'activate_access_key': {
        'ok-normal': [('UpdateAccessKey', dict(USER, **KEY, Status='Active'), {})],
        'err-noentity': [('UpdateAccessKey', dict(USER, **KEY, Status='Active'), 'NoSuchEntity',
                          'The Access Key with id MOCKACCESSKEYID0001 cannot be found.')],
    },
    'delete_access_key': {
        'ok-normal': [('DeleteAccessKey', dict(USER, **KEY), {})],
        'err-noentity': [('DeleteAccessKey', dict(USER, **KEY), 'NoSuchEntity',
                          'The Access Key with id MOCKACCESSKEYID0001 cannot be found.')],
    },
    'create_access_key': {
        'ok-normal': [('CreateAccessKey', USER, {})],
        'err-accessdenied': [('CreateAccessKey', USER, 'AccessDenied', 'Not authorized to perform: iam:CreateAccessKey')],
    },
    'list_mfa_devices': {
        'ok-normal': [('ListMFADevices', USER, {})],
        'err-noentity': [('ListMFADevices', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'deactivate_mfa_device': {
        'ok-normal': [('DeactivateMFADevice', {'UserName': 'alice', 'SerialNumber': VALUES['SerialNumber']}, {})],
        'err-noentity': [('DeactivateMFADevice', {'UserName': 'alice', 'SerialNumber': VALUES['SerialNumber']},
                          'NoSuchEntity', 'The MFA device with serial %s cannot be found.' % VALUES['SerialNumber'])],
    },
    'list_roles': {
        'ok-normal': [('ListRoles', {}, {'Roles': {'entry': {'RoleName': 'ec2-instance-role', 'Arn': ROLE_ARN}}})],
        'err-accessdenied': [('ListRoles', {}, 'AccessDenied', 'Not authorized to perform: iam:ListRoles')],
    },
    'get_role': {
        'ok-normal': [('GetRole', ROLE, {'Role': {'RoleName': 'ec2-instance-role', 'Arn': ROLE_ARN}}),
                      ('ListAttachedRolePolicies', ROLE, {}), ('ListRolePolicies', ROLE, {}),
                      ('ListInstanceProfilesForRole', ROLE, {})],
        'err-noentity': [('GetRole', ROLE, 'NoSuchEntity', 'The role with name ec2-instance-role cannot be found.')],
    },
    'delete_role': {
        'ok-normal': [('DeleteRole', ROLE, {})],
        'err-noentity': [('DeleteRole', ROLE, 'NoSuchEntity', 'The role with name ec2-instance-role cannot be found.')],
    },
    'list_groups': {
        'ok-normal': [('ListGroups', {}, {'Groups': {'entry': {'GroupName': 'soc-analysts', 'Arn': GROUP_ARN}}})],
        'err-accessdenied': [('ListGroups', {}, 'AccessDenied', 'Not authorized to perform: iam:ListGroups')],
    },
    'get_group': {
        'ok-normal': [('GetGroup', GROUP, {'Group': {'GroupName': 'soc-analysts', 'Arn': GROUP_ARN}}),
                      ('ListAttachedGroupPolicies', GROUP, {}), ('ListGroupPolicies', GROUP, {})],
        'err-noentity': [('GetGroup', GROUP, 'NoSuchEntity', 'The group with name soc-analysts cannot be found.')],
    },
    'list_groups_for_user': {
        'ok-normal': [('ListGroupsForUser', USER, {'Groups': {'entry': {'GroupName': 'soc-analysts', 'Arn': GROUP_ARN}}})],
        'err-noentity': [('ListGroupsForUser', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'add_user_to_group': {
        'ok-normal': [('AddUserToGroup', {'UserName': 'alice', 'GroupName': 'soc-analysts'}, {})],
        'err-noentity': [('AddUserToGroup', {'UserName': 'alice', 'GroupName': 'soc-analysts'},
                          'NoSuchEntity', 'The group with name soc-analysts cannot be found.')],
    },
    'remove_user_from_group': {
        'ok-normal': [('RemoveUserFromGroup', {'UserName': 'alice', 'GroupName': 'soc-analysts'}, {})],
        'err-noentity': [('RemoveUserFromGroup', {'UserName': 'alice', 'GroupName': 'soc-analysts'},
                          'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'attach_policy': {
        'ok-normal': [('AttachUserPolicy', {'UserName': 'alice', 'PolicyArn': VIEW_ONLY}, {})],
        'err-noentity': [('AttachUserPolicy', {'UserName': 'alice', 'PolicyArn': VIEW_ONLY},
                          'NoSuchEntity', 'The user policy with arn %s cannot be found.' % VIEW_ONLY)],
    },
    'detach_policy': {
        'ok-normal': [('DetachUserPolicy', {'UserName': 'alice', 'PolicyArn': VIEW_ONLY}, {})],
        'err-noentity': [('DetachUserPolicy', {'UserName': 'alice', 'PolicyArn': VIEW_ONLY},
                          'NoSuchEntity', 'The user policy with arn %s cannot be found.' % VIEW_ONLY)],
    },
    'list_attached_policies': {
        'ok-normal': [('ListAttachedUserPolicies', USER, {}), ('ListUserPolicies', USER, {})],
        'err-noentity': [('ListAttachedUserPolicies', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'attach_deny_all_policy': {
        'ok-normal': [('AttachUserPolicy', {'UserName': 'alice', 'PolicyArn': DENY_ALL}, {})],
        'err-noentity': [('AttachUserPolicy', {'UserName': 'alice', 'PolicyArn': DENY_ALL},
                          'NoSuchEntity', 'The user policy with arn %s cannot be found.' % DENY_ALL)],
    },
    'set_permissions_boundary': {
        'ok-normal': [('PutUserPermissionsBoundary', {'UserName': 'alice', 'PermissionsBoundary': VIEW_ONLY}, {})],
        'err-noentity': [('PutUserPermissionsBoundary', {'UserName': 'alice', 'PermissionsBoundary': VIEW_ONLY},
                          'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'remove_permissions_boundary': {
        'ok-normal': [('DeleteUserPermissionsBoundary', USER, {})],
        'err-noentity': [('DeleteUserPermissionsBoundary', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
    'get_credential_report': {
        'ok-normal': [('GenerateCredentialReport', {}, {}), ('GetCredentialReport', {}, {})],
        'err-accessdenied': [('GenerateCredentialReport', {}, 'AccessDenied', 'Not authorized to perform: iam:GenerateCredentialReport')],
    },
    'get_events': {
        'ok-normal': [('LookupEvents', {}, {'Events': {'entry': {
            'EventName': 'CreateAccessKey', 'EventSource': 'iam.amazonaws.com',
            'Username': 'alice', 'Resources': {'entry': {'ResourceType': 'AWS::IAM::User', 'ResourceName': 'alice'}},
        }}})],
        'err-accessdenied': [('LookupEvents', {}, 'AccessDenied',
                              'User arn:aws:iam::123456789012:user/mock is not authorized to perform: cloudtrail:LookupEvents')],
    },
    'isolate_user': {
        'ok-normal': [('GetUser', USER, {}), ('AttachUserPolicy', {'UserName': 'alice', 'PolicyArn': DENY_ALL}, {}),
                      ('DeleteLoginProfile', USER, {}), ('ListAccessKeys', USER, {}),
                      ('UpdateAccessKey', dict(USER, **KEY, Status='Inactive'), {})],
        'err-noentity': [('GetUser', USER, 'NoSuchEntity', 'The user with name alice cannot be found.')],
    },
}

# operations.py reads these keys from the parsed response; assert they survive parsing
MUST_PARSE = {
    'ListUsers': ['Users'], 'GetUser': ['User'], 'GetLoginProfile': ['LoginProfile'],
    'ListAccessKeys': ['AccessKeyMetadata'], 'GetAccessKeyLastUsed': ['AccessKeyLastUsed'],
    'ListMFADevices': ['MFADevices'], 'ListAttachedUserPolicies': ['AttachedPolicies'],
    'ListUserPolicies': ['PolicyNames'], 'ListGroupsForUser': ['Groups'],
    'CreateAccessKey': ['AccessKey'], 'ListRoles': ['Roles'], 'GetRole': ['Role'],
    'ListAttachedRolePolicies': ['AttachedPolicies'], 'ListRolePolicies': ['PolicyNames'],
    'ListInstanceProfilesForRole': ['InstanceProfiles'], 'ListGroups': ['Groups'],
    'GetGroup': ['Group'], 'ListAttachedGroupPolicies': ['AttachedPolicies'],
    'ListGroupPolicies': ['PolicyNames'], 'GenerateCredentialReport': ['State'],
    'GetCredentialReport': ['Content'],
    'LookupEvents': ['Events'],
}


def main(pkgdir):
    packdir = Path(pkgdir) / 'tests' / 'mockpack'
    (packdir / 'mappings').mkdir(parents=True, exist_ok=True)
    for f in (packdir / 'mappings').glob('*.json'):
        f.unlink()
    written = 0
    for cop, cases in STEPS.items():
        for case, steps in cases.items():
            kind = 'success' if case.startswith('ok-') else 'error'
            multi = len(steps) > 1
            for i, step in enumerate(steps):
                if step[0] in CT_OPS:
                    # CloudTrail LookupEvents: json protocol (X-Amz-Target header, JSON body)
                    action = step[0]
                    if len(step) == 4:
                        code, message = step[2], step[3]
                        body, status = {'__type': code + 'Exception', 'Message': message}, 403
                    else:
                        body, status = ct_events_body(), 200
                    parsed = ct_validate(body, status)
                    if status == 200:
                        assert 'Events' in parsed, (action, parsed)
                    stub = {
                        'name': '%s %s step %d' % (cop, case, i),
                        'request': {'method': 'POST', 'urlPath': '/',
                                    'headers': {'X-Amz-Target': {'contains': action}}},
                        'response': {'status': status,
                                     'headers': {'Content-Type': 'application/x-amz-json-1.1'},
                                     'jsonBody': body},
                        'metadata': {'mockpack': {
                            'operation': cop,
                            'case': case,
                            'step': i,
                            'kind': kind,
                            'provenance': 'derived',
                            'auth': True,
                            'note': 'Hand-derived from the botocore CloudTrail service model (2016-04-06, '
                                    'json protocol); no AWS credentials exist in this lab, so nothing was '
                                    'recorded live.',
                            'case_meta': {
                                'params': {k: ('REDACTED' if k == 'password' else v) for k, v in (step[1] or {}).items()},
                                'data_class': 'synthetic',
                            },
                        }},
                    }
                    f = packdir / 'mappings' / ('%s--%s--%02d.json' % (cop, case, i))
                    f.write_text(json.dumps(stub, indent=2) + '\n', encoding='utf-8')
                    written += 1
                    continue
                if len(step) == 4:
                    action, params, code, message = step
                    status = 404 if code == 'NoSuchEntity' else 403
                    xml = error_xml(code, message, status)
                    parsed = validate(action, xml, status)
                else:
                    action, params, overrides = step
                    xml = response_xml(action, overrides)
                    status = 200
                    parsed = validate(action, xml)
                    for key in MUST_PARSE.get(action, []):
                        assert key in parsed, (action, key, parsed)
                svc = ('CloudTrail', '2016-04-06') if action in CT_OPS else ('IAM', '2010-05-08')
                stub = {
                    'name': '%s %s step %d' % (cop, case, i),
                    'request': {
                        'method': 'POST',
                        'urlPath': '/',
                        'bodyPatterns': [{'contains': 'Action=%s' % action}]
                            + ([{'contains': 'Status=%s' % params['Status']}] if 'Status' in params else []),
                    },
                    'response': {'status': status, 'headers': {'Content-Type': 'text/xml'},
                                 'body': xml.decode()},
                    'metadata': {'mockpack': {
                        'operation': cop,
                        'case': case,
                        'step': i,
                        'kind': kind,
                        'provenance': 'derived',
                        'auth': True,
                        'note': 'Hand-derived from the botocore %s service model (%s); '
                                'no AWS credentials exist in this lab, so nothing was recorded live.' % svc,
                        'case_meta': {
                            'params': {k: ('REDACTED' if k == 'password' else v) for k, v in params.items()},
                            'data_class': 'synthetic',
                        },
                    }},
                }
                if multi:
                    stub['scenarioName'] = '%s--%s' % (cop, case)
                    stub['requiredScenarioState'] = 'Started' if i == 0 else 'step-%d' % i
                    if i < len(steps) - 1:
                        stub['newScenarioState'] = 'step-%d' % (i + 1)
                f = packdir / 'mappings' / ('%s--%s--%02d.json' % (cop, case, i))
                f.write_text(json.dumps(stub, indent=2) + '\n', encoding='utf-8')
                written += 1

    # STS GetCallerIdentity for check_health (operation _common: not one of the 29 ops)
    sts_xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<GetCallerIdentityResponse xmlns="https://sts.amazonaws.com/doc/2011-06-15/">'
               '<GetCallerIdentityResult><UserId>AIDAEXAMPLE1234ABCD</UserId>'
               '<Account>%s</Account><Arn>arn:aws:iam::%s:user/mock-healthcheck</Arn></GetCallerIdentityResult>'
               '<ResponseMetadata><RequestId>%s</RequestId></ResponseMetadata></GetCallerIdentityResponse>'
               % (ACCOUNT, ACCOUNT, VALUES['RequestId'])).encode()
    stub = {
        'name': 'check_health sts get_caller_identity',
        'request': {'method': 'POST', 'urlPath': '/', 'bodyPatterns': [{'contains': 'Action=GetCallerIdentity'}]},
        'response': {'status': 200, 'headers': {'Content-Type': 'text/xml'}, 'body': sts_xml.decode()},
        'metadata': {'mockpack': {
            'operation': '_common', 'case': 'ok-normal', 'kind': 'success', 'provenance': 'derived', 'auth': True,
            'note': 'STS GetCallerIdentity for the health check; the connector points STS at the same override URL.',
        }},
    }
    (packdir / 'mappings' / '_common--ok-normal--00.json').write_text(
        json.dumps(stub, indent=2) + '\n', encoding='utf-8')
    written += 1

    ops = json.loads((Path(pkgdir) / 'info.json').read_text())['operations']
    pack = {
        'schema_version': '1',
        'name': 'aws-iam',
        'version': '0.1.0',
        'vendor': 'Amazon Web Services',
        'product': 'AWS Identity and Access Management (IAM)',
        'connector': 'aws-iam',
        'operations': [o['operation'] for o in ops],
        'data_class': 'synthetic',
        'recorded_at': None,
        'api_version': '2010-05-08',
        'description': 'Hand-derived AWS query-protocol responses (rendered from the botocore IAM and '
                       'CloudTrail service models); no AWS credentials exist in this lab, so nothing here '
                       'was recorded live.',
        'sources': [{'vendor': 'Amazon Web Services', 'api_version': '2010-05-08',
                     'docs': 'https://docs.aws.amazon.com/IAM/latest/APIReference/'},
                    {'vendor': 'Amazon Web Services', 'api_version': '2016-04-06',
                     'docs': 'https://docs.aws.amazon.com/cloudtrail/latest/APIReference/'}],
    }
    (packdir / 'pack.json').write_text(json.dumps(pack, indent=2) + '\n', encoding='utf-8')
    print('wrote %d mapping files + pack.json into %s' % (written, packdir))


if __name__ == '__main__':
    # no argument: the package this pack belongs to (generate.py sits in its tests/mockpack)
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2]))
