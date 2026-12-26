import io
import os
import sys

import pytest
import werkzeug.exceptions

import flask
from flask.helpers import get_debug_flag


class FakePath:
    """Fake object to represent a ``PathLike object``.

    This represents a ``pathlib.Path`` object in python 3.
    See: https://www.python.org/dev/peps/pep-0519/
    """

    def __init__(self, path):
        self.path = path

    def __fspath__(self):
        return self.path


class PyBytesIO:
    def __init__(self, *args, **kwargs):
        self._io = io.BytesIO(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._io, name)


class TestSendfile:
    def test_send_file(self, app, req_ctx):
        rv = flask.send_file("static/index.html")
        assert rv.direct_passthrough
        assert rv.mimetype == "text/html"

        with app.open_resource("static/index.html") as f:
            rv.direct_passthrough = False
            assert rv.data == f.read()

        rv.close()

    def test_static_file(self, app, req_ctx):
        # Default max_age is None.

        # Test with static file handler.
        rv = app.send_static_file("index.html")
        assert rv.cache_control.max_age is None
        rv.close()

        # Test with direct use of send_file.
        rv = flask.send_file("static/index.html")
        assert rv.cache_control.max_age is None
        rv.close()

        app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600

        # Test with static file handler.
        rv = app.send_static_file("index.html")
        assert rv.cache_control.max_age == 3600
        rv.close()

        # Test with direct use of send_file.
        rv = flask.send_file("static/index.html")
        assert rv.cache_control.max_age == 3600
        rv.close()

        # Test with pathlib.Path.
        rv = app.send_static_file(FakePath("index.html"))
        assert rv.cache_control.max_age == 3600
        rv.close()

        class StaticFileApp(flask.Flask):
            def get_send_file_max_age(self, filename):
                return 10

        app = StaticFileApp(__name__)

        with app.test_request_context():
            # Test with static file handler.
            rv = app.send_static_file("index.html")
            assert rv.cache_control.max_age == 10
            rv.close()

            # Test with direct use of send_file.
            rv = flask.send_file("static/index.html")
            assert rv.cache_control.max_age == 10
            rv.close()

    def test_send_from_directory(self, app, req_ctx):
        app.root_path = os.path.join(
            os.path.dirname(__file__), "test_apps", "subdomaintestmodule"
        )
        rv = flask.send_from_directory("static", "hello.txt")
        rv.direct_passthrough = False
        assert rv.data.strip() == b"Hello Subdomain"
        rv.close()

    def test_send_from_directory_path_kwarg(self, app, req_ctx):
        app.root_path = os.path.join(
            os.path.dirname(__file__), "test_apps", "subdomaintestmodule"
        )
        rv = flask.send_from_directory("static", path="hello.txt")
        rv.direct_passthrough = False
        assert rv.data.strip() == b"Hello Subdomain"
        rv.close()

    @pytest.mark.parametrize(
        "kwargs",
        [{"attachment_filename": "a.txt"}, {"cache_timeout": 10}, {"add_etags": False}],
    )
    def test_send_file_old_names_removed(self, app, req_ctx, kwargs):
        with pytest.raises(TypeError):
            flask.send_file(io.BytesIO(b"x"), mimetype="text/plain", **kwargs)

    def test_send_from_directory_filename_removed(self, app, req_ctx):
        with pytest.raises(TypeError):
            flask.send_from_directory("static", filename="hello.txt")

    def test_send_file_use_x_sendfile_config(self, app, req_ctx):
        app.config["USE_X_SENDFILE"] = True
        rv = flask.send_file(__file__)
        assert "x-sendfile" in rv.headers
        rv.close()

        # The deprecated attribute alias was removed in Flask 2.3.
        assert not hasattr(app, "use_x_sendfile")

    def test_removed_helpers(self):
        assert not hasattr(flask.helpers, "safe_join")
        assert not hasattr(flask.helpers, "total_seconds")


