# This file was part of Flask-CLI and was modified under the terms of
# its Revised BSD License. Copyright © 2015 CERN.
import os
import ssl
import sys
import types
from functools import partial
from pathlib import Path
from unittest.mock import patch

import click
import pytest
from _pytest.monkeypatch import notset
from click.testing import CliRunner

from flask import Blueprint
from flask import current_app
from flask import Flask
from flask.cli import AppGroup
from flask.cli import find_best_app
from flask.cli import FlaskGroup
from flask.cli import get_version
from flask.cli import load_dotenv
from flask.cli import locate_app
from flask.cli import main as cli_main
from flask.cli import NoAppException
from flask.cli import prepare_import
from flask.cli import run_command
from flask.cli import ScriptInfo
from flask.cli import show_server_banner
from flask.cli import with_appcontext

cwd = os.getcwd()
test_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "test_apps"))


@pytest.fixture
def runner():
    return CliRunner()


def test_cli_name(test_apps):
    """Make sure the CLI object's name is the app's name and not the app itself"""
    from cliapp.app import testapp

    assert testapp.cli.name == testapp.name


def test_find_best_app(test_apps):
    class Module:
        app = Flask("appname")

    assert find_best_app(Module) == Module.app

    class Module:
        application = Flask("appname")

    assert find_best_app(Module) == Module.application

    class Module:
        myapp = Flask("appname")

    assert find_best_app(Module) == Module.myapp

    class Module:
        @staticmethod
        def create_app():
            return Flask("appname")

    app = find_best_app(Module)
    assert isinstance(app, Flask)
    assert app.name == "appname"

    class Module:
        @staticmethod
        def create_app(**kwargs):
            return Flask("appname")

    app = find_best_app(Module)
    assert isinstance(app, Flask)
    assert app.name == "appname"

    class Module:
        @staticmethod
        def create_app(*, foo=None):
            return Flask("appname")

    app = find_best_app(Module)
    assert isinstance(app, Flask)
    assert app.name == "appname"

    class Module:
        @staticmethod
        def create_app(foo=None, script_info=None):
            return Flask("appname")

    app = find_best_app(Module)

    assert isinstance(app, Flask)
    assert app.name == "appname"

    class Module:
        @staticmethod
        def make_app():
            return Flask("appname")

    app = find_best_app(Module)
    assert isinstance(app, Flask)
    assert app.name == "appname"

    class Module:
        myapp = Flask("appname1")

        @staticmethod
        def create_app():
            return Flask("appname2")

    assert find_best_app(Module) == Module.myapp

    class Module:
        myapp = Flask("appname1")

        @staticmethod
        def create_app():
            return Flask("appname2")

    assert find_best_app(Module) == Module.myapp

    class Module:
        pass

    pytest.raises(NoAppException, find_best_app, Module)

    class Module:
        myapp1 = Flask("appname1")
        myapp2 = Flask("appname2")

    pytest.raises(NoAppException, find_best_app, Module)

    class Module:
        @staticmethod
        def create_app(foo, bar):
            return Flask("appname2")

    pytest.raises(NoAppException, find_best_app, Module)

    class Module:
        @staticmethod
        def create_app(script_info):
            return Flask("appname2")

    # Script info is no longer passed to the factory.
    pytest.raises(NoAppException, find_best_app, Module)

    class Module:
        @staticmethod
        def create_app():
            raise TypeError("bad bad factory!")

    pytest.raises(TypeError, find_best_app, Module)


@pytest.mark.parametrize(
    "value,path,result",
    (
        ("test", cwd, "test"),
        ("test.py", cwd, "test"),
        ("a/test", os.path.join(cwd, "a"), "test"),
        ("test/__init__.py", cwd, "test"),
        ("test/__init__", cwd, "test"),
        # nested package
        (
            os.path.join(test_path, "cliapp", "inner1", "__init__"),
            test_path,
            "cliapp.inner1",
        ),
        (
            os.path.join(test_path, "cliapp", "inner1", "inner2"),
            test_path,
            "cliapp.inner1.inner2",
        ),
        # dotted name
        ("test.a.b", cwd, "test.a.b"),
        (os.path.join(test_path, "cliapp.app"), test_path, "cliapp.app"),
        # not a Python file, will be caught during import
        (
            os.path.join(test_path, "cliapp", "message.txt"),
            test_path,
            "cliapp.message.txt",
        ),
    ),
)
def test_prepare_import(request, value, path, result):
    """Expect the correct path to be set and the correct import and app names
    to be returned.

    :func:`prepare_exec_for_file` has a side effect where the parent directory
    of the given import is added to :data:`sys.path`. This is reset after the
    test runs.
    """
    original_path = sys.path[:]

    def reset_path():
        sys.path[:] = original_path

    request.addfinalizer(reset_path)

    assert prepare_import(value) == result
    assert sys.path[0] == path


