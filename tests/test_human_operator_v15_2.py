from __future__ import annotations
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from turan.task_engine import TaskEngine

class Settings:
    def get(self,key,default=None):
        if key == 'features.desktop_operator.enabled': return True
        return default

class Desktop:
    def __init__(self): self.calls=[]
    def execute(self,action,project_dir):
        self.calls.append((action,Path(project_dir)))
        return {'ok':True,'method':'visible_desktop_operator','name':action.get('name')}

class Repair:
    def before(self,*a,**k): return None

class V152BridgeTests(unittest.TestCase):
    def test_system_start_app_compatibility_bridge_uses_visible_desktop_operator(self):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        fake=SimpleNamespace(settings=Settings(),desktop_operator=Desktop(),repair=Repair())
        status,out=TaskEngine._execute_action(fake,1,{'action':'system_start_app','alias':'VLC'},'VLC aç',Path(td.name),{})
        self.assertEqual(status,'completed')
        row=json.loads(out)
        self.assertEqual(row['method'],'visible_desktop_operator')
        self.assertEqual(fake.desktop_operator.calls[0][0],{'action':'open_app','name':'VLC'})

if __name__=='__main__': unittest.main()
