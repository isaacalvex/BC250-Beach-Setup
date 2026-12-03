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
if __name__=='__main__': unittest.main()
