"""Python 3.12 compatibility: no reliance on ``pkgutil.get_loader`` or
``werkzeug.__version__``; direct script apps get a sensible root path."""
import importlib
import os
import pathlib
import pkgutil
import subprocess
import sys
import textwrap
import types

import pytest

import flask
from flask.helpers import _get_package_version
from flask.helpers import get_root_path
from flask.scaffold import find_package


@pytest.fixture
def no_pkgutil_get_loader(monkeypatch):
    """Simulate Python 3.12+ where ``pkgutil.get_loader`` is removed."""

    def fail(*args, **kwargs):
        raise AssertionError("pkgutil.get_loader must not be used")

    monkeypatch.setattr(pkgutil, "get_loader", fail, raising=False)


@pytest.fixture
def no_werkzeug_version(monkeypatch):
    import werkzeug

    monkeypatch.delattr(werkzeug, "__version__", raising=False)
    monkeypatch.setattr(
        "flask.helpers._metadata_version",
        lambda name: {"werkzeug": "9.8.7", "flask": "1.2.3"}[name.lower()],
    )


def test_get_root_path_main_without_file(monkeypatch, no_pkgutil_get_loader):
    main = types.ModuleType("__main__")
    main.__spec__ = None
    monkeypatch.setitem(sys.modules, "__main__", main)
    assert get_root_path("__main__") == os.getcwd()


def test_get_root_path_spec_none_module(monkeypatch, no_pkgutil_get_loader):
    # A module in sys.modules without __file__ and with __spec__ None makes
    # find_spec raise ValueError; fall back to cwd instead of erroring.
    mod = types.ModuleType("flask_test_spec_none")
    mod.__spec__ = None
    monkeypatch.setitem(sys.modules, "flask_test_spec_none", mod)
    assert get_root_path("flask_test_spec_none") == os.getcwd()


def test_get_root_path_unimported(monkeypatch, tmp_path, no_pkgutil_get_loader):
    (tmp_path / "flask_test_unimported.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "flask_test_unimported", raising=False)
    assert get_root_path("flask_test_unimported") == str(tmp_path)
    pkg = tmp_path / "flask_test_unimported_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    importlib.invalidate_caches()
    assert get_root_path("flask_test_unimported_pkg") == str(pkg)


def test_get_root_path_missing(no_pkgutil_get_loader):
    assert get_root_path("flask_test_does_not_exist_xyz") == os.getcwd()


def test_find_package_without_get_loader(monkeypatch, no_pkgutil_get_loader):
    # __main__ / unknown names must not hit the removed pkgutil API.
    prefix, path = find_package("flask_test_does_not_exist_xyz")
    assert prefix is None
    assert path == os.getcwd()


def test_find_package_main_spec_none(monkeypatch, no_pkgutil_get_loader):
    main = types.ModuleType("__main__")
    main.__spec__ = None
    monkeypatch.setitem(sys.modules, "__main__", main)
    prefix, path = find_package("__main__")
    assert prefix is None
    assert path == os.getcwd()


def test_app_run_as_script(tmp_path):
    """``python app.py`` with ``Flask(__name__)`` and ``app.run`` entrypoint."""
    script = tmp_path / "script_app.py"
    script.write_text(
        textwrap.dedent(
            """
            import flask, pkgutil
            if hasattr(pkgutil, "get_loader"):
                del pkgutil.get_loader
            app = flask.Flask(__name__)
            print(app.root_path)
            print(app.instance_path)
            """
        )
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.dirname(os.path.dirname(flask.__file__)), env.get("PYTHONPATH", "")]
    )
    out = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert os.path.normcase(out[0]) == os.path.normcase(str(tmp_path))
    assert os.path.normcase(out[1]) == os.path.normcase(str(tmp_path / "instance"))


def test_get_package_version_fallbacks(monkeypatch):
    def missing(name):
        from flask.helpers import _PackageNotFoundError

        raise _PackageNotFoundError(name)

    monkeypatch.setattr("flask.helpers._metadata_version", missing)
    import werkzeug

    monkeypatch.setattr(werkzeug, "__version__", "1.0.0", raising=False)
    assert _get_package_version("werkzeug") == "1.0.0"
    monkeypatch.delattr(werkzeug, "__version__")
    assert _get_package_version("werkzeug") == "unknown"
    assert _get_package_version("flask_test_does_not_exist_xyz") == "unknown"


def test_cli_version_uses_metadata(no_werkzeug_version, capsys):
    from flask.cli import get_version

    class MockCtx:
        resilient_parsing = False
        color = None

        def exit(self):
            return

    get_version(MockCtx(), None, "test")
    out, _ = capsys.readouterr()
    assert "Flask 1.2.3" in out
    assert "Werkzeug 9.8.7" in out


def test_test_client_user_agent_uses_metadata(no_werkzeug_version):
    app = flask.Flask(__name__)

    @app.route("/")
    def index():
        return flask.request.headers["User-Agent"]

    client = app.test_client()
    assert client.get("/").data == b"werkzeug/9.8.7"
    # user-set values are kept
    client.environ_base["HTTP_USER_AGENT"] = "custom"
    assert client.get("/").data == b"custom"
    assert client.get("/", headers={"User-Agent": "hdr"}).data == b"hdr"


def test_config_accepts_path_objects(tmp_path):
    (tmp_path / "cfg.py").write_text("TEST_KEY = 'py'\n")
    (tmp_path / "cfg.json").write_text('{"JSON_KEY": "json"}')
    config = flask.Config(tmp_path)
    assert config.from_pyfile(pathlib.Path("cfg.py"))
    assert config.from_file(pathlib.Path("cfg.json"), load=__import__("json").load)
    assert config["TEST_KEY"] == "py"
    assert config["JSON_KEY"] == "json"
    assert not config.from_pyfile(tmp_path / "missing.py", silent=True)
    app = flask.Flask(__name__, root_path=tmp_path)
    assert app.config.from_pyfile(tmp_path / "cfg.py")
    assert app.config["TEST_KEY"] == "py"
