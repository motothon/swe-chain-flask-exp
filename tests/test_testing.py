import warnings

from importlib import metadata

import click
import pytest
import werkzeug

import flask
from flask import appcontext_popped
from flask.cli import ScriptInfo
from flask.globals import request_ctx
from flask.json import jsonify
from flask.testing import EnvironBuilder
from flask.testing import FlaskCliRunner
from flask.testing import FlaskClient


def test_environ_defaults_from_config(app, client):
    app.config["SERVER_NAME"] = "example.com:1234"
    app.config["APPLICATION_ROOT"] = "/foo"

    @app.route("/")
    def index():
        return flask.request.url

    ctx = app.test_request_context()
    assert ctx.request.url == "http://example.com:1234/foo/"

    rv = client.get("/")
    assert rv.data == b"http://example.com:1234/foo/"


def test_environ_defaults(app, client, app_ctx, req_ctx):
    @app.route("/")
    def index():
        return flask.request.url

    ctx = app.test_request_context()
    assert ctx.request.url == "http://localhost/"
    with client:
        rv = client.get("/")
        assert rv.data == b"http://localhost/"


def test_environ_base_default(app, client, app_ctx):
    @app.route("/")
    def index():
        flask.g.user_agent = flask.request.headers["User-Agent"]
        return flask.request.remote_addr

    rv = client.get("/")
    assert rv.data == b"127.0.0.1"
    assert flask.g.user_agent == f"werkzeug/{metadata.version('werkzeug')}"


def test_environ_base_modified(app, client, app_ctx):
    @app.route("/")
    def index():
        flask.g.user_agent = flask.request.headers["User-Agent"]
        return flask.request.remote_addr

    client.environ_base["REMOTE_ADDR"] = "0.0.0.0"
    client.environ_base["HTTP_USER_AGENT"] = "Foo"
    rv = client.get("/")
    assert rv.data == b"0.0.0.0"
    assert flask.g.user_agent == "Foo"

    client.environ_base["REMOTE_ADDR"] = "0.0.0.1"
    client.environ_base["HTTP_USER_AGENT"] = "Bar"
    rv = client.get("/")
    assert rv.data == b"0.0.0.1"
    assert flask.g.user_agent == "Bar"


def test_client_open_as_tuple_removed(app, client):
    @app.route("/")
    def index():
        return "ok"

    with pytest.raises(TypeError):
        client.get("/", as_tuple=True)


def test_custom_client_open_follows_redirects(app):
    class CustomClient(FlaskClient):
        def open(self, *args, **kwargs):
            kwargs.setdefault("headers", {"X-Custom": "yes"})
            return super().open(*args, **kwargs)

    app.test_client_class = CustomClient

    @app.route("/")
    def index():
        return flask.redirect("/target")

    @app.route("/target")
    def target():
        return flask.request.environ.get("HTTP_X_CUSTOM", "missing")

    client = app.test_client()
    client.environ_base["HTTP_USER_AGENT"] = "Custom"
    rv = client.get("/", follow_redirects=True)
    assert rv.data == b"yes"
    assert rv.request.path == "/target"
    assert rv.request.environ["HTTP_USER_AGENT"] == "Custom"
    assert [r.status_code for r in rv.history] == [302]


def test_client_open_request_environ(app, client):
    @app.route("/")
    def index():
        return "ok"

    client.environ_base["REMOTE_ADDR"] = "0.0.0.3"
    client.environ_base["HTTP_USER_AGENT"] = "Baz"

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        rv = client.get("/")

    assert rv.data == b"ok"
    assert rv.request.environ["REMOTE_ADDR"] == "0.0.0.3"
    assert rv.request.environ["HTTP_USER_AGENT"] == "Baz"


def test_client_open_environ(app, client, request):
    @app.route("/index")
    def index():
        return flask.request.remote_addr

    builder = EnvironBuilder(app, path="/index", method="GET")
    request.addfinalizer(builder.close)

    rv = client.open(builder)
    assert rv.data == b"127.0.0.1"

    environ = builder.get_environ()
    client.environ_base["REMOTE_ADDR"] = "127.0.0.2"
    rv = client.open(environ)
    assert rv.data == b"127.0.0.2"


def test_specify_url_scheme(app, client):
    @app.route("/")
    def index():
        return flask.request.url

    ctx = app.test_request_context(url_scheme="https")
    assert ctx.request.url == "https://localhost/"

    rv = client.get("/", url_scheme="https")
    assert rv.data == b"https://localhost/"


