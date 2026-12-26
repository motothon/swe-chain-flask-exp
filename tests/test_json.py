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


def test_json_sort_keys_config_deprecated(app, app_ctx):
    app.config["JSON_SORT_KEYS"] = False

    with pytest.deprecated_call(match="JSON_SORT_KEYS"):
        rv = flask.json.dumps({"b": 1, "a": 2})

    assert rv == '{"b": 1, "a": 2}'


def test_json_sort_keys_disabled(app, app_ctx):
    app.json.sort_keys = False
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


class X:  # noqa: B903
    def __init__(self, val):
        self.val = val


def _x_default(o):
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


def test_json_customization(app, client):
    app.json_provider_class = CustomProvider
    app.json = CustomProvider(app)
    app.json.default = _x_default

    @app.route("/", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    rv = client.post(
        "/",
        data=flask.json.dumps({"x": {"_foo": 42}}),
        content_type="application/json",
    )
    assert rv.data == b'"<42>"'


def test_json_provider_class_subclass(client):
    class MyFlask(flask.Flask):
        json_provider_class = CustomProvider

    app = MyFlask(__name__)
    assert isinstance(app.json, CustomProvider)
    app.json.default = _x_default

    @app.post("/")
    def index():
        return flask.jsonify(flask.request.get_json()["x"])

    rv = app.test_client().post("/", json={"x": {"_foo": 42}})
    assert rv.get_json() == "<42>"


def _make_legacy_classes():

    class MyEncoder(flask.json.JSONEncoder):
        def default(self, o):
            if isinstance(o, X):
                return f"<{o.val}>"

            return flask.json.JSONEncoder.default(self, o)

    class MyDecoder(flask.json.JSONDecoder):
        def __init__(self, *args, **kwargs):
            kwargs.setdefault("object_hook", self.object_hook)
            super().__init__(*args, **kwargs)

        def object_hook(self, obj):
            if len(obj) == 1 and "_foo" in obj:
                return X(obj["_foo"])

            return obj

    return MyEncoder, MyDecoder


def test_json_encoder_decoder_deprecated(app, client):
    MyEncoder, MyDecoder = _make_legacy_classes()

    with pytest.deprecated_call(match="app.json_encoder"):
        app.json_encoder = MyEncoder

    with pytest.deprecated_call(match="app.json_decoder"):
        app.json_decoder = MyDecoder

    with pytest.deprecated_call(match="app.json_encoder"):
        assert app.json_encoder is MyEncoder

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


def test_app_json_encoder_default_deprecated(app):
    with pytest.deprecated_call(match="app.json_encoder"):
        assert app.json_encoder is flask.json.JSONEncoder

    with pytest.deprecated_call(match="app.json_decoder"):
        assert app.json_decoder is flask.json.JSONDecoder


def test_json_encoder_class_deprecated():
    with pytest.deprecated_call(match="'JSONEncoder' is deprecated"):
        flask.json.JSONEncoder()

    with pytest.deprecated_call(match="'JSONDecoder' is deprecated"):
        flask.json.JSONDecoder()


def test_blueprint_json_customization(app, client):
    MyEncoder, MyDecoder = _make_legacy_classes()
    bp = flask.Blueprint("bp", __name__)

    with pytest.deprecated_call(match="bp.json_encoder"):
        bp.json_encoder = MyEncoder

    with pytest.deprecated_call(match="bp.json_decoder"):
        bp.json_decoder = MyDecoder

    with pytest.deprecated_call(match="bp.json_encoder"):
        assert bp.json_encoder is MyEncoder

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


def test_json_decimal():
    from decimal import Decimal

    assert flask.json.dumps(Decimal("0.003")) == '"0.003"'
    assert flask.json.dumps({"v": Decimal("1.10")}) == '{"v": "1.10"}'


def test_jsonify_decimal(app, client):
    from decimal import Decimal

    @app.route("/")
    def index():
        return flask.jsonify(value=Decimal("12.3456789012345678901234567890"))

    rv = client.get("/")
    assert rv.get_json() == {"value": "12.3456789012345678901234567890"}


def test_json_dataclass(app, app_ctx):
    import dataclasses

    @dataclasses.dataclass
    class Data:
        name: str
        value: int

    assert json.loads(json.dumps(Data("a", 1))) == {"name": "a", "value": 1}


def test_json_encoding_argument_removed(app, app_ctx):
    with pytest.raises(TypeError):
        json.dumps({"a": 1}, encoding="utf-8")

    with pytest.raises(TypeError):
        json.loads('{"a": 1}', encoding="utf-8")

    with pytest.raises(TypeError):
        json.dump({"a": 1}, io.StringIO(), encoding="utf-8")

    with pytest.raises(TypeError):
        json.load(io.StringIO('{"a": 1}'), encoding="utf-8")


def test_json_dump_binary_file_removed(app, app_ctx):
    with pytest.raises(TypeError):
        json.dump({"a": 1}, io.BytesIO())


@pytest.mark.parametrize("data", ['{"a": [1, "é"]}', '{"a": [1, "é"]}'.encode()])
def test_loads_str_and_bytes(app_ctx, data):
    assert flask.json.loads(data) == {"a": [1, "é"]}


def test_app_param_deprecated(app):
    with pytest.deprecated_call(match="'app' parameter"):
        assert flask.json.dumps({"a": 1}, app=app) == '{"a": 1}'

    with pytest.deprecated_call(match="'app' parameter"):
        assert flask.json.loads('{"a": 1}', app=app) == {"a": 1}

    out = io.StringIO()

    with pytest.deprecated_call(match="'app' parameter"):
        flask.json.dump({"a": 1}, out, app=app)

    out.seek(0)

    with pytest.deprecated_call(match="'app' parameter"):
        assert flask.json.load(out, app=app) == {"a": 1}


def test_no_app_fallback():
    # Without an app context, the standard library is used with the
    # default function for extra types.
    import decimal

    assert json.dumps({"b": decimal.Decimal("1.5")}) == '{"b": "1.5"}'
    assert json.loads('{"a": 1}') == {"a": 1}
    out = io.StringIO()
    json.dump([1], out)
    out.seek(0)
    assert json.load(out) == [1]


def test_htmlsafe_dumps_deprecated(app_ctx):
    with pytest.deprecated_call(match="'htmlsafe_dumps' is deprecated"):
        rv = flask.json.htmlsafe_dumps("</script>")

    assert rv == '"\\u003c/script\\u003e"'
    out = io.StringIO()

    with pytest.deprecated_call(match="'htmlsafe_dump' is deprecated"):
        flask.json.htmlsafe_dump("<a>", out)

    assert out.getvalue() == '"\\u003ca\\u003e"'


def test_dumps_loads_delegate_to_app_json(app, app_ctx):
    class Provider(JSONProvider):
        def dumps(self, obj, **kwargs):
            return "dumped"

        def loads(self, s, **kwargs):
            return "loaded"

    app.json = Provider(app)
    assert json.dumps({"a": 1}) == "dumped"
    assert json.loads("{}") == "loaded"
    out = io.StringIO()
    json.dump({"a": 1}, out)
    assert out.getvalue() == "dumped"
    assert json.load(io.StringIO("{}")) == "loaded"
    rv = flask.jsonify(1, 2)
    assert rv.mimetype == "application/json"
    assert rv.data == b"dumped"


def test_custom_provider_used_everywhere(app, client):
    class Provider(JSONProvider):
        def dumps(self, obj, **kwargs):
            return _json_lib_dumps(obj)

        def loads(self, s, **kwargs):
            data = _json_lib_loads(s)

            if isinstance(data, dict):
                data["provider"] = True

            return data

    app.json = Provider(app)

    @app.post("/")
    def index():
        return {"got": flask.request.get_json()}

    @app.get("/list")
    def list_view():
        return [1, 2]

    rv = client.post("/", json={"a": 1})
    assert rv.mimetype == "application/json"
    assert rv.get_json() == {"got": {"a": 1, "provider": True}, "provider": True}
    rv = client.get("/list")
    assert rv.get_json() == [1, 2]

    with app.test_request_context():
        rv = flask.render_template_string("{{ x|tojson }}", x={"b": "<"})

    assert rv == '{"b": "\\u003c"}'


def _json_lib_dumps(obj):
    import json as _json

    return _json.dumps(obj)


def _json_lib_loads(s):
    import json as _json

    return _json.loads(s)


def test_response_args_and_kwargs(app):
    rv = app.json.response()
    assert rv.get_json() is None
    assert app.json.response(1, 2).get_json() == [1, 2]
    assert app.json.response(a=1).get_json() == {"a": 1}
    assert app.json.response([1]).get_json() == [1]

    with pytest.raises(TypeError, match="args or kwargs"):
        app.json.response(1, a=2)


def test_base_provider_not_implemented(app):
    provider = JSONProvider(app)

    with pytest.raises(NotImplementedError):
        provider.dumps({})

    with pytest.raises(NotImplementedError):
        provider.loads("{}")


def test_jsonify_list_from_view(app, client):
    @app.route("/")
    def index():
        return flask.jsonify([1, "a"])

    rv = client.get("/")
    assert rv.get_json() == [1, "a"]


def test_legacy_extension_reads_default_without_customization(app, client):
    # Extensions may read the deprecated attributes to build their own
    # encoder; this must work even if the app never assigned them.
    with pytest.deprecated_call(match="app.json_encoder"):
        cls = app.json_encoder

    with pytest.deprecated_call():
        assert json.loads(json.dumps({"a": 1}, cls=cls)) == {"a": 1}

    # Default JSON behavior remains active without deprecation warnings.
    @app.route("/")
    def index():
        return flask.jsonify(a=decimal.Decimal("1.5"))

    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        rv = client.get("/")

    assert rv.json == {"a": "1.5"}


def test_app_json_encoder_reset_to_none_uses_default(app):
    MyEncoder, _ = _make_legacy_classes()

    with pytest.deprecated_call():
        app.json_encoder = MyEncoder
        app.json_encoder = None

    with pytest.deprecated_call(match="app.json_encoder"):
        assert app.json_encoder is flask.json.JSONEncoder

    with app.app_context():
        assert flask.json.dumps(decimal.Decimal("2")) == '"2"'


def test_blueprint_json_encoder_default_is_none():
    bp = flask.Blueprint("bp", __name__)

    with pytest.deprecated_call(match="bp.json_encoder"):
        assert bp.json_encoder is None

    with pytest.deprecated_call(match="bp.json_decoder"):
        assert bp.json_decoder is None


def test_blueprint_override_takes_precedence_over_app(app, client):
    MyEncoder, _ = _make_legacy_classes()

    class AppEncoder(flask.json.JSONEncoder):
        def default(self, o):
            return "app"

    with pytest.deprecated_call():
        app.json_encoder = AppEncoder

    bp = flask.Blueprint("bp", __name__)

    with pytest.deprecated_call():
        bp.json_encoder = MyEncoder

    @bp.route("/bp")
    def bp_index():
        return flask.json.dumps(X(42))

    other = flask.Blueprint("other", __name__)

    @other.route("/other")
    def other_index():
        return flask.json.dumps(X(42))

    @app.route("/")
    def index():
        return flask.json.dumps(X(42))

    app.register_blueprint(bp)
    app.register_blueprint(other)

    with pytest.deprecated_call():
        assert client.get("/bp").data == b'"<42>"'

    with pytest.deprecated_call():
        assert client.get("/other").data == b'"app"'

    with pytest.deprecated_call():
        assert client.get("/").data == b'"app"'


def test_subclass_class_attribute_json_encoder(client):
    MyEncoder, MyDecoder = _make_legacy_classes()

    class MyFlask(flask.Flask):
        json_encoder = MyEncoder
        json_decoder = MyDecoder

    app = MyFlask(__name__)

    @app.route("/", methods=["POST"])
    def index():
        return flask.json.dumps(flask.request.get_json()["x"])

    with pytest.deprecated_call():
        rv = app.test_client().post(
            "/",
            data=json.dumps({"x": {"_foo": 42}}),
            content_type="application/json",
        )

    assert rv.data == b'"<42>"'


def test_blueprint_subclass_class_attribute_json_encoder(app, client):
    MyEncoder, _ = _make_legacy_classes()

    class MyBlueprint(flask.Blueprint):
        json_encoder = MyEncoder

    bp = MyBlueprint("bp", __name__)

    @bp.route("/bp")
    def index():
        return flask.json.dumps(X(42))

    app.register_blueprint(bp)

    with pytest.deprecated_call():
        assert client.get("/bp").data == b'"<42>"'


def test_subclass_class_attribute_then_instance_assignment():
    MyEncoder, _ = _make_legacy_classes()

    class OtherEncoder(flask.json.JSONEncoder):
        def default(self, o):
            return "other"

    class MyFlask(flask.Flask):
        json_encoder = OtherEncoder

    app = MyFlask(__name__)
    app.json_encoder = MyEncoder

    with app.app_context(), pytest.deprecated_call():
        assert flask.json.dumps(X(42)) == '"<42>"'
