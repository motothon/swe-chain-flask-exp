import datetime
import io
import uuid

import pytest
from werkzeug.http import http_date

import flask
from flask import json
from flask.json.provider import DefaultJSONProvider
from flask.json.provider import JSONProvider


@pytest.mark.parametrize("debug", (True, False))
def test_bad_request_debug_message(app, client, debug):
    app.config["DEBUG"] = debug
    app.config["TRAP_BAD_REQUEST_ERRORS"] = False

    @app.route("/json", methods=["POST"])
    def post_json():
        flask.request.get_json()
        return None

    rv = client.post("/json", data=None, content_type="application/json")
    assert rv.status_code == 400
    contains = b"Failed to decode JSON object" in rv.data
    assert contains == debug


def test_json_bad_requests(app, client):
    @app.route("/json", methods=["POST"])
    def return_json():
        return flask.jsonify(foo=str(flask.request.get_json()))

    rv = client.post("/json", data="malformed", content_type="application/json")
    assert rv.status_code == 400


def test_json_custom_mimetypes(app, client):
    @app.route("/json", methods=["POST"])
    def return_json():
        return flask.request.get_json()

    rv = client.post("/json", data='"foo"', content_type="application/x+json")
    assert rv.data == b"foo"


@pytest.mark.parametrize(
    "test_value,expected", [(True, '"\\u2603"'), (False, '"\u2603"')]
)
def test_json_as_unicode(test_value, expected, app, app_ctx):
    app.json.ensure_ascii = test_value
    rv = app.json.dumps("\N{SNOWMAN}")
    assert rv == expected


@pytest.mark.parametrize(
    "test_value,expected", [(True, '"\\u2603"'), (False, '"\u2603"')]
)
def test_json_as_ascii_config_deprecated(test_value, expected, app, app_ctx):
    app.config["JSON_AS_ASCII"] = test_value

    with pytest.deprecated_call():
        assert flask.json.dumps("\N{SNOWMAN}") == expected


def test_json_sort_keys_config_deprecated(app, app_ctx):
    app.config["JSON_SORT_KEYS"] = False

    with pytest.deprecated_call():
        assert flask.json.dumps({"b": 1, "a": 2}) == '{"b": 1, "a": 2}'


def test_json_dump_to_file(app, app_ctx):
    test_data = {"name": "Flask"}
    out = io.StringIO()

    flask.json.dump(test_data, out)
    out.seek(0)
    rv = flask.json.load(out)
    assert rv == test_data


@pytest.mark.parametrize(
    "test_value", [0, -1, 1, 23, 3.14, "s", "longer string", True, False, None]
)
def test_jsonify_basic_types(test_value, app, client):
    url = "/jsonify_basic_types"
    app.add_url_rule(url, url, lambda x=test_value: flask.jsonify(x))
    rv = client.get(url)
    assert rv.mimetype == "application/json"
    assert flask.json.loads(rv.data) == test_value


def test_jsonify_dicts(app, client):
    d = {
        "a": 0,
        "b": 23,
        "c": 3.14,
        "d": "t",
        "e": "Hi",
        "f": True,
        "g": False,
        "h": ["test list", 10, False],
        "i": {"test": "dict"},
    }

    @app.route("/kw")
    def return_kwargs():
        return flask.jsonify(**d)

    @app.route("/dict")
    def return_dict():
        return flask.jsonify(d)

    for url in "/kw", "/dict":
        rv = client.get(url)
        assert rv.mimetype == "application/json"
        assert flask.json.loads(rv.data) == d


def test_jsonify_arrays(app, client):
    """Test jsonify of lists and args unpacking."""
    a_list = [
        0,
        42,
        3.14,
        "t",
        "hello",
        True,
        False,
        ["test list", 2, False],
        {"test": "dict"},
    ]

    @app.route("/args_unpack")
    def return_args_unpack():
        return flask.jsonify(*a_list)

    @app.route("/array")
    def return_array():
        return flask.jsonify(a_list)

    for url in "/args_unpack", "/array":
        rv = client.get(url)
        assert rv.mimetype == "application/json"
        assert flask.json.loads(rv.data) == a_list


@pytest.mark.parametrize(
    "value", [datetime.datetime(1973, 3, 11, 6, 30, 45), datetime.date(1975, 1, 5)]
)
def test_jsonify_datetime(app, client, value):
    @app.route("/")
    def index():
        return flask.jsonify(value=value)

    r = client.get()
    assert r.json["value"] == http_date(value)