@pytest.mark.parametrize(
    "iname,aname,result",
    (
        ("cliapp.app", None, "testapp"),
        ("cliapp.app", "testapp", "testapp"),
        ("cliapp.factory", None, "app"),
        ("cliapp.factory", "create_app", "app"),
        ("cliapp.factory", "create_app()", "app"),
        ("cliapp.factory", 'create_app2("foo", "bar")', "app2_foo_bar"),
        # trailing comma space
        ("cliapp.factory", 'create_app2("foo", "bar", )', "app2_foo_bar"),
        # strip whitespace
        ("cliapp.factory", " create_app () ", "app"),
    ),
)
def test_locate_app(test_apps, iname, aname, result):
    assert locate_app(iname, aname).name == result


@pytest.mark.parametrize(
    "iname,aname",
    (
        ("notanapp.py", None),
        ("cliapp/app", None),
        ("cliapp.app", "notanapp"),
        # not enough arguments
        ("cliapp.factory", 'create_app2("foo")'),
        # invalid identifier
        ("cliapp.factory", "create_app("),
        # no app returned
        ("cliapp.factory", "no_app"),
        # nested import error
        ("cliapp.importerrorapp", None),
        # not a Python file
        ("cliapp.message.txt", None),
    ),
)
def test_locate_app_raises(test_apps, iname, aname):
    with pytest.raises(NoAppException) as exc_info:
        locate_app(iname, aname)

    # The original lookup error is not shown as misleading context.
    exc = exc_info.value
    assert exc.__context__ is None or exc.__suppress_context__


@pytest.mark.parametrize(
    ("args", "expect"), [(["--debug"], True), (["--no-debug"], False), ([], False)]
)
def test_run_debug_option(monkeypatch, runner, args, expect):
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    calls = []
    monkeypatch.setattr(
        "werkzeug.serving.run_simple", lambda *a, **kw: calls.append(kw)
    )
    obj = ScriptInfo(create_app=lambda: Flask("testapp"))
    result = runner.invoke(run_command, args, obj=obj)
    assert result.exit_code == 0, result.output
    assert calls[0]["use_reloader"] is expect
    assert calls[0]["use_debugger"] is expect
    assert f"Debug mode: {'on' if expect else 'off'}" in result.output


def test_run_help_shows_debug(runner):
    result = runner.invoke(run_command, ["--help"])
    assert "--debug / --no-debug" in result.output


def test_run_reports_load_error_immediately(monkeypatch, runner):
    calls = []
    monkeypatch.setattr("werkzeug.serving.run_simple", lambda *a, **kw: calls.append(1))

    class AppLoadError(Exception):
        pass

    def create_app():
        raise AppLoadError("failed to load")

    obj = ScriptInfo(create_app=create_app)
    result = runner.invoke(run_command, [], obj=obj)
    assert result.exit_code != 0
    assert isinstance(result.exception, AppLoadError)
    # the server is never started
    assert calls == []


def test_run_load_error_in_reloader(monkeypatch, runner):
    apps = []

    def run_simple(host, port, app, **kwargs):
        apps.append(app)

    monkeypatch.setattr("werkzeug.serving.run_simple", run_simple)
    monkeypatch.setattr("flask.cli.is_running_from_reloader", lambda: True)

    class AppLoadError(Exception):
        pass

    def create_app():
        raise AppLoadError("failed to load")

    obj = ScriptInfo(create_app=create_app)
    result = runner.invoke(run_command, [], obj=obj)
    # the reloader keeps running, the error is printed immediately
    assert result.exit_code == 0, result.output
    assert "AppLoadError" in result.output
    assert len(apps) == 1

    # the error is raised when the app is called, for the debugger
    with pytest.raises(AppLoadError, match="failed to load"):
        apps[0]({}, lambda *args: None)


def test_run_loads_app_eagerly(monkeypatch, runner):
    apps = []
    monkeypatch.setattr(
        "werkzeug.serving.run_simple", lambda h, p, app, **kw: apps.append(app)
    )
    app = Flask("testapp")
    obj = ScriptInfo(create_app=lambda: app)
    result = runner.invoke(run_command, [], obj=obj)
    assert result.exit_code == 0, result.output
    assert apps == [app]


def test_run_no_eager_loading_option(runner):
    result = runner.invoke(run_command, ["--eager-loading"])
    assert result.exit_code == 2
    assert "no such option" in result.output.lower()


def test_show_server_banner(monkeypatch, capsys):
    monkeypatch.setattr("flask.cli.is_running_from_reloader", lambda: False)
    show_server_banner(True, "app.py")
    out = capsys.readouterr().out
    assert "Serving Flask app 'app.py'" in out
    assert "Debug mode: on" in out
    assert "WARNING: This is a development server" not in out
    assert "production WSGI server" not in out
    assert "Environment" not in out
    assert "lazy loading" not in out

    show_server_banner(False, None)
    out = capsys.readouterr().out
    assert "Debug mode: off" in out
    assert "WARNING: This is a development server" not in out

    monkeypatch.setattr("flask.cli.is_running_from_reloader", lambda: True)
    show_server_banner(True, "app.py")
    assert capsys.readouterr().out == ""


