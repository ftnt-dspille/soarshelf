from soarshelf import undo


def ops(*names):
    return [{"operation": n} for n in names]


def test_pairs_that_are_complete():
    assert undo.missing_in_connector(ops("block_ip", "unblock_ip", "block_ip_new", "block_url", "unblock_url")) == []
    assert undo.missing_in_connector(ops("isolate_machine", "unisolate_machine", "restrict_app_execution", "unrestrict_app_execution")) == []
    assert undo.missing_in_connector(ops("contain_hosts", "lift_containment", "disable_user", "enable_user")) == []
    assert undo.missing_in_connector(ops("isolate_user", "restore_user", "submit_indicator", "delete_indicator")) == []


def test_missing_releases():
    assert undo.missing_in_connector(ops("create_blacklist_item", "get_blocklist")) == ["create_blacklist_item"]
    assert undo.missing_in_connector(ops("stop_and_quarantine_file", "unisolate_machine", "delete_indicator")) == ["stop_and_quarantine_file"]
    assert undo.missing_in_connector(ops("block_url", "unblock_ip")) == ["block_url"]


def test_reads_releases_and_sessions_are_not_containment():
    assert undo.missing_in_connector(ops("get_blocked_ip", "revoke_user_sessions", "terminate_sessions", "unblock_ip")) == []


def test_action_choice_and_exemption():
    agent = [{"operation": "agent_action", "parameters": [{"name": "a", "options": ["Isolate Agent Network", "Restart Agent"]}]}]
    assert undo.missing_in_connector(agent) == ["agent_action (Isolate Agent Network)"]
    assert undo.missing_in_connector(agent + ops("reconnect_agent")) == []
    assert undo.missing_in_connector(ops("block_ip"), {"block_ip": "expires on its own"}) == []


def test_playbooks():
    used = {"fw": {"block_ip"}, "edr": {"isolate_machine", "unisolate_machine"}}
    assert undo.missing_in_playbooks(used) == ["fw.block_ip"]
    assert undo.missing_in_playbooks(used, {"fw": {"block_ip"}}) == []


def test_operations_that_go_both_ways():
    assert undo.missing_in_connector(ops("add_remove_block_list", "quarantine_message_actions", "disable_lost_mode_of_device", "bypass_activation_lock_of_device")) == []
