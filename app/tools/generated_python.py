"""Execute registered generated Python from its verified package source snapshot.

Version namespaces keep upgrades separate from in-flight older functions and
avoid Python's timestamp-based bytecode cache. This is provenance, not a sandbox.
External dependencies remain governed by the existing tool/runtime environment.
"""
from __future__ import annotations

import ast
import hashlib
import importlib
import importlib.abc
import importlib.util
import json
import sys
import threading
from pathlib import Path
from types import ModuleType

from app.runtime.native.errors import ToolExecutionError
from app.tools.discovery import generated_tools_root

_NAMESPACE = "agency_generated_runtime"
_LOCK = threading.RLock()


class _SnapshotLoader(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def __init__(self):
        self.sources = {}

    def find_spec(self, fullname, path=None, target=None):
        item = self.sources.get(fullname)
        if item is None:
            return None
        return importlib.util.spec_from_loader(fullname, self, is_package=item[2])

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        source, filename, is_package = self.sources[module.__name__]
        module.__file__ = filename
        if is_package:
            module.__path__ = []
        exec(compile(source, filename, "exec"), module.__dict__)


_LOADER = _SnapshotLoader()


def load_registered_generated_module(tool):
    """Verify every registered package source, then import immutable bytes."""
    provenance = (tool.framework_hints.metadata or {}).get("generated_tool") or {}
    validation = provenance.get("source_validation") or {}
    expected = validation.get("files")
    package_id = provenance.get("package_id")
    module_name = tool.implementation.target
    if (validation.get("status") != "static_checks_passed" or not isinstance(expected, list) or not expected
            or not isinstance(package_id, str) or not package_id.isidentifier()):
        raise ToolExecutionError("Generated tool has no registered source snapshot; inspect and republish it")
    prefix = f"generated_tools.{package_id}"
    if not module_name.startswith(prefix + ".") or provenance.get("module_name") != module_name:
        raise ToolExecutionError("Generated tool target does not match its registered package")
    root = generated_tools_root().resolve()
    package_root = (root / package_id).resolve()
    if not package_root.is_relative_to(root) or not package_root.is_dir():
        raise ToolExecutionError("Generated tool package is unavailable")
    sources = {}
    for item in expected:
        filename = item.get("file")
        if (not isinstance(filename, str) or Path(filename).name != filename
                or not filename.endswith(".py") or not Path(filename).stem.isidentifier() or filename in sources):
            raise ToolExecutionError("Generated tool source snapshot is invalid; republish it")
        path = (package_root / filename).resolve()
        if not path.is_relative_to(package_root) or not path.is_file():
            raise ToolExecutionError("Generated tool source changed; inspect and republish it")
        source = path.read_bytes()
        if hashlib.sha256(source).hexdigest() != item.get("sha256"):
            raise ToolExecutionError("Generated tool source changed; inspect and republish it")
        # Relative imports resolve to this version's verified helpers. Absolute
        # self-imports would silently escape into the ordinary Python cache.
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            imports = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imports.append(node.module)
                imports.extend(node.module + "." + alias.name for alias in node.names)
            if any(name == prefix or name.startswith(prefix + ".") for name in imports):
                raise ToolExecutionError("Generated package self-imports must be relative for versioned execution")
        sources[filename] = (source, str(path))
    if {path.name for path in package_root.glob("*.py")} != set(sources):
        raise ToolExecutionError("Generated tool source inventory changed; inspect and republish it")
    suffix = module_name.removeprefix(prefix + ".")
    if not suffix.isidentifier() or suffix + ".py" not in sources:
        raise ToolExecutionError("Generated tool entrypoint must be a registered package module")
    fingerprint = hashlib.sha256(json.dumps({"root": str(package_root),
                                             "files": sorted(
                                                 (name, hashlib.sha256(value[0]).hexdigest()) for name, value in
                                                 sources.items())},
                                            sort_keys=True).encode()).hexdigest()
    namespace = f"{_NAMESPACE}.{package_id}_{fingerprint}"
    with _LOCK:
        if _NAMESPACE not in sys.modules:
            parent = ModuleType(_NAMESPACE)
            parent.__path__ = []
            sys.modules[_NAMESPACE] = parent
        if _LOADER not in sys.meta_path:
            sys.meta_path.insert(0, _LOADER)
        for filename, (source, path) in sources.items():
            name = namespace if filename == "__init__.py" else namespace + "." + Path(filename).stem
            _LOADER.sources[name] = (source, path, filename == "__init__.py")
        if "__init__.py" not in sources:
            _LOADER.sources[namespace] = (b"", str(package_root), True)
        return importlib.import_module(namespace + "." + suffix)