def test_app_run_ignored_from_cli(monkeypatch):
    calls = []
    monkeypatch.setattr("werkzeug.serving.run_simple", lambda *a, **kw: calls.append(1))
    monkeypatch.setenv("FLASK_RUN_FROM_CLI", "true")
    app = Flask("testapp")

    with pytest.warns(Warning, match="Silently ignoring app.run"):
        app.run()

    # in the reloader process the call is ignored silently
    monkeypatch.setattr("flask.app.is_running_from_reloader", lambda: True)
    app.run()
    assert calls == []


def test_locate_app_import_error_traceback(test_apps):
    with pytest.raises(NoAppException) as exc_info:
        locate_app("cliapp.importerrorapp", None)

    message = exc_info.value.format_message()
    assert "While importing 'cliapp.importerrorapp'" in message
    assert "Traceback" in message
    assert "importerrorapp.py" in message
    assert "raise ImportError()" in message


def test_locate_app_missing_module_no_traceback(test_apps):
    with pytest.raises(NoAppException) as exc_info:
        locate_app("cliapp.notamodule", None)

    message = exc_info.value.format_message()
    assert message == "Could not import 'cliapp.notamodule'."
    assert "Traceback" not in message


def test_cli_shows_import_error_traceback(test_apps, runner):
    cli = FlaskGroup(create_app=None)
    result = runner.invoke(
        cli, ["routes"], env={"FLASK_APP": "cliapp.importerrorapp"}
    )
    assert result.exit_code != 0
    assert "Traceback" in result.output
    assert "importerrorapp.py" in result.output


def test_locate_app_suppress_raise(test_apps):
    app = locate_app("notanapp.py", None, raise_if_not_found=False)
    assert app is None

    # only direct import error is suppressed
    with pytest.raises(NoAppException):
        locate_app("cliapp.importerrorapp", None, raise_if_not_found=False)


def test_get_version(test_apps, capsys):
    from flask.cli import _get_package_version
    from platform import python_version

    flask_version = _get_package_version("flask")
    werkzeug_version = _get_package_version("werkzeug")

    class MockCtx:
        resilient_parsing = False
        color = None

        def exit(self):
            return

    ctx = MockCtx()
    get_version(ctx, None, "test")
    out, err = capsys.readouterr()
    assert f"Python {python_version()}" in out
    assert f"Flask {flask_version}" in out
    assert f"Werkzeug {werkzeug_version}" in out


def test_get_package_version_uses_metadata(monkeypatch):
    from importlib import metadata

    from flask.cli import _get_package_version

    monkeypatch.setattr(metadata, "version", lambda name: f"{name}-9.9.9")
    assert _get_package_version("flask") == "flask-9.9.9"


def test_get_package_version_fallback(monkeypatch):
    from importlib import metadata

    import flask
    from flask.cli import _get_package_version

    def raise_not_found(name):
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", raise_not_found)
    assert _get_package_version("flask") == flask.__version__
    assert _get_package_version("not_a_real_module_xyz") == "unknown"


def test_scriptinfo(test_apps, monkeypatch):
    obj = ScriptInfo(app_import_path="cliapp.app:testapp")
    app = obj.load_app()
    assert app.name == "testapp"
    assert obj.load_app() is app

    # import app with module's absolute path
    cli_app_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "test_apps", "cliapp", "app.py")
    )
    obj = ScriptInfo(app_import_path=cli_app_path)
    app = obj.load_app()
    assert app.name == "testapp"
    assert obj.load_app() is app
    obj = ScriptInfo(app_import_path=f"{cli_app_path}:testapp")
    app = obj.load_app()
    assert app.name == "testapp"
    assert obj.load_app() is app

    def create_app():
        return Flask("createapp")

    obj = ScriptInfo(create_app=create_app)
    app = obj.load_app()
    assert app.name == "createapp"
    assert obj.load_app() is app

    obj = ScriptInfo()
    pytest.raises(NoAppException, obj.load_app)

    # import app from wsgi.py in current directory
    monkeypatch.chdir(
        os.path.abspath(
            os.path.join(os.path.dirname(__file__), "test_apps", "helloworld")
        )
    )
    obj = ScriptInfo()
    app = obj.load_app()
    assert app.name == "hello"

    # import app from app.py in current directory
    monkeypatch.chdir(
        os.path.abspath(os.path.join(os.path.dirname(__file__), "test_apps", "cliapp"))
    )
    obj = ScriptInfo()
    app = obj.load_app()
    assert app.name == "testapp"


def test_with_appcontext(runner):
    @click.command()
    @with_appcontext
    def testcmd():
        click.echo(current_app.name)

    obj = ScriptInfo(create_app=lambda: Flask("testapp"))

    result = runner.invoke(testcmd, obj=obj)
    assert result.exit_code == 0
    assert result.output == "testapp\n"


