import io
import os

import pytest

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

    def test_send_from_directory_filename_removed(self, app, req_ctx):
        with pytest.raises(TypeError):
            flask.send_from_directory("static", filename="hello.txt")

    @pytest.mark.parametrize(
        "old", ["attachment_filename", "cache_timeout", "add_etags"]
    )
    def test_send_file_old_names_removed(self, app, req_ctx, old):
        with pytest.raises(TypeError):
            flask.send_file(io.BytesIO(b"data"), mimetype="text/plain", **{old: 1})

    def test_send_file_new_names(self, app, req_ctx):
        rv = flask.send_file(
            io.BytesIO(b"data"),
            mimetype="text/plain",
            download_name="a.txt",
            max_age=10,
            etag="abc",
        )
        rv.direct_passthrough = False
        assert rv.data == b"data"
        assert "a.txt" in rv.headers["Content-Disposition"]
        assert rv.cache_control.max_age == 10
        assert rv.headers["ETag"] == '"abc"'
        rv.close()

    def test_send_from_directory_path_keyword(self, app, req_ctx, recwarn):
        app.root_path = os.path.join(
            os.path.dirname(__file__), "test_apps", "subdomaintestmodule"
        )
        rv = flask.send_from_directory("static", path="hello.txt")
        rv.direct_passthrough = False
        assert rv.data.strip() == b"Hello Subdomain"
        rv.close()
        assert not [w for w in recwarn if w.category is DeprecationWarning]

    def test_send_from_directory_missing_path(self, app, req_ctx):
        with pytest.raises(TypeError):
            flask.send_from_directory("static")


class TestStreamWithContextIterator:
    def test_plain_iterator(self, app, client):
        @app.route("/")
        def index():
            flask.request.environ["x"] = "y"
            return flask.Response(
                flask.stream_with_context(iter(["a", flask.request.environ["x"]]))
            )

        assert client.get("/").data == b"ay"


class TestUrlFor:
    def test_url_for_with_anchor(self, app, req_ctx):
        @app.route("/")
        def index():
            return "42"

        assert flask.url_for("index", _anchor="x y") == "/#x%20y"
        assert flask.url_for("index", _anchor="a/b?c=d&e#f") == "/#a/b?c=d&e#f"
        assert flask.url_for("index", _anchor="\u00e9%20") == "/#%C3%A9%20"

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

        # Implicit external with scheme.
        url = flask.url_for("index", _scheme="https")
        assert url == "https://localhost/"

        # Error when external=False with scheme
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

    def test_flask_env_ignored(self, monkeypatch):
        monkeypatch.delenv("FLASK_DEBUG", raising=False)
        monkeypatch.setenv("FLASK_ENV", "development")
        assert get_debug_flag() is False

    def test_get_env_removed(self):
        assert not hasattr(flask.helpers, "get_env")

    def test_debug_flag_without_env(self, monkeypatch):
        monkeypatch.delenv("FLASK_DEBUG", raising=False)
        assert get_debug_flag() is False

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
    import sys
    import types

    from flask.helpers import get_root_path

    mod = types.ModuleType("flask_test_file_none")
    mod.__file__ = None
    monkeypatch.setitem(sys.modules, "flask_test_file_none", mod)
    assert get_root_path("flask_test_file_none") == os.getcwd()


def test_removed_helpers():
    assert not hasattr(flask, "safe_join")
    assert not hasattr(flask.helpers, "safe_join")
    assert not hasattr(flask.helpers, "total_seconds")


class TestAppHelpers:
    def test_app_url_for_without_context(self, app):
        app.config["SERVER_NAME"] = "example.com"

        @app.route("/<name>")
        def index(name):
            return name

        assert app.url_for("index", name="a") == "http://example.com/a"
        assert app.url_for("index", name="a", _external=False) == "/a"
        assert (
            app.url_for("index", name="a", _scheme="https") == "https://example.com/a"
        )
        assert app.url_for("index", name="a", _anchor="x y") == (
            "http://example.com/a#x%20y"
        )

    def test_app_url_for_requires_server_name(self, app):
        with pytest.raises(RuntimeError, match="SERVER_NAME"):
            app.url_for("index")

    def test_url_for_delegates_to_app(self, app, req_ctx):
        class CustomFlask(flask.Flask):
            def url_for(self, endpoint, **kwargs):
                return f"custom:{endpoint}"

        custom = CustomFlask(__name__)

        with custom.test_request_context():
            assert flask.url_for("index") == "custom:index"

            with custom.app_context():
                assert flask.render_template_string("{{ url_for('x') }}") == (
                    "custom:x"
                )

    def test_redirect_uses_app(self, app, req_ctx):
        class MyResponse(flask.Response):
            pass

        app.response_class = MyResponse
        rv = flask.redirect("/other", 301)
        assert isinstance(rv, MyResponse)
        assert rv.status_code == 301
        assert rv.headers["Location"] == "/other"

    def test_redirect_override(self, app, client):
        class CustomFlask(flask.Flask):
            def redirect(self, location, code=302):
                return super().redirect(location, code=307)

        custom = CustomFlask(__name__)

        @custom.route("/")
        def index():
            return flask.redirect("/other")

        rv = custom.test_client().get("/")
        assert rv.status_code == 307

    def test_redirect_without_app(self):
        rv = flask.redirect("/other")
        assert isinstance(rv, flask.Response)
        assert rv.status_code == 302
        assert rv.headers["Location"] == "/other"

    def test_abort_uses_app_aborter(self, app, client):
        from werkzeug.exceptions import Aborter
        from werkzeug.exceptions import HTTPException

        class Teapot(HTTPException):
            code = 418
            description = "I'm a teapot"

        class CustomAborter(Aborter):
            def __init__(self):
                super().__init__(extra={418: Teapot})

        class CustomFlask(flask.Flask):
            aborter_class = CustomAborter

        custom = CustomFlask(__name__)
        assert isinstance(custom.aborter, CustomAborter)

        @custom.route("/")
        def index():
            flask.abort(418)

        assert custom.test_client().get("/").status_code == 418

        @app.route("/")
        def app_index():
            flask.abort(404)

        assert client.get("/").status_code == 404

    def test_abort_without_app(self):
        from werkzeug.exceptions import NotFound

        with pytest.raises(NotFound):
            flask.abort(404)


def test_locked_cached_property_deprecated():
    with pytest.deprecated_call(match="locked_cached_property"):

        class Example:
            @flask.helpers.locked_cached_property
            def value(self):
                return object()

    obj = Example()
    assert obj.value is obj.value


def test_is_ip_deprecated():
    with pytest.deprecated_call(match="is_ip"):
        assert flask.helpers.is_ip("127.0.0.1")

    with pytest.deprecated_call(match="is_ip"):
        assert not flask.helpers.is_ip("example.com")