def test_path_is_url(app):
    eb = EnvironBuilder(app, "https://example.com/")
    assert eb.url_scheme == "https"
    assert eb.host == "example.com"
    assert eb.script_root == ""
    assert eb.path == "/"


def test_environbuilder_json_dumps(app):
    """EnvironBuilder.json_dumps() takes settings from the app."""
    app.json.ensure_ascii = False
    eb = EnvironBuilder(app, json="\u20ac")
    assert eb.input_stream.read().decode("utf8") == '"\u20ac"'


def test_blueprint_with_subdomain():
    app = flask.Flask(__name__, subdomain_matching=True)
    app.config["SERVER_NAME"] = "example.com:1234"
    app.config["APPLICATION_ROOT"] = "/foo"
    client = app.test_client()

    bp = flask.Blueprint("company", __name__, subdomain="xxx")

    @bp.route("/")
    def index():
        return flask.request.url

    app.register_blueprint(bp)

    ctx = app.test_request_context("/", subdomain="xxx")
    assert ctx.request.url == "http://xxx.example.com:1234/foo/"

    with ctx:
        assert ctx.request.blueprint == bp.name

    rv = client.get("/", subdomain="xxx")
    assert rv.data == b"http://xxx.example.com:1234/foo/"


def test_redirect_keep_session(app, client, app_ctx):
    @app.route("/", methods=["GET", "POST"])
    def index():
        if flask.request.method == "POST":
            return flask.redirect("/getsession")
        flask.session["data"] = "foo"
        return "index"

    @app.route("/getsession")
    def get_session():
        return flask.session.get("data", "<missing>")

    with client:
        rv = client.get("/getsession")
        assert rv.data == b"<missing>"

        rv = client.get("/")
        assert rv.data == b"index"
        assert flask.session.get("data") == "foo"

        rv = client.post("/", data={}, follow_redirects=True)
        assert rv.data == b"foo"
        assert flask.session.get("data") == "foo"

        rv = client.get("/getsession")
        assert rv.data == b"foo"


def test_session_transactions(app, client):
    @app.route("/")
    def index():
        return str(flask.session["foo"])

    with client:
        with client.session_transaction() as sess:
            assert len(sess) == 0
            sess["foo"] = [42]
            assert len(sess) == 1
        rv = client.get("/")
        assert rv.data == b"[42]"
        with client.session_transaction() as sess:
            assert len(sess) == 1
            assert sess["foo"] == [42]


def test_session_transactions_no_null_sessions():
    app = flask.Flask(__name__)
    app.testing = True

    with app.test_client() as c:
        with pytest.raises(RuntimeError) as e:
            with c.session_transaction():
                pass
        assert "Session backend did not open a session" in str(e.value)


def test_session_transactions_keep_context(app, client, req_ctx):
    client.get("/")
    req = flask.request._get_current_object()
    assert req is not None
    with client.session_transaction():
        assert req is flask.request._get_current_object()


def test_session_transaction_needs_cookies(app):
    c = app.test_client(use_cookies=False)
    with pytest.raises(TypeError, match="cookies"):
        with c.session_transaction():
            pass


def test_session_transaction_reads_session_set_by_app(app, client):
    @app.route("/set")
    def set_session():
        flask.session["from_app"] = "yes"
        return ""

    @app.route("/get")
    def get_session():
        return flask.session.get("from_test", "missing")

    client.get("/set")

    with client.session_transaction() as sess:
        assert sess["from_app"] == "yes"
        sess["from_test"] = "ok"

    assert client.get("/get").data == b"ok"


def test_test_client_context_binding(app, client):
    app.testing = False

    @app.route("/")
    def index():
        flask.g.value = 42
        return "Hello World!"

    @app.route("/other")
    def other():
        1 // 0

    with client:
        resp = client.get("/")
        assert flask.g.value == 42
        assert resp.data == b"Hello World!"
        assert resp.status_code == 200

        resp = client.get("/other")
        assert not hasattr(flask.g, "value")
        assert b"Internal Server Error" in resp.data
        assert resp.status_code == 500
        flask.g.value = 23

    try:
        flask.g.value
    except (AttributeError, RuntimeError):
        pass
    else:
        raise AssertionError("some kind of exception expected")


def test_reuse_client(client):
    c = client

    with c:
        assert client.get("/").status_code == 404

    with c:
        assert client.get("/").status_code == 404


