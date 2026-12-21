"""Only operator-deployed specs can offer trusted read tools in Module Manager."""

import hashlib
import json

from .manager import Manager
from .packages import Installed, Manifest, PackageError, Release
from .registry import optional_module_specs


def catalog(owner: str) -> tuple[dict[str, Release], list[dict[str, str]]]:
    result = {}
    setup = []
    for spec in optional_module_specs():
        if spec.managed_owner is not None and spec.managed_owner != owner:
            continue
        handler = (spec.service_refs or {}).get("managed_read")
        if not (spec.managed_tools or handler) or not spec.available():
            continue
        if not spec.managed_tools:
            if spec.install_hint:
                setup.append({"name": spec.display_name, "hint": spec.install_hint})
            continue
        if not handler:
            raise PackageError(f"{spec.key} has no managed read handler.")
        manifest = Manifest(id=spec.key, name=spec.display_name, version=spec.package_version,
                            schema_version=1, local_pack=True, tools=list(spec.managed_tools))
        parts = [handler, manifest.model_dump()]
        if spec.managed_binding:
            parts.append(spec.managed_binding)
        contract = json.dumps(parts, sort_keys=True).encode()
        result[spec.key] = Release(repository=f"@local/{spec.key}", commit=None,
                                   digest=hashlib.sha256(contract).hexdigest(), manifest=manifest)
    return result, setup


def current(package: Installed, owner: str) -> bool:
    releases, _ = catalog(owner)
    active = releases.get(package.manifest.id)
    return bool(active and package.enabled and package.installation_id and active.repository == package.repository
                and active.manifest == package.manifest and active.digest == package.digest)


def installation(owner: str, key: str) -> str | None:
    for package in Manager(owner).list():
        if package.manifest.id == key and current(package, owner):
            return package.installation_id
    return None
