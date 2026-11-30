import json
import unittest
from pathlib import Path
from pilot_records import SPECS, ROUTE

class DesignContract(unittest.TestCase):
    def test_design_source_matches_actual_backend(self):
        doc=json.loads(Path(__file__).with_name('equipment-task.atlas.studio.json').read_text(encoding='utf8'))
        self.assertEqual(doc['format'],'pattern-atlas-studio');self.assertEqual(doc['version'],1)
        self.assertEqual({p['id'] for p in doc['blueprint']['pages']},{'pilot-devices','pilot-tasks'})
        for s in doc['dataSources']:
            resource=s['id'].removeprefix('pilot-'); _,fields,status=SPECS[resource]
            base='/api/system/pilot/'+resource
            self.assertEqual(s['listUrl'],base);self.assertEqual(s['createUrl'],base);self.assertEqual(s['detailUrl'],base+'/{id}');self.assertEqual(s['deleteUrl'],base+'/{id}')
            self.assertEqual(s['saveUrl'],'');self.assertEqual(s['filterValues'],list(status));self.assertIsNotNone(ROUTE.fullmatch(base.removeprefix('/api/system')))
            d=doc['decorations'];table=d[s['id']+':table']['widgetProps'];modal=d[s['id']+':create']['widgetProps'];toggle=d[s['id']+':status']['widgetProps']
            self.assertEqual(table['sourceId'],s['id']);self.assertEqual(table['deleteEtagField'],'etag')
            self.assertEqual({x.split('|')[0] for x in modal['formFields'].splitlines()},set(fields));self.assertEqual(modal['submitMethod'],'POST')
            self.assertEqual(toggle['detailUrl'],s['detailUrl']);self.assertEqual(toggle['submitUrl'],s['detailUrl']);self.assertEqual((toggle['activeValue'],toggle['inactiveValue']),status)
            self.assertEqual(toggle['actionMode'],'status')

if __name__=='__main__': unittest.main(verbosity=2)
