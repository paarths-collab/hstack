from unittest import TestCase, main
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import csv
import daily as d


class DailyTests(TestCase):
    def test_filter(self):
        self.assertTrue(d.included('killport','k.tar.gz'))
        self.assertTrue(d.included('handoff','h.dmg'))
        self.assertFalse(d.included('handoff','SHA256SUMS.txt'))
        self.assertFalse(d.included('killport','checksums.txt'))
        self.assertFalse(d.included('Clickthrough','myfile.sig'))
        self.assertEqual(d.asset_counts('handoff',[{'draft':True,'assets':[{}]}]),{})

    def test_revised_days(self):
        state = {'clones':{'2026-01-01':[13,10]}}
        data = {'count':8,'uniques':3,'clones':[{'timestamp':d.YESTERDAY+'T00:00:00Z','count':8,'uniques':3}]}
        with patch.object(d, 'api',return_value=data):
            for _ in range(2):
                d.merge_traffic(state, 'pitfall','clones')
            data['count']=data['clones'][0]['count']=9
            d.merge_traffic(state,'pitfall','clones')
        self.assertEqual(state['clones'],{'2026-01-01':[13,10],d.YESTERDAY:[9,3]})

    def test_delta(self):
        self.assertIsNone(d.delta(None,{'1':35}))
        self.assertIsNone(d.delta({'1':20},{}))
        self.assertIsNone(d.delta({'1':20},{'1':3}))
        self.assertEqual(d.delta({'1':5},{'1':6,'2':3}),4)
        self.assertEqual(d.delta({},{}),0)

    def test_gaps(self):
        with TemporaryDirectory() as t:
            folder=Path(t)
            d.write_reports(folder,{'assets':{'2026-01-01':{'1':3},'2026-01-03':{'1':5}}})
            with (folder/'daily.csv').open() as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(rows[-1]['github_files_since_prior_day'],'')
            self.assertEqual(rows[-1]['unique_cloners'],'')

    def test_feed_failure(self):
        with patch.object(d,'public',return_value='no data'):
            with self.assertRaises(ValueError):
                d.skills({})

if __name__=='__main__':
    main()
