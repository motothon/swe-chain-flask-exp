import pytest

import flask


def test_template_rendered(app, client):
    @app.route("/")
    def index():
        return flask.render_template("simple_template.html", whiskey=42)

    recorded = []

    def record(sender, template, context):
        recorded.append((template, context))

    flask.template_rendered.connect(record, app)
    try:
        client.get("/")
        assert len(recorded) == 1
        template, context = recorded[0]
        assert template.name == "simple_template.html"
        assert context["whiskey"] == 42
    finally:
        flask.template_rendered.disconnect(record, app)


def test_before_render_template():
    app = flask.Flask(__name__)

    @app.route("/")
    def index():
        return flask.render_template("simple_template.html", whiskey=42)

    recorded = []

    def record(sender, template, context):
        context["whiskey"] = 43
        recorded.append((template, context))

    flask.before_render_template.connect(record, app)
    try:
        rv = app.test_client().get("/")
        assert len(recorded) == 1
        template, context = recorded[0]
        assert template.name == "simple_template.html"
        assert context["whiskey"] == 43
        assert rv.data == b"<h1>43</h1>"
    finally:
        flask.before_render_template.disconnect(record, app)


def test_request_signals():
    app = flask.Flask(__name__)
    calls = []

    def before_request_signal(sender):
        calls.append("before-signal")

    def after_request_signal(sender, response):
        assert response.data == b"stuff"
        calls.append("after-signal")

    @app.before_request
    def before_request_handler():
        calls.append("before-handler")

    @app.after_request
    def after_request_handler(response):
        calls.append("after-handler")
        response.data = "stuff"
        return response

    @app.route("/")
    def index():
        calls.append("handler")
        return "ignored anyway"

    flask.request_started.connect(before_request_signal, app)
    flask.request_finished.connect(after_request_signal, app)

    try:
        rv = app.test_client().get("/")
        assert rv.data == b"stuff"

        assert calls == [
            "before-signal",
            "before-handler",
            "handler",
            "after-handler",
            "after-signal",
        ]
    finally:
        flask.request_started.disconnect(before_request_signal, app)
        flask.request_finished.disconnect(after_request_signal, app)


def test_request_exception_signal():
    app = flask.Flask(__name__)
    recorded = []

    @app.route("/")
    def index():
        1 // 0

    def record(sender, exception):
        recorded.append(exception)

    flask.got_request_exception.connect(record, app)
    try:
        assert app.test_client().get("/").status_code == 500
        assert len(recorded) == 1
        assert isinstance(recorded[0], ZeroDivisionError)
    finally:
        flask.got_request_exception.disconnect(record, app)


def test_appcontext_signals():
    app = flask.Flask(__name__)
    recorded = []

    def record_push(sender, **kwargs):
        recorded.append("push")

    def record_pop(sender, **kwargs):
        recorded.append("pop")

    @app.route("/")
    def index():
        return "Hello"

    flask.appcontext_pushed.connect(record_push, app)
    flask.appcontext_popped.connect(record_pop, app)
    try:
        with app.test_client() as c:
            rv = c.get("/")
            assert rv.data == b"Hello"
            # The app context is torn down at the end of the request,
            # even though the client preserves it for inspection.
            assert recorded == ["push", "pop"]

        assert recorded == ["push", "pop"]
    finally:
        flask.appcontext_pushed.disconnect(record_push, app)
        flask.appcontext_popped.disconnect(record_pop, app)


def test_flash_signal(app):
    @app.route("/")
    def index():
        flask.flash("This is a flash message", category="notice")
        return flask.redirect("/other")

    recorded = []

    def record(sender, message, category):
        recorded.append((message, category))

    flask.message_flashed.connect(record, app)
    try:
        client = app.test_client()
        with client.session_transaction():
            client.get("/")
            assert len(recorded) == 1
            message, category = recorded[0]
            assert message == "This is a flash message"
            assert category == "notice"
    finally:
        flask.message_flashed.disconnect(record, app)


