import unittest
from unittest.mock import Mock
from desktop import Desktop


class Decisions(unittest.TestCase):
    def setUp(self):
        self.d = Desktop({})
        self.d.cli = Mock()
        self.req = dict(id='test',revision=2,choice='go',resume='thread')
        self.ready = [dict(id='thread',ready=True)]
        self.d.linked = Mock(return_value=self.ready)
        self.store = Mock(side_effect=[dict(revision=2,pending=True),dict(id='test',revision=3)])

    def test_sent_once(self):
        self.assertEqual(self.d.decide(self.req,self.store)['dispatch'],'sent')
        self.d.cli.assert_called_once()
        self.assertEqual(self.d.cli.call_args.args,('thread','send','thread','-'))
        self.store.side_effect = [dict(revision=3,pending=False)]
        with self.assertRaises(ValueError):
            self.d.decide(self.req,self.store)
        self.d.cli.assert_called_once()

    def test_wrong_thread(self):
        with self.assertRaises(ValueError):
            self.d.decide(dict(self.req,resume='other'),self.store)
        self.d.cli.assert_not_called()
        self.assertEqual(self.store.call_count,1)

    def test_busy(self):
        self.d.linked.side_effect = [self.ready,[]]
        self.assertEqual(self.d.decide(self.req,self.store)['dispatch'],'busy')
        self.d.cli.assert_not_called()

    def test_timeout(self):
        self.d.cli.side_effect = TimeoutError()
        self.assertEqual(self.d.decide(self.req,self.store)['dispatch'],'unknown')
        self.d.cli.assert_called_once()

    def test_conflict(self):
        self.store.side_effect = [dict(revision=2,pending=True),ValueError()]
        with self.assertRaises(ValueError):
            self.d.decide(self.req,self.store)
        self.d.cli.assert_not_called()
