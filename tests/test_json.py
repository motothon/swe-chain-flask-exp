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

def test_tojson_uses_app_provider(app, req_ctx):
    app.json.ensure_ascii = False
    rv = flask.render_template_string("{{ data|tojson }}", data="\N{SNOWMAN}")
    assert rv == '"\N{SNOWMAN}"'


def test_removed_json_apis():
    for name in ("JSONEncoder", "JSONDecoder", "htmlsafe_dumps", "htmlsafe_dump"):
        assert not hasattr(flask.json, name), name

    for name in ("json_encoder", "json_decoder"):
        assert not hasattr(flask.Blueprint("bp", __name__), name), name


@pytest.mark.parametrize(
    "func, arg", [("dumps", {"a": 1}), ("loads", '{"a": 1}')]
)
def test_json_app_argument_removed(app, func, arg):
    with pytest.raises(TypeError):
        getattr(flask.json, func)(arg, app=app)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("JSON_AS_ASCII", False),
        ("JSON_SORT_KEYS", False),
        ("JSONIFY_PRETTYPRINT_REGULAR", True),
        ("JSONIFY_MIMETYPE", "application/vnd.api+json"),
    ],
)
def test_removed_json_config_keys_ignored(app, client, key, value):
    app.config[key] = value

    @app.route("/")
    def index():
        return flask.jsonify({"b": 1, "a": "\N{SNOWMAN}"})

    rv = client.get("/")
    assert rv.mimetype == "application/json"
    assert rv.data == b'{"a":"\\u2603","b":1}\n'
