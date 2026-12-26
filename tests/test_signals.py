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
            # torn down at the end of the request, not delayed
            assert len(recorded) == 1
            assert isinstance(recorded[0][1]["exc"], ZeroDivisionError)

        assert len(recorded) == 1
    finally:
        flask.appcontext_tearing_down.disconnect(record_teardown, app)


def test_signals_available_deprecated():
    with pytest.deprecated_call(match="signals_available"):
        assert flask.signals_available

    with pytest.deprecated_call(match="signals_available"):
        assert flask.signals.signals_available


def test_custom_namespace_signal():
    ns = flask.signals.Namespace()
    sig = ns.signal("custom")
    assert ns.signal("custom") is sig
    recorded = []

    def record(sender, **kwargs):
        recorded.append((sender, kwargs))

    with sig.connected_to(record):
        sig.send("x", value=1)

    assert recorded == [("x", {"value": 1})]


def test_async_receiver_requires_wrapper():
    pytest.importorskip("asgiref")
    sig = flask.signals.Namespace().signal("async-test")

    async def record(sender, **kwargs):
        pass

    with sig.connected_to(record):
        with pytest.raises(RuntimeError, match="coroutine"):
            sig.send("x")


def test_async_signal_receivers(app, client):
    pytest.importorskip("asgiref")
    app.secret_key = "secret"
    recorded = []

    async def record(name, sender, **kwargs):
        recorded.append((name, sender, sorted(kwargs)))

    def make(name):
        async def receiver(sender, **kwargs):
            await record(name, sender, **kwargs)

        return receiver

    def sync_receiver(sender, **kwargs):
        recorded.append(("sync", sender, sorted(kwargs)))

    receivers = {
        flask.request_started: make("request_started"),
        flask.request_finished: make("request_finished"),
        flask.request_tearing_down: make("request_tearing_down"),
        flask.appcontext_pushed: make("appcontext_pushed"),
        flask.appcontext_popped: make("appcontext_popped"),
        flask.appcontext_tearing_down: make("appcontext_tearing_down"),
        flask.before_render_template: make("before_render_template"),
        flask.template_rendered: make("template_rendered"),
        flask.message_flashed: make("message_flashed"),
        flask.got_request_exception: make("got_request_exception"),
    }

    @app.route("/")
    def index():
        flask.flash("hello", "info")
        return flask.render_template_string("{{ 1 }}")

    @app.route("/error")
    def error():
        raise ZeroDivisionError

    for signal, receiver in receivers.items():
        signal.connect(receiver, app)

    flask.request_started.connect(sync_receiver, app)

    try:
        assert client.get("/").data == b"1"
        app.testing = False
        assert client.get("/error").status_code == 500
    finally:
        for signal, receiver in receivers.items():
            signal.disconnect(receiver, app)

        flask.request_started.disconnect(sync_receiver, app)

    names = {name for name, _, _ in recorded}
    assert names == {
        "request_started",
        "request_finished",
        "request_tearing_down",
        "appcontext_pushed",
        "appcontext_popped",
        "appcontext_tearing_down",
        "before_render_template",
        "template_rendered",
        "message_flashed",
        "got_request_exception",
        "sync",
    }
    assert all(sender is app for _, sender, _ in recorded)
    payloads = {name: kwargs for name, _, kwargs in recorded}
    assert payloads["request_finished"] == ["response"]
    assert payloads["request_tearing_down"] == ["exc"]
    assert payloads["appcontext_tearing_down"] == ["exc"]
    assert payloads["template_rendered"] == ["context", "template"]
    assert payloads["before_render_template"] == ["context", "template"]
    assert payloads["message_flashed"] == ["category", "message"]
    assert payloads["got_request_exception"] == ["exception"]
    assert payloads["request_started"] == []
