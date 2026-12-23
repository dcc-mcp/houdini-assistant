"""Exercise the installed adapter and shared host with no Houdini, Qt or network."""

import importlib
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from dcc_assistant_host import bundle, desktop, qt_assistant_panel, qt_layout, surface

import houdini_assistant as buddy


class ImportTests(unittest.TestCase):
    def test_import_and_unloaded_close_need_no_runtime(self):
        blocked = {
            name: None
            for name in (
                "hou",
                "qtpy",
                "auroraview",
                "auroraview_houdini",
                "dcc_mcp_houdini",
                "dcc_assistant_host",
                "dcc_assistant_host.qt_assistant_panel",
                "dcc_assistant_host.qt_layout",
            )
        }
        with patch.dict(sys.modules, blocked):
            sys.modules.pop("houdini_assistant")
            sys.modules.pop("houdini_assistant._host")
            module = importlib.import_module("houdini_assistant")
            self.assertEqual(module.__version__, "0.1.0")
            self.assertIs(module.create_interface, module.create_panel)
            module.close()
            for entry in (module.show, module.create_panel):
                with self.assertRaisesRegex(RuntimeError, "interactive Houdini"):
                    entry()


class Widget:
    """Keep close and native destruction separate, as with Qt's WA_DeleteOnClose."""

    def __init__(self, parent):
        self.parent = parent
        self.destroyed = Mock()
        self.setWindowFlag = Mock()
        self.setAttribute = Mock()
        self.setWindowTitle = Mock()
        self.show = Mock()
        self.raise_ = Mock()
        self.deleteLater = Mock()

    def close(self):
        self.closeEvent(None)

    def closeEvent(self, event):
        self.deleteLater()

    def destroy(self):
        self.destroyed.connect.call_args[0][0](self)


