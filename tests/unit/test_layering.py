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


def test_reference_model_is_independent_of_projector_and_not_imported_by_app():
    repo_root = Path(__file__).parents[2]
    reference = ast.parse((repo_root / "tests" / "reference_model.py").read_text(encoding="utf-8"))
    for node in ast.walk(reference):
        if isinstance(node, ast.ImportFrom):
            assert node.module != "app.domain.projector"
        elif isinstance(node, ast.Import):
            assert all(alias.name != "app.domain.projector" for alias in node.names)

    for source in (repo_root / "app").rglob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("tests.reference_model")
            elif isinstance(node, ast.Import):
                assert all(not alias.name.startswith("tests.reference_model") for alias in node.names)
