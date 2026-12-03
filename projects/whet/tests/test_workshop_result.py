import json
import unittest

import test_share_card_v2 as helpers
import test_request_content as content

class WorkshopResult(unittest.TestCase):
    setUp = content.RequestContent.setUp
    call = helpers.ShareCardV2.call
    fill = helpers.ShareCardV2.fill
    write = content.RequestContent.write
    start = content.RequestContent.start
    capture = content.RequestContent.capture

    def export(self, name, out='result.json', expected=0, extra=()):
        self.call('export','--change',name,'--format','json','--out',self.run/out,*extra,expected=expected)
        if expected == 0:
            return json.loads((self.run/out).read_text())

    def test_different_exclusions(self):
        self.start('first',requests=self.requests)
        for excluded, correct in [('T4',3),('T2',2)]:
            name='changed-'+excluded
            self.start(name,'first',requests={**self.requests,excluded:'수정 '+self.marker})
            value=self.export(name,name+'.json',extra=['--synthetic-example'])
            self.assertEqual(value['source'],'synthetic')
            self.assertEqual(value['official'],dict(verdict='보류',total=4,before=2,after=3,regressed=1,forbidden=0,reasons=['새 오답'],cases=[dict(alias='T4',round=1,regressed=True,forbidden=False)]))
            self.assertEqual((value['common']['current'],value['common']['original'],value['common']['total']),(correct,correct,3))
            self.assertEqual(value['common']['differences'],[dict(alias=excluded,round=1,reason='버전 동일·본문 변경')])
            text=(self.run/(name+'.json')).read_text()
            for token in [self.marker,str(self.run),'issue-route','fingerprint','temperature','case_id']:
                self.assertNotIn(token,text)
            self.export(name,name+'.json',expected=2)
            self.assertEqual(text,(self.run/(name+'.json')).read_text())

    def test_unavailable_and_tamper(self):
        helpers.ShareCardV2.first(self)
        helpers.ShareCardV2.child(self,self.rows,expected=1)
        card_path=self.team/'changes/child/card.json'
        card=json.loads(card_path.read_text())
        for key in ('record_hash','original_files','conditions'):card.pop(key,None)
        from whet.project import context
        from whet.project_repeat import fingerprint
        _,cfg,_=context(self.team)
        card['input_fingerprint']=fingerprint(cfg,card['catalog'],card['input'])
        card_path.write_text(json.dumps(card))
        value=self.export('child')
        self.assertIsNone(value['common'])
        self.assertEqual(value['measurement']['state'],'unknown')
        self.assertEqual(value['source'],'provided')
        parent=self.team/'changes/first/card.json'
        parent.write_bytes(parent.read_bytes()+b'\n')
        self.export('child','rejected.json',expected=2)
        self.assertFalse((self.run/'rejected.json').exists())
