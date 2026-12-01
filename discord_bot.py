"""collected.json을 미리 보거나 승인 후 Discord 웹후크로 한 번 전송합니다."""
import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent
LICENSES = {
    'CC BY-SA 4.0': 'https://creativecommons.org/licenses/by-sa/4.0/',
    'CC BY-SA 3.0': 'https://creativecommons.org/licenses/by-sa/3.0/',
}


class SafeError(Exception):
    """사용자 데이터와 비밀 주소를 포함하지 않는 오류입니다."""


def text(value, limit):
    if not isinstance(value, str) or not value.strip():
        raise SafeError('필수 문자열이 없거나 비어 있습니다.')
    # 입력 데이터에 비밀 웹후크가 섞여 있어도 미리보기로 노출하지 않습니다.
    if re.search(r'(?i)(?:discord(?:app)?\.com|discord\.com).*?/webhooks/', value):
        raise SafeError('입력 데이터에 웹후크 주소가 포함되어 중단했습니다.')
    if len(value.encode('utf-16-le')) // 2 > limit:
        raise SafeError('Discord 글자 수 제한을 초과했습니다. 내용을 줄여 주세요.')
    return value


def public_url(value):
    value = text(value, 1024)
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password:
        raise SafeError('원문 또는 출처 링크 형식이 올바르지 않습니다.')
    if any(c.isspace() for c in value) or any(c in value for c in '<>'):
        raise SafeError('링크에 허용되지 않는 문자가 있습니다.')
    return value


def format_detail(detail):
    # 기존 상세에서 확인된 가격만 강조하고 나머지 정보는 그대로 유지합니다.
    lines = detail.splitlines()
    match = re.fullmatch(r'현재가 ([\d,]+)원 / 정상가 ([\d,]+)원 / 할인 (\d+)%', lines[0])
    if match:
        current, normal, discount = match.groups()
        lines[0] = f'**{current}원**  ·  **{discount}% 할인**\n정상가 {normal}원'
    for index, line in enumerate(lines):
        if line.startswith('수집 시각(KST): '):
            try:
                stamp = datetime.fromisoformat(line.split(': ', 1)[1])
                lines[index] = f'가격 확인: {stamp:%Y.%m.%d %H:%M} (KST)'
            except ValueError:
                pass
    return '\n'.join(lines)


def build_payloads(data):
    if not isinstance(data, dict):
        raise SafeError('collected.json 최상위는 객체여야 합니다.')
    title = text(data.get('title'), 256)
    items = data.get('items')
    if not isinstance(items, list) or not items:
        raise SafeError('collected.json의 items에 최소 한 항목이 필요합니다.')
    source = text(data.get('source_name'), 256)
    source_url = public_url(data.get('source_url'))
    if 'license' not in data:
        raise SafeError('license를 명시해 주세요. 미확인은 null로 지정합니다.')
    footer = f'출처: {source}\n{source_url}'
    license_info = data['license']
    if license_info is not None:
        if isinstance(license_info, str):
            name = text(license_info, 256)
            link = data.get('license_url') or LICENSES.get(name)
        elif isinstance(license_info, dict):
            name = text(license_info.get('name'), 256)
            link = license_info.get('url') or LICENSES.get(name)
        else:
            raise SafeError('license는 null, 이름 문자열 또는 name/url 객체여야 합니다.')
        link = public_url(link)
        footer += f'\n데이터 가공 · {name}\n{link}'
    fields = []
    for item in items:
        if not isinstance(item, dict):
            raise SafeError('항목은 title/detail/url 객체여야 합니다.')
        name = text(item.get('title'), 256)
        detail = text(item.get('detail'), 1024)
        link = public_url(item.get('url'))
        label = 'Steam에서 보기' if urllib.parse.urlsplit(link).hostname == 'store.steampowered.com' else '원문 보기'
        value = text(f'{format_detail(detail)}\n[{label}](<{link}>)', 1024)
        fields.append({'name': name, 'value': value, 'inline': False})
    # 사용자 항목 수는 제한하지 않고 Discord의 필드/총 글자 제한만 지킵니다.
    text(footer, 2048)
    units = lambda value: len(value.encode('utf-16-le')) // 2
    base = units(title + footer)
    groups, group, size = [], [], base
    for field in fields:
        addition = units(field['name'] + field['value'])
        if group and (len(group) == 25 or size + addition > 6000):
            groups.append(group)
            group, size = [], base
        group.append(field)
        size += addition
    if group:
        groups.append(group)
    payloads = []
    for index, group in enumerate(groups, 1):
        embed = {'title': title, 'color': 0x66C0F4, 'fields': group, 'footer': {'text': footer}}
        payloads.append({'content': f'한국 스팀 가격 안내 · 총 {len(items)}건 · {index}/{len(groups)}', 'embeds': [embed], 'allowed_mentions': {'parse': []}})
    if sum(len(p['embeds'][0]['fields']) for p in payloads) != len(items):
        raise SafeError('분할 메시지의 항목 개수가 원본과 다릅니다.')
    return payloads


