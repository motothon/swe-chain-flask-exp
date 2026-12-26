# This file was part of Flask-CLI and was modified under the terms of
# its Revised BSD License. Copyright © 2015 CERN.
import os
import ssl
import subprocess
import sys
import types
from functools import partial
from unittest.mock import patch

import click
import pytest
from _pytest.monkeypatch import notset
from click.testing import CliRunner

import flask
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
from flask.cli import with_appcontext

try:
    import dotenv
except ImportError:
    dotenv = None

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
        def create_app(foo):
            return Flask("appname")

    # A required argument is no longer filled in with the script info.
    with pytest.raises(NoAppException) as excinfo:
        find_best_app(Module)

    assert isinstance(excinfo.value.__cause__, TypeError)

    received = []

    class Module:
        @staticmethod
        def create_app(foo=None, script_info=None):
            received.append((foo, script_info))
            return Flask("appname")

    app = find_best_app(Module)
    assert isinstance(app, Flask)
    assert app.name == "appname"
    # The factory is called without arguments, defaults are kept.
    assert received == [(None, None)]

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
        def create_app():
            raise TypeError("bad bad factory!")

    pytest.raises(TypeError, find_best_app, Module)

    class Module:
        @staticmethod
        def create_app(foo, bar):
            return Flask("appname2")

    with pytest.raises(NoAppException) as excinfo:
        find_best_app(Module)

    assert isinstance(excinfo.value.__cause__, TypeError)


def test_find_best_app_factory_kwargs(test_apps):
    received = []

    class Module:
        @staticmethod
        def create_app(**kwargs):
            received.append(kwargs)
            return Flask("appname")

    assert find_best_app(Module).name == "appname"

    class Module:
        @staticmethod
        def create_app(*args):
            received.append(args)
            return Flask("appname")

    assert find_best_app(Module).name == "appname"
    assert received == [{}, ()]


def test_locate_app_factory_kwargs(test_apps):
    module = types.ModuleType("kwargs_factory")
    received = []

    def create_app(**kwargs):
        received.append(kwargs)
        return Flask("appname")

    module.create_app = create_app
    sys.modules["kwargs_factory"] = module

    try:
        assert locate_app("kwargs_factory", "create_app").name == "appname"
        assert locate_app("kwargs_factory", "create_app(a=1)").name == "appname"
    finally:
        del sys.modules["kwargs_factory"]

    assert received == [{}, {"a": 1}]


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

    with pytest.raises(NoAppException) as excinfo:
        locate_app(iname, aname)

    # The lookup failure is reported on its own, not as an error raised
    # "during handling of" an internal exception.
    exc = excinfo.value
    assert exc.__context__ is None or exc.__suppress_context__ or exc.__cause__


def test_locate_app_suppress_raise(test_apps):
    app = locate_app("notanapp.py", None, raise_if_not_found=False)
    assert app is None

    # only direct import error is suppressed
    with pytest.raises(NoAppException):
        locate_app("cliapp.importerrorapp", None, raise_if_not_found=False)


def test_locate_app_inner_import_error_shows_traceback(test_apps):

    with pytest.raises(NoAppException) as excinfo:
        locate_app("cliapp.missingimportapp", None)

    message = str(excinfo.value)
    assert "While importing 'cliapp.missingimportapp'" in message
    assert "Traceback" in message
    assert "flask_missing_dependency_xyz" in message


def test_locate_app_missing_module_has_no_traceback(test_apps):

    with pytest.raises(NoAppException) as excinfo:
        locate_app("cliapp.notamodule", None)

    message = str(excinfo.value)
    assert "Could not import 'cliapp.notamodule'." in message
    assert "Traceback" not in message


