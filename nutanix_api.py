"""Prism Central v4 client: auth (Basic or API key) + cluster listing."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Any, Optional

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


@dataclass
class PrismCluster:
    ext_id: str
    name: str
    cluster_function: list[str] = field(default_factory=list)
    version: str = ""
    vip: str = ""
    is_available: bool = True
    raw: dict = field(default_factory=dict)

    @property
    def kind(self) -> str:
        funcs = [f.upper() for f in self.cluster_function]
        if "PRISM_CENTRAL" in funcs:
            return "Prism Central"
        if "AOS" in funcs:
            return "Prism Element (AOS)"
        if funcs:
            return "/".join(self.cluster_function)
        return "Unknown"


def _dig(obj: Any, *path: str) -> Any:
    cur = obj
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def extract_ip(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("ipv4", "ipv6", "fqdn"):
            sub = value.get(key)
            if isinstance(sub, dict) and sub.get("value"):
                return str(sub["value"])
            if isinstance(sub, str) and sub:
                return sub
        return str(value.get("value", "") or "")
    return ""


class PrismSession:
    """Auth session against one Prism Central (IP or FQDN)."""

    def __init__(self, host: str, username: str = "", password: str = "",
                 api_key: str = "", verify_ssl: bool = False,
                 timeout: int = 20) -> None:
        host = host.strip().replace("https://", "").replace("http://", "").rstrip("/")
        self.host = host
        self.username = username
        self.password = password
        self.api_key = api_key
        self.verify_ssl = verify_ssl
        self.timeout = timeout
        self.session = requests.Session()
        self.session.verify = self.verify_ssl
        self.session.headers.update({"Accept": "application/json"})

    @property
    def base_url(self) -> str:
        return f"https://{self.host}:9440/api"

    def _auth(self) -> dict:
        if self.api_key:
            return {"X-ntnx-api-key": self.api_key}
        if self.username:
            token = base64.b64encode(f"{self.username}:{self.password}".encode()).decode()
            return {"Authorization": f"Basic {token}"}
        return {}

    def test_connection(self) -> tuple[bool, str]:
        try:
            resp = self.session.get(
                f"{self.base_url}/clustermgmt/v4.0/config/clusters",
                params={"$page": 0, "$limit": 1},
                headers=self._auth(), timeout=self.timeout)
        except requests.RequestException as exc:
            return False, f"Cannot reach {self.host}:9440 ({exc})"
        if resp.status_code in (401, 403):
            return False, f"Auth rejected (HTTP {resp.status_code}). Check user/API key."
        if resp.status_code >= 400:
            return False, f"HTTP {resp.status_code}: {resp.text[:300]}"
        return True, f"Connected to {self.host}"
    def list_clusters(self, page_size: int = 100) -> list[PrismCluster]:
        clusters: list[PrismCluster] = []
        page = 0
        while True:
            resp = self.session.get(
                f"{self.base_url}/clustermgmt/v4.0/config/clusters",
                params={"$page": page, "$limit": page_size},
                headers=self._auth(), timeout=self.timeout)
            resp.raise_for_status()
            body = resp.json()
            items = body.get("data") or []
            if not isinstance(items, list):
                items = [items]
            for item in items:
                cfg = item.get("config", {}) or {}
                net = item.get("network", {}) or {}
                clusters.append(PrismCluster(
                    ext_id=item.get("extId", ""),
                    name=item.get("name", "(unnamed)"),
                    cluster_function=list(cfg.get("clusterFunction") or []),
                    version=str(_dig(cfg, "buildInfo", "version") or ""),
                    vip=(extract_ip(net.get("externalAddress"))
                         or extract_ip(net.get("externalDataServiceIp"))),
                    is_available=bool(cfg.get("isAvailable", True)),
                    raw=item,
                ))
            meta = body.get("metadata") or {}
            total = meta.get("totalAvailableResults")
            if total is None or len(clusters) >= int(total) or not items:
                break
            page += 1
        return clusters

    def fetch_cluster(self, ext_id: str) -> Optional[dict]:
        try:
            resp = self.session.get(
                f"{self.base_url}/clustermgmt/v4.0/config/clusters/{ext_id}",
                headers=self._auth(), timeout=self.timeout)
            if resp.status_code != 200:
                return None
            return (resp.json() or {}).get("data")
        except requests.RequestException:
            return None

    def refresh_vip(self, cluster: PrismCluster) -> str:
        detail = self.fetch_cluster(cluster.ext_id)
        if detail:
            net = detail.get("network", {}) or {}
            vip = (extract_ip(net.get("externalAddress"))
                   or extract_ip(net.get("externalDataServiceIp")))
            if vip:
                cluster.vip = vip
        return cluster.vip
