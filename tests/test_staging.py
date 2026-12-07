import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from openflashair.client import FlashAirError, RemoteFile
from openflashair.engine import SyncEngine, SyncOptions
from openflashair.queue import DownloadQueue
from openflashair.staging import STAGING_NAME, StagingUse, maintain_staging

class FixtureCamera:
    def __init__(self):
        self.files = {}
        self.interrupt = False
    def discover(self):
        return [RemoteFile(p,len(b),None,False) for p,b in self.files.items()]
    def fetch(self,path):
        if self.interrupt: raise FlashAirError('synthetic connection interruption')
        return self.files[path]

class StagingTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.destination=Path(tmp.name)/'Google Drive'/'My Drive'/'Photos'
        self.destination.mkdir(parents=True)
        self.stage=self.destination/STAGING_NAME
        self.history=self.destination.parent/'global-history.sqlite3'
        self.camera=FixtureCamera()

    def engine(self,*,force=False):
        return SyncEngine(self.camera,self.destination,self.stage,successful_history=self.history,
                          source_identity='fixture',force_redownload=force)

    def test_empty_staging_cleanup_and_recreation(self):
        self.stage.mkdir()
        with self.engine() as engine:
            self.assertEqual(engine.scan_now(SyncOptions.photos()).downloaded,0)
            self.assertTrue(self.stage.is_dir())
        self.assertFalse(self.stage.exists())
        self.camera.files['/DCIM/IMG_1.jpg']=b'one'
        with self.engine() as engine:
            self.assertEqual(engine.scan_now(SyncOptions.photos()).downloaded,1)
        self.assertTrue((self.stage/'history.sqlite3').exists())
        self.assertEqual((self.destination/'IMG_1.jpg').read_bytes(),b'one')

    def test_concurrent_use_and_nonempty_recovery_remains(self):
        with StagingUse(self.stage) as outer:
            self.assertTrue(outer.marker.is_file())
            with StagingUse(self.stage) as inner:
                self.assertNotEqual(outer.marker,inner.marker)
                with patch('openflashair.staging._ACTIVE',{}):
                    maintain_staging(self.stage,remove_empty=True) # emulate the other process
                self.assertTrue(self.stage.is_dir())
            self.assertTrue(self.stage.is_dir())
        self.assertFalse(self.stage.exists())
        self.stage.mkdir()
        names=['pending.part','old.lease','selection.sqlite3','history.sqlite3']
        for name in names: (self.stage/name).write_bytes(name.encode())
        maintain_staging(self.stage,remove_empty=True)
        self.assertEqual(sorted(d.name for d in self.stage.iterdir()),sorted(names))
        for name in names: self.assertEqual((self.stage/name).read_bytes(),name.encode())

    def test_interruption_restart_retry_and_deliberate_redownload(self):
        self.stage.mkdir(); (self.stage/'keep.part').write_bytes(b'earlier recovery data')
        self.camera.files['/DCIM/IMG_1.jpg']=b'new'
        self.camera.interrupt=True
        with self.engine() as engine:
            self.assertEqual(engine.scan_now(SyncOptions.photos()).failed,1)
        self.assertEqual((self.stage/'keep.part').read_bytes(),b'earlier recovery data')
        self.camera.interrupt=False
        with self.engine() as engine:
            self.assertEqual(engine.scan_now(SyncOptions.photos()).downloaded,1)
        with self.engine(force=True) as engine:
            self.assertEqual(engine.scan_now(SyncOptions.photos()).downloaded,1)
        self.assertEqual((self.destination/'IMG_1__copy1.jpg').read_bytes(),b'new')
        self.assertEqual((self.stage/'keep.part').read_bytes(),b'earlier recovery data')

    def test_attribute_and_cleanup_failure_is_nonfatal(self):
        self.camera.files['/DCIM/IMG_1.jpg']=b'new'
        with patch('openflashair.staging._hide_windows_directory',side_effect=PermissionError('virtual provider')):
            with self.engine() as engine:
                self.assertEqual(engine.scan_now(SyncOptions.photos()).downloaded,1)
        self.assertEqual((self.destination/'IMG_1.jpg').read_bytes(),b'new')
        with patch.object(Path,'rmdir',side_effect=PermissionError('folder locked')):
            maintain_staging(self.stage,remove_empty=True)
        self.assertTrue(self.stage.is_dir())

    def test_queue_creation_uses_same_hidden_location_and_preserves_data(self):
        path=self.stage/'selection.sqlite3'
        with DownloadQueue(path) as q: q.replace(['/DCIM/seed.jpg'])
        maintain_staging(self.stage,remove_empty=True)
        with DownloadQueue(path) as q: self.assertEqual(q.pending(),[('/DCIM/seed.jpg',)])

    def test_arbitrary_dir_and_link_are_untouched(self):
        decoy=self.destination/'Photo data'; decoy.mkdir()
        with patch('openflashair.staging._hide_windows_directory') as hide:
            maintain_staging(decoy,remove_empty=True)
            hide.assert_not_called()
            if os.name!='nt':
                self.stage.symlink_to(decoy,target_is_directory=True)
                maintain_staging(self.stage,remove_empty=True)
                self.assertTrue(self.stage.is_symlink())
                hide.assert_not_called()
        self.assertTrue(decoy.is_dir())

    @unittest.skipUnless(os.name=='nt','Windows Hidden attribute')
    def test_native_hidden_for_existing_and_created_staging(self):
        self.stage.mkdir()
        maintain_staging(self.stage)
        self.assertTrue(self.stage.stat().st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN)
        maintain_staging(self.stage,remove_empty=True)
        self.assertFalse(self.stage.exists())
        with StagingUse(self.stage):
            self.assertTrue(self.stage.stat().st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN)
        self.assertFalse(self.stage.exists())