class FixedOffset(datetime.tzinfo):
    """Fixed offset in hours east from UTC.

    This is a slight adaptation of the ``FixedOffset`` example found in
    https://docs.python.org/2.7/library/datetime.html.
    """

    def __init__(self, hours, name):
        self.__offset = datetime.timedelta(hours=hours)
        self.__name = name

    def utcoffset(self, dt):
        return self.__offset

    def tzname(self, dt):
        return self.__name

    def dst(self, dt):
        return datetime.timedelta()


@pytest.mark.parametrize("tz", (("UTC", 0), ("PST", -8), ("KST", 9)))
def test_jsonify_aware_datetimes(tz):
    """Test if aware datetime.datetime objects are converted into GMT."""
    tzinfo = FixedOffset(hours=tz[1], name=tz[0])
    dt = datetime.datetime(2017, 1, 1, 12, 34, 56, tzinfo=tzinfo)
    gmt = FixedOffset(hours=0, name="GMT")
    expected = dt.astimezone(gmt).strftime('"%a, %d %b %Y %H:%M:%S %Z"')
    assert flask.json.dumps(dt) == expected

    with pytest.deprecated_call():
        assert flask.json.JSONEncoder().encode(dt) == expected


def test_jsonify_uuid_types(app, client):
    """Test jsonify with uuid.UUID types"""

    test_uuid = uuid.UUID(bytes=b"\xDE\xAD\xBE\xEF" * 4)
    url = "/uuid_test"
    app.add_url_rule(url, url, lambda: flask.jsonify(x=test_uuid))

    rv = client.get(url)

    rv_x = flask.json.loads(rv.data)["x"]
    assert rv_x == str(test_uuid)
    rv_uuid = uuid.UUID(rv_x)
    assert rv_uuid == test_uuid


def test_json_attr(app, client):
    @app.route("/add", methods=["POST"])
    def add():
        json = flask.request.get_json()
        return str(json["a"] + json["b"])

    rv = client.post(
        "/add",
        data=flask.json.dumps({"a": 1, "b": 2}),
        content_type="application/json",
    )
    assert rv.data == b"3"


def test_tojson_filter(app, req_ctx):
    # The tojson filter is tested in Jinja, this confirms that it's
    # using Flask's dumps.
    rv = flask.render_template_string(
        "const data = {{ data|tojson }};",
        data={"name": "</script>", "time": datetime.datetime(2021, 2, 1, 7, 15)},
    )
    assert rv == (
        'const data = {"name": "\\u003c/script\\u003e",'
        ' "time": "Mon, 01 Feb 2021 07:15:00 GMT"};'
    )


