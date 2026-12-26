import datetime
import io
import uuid

import pytest
from werkzeug.http import http_date

import flask
from flask import json
from flask.json.provider import DefaultJSONProvider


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

    with pytest.deprecated_call(match="JSON_AS_ASCII"):
        rv = flask.json.dumps("\N{SNOWMAN}")

    assert rv == expected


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


def test_json_encoder_decoder_deprecated(app, client):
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

    with pytest.deprecated_call(match="json_encoder"):
        app.json_encoder = MyEncoder

    with pytest.deprecated_call(match="json_decoder"):
        app.json_decoder = MyDecoder

    @app.route("/", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    with pytest.deprecated_call(match="json_encoder"):
        data = flask.json.dumps({"x": {"_foo": 42}}, app=app)

    with pytest.deprecated_call(match="json_decoder"):
        rv = client.post("/", data=data, content_type="application/json")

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

    with pytest.deprecated_call(match="json_encoder"):
        bp.json_encoder = MyEncoder

    with pytest.deprecated_call(match="json_decoder"):
        bp.json_decoder = MyDecoder

    @bp.route("/bp", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    app.register_blueprint(bp)

    with pytest.deprecated_call(match="json_"):
        rv = client.post(
            "/bp",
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


@pytest.mark.parametrize("value", ["0.1", "1.10", "-3.14159265358979323846", "1E+3"])
def test_jsonify_decimal(app, client, value):
    import decimal

    @app.route("/")
    def index():
        return flask.jsonify(value=decimal.Decimal(value), plain=1.5)

    rv = client.get("/")
    # Decimal is serialized as a string so no precision is lost.
    assert rv.get_json() == {"value": value, "plain": 1.5}


def test_dumps_decimal(app, app_ctx):
    import decimal

    assert json.dumps(decimal.Decimal("0.3")) == '"0.3"'
    assert json.dumps([decimal.Decimal("1.0"), 2]) == '["1.0", 2]'


def _capture_cls(monkeypatch, name):
    import json as _json

    seen = {}
    real = getattr(_json, name)

    def wrapper(*args, **kwargs):
        seen["cls"] = kwargs.get("cls", "unset")
        return real(*args, **kwargs)

    monkeypatch.setattr(_json, name, wrapper)
    return seen


def test_default_decoder_uses_builtin_fast_path(app, monkeypatch):
    seen = _capture_cls(monkeypatch, "loads")

    with app.app_context():
        assert flask.json.loads('{"a": 1}') == {"a": 1}

    assert seen["cls"] == "unset"

    assert flask.json.loads('{"a": 1}') == {"a": 1}
    assert seen["cls"] == "unset"


def test_default_provider_uses_builtin_encoder(app, monkeypatch):
    seen = _capture_cls(monkeypatch, "dumps")

    with app.app_context():
        assert flask.json.dumps({"a": 1}) == '{"a": 1}'

    assert seen["cls"] == "unset"


def test_default_encoder_keeps_flask_behavior(app, monkeypatch):
    seen = _capture_cls(monkeypatch, "dumps")

    with app.app_context():
        rv = flask.json.dumps(uuid.UUID(int=0))

    # The extra types are handled by the provider's default function
    # rather than a custom encoder class.
    assert seen["cls"] == "unset"
    assert rv == '"00000000-0000-0000-0000-000000000000"'


def test_custom_decoder_still_used(app, client):
    class Decoder(flask.json.JSONDecoder):
        def __init__(self, *args, **kwargs):
            kwargs["object_hook"] = lambda d: {"custom": d}
            super().__init__(*args, **kwargs)

    with pytest.deprecated_call(match="json_decoder"):
        app.json_decoder = Decoder

    bp = flask.Blueprint("bp", __name__)

    with pytest.deprecated_call(match="json_decoder"):
        bp.json_decoder = flask.json.JSONDecoder

    @app.route("/app", methods=["POST"])
    def app_view():
        return flask.jsonify(flask.request.get_json())

    @bp.route("/bp", methods=["POST"])
    def bp_view():
        return flask.jsonify(flask.request.get_json())

    app.register_blueprint(bp)

    with pytest.deprecated_call(match="json_decoder"):
        rv = client.post("/app", json={"a": 1})

    assert json.loads(rv.data) == {"custom": {"a": 1}}

    # The blueprint explicitly uses the default decoder.
    with pytest.deprecated_call(match="json_decoder"):
        rv = client.post("/bp", json={"a": 1})

    assert json.loads(rv.data) == {"a": 1}


@pytest.mark.parametrize("kind", ["encoder", "decoder"])
def test_app_json_class_default_accessible(app, kind):
    """Legacy extensions read ``app.json_encoder`` / ``app.json_decoder``
    even when the app never customized them; they get the default
    class with a deprecation warning."""
    expect = getattr(flask.json, f"JSON{kind.capitalize()}")

    with pytest.deprecated_call(match=f"json_{kind}"):
        assert getattr(app, f"json_{kind}") is expect


@pytest.mark.parametrize("kind", ["encoder", "decoder"])
def test_blueprint_json_class_default_none(kind):
    bp = flask.Blueprint("bp", __name__)

    with pytest.deprecated_call(match=f"json_{kind}"):
        assert getattr(bp, f"json_{kind}") is None


@pytest.mark.parametrize("kind", ["encoder", "decoder"])
def test_json_class_assign_and_read_back(app, kind):
    base = getattr(flask.json, f"JSON{kind.capitalize()}")
    custom = type("Custom", (base,), {})
    bp = flask.Blueprint("bp", __name__)

    for obj in (app, bp):
        with pytest.deprecated_call(match=f"json_{kind}"):
            setattr(obj, f"json_{kind}", custom)

        with pytest.deprecated_call(match=f"json_{kind}"):
            assert getattr(obj, f"json_{kind}") is custom

    # Resetting the app value to None falls back to the default class.
    with pytest.deprecated_call(match=f"json_{kind}"):
        setattr(app, f"json_{kind}", None)

    with pytest.deprecated_call(match=f"json_{kind}"):
        assert getattr(app, f"json_{kind}") is base


def test_reading_default_class_does_not_change_behavior(app, client):
    """Reading the deprecated attributes must not make the provider
    treat the default class as a customization (no warnings when
    dumping/loading, provider ``default`` still used)."""
    with pytest.deprecated_call():
        app.json_encoder
        app.json_decoder

    @app.route("/", methods=["POST"])
    def index():
        return flask.jsonify(flask.request.get_json())

    # filterwarnings=error: any deprecation warning here fails the test.
    rv = client.post("/", json={"a": 1})
    assert rv.get_json() == {"a": 1}

    with app.app_context():
        assert flask.json.dumps(uuid.UUID(int=0)) == (
            '"00000000-0000-0000-0000-000000000000"'
        )


def test_app_encoder_used_when_blueprint_not_customized(app, client):
    class Encoder(flask.json.JSONEncoder):
        def default(self, o):
            if isinstance(o, set):
                return sorted(o)
            return super().default(o)

    with pytest.deprecated_call():
        app.json_encoder = Encoder

    bp = flask.Blueprint("bp", __name__)

    @bp.route("/bp")
    def bp_view():
        return flask.json.dumps({1, 2})

    app.register_blueprint(bp)

    with pytest.deprecated_call(match="json_encoder"):
        rv = client.get("/bp")

    assert rv.data == b"[1, 2]"


def test_subclass_class_attribute_encoder():
    """``class MyFlask(Flask): json_encoder = ...`` keeps working."""

    class Encoder(flask.json.JSONEncoder):
        def default(self, o):
            if isinstance(o, set):
                return sorted(o)
            return super().default(o)

    class MyFlask(flask.Flask):
        json_encoder = Encoder

    app = MyFlask(__name__)

    with app.app_context(), pytest.deprecated_call(match="json_encoder"):
        assert flask.json.dumps({2, 1}) == "[1, 2]"

    # An instance assignment shadows the subclass class attribute.
    class Other(flask.json.JSONEncoder):
        def default(self, o):
            return "other"

    app.json_encoder = Other

    with app.app_context(), pytest.deprecated_call(match="json_encoder"):
        assert flask.json.dumps({2, 1}) == '"other"'


@pytest.mark.parametrize("func", ["dumps", "loads"])
def test_json_encoding_argument_removed(app, func):
    arg = {"a": 1} if func == "dumps" else '{"a": 1}'

    with app.app_context(), pytest.raises(TypeError):
        getattr(flask.json, func)(arg, encoding="utf-8")


def test_json_dump_binary_file_removed(app):
    with app.app_context(), pytest.raises(TypeError):
        flask.json.dump({"a": 1}, io.BytesIO())


def test_dataclass_always_supported(app):
    import dataclasses

    @dataclasses.dataclass
    class Point:
        x: int
        y: int

    with app.app_context():
        assert flask.json.loads(flask.json.dumps(Point(1, 2))) == {"x": 1, "y": 2}


@pytest.mark.parametrize("value", ['{"a": 1}', b'{"a": 1}'])
def test_loads_str_and_bytes(value):
    assert flask.json.loads(value) == {"a": 1}


def test_jsonify_no_args(app, app_ctx):
    # No arguments serializes None.
    assert flask.jsonify().data == b"null\n"


def test_app_json_provider_class(app_ctx):
    class CustomProvider(DefaultJSONProvider):
        sort_keys = False

        def response(self, *args, **kwargs):
            rv = super().response(*args, **kwargs)
            rv.headers["X-Provider"] = "custom"
            return rv

    class CustomFlask(flask.Flask):
        json_provider_class = CustomProvider

    app = CustomFlask(__name__)
    assert isinstance(app.json, CustomProvider)

    @app.route("/dict")
    def dict_view():
        return {"b": 1, "a": 2}

    @app.route("/list")
    def list_view():
        return [{"b": 1, "a": 2}]

    @app.route("/jsonify")
    def jsonify_view():
        return flask.jsonify(b=1, a=2)

    client = app.test_client()

    for url in ("/dict", "/jsonify"):
        rv = client.get(url)
        assert rv.headers["X-Provider"] == "custom"
        assert rv.data == b'{"b":1,"a":2}\n'

    rv = client.get("/list")
    assert rv.headers["X-Provider"] == "custom"
    assert rv.data == b'[{"b":1,"a":2}]\n'


def test_minimal_provider(app, client):
    # A provider only needs to implement dumps and loads.
    import json as _json

    calls = []

    class MinimalProvider(flask.json.provider.JSONProvider):
        def dumps(self, obj, **kwargs):
            calls.append("dumps")
            return _json.dumps(obj)

        def loads(self, s, **kwargs):
            calls.append("loads")
            return _json.loads(s)

    app.json = MinimalProvider(app)

    @app.route("/", methods=["POST"])
    def index():
        return flask.request.get_json()

    rv = client.post("/", json={"a": [1, 2]})
    assert rv.mimetype == "application/json"
    assert rv.get_json() == {"a": [1, 2]}
    assert "dumps" in calls and "loads" in calls

    with app.app_context():
        out = io.StringIO()
        flask.json.dump({"x": 1}, out)
        assert out.getvalue() == '{"x": 1}'
        assert flask.json.load(io.StringIO('{"y": 2}')) == {"y": 2}

    with pytest.raises(TypeError, match="args or kwargs"):
        app.json.response(1, a=2)


def test_base_provider_not_implemented(app):
    provider = flask.json.provider.JSONProvider(app)

    with pytest.raises(NotImplementedError):
        provider.dumps({})

    with pytest.raises(NotImplementedError):
        provider.loads("{}")


def test_provider_compact_and_debug(app, app_ctx):
    data = {"a": 1}
    assert app.json.response(data).data == b'{"a":1}\n'

    app.debug = True
    assert app.json.response(data).data == b'{\n  "a": 1\n}\n'

    app.json.compact = True
    assert app.json.response(data).data == b'{"a":1}\n'


@pytest.mark.parametrize(
    ("key", "value", "attr"),
    [
        ("JSON_SORT_KEYS", False, "sort_keys"),
        ("JSONIFY_PRETTYPRINT_REGULAR", True, "compact"),
        ("JSONIFY_MIMETYPE", "application/vnd.api+json", "mimetype"),
    ],
)
def test_deprecated_config_still_works(app, app_ctx, key, value, attr):
    app.config[key] = value

    with pytest.deprecated_call(match=f"app.json.{attr}"):
        rv = flask.jsonify({"b": 1, "a": 2})

    if key == "JSON_SORT_KEYS":
        assert rv.data == b'{"b":1,"a":2}\n'
    elif key == "JSONIFY_PRETTYPRINT_REGULAR":
        assert rv.data.startswith(b"{\n")
    else:
        assert rv.mimetype == value


def test_json_app_argument_deprecated(app):
    with pytest.deprecated_call(match="'app' parameter"):
        assert flask.json.dumps({"a": 1}, app=app) == '{"a": 1}'

    with pytest.deprecated_call(match="'app' parameter"):
        assert flask.json.loads('{"a": 1}', app=app) == {"a": 1}


def test_htmlsafe_dumps_deprecated():
    with pytest.deprecated_call(match="htmlsafe_dumps"):
        assert flask.json.htmlsafe_dumps("<a>") == '"\\u003ca\\u003e"'

    out = io.StringIO()

    with pytest.deprecated_call(match="htmlsafe_dump"):
        flask.json.htmlsafe_dump("<a>", out)

    assert out.getvalue() == '"\\u003ca\\u003e"'


def test_tojson_uses_app_provider(app, req_ctx):
    app.json.ensure_ascii = False
    rv = flask.render_template_string("{{ data|tojson }}", data="\N{SNOWMAN}")
    assert rv == '"\N{SNOWMAN}"'


def test_inherited_encoder_default_used(app, app_ctx):
    class Thing:
        pass

    class BaseEncoder(flask.json.JSONEncoder):
        def default(self, o):
            if isinstance(o, Thing):
                return "thing"

            return super().default(o)

    class ChildEncoder(BaseEncoder):
        pass

    with pytest.deprecated_call():
        app.json_encoder = ChildEncoder

    with pytest.deprecated_call():
        assert flask.json.dumps({"o": Thing()}) == '{"o": "thing"}'
