from __future__ import annotations

import inspect
import typing as t

from blinker import Namespace as _BlinkerNamespace
from blinker import NamedSignal as _BlinkerNamedSignal
from blinker import Signal as _BlinkerSignal

# Blinker >= 1.6 handles ``_async_wrapper`` itself.
_native_async = "_async_wrapper" in inspect.signature(_BlinkerSignal.send).parameters


class _FlaskSignal(_BlinkerNamedSignal):
    """A named signal whose ``send`` accepts ``_async_wrapper``, used to
    call receivers that are coroutine functions synchronously.
    """

    def send(  # type: ignore[override]
        self,
        *sender: t.Any,
        _async_wrapper: t.Callable[..., t.Any] | None = None,
        **kwargs: t.Any,
    ) -> list[tuple[t.Callable[..., t.Any], t.Any]]:
        if _native_async:
            return super().send(*sender, _async_wrapper=_async_wrapper, **kwargs)

        if _async_wrapper is None:
            return super().send(*sender, **kwargs)

        if len(sender) > 1:
            raise TypeError(
                f"send() accepts only one positional argument, {len(sender)} given"
            )

        sender_obj = sender[0] if sender else None
        results = []

        for receiver in self.receivers_for(sender_obj):
            if inspect.iscoroutinefunction(receiver):
                receiver = _async_wrapper(receiver)

            results.append((receiver, receiver(sender_obj, **kwargs)))

        return results


class _FlaskNamespace(_BlinkerNamespace):
    def signal(self, name: str, doc: str | None = None) -> _FlaskSignal:
        try:
            return self[name]  # type: ignore[no-any-return]
        except KeyError:
            return self.setdefault(name, _FlaskSignal(name, doc))  # type: ignore


# This namespace is only for signals provided by Flask itself.
_signals = _FlaskNamespace()

template_rendered = _signals.signal("template-rendered")
before_render_template = _signals.signal("before-render-template")
request_started = _signals.signal("request-started")
request_finished = _signals.signal("request-finished")
request_tearing_down = _signals.signal("request-tearing-down")
got_request_exception = _signals.signal("got-request-exception")
appcontext_tearing_down = _signals.signal("appcontext-tearing-down")
appcontext_pushed = _signals.signal("appcontext-pushed")
appcontext_popped = _signals.signal("appcontext-popped")
message_flashed = _signals.signal("message-flashed")


def __getattr__(name: str) -> t.Any:
    if name == "signals_available":
        import warnings

        warnings.warn(
            "The 'signals_available' attribute is deprecated and will be removed"
            " in Flask 2.4. Signals are always available.",
            DeprecationWarning,
            stacklevel=2,
        )
        return True

    raise AttributeError(name)
