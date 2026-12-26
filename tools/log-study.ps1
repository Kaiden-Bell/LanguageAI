# Saves the study session you copied from ChatGPT. See docs/DAILY_CHECK.md.
#   log-study.ps1          save what is on the clipboard
#   log-study.ps1 -Setup   set the app's address and your API key
# Works in Windows PowerShell 5.1 and later. Keep this file ASCII: 5.1 misreads anything else.
param([switch]$Setup)
$ErrorActionPreference = 'Stop'

function Stop-Here($Message) {
    Write-Host $Message -ForegroundColor Yellow
    exit 1
}

# What was copied can't move the cursor or hide a line of the preview.
function Show-Line($Line) { Write-Host ($Line -replace '\p{Cc}', ' ') }

$config = Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'SpanishRanked/config.xml'
if ($Setup -or -not (Test-Path $config)) {
    $url = (Read-Host 'Address you open the app at (https://...)').Trim().TrimEnd('/')
    if ($url -notmatch '^(https://|http://(127\.0\.0\.1|localhost)(:\d+)?(/|$))') {
        Stop-Here "Use the https:// address, so the key isn't sent in the clear."
    }
    $key = Read-Host 'API key (Settings > API keys)' -AsSecureString
    if ($key.Length -eq 0) { Stop-Here 'No key given.' }
    New-Item -ItemType Directory -Force (Split-Path $config) | Out-Null
    # On Windows, a SecureString is encrypted for this account on this computer.
    [pscustomobject]@{ Url = $url; Key = $key } | Export-Clixml $config
    Write-Host 'Saved.'
    if ($Setup) { exit 0 }
}
$saved = Import-Clixml $config

$text = (Get-Clipboard -Raw) -replace '(?m)^\s*```.*$', ''
try { $session = $text | ConvertFrom-Json } catch { $session = $null }
if (-not $session -or -not $session.terms -or -not $session.sentences) {
    Stop-Here "That isn't a study session. Copy the block ChatGPT wrote and try again."
}

Show-Line "$($session.activity_type), $($session.duration_minutes) min"
foreach ($term in $session.terms) {
    $meaning = if ($session.meanings) { $session.meanings.$term }
    if ($meaning) { Show-Line "  $term - $meaning" } else { Show-Line "  $term" }
}
foreach ($sentence in $session.sentences) { Show-Line "  `"$sentence`"" }
if ((Read-Host 'Save this? [y/N]') -notmatch '^[yY]') { Stop-Here 'Not saved.' }

$key = (New-Object System.Net.NetworkCredential('', $saved.Key)).Password
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$request = @{
    Uri = "$($saved.Url)/api/v1/study-sessions"
    Method = 'Post'
    Headers = @{ Authorization = "Bearer $key" }
    ContentType = 'application/json'
    # As bytes: 5.1 sends a string as Latin-1 and breaks the accents.
    Body = [Text.Encoding]::UTF8.GetBytes($text)
    TimeoutSec = 30
}
try {
    $result = Invoke-RestMethod @request
} catch {
    $response = $_.Exception.Response
    if (-not $response) {
        Stop-Here 'No answer from the app. Is Tailscale on? Look in the Notebook before you try again: it may have been saved.'
    }
    $status = [int]$response.StatusCode
    if ($status -eq 401) { Stop-Here 'The key was refused. Make a new one in Settings, then run this with -Setup.' }
    $why = "the app answered $status."
    if ($status -eq 422) {
        $detail = "$($_.ErrorDetails.Message)"
        if (-not $detail -and $response.PSObject.Methods['GetResponseStream']) {
            $stream = $response.GetResponseStream()
            if ($stream.CanSeek) { $stream.Position = 0 }
            $detail = (New-Object IO.StreamReader($stream)).ReadToEnd()
        }
        try {
            $why = (($detail | ConvertFrom-Json).detail | ForEach-Object {
                $at = ($_.loc | Select-Object -Skip 1 | Where-Object { $_ -is [string] }) -join ' '
                if ($at) { "${at}: $($_.msg)" } else { $_.msg } }) -join '; '
        } catch { }
    }
    Stop-Here "Not saved: $why"
}
Write-Host "Saved: +$($result.award.awarded_xp) XP." -ForegroundColor Green
# So running it twice can't log the session twice.
try { Set-Clipboard -Value 'Saved to SpanishRanked' } catch {
    Write-Host "The block is still on the clipboard. Don't run this again, or it is logged twice." -ForegroundColor Yellow
}
