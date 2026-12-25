param(
    [string]$Url = 'http://127.0.0.1:8765/',
    [string]$JsFile = 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\f1\evidence\f1_inject_test007.js',
    [string]$OutPng = 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\f1\screenshots\f1_test007_stale.png',
    [string]$OutJson = 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\f1\evidence\f1_test007_render.json'
)
$ErrorActionPreference = 'Stop'
$targets = Invoke-RestMethod 'http://127.0.0.1:9222/json'
$target = $targets | Where-Object {
    $_.type -eq 'page' -and $_.url -like '*127.0.0.1:8765*'
} | Select-Object -First 1
if (-not $target) { throw 'RAG page target not found on 9222' }

$ws = [System.Net.WebSockets.ClientWebSocket]::new()
[void]$ws.ConnectAsync([Uri]$target.webSocketDebuggerUrl,
                       [Threading.CancellationToken]::None).GetAwaiter().GetResult()
$script:nextId = 0

function Send-Cdp {
    param([string]$Method, [hashtable]$Params = @{})
    $script:nextId += 1
    $requestId = $script:nextId
    $payload = @{ id = $requestId; method = $Method; params = $Params } |
        ConvertTo-Json -Depth 30 -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($payload)
    [void]$ws.SendAsync([ArraySegment[byte]]::new($bytes),
        [Net.WebSockets.WebSocketMessageType]::Text, $true,
        [Threading.CancellationToken]::None).GetAwaiter().GetResult()
    while ($true) {
        $buffer = New-Object byte[] 1048576
        $builder = New-Object Text.StringBuilder
        do {
            $result = $ws.ReceiveAsync([ArraySegment[byte]]::new($buffer),
                [Threading.CancellationToken]::None).GetAwaiter().GetResult()
            [void]$builder.Append([Text.Encoding]::UTF8.GetString($buffer, 0, $result.Count))
        } while (-not $result.EndOfMessage)
        $message = $builder.ToString() | ConvertFrom-Json
        if ($message.id -eq $requestId) {
            if ($message.error) { throw ($message.error | ConvertTo-Json -Compress) }
            return $message.result
        }
    }
}

function Eval-Js {
    param([string]$Expression)
    $result = Send-Cdp 'Runtime.evaluate' @{
        expression = $Expression
        returnByValue = $true
        awaitPromise = $true
    }
    if ($result.exceptionDetails) { throw ($result.exceptionDetails | ConvertTo-Json -Depth 10) }
    return $result.result.value
}

[void](Send-Cdp 'Runtime.enable')
[void](Send-Cdp 'Page.enable')
[void](Send-Cdp 'Emulation.setDeviceMetricsOverride' @{
    width = 1280; height = 1600; deviceScaleFactor = 1; mobile = $false
})
[void](Send-Cdp 'Page.navigate' @{ url = $Url })
Start-Sleep -Seconds 3

$expr = Get-Content -Raw -Encoding UTF8 $JsFile
$render = Eval-Js $expr
Start-Sleep -Milliseconds 800

$shot = Send-Cdp 'Page.captureScreenshot' @{
    format = 'png'; fromSurface = $true; captureBeyondViewport = $true
}
[IO.File]::WriteAllBytes($OutPng, [Convert]::FromBase64String($shot.data))

$layout = Eval-Js @'
JSON.stringify({
  panels: {answerHidden: document.getElementById('answerPanel').hidden,
           resultsHidden: document.getElementById('resultsPanel').hidden},
  staleCount: document.querySelectorAll('#answerSources .stale').length,
  sources: document.querySelectorAll('#answerSources .source-card').length,
  bodyWidth: document.body.scrollWidth,
  innerWidth: window.innerWidth
})
'@

[pscustomobject]@{
    url = $Url
    render = ($render | ConvertFrom-Json)
    layout = ($layout | ConvertFrom-Json)
    screenshot = $OutPng
} | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 $OutJson
Get-Content -Raw -Encoding UTF8 $OutJson
$ws.Dispose()
