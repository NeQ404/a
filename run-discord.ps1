param([switch]$Send)
$ErrorActionPreference = 'Stop'
# PowerShell과 Python의 한글 출력을 UTF-8로 맞춥니다.
$OutputEncoding = [System.Text.UTF8Encoding]::new()
[Console]::OutputEncoding = $OutputEncoding
# Python 3.10 이상을 설치하고 python 명령을 사용할 수 있게 설정합니다.
$botArguments = @('-X', 'utf8', (Join-Path $PSScriptRoot 'discord_bot.py'))
# 기본은 미리보기이며, 승인 후 -Send를 지정하면 실제 전송합니다.
if ($Send) { $botArguments += '--send' }
& python @botArguments
exit $LASTEXITCODE
