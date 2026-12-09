"""What Moseng's Hassan tells the artist.

Errors and warnings open a dialog (the traceback, when there is one, under
Details); everything else goes to the status bar. Nothing is printed in a
Houdini with a UI: on Windows a print opens the console window. Without a
UI (hython, batch, TOP work items) everything is printed.

    status(text)           the status bar
    info(text, details)    a dialog
    warning(text)          a dialog (the status bar inside `quiet()`)
    error(text, details)   a dialog
    choose(text, buttons)  a dialog with buttons: the index pressed (main
                           thread; without a UI the `close` choice)
    press(kwargs, call)    a button's callback: runs the asset's `call` and
                           shows what goes wrong as an error
"""

import contextlib
import threading
import traceback

import hou

TITLE = "Moseng's Hassan"
_quiet = 0


def _ui() -> bool:
    try:
        return hou.isUIAvailable()
    except Exception:
        return False


def has_ui() -> bool:
    """A Houdini with a UI (not hython / a batch or TOP work item)."""
    return _ui()


def _main(fn, *args) -> None:
    """Run `fn` on Houdini's main thread: now when already there."""
    if threading.current_thread() is threading.main_thread():
        fn(*args)
    else:
        import hdefereval
        hdefereval.executeDeferred(fn, *args)


def on_main(fn, *args) -> None:
    """Run `fn` on Houdini's main thread (now when already there)."""
    _main(fn, *args)


def status(text: str, title: str = TITLE, warning: bool = False) -> None:
    if not _ui():
        print("%s: %s" % (title, text))
        return
    severity = hou.severityType.Warning if warning else hou.severityType.Message
    _main(hou.ui.setStatusMessage, "%s: %s" % (title, text), severity)


def _dialog(text: str, title: str, severity, details: str) -> None:
    hou.ui.displayMessage(text, severity=severity, title=title, details=details or None,
                          details_label="Details" if details else None, details_expanded=False)


def info(text: str, title: str = TITLE, details: str = "") -> None:
    if not _ui():
        print("%s: %s" % (title, text) + ("\n" + details if details else ""))
    else:
        _main(_dialog, text, title, hou.severityType.Message, details)


def choose(text: str, buttons, title: str = TITLE, details: str = "", default: int = 0, close: int = -1) -> int:
    """A dialog with `buttons`; the index of the one pressed (`close` for the
    window's close button, negative counting from the end). Call it on the
    main thread. Without a UI the text is printed and `close` is the answer."""
    close = close % len(buttons)
    if not _ui():
        print("%s: %s" % (title, text))
        return close
    return hou.ui.displayMessage(text, buttons=tuple(buttons), severity=hou.severityType.Message,
                                 default_choice=default, close_choice=close, title=title,
                                 details=details or None, details_label="Details" if details else None,
                                 details_expanded=False)


def warning(text: str, title: str = TITLE, details: str = "") -> None:
    if not _ui():
        print("%s: WARNING: %s" % (title, text) + ("\n" + details if details else ""))
    elif _quiet:
        status(text, title, warning=True)
    else:
        _main(_dialog, text, title, hou.severityType.Warning, details)


def error(text: str, title: str = TITLE, details: str = "") -> None:
    if not _ui():
        print("%s: ERROR: %s" % (title, text) + ("\n" + details if details else ""))
    else:
        _main(_dialog, text, title, hou.severityType.Error, details)


def text_of(exc: BaseException) -> str:
    """The message of an exception, without hou's "The attempted operation
    failed." preamble."""
    if isinstance(exc, hou.Error):
        try:
            return exc.instanceMessage() or exc.description()
        except Exception:
            pass
    return str(exc) or type(exc).__name__


def report(exc: BaseException, title: str = TITLE, what: str = "") -> None:
    """An exception being handled, as an error with its traceback."""
    text = text_of(exc)
    error(what + ": " + text if what else text, title, traceback.format_exc())


@contextlib.contextmanager
def quiet():
    """Warnings go to the status bar meanwhile (a node being created, a
    scene being loaded); errors still open a dialog."""
    global _quiet
    _quiet += 1
    try:
        yield
    finally:
        _quiet -= 1


def press(kwargs: dict, call: str):
    """A button of a Hassan asset: its module's `call(node)`."""
    node = kwargs["node"]
    try:
        return getattr(node.hdaModule(), call)(node)
    except hou.OperationInterrupted:
        status("interrupted", node.type().description(), warning=True)
    except Exception as exc:
        report(exc, node.type().description())
