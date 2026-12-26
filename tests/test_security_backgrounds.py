import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import HTTPException

from sidecar.api.modpack import resolve_upload_path
from sidecar.services import backgrounds as backgrounds_svc
from sidecar.services.marketplace.installer import (
    safe_target_file,
    validate_download_url,
    validate_mod_filename,
)
from sidecar.services.instances.errors import InstanceError
from sidecar.services.instances.process_registry import ProcessRegistry
from sidecar.services.modpack import safe_mod_filename


class BackgroundTests(unittest.TestCase):
    def test_safe_background_name_rejects_traversal(self):
        self.assertEqual(backgrounds_svc.safe_background_name("photo.jpg"), "photo.jpg")
        self.assertIsNone(backgrounds_svc.safe_background_name("../secret.jpg"))
        self.assertIsNone(backgrounds_svc.safe_background_name("a/b.jpg"))
        self.assertIsNone(backgrounds_svc.safe_background_name("notes.txt"))
        self.assertIsNone(backgrounds_svc.safe_background_name(".hidden.jpg"))

    def test_list_and_resolve_from_env_dir(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lake.jpg").write_bytes(b"x")
            (root / "notes.txt").write_text("x", encoding="utf-8")
            original = backgrounds_svc.os.environ.get(backgrounds_svc.ENV_OVERRIDE)
            backgrounds_svc.os.environ[backgrounds_svc.ENV_OVERRIDE] = str(root)
            try:
                self.assertIn("lake.jpg", backgrounds_svc.list_backgrounds())
                self.assertEqual(
                    backgrounds_svc.resolve_background("lake.jpg"),
                    (root / "lake.jpg").resolve(),
                )
                self.assertIsNone(backgrounds_svc.resolve_background("../lake.jpg"))
            finally:
                if original is None:
                    backgrounds_svc.os.environ.pop(backgrounds_svc.ENV_OVERRIDE, None)
                else:
                    backgrounds_svc.os.environ[backgrounds_svc.ENV_OVERRIDE] = original


class MarketplaceValidationTests(unittest.TestCase):
    def test_filename_traversal_rejected(self):
        for bad in ("../../evil.jar", "a/b.jar", "CON.jar", "bad:name.jar"):
            with self.assertRaises(ValueError):
                validate_mod_filename(bad)

    def test_valid_filename_kept_and_extension_added(self):
        self.assertEqual(validate_mod_filename("example-mod"), "example-mod.jar")
        self.assertEqual(validate_mod_filename("example-mod.jar"), "example-mod.jar")

    def test_download_url_requires_public_https(self):
        self.assertEqual(
            validate_download_url("https://cdn.modrinth.com/mod.jar"),
            "https://cdn.modrinth.com/mod.jar",
        )
        for bad in (
            "http://cdn.modrinth.com/mod.jar",
            "https://127.0.0.1/mod.jar",
            "https://192.168.1.10/mod.jar",
            "https://localhost/mod.jar",
            "https://user:pass@cdn.modrinth.com/mod.jar",
        ):
            with self.assertRaises(ValueError):
                validate_download_url(bad)

    def test_safe_target_file_stays_in_mods_dir(self):
        with TemporaryDirectory() as tmp:
            mods = Path(tmp) / "mods"
            self.assertEqual(
                safe_target_file(mods, "example.jar"),
                (mods / "example.jar").resolve(),
            )
            with self.assertRaises(ValueError):
                safe_target_file(mods, "../evil.jar")


class ModpackValidationTests(unittest.TestCase):
    def test_safe_mod_filename_strips_directories(self):
        self.assertEqual(safe_mod_filename("../../evil.jar", "fallback.jar"), "evil.jar")
        self.assertEqual(safe_mod_filename("C:\\mods\\evil.jar", "fallback.jar"), "evil.jar")
        self.assertEqual(safe_mod_filename("", "fallback.jar"), "fallback.jar")
        self.assertEqual(safe_mod_filename(None, "fallback.jar"), "fallback.jar")

    def test_local_path_outside_upload_dir_rejected(self):
        with TemporaryDirectory() as tmp:
            outside = Path(tmp) / "keep.zip"
            outside.write_bytes(b"zip")
            with self.assertRaises(HTTPException) as ctx:
                resolve_upload_path(str(outside))
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertTrue(outside.is_file())


class RegistryKeyTests(unittest.TestCase):
    def test_short_path_spelling_shares_reservation(self):
        import ctypes

        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "inst"
            target.mkdir()
            buffer = ctypes.create_unicode_buffer(512)
            length = ctypes.windll.kernel32.GetShortPathNameW(str(target), buffer, 512)
            if not length or buffer.value == str(target.resolve()):
                self.skipTest("no distinct 8.3 short path on this machine")
            registry = ProcessRegistry()
            with registry.exclusive(("inst", buffer.value)):
                with self.assertRaises(InstanceError):
                    with registry.exclusive(("inst", target)):
                        pass


if __name__ == "__main__":
    unittest.main()
