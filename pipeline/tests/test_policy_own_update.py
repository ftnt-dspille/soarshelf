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


def test_playbooks_and_rejects_untouched():
    assert own_update("review", ["Contains steps that run code"], trust="trusted", kind="playbook",
                      update=True)[0] == "review"
    assert own_update("reject", ["x"], trust="maintainer", kind="widget", update=True) == ("reject", ["x"])
