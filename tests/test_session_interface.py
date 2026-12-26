import flask
from flask.globals import _request_ctx_stack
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
            _request_ctx_stack.top.match_request()
            assert request.endpoint is not None

    app = flask.Flask(__name__)
    app.session_interface = MySessionInterface()

    @app.get("/")
    def index():
        return "Hello, World!"

    response = app.test_client().get("/")
    assert response.status_code == 200


def test_open_session_before_url_matching():
    seen = []

    class MySessionInterface(SessionInterface):
        def save_session(self, app, session, response):
            pass

        def open_session(self, app, request):
            seen.append((request.endpoint, request.blueprint, request.blueprints))

    app = flask.Flask(__name__)
    app.session_interface = MySessionInterface()
    bp = flask.Blueprint("bp", __name__)

    @bp.get("/")
    def index():
        return flask.request.endpoint

    app.register_blueprint(bp)
    response = app.test_client().get("/")
    assert response.data == b"bp.index"
    assert seen == [(None, None, [])]
