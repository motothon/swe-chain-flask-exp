import flask


def test_aborting(app):
    class Foo(Exception):
        whatever = 42

    @app.errorhandler(Foo)
    def handle_foo(e):
        return str(e.whatever)

    @app.route("/")
    def index():
        raise flask.abort(flask.redirect(flask.url_for("test")))

    @app.route("/test")
    def test():
        raise Foo()

    with app.test_client() as c:
        rv = c.get("/")
        assert rv.headers["Location"] == "/test"
        rv = c.get("/test")
        assert rv.data == b"42"


def test_redirect_location_relative_by_default(app, client):
    @app.route("/")
    def index():
        return flask.redirect("/target")

    @app.route("/external")
    def external():
        return flask.redirect("https://example.com/x")

    @app.route("/target")
    def target():
        return "target"

    rv = client.get("/")
    assert rv.status_code == 302
    assert rv.headers["Location"] == "/target"
    assert client.get("/external").headers["Location"] == "https://example.com/x"
    assert client.get("/", follow_redirects=True).data == b"target"
