import typing as t
from contextvars import ContextVar
from functools import partial

from werkzeug.local import LocalProxy

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Flask
    from .ctx import _AppCtxGlobals
    from .ctx import AppContext
    from .ctx import RequestContext
    from .sessions import SessionMixin
    from .wrappers import Request


class _FakeStack:
    """Compatibility object standing in for the removed
    ``LocalStack`` based context stacks. Every access emits a
    deprecation warning. The current context is stored in a
    :class:`~contextvars.ContextVar`.
    """

    def __init__(self, name: str, cv: ContextVar) -> None:
        self.name = name
        self.cv = cv

    def _warn(self) -> None:
        import warnings

        warnings.warn(
            f"'_{self.name}_ctx_stack' is deprecated and will be"
            " removed in Flask 2.4. Use 'g' to store data, or"
            f" '{self.name}_ctx' to access the current context.",
            DeprecationWarning,
            stacklevel=3,
        )

    def push(self, obj: t.Any) -> None:
        self._warn()
        self.cv.set(obj)

    def pop(self) -> t.Any:
        self._warn()
        ctx = self.cv.get(None)
        self.cv.set(None)
        return ctx

    @property
    def top(self) -> t.Optional[t.Any]:
        self._warn()
        return self.cv.get(None)


_no_app_msg = """\
Working outside of application context.

This typically means that you attempted to use functionality that needed
the current application. To solve this, set up an application context
with app.app_context(). See the documentation for more information.\
"""
_cv_app: ContextVar["AppContext"] = ContextVar("flask.app_ctx")
__app_ctx_stack = _FakeStack("app", _cv_app)

_no_req_msg = """\
Working outside of request context.

This typically means that you attempted to use functionality that needed
an active HTTP request. Consult the documentation on testing for
information about how to avoid this problem.\
"""
_cv_request: ContextVar["RequestContext"] = ContextVar("flask.request_ctx")
__request_ctx_stack = _FakeStack("request", _cv_request)

# Kept for compatibility with code that used the old private names.
_app_ctx_err_msg = _no_app_msg
_request_ctx_err_msg = _no_req_msg


def _lookup(cv: ContextVar, message: str, name: t.Optional[str] = None) -> t.Any:
    ctx = cv.get(None)

    if ctx is None:
        raise RuntimeError(message)

    if name is None:
        return ctx

    return getattr(ctx, name)


app_ctx: "AppContext" = LocalProxy(  # type: ignore[assignment]
    partial(_lookup, _cv_app, _no_app_msg)
)
current_app: "Flask" = LocalProxy(  # type: ignore[assignment]
    partial(_lookup, _cv_app, _no_app_msg, "app")
)
g: "_AppCtxGlobals" = LocalProxy(  # type: ignore[assignment]
    partial(_lookup, _cv_app, _no_app_msg, "g")
)
request_ctx: "RequestContext" = LocalProxy(  # type: ignore[assignment]
    partial(_lookup, _cv_request, _no_req_msg)
)
request: "Request" = LocalProxy(  # type: ignore[assignment]
    partial(_lookup, _cv_request, _no_req_msg, "request")
)
session: "SessionMixin" = LocalProxy(  # type: ignore[assignment]
    partial(_lookup, _cv_request, _no_req_msg, "session")
)


def __getattr__(name: str) -> t.Any:
    if name == "_app_ctx_stack":
        import warnings

        warnings.warn(
            "'_app_ctx_stack' is deprecated and will be removed in Flask 2.4.",
            DeprecationWarning,
            stacklevel=2,
        )
        return __app_ctx_stack

    if name == "_request_ctx_stack":
        import warnings

        warnings.warn(
            "'_request_ctx_stack' is deprecated and will be removed in Flask 2.4.",
            DeprecationWarning,
            stacklevel=2,
        )
        return __request_ctx_stack

    raise AttributeError(name)
