import hashlib
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from openflashair.build_info import diagnostic_text
from openflashair.client import FlashAirError, RemoteFile
from openflashair.engine import SyncEngine, SyncOptions
from openflashair.naming import FilenamePolicy
from openflashair.sku import sku_folder

class Camera:
    def __init__(self):
        self.files = {}
        self.failed = set()
        self.reads = []

    def discover(self):
        stamp = datetime(2026, 12, 7, tzinfo=timezone.utc)
        return [RemoteFile(path, len(data), stamp, False) for path, data in self.files.items()]

    def fetch(self, path):
        self.reads.append(path)
        if path in self.failed: raise FlashAirError('synthetic interrupted transfer')
        return self.files[path]

class SSCTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.parent = self.root / 'Google Drive' / 'My Drive' / 'Listing photos'
        self.parent.mkdir(parents=True)
        self.ledger = self.root / 'app data' / 'successful-transfers.sqlite3'
        self.camera = Camera()
        self.one = '/DCIM/101/IMG_0001.jpg'
        self.two = '/DCIM/101/IMG_0002.jpg'

    def scan(self, folder, *, force=False, source='camera A', legacy=()):
        with SyncEngine(self.camera, folder, folder / '.openflashair-staging',
                        successful_history=self.ledger, source_identity=source,
                        force_redownload=force, legacy_history_paths=legacy) as engine:
            result = engine.scan_now(SyncOptions.photos())
            return (result.downloaded, result.skipped, result.failed)

    def test_two_skus_restart_and_new_photo(self):
        a, b = [sku_folder(self.parent,s,create=True) for s in ('FIRST','SECOND')]
        self.camera.files[self.one] = b'old photo'
        self.assertEqual(self.scan(a),(1,0,0))
        self.camera.files[self.two] = b'new photo'
        self.assertEqual(self.scan(b),(1,1,0))
        self.assertEqual((a/'IMG_0001.jpg').read_bytes(),b'old photo')
        self.assertEqual((b/'IMG_0002.jpg').read_bytes(),b'new photo')
        self.assertFalse((b/'IMG_0001.jpg').exists())
        self.assertEqual(self.scan(b),(0,2,0))
        self.assertEqual(self.camera.reads[:1],[self.one])

    def test_same_filename_size_timestamp_new_content_and_source(self):
        a,b,c = [sku_folder(self.parent,s,create=True) for s in ('ONE','TWO','THREE')]
        self.camera.files[self.one]=b'AAAA'
        self.assertEqual(self.scan(a),(1,0,0))
        self.camera.files[self.one]=b'BBBB'
        self.assertEqual(self.scan(b),(1,0,0))
        self.assertEqual((b/'IMG_0001.jpg').read_bytes(),b'BBBB')
        self.assertEqual(self.scan(c,source='camera B'),(1,0,0))

    def test_interruption_retry_and_explicit_copy(self):
        a,b = [sku_folder(self.parent,s,create=True) for s in ('FIRST','SECOND')]
        self.camera.files[self.one]=b'ready'
        self.camera.failed.add(self.one)
        self.assertEqual(self.scan(a),(0,0,1))
        self.assertFalse((a/'IMG_0001.jpg').exists())
        self.camera.failed.clear()
        self.assertEqual(self.scan(a),(1,0,0))
        self.assertEqual(self.scan(b,force=True),(1,0,0))
        self.assertEqual(self.scan(b,force=True),(1,0,0))
        self.assertEqual((b/'IMG_0001__copy1.jpg').read_bytes(),b'ready')
        self.assertEqual((b/'IMG_0001.jpg').read_bytes(),b'ready')

    def test_failed_publication_does_not_poison_history_or_overwrite(self):
        a=sku_folder(self.parent,'FIRST',create=True)
        self.camera.files[self.one]=b'ready'
        with patch('openflashair.engine.os.rename' if __import__('os').name=='nt' else 'openflashair.engine.os.link',
                   side_effect=PermissionError('offline synchronized folder')):
            self.assertEqual(self.scan(a),(0,0,1))
        self.assertEqual(list(a.rglob('*.part')),[])
        self.assertEqual(self.scan(a),(1,0,0))

    def test_read_only_legacy_history_import_with_actual_payload_verification(self):
        a,b = [sku_folder(self.parent,s,create=True) for s in ('FIRST','SECOND')]
        stage=a/'.openflashair-staging'
        self.camera.files[self.one]=b'known photo'
        with SyncEngine(self.camera,a,stage,naming=FilenamePolicy('old_{original}')) as engine:
            self.assertEqual(engine.scan_now(SyncOptions.photos()).downloaded,1)
        legacy=stage/'history.sqlite3'
        before=hashlib.sha256(legacy.read_bytes()).hexdigest()
        self.assertEqual(self.scan(b,legacy=[legacy]),(0,1,0))
        self.assertEqual(hashlib.sha256(legacy.read_bytes()).hexdigest(),before)
        self.assertFalse((b/'IMG_0001.jpg').exists())

    def test_invalid_sku_and_allowlisted_diagnostics(self):
        for bad in ('', '..','../escape','G:foo','A/B','NUL','COM1','ends.'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sku_folder(self.parent,bad,create=True)
        actual=diagnostic_text('application folder','config folder','history folder',
                               metadata=('a'*40,'2026-12-07T00:00:00Z'))
        self.assertIn('Source commit: '+'a'*40,actual)
        self.assertIn('Transfer history: history folder',actual)
        self.assertNotIn('endpoint',actual)
        self.assertNotIn('password',actual)

class SSCGuiTests(unittest.TestCase):
    def test_tk_controls_and_immutable_transfer_plan(self):
        import tkinter as tk
        from openflashair.gui import App
        from unittest.mock import patch
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'Tk display unavailable: {exc}')
        self.addCleanup(root.destroy)
        root.withdraw()
        with tempfile.TemporaryDirectory() as work:
            root_path=Path(work)
            with patch.object(App,'_settings_path',return_value=root_path/'ui-settings.json'), \
                 patch.object(App,'_legacy_settings_path',return_value=root_path/'legacy.json'):
                app = App(root)
                general = str(root_path/'general')
                app.destination.set(general)
                app._save_connection_settings()
                app.sku_parent.set(work)
                app.sku_enabled.set(True)
                app._set_sku_mode()
                app.sku_entry.set('SKU-1')
                app._activate_sku()
                self.assertEqual(Path(app.destination.get()),root_path.resolve()/'SKU-1')
                app._snapshot_transfer_plan()
                frozen_plan=app._transfer_plan
                app.scanning=True
                app._update_destination_controls()
                self.assertIn('disabled',app.sku_button.state())
                app.sku_entry.set('SKU-2')
                app._activate_sku()
                self.assertEqual(app._transfer_plan,frozen_plan)
                self.assertFalse((root_path/'SKU-2').exists())
                app.scanning=False
                app.sku_enabled.set(False)
                app._set_sku_mode()
                self.assertEqual(app.destination.get(),general)
                app._about()
                about=next(w for w in app.winfo_children() if isinstance(w,tk.Toplevel))
                button=next(w for w in about.winfo_children() if w.cget('text')=='Copy diagnostics')
                button.invoke()
                self.assertIn('Transfer history:',root.clipboard_get())
                self.assertNotIn('http://openflashair/',root.clipboard_get())
                about.destroy()
                app.destroy()