def test_get_version(test_apps, capsys, monkeypatch):
    from importlib.metadata import version
    from platform import python_version

    import werkzeug

    # Werkzeug 2.3.7 deprecates werkzeug.__version__; read installed metadata.
    monkeypatch.delattr(werkzeug, "__version__", raising=False)

    class MockCtx:
        resilient_parsing = False
        color = None

        def exit(self):
            return

    ctx = MockCtx()
    get_version(ctx, None, "test")
    out, err = capsys.readouterr()
    assert f"Python {python_version()}" in out
    assert f"Flask {version('flask')}" in out
    assert f"Werkzeug {version('werkzeug')}" in out


def test_get_version_without_metadata(capsys, monkeypatch):
    from importlib import metadata

    def missing(name):
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", missing)

    class MockCtx:
        resilient_parsing = False
        color = None

        def exit(self):
            return

    get_version(MockCtx(), None, "test")
    out, err = capsys.readouterr()
    assert f"Flask {flask.__version__}" in out
    assert "Werkzeug unknown" in out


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

    def test_no_domain_output_unchanged(self, invoke):
        result = invoke(["routes"])
        assert result.output.splitlines() == [
            "Endpoint      Methods    Rule",
            "------------  ---------  -------------------------",
            "aaa_post      POST       /zzz_post",
            "static        GET        /static/<path:filename>",
            "yyy_get_post  GET, POST  /get_post/<int:x>/<int:y>",
        ]
        assert "Subdomain" not in result.output
        assert "Host" not in result.output

    def test_subdomain(self, runner):
        app = Flask(__name__, static_folder=None)
        app.add_url_rule("/a", subdomain="a", endpoint="a")
        app.add_url_rule("/b", subdomain="b", endpoint="b")
        cli = FlaskGroup(create_app=lambda: app)
        result = runner.invoke(cli, ["routes"])
        assert result.exit_code == 0
        lines = result.output.splitlines()
        assert lines[0].split() == ["Endpoint", "Methods", "Subdomain", "Rule"]
        assert lines[2].split() == ["a", "GET", "a", "/a"]
        assert lines[3].split() == ["b", "GET", "b", "/b"]

    def test_host(self, runner):
        app = Flask(__name__, static_folder=None, host_matching=True)
        app.add_url_rule("/a", host="a.test", endpoint="a")
        app.add_url_rule("/b", host="b.test", endpoint="b")
        cli = FlaskGroup(create_app=lambda: app)
        result = runner.invoke(cli, ["routes"])
        assert result.exit_code == 0
        lines = result.output.splitlines()
        assert lines[0].split() == ["Endpoint", "Methods", "Host", "Rule"]
        assert lines[2].split() == ["a", "GET", "a.test", "/a"]
        assert lines[3].split() == ["b", "GET", "b.test", "/b"]

    def test_mixed_and_sort_domain(self, runner):
        app = Flask(__name__, static_folder=None)
        app.add_url_rule("/z", subdomain="zz", endpoint="a_zz")
        app.add_url_rule("/plain", endpoint="b_plain")
        app.add_url_rule("/y", subdomain="aa", endpoint="c_aa")
        cli = FlaskGroup(create_app=lambda: app)

        lines = runner.invoke(cli, ["routes"]).output.splitlines()
        assert lines[0].split() == ["Endpoint", "Methods", "Subdomain", "Rule"]
        # A rule without a subdomain has an empty cell, the rule column
        # stays aligned with the header.
        rule_col = lines[0].index("Rule")
        plain = lines[3]
        assert plain.split() == ["b_plain", "GET", "/plain"]
        assert plain.index("/plain") == rule_col

        result = runner.invoke(cli, ["routes", "--sort", "domain"])
        assert result.exit_code == 0
        assert [line.split()[0] for line in result.output.splitlines()[2:]] == [
            "b_plain",
            "c_aa",
            "a_zz",
        ]

    def test_sort_domain_without_domains(self, invoke):
        result = invoke(["routes", "-s", "domain"])
        assert result.exit_code == 0
        assert "Subdomain" not in result.output
        self.expect_order(
            ["aaa_post", "yyy_get_post", "static"],
            invoke(["routes", "-s", "domain"]).output,
        )


