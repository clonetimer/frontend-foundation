"""Run against the *actual* repository management service (no mocked identity)."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'services'/'management'))
from db import create_admin, database, hash_password, utcnow
from maintenance import sync_pages
from pilot_server import PilotApp

class PilotWsgiTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/'pilot.sqlite3'
        self.app=PilotApp(str(self.db))
        self.admin=create_admin(str(self.db),'admin','TemporaryPilotAdmin-2026!')
        manifest=Path(self.tmp.name)/'pages.json'
        manifest.write_text(json.dumps({'pages':[{'id':'pilot-devices','title':'Devices'},{'id':'pilot-tasks','title':'Tasks'}]}),encoding='utf8')
        sync_pages(self.db,manifest)
        now=utcnow()
        with database(str(self.db)) as db:
            db.execute("INSERT INTO users(id,username,name,password_hash,createdAt,updatedAt) VALUES('viewer-id','viewer','Viewer',?,?,?)",(hash_password('TemporaryPilotViewer-2026!'),now,now))
            db.execute("INSERT INTO roles(id,name,code,createdAt,updatedAt) VALUES('viewer-role','Viewer','pilotviewer',?,?)",(now,now))
            db.execute("INSERT INTO role_users(role_id,user_id) VALUES('viewer-role','viewer-id')")
            db.execute("INSERT INTO role_menus(role_id,menu_id) VALUES('viewer-role','page-pilot-devices')")
        self.cookie=self.login('admin','TemporaryPilotAdmin-2026!')
    def tearDown(self): self.tmp.cleanup()
    def request(self,method,path,body=None,cookie=None,match='',origin='http://127.0.0.1:8765'):
        raw=json.dumps(body,ensure_ascii=False).encode() if body is not None else b''
        route,_,query=path.partition('?')
        env={'REQUEST_METHOD':method,'PATH_INFO':route,'QUERY_STRING':query,'HTTP_HOST':'127.0.0.1:8765','HTTP_ORIGIN':origin,'CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(raw)),'HTTP_COOKIE':cookie if cookie is not None else getattr(self,'cookie',''),'HTTP_IF_MATCH':match,'REMOTE_ADDR':'127.0.0.1','wsgi.input':io.BytesIO(raw)}
        meta={}
        def start(status,headers): meta.update(status=int(status.split()[0]),headers=dict(headers))
        meta['body']=json.loads(b''.join(self.app(env,start)))
        return meta
    def login(self,username,password):
        r=self.request('POST','/api/system/auth/login',{'username':username,'password':password},cookie='')
        self.assertEqual(r['status'],200,r);return r['headers']['Set-Cookie'].split(';',1)[0]
    def test_authenticated_business_chain(self):
        devices='/api/system/pilot/devices';tasks='/api/system/pilot/tasks';payload={'code':'D-01','name':'台架','owner':'试用人员'}
        self.assertEqual(self.request('GET',devices,cookie='')['status'],401)
        self.assertEqual(self.request('POST',devices,payload,origin='http://untrusted.example')['status'],403)
        r=self.request('POST',devices,payload);self.assertEqual(r['status'],201,r);device=devices+'/'+r['body']['data']['id']
        detail=self.request('GET',device);self.assertEqual(detail['status'],200,detail);tag=detail['body']['data']['etag']
        self.assertEqual(self.request('PATCH',device,{'status':'停用'})['status'],428)
        self.assertEqual(self.request('PATCH',device,{'status':'停用'},match=tag)['status'],200)
        self.assertEqual(self.request('DELETE',device,match=tag)['status'],412)
        r=self.request('POST',tasks,{'deviceCode':'D-01','name':'检查任务','owner':'试用人员'});self.assertEqual(r['status'],201,r);task=tasks+'/'+r['body']['data']['id']
        viewer=self.login('viewer','TemporaryPilotViewer-2026!')
        self.assertEqual(self.request('GET',devices,cookie=viewer)['status'],200)
        self.assertEqual(self.request('GET',tasks,cookie=viewer)['status'],403)
        self.assertEqual(self.request('POST',devices,payload,cookie=viewer)['status'],403)
        with database(str(self.db)) as db: db.execute("DELETE FROM role_menus WHERE role_id='viewer-role'")
        self.assertEqual(self.request('GET',devices,cookie=viewer)['status'],403)
        self.app=PilotApp(str(self.db))
        self.assertEqual(self.request('GET',device)['body']['data']['status'],'停用')
        self.assertEqual(self.request('DELETE',device,match='"rev-2"')['status'],409)
        self.assertEqual(self.request('DELETE',task,match='"rev-1"')['status'],200)
        self.assertEqual(self.request('DELETE',device,match='"rev-2"')['status'],200)
        with database(str(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM operation_logs WHERE action LIKE 'pilot-%'").fetchone()[0],5)

if __name__=='__main__': unittest.main(verbosity=2)
