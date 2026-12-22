from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from enm.github import ReleaseError
from enm.state import StateStore


class StateTests(unittest.TestCase):
    def _store_with_sdk(self, root: Path) -> StateStore:
        store = StateStore(root)
        path = root / "sdks/v1.2.3/windows-x64"
        path.mkdir(parents=True)
        store.save(
            {
                "schema": 1,
                "active": {"windows-x64": "v1.2.3"},
                "installed": {
                    "v1.2.3": {
                        "windows-x64": {
                            "path": str(path),
                            "asset": "sdk.zip",
                            "sha256": "abc",
                        }
                    }
                },
            }
        )
        return store

    def test_refuses_to_remove_active_sdk_without_force(self):
        with tempfile.TemporaryDirectory() as directory:
            store = self._store_with_sdk(Path(directory))
            with self.assertRaises(ReleaseError):
                store.uninstall("v1.2.3", "windows", "x64")

    def test_force_removes_sdk_and_state(self):
        with tempfile.TemporaryDirectory() as directory:
            store = self._store_with_sdk(Path(directory))
            removed = store.uninstall("v1.2.3", "windows", "x64", force=True)
            self.assertFalse(removed.exists())
            state = store.load()
            self.assertNotIn("v1.2.3", state["installed"])
            self.assertNotIn("windows-x64", state["active"])

    def test_install_activation_and_rollback(self):
        import hashlib
        import io
        import zipfile
        from unittest import mock
        from enm.github import Asset, Release

        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("lib/EuiNeoConfig.cmake", "original")
        payload = data.getvalue()
        asset = Asset("eui-windows-x64-sdk.zip", "", len(payload),
                      "sha256:" + hashlib.sha256(payload).hexdigest())

        def download(asset, destination):
            destination.write_bytes(payload)

        with tempfile.TemporaryDirectory() as directory, mock.patch("enm.state.download_asset", download):
            store = StateStore(Path(directory))
            for tag in ("v1.0.0", "v2.0.0"):
                release = Release(tag, tag, "", False, (asset,), "")
                sdk = store.install(release, "windows", "x64")
                self.assertEqual(store.active("windows", "x64").version, "v1.0.0")
            marker = sdk.path / "keep"
            marker.touch()
            before = store.load()
            with mock.patch.object(store, "save", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    store.install(release, "windows", "x64", force=True)
            self.assertTrue(marker.exists())
            self.assertEqual(store.load(), before)

    def test_move_retries_transient_permission_error(self):
        from unittest import mock
        from enm.state import _move_sdk

        source = mock.Mock()
        source.replace.side_effect = [PermissionError(), None]
        with mock.patch("enm.state.time.sleep"):
            _move_sdk(source, Path("sdk"))
        self.assertEqual(source.replace.call_count, 2)


if __name__ == "__main__":
    unittest.main()