need_dotenv = pytest.mark.skipif(dotenv is None, reason="dotenv is not installed")


@pytest.fixture
def dotenv_dir(tmp_path):
    """A directory with the ``.env`` and ``.flaskenv`` files the dotenv
    tests load. They are generated because ``.gitignore`` excludes both
    names, so checked-in copies are easily lost.
    """
    (tmp_path / ".env").write_text("FOO=env\nSPAM=1\nEGGS=2\nHAM=火腿\n", "utf-8")
    (tmp_path / ".flaskenv").write_text("FOO=flaskenv\nBAR=bar\nEGGS=0\n", "utf-8")
    return str(tmp_path)


@need_dotenv
def test_load_dotenv(monkeypatch, dotenv_dir):
    # can't use monkeypatch.delitem since the keys don't exist yet
    for item in ("FOO", "BAR", "SPAM", "HAM"):
        monkeypatch._setitem.append((os.environ, item, notset))

    monkeypatch.setenv("EGGS", "3")
    monkeypatch.chdir(dotenv_dir)
    assert load_dotenv()
    assert os.getcwd() == dotenv_dir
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
def test_dotenv_path(monkeypatch, dotenv_dir):
    for item in ("FOO", "BAR", "EGGS"):
        monkeypatch._setitem.append((os.environ, item, notset))

    cwd = os.getcwd()
    load_dotenv(os.path.join(dotenv_dir, ".flaskenv"))
    assert os.getcwd() == cwd
    assert "FOO" in os.environ


def test_dotenv_optional(monkeypatch):
    monkeypatch.setitem(sys.modules, "dotenv", None)
    monkeypatch.chdir(test_path)
    load_dotenv()
    assert "FOO" not in os.environ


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


def test_run_cert_no_ssl(monkeypatch):
    monkeypatch.setitem(sys.modules, "ssl", None)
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


def test_main_runs_without_warning():
    with patch("flask.cli.cli") as cli:
        cli_main()

    cli.main.assert_called_once()


def test_run_exclude_patterns(monkeypatch):
    import werkzeug.serving

    received = {}

    def run_simple_mock(*args, **kwargs):
        received.update(kwargs)

    monkeypatch.setattr(werkzeug.serving, "run_simple", run_simple_mock)
    cli = FlaskGroup(create_app=lambda: Flask("excluded"))
    runner = CliRunner()

    result = runner.invoke(cli, ["run"])
    assert result.exit_code == 0, result.output
    assert received["exclude_patterns"] is None

    patterns = os.pathsep.join(["*.log", os.path.join("tmp", "*")])
    result = runner.invoke(cli, ["run", "--exclude-patterns", patterns])
    assert result.exit_code == 0, result.output
    assert received["exclude_patterns"] == ["*.log", os.path.join("tmp", "*")]


