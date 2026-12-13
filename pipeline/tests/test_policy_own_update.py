from soarshelf.policy import own_update

REVIEW = ["Widgets are always reviewed"]


def test_trusted_owner_widget_update_publishes():
    assert own_update("review", REVIEW, trust="trusted", kind="widget", update=True) == ("publish", [])


def test_maintainer_connector_update_publishes():
    assert own_update("review", ["Connectors are always reviewed"], trust="maintainer",
                      kind="connector", update=True) == ("publish", [])


def test_new_item_stays_reviewed():
    assert own_update("review", REVIEW, trust="trusted", kind="widget", update=False) == ("review", REVIEW)


def test_lower_tier_stays_reviewed():
    for tier in ("new", "contributor"):
        assert own_update("review", REVIEW, trust=tier, kind="widget", update=True)[0] == "review"


def test_other_reasons_stay_reviewed():
    reasons = REVIEW + ["Possible secret"]
    assert own_update("review", reasons, trust="trusted", kind="widget", update=True) == ("review", reasons)


def test_trusted_owner_playbook_update_with_code_steps_publishes():
    assert own_update("review", ["Contains steps that run code"], trust="trusted", kind="playbook",
                      update=True) == ("publish", [])


def test_new_playbook_with_code_steps_stays_reviewed_below_maintainer():
    assert own_update("review", ["Contains steps that run code"], trust="trusted", kind="playbook",
                      update=False)[0] == "review"


def test_rejects_untouched():
    assert own_update("reject", ["x"], trust="maintainer", kind="widget", update=True) == ("reject", ["x"])


def test_maintainer_new_items_publish_unless_blocked():
    from soarshelf.model import CheckResult, Severity
    from soarshelf.policy import decide
    warn = [CheckResult("secrets.x", Severity.WARN, "Possible secret")]
    assert decide(warn, trust="maintainer", kind="connector", has_code=True) == ("publish", [])
    block = [CheckResult("b", Severity.BLOCK, "Bad")]
    assert decide(block, trust="maintainer", kind="playbook", has_code=False)[0] == "reject"
    assert decide([], trust="trusted", kind="connector", has_code=False)[0] == "review"
