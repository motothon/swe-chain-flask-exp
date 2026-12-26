import flask
from flask.globals import request_ctx
from flask.sessions import SessionInterface


def test_open_session_with_endpoint():
    """If request.endpoint (or other URL matching behavior) is needed
    while loading the session, RequestContext.match_request() can be
    called manually.
    """

    class MySessionInterface(SessionInterface):
        def save_session(self, app, session, response):
            pass

        def open_session(self, app, request):
            request_ctx.match_request()
            assert request.endpoint is not None

    app = flask.Flask(__name__)
    app.session_interface = MySessionInterface()

    @app.get("/")
    def index():
        return "Hello, World!"

    response = app.test_client().get("/")
    assert response.status_code == 200


def test_session_delete_cookie_keeps_httponly():
    app = flask.Flask(__name__)
    app.secret_key = "secret"

    @app.get("/set")
    def set_session():
        flask.session["x"] = 1
        return ""

    @app.get("/clear")
    def clear_session():
        flask.session.clear()
        return ""

    client = app.test_client()
    client.get("/set")
    rv = client.get("/clear")
    cookie = rv.headers["Set-Cookie"]
    assert "session=;" in cookie
    assert "httponly" in cookie.lower()

    app.config["SESSION_COOKIE_HTTPONLY"] = False
    client.get("/set")
    rv = client.get("/clear")
    cookie = rv.headers["Set-Cookie"]
    assert "session=;" in cookie
    assert "httponly" not in cookie.lower()