def test_plugin_command_discovered(monkeypatch, tmp_path):
    """A command registered under the ``flask.commands`` entry point
    group of an installed distribution is listed and can be invoked,
    even when setuptools (``pkg_resources``) is not installed.
    """
    (tmp_path / "flask_plugin_mod.py").write_text(
        "import click\n"
        "\n"
        "@click.command()\n"
        "def cli():\n"
        "    click.echo('plugin ran')\n"
    )
    dist = tmp_path / "flask_plugin_test-1.0.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: flask-plugin-test\nVersion: 1.0\n"
    )
    (dist / "entry_points.txt").write_text(
        "[flask.commands]\nplugin-cmd = flask_plugin_mod:cli\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "flask_plugin_mod", raising=False)
    monkeypatch.setitem(sys.modules, "pkg_resources", None)

    cli = FlaskGroup(create_app=lambda: Flask("plugins"))
    runner = CliRunner()

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "plugin-cmd" in result.output

    result = runner.invoke(cli, ["plugin-cmd"])
    assert result.exit_code == 0, result.output
    assert "plugin ran" in result.output


def _run_python(code):
    src = os.path.dirname(os.path.dirname(flask.__file__))
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([src, env.get("PYTHONPATH", "")])
    subprocess.run([sys.executable, "-c", code], check=True, env=env)


def test_optional_cli_dependencies_loaded_lazily():
    """Importing the CLI and running a command that doesn't use dotenv,
    TLS, or plugins works when those optional modules are unavailable.
    """
    code = """
import sys
for name in ("dotenv", "ssl", "cryptography", "importlib_metadata"):
    sys.modules[name] = None

import click
from click.testing import CliRunner
from flask import Flask
from flask.cli import FlaskGroup, ScriptInfo, run_command

app = Flask("lazy")
cli = FlaskGroup(create_app=lambda: app, load_dotenv=False)

@cli.command()
def hello():
    click.echo("hello")

result = CliRunner().invoke(cli, ["hello"], obj=ScriptInfo(create_app=lambda: app))
assert result.exit_code == 0, result.output
assert "hello" in result.output
run_command.make_context("run", [])
"""
    _run_python(code)


@need_dotenv
def test_import_cli_does_not_load_dotenv():
    _run_python("import sys, flask.cli; assert 'dotenv' not in sys.modules")


def test_dotenv_optional_tip_with_env_file(monkeypatch, tmp_path, capsys):
    monkeypatch.setitem(sys.modules, "dotenv", None)
    (tmp_path / ".env").write_text("FOO=bar\n")
    monkeypatch.chdir(tmp_path)
    assert load_dotenv() is False
    assert "pip install python-dotenv" in capsys.readouterr().err
    assert "FOO" not in os.environ


def test_flaskgroup_nested(runner):
    """A FlaskGroup added to a plain Click group still creates the app
    and runs app commands inside its app context.
    """
    app = Flask("nested")
    cli = click.Group("cli")
    flask_group = FlaskGroup(name="flask", create_app=lambda: app)
    cli.add_command(flask_group)

    @flask_group.command()
    def show():
        click.echo(current_app.name)
        click.echo(os.environ.get("FLASK_RUN_FROM_CLI"))

    result = runner.invoke(cli, ["flask", "show"])
    assert result.exit_code == 0, result.output
    assert result.output == "nested\ntrue\n"


def test_app_cli_has_app_context(runner):
    """The app context is active while parameter callbacks run, and it
    is the context of the app the command was loaded from.
    """
    app = Flask("callbacks")
    seen = []

    def _param_cb(ctx, param, value):
        seen.append(current_app._get_current_object())
        return value

    @app.cli.command()
    @click.argument("value", callback=_param_cb)
    def check(value):
        loaded = click.get_current_context().ensure_object(ScriptInfo).load_app()
        click.echo(current_app._get_current_object() is loaded)

    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["check", "x"])
    assert result.exit_code == 0, result.output
    assert result.output == "True\n"
    assert seen == [app]


def test_with_appcontext_reuses_active_context(runner):
    """``with_appcontext`` doesn't push a second context when the group
    already pushed one for the same app.
    """
    app = Flask("once")
    pushed = []

    @app.teardown_appcontext
    def count(exc):
        pushed.append(exc)

    @app.cli.command()
    def cmd():
        click.echo(current_app.name)

    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["cmd"])
    assert result.exit_code == 0, result.output
    assert result.output == "once\n"
    assert pushed == [None]


def test_app_option(test_apps, runner):
    from flask.cli import cli

    result = runner.invoke(cli, ["--app", "cliapp.app:testapp", "routes"])
    assert result.exit_code == 0, result.output
    assert "static" in result.output

    result = runner.invoke(cli, ["-A", "cliapp.app:testapp", "shell", "--help"])
    assert result.exit_code == 0, result.output


