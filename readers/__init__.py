"""Every tool tokenburn can read. Add a module here with a READERS list and it is picked up."""
import importlib
import pkgutil

READERS = {reader.name: reader
           for module in pkgutil.iter_modules(__path__) if module.name != "common"
           for reader in importlib.import_module(f"{__name__}.{module.name}").READERS}