def test_appcontext_tearing_down_signal():
    app = flask.Flask(__name__)
    recorded = []

    def record_teardown(sender, **kwargs):
        recorded.append(("tear_down", kwargs))

    @app.route("/")
    def index():
        1 // 0

    flask.appcontext_tearing_down.connect(record_teardown, app)
    try:
        with app.test_client() as c:
            rv = c.get("/")
            assert rv.status_code == 500
            # Teardown runs at the end of the request with the error,
            # not when the client releases the preserved context.
            assert len(recorded) == 1
            assert isinstance(recorded[0][1]["exc"], ZeroDivisionError)

        assert len(recorded) == 1
    finally:
        flask.appcontext_tearing_down.disconnect(record_teardown, app)


def test_signals_available_deprecated():
    with pytest.deprecated_call(match="'signals_available' is deprecated"):
        assert flask.signals_available is True

    with pytest.deprecated_call(match="'signals_available' attribute is deprecated"):
        assert flask.signals.signals_available is True


def test_async_signal_receivers(app, client):
    pytest.importorskip("asgiref")
    app.testing = True
    app.secret_key = "secret"
    recorded = []

    @app.route("/")
    def index():
        flask.flash("hello", "info")
        return flask.render_template_string("{{ whiskey }}", whiskey=42)

    @app.route("/error")
    def error():
        raise ZeroDivisionError

    async def on_request_started(sender):
        recorded.append(("request_started", sender))

    async def on_request_finished(sender, response):
        recorded.append(("request_finished", response.status_code))

    async def on_tearing_down(sender, exc):
        recorded.append(("request_tearing_down", exc))

    async def on_appcontext_tearing_down(sender, exc):
        recorded.append(("appcontext_tearing_down", exc))

    async def on_pushed(sender):
        recorded.append(("appcontext_pushed", sender))

    async def on_popped(sender):
        recorded.append(("appcontext_popped", sender))

    async def on_before_render(sender, template, context):
        recorded.append(("before_render_template", context["whiskey"]))

    async def on_rendered(sender, template, context):
        recorded.append(("template_rendered", context["whiskey"]))

    async def on_flashed(sender, message, category):
        recorded.append(("message_flashed", message, category))

    async def on_exception(sender, exception):
        recorded.append(("got_request_exception", type(exception)))

    sync_calls = []

    def sync_receiver(sender, **kwargs):
        sync_calls.append(sender)

    connections = [
        (flask.request_started, on_request_started),
        (flask.request_finished, on_request_finished),
        (flask.request_tearing_down, on_tearing_down),
        (flask.appcontext_tearing_down, on_appcontext_tearing_down),
        (flask.appcontext_pushed, on_pushed),
        (flask.appcontext_popped, on_popped),
        (flask.before_render_template, on_before_render),
        (flask.template_rendered, on_rendered),
        (flask.message_flashed, on_flashed),
        (flask.got_request_exception, on_exception),
        (flask.request_started, sync_receiver),
    ]

    for signal, receiver in connections:
        signal.connect(receiver, app)

    try:
        assert client.get("/").data == b"42"

        with pytest.raises(ZeroDivisionError):
            client.get("/error")
    finally:
        for signal, receiver in connections:
            signal.disconnect(receiver, app)

    assert ("request_started", app) in recorded
    assert ("request_finished", 200) in recorded
    assert ("request_tearing_down", None) in recorded
    assert ("appcontext_tearing_down", None) in recorded
    assert ("appcontext_pushed", app) in recorded
    assert ("appcontext_popped", app) in recorded
    assert ("before_render_template", 42) in recorded
    assert ("template_rendered", 42) in recorded
    assert ("message_flashed", "hello", "info") in recorded
    assert ("got_request_exception", ZeroDivisionError) in recorded
    assert sync_calls == [app, app]


def test_async_receiver_without_wrapper_raises():
    signal = flask.signals.Namespace().signal("test-async")

    async def receiver(sender):
        pass

    signal.connect(receiver)

    with pytest.raises(RuntimeError):
        signal.send(None)

    rv = signal.send(None, _async_wrapper=lambda f: (lambda sender: "ok"))
    assert [value for _, value in rv] == ["ok"]
