import ast
import os
import subprocess
import sys
import typing as t

import pytest

import flask
from flask.ctx import _AppCtxGlobals
from flask.scaffold import Scaffold


def _hints(obj):
    return t.get_type_hints(obj, localns={"Response": flask.Response})


def _union_args(hint):
    return set(getattr(hint, "__args__", (hint,)))


def test_import_without_typing_noreturn():
    """Python 3.6.0 lacks typing names added in later releases. Load
    Flask's dependencies, then re-import Flask's own modules against a
    ``typing`` module that hides those names.
    """
    code = """
import sys, types, typing
import flask

for name in [m for m in sys.modules if m == "flask" or m.startswith("flask.")]:
    del sys.modules[name]

MISSING = {"NoReturn", "Deque", "Counter", "ChainMap", "AsyncGenerator",
           "OrderedDict", "Protocol", "Literal", "Final", "TypedDict", "ForwardRef"}

class Typing360(types.ModuleType):
    def __getattr__(self, name):
        if name in MISSING:
            raise AttributeError(name)
        return getattr(typing, name)

sys.modules["typing"] = Typing360("typing")
import flask
app = flask.Flask("x")
app.route("/")(lambda: "ok")
assert app.test_client().get("/").data == b"ok"
"""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.dirname(os.path.dirname(flask.__file__)), env.get("PYTHONPATH", "")]
    )
    subprocess.run([sys.executable, "-c", code], check=True, env=env)


def test_top_level_names_explicitly_exported():
    with open(flask.__file__, encoding="utf-8") as f:
        tree = ast.parse(f.read())

    imported = [
        alias
        for node in tree.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    ]
    assert imported
    assert [a.name for a in imported if a.asname != a.name] == []


def test_g_type_allows_arbitrary_attributes():
    hint = eval(flask.globals.__annotations__["g"], vars(flask.ctx))
    assert hint is _AppCtxGlobals

    with flask.Flask(__name__).app_context():
        flask.g.anything = 1
        assert flask.g.anything == 1

        with pytest.raises(AttributeError, match="has no attribute 'missing'"):
            flask.g.missing


@pytest.mark.parametrize(
    "owner, name",
    [
        (Scaffold, "before_request"),
        (Scaffold, "after_request"),
        (Scaffold, "teardown_request"),
        (Scaffold, "context_processor"),
        (Scaffold, "url_value_preprocessor"),
        (Scaffold, "url_defaults"),
        (flask.Flask, "before_first_request"),
        (flask.Flask, "teardown_appcontext"),
        (flask.Flask, "shell_context_processor"),
        (flask.Blueprint, "before_app_request"),
        (flask.Blueprint, "before_app_first_request"),
        (flask.Blueprint, "after_app_request"),
        (flask.Blueprint, "teardown_app_request"),
        (flask.Blueprint, "app_context_processor"),
        (flask.Blueprint, "app_url_value_preprocessor"),
        (flask.Blueprint, "app_url_defaults"),
    ],
)
def test_callback_decorators_preserve_type(owner, name):
    hints = _hints(getattr(owner, name))
    assert isinstance(hints["f"], t.TypeVar)
    assert hints["return"] is hints["f"]


@pytest.mark.parametrize(
    "owner, name, args",
    [
        (Scaffold, "route", ("/",)),
        (Scaffold, "get", ("/",)),
        (Scaffold, "post", ("/",)),
        (Scaffold, "put", ("/",)),
        (Scaffold, "delete", ("/",)),
        (Scaffold, "patch", ("/",)),
        (Scaffold, "endpoint", ("x",)),
        (Scaffold, "errorhandler", (404,)),
        (flask.Flask, "template_filter", ()),
        (flask.Flask, "template_test", ()),
        (flask.Flask, "template_global", ()),
        (flask.Blueprint, "app_template_filter", ()),
        (flask.Blueprint, "app_template_test", ()),
        (flask.Blueprint, "app_template_global", ()),
        (flask.Blueprint, "app_errorhandler", (404,)),
    ],
)
def test_decorator_factories_preserve_type(owner, name, args):
    ret = _hints(getattr(owner, name))["return"]
    params, result = ret.__args__[:-1], ret.__args__[-1]
    assert len(params) == 1
    assert isinstance(result, t.TypeVar)
    assert params[0] is result

    def func(*a):
        pass

    target = flask.Flask(__name__) if owner is not flask.Blueprint else None
    target = target or flask.Blueprint("bp", __name__)
    assert getattr(target, name)(*args)(func) is func


