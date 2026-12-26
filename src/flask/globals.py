import typing as t
from contextvars import ContextVar

from werkzeug.local import LocalProxy

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Flask
    from .ctx import _AppCtxGlobals
    from .ctx import AppContext
    from .ctx import RequestContext
    from .sessions import SessionMixin
    from .wrappers import Request


class _FakeStack:
    """Deprecated stand-in for the removed ``LocalStack`` objects. Reads
    and writes go to the context var that holds the current context.
    """

    def __init__(self, name: str, cv: ContextVar) -> None:
        self.name = name
        self.cv = cv

    def _warn(self) -> None:
        import warnings

        warnings.warn(
            f"'_{self.name}_ctx_stack' is deprecated and will be"
            " removed in Flask 2.3. Use 'g' to store data, or"
            f" '{self.name}_ctx' to access the current context.",
            DeprecationWarning,
            stacklevel=3,
        )

    @property
    def top(self) -> t.Optional[t.Any]:
        self._warn()
        return self.cv.get(None)

    def push(self, obj: t.Any) -> None:
        self._warn()
        self.cv.set(obj)

    def pop(self) -> t.Any:
        self._warn()
        ctx = self.cv.get(None)
        self.cv.set(None)
        return ctx


_no_app_msg = """\
Working outside of application context.

This typically means that you attempted to use functionality that needed
to interface with the current application object in some way. To solve
this, set up an application context with app.app_context().  See the
documentation for more information.\
"""
_cv_app: ContextVar["AppContext"] = ContextVar("flask.app_ctx")
__app_ctx_stack = _FakeStack("app", _cv_app)

_no_req_msg = """\
Working outside of request context.

This typically means that you attempted to use functionality that needed
an active HTTP request.  Consult the documentation on testing for
information about how to avoid this problem.\
"""
_cv_request: ContextVar["RequestContext"] = ContextVar("flask.request_ctx")
__request_ctx_stack = _FakeStack("request", _cv_request)

# Kept for code that imported the old private names.
_app_ctx_err_msg = _no_app_msg
_request_ctx_err_msg = _no_req_msg


def _get_app_ctx() -> "AppContext":
    ctx = _cv_app.get(None)
    if ctx is None:
        raise RuntimeError(_no_app_msg)
    return ctx


def _get_req_ctx() -> "RequestContext":
    ctx = _cv_request.get(None)
    if ctx is None:
        raise RuntimeError(_no_req_msg)
    return ctx


app_ctx: "AppContext" = LocalProxy(_get_app_ctx)  # type: ignore
current_app: "Flask" = LocalProxy(lambda: _get_app_ctx().app)  # type: ignore
g: "_AppCtxGlobals" = LocalProxy(lambda: _get_app_ctx().g)  # type: ignore
request_ctx: "RequestContext" = LocalProxy(_get_req_ctx)  # type: ignore
request: "Request" = LocalProxy(lambda: _get_req_ctx().request)  # type: ignore
session: "SessionMixin" = LocalProxy(lambda: _get_req_ctx().session)  # type: ignore


def __getattr__(name: str) -> t.Any:
    if name == "_app_ctx_stack":
        import warnings

        warnings.warn(
            "'_app_ctx_stack' is deprecated and will be removed in Flask 2.3.",
            DeprecationWarning,
            stacklevel=2,
        )
        return __app_ctx_stack

    if name == "_request_ctx_stack":
        import warnings

        warnings.warn(
            "'_request_ctx_stack' is deprecated and will be removed in Flask 2.3.",
            DeprecationWarning,
            stacklevel=2,
        )
        return __request_ctx_stack

    raise AttributeError(name)