def test_app_option_reports_missing_app(test_apps):
    from flask.cli import cli

    runner = CliRunner(mix_stderr=False)
    result = runner.invoke(cli, ["--app", "cliapp.app:missing", "missing-cmd"])
    assert result.exit_code == 2
    assert "Failed to find attribute 'missing'" in result.stderr


@pytest.mark.parametrize(
    ("args", "environ", "expect"),
    [
        (["--debug"], None, "True"),
        (["--no-debug"], "1", "False"),
        ([], "1", "True"),
        ([], None, "False"),
    ],
)
def test_debug_option(runner, monkeypatch, args, environ, expect):
    if environ is not None:
        monkeypatch.setenv("FLASK_DEBUG", environ)

    cli = FlaskGroup(create_app=lambda: Flask("debug"))

    @cli.command()
    def show():
        click.echo(current_app.debug)

    result = runner.invoke(cli, [*args, "show"])
    assert result.exit_code == 0, result.output
    assert result.output == f"{expect}\n"


@need_dotenv
def test_env_file_option(test_apps, runner, monkeypatch, tmp_path):
    """The env file is loaded before the app is located, so it can name
    the app to load.
    """
    monkeypatch.delenv("FROM_ENV_FILE", raising=False)
    env_file = tmp_path / "custom.env"
    env_file.write_text("FLASK_APP=cliapp.app:testapp\nFROM_ENV_FILE=yes\n")
    cli = FlaskGroup()

    @cli.command()
    def show():
        click.echo(f"{current_app.name} {os.environ['FROM_ENV_FILE']}")

    result = runner.invoke(cli, ["--env-file", str(env_file), "show"])
    assert result.exit_code == 0, result.output
    assert result.output == "testapp yes\n"

    result = runner.invoke(cli, ["-e", str(tmp_path / "missing.env"), "show"])
    assert result.exit_code == 2
    assert "does not exist" in result.output


@need_dotenv
def test_env_file_from_environ_lists_app_commands(test_apps, monkeypatch, tmp_path):
    """With no arguments, help lists the commands of the app named in the
    env file given by ``FLASK_ENV_FILE``.
    """
    (tmp_path / "envfile_app.py").write_text(
        "from flask import Flask\n"
        "app = Flask('envfileapp')\n"
        "@app.cli.command('from-app')\n"
        "def from_app():\n"
        "    pass\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    env_file = tmp_path / "custom.env"
    env_file.write_text("FLASK_APP=envfile_app\n")
    monkeypatch.setenv("FLASK_ENV_FILE", str(env_file))
    runner = CliRunner(mix_stderr=False)
    result = runner.invoke(FlaskGroup(), [])
    assert result.exit_code == 0, result.stderr
    assert "from-app" in result.stdout
    assert result.stderr == ""


def test_env_file_requires_dotenv(runner, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "dotenv", None)
    env_file = tmp_path / "custom.env"
    env_file.write_text("FOO=bar\n")
    cli = FlaskGroup(create_app=lambda: Flask("nodotenv"))
    result = runner.invoke(cli, ["--env-file", str(env_file), "routes"])
    assert result.exit_code == 2
    assert "python-dotenv must be installed to load an env file" in result.output


@pytest.fixture
def run_simple_calls(monkeypatch):
    import werkzeug.serving

    calls = []

    def run_simple_mock(*args, **kwargs):
        # Click 7's CliRunner doesn't flush its stderr wrapper.
        sys.stderr.flush()
        calls.append((args, kwargs))

    monkeypatch.setattr(werkzeug.serving, "run_simple", run_simple_mock)
    return calls


def test_run_has_no_loading_toggle(runner, run_simple_calls):
    cli = FlaskGroup(create_app=lambda: Flask("toggle"))

    for flag in ("--eager-loading", "--lazy-loading"):
        result = runner.invoke(cli, ["run", flag])
        assert result.exit_code == 2
        assert "no such option" in result.output.lower()

    assert run_simple_calls == []


def test_run_loads_app_at_startup(runner, run_simple_calls):
    app = Flask("eager")
    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["run"])
    assert result.exit_code == 0, result.output
    (args, kwargs), = run_simple_calls
    assert args[2] is app


