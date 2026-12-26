import os

import pytest

tomli = pytest.importorskip("tomli")
requirements = pytest.importorskip("packaging.requirements")
specifiers = pytest.importorskip("packaging.specifiers")

ROOT = os.path.join(os.path.dirname(__file__), os.pardir)


def _load(*parts):
    with open(os.path.join(ROOT, *parts), "rb") as f:
        return tomli.load(f)


@pytest.fixture(scope="module")
def project():
    return _load("pyproject.toml")["project"]


@pytest.fixture(scope="module")
def deps(project):
    reqs = [requirements.Requirement(r) for r in project["dependencies"]]
    return {r.name.lower(): r for r in reqs}


def test_legacy_setup_files_removed():
    for parts in [
        ("setup.py",),
        ("setup.cfg",),
        ("examples", "tutorial", "setup.py"),
        ("examples", "tutorial", "setup.cfg"),
        ("examples", "javascript", "setup.py"),
        ("examples", "javascript", "setup.cfg"),
    ]:
        assert not os.path.exists(os.path.join(ROOT, *parts))


def test_requires_python(project):
    spec = specifiers.SpecifierSet(project["requires-python"])
    assert "3.7" not in spec
    assert "3.8" in spec


@pytest.mark.parametrize(
    ("name", "floor", "below"),
    [
        ("werkzeug", "2.3.7", "2.3.6"),
        ("jinja2", "3.1.2", "3.1.1"),
        ("itsdangerous", "2.1.2", "2.1.1"),
        ("click", "8.1.3", "8.1.2"),
        ("blinker", "1.6.2", "1.6.1"),
    ],
)
def test_dependency_floors(deps, name, floor, below):
    spec = deps[name].specifier
    assert floor in spec
    assert below not in spec


@pytest.mark.parametrize(
    ("python_version", "required"),
    [("3.8", True), ("3.9", True), ("3.10", False), ("3.11", False)],
)
def test_importlib_metadata_required_before_python_3_10(deps, python_version, required):
    """Plugin discovery on Python < 3.10 relies on ``entry_points(group=...)``
    from ``importlib_metadata`` >= 3.6.0.
    """
    req = deps["importlib-metadata"]
    env = {"python_version": python_version, "python_full_version": python_version}
    assert req.marker.evaluate(env) is required
    assert "3.6.0" in req.specifier
    assert "3.5.0" not in req.specifier


def test_metadata(project):
    data = _load("pyproject.toml")
    assert project["name"] == "Flask"
    assert project["dynamic"] == ["version"]
    assert data["tool"]["flit"]["module"]["name"] == "flask"
    assert "setuptools" not in data["tool"]
    assert project["scripts"] == {"flask": "flask.cli:main"}
    extras = project["optional-dependencies"]
    assert extras["async"] == ["asgiref>=3.2"]
    assert extras["dotenv"] == ["python-dotenv"]
    assert data["build-system"]["build-backend"] == "flit_core.buildapi"
    assert data["build-system"]["requires"] == ["flit_core<4"]
    assert not os.path.exists(os.path.join(ROOT, "MANIFEST.in"))


def test_pytest_config_in_pyproject(pytestconfig):
    data = _load("pyproject.toml")["tool"]["pytest"]["ini_options"]
    assert data["filterwarnings"] == ["error"]
    assert pytestconfig.inipath.name == "pyproject.toml"


@pytest.mark.parametrize(
    ("example", "name"), [("tutorial", "flaskr"), ("javascript", "js_example")]
)
def test_example_pyproject(example, name):
    data = _load("examples", example, "pyproject.toml")
    assert data["project"]["name"] == name
    assert "flask" in [d.lower() for d in data["project"]["dependencies"]]
    assert "pytest" in data["project"]["optional-dependencies"]["test"]
    assert data["build-system"]["build-backend"] == "setuptools.build_meta"
