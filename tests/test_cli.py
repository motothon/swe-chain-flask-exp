# This file was part of Flask-CLI and was modified under the terms of
# its Revised BSD License. Copyright © 2015 CERN.
import importlib.metadata
import importlib.util
import os
import ssl
import subprocess
import sys
import types
from functools import partial
from pathlib import Path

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
        def create_app(foo):
            return Flask("appname")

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
    with pytest.raises(NoAppException):
        locate_app(iname, aname)


def test_locate_app_suppress_raise(test_apps):
    app = locate_app("notanapp.py", None, raise_if_not_found=False)
    assert app is None

    # only direct import error is suppressed
    with pytest.raises(NoAppException):
        locate_app("cliapp.importerrorapp", None, raise_if_not_found=False)


def test_get_version(test_apps, capsys):
    import importlib.metadata
    from platform import python_version

    flask_version = importlib.metadata.version("flask")
    werkzeug_version = importlib.metadata.version("werkzeug")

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


def test_get_package_version_without_metadata(monkeypatch):
    import importlib.metadata

    from flask.cli import _get_package_version

    def raise_not_found(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", raise_not_found)
    from flask import __version__

    assert _get_package_version("flask") == __version__
    assert _get_package_version("not_a_real_package_xyz") == "unknown"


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

    # FLASK_APP is read by the --app option, not by ScriptInfo directly
    monkeypatch.setenv("FLASK_APP", "cliapp.app:testapp")
    obj = ScriptInfo()
    with pytest.raises(NoAppException) as excinfo:
        obj.load_app()
    assert "Use the 'flask --app' option" in excinfo.value.format_message()
    monkeypatch.delenv("FLASK_APP")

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
        header = output.splitlines()[0].split()
        assert header == ["Endpoint", "Methods", "Rule"]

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
        rows = [line.split() for line in lines[2:]]
        assert rows == [
            ["a", "GET", "a", "/a"],
            ["b", "GET", "b", "/b"],
            ["c", "GET", "/c"],
        ]
        # the domain column is aligned between methods and rule
        rule_col = lines[0].index("Rule")
        assert all(line[rule_col:].startswith("/") for line in lines[2:])

        result = runner.invoke(cli, ["routes", "--sort", "domain"])
        assert result.exit_code == 0
        endpoints = [line.split()[0] for line in result.output.splitlines()[2:]]
        assert endpoints == ["c", "a", "b"]

    def test_host(self, runner):
        app = Flask(__name__, static_folder=None, host_matching=True)
        app.add_url_rule("/a", host="b.test", endpoint="a")
        app.add_url_rule("/b", host="a.test", endpoint="b")
        cli = FlaskGroup(create_app=lambda: app)
        result = runner.invoke(cli, ["routes"])
        assert result.exit_code == 0
        lines = result.output.splitlines()
        assert lines[0].split() == ["Endpoint", "Methods", "Host", "Rule"]
        assert "b.test" in lines[2] and "a.test" in lines[3]

        result = runner.invoke(cli, ["routes", "-s", "domain"])
        endpoints = [line.split()[0] for line in result.output.splitlines()[2:]]
        assert endpoints == ["b", "a"]


need_dotenv = pytest.mark.skipif(
    importlib.util.find_spec("dotenv") is None, reason="dotenv is not installed"
)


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
    assert not load_dotenv()
    assert "FOO" not in os.environ
    assert "pip install python-dotenv" in capsys.readouterr().err


def test_cli_import_does_not_load_optional_modules():
    """Importing the CLI or running unrelated commands must not import
    the optional dotenv or importlib_metadata support modules.
    """
    code = (
        "import sys\n"
        "sys.modules['dotenv'] = None\n"
        "sys.modules['importlib_metadata'] = None\n"
        "import flask.cli\n"
        "from flask import Flask\n"
        "from click.testing import CliRunner\n"
        "app = Flask('a')\n"
        "@app.cli.command('hello')\n"
        "def hello():\n"
        "    print('hi')\n"
        "cli = flask.cli.FlaskGroup(create_app=lambda: app, load_dotenv=False)\n"
        "r = CliRunner().invoke(cli, ['hello'])\n"
        "assert r.exit_code == 0, r.output\n"
        "assert r.output == 'hi\\n', r.output\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
    code = "import sys, flask.cli; assert 'dotenv' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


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

    # key specified before cert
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


def test_find_best_app_factory_var_kwargs(recwarn):
    class Module:
        @staticmethod
        def create_app(**kwargs):
            assert kwargs == {}
            return Flask("appname")

    app = find_best_app(Module)
    assert isinstance(app, Flask)
    assert app.name == "appname"
    assert not [w for w in recwarn if issubclass(w.category, DeprecationWarning)]


def test_find_best_app_factory_var_args_not_given_script_info(recwarn):
    class Module:
        @staticmethod
        def create_app(*args):
            assert args == ()
            return Flask("appname")

    app = find_best_app(Module)
    assert app.name == "appname"


@pytest.mark.parametrize(
    "iname,aname",
    [
        ("cliapp.app", "notanapp"),
        ("cliapp.app", "app.app"),
        ("cliapp.app", "app("),
        ("cliapp.app", "create_app(foo)"),
        ("cliapp.factory", "no_app"),
        ("cliapp.factory", 'create_app2("foo")'),
        ("cliapp.importerrorapp", None),
        ("notanapp.py", None),
    ],
)
def test_locate_app_errors_suppress_context(test_apps, iname, aname):
    with pytest.raises(NoAppException) as excinfo:
        locate_app(iname, aname)

    # No misleading chained exception is attached to the error.
    exc = excinfo.value
    assert exc.__cause__ is None
    assert exc.__context__ is None or exc.__suppress_context__


def test_locate_app_import_error_shows_traceback(test_apps):
    with pytest.raises(NoAppException) as excinfo:
        locate_app("cliapp.importerrorapp", None)

    msg = excinfo.value.format_message()
    assert "While importing 'cliapp.importerrorapp'" in msg
    assert "Traceback" in msg
    assert "importerrorapp.py" in msg

    with pytest.raises(NoAppException) as excinfo:
        locate_app("notanapp", None)

    msg = excinfo.value.format_message()
    assert msg == "Could not import 'notanapp'."


def test_find_app_by_string_factory_not_passed_script_info():
    class Module:
        __name__ = "module"

        @staticmethod
        def create_app(script_info):
            return Flask("appname")

    from flask.cli import find_app_by_string

    with pytest.raises(NoAppException):
        find_app_by_string(Module, "create_app")

    # Explicit arguments are still passed through.
    app = find_app_by_string(Module, "create_app('info')")
    assert app.name == "appname"


def test_scriptinfo_create_app_called_without_args():
    calls = []

    def create_app(*args, **kwargs):
        calls.append((args, kwargs))
        return Flask("createapp")

    ScriptInfo(create_app=create_app).load_app()
    assert calls == [((), {})]


def test_run_exclude_patterns(monkeypatch):
    ctx = run_command.make_context(
        "run", ["--exclude-patterns", f"*.tmp{os.path.pathsep}build/*"]
    )
    assert ctx.params["exclude_patterns"] == ["*.tmp", "build/*"]

    ctx = run_command.make_context("run", [])
    assert ctx.params["exclude_patterns"] is None


def test_run_passes_exclude_patterns(monkeypatch, runner):
    captured = {}

    def run_simple(*args, **kwargs):
        captured.update(kwargs)

    monkeypatch.setattr("werkzeug.serving.run_simple", run_simple)
    obj = ScriptInfo(create_app=lambda: Flask("run"))
    result = runner.invoke(
        run_command,
        ["--no-reload", "--exclude-patterns", f"*.tmp{os.path.pathsep}*.log"],
        obj=obj,
    )
    assert result.exit_code == 0, result.output
    assert captured["exclude_patterns"] == ["*.tmp", "*.log"]

    captured.clear()
    result = runner.invoke(run_command, ["--no-reload"], obj=obj)
    assert result.exit_code == 0, result.output
    assert captured["exclude_patterns"] is None


class _FakeEntryPoint:
    def __init__(self, name, command):
        self.name = name
        self.group = "flask.commands"
        self._command = command

    def load(self):
        return self._command


@click.command("plugin-cmd")
def _plugin_command():
    click.echo("plugin result")


class _SelectableEntryPoints:
    """Python >= 3.10 / importlib_metadata style."""

    def __init__(self, eps):
        self._eps = eps

    def select(self, group):
        return [ep for ep in self._eps if ep.group == group]


@pytest.mark.parametrize(
    "entry_points",
    [
        # Python 3.8/3.9 stdlib returns a dict of group -> entry points.
        lambda: {
            "flask.commands": (_FakeEntryPoint("plugin", _plugin_command),),
            "other": (_FakeEntryPoint("other", _plugin_command),),
        },
        lambda: _SelectableEntryPoints(
            [_FakeEntryPoint("plugin", _plugin_command)]
        ),
    ],
)
def test_plugin_commands_without_setuptools(monkeypatch, runner, entry_points):
    # pkg_resources (setuptools) is not available.
    monkeypatch.setitem(sys.modules, "pkg_resources", None)
    if sys.version_info < (3, 10):
        # Use the standard library fallback when the backport is absent.
        monkeypatch.setitem(sys.modules, "importlib_metadata", None)

    monkeypatch.setattr(importlib.metadata, "entry_points", entry_points)
    cli = FlaskGroup(create_app=lambda: Flask("plugins"))
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "plugin" in result.output
    assert "other" not in result.output

    result = runner.invoke(cli, ["plugin"])
    assert result.exit_code == 0, result.output
    assert result.output == "plugin result\n"


def test_importlib_metadata_requirement():
    """The backport must be new enough to provide ``EntryPoints.select``
    on Python < 3.10, otherwise plugin command discovery fails.
    """
    tomli = pytest.importorskip("tomli")
    pyproject = Path(__file__).parent.parent / "pyproject.toml"

    if not pyproject.is_file():
        pytest.skip("pyproject.toml is not available")

    with open(pyproject, "rb") as f:
        requires = tomli.load(f)["project"]["dependencies"]

    assert "importlib-metadata>=3.6.0; python_version < '3.10'" in requires


def test_app_option(test_apps, runner):
    cli = FlaskGroup()

    @cli.command()
    def name():
        click.echo(current_app.name)

    result = runner.invoke(cli, ["--app", "cliapp.app:testapp", "name"])
    assert result.exit_code == 0, result.output
    assert result.output == "testapp\n"

    result = runner.invoke(cli, ["-A", "cliapp.app:testapp", "name"])
    assert result.output == "testapp\n"


def test_app_option_from_env(test_apps, runner, monkeypatch):
    monkeypatch.setenv("FLASK_APP", "cliapp.app:testapp")
    cli = FlaskGroup()

    @cli.command()
    def name():
        click.echo(current_app.name)

    result = runner.invoke(cli, ["name"])
    assert result.exit_code == 0, result.output
    assert result.output == "testapp\n"


def test_app_option_shows_app_commands_in_help(test_apps, runner, monkeypatch):
    monkeypatch.setenv("FLASK_APP", "cliapp.app:testapp")
    result = runner.invoke(FlaskGroup(), [])
    assert result.exit_code == 0, result.output
    assert "routes" in result.output


@pytest.mark.parametrize(
    ("args", "expect"), [(["--debug"], "1"), (["--no-debug"], "0"), ([], None)]
)
def test_debug_option(runner, args, expect):
    def create_app():
        return Flask("flaskgroup")

    cli = FlaskGroup(create_app=create_app)

    @cli.command()
    def test():
        click.echo(f"{os.environ.get('FLASK_DEBUG')} {current_app.debug}")

    result = runner.invoke(cli, args + ["test"])
    assert result.exit_code == 0, result.output

    if expect is None:
        assert result.output == "None False\n"
    else:
        assert result.output == f"{expect} {expect == '1'}\n"


def test_env_option_removed(runner, monkeypatch):
    monkeypatch.delenv("FLASK_ENV", raising=False)
    cli = FlaskGroup(create_app=lambda: Flask("flaskgroup"))

    @cli.command()
    def test():
        click.echo(os.environ.get("FLASK_ENV"))

    result = runner.invoke(cli, ["--env", "development", "test"])
    assert result.exit_code != 0
    assert "no such option" in result.output.lower()
    assert "FLASK_ENV" not in os.environ


@need_dotenv
def test_env_file_option(monkeypatch, runner, tmp_path):
    monkeypatch.delenv("FLASK_TEST_ENV_FILE", raising=False)
    monkeypatch._setitem.append((os.environ, "FLASK_TEST_ENV_FILE", notset))
    env_file = tmp_path / "custom.env"
    env_file.write_text("FLASK_TEST_ENV_FILE=loaded\n")
    cli = FlaskGroup(create_app=lambda: Flask("flaskgroup"), load_dotenv=False)

    @cli.command()
    def test():
        click.echo(os.environ.get("FLASK_TEST_ENV_FILE"))

    result = runner.invoke(cli, ["--env-file", str(env_file), "test"])
    assert result.exit_code == 0, result.output
    assert result.output == "loaded\n"


def test_env_file_requires_dotenv(monkeypatch, runner, tmp_path):
    monkeypatch.setitem(sys.modules, "dotenv", None)
    env_file = tmp_path / "custom.env"
    env_file.write_text("FOO=bar\n")
    cli = FlaskGroup(create_app=lambda: Flask("flaskgroup"), load_dotenv=False)

    @cli.command()
    def test():
        pass

    result = runner.invoke(cli, ["-e", str(env_file), "test"])
    assert result.exit_code == 2
    assert "python-dotenv must be installed to load an env file." in result.output


def test_flaskgroup_nested(app, runner):
    cli = click.Group("cli")
    flask_group = FlaskGroup(name="flask", create_app=lambda: app)
    cli.add_command(flask_group)

    @flask_group.command()
    def show():
        click.echo(current_app.name)

    @app.cli.command("app-cmd")
    def app_cmd():
        click.echo(f"app {current_app.name}")

    result = runner.invoke(cli, ["flask", "show"])
    assert result.output == "flask_test\n"

    result = runner.invoke(cli, ["flask", "app-cmd"])
    assert result.output == "app flask_test\n"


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
        seen["same"] = current_app._get_current_object() is loaded

    cli = FlaskGroup(create_app=lambda: app)
    result = runner.invoke(cli, ["check", "x"])
    assert result.exit_code == 0, result.output
    assert seen == {"param": True, "same": True}


def test_run_load_error_raised_immediately(monkeypatch, runner):
    monkeypatch.setattr(
        "werkzeug.serving.run_simple", lambda *a, **k: pytest.fail("server started")
    )

    def create_app():
        raise RuntimeError("load failed")

    result = runner.invoke(run_command, [], obj=ScriptInfo(create_app=create_app))
    assert isinstance(result.exception, RuntimeError)
    assert str(result.exception) == "load failed"


def test_run_load_error_while_reloading(monkeypatch, runner):
    captured = {}
    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    monkeypatch.setattr(
        "werkzeug.serving.run_simple", lambda *a, **k: captured.update(app=a[2])
    )

    def create_app():
        raise RuntimeError("load failed")

    result = runner.invoke(
        run_command, ["--no-reload"], obj=ScriptInfo(create_app=create_app)
    )
    assert result.exit_code == 0, result.output

    with pytest.raises(RuntimeError, match="load failed"):
        captured["app"]({}, lambda *a: None)


def test_run_no_eager_loading_option():
    with pytest.raises(click.NoSuchOption):
        run_command.make_context("run", ["--eager-loading"])


def test_server_banner(capsys):
    from flask.cli import show_server_banner

    show_server_banner(True, "hello")
    out = capsys.readouterr().out
    assert " * Serving Flask app 'hello'" in out
    assert " * Debug mode: on" in out
    # Werkzeug >= 2.2.2 shows the development server warning itself.
    assert "WARNING: This is a development server." not in out
    assert "Environment" not in out
    assert "lazy loading" not in out


def test_run_from_cli_ignores_app_run(monkeypatch, capsys):
    monkeypatch.setenv("FLASK_RUN_FROM_CLI", "true")
    monkeypatch.setattr(
        "werkzeug.serving.run_simple", lambda *a, **k: pytest.fail("server started")
    )
    Flask("ignored").run()
    assert "Ignoring a call to 'app.run()'" in capsys.readouterr().out


def test_shell_banner_no_env(monkeypatch, runner):
    import code

    from flask.cli import shell_command

    captured = {}
    monkeypatch.delattr(sys, "__interactivehook__", raising=False)
    monkeypatch.setattr(
        code, "interact", lambda banner, local: captured.update(banner=banner)
    )
    app = Flask("shellapp")
    result = runner.invoke(shell_command, obj=ScriptInfo(create_app=lambda: app))
    assert result.exit_code == 0, result.output
    assert "App: shellapp\n" in captured["banner"]
    assert "production" not in captured["banner"]
    assert "Environment" not in captured["banner"]


@pytest.mark.parametrize(
    ("args", "expect"),
    [(["--debug"], (True, True, True)), (["--no-debug"], (False, False, False))],
)
def test_run_debug_option(monkeypatch, runner, args, expect):
    captured = {}
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    monkeypatch.setattr(
        "werkzeug.serving.run_simple",
        lambda *a, **k: captured.update(
            app_debug=a[2].debug, reload=k["use_reloader"], debugger=k["use_debugger"]
        ),
    )
    info = ScriptInfo(create_app=lambda: Flask("debugrun"))
    result = runner.invoke(run_command, args, obj=info)
    assert result.exit_code == 0, result.output
    assert (captured["app_debug"], captured["reload"], captured["debugger"]) == expect


def test_run_without_debug_option_unchanged(monkeypatch, runner):
    captured = {}
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    monkeypatch.setattr(
        "werkzeug.serving.run_simple",
        lambda *a, **k: captured.update(
            reload=k["use_reloader"], debugger=k["use_debugger"]
        ),
    )
    info = ScriptInfo(create_app=lambda: Flask("debugrun"))
    result = runner.invoke(run_command, [], obj=info)
    assert result.exit_code == 0, result.output
    assert "FLASK_DEBUG" not in os.environ
    assert captured == {"reload": False, "debugger": False}


def test_run_help_shows_debug_option(runner):
    result = runner.invoke(run_command, ["--help"])
    assert result.exit_code == 0
    assert "--debug / --no-debug" in result.output
