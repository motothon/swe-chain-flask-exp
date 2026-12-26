import asyncio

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


def test_signals_are_blinker_signals():
    import blinker

    for name in (
        "template_rendered",
        "before_render_template",
        "request_started",
        "request_finished",
        "request_tearing_down",
        "got_request_exception",
        "appcontext_tearing_down",
        "appcontext_pushed",
        "appcontext_popped",
        "message_flashed",
    ):
        assert isinstance(getattr(flask, name), blinker.NamedSignal)


def test_send_without_wrapper_keeps_blinker_behavior():
    app = flask.Flask(__name__)
    recorded = []

    def record(sender, **kwargs):
        recorded.append((sender, kwargs))
        return "rv"

    with flask.request_started.connected_to(record, app):
        rv = flask.request_started.send(app, extra=1)

    assert recorded == [(app, {"extra": 1})]
    assert rv == [(record, "rv")]


def test_async_request_signals():
    pytest.importorskip("asgiref")
    app = flask.Flask(__name__)
    calls = []

    async def started(sender):
        await asyncio.sleep(0)
        calls.append(("started", sender))

    async def finished(sender, response):
        await asyncio.sleep(0)
        calls.append(("finished", response.data))

    async def exception(sender, exception):
        await asyncio.sleep(0)
        calls.append(("exception", type(exception)))

    async def tearing_down(sender, exc):
        await asyncio.sleep(0)
        calls.append(("tearing_down", type(exc)))

    @app.route("/")
    def index():
        return "stuff"

    @app.route("/fail")
    def fail():
        1 // 0

    with flask.request_started.connected_to(started, app), (
        flask.request_finished.connected_to(finished, app)
    ), flask.got_request_exception.connected_to(exception, app), (
        flask.request_tearing_down.connected_to(tearing_down, app)
    ):
        client = app.test_client()
        assert client.get("/").data == b"stuff"
        assert calls == [
            ("started", app),
            ("finished", b"stuff"),
            ("tearing_down", type(None)),
        ]
        calls.clear()
        assert client.get("/fail").status_code == 500

    assert ("exception", ZeroDivisionError) in calls
    assert ("tearing_down", ZeroDivisionError) in calls


def test_async_template_signals(app, client):
    pytest.importorskip("asgiref")
    recorded = []

    @app.route("/")
    def index():
        return flask.render_template("simple_template.html", whiskey=42)

    async def before(sender, template, context):
        await asyncio.sleep(0)
        context["whiskey"] = 43
        recorded.append(("before", template.name))

    async def rendered(sender, template, context):
        await asyncio.sleep(0)
        recorded.append(("rendered", context["whiskey"]))

    with flask.before_render_template.connected_to(before, app), (
        flask.template_rendered.connected_to(rendered, app)
    ):
        rv = client.get("/")

    assert rv.data == b"<h1>43</h1>"
    assert recorded == [("before", "simple_template.html"), ("rendered", 43)]


def test_async_appcontext_signals():
    pytest.importorskip("asgiref")
    app = flask.Flask(__name__)
    recorded = []

    async def record_push(sender, **kwargs):
        await asyncio.sleep(0)
        recorded.append(("push", sender))

    async def record_pop(sender, **kwargs):
        await asyncio.sleep(0)
        recorded.append(("pop", sender))

    async def record_teardown(sender, **kwargs):
        await asyncio.sleep(0)
        recorded.append(("teardown", kwargs["exc"]))

    with flask.appcontext_pushed.connected_to(record_push, app), (
        flask.appcontext_popped.connected_to(record_pop, app)
    ), flask.appcontext_tearing_down.connected_to(record_teardown, app):
        with app.app_context():
            pass

    assert recorded == [("push", app), ("teardown", None), ("pop", app)]


def test_async_flash_signal(app):
    pytest.importorskip("asgiref")
    recorded = []

    @app.route("/")
    def index():
        flask.flash("This is a flash message", category="notice")
        return ""

    async def record(sender, message, category):
        await asyncio.sleep(0)
        recorded.append((sender, message, category))

    with flask.message_flashed.connected_to(record, app):
        app.test_client().get("/")

    assert recorded == [(app, "This is a flash message", "notice")]


def test_mixed_sync_and_async_receivers():
    pytest.importorskip("asgiref")
    app = flask.Flask(__name__)
    recorded = []

    def sync_receiver(sender):
        recorded.append("sync")

    async def async_receiver(sender):
        await asyncio.sleep(0)
        recorded.append("async")

    with flask.request_started.connected_to(sync_receiver, app), (
        flask.request_started.connected_to(async_receiver, app)
    ):
        app.test_client().get("/")

    assert sorted(recorded) == ["async", "sync"]