def test_send_file_hints():
    hints = _hints(flask.send_file)
    assert {os.PathLike, str, t.BinaryIO} <= _union_args(hints["path_or_file"])
    assert type(None) in _union_args(hints["download_name"])
    assert "attachment_filename" not in hints
    assert "cache_timeout" not in hints
    assert "add_etags" not in hints
    assert type(None) in _union_args(hints["mimetype"])
    assert {int, float, type(None)} <= _union_args(hints["last_modified"])
    max_age = _union_args(hints["max_age"])
    assert int in max_age and type(None) in max_age
    assert any(getattr(a, "__origin__", None) is not None for a in max_age)


def test_send_from_directory_hints():
    hints = _hints(flask.send_from_directory)
    assert {os.PathLike, str} <= _union_args(hints["directory"])
    assert {os.PathLike, str} <= _union_args(hints["path"])
    assert "filename" not in hints


def test_get_send_file_max_age_accepts_none():
    hints = _hints(Scaffold.get_send_file_max_age)
    assert type(None) in _union_args(hints["filename"])

    with flask.Flask(__name__).app_context() as ctx:
        assert ctx.app.get_send_file_max_age(None) is None


def test_stream_with_context_hints():
    hints = _hints(flask.stream_with_context)
    arg = _union_args(hints["generator_or_function"])
    assert t.Iterator[t.AnyStr] in arg
    assert hints["return"] == t.Iterator[t.AnyStr]


def test_request_hook_typing_allows_short_circuit():
    from flask.typing import BeforeRequestCallable
    from flask.typing import ResponseReturnValue

    *params, result = BeforeRequestCallable.__args__
    assert params == []
    assert result == t.Optional[ResponseReturnValue]

    for owner, name in [
        (Scaffold, "before_request"),
        (flask.Blueprint, "before_app_request"),
    ]:
        assert _hints(getattr(owner, name))["f"].__bound__ == BeforeRequestCallable


@pytest.mark.parametrize(
    "owner, name",
    [
        (flask.Flask, "before_first_request"),
        (flask.Blueprint, "before_app_first_request"),
        (Scaffold, "teardown_request"),
        (flask.Flask, "teardown_appcontext"),
        (flask.Blueprint, "teardown_app_request"),
    ],
)
def test_return_ignored_hooks_typed_as_none(owner, name):
    bound = _hints(getattr(owner, name))["f"].__bound__
    assert bound.__args__[-1] is type(None)


@pytest.mark.parametrize(
    "owner, name",
    [
        (flask.Flask, "template_filter"),
        (flask.Flask, "template_test"),
        (flask.Flask, "template_global"),
        (flask.Blueprint, "app_template_filter"),
        (flask.Blueprint, "app_template_test"),
        (flask.Blueprint, "app_template_global"),
    ],
)
def test_template_helpers_accept_any_signature(owner, name):
    ret = _hints(getattr(owner, name))["return"]
    bound = ret.__args__[-1].__bound__
    assert bound.__args__[0] is Ellipsis


def test_template_global_called_with_arguments(app):
    @app.template_global()
    def add(a, b=1):
        return a + b

    with app.app_context():
        assert flask.render_template_string("{{ add(2) }} {{ add(2, 3) }}") == "3 5"


@pytest.mark.parametrize(
    "owner, name", [(Scaffold, "errorhandler"), (flask.Blueprint, "app_errorhandler")]
)
def test_error_handler_typing_keeps_exception_type(owner, name):
    from flask.typing import ErrorHandlerCallable

    # The accepted handler takes any argument, so a handler typed for a
    # specific exception class, or a union of the classes it is
    # registered for, is valid, and decorating it returns that same type.
    assert ErrorHandlerCallable.__args__[0] is t.Any
    ret = _hints(getattr(owner, name))["return"]
    assert ret.__args__[0] is ret.__args__[-1]
    assert ret.__args__[-1].__bound__ == ErrorHandlerCallable


def test_error_handler_registration_behavior_unchanged(app, client):
    class Custom(Exception):
        pass

    @app.errorhandler(Custom)
    def handle(e: Custom):
        return "custom", 400

    @app.route("/")
    def index():
        raise Custom()

    with pytest.raises(KeyError, match="not a recognized HTTP error code"):
        app.register_error_handler(999, handle)

    assert client.get("/").status_code == 400


@pytest.mark.parametrize("owner", [flask.Flask, flask.Blueprint, Scaffold])
def test_static_folder_typing_accepts_pathlike(owner):
    hint = _hints(owner.__init__)["static_folder"]
    assert {os.PathLike, str, type(None)} <= _union_args(hint)


