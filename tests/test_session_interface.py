import flask
from flask.sessions import SessionInterface


def test_open_session_before_url_matching():
    # The session is opened before URL matching so URL converters can use
    # it, so open_session must not rely on routing information.
    endpoints = []

    class MySessionInterface(SessionInterface):
        def save_session(self, app, session, response):
            pass

        def open_session(self, app, request):
            endpoints.append(request.endpoint)
            return None

    app = flask.Flask(__name__)
    app.route("/")(lambda: "Hello World!")
    app.session_interface = MySessionInterface()
    response = app.test_client().open("/")
    assert response.status_code == 200
    assert endpoints == [None]
