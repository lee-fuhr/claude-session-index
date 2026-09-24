import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from session_index import scope as S
from session_index.analyzer import analytics
from session_index.indexer import SessionIndexer
from session_index.search import SessionSearch

GROUPS = {
    'yeetf': ['E:/WWW/etf-integrate', 'E:\\WWW\\yeetf-cli\\'],
    'blog': ['e:/WWW/slp_blog'],
    'typo': ['E:/WWW/does-not-exist'],
    'empty': [],
}


def local(day: str, hh: int = 0, mm: int = 0) -> str:
    """A local wall-clock time as a transcript-style UTC timestamp."""
    dt = datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:00").astimezone()
    return S._utc_iso(dt)


class TestDateRange(unittest.TestCase):
    def test_from_to_are_local_days_to_is_exclusive_next_midnight(self):
        r = S.date_range('2026-09-01', '2026-09-03')
        self.assertEqual((r.start, r.end), (local('2026-09-01'), local('2026-09-04')))
        self.assertTrue(r.start.endswith('Z'))
        self.assertEqual(r.label, '2026-09-01 → 2026-09-03')

    def test_open_ended(self):
        self.assertIsNone(S.date_range('2026-09-01').end)
        self.assertIsNone(S.date_range(None, '2026-09-01').start)
        self.assertFalse(S.date_range().active)

    def test_date_shortcut_is_one_local_day(self):
        r = S.date_range(on='2026-09-02')
        self.assertEqual((r.start, r.end), (local('2026-09-02'), local('2026-09-03')))

    def test_week_days_month_count_back_from_now(self):
        now = datetime(2026, 9, 22, 12, 0).astimezone()
        self.assertEqual(S.date_range(week=True, now=now).start, S._utc_iso(now - timedelta(days=7)))
        self.assertEqual(S.date_range(days=3, now=now).start, S._utc_iso(now - timedelta(days=3)))
        self.assertEqual(S.date_range(month=True, now=now).start, S._utc_iso(now - timedelta(days=30)))

    def test_shortcuts_intersect(self):
        now = datetime(2026, 9, 22, 12, 0).astimezone()
        r = S.date_range(on='2026-09-10', week=True, now=now)
        self.assertEqual(r.start, S._utc_iso(now - timedelta(days=7)))  # the later start wins
        self.assertEqual(r.end, local('2026-09-11'))

    def test_errors(self):
        with self.assertRaisesRegex(S.ScopeError, "can't be combined"):
            S.date_range('2026-09-01', week=True)
        with self.assertRaisesRegex(S.ScopeError, 'after --to'):
            S.date_range('2026-09-05', '2026-09-01')
        with self.assertRaisesRegex(S.ScopeError, 'YYYY-MM-DD'):
            S.date_range('01/09/2026')
        with self.assertRaisesRegex(S.ScopeError, 'positive'):
            S.date_range(days=-1)


class TestResolveGroups(unittest.TestCase):
    def test_union_normalised_and_deduplicated(self):
        self.assertEqual(S.resolve_groups(['yeetf', 'yeetf'], GROUPS),
                         ['e:/WWW/etf-integrate', 'e:/WWW/yeetf-cli'])

    def test_unknown_group_lists_known(self):
        with self.assertRaises(S.ScopeError) as cm:
            S.resolve_groups(['nope'], GROUPS)
        self.assertIn('blog, empty, typo, yeetf', str(cm.exception))


