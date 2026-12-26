# This file was part of Flask-CLI and was modified under the terms of
# its Revised BSD License. Copyright © 2015 CERN.
import os
import ssl
import sys
import types
import warnings
from functools import partial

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
        def create_app(foo):
            return Flask("appname")

    # A factory with a required argument is not called with script info.
    pytest.raises(NoAppException, find_best_app, Module)

    class Module:
        @staticmethod
        def create_app(foo=None, script_info=None):
            assert script_info is None
            return Flask("appname")

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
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
        def create_app():
            raise TypeError("bad bad factory!")

    pytest.raises(TypeError, find_best_app, Module)

    class Module:
        @staticmethod
        def create_app(**kwargs):
            assert kwargs == {}
            return Flask("appname")

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        app = find_best_app(Module)

    assert isinstance(app, Flask)
    assert app.name == "appname"

    class Module:
        @staticmethod
        def create_app(*args):
            assert args == ()
            return Flask("appname")

    assert find_best_app(Module).name == "appname"

    class Module:
        @staticmethod
        def create_app(*, foo):
            return Flask("appname")

    # A required keyword-only parameter can't be satisfied.
    pytest.raises(NoAppException, find_best_app, Module)

    class Module:
        @staticmethod
        def create_app(script_info):
            return Flask("appname")

    # The factory is never passed script info implicitly.
    pytest.raises(NoAppException, find_best_app, Module)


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

    # Internal lookup errors are not chained onto the NoAppException.
    exc = exc_info.value
    assert exc.__cause__ is None
    assert exc.__context__ is None or exc.__suppress_context__


def test_locate_app_suppress_raise(test_apps):
    app = locate_app("notanapp.py", None, raise_if_not_found=False)
    assert app is None

    # only direct import error is suppressed
    with pytest.raises(NoAppException):
        locate_app("cliapp.importerrorapp", None, raise_if_not_found=False)


def test_get_version(test_apps, capsys):
    from importlib.metadata import version
    from platform import python_version

    flask_version = version("flask")
    werkzeug_version = version("werkzeug")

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

    def test_no_domain_column_without_domains(self, invoke):
        output = invoke(["routes"]).output
        assert output.splitlines()[0].split() == ["Endpoint", "Methods", "Rule"]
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


try:
    import dotenv
except ImportError:
    dotenv = None

need_dotenv = pytest.mark.skipif(dotenv is None, reason="dotenv is not installed")


def test_cli_import_does_not_load_optional_modules(tmp_path):
    """Importing flask.cli must not import dotenv or ssl up front."""
    import subprocess

    code = (
        "import sys\n"
        "sys.modules['dotenv'] = None\n"
        "sys.modules['ssl'] = None\n"
        "import flask.cli\n"
        "assert not hasattr(flask.cli, 'dotenv')\n"
        "assert not hasattr(flask.cli, 'ssl')\n"
        "assert flask.cli.load_dotenv() is False\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=str(tmp_path), capture_output=True
    )
    assert result.returncode == 0, result.stderr.decode()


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


def test_dotenv_optional(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "dotenv", None)
    monkeypatch.chdir(test_path)
    assert load_dotenv() is False
    assert "FOO" not in os.environ
    assert "pip install python-dotenv" in capsys.readouterr().err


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

    # no --key with SSLContext, key specified first
    with pytest.raises(click.BadParameter):
        run_command.make_context("run", ["--key", __file__, "--cert", "ssl_context"])


def test_run_cert_no_ssl(monkeypatch):
    monkeypatch.setitem(sys.modules, "ssl", None)
    with pytest.raises(click.BadParameter, match="SSL support"):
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


def test_locate_app_import_error_shows_traceback(test_apps):

    with pytest.raises(NoAppException) as exc_info:
        locate_app("cliapp.importerrorapp", None)

    message = exc_info.value.format_message()
    assert "While importing 'cliapp.importerrorapp'" in message
    assert "Traceback (most recent call last)" in message
    assert "importerrorapp.py" in message
    assert "raise ImportError()" in message


