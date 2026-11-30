import sqlite3
import tempfile
import unittest
from pathlib import Path
from pilot_records import initialize, operate, PilotError

class PilotRecordsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'pilot.sqlite3'
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        initialize(self.db)
        self.db.execute('CREATE TABLE audit(action TEXT, resource TEXT)')
        self.db.commit()
    def tearDown(self):
        self.db.close(); self.tmp.cleanup()
    def audit(self, action, resource):
        self.db.execute('INSERT INTO audit VALUES (?,?)',(action,resource))
    def run_op(self, resource, method, rid=None, **kwargs):
        kwargs.setdefault('can_write',True); kwargs.setdefault('audit',self.audit)
        with self.db:
            return operate(self.db,resource,rid,method,**kwargs)
    def new(self, code='DEV-01', name='设备甲'):
        return self.run_op('devices','POST',body={'code':code,'name':name,'owner':'实验室'})[0]['data']['id']
    def error(self, status, fn, *args, **kwargs):
        with self.assertRaises(PilotError) as cm: fn(*args,**kwargs)
        self.assertEqual(cm.exception.status,status)
    def test_create_list_detail_and_reopen(self):
        rid = self.new(); self.new('DEV-02','设备乙')
        data, status = self.run_op('devices','GET',query='page=1&pageSize=1&sort=name&order=asc')
        self.assertEqual(status,200); self.assertEqual(data['data']['total'],2); self.assertEqual(len(data['data']['items']),1)
        data, _ = self.run_op('devices','GET',rid)
        self.assertEqual(data['data']['etag'],'"rev-1"'); self.assertEqual(data['data']['item']['code'],'DEV-01')
        self.db.close(); self.db=sqlite3.connect(self.path);self.db.row_factory=sqlite3.Row
        self.assertEqual(self.run_op('devices','GET',rid)[0]['data']['id'],rid)
    def test_search_filter_sort_and_invalid_query(self):
        a=self.new('Z','Zed'); self.new('A','Alpha')
        self.run_op('devices','PATCH',a,body={'status':'停用'},if_match='"rev-1"')
        data,_=self.run_op('devices','GET',query='filter=停用&search=Z')
        self.assertEqual(data['data']['total'],1);self.assertEqual(data['data']['items'][0]['id'],a)
        for q in ['page=0','pageSize=51','sort=bad','order=evil','page=1&page=2','filterField=name&filter=Z']:
            self.error(400,self.run_op,'devices','GET',query=q)
    def test_conditional_update_and_delete(self):
        rid=self.new();self.error(428,self.run_op,'devices','PATCH',rid,body={'status':'停用'})
        self.error(412,self.run_op,'devices','PATCH',rid,body={'status':'停用'},if_match='W/"rev-1"')
        self.run_op('devices','PATCH',rid,body={'status':'停用'},if_match='"rev-1"')
        self.error(412,self.run_op,'devices','DELETE',rid,if_match='"rev-1"')
        self.run_op('devices','DELETE',rid,if_match='"rev-2"')
        self.error(404,self.run_op,'devices','GET',rid)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM audit').fetchone()[0],3)
    def test_relationship_and_validation(self):
        rid=self.new();self.error(409,self.new)
        self.error(422,self.run_op,'devices','POST',body={'code':'bad/','name':'x','owner':'y'})
        self.error(409,self.run_op,'tasks','POST',body={'deviceCode':'missing','name':'x','owner':'y'})
        task=self.run_op('tasks','POST',body={'deviceCode':'DEV-01','name':'检查','owner':'实验室'})[0]['data']['id']
        self.error(409,self.run_op,'devices','DELETE',rid,if_match='"rev-1"')
        self.run_op('tasks','PATCH',task,body={'status':'已完成'},if_match='"rev-1"')
        self.run_op('tasks','DELETE',task,if_match='"rev-2"');self.run_op('devices','DELETE',rid,if_match='"rev-1"')
    def test_read_only_and_audit_atomicity(self):
        rid=self.new()
        self.error(403,self.run_op,'devices','DELETE',rid,if_match='"rev-1"',can_write=False)
        self.assertEqual(self.run_op('devices','GET',rid,can_write=False)[1],200)
        def fail(*_): raise RuntimeError('audit unavailable')
        with self.assertRaises(RuntimeError): self.run_op('devices','PATCH',rid,if_match='"rev-1"',body={'status':'停用'},audit=fail)
        self.assertEqual(self.run_op('devices','GET',rid)[0]['data']['etag'],'"rev-1"')
        self.error(500,self.run_op,'devices','DELETE',rid,if_match='"rev-1"',audit=None)
    def test_separate_connection_stale_version(self):
        rid=self.new(); second=sqlite3.connect(self.path);second.row_factory=sqlite3.Row
        try:
            stale=operate(second,'devices',rid,'GET')[0]['data']['etag']
            self.run_op('devices','PATCH',rid,if_match=stale,body={'status':'停用'})
            with self.assertRaises(PilotError) as cm, second:
                operate(second,'devices',rid,'PATCH',if_match=stale,body={'status':'启用'},can_write=True,audit=lambda *_:None)
            self.assertEqual(cm.exception.status,412)
        finally: second.close()

if __name__=='__main__':unittest.main(verbosity=2)
