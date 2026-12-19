# coding: utf-8
"""scripts/release.py 原子推送、重试与远端 Tag 核验回归测试。"""
import importlib.util
import os
import subprocess
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASE_PY = os.path.join(ROOT, 'scripts', 'release.py')


def _load_release_module():
    spec = importlib.util.spec_from_file_location('yf_release_script_test', RELEASE_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestReleaseScriptPushReliability(unittest.TestCase):

    def setUp(self):
        self.mod = _load_release_module()

    def test_01_atomic_push_and_remote_verify_pass(self):
        """非强制模式必须使用单次 --atomic 同时推送分支与 refs/tags/<tag>，并核验远端。"""
        calls = []

        def fake_run_git(args, **kwargs):
            calls.append(list(args))
            res = mock.MagicMock()
            if args[:2] == ['ls-remote', '--tags']:
                res.stdout = 'deadbeef\trefs/tags/v2.2.0\n'
            else:
                res.stdout = ''
            return res

        with mock.patch.object(self.mod, 'run_git', side_effect=fake_run_git):
            ok = self.mod.push_release_to_origin('master', 'v2.2.0', tag_force=False)

        self.assertTrue(ok)
        self.assertEqual(
            ['push', '--atomic', 'origin', 'master', 'refs/tags/v2.2.0'],
            calls[0],
        )
        self.assertEqual(
            ['ls-remote', '--tags', 'origin', 'refs/tags/v2.2.0'],
            calls[1],
        )

    def test_02_remote_verify_missing_tag_fails_closed(self):
        """即使 git push 返回 0，若远端 ls-remote 查不到该 Tag 也必须判失败。"""
        def fake_run_git(args, **kwargs):
            res = mock.MagicMock()
            res.stdout = ''
            return res

        with mock.patch.object(self.mod, 'run_git', side_effect=fake_run_git):
            ok = self.mod.push_release_to_origin('master', 'v2.2.0', tag_force=False)

        self.assertFalse(ok)

    def test_03_transient_push_error_retries_and_succeeds(self):
        """瞬时网络错误应自动重试，重试成功且远端核验通过后返回 True。"""
        attempts = {'push': 0}

        def fake_run_git(args, **kwargs):
            if args[0] == 'push':
                attempts['push'] += 1
                if attempts['push'] == 1:
                    raise subprocess.CalledProcessError(128, ['git'] + args, stderr='Connection reset')
                res = mock.MagicMock()
                res.stdout = ''
                return res
            res = mock.MagicMock()
            res.stdout = 'deadbeef\trefs/tags/v2.2.0\n'
            return res

        with mock.patch.object(self.mod, 'run_git', side_effect=fake_run_git), \
                mock.patch.object(self.mod.time, 'sleep'):
            ok = self.mod.push_release_to_origin('master', 'v2.2.0', tag_force=False, max_retries=3)

        self.assertTrue(ok)
        self.assertEqual(2, attempts['push'])


if __name__ == '__main__':
    unittest.main()