def test_test_client_calls_teardown_handlers(app, client):
    called = []

    @app.teardown_request
    def remember(error):
        called.append(error)

    with client:
        assert called == []
        client.get("/")
        assert called == [None]
    assert called == [None, None]

    del called[:]
    with client:
        assert called == []
        client.get("/")
        assert called == [None]
        client.get("/")
        assert called == [None, None, None]
    assert called == [None, None, None, None]


def test_full_url_request(app, client):
    @app.route("/action", methods=["POST"])
    def action():
        return "x"

    with client:
        rv = client.post("http://domain.com/action?vodka=42", data={"gin": 43})
        assert rv.status_code == 200
        assert "gin" in flask.request.form
        assert "vodka" in flask.request.args


def test_full_url_request_keeps_scheme_port_and_query(app, client):
    @app.route("/a/b")
    def index():
        return flask.request.url

    rv = client.get("https://example.com:8080/a/b?x=1&y=%20z")
    assert rv.data == b"https://example.com:8080/a/b?x=1&y=%20z"


def test_json_request_and_response(app, client):
    @app.route("/echo", methods=["POST"])
    def echo():
        return jsonify(flask.request.get_json())

    with client:
        json_data = {"drink": {"gin": 1, "tonic": True}, "price": 10}
        rv = client.post("/echo", json=json_data)

        # Request should be in JSON
        assert flask.request.is_json
        assert flask.request.get_json() == json_data

        # Response should be in JSON
        assert rv.status_code == 200
        assert rv.is_json
        assert rv.get_json() == json_data


def test_client_json_no_app_context(app, client):
    @app.route("/hello", methods=["POST"])
    def hello():
        return f"Hello, {flask.request.json['name']}!"

    class Namespace:
        count = 0

        def add(self, app):
            self.count += 1

    ns = Namespace()

    with appcontext_popped.connected_to(ns.add, app):
        rv = client.post("/hello", json={"name": "Flask"})

    assert rv.get_data(as_text=True) == "Hello, Flask!"
    assert ns.count == 1


def test_subdomain():
    app = flask.Flask(__name__, subdomain_matching=True)
    app.config["SERVER_NAME"] = "example.com"
    client = app.test_client()

    @app.route("/", subdomain="<company_id>")
    def view(company_id):
        return company_id

    with app.test_request_context():
        url = flask.url_for("view", company_id="xxx")

    with client:
        response = client.get(url)

    assert 200 == response.status_code
    assert b"xxx" == response.data


def test_nosubdomain(app, client):
    app.config["SERVER_NAME"] = "example.com"

    @app.route("/<company_id>")
    def view(company_id):
        return company_id

    with app.test_request_context():
        url = flask.url_for("view", company_id="xxx")

    with client:
        response = client.get(url)

    assert 200 == response.status_code
    assert b"xxx" == response.data


def test_cli_runner_class(app):
    runner = app.test_cli_runner()
    assert isinstance(runner, FlaskCliRunner)

    class SubRunner(FlaskCliRunner):
        pass

    app.test_cli_runner_class = SubRunner
    runner = app.test_cli_runner()
    assert isinstance(runner, SubRunner)


def test_cli_invoke(app):
    @app.cli.command("hello")
    def hello_command():
        click.echo("Hello, World!")

    runner = app.test_cli_runner()
    # invoke with command name
    result = runner.invoke(args=["hello"])
    assert "Hello" in result.output
    # invoke with command object
    result = runner.invoke(hello_command)
    assert "Hello" in result.output


def test_cli_custom_obj(app):
    class NS:
        called = False

    def create_app():
        NS.called = True
        return app

    @app.cli.command("hello")
    def hello_command():
        click.echo("Hello, World!")

    script_info = ScriptInfo(create_app=create_app)
    runner = app.test_cli_runner()
    runner.invoke(hello_command, obj=script_info)
    assert NS.called


def test_client_pop_all_preserved(app, req_ctx, client):
    @app.route("/")
    def index():
        # stream_with_context pushes a third context, preserved by client
        return flask.Response(flask.stream_with_context("hello"))

    # req_ctx fixture pushed an initial context, not marked preserved
    with client:
        # request pushes a second request context, preserved by client
        client.get("/")

    # only req_ctx fixture should still be pushed
    assert request_ctx._get_current_object() is req_ctx


