import io
import os

import pytest
from werkzeug.exceptions import NotFound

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

    def test_send_from_directory_path_keyword_no_warning(
        self, app, req_ctx, recwarn
    ):
        app.root_path = os.path.join(
            os.path.dirname(__file__), "test_apps", "subdomaintestmodule"
        )
        rv = flask.send_from_directory("static", path="hello.txt")
        rv.direct_passthrough = False
        assert rv.data.strip() == b"Hello Subdomain"
        rv.close()
        assert not [w for w in recwarn if w.category is DeprecationWarning]

    def test_send_from_directory_filename_removed(self, app, req_ctx):
        app.root_path = os.path.join(
            os.path.dirname(__file__), "test_apps", "subdomaintestmodule"
        )

        with pytest.raises(TypeError):
            flask.send_from_directory("static", filename="hello.txt")

    def test_send_from_directory_requires_path(self, app, req_ctx):
        with pytest.raises(TypeError):
            flask.send_from_directory("static")


class TestUrlFor:
    def test_url_for_with_anchor(self, app, req_ctx):
        @app.route("/")
        def index():
            return "42"

        assert flask.url_for("index", _anchor="x y") == "/#x%20y"
        assert flask.url_for("index", _anchor="a/b?c=d&e#f!") == "/#a/b?c=d&e#f!"
        assert flask.url_for("index", _anchor="%20ü<>") == "/#%20%C3%BC%3C%3E"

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

        pytest.raises(
            ValueError, flask.url_for, "index", _scheme="https", _external=False
        )

    def test_url_for_with_scheme_implies_external(self, app, req_ctx):
        @app.route("/")
        def index():
            return "42"

        assert flask.url_for("index", _scheme="https") == "https://localhost/"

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

    def test_streaming_with_context_plain_iterator(self, app, client):
        @app.route("/")
        def index():
            return flask.Response(
                flask.stream_with_context(iter([b"Hello ", b"World", b"!"]))
            )

        rv = client.get("/")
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

    def test_debug_flag_without_env(self, monkeypatch, capsys):
        monkeypatch.delenv("FLASK_DEBUG", raising=False)
        monkeypatch.delenv("FLASK_ENV", raising=False)
        assert get_debug_flag() is False
        assert capsys.readouterr().err == ""

        # FLASK_DEBUG takes precedence over the deprecated FLASK_ENV.
        monkeypatch.setenv("FLASK_ENV", "development")
        monkeypatch.setenv("FLASK_DEBUG", "0")
        assert get_debug_flag() is False
        assert capsys.readouterr().err == ""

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


def test_get_root_path_module_file_none(monkeypatch, tmp_path):
    import sys
    import types

    from flask.helpers import get_root_path

    mod = types.ModuleType("flask_test_file_none")
    mod.__file__ = None
    monkeypatch.setitem(sys.modules, "flask_test_file_none", mod)
    # Falls through to the loader check; with no loader, uses the cwd.
    monkeypatch.chdir(tmp_path)
    assert get_root_path("flask_test_file_none") == os.getcwd()


def test_get_root_path_module_file_set(monkeypatch, tmp_path):
    import sys
    import types

    from flask.helpers import get_root_path

    mod = types.ModuleType("flask_test_file_set")
    mod.__file__ = str(tmp_path / "mod.py")
    monkeypatch.setitem(sys.modules, "flask_test_file_set", mod)
    assert get_root_path("flask_test_file_set") == str(tmp_path)


@pytest.mark.parametrize(
    "kwargs",
    [{"attachment_filename": "a.txt"}, {"cache_timeout": 10}, {"add_etags": False}],
)
def test_send_file_old_names_removed(app, req_ctx, kwargs):
    with pytest.raises(TypeError):
        flask.send_file("static/index.html", **kwargs)


def test_send_file_current_names(app, req_ctx):
    rv = flask.send_file(
        "static/index.html",
        as_attachment=True,
        download_name="a.txt",
        max_age=10,
        etag=False,
    )
    assert rv.headers["Content-Disposition"] == "attachment; filename=a.txt"
    assert rv.cache_control.max_age == 10
    assert "ETag" not in rv.headers
    rv.close()


def test_removed_deprecated_helpers():
    import flask.helpers

    assert not hasattr(flask, "safe_join")
    assert not hasattr(flask.helpers, "safe_join")
    assert not hasattr(flask.helpers, "total_seconds")


def test_markupsafe_exports_deprecated():
    import markupsafe

    with pytest.deprecated_call(match="'flask.escape' is deprecated"):
        assert flask.escape is markupsafe.escape

    with pytest.deprecated_call(match="'flask.Markup' is deprecated"):
        assert flask.Markup is markupsafe.Markup

    with pytest.deprecated_call(match="'flask.Markup' is deprecated"):
        from flask import Markup  # noqa: F401


def test_deprecated_markup_import_behaves_like_markupsafe():
    import markupsafe

    with pytest.deprecated_call(match="'flask.Markup' is deprecated"):
        from flask import Markup

    assert Markup is markupsafe.Markup
    assert Markup("<b>") == "<b>"
    assert Markup("<em>%s</em>") % "<x>" == "<em>&lt;x&gt;</em>"
    assert "Markup" not in flask.__dict__


@pytest.mark.parametrize("name", ["_app_ctx_stack", "_request_ctx_stack"])
def test_ctx_stack_deprecation_mentions_2_4(name):
    with pytest.deprecated_call(match="Flask 2.4"):
        getattr(flask, name)


def test_unknown_flask_attribute():
    with pytest.raises(AttributeError):
        flask.does_not_exist  # noqa: B018


def test_locked_cached_property_deprecated():
    with pytest.deprecated_call(match="'locked_cached_property' is deprecated"):

        class Example:
            calls = 0

            @flask.helpers.locked_cached_property
            def value(self):
                self.calls += 1
                return 42

    obj = Example()
    assert obj.value == 42
    assert obj.value == 42
    assert obj.calls == 1


def test_cached_properties_no_lock():
    from werkzeug.utils import cached_property

    from flask.helpers import locked_cached_property

    for owner, name in [
        (flask.Flask, "name"),
        (flask.Flask, "logger"),
        (flask.Flask, "jinja_env"),
        (flask.Flask, "jinja_loader"),
        (flask.Blueprint, "jinja_loader"),
    ]:
        attr = owner.__dict__.get(name)

        if attr is None:
            for klass in owner.__mro__:
                if name in klass.__dict__:
                    attr = klass.__dict__[name]
                    break

        assert isinstance(attr, cached_property), (owner, name)
        assert not isinstance(attr, locked_cached_property), (owner, name)

    app = flask.Flask(__name__)
    assert app.jinja_env is app.jinja_env
    assert app.logger is app.logger

