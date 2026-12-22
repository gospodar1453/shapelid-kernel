"""Canonical catalog: keys, parents, material->family resolution, version + checksum."""
import json, hashlib, os
from typing import Dict, List, Optional

DEFAULT_PATH = os.path.join(os.path.dirname(__file__), "catalog", "catalog.v1.json")


class Catalog:
    def __init__(self, nodes: List[Dict], version: str):
        self.nodes = nodes
        self.version = version
        self.by_key: Dict[str, Dict] = {}
        for n in nodes:
            k = n.get("key")
            if not k:
                raise ValueError("catalog node without key")
            if k in self.by_key:
                raise ValueError(f"duplicate catalog key: {k}")
            self.by_key[k] = n
        for n in nodes:
            parent = n.get("parent_key")
            if parent and parent not in self.by_key:
                raise ValueError(f"node {n['key']} points to missing parent {parent}")
        self.checksum = hashlib.sha256(
            json.dumps(nodes, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()[:16]

    @classmethod
    def load(cls, path: Optional[str] = None) -> "Catalog":
        path = path or DEFAULT_PATH
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return cls(data.get("nodes", []), data.get("version", "v1"))

    def family_of(self, material_key: str) -> Optional[str]:
        node = self.by_key.get(material_key)
        if not node:
            return None
        if node.get("family_key"):
            return node["family_key"]
        parent = node.get("parent_key")
        return parent if parent and self.by_key.get(parent, {}).get("level") == "family" else None

    def keys_at(self, level: str) -> List[str]:
        return [n["key"] for n in self.nodes if n.get("level") == level]