def load_webhook(root=ROOT):
    env_file = root / '.env'
    # 파일이 존재하면 환경 변수로 대체하지 않습니다. 파일은 읽기만 합니다.
    if env_file.exists():
        values = []
        for line in env_file.read_text(encoding='utf-8-sig').splitlines():
            line = line.strip()
            if line.startswith('export '):
                line = line[7:].lstrip()
            key, sep, value = line.partition('=')
            if sep and key.strip() == 'DISCORD_WEBHOOK_URL':
                value = value.strip()
                if value.startswith(('"', "'")):
                    quote = value[0]
                    end = value.find(quote, 1)
                    if end < 0 or (value[end + 1:].strip() and not value[end + 1:].strip().startswith('#')):
                        raise SafeError('.env의 따옴표 형식을 확인해 주세요.')
                    value = value[1:end]
                else:
                    value = re.split(r'\s+#', value, maxsplit=1)[0].strip()
                values.append(value)
        if len(values) > 1:
            raise SafeError('.env에 DISCORD_WEBHOOK_URL이 중복되어 있습니다.')
        return values[0] if values else ''
    return os.environ.get('DISCORD_WEBHOOK_URL', '').strip()


def webhook_endpoint(value):
    # 외부 호스트로 비밀 주소를 전송하거나 리다이렉트하지 않습니다.
    if not re.fullmatch(r'https://(?:discord\.com|discordapp\.com)/api/(?:v\d+/)?webhooks/\d+/[A-Za-z0-9._-]+', value):
        raise SafeError('웹후크 주소 형식이 잘못되었습니다. .env의 주소를 확인해 주세요.')
    return value + '?wait=true'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send_once(endpoint, payload, opener=None):
    opener = opener or urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(endpoint, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'), headers={'Content-Type': 'application/json', 'User-Agent': 'CC-DiscordNotifier/1.0'}, method='POST')
    try:
        # 전송 호출은 한 번뿐이며 자동 재시도하지 않습니다.
        with opener.open(request, timeout=20) as response:
            status = response.status
            if status == 204:
                print('HTTP 204: 요청은 수락됐지만 저장 및 화면 표시는 미확인입니다. 재전송하지 않습니다.')
                return 2
            if status != 200:
                print('전송 결과가 불확실합니다. 채널을 확인하세요. 자동 재전송하지 않습니다.')
                return 2
            message = json.loads(response.read(1000000).decode('utf-8'))
            embeds = message.get('embeds', [])
            expected = payload['embeds'][0]
            if not message.get('id') or len(embeds) != 1:
                raise ValueError('응답 구조 불일치')
            received = embeds[0]
            actual_fields = received.get('fields', [])
            if message.get('content') != payload.get('content') or received.get('title') != expected['title'] or received.get('footer', {}).get('text') != expected['footer']['text'] or len(actual_fields) != len(expected['fields']):
                raise ValueError('응답 내용 불일치')
            for actual, wanted in zip(actual_fields, expected['fields']):
                if actual.get('name') != wanted['name'] or actual.get('value') != wanted['value'] or actual.get('inline', False) is not False:
                    raise ValueError('항목 불일치')
            print(f'전송 성공: Discord 응답에서 항목 {len(actual_fields)}개와 출처·라이선스 일치를 확인했습니다.')
            print('Discord 채널에서 전체 항목이 보이는지 직접 확인해 주세요. 화면 표시는 아직 미확인입니다.')
            return 0
    except urllib.error.HTTPError as error:
        code = error.code
        if code in (401, 404):
            print(f'전송 실패: HTTP {code}. 즉시 중단했습니다. 새 웹후크를 만들어 .env에 넣어 주세요.')
        elif code == 429:
            wait = None
            try:
                body = json.loads(error.read(4096))
                wait = float(body.get('retry_after', error.headers.get('Retry-After')))
                if not math.isfinite(wait) or wait < 0:
                    wait = None
            except Exception:
                try:
                    wait = float(error.headers.get('Retry-After'))
                    if not math.isfinite(wait) or wait < 0:
                        wait = None
                except Exception:
                    wait = None
            print(f'전송 제한: HTTP 429. 최소 {wait:g}초 대기해 주세요. 자동 재전송하지 않습니다.' if wait is not None else '전송 제한: HTTP 429. 대기 시간을 확인할 수 없습니다. 자동 재전송하지 않습니다.')
        else:
            print(f'전송 실패 또는 결과 불확실: HTTP {code}. 채널을 확인해 주세요. 자동 재전송하지 않습니다.')
        return 2
    except Exception:
        # 라이브러리 예외에는 요청 주소가 포함될 수 있어 원문을 출력하지 않습니다.
        print('전송 결과 불확실: 통신 또는 응답 검증 오류입니다. 채널을 확인하세요. 자동 재전송하지 않습니다.')
        return 2


def send_payloads(endpoint, payloads):
    # 각 분할 메시지는 한 번만 보냅니다. 실패 시 남은 메시지도 중단합니다.
    for index, payload in enumerate(payloads, 1):
        result = send_once(endpoint, payload)
        if result:
            print(f'{index}/{len(payloads)}번째 메시지에서 중단했습니다. 앞선 {index - 1}개는 응답 확인 완료. 전체 명령을 다시 실행하면 중복될 수 있습니다.')
            return result
    return 0


def main(argv=None, root=ROOT):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description='기본 실행은 미리보기입니다. 승인 후 --send로 구성된 메시지를 순차 전송합니다.')
    parser.add_argument('--send', action='store_true', help='사용자 승인 후 분할 메시지를 각각 한 번 전송')
    args = parser.parse_args(argv)
    stage = '설정 읽기'
    try:
        secret = load_webhook(root)
        if not secret:
            print('웹후크가 없습니다. 저장소 루트 .env의 DISCORD_WEBHOOK_URL에 주소를 넣어 주세요. 전송하지 않았습니다.')
            return 1
        endpoint = webhook_endpoint(secret)
        stage = 'collected.json 읽기 및 메시지 검증'
        data = json.loads((root / 'collected.json').read_text(encoding='utf-8-sig'))
        payloads = build_payloads(data)
        if secret in json.dumps(payloads, ensure_ascii=False):
            raise SafeError('메시지에 비밀 주소가 포함되어 중단했습니다.')
        print(f'구성 검증 통과: 총 {len(data["items"])}개 항목, 메시지 {len(payloads)}개. 출처·라이선스 규칙 확인.')
        if not args.send:
            print('미리보기 전용입니다. 실제 전송은 하지 않았습니다.')
            print(json.dumps(payloads, ensure_ascii=False, indent=2))
            return 0
        stage = 'Discord 전송'
        return send_payloads(endpoint, payloads)
    except SafeError as error:
        print(f'중단 [{stage}]: {error}')
    except FileNotFoundError:
        print(f'중단 [{stage}]: 필요한 파일이 없습니다. collected.json 위치를 확인해 주세요.')
    except (json.JSONDecodeError, UnicodeError):
        print(f'중단 [{stage}]: UTF-8 또는 JSON 형식 오류입니다. 파일 내용을 확인해 주세요.')
    except Exception:
        print(f'중단 [{stage}]: 처리 오류입니다. 민감정보 보호를 위해 예외 원문은 출력하지 않습니다.')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
