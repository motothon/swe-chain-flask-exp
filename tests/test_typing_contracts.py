"""Runtime checks of the public callback typing contracts. These pin
the shape of the aliases in ``flask.typing`` since a static type
checker is not part of the test run.
"""
import os
import typing as t

import pytest

import flask
from flask import typing as ft


def _return_type(alias):
    return alias.__args__[-1]


def test_error_handler_callable_accepts_any_exception_argument():
    # The argument is Any so a handler can annotate the specific
    # exception it handles, or a union when registered several times.
    assert ft.ErrorHandlerCallable.__args__[0] is t.Any
    assert _return_type(ft.ErrorHandlerCallable) == ft.ResponseReturnValue


def test_response_return_value_is_not_generic():
    # Subscripting ErrorHandlerCallable must only bind the exception.
    assert getattr(ft.ResponseReturnValue, "__parameters__", ()) == ()


def test_teardown_callable_returns_none():
    assert _return_type(ft.TeardownCallable) is type(None)


def test_before_request_may_return_response():
    assert _return_type(ft.BeforeRequestCallable) == t.Optional[
        ft.ResponseReturnValue
    ]
    assert _return_type(ft.BeforeFirstRequestCallable) is type(None)


def test_template_callables_accept_any_arguments():
    for alias in (
        ft.TemplateFilterCallable,
        ft.TemplateGlobalCallable,
        ft.TemplateTestCallable,
    ):
        assert alias.__args__[0] is Ellipsis


def test_static_folder_accepts_pathlike():
    for cls in (flask.Flask, flask.Blueprint):
        hint = cls.__init__.__annotations__["static_folder"]
        assert os.PathLike in hint.__args__
        assert str in hint.__args__
        assert type(None) in hint.__args__


def test_errorhandler_decorator_preserves_handler_type():
    from flask.scaffold import Scaffold
    from flask.scaffold import T_error_handler

    assert T_error_handler.__bound__ is ft.ErrorHandlerCallable
    ret = Scaffold.errorhandler.__annotations__["return"]
    assert ret.__args__ == (T_error_handler, T_error_handler)
    bp_ret = flask.Blueprint.app_errorhandler.__annotations__["return"]
    assert bp_ret.__args__ == (T_error_handler, T_error_handler)
    hints = Scaffold.register_error_handler.__annotations__
    assert "ErrorHandlerCallable" in str(hints["f"])


def test_same_handler_registered_for_multiple_exceptions():
    app = flask.Flask(__name__)

    @app.errorhandler(KeyError)
    @app.errorhandler(ValueError)
    def handle(e: t.Union[KeyError, ValueError]) -> ft.ResponseReturnValue:
        return type(e).__name__, 400

    @app.route("/<name>")
    def index(name):
        raise {"key": KeyError, "value": ValueError}[name]()

    client = app.test_client()
    assert client.get("/key").data == b"KeyError"
    assert client.get("/value").data == b"ValueError"


@pytest.mark.parametrize(
    "cls_name", ["flask.ctx.AppContext", "flask.ctx.RequestContext"]
)
def test_context_exit_accepts_none(cls_name):
    import importlib

    mod_name, _, attr = cls_name.rpartition(".")
    cls = getattr(importlib.import_module(mod_name), attr)
    hints = t.get_type_hints(cls.__exit__)

    for name in ("exc_type", "exc_value", "tb"):
        assert type(None) in hints[name].__args__


def test_client_exit_accepts_none():
    from flask.testing import FlaskClient

    hints = t.get_type_hints(FlaskClient.__exit__)

    for name in ("exc_type", "exc_value", "tb"):
        assert type(None) in hints[name].__args__


def test_contexts_work_with_exit_stack():
    from contextlib import ExitStack

    app = flask.Flask(__name__)

    with ExitStack() as stack:
        stack.enter_context(app.app_context())
        stack.enter_context(app.test_request_context("/x"))
        assert flask.request.path == "/x"

    assert not flask.has_request_context()
    assert not flask.has_app_context()


def test_specific_error_handler_runs_unchanged():
    app = flask.Flask(__name__)

    def handle_key_error(e: KeyError) -> ft.ResponseReturnValue:
        return f"key {e.args[0]}", 400

    app.register_error_handler(KeyError, handle_key_error)

    @app.route("/")
    def index():
        raise KeyError("x")

    rv = app.test_client().get("/")
    assert rv.status_code == 400
    assert rv.data == b"key x"
