import json
from pathlib import Path

from soarshelf.loadcheck import check

CONNECTOR = '''from connectors.core.connector import Connector, ConnectorError, get_logger
from .operations import operations
logger = get_logger("demo")

class Demo(Connector):
    def execute(self, config, operation, params, **kwargs):
        return operations[operation](config, params)

    def check_health(self, config):
        return True
'''


def make(tmp: Path, operations: str = "operations = {}\n", connector: str = CONNECTOR) -> Path:
    pkg = tmp / "demo"
    pkg.mkdir()
    (pkg / "info.json").write_text(json.dumps({"name": "demo", "version": "1.0.0"}))
    (pkg / "__init__.py").write_text("")
    (pkg / "connector.py").write_text(connector)
    (pkg / "operations.py").write_text(operations)
    return pkg


def test_good_connector_loads(tmp_path):
    assert check(make(tmp_path)) == []


def test_syntax_error_fails(tmp_path):
    problems = check(make(tmp_path, operations="def broken(:\n"))
    assert problems and problems[0].startswith("compile failed: operations.py")


def test_missing_third_party_import_fails(tmp_path):
    problems = check(make(tmp_path, operations="import not_a_real_lib_xyz\noperations = {}\n"))
    assert any("not_a_real_lib_xyz" in p for p in problems)


def test_runtime_modules_are_stubbed(tmp_path):
    ops = "from integrations.crudhub import make_request\nfrom django.conf import settings\noperations = {}\n"
    assert check(make(tmp_path, operations=ops)) == []


def test_connector_without_subclass_fails(tmp_path):
    problems = check(make(tmp_path, connector="from .operations import operations\n"))
    assert problems == ["connector.py defines no Connector subclass"]


def test_connector_not_overriding_check_health_fails(tmp_path):
    src = CONNECTOR.replace("    def check_health(self, config):\n        return True\n", "")
    assert any("check_health" in p for p in check(make(tmp_path, connector=src)))