class HostTests(unittest.TestCase):
    def setUp(self):
        self.hou = Mock()
        self.hou.isUIAvailable.return_value = True
        self.get_owner = Mock(return_value=object())
        self.create_frontend = Mock(
            side_effect=lambda **kw: Mock(
                current_url=surface.assistant_entry_url(), is_loading=False
            )
        )
        self.adapter = SimpleNamespace(
            create_frontend=self.create_frontend, get_houdini_main_window=self.get_owner
        )
        self.timer = Mock()
        qt = SimpleNamespace(
            QtCore=SimpleNamespace(Qt=Mock(), QTimer=self.timer),
            QtWidgets=SimpleNamespace(QWidget=Widget, QVBoxLayout=Mock()),
        )
        self.start_patch(
            patch.dict(
                sys.modules,
                {
                    "hou": self.hou,
                    "qtpy": qt,
                    "auroraview": None,
                    "auroraview_houdini": self.adapter,
                    "dcc_mcp_houdini.server": None,
                },
            )
        )
        assets = tempfile.TemporaryDirectory()
        self.addCleanup(assets.cleanup)
        self.entry = Path(assets.name) / "index.html"
        self.entry.write_text("<p>Test entry</p>", encoding="utf-8")
        self.start_patch(patch.object(bundle, "packaged_entry", return_value=self.entry))
        self.fit = self.start_patch(patch.object(qt_layout, "fit_tool_window"))
        self.bridge = self.start_patch(patch.object(surface, "WebBridge"))
        self.make_panel = self.start_patch(
            patch.object(qt_assistant_panel, "create_panel", wraps=qt_assistant_panel.create_panel)
        )
        self.addCleanup(buddy.close)

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_batch_and_worker_thread_never_create_widgets(self):
        self.hou.isUIAvailable.return_value = False
        for entry in (buddy.show, buddy.create_panel):
            with self.assertRaisesRegex(RuntimeError, "interactive Houdini"):
                entry()
        self.hou.isUIAvailable.return_value = True
        with ThreadPoolExecutor(1) as pool:
            for entry in (buddy.show, buddy.create_panel):
                with self.assertRaisesRegex(RuntimeError, "main thread"):
                    pool.submit(entry).result()
        self.get_owner.assert_not_called()
        self.create_frontend.assert_not_called()
        self.make_panel.assert_not_called()

    def test_adapter_factory_gets_the_verified_file_and_only_child_options(self):
        parent = object()
        panel = buddy.create_panel(parent)
        self.addCleanup(panel.dispose)
        self.assertIs(panel.parent, parent)
        self.assertIs(self.make_panel.call_args[0][0], self.create_frontend)
        self.get_owner.assert_not_called()
        self.create_frontend.assert_called_once_with(
            frontend=self.entry,
            parent=panel,
            embed_mode="child",
            debug=False,
            allow_file_protocol=False,
            context_menu=False,
            allow_new_window=False,
            capture_file_drop=False,
        )

    def test_missing_adapter_or_bundle_does_not_open_any_view(self):
        with patch.dict(sys.modules, {"auroraview_houdini": None}):
            for entry in (buddy.show, buddy.create_panel):
                with self.assertRaises(ImportError):
                    entry()
        with patch.object(bundle, "packaged_entry", side_effect=bundle.NotReady("missing")):
            with self.assertRaises(bundle.NotReady):
                buddy.show()
        self.create_frontend.assert_not_called()
        self.assertIsNotNone(buddy.show().assistant)

    def test_float_requires_a_live_owner_but_teardown_does_not_import_hou(self):
        self.get_owner.side_effect = RuntimeError("Houdini's main window is not ready")
        with self.assertRaisesRegex(RuntimeError, "main window"):
            buddy.show()
        self.create_frontend.assert_not_called()
        self.get_owner.side_effect = None
        window = buddy.show()
        sys.modules["hou"] = None
        with ThreadPoolExecutor(1) as pool:
            with self.assertRaisesRegex(RuntimeError, "main thread"):
                pool.submit(buddy.close).result()
        self.assertIsNotNone(window.assistant)
        buddy.close()
        self.assertIsNone(window.assistant)
        window.deleteLater.assert_called_once_with()

    def test_live_local_context_and_session_identity(self):
        owner = object()
        panel = buddy.create_panel(parent=owner)
        self.addCleanup(panel.dispose)
        self.assertIs(panel.parent, owner)
        read_context = self.make_panel.call_args[1]["read_context"]
        self.assertIsNone(read_context().instance_id)
        server = SimpleNamespace(is_running=True, instance_id=None)
        adapter = SimpleNamespace(get_server=Mock(return_value=server))
        sys.modules["dcc_mcp_houdini.server"] = adapter
        identity = "ce40890f-70b7-4ac7-98e0-e684e5a40077"
        for invalid in (
            None,
            "ce40890f",
            identity.replace("-", ""),
            "00000000-0000-0000-0000-000000000000",
        ):
            server.instance_id = invalid
            self.assertIsNone(read_context().instance_id)
        server.instance_id = identity.upper()
        server.is_running = False
        self.assertIsNone(read_context().instance_id)
        tick = self.timer.return_value.timeout.connect.call_args[0][0]
        panel.assistant.host_shown()
        tick()
        self.bridge.assert_not_called()
        server.is_running = True
        tick()
        self.bridge.return_value.install.assert_called_once_with()
        args, kwargs = self.bridge.call_args
        self.assertEqual(args[2], identity)
        self.assert_session_binding(args[3], identity)
        self.assertEqual(kwargs["host_surface"], "houdini")
        self.assertIs(kwargs["read_context"], read_context)
        self.assertEqual(read_context().source, "houdini-panel")
        server.instance_id = "2f322fd4-46d6-4c32-98c5-dbd8ec1faa7c"
        self.assertEqual(read_context().instance_id, server.instance_id)
        adapter.get_server.side_effect = RuntimeError("unloading")
        self.assertIsNone(read_context().instance_id)
        panel.dispose()
        panel.dispose()
        self.bridge.return_value.close.assert_called_once_with()

    def assert_session_binding(self, session, identity):
        # Inspect the outgoing contract without opening a socket or reading user settings.
        snapshot = dict(
            agent={"id": "dcc-assistant", "name": "DCC Buddy"},
            sessions=[], sessionId=None, messages=[], runs=[],
        )
        with patch.object(desktop, "desktop_endpoint", return_value=12345), patch(
            "http.client.HTTPConnection"
        ) as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [
                json.dumps(dict(version=1, ok=True, data=data)).encode()
                for data in ({"grant": "a" * 64}, snapshot, {})
            ]
            view = session.call({"type": "read"})
            self.assertEqual(view["instanceId"], identity)
            self.assertEqual(view["agent"], snapshot["agent"])
            self.assertFalse(view["canSend"])
            self.assertNotIn("grant", view)
            session.close()
            requests = connection.return_value.request.call_args_list
        envelopes = [json.loads(request[0][2]) for request in requests]
        self.assertEqual(
            [item["operation"] for item in envelopes], ["bootstrap", "getSnapshot", "revoke"]
        )
        for envelope in envelopes:
            self.assertEqual(
                envelope["instance"],
                {"instanceId": identity, "pid": os.getpid(), "dccType": "houdini"},
            )

    def test_reuse_close_and_delayed_destruction(self):
        window = buddy.show()
        self.assertIs(window, buddy.show())
        self.get_owner.assert_called_once_with()
        self.create_frontend.assert_called_once()
        self.assertIs(window.parent, self.get_owner.return_value)
        self.hou.qt.mainWindow.assert_not_called()
        self.fit.assert_called_once_with(window, window.parent)
        self.assertEqual(window.raise_.call_count, 2)
        window.close()
        replacement = buddy.show()
        self.assertIsNot(window, replacement)
        window.destroy()
        self.assertIs(buddy.show(), replacement)
        buddy.close()
        buddy.close()
        self.assertIsNone(replacement.assistant)
        replacement.deleteLater.assert_called_once_with()
        new = buddy.show()
        replacement.destroy()
        self.assertIs(buddy.show(), new)
        new.destroy()
        self.assertIsNot(buddy.show(), new)

    def test_failed_setup_disposes_and_allows_retry(self):
        self.fit.side_effect = RuntimeError("fit failed")
        with self.assertRaisesRegex(RuntimeError, "fit failed"):
            buddy.show()
        failed = self.create_frontend.call_args[1]["parent"]
        self.assertIsNone(failed.assistant)
        failed.deleteLater.assert_called_once_with()
        self.fit.side_effect = None
        retry = buddy.show()
        failed.destroy()
        self.assertIs(retry, buddy.show())

    def test_native_pane_callbacks_are_independent_and_repeatable(self):
        resource = Path(buddy.__file__).parent / "houdini/python_panels/DccAssistant.pypanel"
        interface = ElementTree.parse(resource).find("interface")
        self.assertEqual(interface.get("label"), "DCC Buddy for Houdini")
        self.assertIsNotNone(interface.find("includeInToolbarMenu"))
        script = compile(interface.findtext("script"), str(resource), "exec")
        first, second = {}, {}
        exec(script, first)
        exec(script, second)
        self.create_frontend.assert_not_called()
        first["onActivateInterface"]()
        first["onDestroyInterface"]()
        panel = first["onCreateInterface"]()
        self.assertIs(panel, first["onCreateInterface"]())
        self.assertIsNone(panel.parent)
        other = second["onCreateInterface"]()
        self.assertIsNot(other, panel)
        panel.assistant.host_shown = Mock()
        first["onActivateInterface"]()
        panel.assistant.host_shown.assert_called_once_with()
        buddy.show()
        buddy.close()
        self.assertIsNotNone(panel.assistant)
        first["onDestroyInterface"]()
        first["onDestroyInterface"]()
        first["onActivateInterface"]()
        self.assertIsNone(panel.assistant)
        self.assertIsNotNone(other.assistant)
        self.assertIsNot(first["onCreateInterface"](), panel)
        first["onDestroyInterface"]()
        second["onDestroyInterface"]()
