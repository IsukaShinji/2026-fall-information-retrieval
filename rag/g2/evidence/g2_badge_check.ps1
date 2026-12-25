param(
    [string]$Url,
    [string]$OutPng = 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\g2\evidence\g2_test007_live.png',
    [string]$OutJson = 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\g2\evidence\g2_badge_check.json'
)
$ErrorActionPreference = 'Stop'
$targets = Invoke-RestMethod 'http://127.0.0.1:9222/json'
$target = $targets | Where-Object { $_.type -eq 'page' -and $_.url -like '*127.0.0.1:8765*' } | Select-Object -First 1
if (-not $target) { throw 'RAG page target not found' }

$ws = [System.Net.WebSockets.ClientWebSocket]::new()
[void]$ws.ConnectAsync([Uri]$target.webSocketDebuggerUrl, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
$script:nextId = 0

function Send-Cdp {
    param([string]$Method, [hashtable]$Params = @{})
    $script:nextId += 1
    $payload = @{ id = $script:nextId; method = $Method; params = $Params } | ConvertTo-Json -Depth 30 -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($payload)
    [void]$ws.SendAsync([ArraySegment[byte]]::new($bytes), [Net.WebSockets.WebSocketMessageType]::Text, $true, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
    while ($true) {
        $buffer = New-Object byte[] 1048576
        $builder = New-Object Text.StringBuilder
        do {
            $result = $ws.ReceiveAsync([ArraySegment[byte]]::new($buffer), [Threading.CancellationToken]::None).GetAwaiter().GetResult()
            [void]$builder.Append([Text.Encoding]::UTF8.GetString($buffer, 0, $result.Count))
        } while (-not $result.EndOfMessage)
        $message = $builder.ToString() | ConvertFrom-Json
        if ($message.id -eq $script:nextId) {
            if ($message.error) { throw ($message.error | ConvertTo-Json -Compress) }
            return $message.result
        }
    }
}
function Eval-Js([string]$Expression) {
    $r = Send-Cdp 'Runtime.evaluate' @{ expression = $Expression; returnByValue = $true; awaitPromise = $true }
    if ($r.exceptionDetails) { throw ($r.exceptionDetails | ConvertTo-Json -Depth 10) }
    return $r.result.value
}

[void](Send-Cdp 'Runtime.enable')
[void](Send-Cdp 'Page.enable')
[void](Send-Cdp 'Emulation.setDeviceMetricsOverride' @{ width = 1280; height = 1600; deviceScaleFactor = 1; mobile = $false })
[void](Send-Cdp 'Page.navigate' @{ url = $Url })

$state = $null
for ($i = 0; $i -lt 120; $i++) {
    $raw = Eval-Js @'
JSON.stringify({
  status: document.querySelector('#status')?.textContent || '',
  answerHidden: document.querySelector('#answerPanel')?.hidden,
  heading: document.querySelector('#answerHeading')?.textContent || '',
  sources: document.querySelectorAll('#answerSources .source-card').length,
  stale: Array.from(document.querySelectorAll('#answerSources .stale')).map(x => x.textContent),
  years: Array.from(document.querySelectorAll('#answerSources .year')).map(x => x.textContent)
})
'@
    $state = $raw | ConvertFrom-Json
    if (-not $state.answerHidden -and $state.status -match '已回答|未生成答案|生成服务不可用') { break }
    Start-Sleep -Seconds 1
}
if (-not $state) { throw 'timed out waiting for answer UI' }
Start-Sleep -Milliseconds 500

$shot = Send-Cdp 'Page.captureScreenshot' @{ format = 'png'; fromSurface = $true; captureBeyondViewport = $true }
[IO.File]::WriteAllBytes($OutPng, [Convert]::FromBase64String($shot.data))

[pscustomobject]@{
    url = $Url
    status = $state.status
    heading = $state.heading
    sources = $state.sources
    stale_count = $state.stale.Count
    stale_texts = $state.stale
    years = $state.years
    screenshot = $OutPng
} | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 $OutJson
Get-Content -Raw -Encoding UTF8 $OutJson
$ws.Dispose()
