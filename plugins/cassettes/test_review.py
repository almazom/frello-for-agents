import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from review import Worker, evaluate


class Reviews(unittest.TestCase):
    def setUp(self):
        desk=Mock(config={'agentHost':'laptop'}, projects={'demo':{}})
        self.w=Worker(desk,Mock(),Mock())
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w.sent=Path(tmp.name)
        self.c=dict(id='test',project='demo',available=True,retry_requested=True,
                    revision=4,fail_count=1,state='open')
        desk.linked.return_value=[dict(id='thread',ready=True)]
        self.w.call.return_value=self.c

    def test_only_one_dispatch(self):
        self.w.retry(self.c)
        self.w.retry(self.c)
        self.w.desktop.cli.assert_called_once()

    def test_ambiguous_dispatch_not_repeated(self):
        self.w.desktop.cli.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            self.w.retry(self.c)
        self.w.retry(self.c)
        self.w.desktop.cli.assert_called_once()

    def test_foreign_busy_or_stale(self):
        self.w.retry(dict(self.c,project='foreign'))
        self.w.retry(dict(self.c,available=False))
        self.w.retry(dict(self.c,revision=3))
        self.w.desktop.linked.return_value=[dict(ready=False)]
        self.w.retry(self.c)
        self.w.desktop.cli.assert_not_called()

    def test_digest(self):
        with self.assertRaises(ValueError):
            evaluate(dict(evidence='wrong',sha256='bad'),None,'test')

    @patch('review.evaluate',return_value={'pass':True,'verdict':'ok'})
    def test_scoped_revision(self,model):
        self.w.rpc.return_value={'result':{'structuredContent':{'state':'verified'}}}
        self.w.review(dict(self.c,state='submitted'))
        role,req=self.w.rpc.call_args.args
        self.assertEqual(role,'auto-review-laptop')
        self.assertEqual(req['params']['name'],'cassette_verify')
        self.assertEqual(req['params']['arguments']['revision'],4)
        self.w.review(dict(self.c,state='submitted',project='foreign'))
        model.assert_called_once()