class DBTestCase(unittest.TestCase):
    """Real schema (SessionIndexer) with hand-made rows."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        (root / 'projects').mkdir()
        self.db_path = root / 'sessions.db'
        ix = SessionIndexer(db_path=self.db_path, projects_dir=root / 'projects')
        ix.connect()
        self.conn = ix.conn
        self._ix = ix

    def tearDown(self):
        self._ix.close()
        self._tmp.cleanup()

    def add(self, sid, root=None, start=None, end=None, cwds=(), project='E--WWW-x',
            name='x', text='hello world'):
        self.conn.execute("""
            INSERT INTO sessions (session_id, project, project_name, title_display, file_path,
                indexed_at, start_time, end_time, project_root, exchange_count, duration_minutes)
            VALUES (?, ?, ?, ?, ?, 'now', ?, ?, ?, 2, 5)
        """, (sid, project, name, f'title {sid}', f'{sid}.jsonl', start, end, root))
        for c in cwds:
            self.conn.execute("INSERT INTO session_cwds VALUES (?, ?)", (sid, c))
        self.conn.execute("INSERT INTO session_content (session_id, content) VALUES (?, ?)",
                          (sid, text))
        self.conn.commit()

    def ids(self, scope, dates=True):
        S.register(self.conn)
        where, params = scope.where('s', dates=dates)
        return sorted(r[0] for r in self.conn.execute(
            f"SELECT s.session_id FROM sessions s WHERE {where}", params))

    def scope(self, groups=None, **kw):
        return S.build(groups=groups, group_config=GROUPS, **kw)


class TestGroupMatching(DBTestCase):
    def setUp(self):
        super().setUp()
        self.add('root', root='e:/WWW/etf-integrate')
        self.add('sub', root='e:/WWW/etf-integrate/scripts/data-pipeline')
        self.add('sibling', root='e:/WWW/etf-integrate-old')    # prefix, not a subfolder
        self.add('cli', root='e:/WWW/yeetf-cli')
        self.add('cwd-only', root='e:/WWW', cwds=['E:\\WWW\\etf-integrate\\docs'])
        self.add('blog', root='e:/WWW/slp_blog')
        self.add('wildcard', root='e:/WWW/slpXblog/drafts')     # '_' must not act as LIKE '_'
        self.add('no-folder', root=None)

    def test_folder_or_under_it_via_root_or_any_cwd(self):
        self.assertEqual(self.ids(self.scope(['yeetf'])), ['cli', 'cwd-only', 'root', 'sub'])

    def test_underscore_is_literal(self):
        self.assertEqual(self.ids(self.scope(['blog'])), ['blog'])

    def test_repeat_group_is_union(self):
        self.assertEqual(self.ids(self.scope(['yeetf', 'blog'])),
                         ['blog', 'cli', 'cwd-only', 'root', 'sub'])

    def test_folder_shared_by_two_groups(self):
        shared = {'a': ['E:/WWW/etf-integrate', 'E:/WWW/slp_blog'],
                  'b': ['E:/WWW/slp_blog', 'E:/WWW/yeetf-cli']}
        ids = lambda names: self.ids(S.build(groups=names, group_config=shared))
        self.assertIn('blog', ids(['a']))
        self.assertIn('blog', ids(['b']))
        both = ids(['a', 'b'])
        self.assertEqual(both.count('blog'), 1)  # union, not double-counted
        self.assertEqual(both, ['blog', 'cli', 'cwd-only', 'root', 'sub'])
        rep = {g['name']: g for g in S.group_report(self.conn, shared)}
        self.assertEqual((rep['a']['sessions'], rep['b']['sessions']), (4, 2))

    def test_member_paths_with_backslashes_and_upper_drive(self):
        s = S.build(groups=['g'], group_config={'g': ['E:\\WWW\\slp_blog\\']})
        self.assertEqual(self.ids(s), ['blog'])

    def test_empty_or_unmatched_group_matches_nothing(self):
        self.assertEqual(self.ids(self.scope(['empty'])), [])
        self.assertEqual(self.ids(self.scope(['typo'])), [])

    def test_project_narrows_inside_group(self):
        self.conn.execute("UPDATE sessions SET project_name='cli thing' WHERE session_id='cli'")
        self.assertEqual(self.ids(self.scope(['yeetf'], project='cli thing')), ['cli'])

    def test_unscoped_is_everything(self):
        self.assertEqual(len(self.ids(S.Scope())), 8)


class TestDateOverlap(DBTestCase):
    def setUp(self):
        super().setUp()
        D = '2026-09-10'
        self.add('inside', start=local(D, 10), end=local(D, 11))
        self.add('before', start=local('2026-09-09', 10), end=local('2026-09-09', 23, 59))
        self.add('after', start=local('2026-09-11', 0), end=local('2026-09-11', 1))
        self.add('across-midnight-in', start=local('2026-09-09', 23), end=local(D, 1))
        self.add('across-midnight-out', start=local(D, 23), end=local('2026-09-11', 2))
        self.add('spans-days', start=local('2026-09-01', 9), end=local('2026-09-20', 9))
        self.add('no-end', start=local(D, 12), end=None)
        self.add('no-times')

    def test_one_day_catches_everything_touching_it(self):
        self.assertEqual(self.ids(self.scope(date_from='2026-09-10', date_to='2026-09-10')),
                         ['across-midnight-in', 'across-midnight-out', 'inside', 'no-end',
                          'spans-days'])

    def test_from_only_and_to_only(self):
        self.assertNotIn('before', self.ids(self.scope(date_from='2026-09-10')))
        self.assertIn('after', self.ids(self.scope(date_from='2026-09-10')))
        self.assertNotIn('after', self.ids(self.scope(date_to='2026-09-10')))
        self.assertIn('before', self.ids(self.scope(date_to='2026-09-10')))

    def test_session_without_timestamps_only_matches_unfiltered(self):
        self.assertNotIn('no-times', self.ids(self.scope(date_from='2000-01-01')))
        self.assertIn('no-times', self.ids(S.Scope()))

    def test_date_shortcut_now_uses_overlap(self):
        self.assertIn('across-midnight-in', self.ids(self.scope(on='2026-09-10')))


class TestCommands(DBTestCase):
    def setUp(self):
        super().setUp()
        self.add('a1', root='e:/WWW/etf-integrate', start=local('2026-09-10', 9),
                 end=local('2026-09-10', 10), text='webhook retry logic', name='etf integrate')
        self.add('a2', root='e:/WWW/etf-integrate', start=local('2026-08-01', 9),
                 end=local('2026-08-01', 10), text='webhook signature', name='etf integrate')
        self.add('b1', root='e:/WWW/slp_blog', start=local('2026-09-10', 9),
                 end=local('2026-09-10', 10), text='webhook in a blog post', name='slp blog')
        self.s = SessionSearch(db_path=self.db_path)
        self.s.connect()

    def tearDown(self):
        self.s.close()
        super().tearDown()

    def test_search_scoped_by_group_and_dates(self):
        ids = lambda sc: sorted(r['session_id'] for r in self.s.search('webhook', 20, scope=sc))
        self.assertEqual(ids(None), ['a1', 'a2', 'b1'])
        self.assertEqual(ids(self.scope(['yeetf'])), ['a1', 'a2'])
        self.assertEqual(ids(self.scope(['yeetf'], date_from='2026-09-01')), ['a1'])

    def test_find_and_recent(self):
        self.assertEqual([r['session_id'] for r in self.s.recent(10, scope=self.scope(['blog']))],
                         ['b1'])
        self.assertEqual([r['session_id'] for r in self.s.find(scope=self.scope(date_to='2026-08-31'))],
                         ['a2'])

    def test_find_legacy_params_still_work(self):
        self.assertEqual([r['session_id'] for r in self.s.find(project='slp')], ['b1'])
        self.assertEqual(sorted(r['session_id'] for r in self.s.find(date='2026-09-10')),
                         ['a1', 'b1'])

    def test_analytics_scoped(self):
        res = analytics(db_path=self.db_path, scope=self.scope(['yeetf'], date_from='2026-09-01'))
        self.assertEqual(res['overview']['total_sessions'], 1)
        self.assertIn('group yeetf', res['period'])
        self.assertEqual(analytics(db_path=self.db_path)['overview']['total_sessions'], 3)

    def test_group_report(self):
        rep = {g['name']: g for g in S.group_report(self.conn, GROUPS)}
        y = rep['yeetf']
        self.assertEqual(y['sessions'], 2)
        self.assertEqual([(m['folder'], m['sessions'], m['no_match']) for m in y['members']],
                         [('e:/WWW/etf-integrate', 2, False), ('e:/WWW/yeetf-cli', 0, True)])
        self.assertTrue(rep['typo']['members'][0]['no_match'])
        self.assertEqual(rep['empty']['sessions'], 0)
        self.assertEqual(y['first'][:10], local('2026-08-01', 9)[:10])


if __name__ == '__main__':
    unittest.main()