def test_locate_app_nested_import_error_shows_traceback(tmp_path, monkeypatch):
    (tmp_path / "flask_dep_broken.py").write_text("import flask_missing_dep_xyz\n")
    (tmp_path / "flask_app_with_broken_dep.py").write_text(
        "import flask\nimport flask_dep_broken\napp = flask.Flask(__name__)\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    with pytest.raises(NoAppException) as exc_info:
        locate_app("flask_app_with_broken_dep", None)

    message = exc_info.value.format_message()
    assert "an ImportError was raised" in message
    assert "flask_dep_broken.py" in message
    assert "flask_missing_dep_xyz" in message

    for name in ("flask_dep_broken", "flask_app_with_broken_dep"):
        sys.modules.pop(name, None)


def test_locate_app_missing_module_is_not_traceback(test_apps):

    with pytest.raises(NoAppException) as exc_info:
        locate_app("flask_module_does_not_exist_xyz", None)

    message = exc_info.value.format_message()
    assert message == "Could not import 'flask_module_does_not_exist_xyz'."

    with pytest.raises(NoAppException) as exc_info:
        locate_app("cliapp.does_not_exist_xyz", None)

    assert "Could not import" in exc_info.value.format_message()
    assert "Traceback" not in exc_info.value.format_message()


def test_cli_shows_import_error_traceback(test_apps, runner):
    cli = FlaskGroup(create_app=None)
    result = runner.invoke(
        cli, ["--help"], env={"FLASK_APP": "cliapp.importerrorapp"}
    )
    assert "Traceback" in result.output
    assert "importerrorapp.py" in result.output


def _capture_run_simple(monkeypatch):
    import werkzeug.serving

    calls = []
    monkeypatch.setattr(
        werkzeug.serving, "run_simple", lambda *a, **kw: calls.append((a, kw))
    )
    return calls


def test_run_exclude_patterns(monkeypatch, runner):
    calls = _capture_run_simple(monkeypatch)
    obj = ScriptInfo(create_app=lambda: Flask("testapp"))
    patterns = os.pathsep.join(["*.log", "*/node_modules/*"])

    result = runner.invoke(
        run_command, ["--exclude-patterns", patterns], obj=obj
    )

    assert result.exit_code == 0, result.output
    assert calls[0][1]["exclude_patterns"] == ["*.log", "*/node_modules/*"]


def test_run_exclude_patterns_default(monkeypatch, runner):
    calls = _capture_run_simple(monkeypatch)
    obj = ScriptInfo(create_app=lambda: Flask("testapp"))

    result = runner.invoke(run_command, [], obj=obj)

    assert result.exit_code == 0, result.output
    assert calls[0][1]["exclude_patterns"] is None
    assert calls[0][1]["extra_files"] is None


def test_run_exclude_patterns_from_env(monkeypatch, runner):
    calls = _capture_run_simple(monkeypatch)
    obj = ScriptInfo(create_app=lambda: Flask("testapp"))

    result = runner.invoke(
        run_command,
        [],
        obj=obj,
        auto_envvar_prefix="FLASK_RUN",
        env={"FLASK_RUN_EXCLUDE_PATTERNS": "*.tmp"},
    )

    assert result.exit_code == 0, result.output
    assert calls[0][1]["exclude_patterns"] == ["*.tmp"]


@pytest.mark.parametrize(
    ("args", "env", "expect"),
    [
        ([], {}, False),
        (["--debug"], {}, True),
        (["--no-debug"], {"FLASK_DEBUG": "1"}, False),
        ([], {"FLASK_DEBUG": "1"}, True),
    ],
)
def test_run_debug_option(monkeypatch, runner, args, env, expect):
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    calls = _capture_run_simple(monkeypatch)
    loaded = []

    def create_app():
        app = Flask("testapp")
        loaded.append(app)
        return app

    result = runner.invoke(
        run_command, args, obj=ScriptInfo(create_app=create_app), env=env
    )
    assert result.exit_code == 0, result.output
    assert f" * Debug mode: {'on' if expect else 'off'}" in result.output
    assert loaded[0].debug is expect
    assert calls[0][1]["use_reloader"] is expect
    assert calls[0][1]["use_debugger"] is expect


def test_run_debug_option_in_help(runner):
    result = runner.invoke(run_command, ["--help"])
    assert result.exit_code == 0
    assert "--debug / --no-debug" in result.output


def test_run_debug_via_flask_group(monkeypatch, runner):
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    calls = _capture_run_simple(monkeypatch)
    cli = FlaskGroup(create_app=lambda: Flask("testapp"))
    result = runner.invoke(cli, ["run", "--debug"])
    assert result.exit_code == 0, result.output
    assert calls[0][1]["use_debugger"] is True


def test_run_no_loading_mode_option(monkeypatch, runner):
    calls = _capture_run_simple(monkeypatch)
    obj = ScriptInfo(create_app=lambda: Flask("testapp"))

    for option in ("--eager-loading", "--lazy-loading"):
        result = runner.invoke(run_command, [option], obj=obj)
        assert result.exit_code == 2
        assert "no such option" in result.output

    assert calls == []


def test_run_loads_app_at_startup(monkeypatch, runner):
    calls = _capture_run_simple(monkeypatch)
    loaded = []

    def create_app():
        app = Flask("testapp")
        loaded.append(app)
        return app

    result = runner.invoke(run_command, [], obj=ScriptInfo(create_app=create_app))
    assert result.exit_code == 0, result.output
    # The real app is passed to the server, not a lazy dispatcher.
    assert len(loaded) == 1
    assert calls[0][0][2] is loaded[0]


def test_run_load_error_fails_at_startup(monkeypatch, runner):
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    calls = _capture_run_simple(monkeypatch)

    def create_app():
        raise ZeroDivisionError("startup")

    result = runner.invoke(run_command, [], obj=ScriptInfo(create_app=create_app))
    assert result.exit_code == 1
    assert isinstance(result.exception, ZeroDivisionError)
    assert calls == []


def test_run_load_error_in_reloader_keeps_serving(monkeypatch, runner, capsys):
    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    calls = _capture_run_simple(monkeypatch)

    class AppLoadError(Exception):
        pass

    def create_app():
        raise AppLoadError("broken app")

    result = runner.invoke(run_command, [], obj=ScriptInfo(create_app=create_app))
    # The reloader is not terminated, the server still starts.
    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    app = calls[0][0][2]

    # The error is raised when the server calls the app, so the
    # debugger can show it.
    with pytest.raises(AppLoadError, match="broken app"):
        app({}, lambda *a: None)


@pytest.mark.parametrize("debug", [True, False])
def test_server_banner(monkeypatch, capsys, debug):
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    show_server_banner(debug, "hello")
    out = capsys.readouterr().out
    assert " * Serving Flask app 'hello'" in out
    assert f" * Debug mode: {'on' if debug else 'off'}" in out
    # Werkzeug shows the development server warning, Flask doesn't
    # duplicate it. There is no environment line.
    assert "WARNING: This is a development server." not in out
    assert "Environment" not in out
    assert "lazy loading" not in out


def test_shell_banner_does_not_show_env(runner, monkeypatch):
    import code

    banners = []
    monkeypatch.setattr(code, "interact", lambda banner, local: banners.append(banner))
    monkeypatch.setenv("FLASK_ENV", "development")
    app = Flask("testapp")
    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["shell"])
    assert result.exit_code == 0, result.output
    assert len(banners) == 1
    assert "App: testapp" in banners[0]
    assert "Environment" not in banners[0]
    assert "development" not in banners[0]


