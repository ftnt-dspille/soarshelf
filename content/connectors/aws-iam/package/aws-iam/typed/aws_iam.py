"""Typed outputs for the ``aws-iam`` connector.

Source: the connector's own ``operations.py`` (submission 1.0.0) and the AWS IAM
query-protocol service model botocore ships (iam 2010-05-08). The models describe what
each operation RETURNS - the connector's own envelope around the AWS responses
(``_jsonable`` strips ``ResponseMetadata`` and renders datetimes as ISO 8601 strings) -
so playbook tooling (compiler, linter, agent) knows what ``vars.steps.<step>.<field>``
can hold after a step runs.

Wire quirks the models normalize:

- Actions answer the connector's own ``{status: Success, message: ...}`` envelope plus
  the op-specific fields; ``status`` is ``Success`` or the step raised.
- Lookups with a name list (``list_users``/``list_roles``) never raise on an unknown
  name: the name lands in ``NotFound`` instead.
- ``NoSuchEntity`` on a disabled/deactivated entity is a SUCCESS for
  ``disable_console_login`` (``Changed: false``) - the connector treats "already gone"
  as the goal reached.
- ``get_credential_report`` polls ``GenerateCredentialReport`` until ``COMPLETE``; its
  ``Users`` are the report's CSV rows (string-valued columns, one dict per row).
- ``isolate_user`` records each containment step it took in ``Steps``.

Provenance for every model here, until live captures land:
``Provenance: source-derived (operations.py 1.0.0, botocore iam service model
2010-05-08, tests/mockpack), live-capture pending.``
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

#: Exact provenance string for this connector's models.
PROVENANCE = ("Provenance: source-derived (operations.py 1.0.0, botocore iam service "
              "model 2010-05-08, tests/mockpack), live-capture pending.")


class _WireModel(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)


# ---------------------------------------------------------------------------
# Shared AWS shapes (ISO 8601 strings: _jsonable renders boto3 datetimes)
# ---------------------------------------------------------------------------

class Tag(_WireModel):
    Key: str | None = None
    Value: str | None = None


class AttachedPermissionsBoundary(_WireModel):
    PermissionsBoundaryType: Literal["permissionsBoundaryPolicy"] | str | None = None
    PermissionsBoundaryArn: str | None = None


class User(_WireModel):
    Path: str | None = None
    UserName: str
    UserId: str | None = None
    Arn: str | None = None
    CreateDate: str | None = None
    PasswordLastUsed: str | None = None
    PermissionsBoundary: AttachedPermissionsBoundary | None = None
    Tags: list[Tag] | None = None


class Role(_WireModel):
    Path: str | None = None
    RoleName: str
    RoleId: str | None = None
    Arn: str | None = None
    CreateDate: str | None = None
    AssumeRolePolicyDocument: dict[str, Any] | None = None  # botocore parses the JSON document
    Description: str | None = None
    MaxSessionDuration: int | None = None
    PermissionsBoundary: AttachedPermissionsBoundary | None = None
    Tags: list[Tag] | None = None
    RoleLastUsed: dict[str, Any] | None = None


class Group(_WireModel):
    Path: str | None = None
    GroupName: str
    GroupId: str | None = None
    Arn: str | None = None
    CreateDate: str | None = None


class AccessKeyMetadata(_WireModel):
    UserName: str | None = None
    AccessKeyId: str | None = None
    Status: Literal["Active", "Inactive"] | str | None = None
    CreateDate: str | None = None


class AccessKeyLastUsed(_WireModel):
    LastUsedDate: str | None = None
    ServiceName: str | None = None
    Region: str | None = None


class AccessKeyWithLastUsed(AccessKeyMetadata):
    """``list_access_keys`` enriches every key with its last-used record."""
    LastUsed: AccessKeyLastUsed | None = None


class AccessKey(_WireModel):
    """The full create_access_key pair - the secret appears only this once."""
    UserName: str | None = None
    AccessKeyId: str | None = None
    Status: Literal["Active", "Inactive"] | str | None = None
    SecretAccessKey: str | None = None
    CreateDate: str | None = None


class MFADevice(_WireModel):
    UserName: str | None = None
    SerialNumber: str | None = None
    EnableDate: str | None = None


class AttachedPolicy(_WireModel):
    PolicyName: str | None = None
    PolicyArn: str | None = None


class ConsoleLoginProfile(_WireModel):
    UserName: str | None = None
    CreateDate: str | None = None
    PasswordResetRequired: bool | None = None


class InstanceProfile(_WireModel):
    Path: str | None = None
    InstanceProfileName: str | None = None
    InstanceProfileId: str | None = None
    Arn: str | None = None
    CreateDate: str | None = None
    Roles: list[Role] | None = None


class Action(_WireModel):
    """The connector's own envelope for containment and CRUD actions."""
    status: Literal["Success"] | str
    message: str


