import ast
from pathlib import Path


def test_domain_modules_do_not_depend_on_api_or_database_layers():
    domain_dir = Path(__file__).parents[2] / "app" / "domain"
    for source in domain_dir.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert not module.startswith("fastapi")
                assert not module.startswith("app.db")
            elif isinstance(node, ast.Import):
                assert all(not alias.name.startswith(("fastapi", "app.db")) for alias in node.names)