def test_appgroup(runner):
    @click.group(cls=AppGroup)
    def cli():
        pass

    @cli.command(with_appcontext=True)
    def test():
        click.echo(current_app.name)

    @cli.group()
    def subgroup():
        pass

    @subgroup.command(with_appcontext=True)
    def test2():
        click.echo(current_app.name)

    obj = ScriptInfo(create_app=lambda: Flask("testappgroup"))

    result = runner.invoke(cli, ["test"], obj=obj)
    assert result.exit_code == 0
    assert result.output == "testappgroup\n"

    result = runner.invoke(cli, ["subgroup", "test2"], obj=obj)
    assert result.exit_code == 0
    assert result.output == "testappgroup\n"


def test_flaskgroup(runner):
    def create_app():
        return Flask("flaskgroup")

    @click.group(cls=FlaskGroup, create_app=create_app)
    def cli(**params):
        pass

    @cli.command()
    def test():
        click.echo(current_app.name)

    result = runner.invoke(cli, ["test"])
    assert result.exit_code == 0
    assert result.output == "flaskgroup\n"


@pytest.mark.parametrize("set_debug_flag", (True, False))
def test_flaskgroup_debug(runner, set_debug_flag):
    def create_app():
        app = Flask("flaskgroup")
        app.debug = True
        return app

    @click.group(cls=FlaskGroup, create_app=create_app, set_debug_flag=set_debug_flag)
    def cli(**params):
        pass

    @cli.command()
    def test():
        click.echo(str(current_app.debug))

    result = runner.invoke(cli, ["test"])
    assert result.exit_code == 0
    assert result.output == f"{not set_debug_flag}\n"


def test_no_command_echo_loading_error():
    from flask.cli import cli

    runner = CliRunner(mix_stderr=False)
    result = runner.invoke(cli, ["missing"])
    assert result.exit_code == 2
    assert "FLASK_APP" in result.stderr
    assert "Usage:" in result.stderr


def test_help_echo_loading_error():
    from flask.cli import cli

    runner = CliRunner(mix_stderr=False)
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "FLASK_APP" in result.stderr
    assert "Usage:" in result.stdout


def test_help_echo_exception():
    def create_app():
        raise Exception("oh no")

    cli = FlaskGroup(create_app=create_app)
    runner = CliRunner(mix_stderr=False)
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Exception: oh no" in result.stderr
    assert "Usage:" in result.stdout


class TestRoutes:
    @pytest.fixture
    def invoke(self, runner):
        def create_app():
            app = Flask(__name__)
            app.testing = True

            @app.route("/get_post/<int:x>/<int:y>", methods=["GET", "POST"])
            def yyy_get_post(x, y):
                pass

            @app.route("/zzz_post", methods=["POST"])
            def aaa_post():
                pass

            return app

        cli = FlaskGroup(create_app=create_app)
        return partial(runner.invoke, cli)

    @pytest.fixture
    def invoke_no_routes(self, runner):
        def create_app():
            app = Flask(__name__, static_folder=None)
            app.testing = True

            return app

        cli = FlaskGroup(create_app=create_app)
        return partial(runner.invoke, cli)

    def expect_order(self, order, output):
        # skip the header and match the start of each row
        for expect, line in zip(order, output.splitlines()[2:]):
            # do this instead of startswith for nicer pytest output
            assert line[: len(expect)] == expect

    def test_simple(self, invoke):
        result = invoke(["routes"])
        assert result.exit_code == 0
        self.expect_order(["aaa_post", "static", "yyy_get_post"], result.output)

    def test_sort(self, invoke):
        default_output = invoke(["routes"]).output
        endpoint_output = invoke(["routes", "-s", "endpoint"]).output
        assert default_output == endpoint_output
        self.expect_order(
            ["static", "yyy_get_post", "aaa_post"],
            invoke(["routes", "-s", "methods"]).output,
        )
        self.expect_order(
            ["yyy_get_post", "static", "aaa_post"],
            invoke(["routes", "-s", "rule"]).output,
        )
        self.expect_order(
            ["aaa_post", "yyy_get_post", "static"],
            invoke(["routes", "-s", "match"]).output,
        )

    def test_all_methods(self, invoke):
        output = invoke(["routes"]).output
        assert "GET, HEAD, OPTIONS, POST" not in output
        output = invoke(["routes", "--all-methods"]).output
        assert "GET, HEAD, OPTIONS, POST" in output

    def test_no_routes(self, invoke_no_routes):
        result = invoke_no_routes(["routes"])
        assert result.exit_code == 0
        assert "No routes were registered." in result.output

    def test_no_domain_column(self, invoke):
        output = invoke(["routes"]).output
        header = output.splitlines()[0]
        assert header.split() == ["Endpoint", "Methods", "Rule"]
        assert "Subdomain" not in output
        assert "Host" not in output

    def test_subdomain(self, runner):
        app = Flask(__name__, static_folder=None)
        app.add_url_rule("/a", subdomain="a", endpoint="a")
        app.add_url_rule("/b", subdomain="b", endpoint="b")
        app.add_url_rule("/c", endpoint="c")
        cli = FlaskGroup(create_app=lambda: app)
        result = runner.invoke(cli, ["routes"])
        assert result.exit_code == 0
        lines = result.output.splitlines()
        assert lines[0].split() == ["Endpoint", "Methods", "Subdomain", "Rule"]
        assert lines[2].split() == ["a", "GET", "a", "/a"]
        assert lines[4].split() == ["c", "GET", "/c"]

        result = runner.invoke(cli, ["routes", "--sort", "domain"])
        assert result.exit_code == 0
        self.expect_order(["c", "a", "b"], result.output)

    def test_host(self, runner):
        app = Flask(__name__, static_folder=None, host_matching=True)
        app.add_url_rule("/a", host="b.example", endpoint="a")
        app.add_url_rule("/b", host="a.example", endpoint="b")
        cli = FlaskGroup(create_app=lambda: app)
        result = runner.invoke(cli, ["routes"])
        assert result.exit_code == 0
        lines = result.output.splitlines()
        assert lines[0].split() == ["Endpoint", "Methods", "Host", "Rule"]
        assert lines[2].split() == ["a", "GET", "b.example", "/a"]

        result = runner.invoke(cli, ["routes", "-s", "domain"])
        self.expect_order(["b", "a"], result.output)

    def test_domain_sort_without_domains(self, invoke):
        assert (
            invoke(["routes", "-s", "domain"]).output
            == invoke(["routes", "-s", "match"]).output
        )