def test_static_folder_pathlike_matches_string(app):
    import pathlib

    root = os.path.dirname(__file__)
    by_str = flask.Flask(__name__, static_folder="static")
    by_path = flask.Flask(__name__, static_folder=pathlib.Path("static"))
    assert by_path.static_folder == by_str.static_folder == os.path.join(root, "static")
    assert by_path.static_url_path == by_str.static_url_path == "/static"

    rv = by_path.test_client().get("/static/index.html")
    assert rv.status_code == 200
    with open(os.path.join(root, "static", "index.html"), "rb") as f:
        assert rv.data == f.read()
    rv.close()

    bp = flask.Blueprint("bp", __name__, static_folder=pathlib.Path("static"))
    assert bp.static_folder == os.path.join(root, "static")


def test_register_error_handler_typing_accepts_exception_type():
    from werkzeug.datastructures import Headers

    hints = t.get_type_hints(
        Scaffold.register_error_handler,
        localns={
            "Response": flask.Response,
            "Headers": Headers,
            "WSGIApplication": t.Any,
        },
    )
    assert hints["f"].__args__[0] is t.Any
    assert t.Type[Exception] in _union_args(hints["code_or_exception"])
    assert int in _union_args(hints["code_or_exception"])

    class MyError(Exception):
        pass

    def handler(e: MyError) -> str:
        return "handled"

    app = flask.Flask(__name__)
    app.register_error_handler(MyError, handler)

    @app.route("/")
    def index():
        raise MyError()

    assert app.test_client().get("/").data == b"handled"


def test_one_error_handler_for_multiple_exceptions(app, client):
    class AError(Exception):
        pass

    class BError(Exception):
        pass

    @app.errorhandler(AError)
    @app.errorhandler(BError)
    def handle(e: t.Union[AError, BError]):
        return type(e).__name__

    @app.route("/<name>")
    def index(name):
        raise {"a": AError, "b": BError}[name]()

    assert client.get("/a").data == b"AError"
    assert client.get("/b").data == b"BError"


def test_context_exit_typing_allows_clean_exit():
    from contextlib import ExitStack

    from flask.ctx import AppContext
    from flask.ctx import RequestContext

    for cls in (AppContext, RequestContext):
        hints = _hints(cls.__exit__)
        for name in ("exc_type", "exc_value", "tb"):
            assert type(None) in _union_args(hints[name]), (cls, name)

    app = flask.Flask(__name__)

    with ExitStack() as stack:
        stack.enter_context(app.app_context())
        stack.enter_context(app.test_request_context("/x"))
        assert flask.request.path == "/x"

    assert not flask.has_app_context()


def test_after_request_typing_accepts_any_response_class():
    from flask.typing import AfterRequestCallable

    (param,), _ = AfterRequestCallable.__args__[:-1], AfterRequestCallable.__args__[-1]
    assert param is t.Any

    for owner, name in [
        (Scaffold, "after_request"),
        (flask.Blueprint, "after_app_request"),
    ]:
        assert _hints(getattr(owner, name))["f"].__bound__ == AfterRequestCallable


def test_after_this_request_preserves_type(app, client):
    hints = _hints(flask.after_this_request)
    assert isinstance(hints["f"], t.TypeVar)
    assert hints["return"] is hints["f"]

    class MyResponse(flask.Response):
        pass

    app.response_class = MyResponse

    @app.route("/")
    def index():
        def hook(response: MyResponse) -> MyResponse:
            response.headers["X-Hook"] = type(response).__name__
            return response

        assert flask.after_this_request(hook) is hook
        return "ok"

    assert client.get("/").headers["X-Hook"] == "MyResponse"


@pytest.mark.parametrize("owner", [Scaffold, flask.Flask, flask.Blueprint])
def test_add_url_rule_typed_as_returning_none(owner):
    assert _hints(owner.add_url_rule)["return"] is type(None)


def test_response_value_allows_typed_dict_list_and_iterators(app, client):
    from flask.typing import ResponseValue

    args = set(t.get_args(ResponseValue))
    assert {
        str,
        bytes,
        t.List[t.Any],
        t.Mapping[str, t.Any],
        t.Iterator[str],
        t.Iterator[bytes],
    } <= args

    if sys.version_info >= (3, 8):

        class User(t.TypedDict):
            name: str

        @app.route("/")
        def index() -> User:
            return User(name="flask")

        assert client.get("/").json == {"name": "flask"}


def test_werkzeug_requirement_floor():
    setup_py = os.path.join(os.path.dirname(__file__), os.pardir, "setup.py")

    with open(setup_py, encoding="utf-8") as f:
        assert '"Werkzeug>=2.2.2"' in f.read()