# ---------------------------------------------------------------------------
# Per-operation outputs
# ---------------------------------------------------------------------------

class ListUsersResult(_WireModel):
    Users: list[User]
    NotFound: list[str]


class GetUserResult(_WireModel):
    User: User
    ConsoleLoginEnabled: bool
    LoginProfile: ConsoleLoginProfile | None = None
    AccessKeys: list[AccessKeyMetadata]
    MFADevices: list[MFADevice]
    AttachedPolicies: list[AttachedPolicy]
    InlinePolicyNames: list[str]
    Groups: list[Group]


class DeleteUserResult(Action):
    UserName: str
    CleanupSteps: list[str]


class DisableConsoleLoginResult(Action):
    UserName: str
    Changed: bool


class EnableConsoleLoginResult(Action):
    UserName: str
    PasswordResetRequired: bool


class ListAccessKeysResult(_WireModel):
    UserName: str
    AccessKeys: list[AccessKeyWithLastUsed]


class SetKeyStatusResult(Action):
    UserName: str
    AccessKeyId: str
    Status: Literal["Active", "Inactive"] | str


class DeleteAccessKeyResult(Action):
    UserName: str
    AccessKeyId: str


class CreateAccessKeyResult(_WireModel):
    AccessKey: AccessKey


class ListMFADevicesResult(_WireModel):
    UserName: str
    MFAEnabled: bool
    MFADevices: list[MFADevice]


class DeactivateMFADeviceResult(Action):
    UserName: str
    DeactivatedDevices: list[str]


class ListRolesResult(_WireModel):
    Roles: list[Role]
    NotFound: list[str]


class GetRoleResult(_WireModel):
    Role: Role
    AttachedPolicies: list[AttachedPolicy]
    InlinePolicyNames: list[str]
    InstanceProfiles: list[InstanceProfile]


class DeleteRoleResult(Action):
    RoleName: str
    CleanupSteps: list[str]


class ListGroupsResult(_WireModel):
    Groups: list[Group]


class GetGroupResult(_WireModel):
    Group: Group
    Users: list[User]
    AttachedPolicies: list[AttachedPolicy]
    InlinePolicyNames: list[str]


class ListGroupsForUserResult(_WireModel):
    UserName: str
    Groups: list[Group]


class AddUserToGroupResult(Action):
    UserName: str
    GroupName: str


class RemoveUserFromGroupResult(Action):
    UserName: str
    GroupName: str


class AttachPolicyResult(Action):
    EntityType: Literal["User", "Role", "Group"] | str
    EntityName: str
    PolicyArns: list[str]


class DetachPolicyResult(Action):
    EntityType: Literal["User", "Role", "Group"] | str
    EntityName: str
    PolicyArns: list[str]


class ListAttachedPoliciesResult(_WireModel):
    EntityType: Literal["User", "Role", "Group"] | str
    EntityName: str
    AttachedPolicies: list[AttachedPolicy]
    InlinePolicyNames: list[str]


class AttachDenyAllPolicyResult(Action):
    EntityType: Literal["User", "Role", "Group"] | str
    EntityName: str
    PolicyArn: str


class SetPermissionsBoundaryResult(Action):
    EntityType: Literal["User", "Role"] | str
    EntityName: str
    PolicyArn: str


class RemovePermissionsBoundaryResult(Action):
    EntityType: Literal["User", "Role"] | str
    EntityName: str


class CredentialReportRow(_WireModel):
    """One CSV row of the IAM credential report: every column is a string
    (``true``/``false``/``N/A``/``not_supported`` included)."""
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    user: str | None = None
    arn: str | None = None
    create_date: str | None = None