def _has_dotenv():
    try:
        import dotenv  # noqa: F401
    except ImportError:
        return False

    return True


need_dotenv = pytest.mark.skipif(not _has_dotenv(), reason="dotenv is not installed")


@need_dotenv
def test_load_dotenv(monkeypatch):
    # can't use monkeypatch.delitem since the keys don't exist yet
    for item in ("FOO", "BAR", "SPAM", "HAM"):
        monkeypatch._setitem.append((os.environ, item, notset))

    monkeypatch.setenv("EGGS", "3")
    monkeypatch.chdir(test_path)
    assert load_dotenv()
    assert os.getcwd() == test_path
    # .flaskenv doesn't overwrite .env
    assert os.environ["FOO"] == "env"
    # set only in .flaskenv
    assert os.environ["BAR"] == "bar"
    # set only in .env
    assert os.environ["SPAM"] == "1"
    # set manually, files don't overwrite
    assert os.environ["EGGS"] == "3"
    # test env file encoding
    assert os.environ["HAM"] == "火腿"
    # Non existent file should not load
    assert not load_dotenv("non-existent-file")


@need_dotenv
def test_dotenv_path(monkeypatch):
    for item in ("FOO", "BAR", "EGGS"):
        monkeypatch._setitem.append((os.environ, item, notset))

    cwd = os.getcwd()
    load_dotenv(os.path.join(test_path, ".flaskenv"))
    assert os.getcwd() == cwd
    assert "FOO" in os.environ


def test_dotenv_optional(monkeypatch):
    monkeypatch.setitem(sys.modules, "dotenv", None)
    monkeypatch.chdir(test_path)
    load_dotenv()
    assert "FOO" not in os.environ


def test_dotenv_optional_attribute(monkeypatch):
    monkeypatch.setattr("flask.cli.dotenv", None)
    monkeypatch.chdir(test_path)
    assert not load_dotenv()
    assert "FOO" not in os.environ


def test_optional_dependencies_not_imported():
    # Importing the CLI and running unrelated commands must not import
    # the optional dotenv, ssl, or metadata support modules.
    code = (
        "import sys\n"
        "for name in ('dotenv', 'ssl', 'importlib_metadata',"
        " 'importlib.metadata'):\n"
        "    sys.modules[name] = None\n"
        "import flask.cli\n"
        "from click.testing import CliRunner\n"
        "cli = flask.cli.AppGroup()\n"
        "@cli.command(with_appcontext=False)\n"
        "def hello():\n"
        "    print('hello')\n"
        "result = CliRunner().invoke(cli, ['hello'])\n"
        "assert result.exit_code == 0, result.output\n"
        "assert result.output == 'hello\\n'\n"
    )
    import subprocess

    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(sys.path)
    subprocess.run([sys.executable, "-c", code], check=True, env=env)


def test_cert_requires_ssl(monkeypatch, runner):
    monkeypatch.setitem(sys.modules, "ssl", None)

    with pytest.raises(click.BadParameter, match="SSL support"):
        run_command.make_context("run", ["--cert", __file__])


@need_dotenv
def test_disable_dotenv_from_env(monkeypatch, runner):
    monkeypatch.chdir(test_path)
    monkeypatch.setitem(os.environ, "FLASK_SKIP_DOTENV", "1")
    runner.invoke(FlaskGroup())
    assert "FOO" not in os.environ


def test_run_cert_path():
    # no key
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--cert", __file__])

    # no cert
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--key", __file__])

    # cert specified first
    ctx = run_command.make_context("run", ["--cert", __file__, "--key", __file__])
    assert ctx.params["cert"] == (__file__, __file__)

    # key specified first
    ctx = run_command.make_context("run", ["--key", __file__, "--cert", __file__])
    assert ctx.params["cert"] == (__file__, __file__)


