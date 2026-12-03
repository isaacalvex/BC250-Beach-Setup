import sys, unittest, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import main
class Tests(unittest.TestCase):
    def test_missing(self): self.assertEqual(main.inspect('/nonexistent/beach-setup')['status'],'warn')
    def test_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'sce_sys').mkdir(); (p/'eboot.bin').touch(); (p/'sce_sys/param.json').touch()
            self.assertEqual(main.inspect(tmp)['status'],'ok')
    def test_zar(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'game.zar'; p.touch()
            self.assertEqual(main.inspect(str(p))['status'],'info')
    def test_pkg(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'GAME.PKG'; p.touch()
            self.assertEqual(main.inspect(str(p))['kind'],'pkg')
            self.assertEqual(main.inspect(tmp)['kind'],'pkg')
    def test_multiple(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'a.zar').touch(); (p/'b.pkg').touch()
            result=main.inspect(tmp)
            self.assertEqual(result['kind'],'multiple')
            self.assertEqual(len(result['candidates']),2)
    def test_nested_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'game'; (p/'sce_sys').mkdir(parents=True)
            (p/'eboot.bin').touch(); (p/'sce_sys/param.json').touch()
            self.assertEqual(main.inspect(tmp)['kind'],'extracted')
    def test_scan_hardware_contract(self):
        from unittest.mock import patch
        hw={'cores':6,'threads':12,'cu':40}
        with patch.object(main,'topology',return_value=hw), patch.object(main,'run',return_value=(1,'')):
            data=main.scan()
        self.assertEqual(data['hardware'],hw)
        rows={r['key']:r for r in data['rows']}
        self.assertEqual(rows['gpu_cu']['value'],'40')
        self.assertEqual(rows['cpu_cores']['value'],'6')
        self.assertEqual(rows['cpu_threads']['value'],'12')
if __name__=='__main__': unittest.main()
