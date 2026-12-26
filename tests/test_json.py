import datetime
import decimal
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


@pytest.mark.parametrize("value", ('{"a": [1, "\u00e9"]}', b'{"a": [1, "\xc3\xa9"]}'))
def test_loads_str_and_bytes(app, value):
    expect = {"a": [1, "\u00e9"]}
    assert json.loads(value) == expect

    with app.app_context():
        assert json.loads(value) == expect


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


def test_json_decimal():
    rv = flask.json.dumps(decimal.Decimal("0.003"))
    assert rv == '"0.003"'


def test_jsonify_decimal(app, client):
    @app.route("/")
    def index():
        return flask.jsonify(x=decimal.Decimal("1.10"), y=[decimal.Decimal("2")])

    assert client.get("/").get_json() == {"x": "1.10", "y": ["2"]}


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


def test_json_customization_deprecated_classes(app, client):
    class X:  # noqa: B903, for Python2 compatibility
        def __init__(self, val):
            self.val = val

    with pytest.deprecated_call():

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

        app.json_encoder = MyEncoder
        app.json_decoder = MyDecoder

    @app.route("/", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    with pytest.deprecated_call():
        rv = client.post(
            "/",
            data=json.dumps({"x": {"_foo": 42}}),
            content_type="application/json",
        )

    assert rv.data == b'"<42>"'


def test_blueprint_json_customization(app, client):
    class X:
        __slots__ = ("val",)

        def __init__(self, val):
            self.val = val

    with pytest.deprecated_call():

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
        bp.json_encoder = MyEncoder
        bp.json_decoder = MyDecoder

    @bp.route("/bp", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    app.register_blueprint(bp)

    with pytest.deprecated_call():
        rv = client.post(
            "/bp",
            data=json.dumps({"x": {"_foo": 42}}),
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


def _capture_json_kwargs(monkeypatch):
    import json as _json

    captured = {}
    real_dumps = _json.dumps
    real_loads = _json.loads

    def dumps(obj, **kwargs):
        captured["dumps"] = kwargs
        return real_dumps(obj, **kwargs)

    def loads(s, **kwargs):
        captured["loads"] = kwargs
        return real_loads(s, **kwargs)

    monkeypatch.setattr("flask.json._json.dumps", dumps)
    monkeypatch.setattr("flask.json._json.loads", loads)
    monkeypatch.setattr("flask.json.provider.json.dumps", dumps)
    monkeypatch.setattr("flask.json.provider.json.loads", loads)
    return captured


def test_default_decoder_not_passed(app, monkeypatch):
    captured = _capture_json_kwargs(monkeypatch)

    with app.app_context():
        assert flask.json.loads('{"a": 1}') == {"a": 1}

    assert "cls" not in captured["loads"]

    assert flask.json.loads('{"a": 1}') == {"a": 1}
    assert "cls" not in captured["loads"]


def test_default_encoder_not_passed(app, monkeypatch):
    captured = _capture_json_kwargs(monkeypatch)

    with app.app_context():
        assert flask.json.loads(flask.json.dumps({"a": 1})) == {"a": 1}

    assert "cls" not in captured["dumps"]
    assert captured["dumps"]["default"] is DefaultJSONProvider.default


def test_custom_json_classes_passed(app, monkeypatch):
    captured = _capture_json_kwargs(monkeypatch)

    with pytest.deprecated_call():

        class MyEncoder(flask.json.JSONEncoder):
            pass

        class MyDecoder(flask.json.JSONDecoder):
            pass

        app.json_encoder = MyEncoder
        app.json_decoder = MyDecoder

    with app.app_context(), pytest.deprecated_call():
        flask.json.loads(flask.json.dumps({"a": 1}))

    assert captured["dumps"]["cls"] is MyEncoder
    assert captured["loads"]["cls"] is MyDecoder


def test_jsonify_dataclass(app, client):
    from dataclasses import dataclass

    @dataclass
    class Point:
        x: int
        y: int

    @app.route("/")
    def index():
        return flask.jsonify(Point(1, 2))

    assert client.get("/").json == {"x": 1, "y": 2}
    assert app.json.dumps(Point(3, 4)) == '{"x": 3, "y": 4}'

    with pytest.deprecated_call(match="'app' parameter"):
        assert flask.json.dumps(Point(3, 4), app=app) == '{"x": 3, "y": 4}'


def test_json_encoding_argument_removed(app, app_ctx):
    with pytest.raises(TypeError):
        flask.json.dumps("a", encoding="utf-8")

    with pytest.raises(TypeError):
        flask.json.loads('"a"', encoding="utf-8")

    # UTF-8 bytes are still accepted when loading.
    assert flask.json.loads('"\u2603"'.encode()) == "\u2603"
    assert flask.json.load(io.BytesIO('"\u2603"'.encode())) == "\u2603"


def test_json_provider_class_on_app(app):
    class CustomProvider(DefaultJSONProvider):
        sort_keys = False

    class CustomFlask(flask.Flask):
        json_provider_class = CustomProvider

    custom = CustomFlask(__name__)
    assert isinstance(custom.json, CustomProvider)
    assert isinstance(app.json, DefaultJSONProvider)

    with custom.app_context():
        assert flask.json.dumps({"b": 1, "a": 2}) == '{"b": 1, "a": 2}'

    with app.app_context():
        assert flask.json.dumps({"b": 1, "a": 2}) == '{"a": 2, "b": 1}'


def test_custom_provider_used_everywhere(app, client):
    class UpperProvider(JSONProvider):
        def dumps(self, obj, **kwargs):
            return json_mod.dumps(obj, **kwargs).upper()

        def loads(self, s, **kwargs):
            data = json_mod.loads(s, **kwargs)

            if isinstance(data, dict):
                data["loaded_by"] = "upper"

            return data

    import json as json_mod

    app.json = UpperProvider(app)

    @app.route("/", methods=["POST"])
    def index():
        return {"data": flask.request.get_json()}

    @app.route("/jsonify")
    def jsonify():
        return flask.jsonify(value="x")

    @app.route("/list")
    def as_list():
        return ["a"]

    rv = client.post("/", json={"a": "b"})
    assert rv.mimetype == "application/json"
    assert rv.data == b'{"DATA": {"A": "B", "LOADED_BY": "UPPER"}}'
    assert client.get("/jsonify").data == b'{"VALUE": "X"}'
    assert client.get("/list").data == b'["A"]'
    # the test client response also parses with the app's provider
    assert client.get("/list").json == ["A"]

    with app.app_context():
        assert flask.json.dumps("a") == '"A"'
        assert flask.json.loads("{}") == {"loaded_by": "upper"}

        out = io.StringIO()
        flask.json.dump({"a": 1}, out)
        assert out.getvalue() == '{"A": 1}'
        out.seek(0)
        assert flask.json.load(out) == {"A": 1, "loaded_by": "upper"}

    # the template filter uses the provider too
    with app.app_context():
        assert flask.render_template_string("{{ 'a'|tojson }}") == '"A"'


def test_json_provider_response_args(app, app_ctx):
    assert app.json.response().get_json() is None
    assert app.json.response(1, 2).get_json() == [1, 2]
    assert app.json.response(a=1).get_json() == {"a": 1}

    with pytest.raises(TypeError):
        app.json.response(1, a=2)


def test_default_provider_compact_and_debug(app, app_ctx):
    data = {"a": 1}
    assert app.json.response(data).data == b'{"a":1}\n'

    app.debug = True
    assert app.json.response(data).data == b'{\n  "a": 1\n}\n'

    app.json.compact = True
    assert app.json.response(data).data == b'{"a":1}\n'


def test_deprecated_jsonify_config(app, app_ctx):
    app.config["JSONIFY_PRETTYPRINT_REGULAR"] = True
    app.config["JSONIFY_MIMETYPE"] = "application/vnd.api+json"

    with pytest.deprecated_call():
        rv = flask.jsonify({"a": 1})

    assert rv.mimetype == "application/vnd.api+json"
    assert rv.data == b'{\n  "a": 1\n}\n'


def test_deprecated_sort_keys_config(app, app_ctx):
    app.config["JSON_SORT_KEYS"] = False

    with pytest.deprecated_call(match="JSON_SORT_KEYS"):
        assert flask.json.dumps({"b": 1, "a": 2}) == '{"b": 1, "a": 2}'


def test_json_without_app_context():
    assert flask.json.dumps({"b": decimal.Decimal("1.5")}) == '{"b": "1.5"}'
    assert flask.json.loads('{"a": 1}') == {"a": 1}

    out = io.StringIO()
    flask.json.dump([1], out)
    out.seek(0)
    assert flask.json.load(out) == [1]


def test_htmlsafe_dumps_deprecated(app_ctx):
    with pytest.deprecated_call():
        assert flask.json.htmlsafe_dumps("<a>") == '"\\u003ca\\u003e"'

    out = io.StringIO()

    with pytest.deprecated_call():
        flask.json.htmlsafe_dump("<a>", out)

    assert out.getvalue() == '"\\u003ca\\u003e"'


def test_app_json_encoder_deprecated(app):
    with pytest.deprecated_call():
        assert app.json_encoder is flask.json.JSONEncoder

    with pytest.deprecated_call():
        assert app.json_decoder is flask.json.JSONDecoder


def test_app_json_encoder_set_deprecated(app):
    class MyEncoder(flask.json.JSONEncoder):
        pass

    class MyDecoder(flask.json.JSONDecoder):
        pass

    with pytest.deprecated_call():
        app.json_encoder = MyEncoder

    with pytest.deprecated_call():
        app.json_decoder = MyDecoder

    with pytest.deprecated_call():
        assert app.json_encoder is MyEncoder

    with pytest.deprecated_call():
        assert app.json_decoder is MyDecoder


def test_default_json_no_deprecation_warning(app, client):
    # filterwarnings=error would fail if the default provider warned
    # about the deprecated encoder/decoder when they were never set.
    @app.route("/", methods=["POST"])
    def index():
        return flask.jsonify(flask.json.loads(flask.json.dumps(flask.request.json)))

    rv = client.post("/", json={"a": [1, 2]})
    assert rv.json == {"a": [1, 2]}


def test_blueprint_json_encoder_precedence(app, client):
    with pytest.deprecated_call():

        class AppEncoder(flask.json.JSONEncoder):
            def default(self, o):
                return "app"

        class BPEncoder(flask.json.JSONEncoder):
            def default(self, o):
                return "bp"

        app.json_encoder = AppEncoder
        bp = flask.Blueprint("bp", __name__)
        other = flask.Blueprint("other", __name__)
        bp.json_encoder = BPEncoder

    @app.route("/app")
    def app_view():
        return flask.json.dumps(object())

    @bp.route("/bp")
    def bp_view():
        return flask.json.dumps(object())

    @other.route("/other")
    def other_view():
        return flask.json.dumps(object())

    app.register_blueprint(bp)
    app.register_blueprint(other)

    with pytest.deprecated_call():
        assert client.get("/app").data == b'"app"'

    with pytest.deprecated_call():
        assert client.get("/bp").data == b'"bp"'

    # a blueprint that doesn't set an encoder uses the app's
    with pytest.deprecated_call():
        assert client.get("/other").data == b'"app"'