def test_json_customization(app, client):
    class X:  # noqa: B903, for Python2 compatibility
        def __init__(self, val):
            self.val = val

    class MyEncoder(flask.json.JSONEncoder):
        def default(self, o):
            if isinstance(o, X):
                return f"<{o.val}>"
            return flask.json.JSONEncoder.default(self, o)

    class MyDecoder(flask.json.JSONDecoder):
        def __init__(self, *args, **kwargs):
            kwargs.setdefault("object_hook", self.object_hook)
            flask.json.JSONDecoder.__init__(self, *args, **kwargs)

        def object_hook(self, obj):
            if len(obj) == 1 and "_foo" in obj:
                return X(obj["_foo"])
            return obj

    with pytest.deprecated_call():
        app.json_encoder = MyEncoder

    with pytest.deprecated_call():
        app.json_decoder = MyDecoder

    @app.route("/", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    with pytest.deprecated_call():
        rv = client.post(
            "/",
            data=flask.json.dumps({"x": {"_foo": 42}}),
            content_type="application/json",
        )
    assert rv.data == b'"<42>"'


def test_blueprint_json_customization(app, client):
    class X:
        __slots__ = ("val",)

        def __init__(self, val):
            self.val = val

    class MyEncoder(flask.json.JSONEncoder):
        def default(self, o):
            if isinstance(o, X):
                return f"<{o.val}>"

            return flask.json.JSONEncoder.default(self, o)

    class MyDecoder(flask.json.JSONDecoder):
        def __init__(self, *args, **kwargs):
            kwargs.setdefault("object_hook", self.object_hook)
            flask.json.JSONDecoder.__init__(self, *args, **kwargs)

        def object_hook(self, obj):
            if len(obj) == 1 and "_foo" in obj:
                return X(obj["_foo"])

            return obj

    bp = flask.Blueprint("bp", __name__)
    with pytest.deprecated_call():
        bp.json_encoder = MyEncoder

    with pytest.deprecated_call():
        bp.json_decoder = MyDecoder

    @bp.route("/bp", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    app.register_blueprint(bp)

    with pytest.deprecated_call():
        rv = client.post(
            "/bp",
            data=flask.json.dumps({"x": {"_foo": 42}}),
            content_type="application/json",
        )

    assert rv.data == b'"<42>"'


def test_json_provider_customization(app, client):
    class X:
        def __init__(self, val):
            self.val = val

    def default(o):
        if isinstance(o, X):
            return f"<{o.val}>"

        return DefaultJSONProvider.default(o)

    class CustomProvider(DefaultJSONProvider):
        def object_hook(self, obj):
            if len(obj) == 1 and "_foo" in obj:
                return X(obj["_foo"])

            return obj

        def loads(self, s, **kwargs):
            kwargs.setdefault("object_hook", self.object_hook)
            return super().loads(s, **kwargs)

    app.json = CustomProvider(app)
    app.json.default = default

    @app.route("/", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    rv = client.post(
        "/",
        data=flask.json.dumps({"x": {"_foo": 42}}),
        content_type="application/json",
    )
    assert rv.data == b'"<42>"'


def _has_encoding(name):
    try:
        import codecs

        codecs.lookup(name)
        return True
    except LookupError:
        return False


@pytest.mark.skipif(
    not _has_encoding("euc-kr"), reason="The euc-kr encoding is required."
)
def test_modified_url_encoding(app, client):
    class ModifiedRequest(flask.Request):
        url_charset = "euc-kr"

    app.request_class = ModifiedRequest
    app.url_map.charset = "euc-kr"

    @app.route("/")
    def index():
        return flask.request.args["foo"]

    rv = client.get("/", query_string={"foo": "정상처리"}, charset="euc-kr")
    assert rv.status_code == 200
    assert rv.get_data(as_text=True) == "정상처리"


def test_json_key_sorting(app, client):
    app.debug = True

    assert app.json.sort_keys
    d = dict.fromkeys(range(20), "foo")

    @app.route("/")
    def index():
        return flask.jsonify(values=d)

    rv = client.get("/")
    lines = [x.strip() for x in rv.data.strip().decode("utf-8").splitlines()]
    sorted_by_str = [
        "{",
        '"values": {',
        '"0": "foo",',
        '"1": "foo",',
        '"10": "foo",',
        '"11": "foo",',
        '"12": "foo",',
        '"13": "foo",',
        '"14": "foo",',
        '"15": "foo",',
        '"16": "foo",',
        '"17": "foo",',
        '"18": "foo",',
        '"19": "foo",',
        '"2": "foo",',
        '"3": "foo",',
        '"4": "foo",',
        '"5": "foo",',
        '"6": "foo",',
        '"7": "foo",',
        '"8": "foo",',
        '"9": "foo"',
        "}",
        "}",
    ]
    sorted_by_int = [
        "{",
        '"values": {',
        '"0": "foo",',
        '"1": "foo",',
        '"2": "foo",',
        '"3": "foo",',
        '"4": "foo",',
        '"5": "foo",',
        '"6": "foo",',
        '"7": "foo",',
        '"8": "foo",',
        '"9": "foo",',
        '"10": "foo",',
        '"11": "foo",',
        '"12": "foo",',
        '"13": "foo",',
        '"14": "foo",',
        '"15": "foo",',
        '"16": "foo",',
        '"17": "foo",',
        '"18": "foo",',
        '"19": "foo"',
        "}",
        "}",
    ]

    try:
        assert lines == sorted_by_int
    except AssertionError:
        assert lines == sorted_by_str


def test_html_method():
    class ObjectWithHTML:
        def __html__(self):
            return "<p>test</p>"

    result = json.dumps(ObjectWithHTML())
    assert result == '"<p>test</p>"'


def test_jsonify_decimal(app, client):
    from decimal import Decimal

    app.add_url_rule(
        "/", "index", lambda: flask.jsonify(x=Decimal("0.10"), y=[Decimal("1E+2")])
    )
    assert client.get("/").get_json() == {"x": "0.10", "y": ["1E+2"]}

    with app.app_context():
        assert flask.json.dumps(Decimal("3.14159265358979323846")) == (
            '"3.14159265358979323846"'
        )


def _record_kwargs(monkeypatch, name):
    calls = []
    original = getattr(flask.json._json, name)

    def wrapper(*args, **kwargs):
        calls.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(flask.json._json, name, wrapper)
    return calls


def test_default_loads_skips_noop_decoder(app, monkeypatch):
    calls = _record_kwargs(monkeypatch, "loads")

    with app.app_context():
        assert flask.json.loads('{"a": 1}') == {"a": 1}

    assert flask.json.loads('{"b": 2}') == {"b": 2}
    assert len(calls) == 2
    assert all("cls" not in kwargs for kwargs in calls)


def test_custom_decoder_still_passed(app, monkeypatch):
    class MyDecoder(flask.json.JSONDecoder):
        def __init__(self, *args, **kwargs):
            kwargs.setdefault("object_hook", lambda obj: {"hooked": True})
            super().__init__(*args, **kwargs)

    with pytest.deprecated_call():
        app.json_decoder = MyDecoder

    calls = _record_kwargs(monkeypatch, "loads")

    with app.app_context(), pytest.deprecated_call():
        assert flask.json.loads('{"a": 1}') == {"hooked": True}

    assert calls[0]["cls"] is MyDecoder


def test_stdlib_encoder_skips_cls(app, monkeypatch):
    import json as stdlib_json

    with pytest.deprecated_call():
        app.json_encoder = stdlib_json.JSONEncoder

    calls = _record_kwargs(monkeypatch, "dumps")

    with app.app_context(), pytest.deprecated_call():
        assert flask.json.dumps({"a": 1}) == '{"a": 1}'

    assert "cls" not in calls[0]


def test_default_provider_uses_default_function(app, monkeypatch):
    calls = _record_kwargs(monkeypatch, "dumps")

    with app.app_context():
        assert flask.json.dumps({"a": uuid.UUID(int=0)}) == (
            '{"a": "00000000-0000-0000-0000-000000000000"}'
        )

    assert "cls" not in calls[0]
    assert calls[0]["default"](uuid.UUID(int=0)) == str(uuid.UUID(int=0))


def test_dataclass_serialized(app, app_ctx):
    from dataclasses import dataclass

    @dataclass
    class Point:
        x: int
        y: int

    assert flask.json.loads(flask.json.dumps(Point(1, 2))) == {"x": 1, "y": 2}


@pytest.mark.parametrize(
    "call",
    [
        lambda: flask.json.dumps({}, encoding="utf-8"),
        lambda: flask.json.dump({}, io.StringIO(), encoding="utf-8"),
        lambda: flask.json.dump({}, io.BytesIO()),
    ],
)
def test_json_encoding_argument_removed(app, app_ctx, call):
    with pytest.raises(TypeError):
        call()


def test_json_load_utf8_bytes(app, app_ctx):
    data = '{"k": "\u00e9"}'.encode()
    assert flask.json.loads(data) == {"k": "\u00e9"}
    assert flask.json.load(io.BytesIO(data)) == {"k": "\u00e9"}


@pytest.mark.parametrize("data", ['{"a": "ä"}', '{"a": "ä"}'.encode()])
def test_loads_str_and_bytes(app, data):
    assert app.json.loads(data) == {"a": "ä"}

    with pytest.deprecated_call():
        assert json.loads(data, app=app) == {"a": "ä"}


def test_loads_type_hint_accepts_bytes():
    import typing as t

    hint = json.loads.__annotations__["s"]
    assert set(t.get_args(hint)) == {str, bytes}


class _ReprProvider(JSONProvider):
    """A minimal provider that only implements the core contract."""

    def dumps(self, obj, **kwargs):
        return f"dumped:{obj!r}"

    def loads(self, s, **kwargs):
        return {"loaded": s if isinstance(s, str) else s.decode()}


def test_custom_provider_class_used_everywhere():
    class App(flask.Flask):
        json_provider_class = _ReprProvider

    app = App(__name__)

    @app.route("/", methods=["POST"])
    def index():
        return flask.jsonify(flask.request.get_json())

    assert isinstance(app.json, _ReprProvider)

    with app.app_context():
        assert flask.json.dumps(1) == "dumped:1"
        assert flask.json.loads("x") == {"loaded": "x"}
        out = io.StringIO()
        flask.json.dump([1], out)
        assert out.getvalue() == "dumped:[1]"
        assert flask.json.load(io.StringIO("y")) == {"loaded": "y"}

    rv = app.test_client().post("/", data="z", content_type="application/json")
    assert rv.data == b"dumped:{'loaded': 'z'}"
    assert rv.mimetype == "application/json"


def test_base_provider_requires_core_methods(app):
    provider = JSONProvider(app)

    with pytest.raises(NotImplementedError):
        provider.dumps({})

    with pytest.raises(NotImplementedError):
        provider.loads("{}")


@pytest.mark.parametrize(
    ("args", "kwargs", "expect"),
    [((), {}, None), ((1,), {}, 1), ((1, 2), {}, [1, 2]), ((), {"a": 1}, {"a": 1})],
)
def test_provider_response_arguments(app, args, kwargs, expect):
    rv = app.json.response(*args, **kwargs)
    assert rv.mimetype == "application/json"
    assert app.json.loads(rv.data) == expect


def test_dumps_outside_app_context_uses_defaults():
    assert json.dumps({"b": uuid.UUID(int=0), "a": 1}) == (
        '{"a": 1, "b": "00000000-0000-0000-0000-000000000000"}'
    )

    with pytest.raises(TypeError):
        json.dumps(object())


def test_app_argument_deprecated(app):
    with pytest.deprecated_call():
        assert json.dumps({"a": 1}, app=app) == '{"a": 1}'


def test_htmlsafe_dumps_deprecated(app_ctx):
    with pytest.deprecated_call():
        assert json.htmlsafe_dumps("<") == '"\\u003c"'

    out = io.StringIO()

    with pytest.deprecated_call():
        json.htmlsafe_dump("<", out)

    assert out.getvalue() == '"\\u003c"'


def test_tojson_filter_uses_app_provider(app, app_ctx):
    app.json = _ReprProvider(app)
    rv = flask.render_template_string("{{ 1|tojson }}")
    assert rv == "dumped:1"


def test_test_client_response_json_uses_app_provider(app, client):
    @app.route("/")
    def index():
        return flask.jsonify(a=1)

    app.json = _ReprProvider(app)
    assert client.get("/").json == {"loaded": "dumped:{'a': 1}"}


def test_default_json_coder_attrs_usable(app):
    # Legacy extensions read the deprecated attributes and use them
    # without the app having customized them.
    import json as stdlib_json

    with pytest.deprecated_call():
        encoder = app.json_encoder

    with pytest.deprecated_call():
        decoder = app.json_decoder

    assert encoder is flask.json.JSONEncoder
    assert decoder is flask.json.JSONDecoder

    class LegacyEncoder(encoder):
        pass

    with pytest.deprecated_call():
        assert stdlib_json.dumps({"a": uuid.UUID(int=1)}, cls=LegacyEncoder) == (
            '{"a": "00000000-0000-0000-0000-000000000001"}'
        )

    with pytest.deprecated_call():
        assert stdlib_json.loads('{"a": 1}', cls=decoder) == {"a": 1}


def test_blueprint_json_coder_attrs_default_none(app, client):
    bp = flask.Blueprint("bp", __name__)

    with pytest.deprecated_call():
        assert bp.json_encoder is None

    with pytest.deprecated_call():
        assert bp.json_decoder is None

    class AppEncoder(flask.json.JSONEncoder):
        def default(self, o):
            return "app"

    class BpEncoder(flask.json.JSONEncoder):
        def default(self, o):
            return "bp"

    other = flask.Blueprint("other", __name__)

    with pytest.deprecated_call():
        app.json_encoder = AppEncoder
        bp.json_encoder = BpEncoder

    @bp.route("/bp")
    def bp_index():
        return flask.json.dumps(object())

    @other.route("/other")
    def other_index():
        return flask.json.dumps(object())

    @app.route("/")
    def index():
        return flask.json.dumps(object())

    app.register_blueprint(bp)
    app.register_blueprint(other)

    with pytest.deprecated_call():
        assert client.get("/bp").data == b'"bp"'
        assert client.get("/other").data == b'"app"'
        assert client.get("/").data == b'"app"'


def test_json_coder_attrs_reset_to_default(app, client):
    class AppEncoder(flask.json.JSONEncoder):
        def default(self, o):
            return "app"

    with pytest.deprecated_call():
        app.json_encoder = AppEncoder
        assert app.json_encoder is AppEncoder
        app.json_encoder = None
        assert app.json_encoder is flask.json.JSONEncoder

    @app.route("/")
    def index():
        return flask.json.dumps(uuid.UUID(int=1))

    assert client.get("/").data == b'"00000000-0000-0000-0000-000000000001"'
