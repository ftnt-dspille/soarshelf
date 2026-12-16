from soarshelf.parse import parse_workflow


def test_an_embedded_step_type_is_read_by_its_id():
    wf = {"steps": [{"uuid": "s1", "name": "Set", "stepType": {"@id": "/api/3/workflow_step_types/abc-123", "icon": "x"}}]}
    assert parse_workflow(wf).steps[0].type_uuid == "abc-123"


def test_a_bare_step_type_iri_still_works():
    wf = {"steps": [{"uuid": "s1", "name": "Set", "stepType": "/api/3/workflow_step_types/abc-123"}]}
    assert parse_workflow(wf).steps[0].type_uuid == "abc-123"
