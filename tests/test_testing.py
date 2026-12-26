import click
import pytest

import flask
from flask.globals import _cv_request
from flask import appcontext_popped
from flask.cli import ScriptInfo
from flask.json import jsonify
from flask.testing import _get_werkzeug_version
from flask.testing import EnvironBuilder
from flask.testing import FlaskCliRunner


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
    assert flask.g.user_agent == f"Werkzeug/{_get_werkzeug_version()}"


def test_werkzeug_version_from_metadata(monkeypatch):
    from importlib import metadata

    import flask.testing

    monkeypatch.setattr(flask.testing, "_werkzeug_version", "")
    monkeypatch.setattr(metadata, "version", lambda name: "1.2.3")
    assert _get_werkzeug_version() == "1.2.3"
    assert flask.testing._werkzeug_version == "1.2.3"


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


def test_session_transaction_persists_to_cookie(app, client):
    @app.route("/")
    def index():
        return str(flask.session.get("foo"))

    with client.session_transaction() as sess:
        sess["foo"] = "bar"

    assert client.get("/").data == b"bar"

    with client.session_transaction() as sess:
        assert sess["foo"] == "bar"
        sess.pop("foo")

    assert client.get("/").data == b"None"


def test_session_transaction_needs_cookies(app):
    c = app.test_client(use_cookies=False)
    with pytest.raises(TypeError, match="Cookies are disabled") as e:
        with c.session_transaction():
            pass
    assert "cookies" in str(e.value)


def test_session_transaction_new_cookie_api(app):
    """Simulate the Werkzeug >= 2.3.3 cookie API, where updating cookies
    from a response takes the request path.
    """
    from flask.testing import FlaskClient

    calls = []

    class NewApiClient(FlaskClient):
        def __init__(self, *args, use_cookies=True, **kwargs):
            super().__init__(*args, use_cookies=use_cookies, **kwargs)
            self._cookies = {} if use_cookies else None

        def _add_cookies_to_wsgi(self, environ):
            if self._cookies:
                environ["HTTP_COOKIE"] = "; ".join(
                    f"{k}={v}" for k, v in self._cookies.items()
                )

        def _update_cookies_from_response(self, server_name, path, headers):
            calls.append((server_name, path))

            for header in headers:
                key, _, rest = header.partition("=")
                value = rest.split(";", 1)[0]

                if value and "Expires=Thu, 01 Jan 1970" not in header:
                    self._cookies[key] = value
                else:
                    self._cookies.pop(key, None)

    app.test_client_class = NewApiClient
    client = app.test_client()

    with client.session_transaction("/sub/path") as sess:
        sess["foo"] = "bar"

    assert calls == [("localhost", "/sub/path")]
    assert "session" in client._cookies

    with client.session_transaction() as sess:
        assert sess["foo"] == "bar"
        sess.pop("foo")

    assert "session" not in client._cookies

    c = app.test_client(use_cookies=False)

    with pytest.raises(TypeError, match="Cookies are disabled"):
        with c.session_transaction():
            pass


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
        # teardown runs at the end of the request, even though the
        # context is preserved
        assert called == [None]
        assert flask.request.path == "/"

    assert called == [None]

    del called[:]
    with client:
        assert called == []
        client.get("/")
        assert called == [None]
        client.get("/")
        assert called == [None, None]
    assert called == [None, None]


def test_full_url_request(app, client):
    @app.route("/action", methods=["POST"])
    def action():
        return "x"

    with client:
        rv = client.post("http://domain.com/action?vodka=42", data={"gin": 43})
        assert rv.status_code == 200
        assert "gin" in flask.request.form
        assert "vodka" in flask.request.args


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
        # stream_with_context pushes a third context, preserved by response
        return flask.stream_with_context("hello")

    # req_ctx fixture pushed an initial context
    with client:
        # request pushes a second request context, preserved by client
        rv = client.get("/")

    # close the response, releasing the context held by stream_with_context
    rv.close()
    # only req_ctx fixture should still be pushed
    assert _cv_request.get(None) is req_ctx


def test_client_pop_all_preserved_close_inside_block(app, req_ctx, client):
    @app.route("/")
    def index():
        return flask.stream_with_context("hello")

    with client:
        rv = client.get("/")
        rv.close()

    assert _cv_request.get(None) is req_ctx


def test_preserved_contexts_are_isolated(app, client):
    @app.route("/<name>")
    def index(name):
        flask.g.name = name
        return name

    with client:
        client.get("/a")
        assert flask.request.path == "/a"
        assert flask.g.name == "a"
        client.get("/b")
        assert flask.request.path == "/b"
        assert flask.g.name == "b"

    assert not flask.request
    assert not flask.current_app


def test_preserved_context_after_exception(app, client):
    called = []

    @app.teardown_request
    def teardown(exc):
        called.append(exc)

    @app.route("/")
    def index():
        flask.g.value = 42
        raise ValueError("bad")

    with client:
        with pytest.raises(ValueError):
            client.get("/?x=1")

        assert len(called) == 1
        assert flask.request.args["x"] == "1"

    assert not flask.request


def test_stream_context_torn_down_on_close(app, client):
    called = []

    @app.teardown_request
    def teardown(exc):
        called.append(exc)

    @app.route("/")
    def index():
        def gen():
            yield "Hello "
            yield flask.request.args["name"]

        return flask.stream_with_context(gen())

    rv = client.get("/?name=World")
    assert called == []
    assert rv.data == b"Hello World"
    rv.close()
    assert called == [None]


def test_as_tuple_removed(app, client):
    @app.route("/")
    def index():
        return "Hello"

    with pytest.raises(TypeError):
        client.get("/", as_tuple=True)


def test_response_request_environ(app, client, recwarn):
    @app.route("/")
    def index():
        return "Hello"

    response = client.get("/?a=b")
    assert response.data == b"Hello"
    assert response.request.environ["QUERY_STRING"] == "a=b"
    assert not [w for w in recwarn if "as_tuple" in str(w.message)]


def test_custom_client_open_follow_redirects(app):
    class CustomClient(flask.testing.FlaskClient):
        def open(self, *args, **kwargs):
            # Apply defaults for every request, including redirects.
            headers = kwargs.setdefault("headers", {})
            headers.setdefault("X-Custom", "custom")
            return super().open(*args, **kwargs)

    app.test_client_class = CustomClient

    @app.route("/")
    def index():
        return flask.redirect("/target")

    @app.route("/target")
    def target():
        return f"{flask.request.headers.get('X-Custom')} {flask.request.remote_addr}"

    client = app.test_client()
    rv = client.get("/", follow_redirects=True)
    assert rv.data == b"custom 127.0.0.1"
    assert len(rv.history) == 1

    # preserve_context still applies to redirected requests
    with client:
        rv = client.get("/", follow_redirects=True)
        assert flask.request.path == "/target"

    # A builder, environ, or request may be passed along with kwargs.
    # The passed object takes precedence over the builder kwargs.
    builder = EnvironBuilder(app, "/target")

    try:
        rv = client.open(builder)
        assert rv.data == b"None 127.0.0.1"
        client.environ_base["REMOTE_ADDR"] = "127.0.0.2"
        rv = client.open(builder.get_environ())
        assert rv.data == b"None 127.0.0.2"
        rv = client.open(builder.get_request())
        assert rv.data == b"None 127.0.0.2"
    finally:
        builder.close()