class GetCredentialReportResult(_WireModel):
    GeneratedTime: str | None = None
    Count: int
    Users: list[CredentialReportRow]


class CloudTrailResource(_WireModel):
    ResourceType: str | None = None
    ResourceName: str | None = None


class CloudTrailEvent(_WireModel):
    """One CloudTrail management event (LookupEvents). ``CloudTrailEvent`` is the
    connector-parsed full event record."""
    EventId: str | None = None
    EventName: str
    ReadOnly: str | None = None
    AccessKeyId: str | None = None
    EventTime: str | None = None
    EventSource: str | None = None
    Username: str | None = None
    Resources: list[CloudTrailResource] | None = None
    CloudTrailEvent: dict[str, Any] | None = None


class GetEventsResult(_WireModel):
    Events: list[CloudTrailEvent]
    Count: int


class IsolateUserStep(_WireModel):
    step: str
    status: str
    policy_arn: str | None = None
    access_key_id: str | None = None
    changed: bool | None = None


class IsolateUserResult(_WireModel):
    UserName: str
    Steps: list[IsolateUserStep]
    status: Literal["Success"] | str
    message: str


# ---------------------------------------------------------------------------
# Op -> model registry (consumed by tests and the mock loader)
# ---------------------------------------------------------------------------

OPERATION_MODELS: dict[str, Any] = {
    "list_users": ListUsersResult,
    "get_user": GetUserResult,
    "delete_user": DeleteUserResult,
    "disable_console_login": DisableConsoleLoginResult,
    "enable_console_login": EnableConsoleLoginResult,
    "list_access_keys": ListAccessKeysResult,
    "inactive_access_key": SetKeyStatusResult,
    "activate_access_key": SetKeyStatusResult,
    "delete_access_key": DeleteAccessKeyResult,
    "create_access_key": CreateAccessKeyResult,
    "list_mfa_devices": ListMFADevicesResult,
    "deactivate_mfa_device": DeactivateMFADeviceResult,
    "list_roles": ListRolesResult,
    "get_role": GetRoleResult,
    "delete_role": DeleteRoleResult,
    "list_groups": ListGroupsResult,
    "get_group": GetGroupResult,
    "list_groups_for_user": ListGroupsForUserResult,
    "add_user_to_group": AddUserToGroupResult,
    "remove_user_from_group": RemoveUserFromGroupResult,
    "attach_policy": AttachPolicyResult,
    "detach_policy": DetachPolicyResult,
    "list_attached_policies": ListAttachedPoliciesResult,
    "attach_deny_all_policy": AttachDenyAllPolicyResult,
    "set_permissions_boundary": SetPermissionsBoundaryResult,
    "remove_permissions_boundary": RemovePermissionsBoundaryResult,
    "get_credential_report": GetCredentialReportResult,
    "isolate_user": IsolateUserResult,
    "get_events": GetEventsResult,
}

__all__ = [
    "PROVENANCE",
    "Tag", "AttachedPermissionsBoundary", "User", "Role", "Group",
    "AccessKeyMetadata", "AccessKeyLastUsed", "AccessKeyWithLastUsed", "AccessKey",
    "MFADevice", "AttachedPolicy", "ConsoleLoginProfile", "InstanceProfile", "Action",
    "ListUsersResult", "GetUserResult", "DeleteUserResult",
    "DisableConsoleLoginResult", "EnableConsoleLoginResult",
    "ListAccessKeysResult", "SetKeyStatusResult", "DeleteAccessKeyResult",
    "CreateAccessKeyResult", "ListMFADevicesResult", "DeactivateMFADeviceResult",
    "ListRolesResult", "GetRoleResult", "DeleteRoleResult",
    "ListGroupsResult", "GetGroupResult", "ListGroupsForUserResult",
    "AddUserToGroupResult", "RemoveUserFromGroupResult",
    "AttachPolicyResult", "DetachPolicyResult", "ListAttachedPoliciesResult",
    "AttachDenyAllPolicyResult", "SetPermissionsBoundaryResult",
    "RemovePermissionsBoundaryResult", "CredentialReportRow",
    "GetCredentialReportResult", "IsolateUserStep", "IsolateUserResult",
    "CloudTrailResource", "CloudTrailEvent", "GetEventsResult",
    "OPERATION_MODELS",
]
