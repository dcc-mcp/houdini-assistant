"""Houdini owns pane widgets. Only the floating tool belongs to this module."""

import threading
import weakref
from functools import partial

_window = None


def _require_main_thread():
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("DCC Buddy must run on Houdini's main thread")


def _require_interactive_host():
    _require_main_thread()
    try:
        import hou
    except ImportError as exc:
        raise RuntimeError("DCC Buddy requires an interactive Houdini session") from exc
    if not hou.isUIAvailable():
        raise RuntimeError("DCC Buddy requires an interactive Houdini session")


def _read_context():
    from dcc_assistant_host.qt_assistant_panel import read_server_context

    return read_server_context("dcc_mcp_houdini.server", "houdini")


def create_panel(parent=None):
    """Create one widget for a Houdini Python Panel on the UI thread."""
    _require_interactive_host()
    return _make_panel(parent)


def _make_panel(parent):
    from auroraview_houdini import create_frontend
    from dcc_assistant_host.qt_assistant_panel import create_panel as make_panel

    return make_panel(create_frontend, read_context=_read_context, parent=parent)


def _forget_window(reference, *_):
    global _window
    # A prior WA_DeleteOnClose window may be destroyed after its replacement opens.
    if _window is reference():
        _window = None


def show():
    """Show or raise this process's floating DCC Buddy tool on the UI thread."""
    global _window
    _require_interactive_host()
    window = _window
    first_open = window is None or window.assistant is None
    if first_open:
        from auroraview_houdini import get_houdini_main_window
        from dcc_assistant_host.qt_assistant_panel import configure_tool_window
        from dcc_assistant_host.qt_layout import fit_tool_window

        owner = get_houdini_main_window()
        window = _make_panel(owner)
    try:
        if first_open:
            on_destroyed = partial(_forget_window, weakref.ref(window))
            configure_tool_window(window, "DCC Buddy for Houdini", on_destroyed)
            _window = window
        window.show()
        if first_open:
            # Houdini 21 can reset the initial native size during show. Fit only once.
            fit_tool_window(window, owner)
        window.assistant.host_shown()
        window.raise_()
        return window
    except Exception:
        if _window is window:
            _window = None
        try:
            window.dispose()
        finally:
            window.deleteLater()
        raise


def close():
    """Dispose the floating tool, leaving host-owned panes and services alone."""
    global _window
    if _window is None:
        return
    _require_main_thread()
    window, _window = _window, None
    if window.assistant is None:
        return
    try:
        window.dispose()
    finally:
        window.close()
