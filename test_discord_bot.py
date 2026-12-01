"""실제 전송 없이 표준 라이브러리 모의 객체로 안전 동작을 검증합니다."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError, URLError
import discord_bot as bot


class BotTests(unittest.TestCase):
    def setUp(self):
        # 가격 표본은 저장된 실데이터이고, HTTP 응답만 모의입니다.
        self.data = json.loads((bot.ROOT / 'collected.json').read_text(encoding='utf-8-sig'))
        self.payload = bot.build_payloads(self.data)[0]

    def test_real_data_fields(self):
        embed = self.payload['embeds'][0]
        self.assertEqual(len(self.payload['embeds']), 1)
        self.assertEqual(len(embed['fields']), len(self.data['items']))
        self.assertEqual(embed['title'], self.data['title'])
        for field, item in zip(embed['fields'], self.data['items']):
            self.assertFalse(field['inline'])
            self.assertEqual(field['name'], item['title'])
            self.assertIn(bot.format_detail(item['detail']), field['value'])
            self.assertIn(item['url'], field['value'])
        self.assertIn(self.data['source_name'], embed['footer']['text'])
        self.assertIn(self.data['source_url'], embed['footer']['text'])
        self.assertNotIn('데이터 가공', embed['footer']['text'])

    def test_mock_licenses(self):
        for name, link in bot.LICENSES.items():
            for license_value in (name, {'name': name, 'url': link}):
                data = copy.deepcopy(self.data)
                data['license'] = license_value
                footer = bot.build_payloads(data)[0]['embeds'][0]['footer']['text']
                self.assertIn('데이터 가공', footer)
                self.assertIn(name, footer)
                self.assertIn(link, footer)

    def test_invalid_inputs(self):
        for change in ('count', 'size', 'source', 'license', 'secret'):
            data = copy.deepcopy(self.data)
            if change == 'count': data['items'].clear()
            if change == 'size': data['items'][0]['detail'] = '가' * 1025
            if change == 'source': data.pop('source_url')
            if change == 'license': data['license'] = '알 수 없는 라이선스'
            if change == 'secret': data['items'][0]['detail'] = 'https://discord.com/api/webhooks/0/FAKE'
            with self.assertRaises(bot.SafeError): bot.build_payloads(data)[0]

    def test_missing_secret_and_file_precedence(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict('os.environ', {}, clear=True):
            root = Path(folder)
            self.assertEqual(bot.load_webhook(root), '')
            output = io.StringIO()
            with contextlib.redirect_stdout(output), patch.object(bot, 'send_once') as send:
                self.assertEqual(bot.main(['--send'], root), 1)
                send.assert_not_called()
            self.assertIn('.env', output.getvalue())
            with patch.dict('os.environ', {'DISCORD_WEBHOOK_URL': '모의환경변수'}):
                self.assertEqual(bot.load_webhook(root), '모의환경변수')
                (root / '.env').write_text('DISCORD_WEBHOOK_URL=\n', encoding='utf-8-sig')
                self.assertEqual(bot.load_webhook(root), '')
                (root / '.env').write_text('DISCORD_WEBHOOK_URL="모의파일값" # 설명\n', encoding='utf-8-sig')
                self.assertEqual(bot.load_webhook(root), '모의파일값')

    def test_preview_never_sends(self):
        with patch.object(bot, 'load_webhook', return_value='https://discord.com/api/webhooks/0/FAKE'), patch.object(bot, 'send_once') as send, contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(bot.main([]), 0)
            send.assert_not_called()
            self.assertNotIn('/webhooks/', output.getvalue())

    def simulate(self, status=200, error=None, mismatch=False):
        opener = MagicMock()
        if error:
            opener.open.side_effect = error
        else:
            body = {'content': self.payload['content'], 'id': 'mock-message', 'embeds': copy.deepcopy(self.payload['embeds'])}
            if mismatch: body['embeds'][0]['fields'].pop()
            response = Mock(status=status)
            response.read.return_value = json.dumps(body).encode()
            opener.open.return_value.__enter__.return_value = response
        with contextlib.redirect_stdout(io.StringIO()) as output:
            result = bot.send_once('https://example.invalid/mock', self.payload, opener)
        self.assertEqual(opener.open.call_count, 1)
        self.assertNotIn('SENSITIVE', output.getvalue())
        return result, output.getvalue()

    def test_mock_success_and_uncertain(self):
        self.assertEqual(self.simulate()[0], 0)
        self.assertEqual(self.simulate(status=204)[0], 2)
        self.assertEqual(self.simulate(mismatch=True)[0], 2)
        self.assertEqual(self.simulate(error=URLError('SENSITIVE'))[0], 2)

    def test_mock_http_errors(self):
        for status in (401, 404, 429, 500):
            error = HTTPError('SENSITIVE', status, 'SENSITIVE', {'Retry-After': '3'}, io.BytesIO(b'{"retry_after": 2.5}'))
            result, output = self.simulate(error=error)
            self.assertEqual(result, 2)
            self.assertIn(str(status), output)
            if status == 429: self.assertIn('2.5초', output)
            if status in (401, 404): self.assertIn('새 웹후크', output)

    def test_redirect_disabled(self):
        self.assertIsNone(bot.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://example.invalid'))

    def test_variable_counts_and_split_limits(self):
        # 대량 항목은 분할 동작 검증용 복제 데이터이며 실제 수집 결과가 아닙니다.
        for count in (1, 4, 6, 25, 26, 100):
            data = copy.deepcopy(self.data)
            data['items'] = [copy.deepcopy(data['items'][0]) for _ in range(count)]
            for index, item in enumerate(data['items']):
                item['title'] = f'모의 항목 {index}'
            payloads = bot.build_payloads(data)
            actual = []
            for payload in payloads:
                self.assertEqual(len(payload['embeds']), 1)
                embed = payload['embeds'][0]
                self.assertLessEqual(len(embed['fields']), 25)
                all_text = embed['title'] + embed['footer']['text'] + ''.join(f['name'] + f['value'] for f in embed['fields'])
                self.assertLessEqual(len(all_text.encode('utf-16-le')) // 2, 6000)
                actual.extend(f['name'] for f in embed['fields'])
            self.assertEqual(actual, [item['title'] for item in data['items']])

    def test_partial_send_stops(self):
        with patch.object(bot, 'send_once', side_effect=[0, 2, 0]) as send, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bot.send_payloads('모의주소', [self.payload] * 3), 2)
            self.assertEqual(send.call_count, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