def test_run_startup_error_fails_command(runner, run_simple_calls):
    def create_app():
        raise ValueError("broken factory")

    cli = FlaskGroup(create_app=create_app)
    result = runner.invoke(cli, ["run"])
    assert result.exit_code == 1
    assert isinstance(result.exception, ValueError)
    assert run_simple_calls == []


def test_run_reload_error_keeps_server(runner, run_simple_calls, monkeypatch):
    """In the reloader process, a load error is printed and raised when
    the server handles a request, instead of stopping the reloader.
    """
    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")

    def create_app():
        raise ValueError("broken factory")

    cli = FlaskGroup(create_app=create_app)
    runner = CliRunner(mix_stderr=False)
    result = runner.invoke(cli, ["run"])
    assert result.exit_code == 0, result.stderr
    assert "ValueError: broken factory" in result.stderr
    (args, kwargs), = run_simple_calls

    with pytest.raises(ValueError, match="broken factory"):
        args[2]({}, lambda *a: None)


@pytest.mark.parametrize(
    ("args", "debug_line"), [([], "off"), (["--debug"], "on")]
)
def test_run_banner(test_apps, runner, run_simple_calls, args, debug_line):
    from flask.cli import cli

    result = runner.invoke(cli, [*args, "--app", "cliapp.app:testapp", "run"])
    assert result.exit_code == 0, result.output
    assert " * Serving Flask app 'cliapp.app:testapp'" in result.output
    assert f" * Debug mode: {debug_line}" in result.output
    # Werkzeug's run_simple shows the development server warning itself.
    assert "development server" not in result.output
    assert "Environment:" not in result.output
    assert "lazy loading" not in result.output


def test_run_banner_hidden_in_reloader(runner, run_simple_calls, monkeypatch):
    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    cli = FlaskGroup(create_app=lambda: Flask("reloaded"))
    result = runner.invoke(cli, ["run"])
    assert result.exit_code == 0, result.output
    assert result.output == ""


def test_help_does_not_leak_app_context(runner):
    """Help exits while parsing, after app commands were looked up. The
    app context pushed for that lookup is popped again.
    """
    app = Flask("helpapp")

    @app.cli.command()
    def cmd():
        pass

    cli = FlaskGroup(create_app=lambda: app)

    for args in (["--help"], []):
        result = runner.invoke(cli, args)
        assert result.exit_code == 0, result.output
        assert "cmd" in result.output
        assert not current_app


def test_shell_banner(runner, monkeypatch):
    import code

    banners = []
    monkeypatch.setattr(code, "interact", lambda banner, local: banners.append(banner))
    monkeypatch.setattr(sys, "__interactivehook__", None, raising=False)
    app = Flask("shellapp")
    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["shell"])
    assert result.exit_code == 0, result.output
    (banner,) = banners
    assert banner.splitlines()[1:] == [
        "App: shellapp",
        f"Instance: {app.instance_path}",
    ]


@pytest.mark.parametrize(
    ("args", "debug"),
    [([], False), (["--debug"], True), (["--no-debug"], False)],
)
def test_run_debug_option(runner, run_simple_calls, monkeypatch, args, debug):
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    cli = FlaskGroup(create_app=lambda: Flask("rundebug"))
    result = runner.invoke(cli, ["run", *args])
    assert result.exit_code == 0, result.output
    assert f" * Debug mode: {'on' if debug else 'off'}" in result.output
    (args_, kwargs), = run_simple_calls
    assert kwargs["use_reloader"] is debug
    assert kwargs["use_debugger"] is debug


def test_run_help_lists_debug(runner):
    result = runner.invoke(FlaskGroup(create_app=lambda: Flask("h")), ["run", "--help"])
    assert result.exit_code == 0
    assert "--debug / --no-debug" in result.output