class TestUrlFor:
    def test_app_url_for_override_honoured(self):
        class CustomFlask(flask.Flask):
            def url_for(self, endpoint, **values):
                return f"custom:{endpoint}"

        custom = CustomFlask(__name__)

        with custom.test_request_context():
            assert flask.url_for("index") == "custom:index"

    def test_app_url_for_direct_without_context(self):
        app = flask.Flask(__name__)

        @app.route("/")
        def index():
            return ""

        with pytest.raises(RuntimeError, match="SERVER_NAME"):
            app.url_for("index")

        app.config["SERVER_NAME"] = "example.test"
        assert app.url_for("index") == "http://example.test/"
        assert app.url_for("index", _external=False) == "/"
        assert app.url_for("index", _scheme="https") == "https://example.test/"

    def test_url_for_anchor_quoting(self, app, req_ctx):
        @app.route("/")
        def index():
            return ""

        assert flask.url_for("index", _anchor="x y") == "/#x%20y"
        assert flask.url_for("index", _anchor="a/b?c=d") == "/#a/b?c=d"
        assert flask.url_for("index", _anchor="%20 é") == "/#%20%20%C3%A9"

    def test_url_for_with_anchor(self, app, req_ctx):
        @app.route("/")
        def index():
            return "42"

        assert flask.url_for("index", _anchor="x y") == "/#x%20y"

    def test_url_for_with_scheme(self, app, req_ctx):
        @app.route("/")
        def index():
            return "42"

        assert (
            flask.url_for("index", _external=True, _scheme="https")
            == "https://localhost/"
        )

    def test_url_for_with_scheme_not_external(self, app, req_ctx):
        @app.route("/")
        def index():
            return "42"

        url = flask.url_for("index", _scheme="https")
        assert url == "https://localhost/"

        with pytest.raises(ValueError):
            flask.url_for("index", _scheme="https", _external=False)

    def test_url_for_with_alternating_schemes(self, app, req_ctx):
        @app.route("/")
        def index():
            return "42"

        assert flask.url_for("index", _external=True) == "http://localhost/"
        assert (
            flask.url_for("index", _external=True, _scheme="https")
            == "https://localhost/"
        )
        assert flask.url_for("index", _external=True) == "http://localhost/"

    def test_url_with_method(self, app, req_ctx):
        from flask.views import MethodView

        class MyView(MethodView):
            def get(self, id=None):
                if id is None:
                    return "List"
                return f"Get {id:d}"

            def post(self):
                return "Create"

        myview = MyView.as_view("myview")
        app.add_url_rule("/myview/", methods=["GET"], view_func=myview)
        app.add_url_rule("/myview/<int:id>", methods=["GET"], view_func=myview)
        app.add_url_rule("/myview/create", methods=["POST"], view_func=myview)

        assert flask.url_for("myview", _method="GET") == "/myview/"
        assert flask.url_for("myview", id=42, _method="GET") == "/myview/42"
        assert flask.url_for("myview", _method="POST") == "/myview/create"


class TestNoImports:
    """Test Flasks are created without import.

    Avoiding ``__import__`` helps create Flask instances where there are errors
    at import time.  Those runtime errors will be apparent to the user soon
    enough, but tools which build Flask instances meta-programmatically benefit
    from a Flask which does not ``__import__``.  Instead of importing to
    retrieve file paths or metadata on a module or package, use the pkgutil and
    imp modules in the Python standard library.
    """

    def test_name_with_import_error(self, modules_tmpdir):
        modules_tmpdir.join("importerror.py").write("raise NotImplementedError()")
        try:
            flask.Flask("importerror")
        except NotImplementedError:
            AssertionError("Flask(import_name) is importing import_name.")


class TestStreaming:
    def test_streaming_with_context(self, app, client):
        @app.route("/")
        def index():
            def generate():
                yield "Hello "
                yield flask.request.args["name"]
                yield "!"

            return flask.Response(flask.stream_with_context(generate()))

        rv = client.get("/?name=World")
        assert rv.data == b"Hello World!"

    def test_streaming_with_context_as_decorator(self, app, client):
        @app.route("/")
        def index():
            @flask.stream_with_context
            def generate(hello):
                yield hello
                yield flask.request.args["name"]
                yield "!"

            return flask.Response(generate("Hello "))

        rv = client.get("/?name=World")
        assert rv.data == b"Hello World!"

    def test_streaming_with_context_and_custom_close(self, app, client):
        called = []

        class Wrapper:
            def __init__(self, gen):
                self._gen = gen

            def __iter__(self):
                return self

            def close(self):
                called.append(42)

            def __next__(self):
                return next(self._gen)

            next = __next__

        @app.route("/")
        def index():
            def generate():
                yield "Hello "
                yield flask.request.args["name"]
                yield "!"

            return flask.Response(flask.stream_with_context(Wrapper(generate())))

        rv = client.get("/?name=World")
        assert rv.data == b"Hello World!"
        assert called == [42]

    def test_stream_keeps_session(self, app, client):
        @app.route("/")
        def index():
            flask.session["test"] = "flask"

            @flask.stream_with_context
            def gen():
                yield flask.session["test"]

            return flask.Response(gen())

        rv = client.get("/")
        assert rv.data == b"flask"

    def test_streaming_without_request_context(self):
        with pytest.raises(RuntimeError, match="'stream_with_context' can only"):
            flask.stream_with_context(iter(["a"]))

    def test_streamed_context_teardown_on_close(self, app, client):
        called = []

        @app.teardown_request
        def teardown(exc):
            called.append(exc)

        @app.route("/")
        def index():
            def gen():
                yield flask.request.path

            return flask.stream_with_context(gen())

        rv = client.get("/")
        # The streamed context is kept alive until the response is closed.
        assert called == []
        assert rv.get_data() == b"/"
        rv.close()
        assert called == [None]
        assert not flask.request


