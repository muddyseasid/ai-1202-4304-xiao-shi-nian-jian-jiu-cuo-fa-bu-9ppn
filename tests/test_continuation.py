import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from tests import Workspace
from yearleaf.store import Store


AT = 1796176800


def entry(key, page, *, revision=1, relation='original', replaces='root', printed_at=None, tags=('北院','年鉴')):
    return {
        'key': key,
        'revision': revision,
        'label': f'{key} 北院年鉴条目',
        'body': '北院年鉴1988卷的院系关系页有改印，勘误正文见页脚。',
        'market': 'library',
        'group': 'north',
        'opens': AT-3600,
        'closes': AT+3600,
        'audience': ['reader','reviewer'],
        'tags': list(tags),
        'fields': {'volume': 1988, 'part': 'north', 'page': page,
                   'relation': relation, 'replaces': replaces,
                   'printed_at': AT-1000 if printed_at is None else printed_at},
    }


class TestContinuation(Workspace):
    def install(self, rows, aliases=(), batch='vol-1988'):
        self.desk.stage({'batch': batch, 'rows': rows})
        return self.desk.release({'batch': batch, 'expected': self.desk.inspect()['edition'],
                                  'aliases': list(aliases), 'at': AT})

    def advance(self, rows, batch, aliases=None):
        self.desk.stage({'batch': batch, 'rows': rows})
        command = {'batch': batch, 'expected': self.desk.inspect()['edition'], 'at': AT+100}
        if aliases is not None:
            command['aliases'] = aliases
        return self.desk.release(command)

    def ask(self, request, *, follows=None, query='北院 年鉴', at=None, limit=2):
        message = {'at': AT if at is None else at, 'request': request, 'query': query,
                   'facts': {'volume': 1988, 'part': 'north', 'original_ok': True}, 'limit': limit}
        if follows is not None:
            message['follows'] = follows
        return self.desk.lookup(message, self.reader)

    def test_pages_do_not_repeat_records_or_pages(self):
        self.install([entry(f'orig-{i}', 100+i) for i in range(5)])
        delivered = []
        # Four pages of width two must cover all five entries exactly once.
        results = [self.ask('p0')]
        for page in range(1, 4):
            results.append(self.ask(f'p{page}', follows=f'p{page-1}', query='还有呢', at=AT+page*10))
        for result in results:
            delivered.extend(row['key'] for row in result['rows'])
        self.assertEqual(delivered, ['orig-0','orig-1','orig-2','orig-3','orig-4'])
        self.assertEqual(len(delivered), len(set(delivered)))
        self.assertEqual([result['continuation']['pages'] for result in results], [[100,101],[102,103],[104],[]])
        self.assertTrue(results[-1]['continuation']['exhausted'])

    def test_continuation_reflects_a_new_release_not_the_first_snapshot(self):
        self.install([entry(f'orig-{i}', 100+i) for i in range(5)])
        first = self.ask('p0')
        self.assertEqual([row['key'] for row in first['rows']], ['orig-0','orig-1'])
        # A new correction supersedes orig-2 before the reader asks for the next page.
        self.advance([entry('fix-2', 202, relation='correction', replaces='orig-2', printed_at=AT-500)],
                     batch='late-correction')
        second = self.ask('p1', follows='p0', query='还有呢', at=AT+10)
        self.assertEqual(second['edition'], 2)
        # The final correction for orig-2 is visible and the stale original page is not.
        self.assertIn('fix-2', {row['key'] for row in second['rows']})
        self.assertNotIn('orig-2', {row['key'] for row in second['rows']})

    def test_record_revised_since_delivery_is_not_resent_under_same_key(self):
        self.install([entry(f'orig-{i}', 100+i) for i in range(4)])
        first = self.ask('p0')
        self.assertIn('orig-0', {row['key'] for row in first['rows']})
        self.advance([entry('orig-0', 400, revision=2)], batch='revise-delivered')
        second = self.ask('p1', follows='p0', query='还有呢', at=AT+10)
        self.assertNotIn('orig-0', {row['key'] for row in second['rows']})

    def test_newer_final_page_for_a_delivered_origin_is_still_delivered(self):
        self.install([entry(f'orig-{i}', 100+i) for i in range(4)])
        first = self.ask('p0')
        self.assertIn('orig-0', {row['key'] for row in first['rows']})
        # After page one, orig-0 gains a compliant final correction on a new page.
        self.advance([entry('fix-0', 300, relation='correction', replaces='orig-0', printed_at=AT-500)],
                     batch='final-page')
        second = self.ask('p1', follows='p0', query='还有呢', at=AT+10)
        rows = {row['key']: row for row in second['rows']}
        self.assertIn('fix-0', rows)
        self.assertEqual(rows['fix-0']['details']['page'], 300)
        self.assertNotIn('orig-0', rows)

    def test_withdrawn_or_blocked_pages_leave_recall_and_ranking(self):
        rows = [entry('orig-0', 100), entry('orig-1', 101), entry('orig-2', 102)]
        self.install(rows)
        self.ask('p0', limit=1)
        self.advance([{'key': 'orig-1', 'revision': 2, 'withdraw': True}], batch='withdraw-orig-1')
        self.desk.update({'event':'stop-orig-2','target':'orig-2','revision':1,'kind':'block','at':AT+20,'data':{}})
        second = self.ask('p1', follows='p0', query='还有呢', at=AT+30, limit=2)
        keys = {row['key'] for row in second['rows']}
        self.assertNotIn('orig-1', keys)
        self.assertNotIn('orig-2', keys)
        self.assertTrue(second['continuation']['exhausted'])

    def test_page_added_mid_continuation_is_not_skipped_by_a_cursor(self):
        self.install([entry(f'orig-{i}', 100+i) for i in range(4)])
        first = self.ask('p0')
        self.assertEqual([row['key'] for row in first['rows']], ['orig-0','orig-1'])
        # A compliant final page lands between page one and two.
        added = entry('late-final', 50)
        self.advance([added], batch='added-final')
        second = self.ask('p1', follows='p0', query='还有呢', at=AT+10)
        keys = [row['key'] for row in second['rows']]
        self.assertIn('late-final', keys)
        # It is served from the new edition in rank order, ahead of the untouched tail.
        self.assertLess(keys.index('late-final'), len(keys))

    def test_a_different_question_through_follows_starts_a_fresh_page(self):
        self.install([entry(f'orig-{i}', 100+i) for i in range(4)])
        first = self.ask('p0')
        other = self.ask('p1', follows='p0', query='原初印 页脚', at=AT+10)
        self.assertFalse(other['continuation']['continued'])
        self.assertTrue(other['rows'])


class TestContinuationSchema(Workspace):
    def test_existing_receipts_table_gains_continuation_column(self):
        with TemporaryDirectory() as home:
            path = Path(home)/'legacy.sqlite3'
            legacy = sqlite3.connect(path)
            legacy.executescript('''
                CREATE TABLE served_requests (
                    owner TEXT NOT NULL, request_id TEXT NOT NULL, input_stamp TEXT NOT NULL,
                    edition INTEGER NOT NULL, signal_head INTEGER NOT NULL,
                    question TEXT NOT NULL, response TEXT NOT NULL,
                    PRIMARY KEY(owner, request_id));
                PRAGMA user_version=1;
            ''')
            legacy.commit()
            legacy.close()
            Store(path)
            migrated = sqlite3.connect(path)
            columns = {row[1] for row in migrated.execute('PRAGMA table_info(served_requests)')}
            self.assertIn('delivered', columns)
            self.assertEqual(migrated.execute('PRAGMA user_version').fetchone()[0], 2)
            migrated.close()
