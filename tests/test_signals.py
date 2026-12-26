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
        rv = app.test_client().get("/")
        assert rv.data == b"Hello"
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
        rv = app.test_client().get("/")
        assert rv.status_code == 500
        assert len(recorded) == 1
        assert isinstance(recorded[0][1]["exc"], ZeroDivisionError)
    finally:
        flask.appcontext_tearing_down.disconnect(record_teardown, app)


def test_signals_available_deprecated():
    with pytest.deprecated_call(match="Signals are always available"):
        assert flask.signals_available is True

    with pytest.deprecated_call(match="will be removed in Flask 2.4"):
        assert flask.signals.signals_available is True


def _signal_app():
    app = flask.Flask(__name__)
    app.secret_key = "secret"

    @app.route("/")
    def index():
        flask.flash("hello", "info")
        return flask.render_template("simple_template.html", whiskey=42)

    @app.route("/error")
    def error():
        raise ZeroDivisionError

    return app


@pytest.mark.parametrize(
    ("signal_name", "path", "expect_keys"),
    [
        ("request_started", "/", set()),
        ("request_finished", "/", {"response"}),
        ("request_tearing_down", "/", {"exc"}),
        ("appcontext_pushed", "/", set()),
        ("appcontext_popped", "/", set()),
        ("appcontext_tearing_down", "/", {"exc"}),
        ("before_render_template", "/", {"template", "context"}),
        ("template_rendered", "/", {"template", "context"}),
        ("message_flashed", "/", {"message", "category"}),
        ("got_request_exception", "/error", {"exception"}),
    ],
)
def test_async_and_sync_receivers(signal_name, path, expect_keys):
    """An async receiver runs for each built-in signal and gets the same
    sender and payload as a sync receiver on the same signal.
    """
    pytest.importorskip("asgiref")
    import asyncio

    signal = getattr(flask, signal_name)
    app = _signal_app()
    sync_calls = []
    async_calls = []

    def sync_receiver(sender, **kwargs):
        sync_calls.append((sender, kwargs))

    async def async_receiver(sender, **kwargs):
        await asyncio.sleep(0)
        async_calls.append((sender, kwargs))

    with signal.connected_to(sync_receiver, app), signal.connected_to(
        async_receiver, app
    ):
        rv = app.test_client().get(path)

    assert rv.status_code == (500 if path == "/error" else 200)
    assert len(async_calls) == 1
    assert async_calls == sync_calls
    sender, kwargs = async_calls[0]
    assert sender is app
    assert set(kwargs) == expect_keys

    if signal_name == "message_flashed":
        assert kwargs == {"message": "hello", "category": "info"}
    elif signal_name == "template_rendered":
        assert kwargs["template"].name == "simple_template.html"
        assert kwargs["context"]["whiskey"] == 42
    elif signal_name == "got_request_exception":
        assert isinstance(kwargs["exception"], ZeroDivisionError)
    elif signal_name == "request_finished":
        assert kwargs["response"].status_code == 200


def test_async_receiver_return_value():
    pytest.importorskip("asgiref")
    app = _signal_app()

    async def receiver(sender, **kwargs):
        return "done"

    with flask.request_started.connected_to(receiver, app), app.test_request_context():
        rv = flask.request_started.send(app, _async_wrapper=app.ensure_sync)

    assert [value for _, value in rv] == ["done"]
