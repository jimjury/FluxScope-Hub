import copy,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
from soh_fixture import fixture
from app.experiments import validate,select
from app.group_metrics import aggregate


class ExperimentContract(unittest.TestCase):
    def test_sparse_selection_and_stable_full_positions(self):
        _,c,_=fixture();validate(c);indexes,metadata=select(c,['3'])
        self.assertEqual(len(indexes),9);self.assertEqual([x['display_row'] for x in metadata],list(range(0,41,5)))
        self.assertEqual(len(c['display_groups'][2]['rows']),41)
        for selection in [[],['3','3'],['20'],[3],None]:
            with self.assertRaises(ValueError):select(c,selection)

    def test_invalid_keys_and_feature_mismatch_rejected(self):
        _,c,_=fixture()
        for mutate in [lambda x:x['data'][0].update(display_index=1),lambda x:x['data'][0].update(Avg_Capacity=10),lambda x:x['display_groups'][0].update(id='1" onclick="bad'),lambda x:x['data'].append(copy.deepcopy(x['data'][0]))]:
            bad=copy.deepcopy(c);mutate(bad)
            with self.assertRaises(ValueError):validate(bad)

    def test_group_macro_differs_from_pooled_and_preserves_units(self):
        rows=[{'group':'1','truth':50.,'error':1.,'is_scored':True}]*2+[{'group':'2','truth':100.,'error':4.,'is_scored':True}]
        m=aggregate(rows,['1','2']);self.assertEqual(m['RMSE'],2.5);self.assertEqual(m['MAE'],2.5);self.assertEqual(m['MAPE'],3.)
        self.assertEqual(m['scored'],3);self.assertEqual(m['aggregation'],'group_macro')
        self.assertIsNone(aggregate([],['1'])['MAPE'])

    def test_sd_merge_preserves_resources_and_refuses_overwrite(self):
        sys.path.insert(0,str(ROOT/'tools'));from merge_sd_pack import merge
        from sd_catalogs import write_catalogs
        import hashlib
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);sources=[]
            for profile in ['soc','soh']:
                p=root/profile;p.mkdir();(p/'data.csv').write_bytes(b'x\n1\n');raw=(p/'data.csv').read_bytes()
                write_catalogs(p,[{'id':profile,'kind':'dataset','name':profile,'path':'data.csv' if profile=='soc' else 'soh.csv','bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'input_kind':'normalized'}])
                if profile=='soh':(p/'data.csv').rename(p/'soh.csv')
                sources.append(p)
            result=merge(sources,root/'merged');self.assertEqual(result['resources'],2)
            self.assertEqual((root/'merged/data.csv').read_bytes(),b'x\n1\n')
            with self.assertRaises(ValueError):merge(sources,root/'merged')


if __name__=='__main__':unittest.main()
