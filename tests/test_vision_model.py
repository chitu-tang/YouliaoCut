"""No network or model download. Additional semantic tests run on installed packages."""
from pathlib import Path
import hashlib
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import vision_model as vm


class LocalModelTests(unittest.TestCase):
    def test_chinese_wordpiece(self):
        v={'橘':31,'猫':32,'！':33,'ab':34,'##c':35,'e':36}
        self.assertEqual(vm._tokens('橘猫！ ABC é',v),[101,31,32,33,34,35,36,102])
        self.assertEqual(vm._tokens('AbCd 猫',v),[101,100,32,102])
        self.assertEqual(vm._tokens('猫'*100,v),[101]+[32]*50+[102])
        with self.assertRaises(ValueError):
            vm._tokens('  ',v)

    def test_preprocessor_keeps_frame_edges(self):
        im=Image.new('RGB',(300,100),'blue')
        im.paste('red',(0,0,30,100))
        x=vm._pixels(im)
        self.assertEqual(x.shape,(3,224,224))
        self.assertEqual(x.dtype,np.float32)
        np.testing.assert_allclose(x[:,120,0],([1,0,0]-vm.MEAN)/vm.STD,atol=1e-6)
        np.testing.assert_allclose(x[:,120,-1],([0,0,1]-vm.MEAN)/vm.STD,atol=1e-6)

    def test_no_install_during_analysis(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(vm,'DIRECTORY',Path(tmp)), \
                patch.object(vm.subprocess,'run',side_effect=AssertionError('unexpected network')):
            self.assertFalse(vm.installed())
            with self.assertRaisesRegex(RuntimeError,'--install'):
                vm.Vision()
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_installer_checks_content_and_redownloads_only_invalid_files(self):
        fake={'a':('onnx/a',1,hashlib.sha256(b'a').hexdigest()),
              'b':('b',1,hashlib.sha256(b'b').hexdigest())}
        def response(cmd,check,env):
            self.assertTrue(check)
            self.assertNotIn('DOUBAO_TTS_API_KEY',env)
            self.assertTrue(cmd[-1].startswith(vm.BASE))
            self.assertIn('--proto-redir',cmd)
            Path(cmd[cmd.index('-o')+1]).write_bytes(b'a')
        with tempfile.TemporaryDirectory() as tmp, patch.object(vm,'DIRECTORY',Path(tmp)), \
                patch.object(vm,'FILES',fake), patch.dict(vm.os.environ,{'DOUBAO_TTS_API_KEY':'test'}), \
                patch.object(vm.subprocess,'run',side_effect=response) as downloader:
            (Path(tmp)/'b').write_bytes(b'b')
            vm.install()
            vm.install()
            self.assertTrue(vm.installed())
            self.assertEqual(downloader.call_count,1)
            (Path(tmp)/'b').write_bytes(b'c')
            self.assertFalse(vm.installed())
            with self.assertRaisesRegex(RuntimeError,'SHA-256'):
                vm.install()
            self.assertEqual((Path(tmp)/'b').read_bytes(),b'c')
            self.assertEqual(downloader.call_count,2)

    def test_output_shape_and_invalid_vector(self):
        model=vm.Vision.__new__(vm.Vision)
        model._vocab={'猫':31}
        class Session:
            def run(self,outputs,feed):
                return [np.zeros((1,512),dtype=np.float32)]
        model._session=Session()
        self.assertEqual(model.images([]).shape,(0,512))
        self.assertEqual(model.texts([]).shape,(0,512))
        with self.assertRaisesRegex(RuntimeError,'向量'):
            model.texts(['猫'])

    def test_real_chinese_retrieval_when_installed(self):
        if not vm.installed():
            self.skipTest('可选中文图文模型未安装')
        with patch.object(vm.subprocess,'run',side_effect=AssertionError('unexpected download')):
            m=vm.Vision()
            self.assertIs(m._session,vm.Vision()._session)
            self.assertEqual(vm._tokens('橘猫',m._vocab),[101,3580,4344,102])
            samples=[]
            for name in ('goldfish','fullmoon','moonwater'):
                with Image.open(ROOT/'examples/moon-media'/f'{name}.jpg') as im:
                    samples.append(im.copy())
            x=m.images(samples)
            y=m.texts(['金鱼','月亮','月亮的倒影','橘猫'])
            self.assertEqual(x.shape,(3,512))
            self.assertEqual(y.shape,(4,512))
            np.testing.assert_allclose(np.linalg.norm(x,axis=1),1,atol=1e-5)
            np.testing.assert_allclose(np.linalg.norm(y,axis=1),1,atol=1e-5)
            # Two moons are similar. Their order may vary with the quantization kernel.
            winners=(x@y.T).argmax(axis=1)
            self.assertEqual(winners[0],0)
            self.assertIn(winners[1],(1,2))
            self.assertIn(winners[2],(1,2))
            np.testing.assert_allclose(m.images(samples[:1]),x[:1],atol=1e-5)


if __name__=='__main__':
    unittest.main()