def test_server_banner_hidden_in_reloader(monkeypatch, capsys):
    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    show_server_banner(True, "hello")
    assert capsys.readouterr().out == ""


def test_app_run_ignored_from_cli(monkeypatch, capsys):
    import werkzeug.serving

    monkeypatch.setenv("FLASK_RUN_FROM_CLI", "true")
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    calls = []
    monkeypatch.setattr(werkzeug.serving, "run_simple", lambda *a, **kw: calls.append(a))
    Flask("testapp").run()
    assert calls == []
    assert "Ignoring a call to 'app.run()'" in capsys.readouterr().out


@pytest.fixture
def fake_plugin(tmp_path, monkeypatch):
    """Install a fake distribution that provides a ``flask.commands``
    entry point, discoverable through ``importlib.metadata``.
    """
    dist_info = tmp_path / "flask_fake_plugin-1.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: flask-fake-plugin\nVersion: 1.0\n"
    )
    (dist_info / "entry_points.txt").write_text(
        "[flask.commands]\nfake-plugin = flask_fake_plugin_mod:cmd\n"
    )
    (tmp_path / "flask_fake_plugin_mod.py").write_text(
        "import click\n\n"
        "@click.command()\n"
        "def cmd():\n"
        "    click.echo('fake plugin ran')\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    yield
    sys.modules.pop("flask_fake_plugin_mod", None)


def test_plugin_commands_without_setuptools(fake_plugin, monkeypatch, runner):
    # Simulate an environment without setuptools / pkg_resources.
    monkeypatch.setitem(sys.modules, "pkg_resources", None)
    cli = FlaskGroup(create_app=lambda: Flask("testapp"))

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "fake-plugin" in result.output

    result = runner.invoke(cli, ["fake-plugin"])
    assert result.exit_code == 0, result.output
    assert "fake plugin ran" in result.output


def test_plugin_commands_loaded_once(fake_plugin):
    import flask.cli

    cli = FlaskGroup(create_app=lambda: Flask("testapp"))
    ctx = click.Context(cli, obj=ScriptInfo(create_app=lambda: Flask("x")))
    assert cli.get_command(ctx, "fake-plugin") is not None
    commands = dict(cli.commands)
    cli._load_plugin_commands()
    assert cli.commands == commands
    assert "fake-plugin" in [ep.name for ep in flask.cli._iter_entry_points("flask.commands")]


def _read_pyproject():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    with open(os.path.join(root, "pyproject.toml"), encoding="utf-8") as f:
        return f.read()


def test_pyproject_dependency_floor():
    pyproject = _read_pyproject()
    assert '"Werkzeug>=2.3.7"' in pyproject
    assert '"Werkzeug>=2.3.3"' not in pyproject
    assert '"Jinja2>=3.1.2"' in pyproject
    assert '"itsdangerous>=2.1.2"' in pyproject
    assert '"click>=8.1.3"' in pyproject
    assert '"blinker>=1.6.2"' in pyproject
    assert 'requires-python = ">=3.8"' in pyproject


def test_no_legacy_setup_files():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    for path in ("", "examples/tutorial", "examples/javascript"):
        assert not os.path.exists(os.path.join(root, path, "setup.py"))
        assert not os.path.exists(os.path.join(root, path, "setup.cfg"))
        assert os.path.exists(os.path.join(root, path, "pyproject.toml"))


def test_build_backend_is_flit_core():
    pyproject = _read_pyproject()
    assert 'build-backend = "flit_core.buildapi"' in pyproject
    assert 'requires = ["flit_core<4"]' in pyproject
    assert "setuptools" not in pyproject


def test_main_does_not_warn_about_click(monkeypatch):
    import flask.cli

    monkeypatch.setattr(flask.cli.cli, "main", lambda *a, **kw: None)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        flask.cli.main()


def test_requires_importlib_metadata_only_before_310():
    pyproject = _read_pyproject()
    assert "\"importlib-metadata>=3.6.0; python_version < '3.10'\"" in pyproject


@pytest.mark.skipif(sys.version_info >= (3, 10), reason="backport not used")
@pytest.mark.parametrize("has_select", [True, False])
def test_iter_entry_points_backport_api(monkeypatch, has_select):
    import types

    import flask.cli

    ep = types.SimpleNamespace(name="ep")

    class SelectableEntryPoints:
        def select(self, group):
            return [ep] if group == "flask.commands" else []

    module = types.ModuleType("importlib_metadata")

    if has_select:
        # importlib_metadata >= 3.6 returns a selectable object.
        module.entry_points = lambda: SelectableEntryPoints()
    else:
        # older releases return a dict of group -> entry points.
        module.entry_points = lambda: {"flask.commands": [ep]}

    monkeypatch.setitem(sys.modules, "importlib_metadata", module)
    assert list(flask.cli._iter_entry_points("flask.commands")) == [ep]
    assert list(flask.cli._iter_entry_points("other")) == []


def test_app_option(test_apps, runner):
    from flask.cli import cli

    result = runner.invoke(cli, ["--app", "cliapp.factory:create_app", "routes"])
    assert result.exit_code == 0, result.output
    assert "static" in result.output

    # The short option works too.
    result = runner.invoke(cli, ["-A", "cliapp.app:testapp", "routes"])
    assert result.exit_code == 0, result.output


def test_app_option_precedence_over_env(test_apps, runner):
    @click.command()
    @with_appcontext
    def name():
        click.echo(current_app.name)

    cli = FlaskGroup(params=[], add_default_commands=False)
    cli.add_command(name)

    result = runner.invoke(
        cli,
        ["--app", "cliapp.factory:create_app", "name"],
        env={"FLASK_APP": "cliapp.app:testapp"},
    )
    assert result.exit_code == 0, result.output
    assert result.output == "app\n"

    # The env var is still used when the option isn't given.
    result = runner.invoke(cli, ["name"], env={"FLASK_APP": "cliapp.app:testapp"})
    assert result.exit_code == 0, result.output
    assert result.output == "testapp\n"


def test_app_option_help_shows_app_commands(test_apps, runner):
    from flask.cli import cli

    app_module = types.ModuleType("cliapp_with_cmd")
    app = Flask("with_cmd")

    @app.cli.command("custom-cmd")
    def custom_cmd():
        pass

    app_module.app = app
    sys.modules["cliapp_with_cmd"] = app_module

    try:
        result = runner.invoke(cli, ["--app", "cliapp_with_cmd", "--help"])
        assert result.exit_code == 0, result.output
        assert "custom-cmd" in result.output
        assert "--app" in result.output
        assert "--debug / --no-debug" in result.output
        assert "--env-file" in result.output
    finally:
        sys.modules.pop("cliapp_with_cmd")


def test_no_app_error_mentions_app_option(test_apps, monkeypatch):
    from flask.cli import cli

    monkeypatch.chdir(test_path)
    runner = CliRunner(mix_stderr=False)
    result = runner.invoke(cli, ["missing"])
    assert result.exit_code == 2
    assert "--app" in result.stderr
    assert "FLASK_APP" in result.stderr


@pytest.mark.parametrize(
    ("args", "env", "expect"),
    [
        (["--debug"], {}, "True"),
        (["--no-debug"], {"FLASK_DEBUG": "1"}, "False"),
        ([], {"FLASK_DEBUG": "1"}, "True"),
        ([], {}, "False"),
    ],
)
def test_debug_option(runner, args, env, expect):
    @click.command()
    @with_appcontext
    def debug():
        click.echo(str(current_app.debug))

    def create_app():
        # The flag is available while the factory runs.
        assert os.environ.get("FLASK_DEBUG", "0") in {"0", "1"}
        return Flask("debugapp")

    cli = FlaskGroup(create_app=create_app)
    cli.add_command(debug)

    result = runner.invoke(cli, [*args, "debug"], env=env)
    assert result.exit_code == 0, result.output
    assert result.output == f"{expect}\n"


def test_env_file_option(tmp_path, monkeypatch, runner):
    monkeypatch._setitem.append((os.environ, "FLASK_STAGE_TEST", notset))
    env_file = tmp_path / "custom.env"
    env_file.write_text("FLASK_STAGE_TEST=from-file\n", encoding="utf-8")
    seen = {}

    def create_app():
        # Values from the file are loaded before the app is created.
        seen["value"] = os.environ.get("FLASK_STAGE_TEST")
        return Flask("envfile")

    cli = FlaskGroup(create_app=create_app, load_dotenv=False)

    @cli.command()
    def show():
        click.echo(os.environ["FLASK_STAGE_TEST"])

    result = runner.invoke(cli, ["--env-file", str(env_file), "show"])
    assert result.exit_code == 0, result.output
    assert result.output == "from-file\n"
    assert seen["value"] == "from-file"


def test_env_file_option_does_not_override(tmp_path, monkeypatch, runner):
    monkeypatch.setenv("FLASK_STAGE_TEST", "from-env")
    env_file = tmp_path / "custom.env"
    env_file.write_text("FLASK_STAGE_TEST=from-file\n", encoding="utf-8")
    cli = FlaskGroup(create_app=lambda: Flask("envfile"), load_dotenv=False)

    @cli.command()
    def show():
        click.echo(os.environ["FLASK_STAGE_TEST"])

    result = runner.invoke(cli, ["-e", str(env_file), "show"])
    assert result.exit_code == 0, result.output
    assert result.output == "from-env\n"


def test_env_file_option_missing_file(tmp_path, runner):
    cli = FlaskGroup(create_app=lambda: Flask("envfile"), load_dotenv=False)
    result = runner.invoke(cli, ["--env-file", str(tmp_path / "missing.env"), "routes"])
    assert result.exit_code == 2
    assert "Invalid value" in result.output


def test_env_file_option_requires_dotenv(tmp_path, monkeypatch, runner):
    env_file = tmp_path / "custom.env"
    env_file.write_text("A=b\n", encoding="utf-8")
    monkeypatch.setitem(sys.modules, "dotenv", None)
    cli = FlaskGroup(create_app=lambda: Flask("envfile"), load_dotenv=False)
    result = runner.invoke(cli, ["--env-file", str(env_file), "routes"])
    assert result.exit_code == 2
    assert "python-dotenv must be installed" in result.output


def test_flaskgroup_nested(app, runner):
    cli = click.Group("cli")
    flask_group = FlaskGroup(name="flask", create_app=lambda: app)
    cli.add_command(flask_group)

    @flask_group.command()
    def show():
        click.echo(current_app.name)

    @app.cli.command()
    def app_show():
        click.echo(f"app {current_app.name}")

    result = runner.invoke(cli, ["flask", "show"])
    assert result.exit_code == 0, result.output
    assert result.output == "flask_test\n"

    result = runner.invoke(cli, ["flask", "app-show"])
    assert result.exit_code == 0, result.output
    assert result.output == "app flask_test\n"

    result = runner.invoke(cli, ["flask", "--help"])
    assert result.exit_code == 0, result.output
    assert "app-show" in result.output
    assert "routes" in result.output
    # The app context pushed to look up app commands for help is popped.
    assert not current_app


def test_flaskgroup_nested_uses_flask_env(test_apps, runner):
    cli = click.Group("cli")
    cli.add_command(FlaskGroup(name="flask"))

    result = runner.invoke(
        cli, ["flask", "routes"], env={"FLASK_APP": "cliapp.factory:create_app"}
    )
    assert result.exit_code == 0, result.output
    assert "static" in result.output


def test_app_cli_has_app_context(app, runner):
    seen = {}

    def _param_cb(ctx, param, value):
        # current_app should be available in parameter callbacks
        seen["param"] = bool(current_app)
        return value

    @app.cli.command(with_appcontext=False)
    @click.argument("value", callback=_param_cb)
    def check(value):
        loaded = click.get_current_context().obj.load_app()
        # the loaded app should be the same as current_app
        seen["same_app"] = current_app._get_current_object() is loaded
        seen["value"] = value

    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["check", "x"])
    assert result.exit_code == 0, result.output
    assert seen == {"param": True, "same_app": True, "value": "x"}
    # The context is popped when the command finishes.
    assert not current_app