def test_run_cert_adhoc(monkeypatch):
    monkeypatch.setitem(sys.modules, "cryptography", None)

    # cryptography not installed
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--cert", "adhoc"])

    # cryptography installed
    monkeypatch.setitem(sys.modules, "cryptography", types.ModuleType("cryptography"))
    ctx = run_command.make_context("run", ["--cert", "adhoc"])
    assert ctx.params["cert"] == "adhoc"

    # no key with adhoc
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--cert", "adhoc", "--key", __file__])

    # no key with adhoc, key specified first
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--key", __file__, "--cert", "adhoc"])


def test_run_cert_import(monkeypatch):
    monkeypatch.setitem(sys.modules, "not_here", None)

    # ImportError
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--cert", "not_here"])

    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--cert", "flask"])

    # SSLContext
    ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)

    monkeypatch.setitem(sys.modules, "ssl_context", ssl_context)
    ctx = run_command.make_context("run", ["--cert", "ssl_context"])
    assert ctx.params["cert"] is ssl_context

    # no --key with SSLContext
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--cert", "ssl_context", "--key", __file__])

    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--key", __file__, "--cert", "ssl_context"])


def test_run_exclude_patterns():
    ctx = run_command.make_context("run", ["--exclude-patterns", __file__])
    assert ctx.params["exclude_patterns"] == [__file__]

    patterns = os.pathsep.join(["*.txt", "*/static/*"])
    ctx = run_command.make_context("run", ["--exclude-patterns", patterns])
    assert ctx.params["exclude_patterns"] == ["*.txt", "*/static/*"]

    ctx = run_command.make_context("run", [])
    assert ctx.params["exclude_patterns"] is None


def test_run_passes_exclude_patterns(monkeypatch, runner):
    calls = []

    def run_simple(*args, **kwargs):
        calls.append(kwargs)

    monkeypatch.setattr("werkzeug.serving.run_simple", run_simple)
    obj = ScriptInfo(create_app=lambda: Flask("testapp"))
    result = runner.invoke(
        run_command,
        ["--exclude-patterns", "*.txt"],
        obj=obj,
    )
    assert result.exit_code == 0, result.output
    assert calls[0]["exclude_patterns"] == ["*.txt"]
    assert calls[0]["extra_files"] is None


def test_plugin_commands_without_setuptools(monkeypatch, runner):
    # Hide pkg_resources, plugin commands are loaded with importlib.metadata.
    monkeypatch.setitem(sys.modules, "pkg_resources", None)

    @click.command("plugin")
    def plugin_command():
        click.echo("plugin result")

    class EntryPoint:
        name = "plugin"

        def load(self):
            return plugin_command

    def entry_points(**kwargs):
        if "group" in kwargs:
            return [EntryPoint()] if kwargs["group"] == "flask.commands" else []

        return {"flask.commands": [EntryPoint()]}

    monkeypatch.setattr("flask.cli.metadata.entry_points", entry_points)
    cli = FlaskGroup(create_app=lambda: Flask("testapp"))
    result = runner.invoke(cli, ["plugin"])
    assert result.exit_code == 0, result.output
    assert result.output == "plugin result\n"
    assert "plugin" in runner.invoke(cli, ["--help"]).output


def test_plugin_commands_python_39_metadata(monkeypatch):
    # importlib.metadata before Python 3.10 doesn't accept "group".
    from flask.cli import _get_command_entry_points

    sentinel = object()

    def entry_points():
        return {"flask.commands": [sentinel], "other": [object()]}

    monkeypatch.setattr("flask.cli.metadata.entry_points", entry_points)
    assert list(_get_command_entry_points()) == [sentinel]


def test_metadata_module_selection():
    # Python >= 3.10 uses the stdlib, older versions prefer the backport,
    # which supports selecting entry points by group.
    import flask.cli

    if sys.version_info >= (3, 10):
        import importlib.metadata

        assert flask.cli.metadata is importlib.metadata
    else:
        try:
            import importlib_metadata
        except ImportError:
            pytest.skip("importlib_metadata is not installed")

        assert flask.cli.metadata is importlib_metadata


def _load_pyproject():
    try:
        import tomllib
    except ImportError:
        tomllib = pytest.importorskip("tomli")

    pyproject = Path(__file__).parents[1] / "pyproject.toml"

    if not pyproject.is_file():
        pytest.skip("pyproject.toml is not available")

    with pyproject.open("rb") as f:
        return tomllib.load(f)


def test_importlib_metadata_requirement():
    # Python < 3.10 must install a compatible importlib_metadata, newer
    # versions must not require it.
    requires = _load_pyproject()["project"]["dependencies"]
    req = [r for r in requires if r.replace(" ", "").startswith("importlib-metadata")]
    assert req == ["importlib-metadata>=3.6.0; python_version < '3.10'"]


