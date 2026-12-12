"""DCC Buddy for Houdini. Importing this package does not initialize the host."""

from ._host import close, create_panel, show

__version__ = "0.1.0"
create_interface = create_panel  # Compatibility with the original Python Panel callback.

__all__ = ["close", "create_interface", "create_panel", "show"]