def test_with_appcontext_reuses_active_context(app, runner):
    pushed = []

    @app.cli.command()
    def check():
        click.echo(current_app.name)

    from flask import appcontext_pushed

    def record(sender, **kwargs):
        pushed.append(sender)

    appcontext_pushed.connect(record, app)

    try:
        cli = FlaskGroup(create_app=lambda: app)
        result = runner.invoke(cli, ["check"])
    finally:
        appcontext_pushed.disconnect(record, app)

    assert result.exit_code == 0, result.output
    assert result.output == "flask_test\n"
    # Only one app context was pushed for the command.
    assert pushed == [app]


def test_app_load_error_not_masked(runner):
    def create_app():
        raise ZeroDivisionError("factory")

    cli = FlaskGroup(create_app=create_app)
    result = runner.invoke(cli, ["missing"])
    assert isinstance(result.exception, ZeroDivisionError)


@pytest.mark.parametrize("value", ["development", "yes", "enabled"])
def test_debug_env_non_boolean_value(runner, value):
    # FLASK_DEBUG keeps its previous parsing rules, anything except
    # 0/false/no enables debug, instead of failing as an option value.
    @click.command()
    @with_appcontext
    def debug():
        click.echo(str(current_app.debug))

    cli = FlaskGroup(create_app=lambda: Flask("debugapp"))
    cli.add_command(debug)

    result = runner.invoke(cli, ["debug"], env={"FLASK_DEBUG": value})
    assert result.exit_code == 0, result.output
    assert result.output == "True\n"