def test_packaging_metadata():
    data = _load_pyproject()
    project = data["project"]
    assert project["requires-python"] == ">=3.8"
    deps = {r.split(">=")[0]: r for r in project["dependencies"]}
    assert deps["Werkzeug"] == "Werkzeug>=2.3.7"
    assert deps["Jinja2"] == "Jinja2>=3.1.2"
    assert deps["itsdangerous"] == "itsdangerous>=2.1.2"
    assert deps["click"] == "click>=8.1.3"
    assert deps["blinker"] == "blinker>=1.6.2"
    assert set(project["optional-dependencies"]) == {"async", "dotenv"}
    assert project["scripts"] == {"flask": "flask.cli:main"}
    assert not (Path(__file__).parents[1] / "setup.py").exists()
    assert project["version"] == "2.3.3"
    assert data["build-system"]["build-backend"] == "flit_core.buildapi"
    assert any(r.startswith("flit_core") for r in data["build-system"]["requires"])
    assert "setuptools" not in data.get("tool", {})


def test_main_no_click_deprecation_warning():
    with patch("flask.cli.cli") as cli:
        cli_main()

    cli.main.assert_called_once_with()


def test_run_cert_no_ssl(monkeypatch):
    monkeypatch.setattr("flask.cli.ssl", None)
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--cert", "not_here"])


def test_cli_blueprints(app):
    """Test blueprint commands register correctly to the application"""
    custom = Blueprint("custom", __name__, cli_group="customized")
    nested = Blueprint("nested", __name__)
    merged = Blueprint("merged", __name__, cli_group=None)
    late = Blueprint("late", __name__)

    @custom.cli.command("custom")
    def custom_command():
        click.echo("custom_result")

    @nested.cli.command("nested")
    def nested_command():
        click.echo("nested_result")

    @merged.cli.command("merged")
    def merged_command():
        click.echo("merged_result")

    @late.cli.command("late")
    def late_command():
        click.echo("late_result")

    app.register_blueprint(custom)
    app.register_blueprint(nested)
    app.register_blueprint(merged)
    app.register_blueprint(late, cli_group="late_registration")

    app_runner = app.test_cli_runner()

    result = app_runner.invoke(args=["customized", "custom"])
    assert "custom_result" in result.output

    result = app_runner.invoke(args=["nested", "nested"])
    assert "nested_result" in result.output

    result = app_runner.invoke(args=["merged"])
    assert "merged_result" in result.output

    result = app_runner.invoke(args=["late_registration", "late"])
    assert "late_result" in result.output


def test_cli_empty(app):
    """If a Blueprint's CLI group is empty, do not register it."""
    bp = Blueprint("blue", __name__, cli_group="blue")
    app.register_blueprint(bp)

    result = app.test_cli_runner().invoke(args=["blue", "--help"])
    assert result.exit_code == 2, f"Unexpected success:\n\n{result.output}"



def test_flaskgroup_nested(app, runner):
    cli = click.Group("cli")
    flask_group = FlaskGroup(name="flask", create_app=lambda: app)
    cli.add_command(flask_group)

    @flask_group.command()
    def show():
        click.echo(current_app.name)

    result = runner.invoke(cli, ["flask", "show"])
    assert result.exit_code == 0, result.output
    assert result.output == "flask_test\n"

    # built-in commands are available when nested
    result = runner.invoke(cli, ["flask", "--help"])
    assert result.exit_code == 0, result.output
    assert "routes" in result.output
    assert "show" in result.output


def test_flaskgroup_nested_app_option(test_apps, runner):
    cli = click.Group("cli")
    cli.add_command(FlaskGroup(name="flask"))
    result = runner.invoke(cli, ["flask", "--app", "cliapp.app:testapp", "routes"])
    assert result.exit_code == 0, result.output
    assert "static" in result.output


def test_app_cli_has_app_context(app, runner):
    def _param_cb(ctx, param, value):
        # current_app should be available in parameter callbacks
        return bool(current_app)

    @app.cli.command()
    @click.argument("value", callback=_param_cb)
    def check(value):
        loaded = click.get_current_context().find_object(ScriptInfo).load_app()
        # the loaded app should be the same as current_app
        same_app = current_app._get_current_object() is loaded
        click.echo(f"{same_app} {value}")

    @app.cli.command(with_appcontext=False)
    def no_decorator():
        click.echo(current_app.name)

    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["check", "x"])
    assert result.exit_code == 0, result.output
    assert result.output == "True True\n"

    result = runner.invoke(cli, ["no-decorator"])
    assert result.exit_code == 0, result.output
    assert result.output == "flask_test\n"


def test_app_context_popped_after_command(app, runner):
    popped = []

    @app.teardown_appcontext
    def teardown(exc):
        popped.append(True)

    @app.cli.command()
    def cmd():
        click.echo(current_app.name)

    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["cmd"])
    assert result.exit_code == 0, result.output
    assert popped
    assert not current_app


def test_app_option(test_apps, runner):
    from flask.cli import cli

    result = runner.invoke(cli, ["--app", "cliapp.app:testapp", "routes"])
    assert result.exit_code == 0, result.output
    assert "static" in result.output

    result = runner.invoke(cli, ["-A", "cliapp.app:testapp", "--help"])
    assert result.exit_code == 0, result.output


