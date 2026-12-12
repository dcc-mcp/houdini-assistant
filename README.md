# DCC Buddy for Houdini

`houdini-assistant` 0.1.0 adds a native Python Panel and a reusable floating
window to an interactive Houdini session. Importing `houdini_assistant` is safe
in ordinary Python and batch Houdini. It opens no window and starts no service.

## Requirements

- Use Houdini with Python 3.7 or later and its own Qt and PySide libraries.
  The installation below targets Windows x64. Choose a Core wheel matching
  the Python ABI inside Houdini.
- The two direct dependencies are `dcc-assistant-host==0.1.0` with its
  verified offline web assets and the
  [try-auroraview Houdini adapter](https://github.com/try-auroraview/auroraview-houdini)
  `auroraview-houdini==0.0.0.dev1`. This adapter is a local candidate built
  from the checkout with `get_houdini_main_window()`. The older `dev0` wheel
  lacks the owner accessor.
- The offline runtime uses `auroraview==0.5.11` and `QtPy==2.4.3`. For Python
  3.8 or later include `packaging==26.2`. For Python 3.7 include
  `packaging==23.2` and `typing-extensions==4.7.1`.
- For a connected conversation, register `dcc-mcp-houdini` in **this Houdini
  process**. Configure the local Gateway, a model provider and either a
  compatible DCC-MCP Desktop or the DCC Buddy service. The host and service
  must share the same per-user `CUEMESH_HOME`. See the
  [shared host setup](https://github.com/dcc-mcp/dcc-assistant-host#install).

## Install

Use the distribution installer if available. For a manual offline installation,
put the `houdini-assistant==0.1.0` wheel and the exact dependencies listed
above in a trusted `wheelhouse`, one wheel per dependency. Use a Python
interpreter matching Houdini to install everything into a new dedicated
directory.

```sh
python -m pip install --no-index --find-links ./wheelhouse --target ./dcc-buddy/python houdini-assistant==0.1.0 auroraview==0.5.11 QtPy==2.4.3
```

The installer should preserve this layout under the chosen installation root.
The diagram omits distribution metadata and transitive dependencies.

```text
dcc-buddy/
  python/
    auroraview/
    auroraview_houdini/
    qtpy/
    dcc_assistant_host/
      _web/
    houdini_assistant/
      __init__.py
      _host.py
      houdini/
        python_panels/
          DccAssistant.pypanel
```

For a per-profile setup, place the `dcc-buddy` directory under
`$HOUDINI_USER_PREF_DIR` and save this JSON as
`$HOUDINI_USER_PREF_DIR/packages/dcc-buddy.json`. For a managed installation,
replace the two directory prefixes with the actual installation location.

```json
{
  "env": [
    {"PYTHONPATH": {"method": "prepend", "value": "$HOUDINI_USER_PREF_DIR/dcc-buddy/python"}}
  ],
  "hpath": "$HOUDINI_USER_PREF_DIR/dcc-buddy/python/houdini_assistant/houdini"
}
```

For a launcher-managed setup, prepend the same two directories to
`PYTHONPATH` and `HOUDINI_PATH`, respectively, before starting Houdini.
Preserve existing paths and Houdini's default search path (`&`). Choose one
registration method and remove any previous preview registration. Saved
preview layouts may need to reselect the new `DccBuddy` interface. Houdini
looks for `python_panels` beneath each Houdini path entry. See the SideFX
[package reference](https://www.sidefx.com/docs/houdini/ref/plugins.html) and
[Python Panel file discovery](https://www.sidefx.com/docs/houdini/ref/windows/pythonpaneleditor.html).

## Use

Restart Houdini and choose **DCC Buddy for Houdini** in the Python Panel menu.
Each pane owns its widget. For a floating tool, run the following from the
Houdini Python Shell or a Python shelf tool on the main thread.

```python
import houdini_assistant

window = houdini_assistant.show()
```

Calling `show()` again raises the same tool and preserves its size. Call
`houdini_assistant.close()` to release the floating tool. It is safe to call
more than once. For embedding, `create_panel(parent=None)` returns a new
widget. The original `create_interface` name is also available. The bundled
panel calls `widget.assistant.host_shown()` on activation and `widget.dispose()`
on destruction. Custom owners must provide the same lifecycle.

The floating tool obtains its owner from
`auroraview_houdini.get_houdini_main_window()`. Both entry points pass
`auroraview_houdini.create_frontend` to the shared host. The shared host
verifies the local `index.html`, creates the surrounding panel and manages
session binding. The adapter constructs a Qt child with the panel as its
parent and serves the file from `https://auroraview.localhost/index.html`
with its containing directory as the asset root. Developer tools, context
menus, file URLs, new windows and file drops are disabled. No generic window
management API is installed.

## Connection limits

The panel observes the already loaded `dcc_mcp_houdini.server.get_server()`.
The shared host uses the current process ID and the full, nonzero registration
UUID. It never selects another Houdini session. An absent or stopped adapter
or an invalid UUID leaves the panel disconnected. Registration alone grants
no access. After a registration change or grant revocation, close and reopen
the panel to request a new session.

UI entry points require interactive Houdini on the main thread. A missing
native runtime or missing verified web bundle prevents the panel from opening.
This package contains no SDK, web application, service or adapter server.

## Uninstall or upgrade

Close the panes and floating tool, then quit Houdini. Use the installer's
uninstall action, or remove the dedicated package JSON or launcher entries
and the private `dcc-buddy` installation directory. Leave shared dependencies,
the host adapter and other profiles in place. Install upgrades into a fresh
directory to avoid mixing versions.

## Development

Build on a modern Python with `build` and setuptools 77 or later. The wheel
is pure Python and includes the native panel definition. For headless tests,
only the shared host is needed alongside this package. Run these commands
in an isolated test environment with the matching shared host wheel in
`wheelhouse`.

```sh
python -m build --wheel
python -m pip install --no-index --no-deps --find-links ./wheelhouse dcc-assistant-host==0.1.0 ./dist/houdini_assistant-0.1.0-py3-none-any.whl
python -B -m unittest discover -s tests -v
```

The tests use the shared host code with substitutes for Houdini, Qt, AuroraView
and the conversation bridge. They require no SDK, live service or GUI.

## Interactive acceptance

1. Open **DCC Buddy for Houdini** from the Python Panel menu. Verify the
   packaged page renders, accepts keyboard focus and resizes with the pane.
2. Call `show()` twice, resize the tool, then close and immediately reopen it.
   Check ownership, preserved size on reuse and independent pane lifetime.
3. With two registered Houdini processes, verify a read-only request from
   each panel reaches its own PID and full UUID. Stop one registration and
   confirm it cannot send to the other process.
4. Reload or close the pane and close the floating tool. Confirm the session
   is released without late callbacks or a change to the host adapter.