def test_client_preserves_request_data(app, client):
    @app.route("/")
    def index():
        flask.g.value = flask.request.args["v"]
        return ""

    with client:
        client.get("/?v=1")
        assert flask.request.args["v"] == "1"
        assert flask.g.value == "1"

        # A new request replaces the preserved context.
        client.get("/?v=2")
        assert flask.request.args["v"] == "2"
        assert flask.g.value == "2"

    assert not flask.request
    assert not flask.current_app


def test_client_without_with_does_not_preserve(app, client):
    @app.route("/")
    def index():
        return ""

    client.get("/")
    assert not flask.request


def test_wsgi_app_calls_debugger_preserve_hook(app):
    preserved = []

    @app.route("/")
    def index():
        return ""

    environ = EnvironBuilder(app, "/?a=b").get_environ()
    environ["werkzeug.debug.preserve_context"] = preserved.append
    app.wsgi_app(environ, lambda *args: None)

    app_ctx, req_ctx = preserved
    assert app_ctx.app is app
    assert req_ctx.request.args["a"] == "b"
    assert not flask.request

    # The preserved context can be pushed again to inspect the request.
    with app_ctx, req_ctx:
        assert flask.request.args["a"] == "b"


def test_stream_with_context_cleanup_on_close(app, client):
    calls = []

    @app.teardown_request
    def teardown(exc):
        calls.append("teardown")

    @app.route("/")
    def index():
        @flask.stream_with_context
        def gen():
            yield flask.request.args["a"]
            yield "!"

        return gen()

    rv = client.get("/?a=b", buffered=False)
    assert calls == []
    assert next(iter(rv.response)) == b"b"
    rv.close()
    assert calls == ["teardown"]
    assert not flask.request


def test_stream_with_context_separate_from_client_preserve(app, client):
    calls = []

    @app.teardown_request
    def teardown(exc):
        calls.append(flask.request.args.get("a"))

    @app.route("/")
    def index():
        return flask.stream_with_context(iter(["x"]))

    with client:
        rv = client.get("/?a=1", buffered=False)
        assert flask.request.args["a"] == "1"

    # Leaving the client block does not end the stream's own context.
    assert calls == []
    assert flask.request.args["a"] == "1"

    # Consuming the stream cleans it up.
    assert rv.get_data() == b"x"
    assert calls == ["1"]
    assert not flask.request


class _Werkzeug23CookieClient(FlaskClient):
    """Mimics the private cookie API of Werkzeug >= 2.3, without a cookie jar."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._cookies = {}

    def _add_cookies_to_wsgi(self, environ):
        if self._cookies:
            environ["HTTP_COOKIE"] = "; ".join(
                f"{k}={v}" for k, v in self._cookies.items()
            )

    def _store(self, headers):
        for header in headers:
            name, _, rest = header.partition("=")
            self._cookies[name] = rest.partition(";")[0]


class _Werkzeug233Client(_Werkzeug23CookieClient):
    def _update_cookies_from_response(self, server_name, path, headers):
        self._store(headers)


def test_session_transaction_werkzeug_233_cookie_api(app):
    app.test_client_class = _Werkzeug233Client
    client = app.test_client()

    @app.route("/")
    def index():
        return flask.session.get("value", "missing")

    with client.session_transaction() as sess:
        sess["value"] = "42"

    assert client._cookies
    with client.session_transaction() as sess:
        assert sess["value"] == "42"


def test_session_transaction_werkzeug_233_cookies_disabled(app):
    app.test_client_class = _Werkzeug233Client
    client = app.test_client()
    client._cookies = None

    with pytest.raises(TypeError, match="cookies"):
        with client.session_transaction():
            pass


def test_response_cookie_sent_on_next_request(app, client):
    @app.route("/set")
    def set_cookie():
        rv = flask.Response("set")
        rv.set_cookie("flavor", "chocolate")
        flask.session["user"] = "flask"
        return rv

    @app.route("/get")
    def get_cookie():
        return f"{flask.request.cookies.get('flavor')}|{flask.session.get('user')}"

    client.get("/set")
    assert client.get("/get").data == b"chocolate|flask"


def test_default_user_agent_without_werkzeug_version_attr(app, monkeypatch):
    monkeypatch.delattr(werkzeug, "__version__", raising=False)
    client = app.test_client()
    assert client.environ_base["HTTP_USER_AGENT"] == (
        f"werkzeug/{metadata.version('werkzeug')}"
    )


def test_default_user_agent_without_metadata(app, monkeypatch):
    def missing(name):
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", missing)
    client = app.test_client()
    assert client.environ_base["HTTP_USER_AGENT"] == "werkzeug/unknown"