class TestHelpers:
    @pytest.mark.parametrize(
        "debug, expected_flag, expected_default_flag",
        [
            ("", False, False),
            ("0", False, False),
            ("False", False, False),
            ("No", False, False),
            ("True", True, True),
        ],
    )
    def test_get_debug_flag(
        self, monkeypatch, debug, expected_flag, expected_default_flag
    ):
        monkeypatch.setenv("FLASK_DEBUG", debug)
        if expected_flag is None:
            assert get_debug_flag() is None
        else:
            assert get_debug_flag() == expected_flag
        assert get_debug_flag() == expected_default_flag

    def test_flask_env_is_ignored(self, monkeypatch, capsys):
        monkeypatch.setenv("FLASK_ENV", "development")
        monkeypatch.delenv("FLASK_DEBUG", raising=False)
        assert get_debug_flag() is False
        assert capsys.readouterr().err == ""
        assert not hasattr(flask.helpers, "get_env")

    def test_make_response(self):
        app = flask.Flask(__name__)
        with app.test_request_context():
            rv = flask.helpers.make_response()
            assert rv.status_code == 200
            assert rv.mimetype == "text/html"

            rv = flask.helpers.make_response("Hello")
            assert rv.status_code == 200
            assert rv.data == b"Hello"
            assert rv.mimetype == "text/html"

    @pytest.mark.parametrize("mode", ("r", "rb", "rt"))
    def test_open_resource(self, mode):
        app = flask.Flask(__name__)

        with app.open_resource("static/index.html", mode) as f:
            assert "<h1>Hello World!</h1>" in str(f.read())

    @pytest.mark.parametrize("mode", ("w", "x", "a", "r+"))
    def test_open_resource_exceptions(self, mode):
        app = flask.Flask(__name__)

        with pytest.raises(ValueError):
            app.open_resource("static/index.html", mode)


def test_get_root_path_module_file_none(monkeypatch):
    import types

    from flask.helpers import get_root_path

    mod = types.ModuleType("_flask_test_file_none")
    mod.__file__ = None
    monkeypatch.setitem(sys.modules, mod.__name__, mod)
    # Falls through to the loader lookup instead of raising TypeError.
    assert isinstance(get_root_path(mod.__name__), str)


def test_get_root_path_no_spec_uses_cwd(monkeypatch):
    import importlib.util

    from flask.helpers import get_root_path

    def find_spec(name, *args, **kwargs):
        raise ValueError(f"{name}.__spec__ is None")

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    assert get_root_path("_flask_test_not_imported") == os.getcwd()


def test_get_root_path_does_not_use_pkgutil(monkeypatch):
    import pkgutil

    from flask.helpers import get_root_path

    def fail(*args, **kwargs):
        raise AssertionError("pkgutil.get_loader must not be used")

    monkeypatch.setattr(pkgutil, "get_loader", fail, raising=False)
    monkeypatch.delitem(sys.modules, "flask", raising=False)
    expect = os.path.dirname(os.path.abspath(flask.__file__))
    assert get_root_path("flask") == expect
    monkeypatch.setitem(sys.modules, "flask", flask)


class TestRedirectAbort:
    def test_redirect_no_app(self):
        rv = flask.redirect("https://localhost", 307)
        assert rv.location == "https://localhost"
        assert rv.status_code == 307

    def test_redirect_with_app(self, app):
        def redirect(location, code=302):
            raise ValueError

        app.redirect = redirect

        with app.app_context(), pytest.raises(ValueError):
            flask.redirect("other")

    def test_redirect_uses_app_response_class(self, app):
        class MyResponse(flask.Response):
            pass

        app.response_class = MyResponse

        with app.app_context():
            rv = flask.redirect("/other", 301)

        assert isinstance(rv, MyResponse)
        assert rv.status_code == 301

    def test_abort_no_app(self):
        with pytest.raises(werkzeug.exceptions.Unauthorized):
            flask.abort(401)

        with pytest.raises(LookupError):
            flask.abort(900)

    def test_app_aborter_class(self):
        class MyAborter(werkzeug.exceptions.Aborter):
            pass

        class MyFlask(flask.Flask):
            aborter_class = MyAborter

        app = MyFlask(__name__)
        assert isinstance(app.aborter, MyAborter)

    def test_abort_with_app(self, app):
        class My900Error(werkzeug.exceptions.HTTPException):
            code = 900

        app.aborter.mapping[900] = My900Error

        with app.app_context(), pytest.raises(My900Error):
            flask.abort(900)


def test_locked_cached_property_deprecated():
    with pytest.deprecated_call(match="'locked_cached_property' is deprecated"):

        class Example:
            @flask.helpers.locked_cached_property
            def value(self):
                return object()

    obj = Example()
    # Still caches the computed value.
    assert obj.value is obj.value


@pytest.mark.parametrize(
    ("value", "expected"),
    [("127.0.0.1", True), ("::1", True), ("localhost", False)],
)
def test_is_ip_deprecated(value, expected):
    with pytest.deprecated_call(match="'is_ip' function is deprecated"):
        assert flask.helpers.is_ip(value) is expected


def test_app_cached_properties_do_not_use_locks():
    from werkzeug.utils import cached_property

    from flask.helpers import locked_cached_property

    for cls, name in [
        (flask.Flask, "name"),
        (flask.Flask, "logger"),
        (flask.Flask, "jinja_env"),
        (flask.Blueprint, "jinja_loader"),
        (flask.Flask, "jinja_loader"),
    ]:
        attr = getattr(cls, name)
        assert isinstance(attr, cached_property)
        assert not isinstance(attr, locked_cached_property)