def test_app_option_overrides_env(test_apps, runner, monkeypatch):
    @click.command()
    @with_appcontext
    def name():
        click.echo(current_app.name)

    from flask.cli import cli as flask_cli

    group = FlaskGroup(name="flask")
    group.add_command(name)
    monkeypatch.setenv("FLASK_APP", "cliapp.importerrorapp")
    result = runner.invoke(group, ["--app", "cliapp.app:testapp", "name"])
    assert result.exit_code == 0, result.output
    assert result.output == "testapp\n"
    assert flask_cli is not group


def test_app_from_env(test_apps, runner, monkeypatch):
    @click.command()
    @with_appcontext
    def name():
        click.echo(current_app.name)

    group = FlaskGroup(name="flask")
    group.add_command(name)
    monkeypatch.setenv("FLASK_APP", "cliapp.app:testapp")
    result = runner.invoke(group, ["name"])
    assert result.exit_code == 0, result.output
    assert result.output == "testapp\n"


@pytest.mark.parametrize(
    ("args", "env", "expect"),
    [
        (["--debug"], None, True),
        (["--no-debug"], "1", False),
        ([], "1", True),
        ([], None, False),
    ],
)
def test_debug_option(runner, monkeypatch, args, env, expect):
    if env is not None:
        monkeypatch.setenv("FLASK_DEBUG", env)
    else:
        monkeypatch.delenv("FLASK_DEBUG", raising=False)

    seen = []

    def create_app():
        # the debug flag is available while the factory runs
        seen.append(os.environ.get("FLASK_DEBUG"))
        return Flask("debugapp")

    cli = FlaskGroup(create_app=create_app)

    @cli.command()
    def show():
        click.echo(current_app.debug)

    result = runner.invoke(cli, [*args, "show"])
    assert result.exit_code == 0, result.output
    assert result.output == f"{expect}\n"

    if args:
        assert seen == ["1" if expect else "0"]


@need_dotenv
def test_env_file_option(monkeypatch, runner, tmp_path):
    for item in ("FLASK_TEST_VALUE", "FLASK_TEST_OTHER"):
        monkeypatch._setitem.append((os.environ, item, notset))

    monkeypatch.chdir(tmp_path)
    env_file = tmp_path / "custom.env"
    env_file.write_text("FLASK_TEST_VALUE=from-file\nFLASK_TEST_OTHER=other\n")
    seen = []

    def create_app():
        seen.append(os.environ.get("FLASK_TEST_VALUE"))
        return Flask("envapp")

    cli = FlaskGroup(create_app=create_app)

    @cli.command()
    def show():
        click.echo(os.environ["FLASK_TEST_OTHER"])

    result = runner.invoke(cli, ["--env-file", str(env_file), "show"])
    assert result.exit_code == 0, result.output
    assert result.output == "other\n"
    # loaded before the app was created
    assert seen == ["from-file"]


@need_dotenv
def test_env_file_option_complements_default_files(monkeypatch, runner):
    for item in ("FOO", "BAR", "SPAM", "HAM", "EGGS", "FLASK_TEST_EXTRA"):
        monkeypatch._setitem.append((os.environ, item, notset))

    monkeypatch.chdir(test_path)
    env_file = os.path.join(test_path, "extra.env")

    with open(env_file, "w") as f:
        f.write("FLASK_TEST_EXTRA=extra\n")

    try:
        cli = FlaskGroup(create_app=lambda: Flask("envapp"))

        @cli.command()
        def show():
            click.echo(f"{os.environ['FOO']} {os.environ['FLASK_TEST_EXTRA']}")

        result = runner.invoke(cli, ["-e", env_file, "show"])
    finally:
        os.remove(env_file)

    assert result.exit_code == 0, result.output
    assert result.output == "env extra\n"


def test_env_file_option_requires_existing_file(runner, tmp_path):
    cli = FlaskGroup(create_app=lambda: Flask("envapp"))
    result = runner.invoke(cli, ["--env-file", str(tmp_path / "missing.env"), "routes"])
    assert result.exit_code == 2
    assert "env-file" in result.output


def test_env_file_option_requires_dotenv(monkeypatch, runner, tmp_path):
    monkeypatch.setattr("flask.cli.dotenv", None, raising=False)
    env_file = tmp_path / "custom.env"
    env_file.write_text("A=1\n")
    cli = FlaskGroup(create_app=lambda: Flask("envapp"))
    result = runner.invoke(cli, ["--env-file", str(env_file), "routes"])
    assert result.exit_code == 2
    assert "python-dotenv must be installed" in result.output


def test_no_app_error_mentions_app_option(runner, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from flask.cli import cli

    runner = CliRunner(mix_stderr=False)
    result = runner.invoke(cli, ["missing"])
    assert "--app" in result.stderr


def test_shell_banner_no_env(app, runner, monkeypatch):
    banners = []
    monkeypatch.setattr("code.interact", lambda banner, local: banners.append(banner))
    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["shell"])
    assert result.exit_code == 0, result.output
    assert "App: flask_test\n" in banners[0]
    assert "Environment" not in banners[0]
