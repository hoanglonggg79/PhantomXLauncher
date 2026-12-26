from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Dict, List

import requests
from loguru import logger


class ModMixin:
    MODRINTH_SEARCH = "https://api.modrinth.com/v2/search"
    MODRINTH_VERSION = "https://api.modrinth.com/v2/project/{id}/version"
    CURSEFORGE_SEARCH = "https://api.curseforge.com/v1/mods/search"
    CURSEFORGE_KEY = ""

    def search_modrinth(
        self, query: str, mc_version: str = "", loader: str = "", limit: int = 20
    ) -> List[Dict]:
        try:
            facets = [["project_type:mod"]]
            if mc_version:
                facets.append([f"versions:{mc_version}"])
            if loader and loader != "vanilla":
                facets.append([f"categories:{loader}"])

            params = {
                "query": query,
                "limit": limit,
                "facets": json.dumps(facets),
            }
            r = self.session.get(self.MODRINTH_SEARCH, params=params, timeout=10)
            r.raise_for_status()
            return r.json().get("hits", [])
        except requests.RequestException as e:
            logger.warning(f"search_modrinth: {e}")
            return []

    def get_modrinth_versions(
        self, project_id: str, mc_version: str = "", loader: str = ""
    ) -> List[Dict]:
        try:
            url = self.MODRINTH_VERSION.format(id=project_id)
            params = {}
            if mc_version:
                params["game_versions"] = json.dumps([mc_version])
            if loader and loader != "vanilla":
                params["loaders"] = json.dumps([loader])
            r = self.session.get(url, params=params, timeout=10)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            logger.warning(f"get_modrinth_versions: {e}")
            return []

    def download_mod(
        self,
        url: str,
        filename: str,
        mods_dir: Path,
        cb_progress=None,
        cb_log=None,
    ) -> bool:
        try:
            if not filename or Path(filename).name != filename or filename in {".", ".."}:
                raise ValueError("Invalid mod filename")
            mods_dir.mkdir(parents=True, exist_ok=True)
            dest = mods_dir / filename
            if cb_log:
                cb_log(f"⬇️  Đang tải {filename}…")

            tmp = None
            try:
                with self.session.get(url, stream=True, timeout=30) as r:
                    r.raise_for_status()
                    total = int(r.headers.get("content-length", 0))
                    encoded = r.headers.get("content-encoding", "identity") != "identity"
                    downloaded = 0
                    with tempfile.NamedTemporaryFile(
                        mode="wb", dir=mods_dir, prefix=f".{filename}.", suffix=".part", delete=False
                    ) as f:
                        tmp = Path(f.name)
                        for chunk in r.iter_content(chunk_size=65536):
                            if chunk:
                                f.write(chunk)
                                downloaded += len(chunk)
                                if cb_progress and total:
                                    cb_progress(downloaded, total, f"Đang tải {filename}")
                if downloaded == 0:
                    raise ValueError(f"Empty download for {filename}")
                if total and not encoded and downloaded != total:
                    raise ValueError(f"Incomplete download for {filename}: {downloaded}/{total}")
                tmp.replace(dest)
            finally:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)

            if cb_log:
                cb_log(f"✅ {filename} đã được tải xuống ({downloaded // 1024} KB)")
            logger.info(f"Mod đã được tải xuống: {dest}")
            return True
        except (OSError, ValueError, requests.RequestException) as e:
            logger.error(f"download_mod: {e}")
            if cb_log:
                cb_log(f"❌ Lỗi tải xuống: {e}")
            return False

    def scan_mods(self, mods_dir: Path) -> List[Dict]:
        mods = []
        if not mods_dir.exists():
            return mods
        for f in mods_dir.iterdir():
            try:
                if not f.is_file():
                    continue
                if f.suffix.lower() not in (".jar", ".disabled"):
                    continue
                enabled = f.suffix.lower() == ".jar"
                mods.append(
                    {
                        "filename": f.name,
                        "path": str(f),
                        "enabled": enabled,
                        "size_kb": round(f.stat().st_size / 1024, 1),
                        "sha1": self._sha1(f),
                    }
                )
            except OSError as e:
                logger.warning(f"scan_mods skip {f}: {e}")
        return sorted(mods, key=lambda m: m["filename"].lower())

    def toggle_mod(self, mod_path: str) -> str:
        p = Path(mod_path)
        if not p.exists():
            logger.warning(f"toggle_mod: file not found {mod_path}")
            return mod_path
        new_p = p.with_suffix(".jar" if p.suffix == ".disabled" else ".disabled")
        p.rename(new_p)
        logger.info(f"Mod toggled: {p.name} → {new_p.name}")
        return str(new_p)

    def delete_mod(self, mod_path: str):
        p = Path(mod_path)
        if p.exists():
            p.unlink()
            logger.info(f"Mod deleted: {mod_path}")
        else:
            logger.warning(f"delete_mod: file not found {mod_path}")

    @staticmethod
    def _sha1(path: Path) -> str:
        h = hashlib.sha1()
        try:
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
        except OSError:
            return "??????"
        return h.hexdigest()[:8]

    @staticmethod
    def _sha1_full(path: Path) -> str:
        h = hashlib.sha1()
        try:
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
        except OSError:
            return ""
        return h.hexdigest()
