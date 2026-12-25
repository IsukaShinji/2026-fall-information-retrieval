param(
    [string]$Url = 'http://127.0.0.1:8765/',
    [string]$JsFile = 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\h5h\h5h_ui_inject.js',
    [string]$OutJson = 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\h5h\h5h_ui.json'
)
$ErrorActionPreference = 'Stop'
$targets = Invoke-RestMethod 'http://127.0.0.1:9222/json'
$target = $targets | Where-Object { $_.type -eq 'page' -and $_.url -like '*127.0.0.1:8765*' } | Select-Object -First 1
if (-not $target) { throw 'RAG page target not found on 9222' }

$ws = [System.Net.WebSockets.ClientWebSocket]::new()
[void]$ws.ConnectAsync([Uri]$target.webSocketDebuggerUrl, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
$script:nextId = 0

function Send-Cdp {
    param([string]$Method, [hashtable]$Params = @{})
    $script:nextId += 1
    $requestId = $script:nextId
    $payload = @{ id = $requestId; method = $Method; params = $Params } | ConvertTo-Json -Depth 30 -Compress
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
        if ($message.id -eq $requestId) {
            if ($message.error) { throw ($message.error | ConvertTo-Json -Compress) }
            return $message.result
        }
    }
}

function Eval-Js {
    param([string]$Expression)
    $result = Send-Cdp 'Runtime.evaluate' @{ expression = $Expression; returnByValue = $true; awaitPromise = $true }
    if ($result.exceptionDetails) { throw ($result.exceptionDetails | ConvertTo-Json -Depth 10) }
    return $result.result.value
}

[void](Send-Cdp 'Runtime.enable')
[void](Send-Cdp 'Page.enable')
[void](Send-Cdp 'Emulation.setDeviceMetricsOverride' @{ width = 1280; height = 1600; deviceScaleFactor = 1; mobile = $false })
[void](Send-Cdp 'Page.navigate' @{ url = $Url })
Start-Sleep -Seconds 3
$render = Eval-Js (Get-Content -Raw -Encoding UTF8 $JsFile) | ConvertFrom-Json
[void](Send-Cdp 'Emulation.setDeviceMetricsOverride' @{ width = 375; height = 900; deviceScaleFactor = 1; mobile = $true })
Start-Sleep -Milliseconds 500
$layoutRaw = Eval-Js @'
JSON.stringify({
  bodyWidth: document.body.scrollWidth,
  rootWidth: document.documentElement.scrollWidth,
  innerWidth: window.innerWidth
})
'@
$layout = $layoutRaw | ConvertFrom-Json
$layout | Add-Member -NotePropertyName noHorizontalOverflow -NotePropertyValue ($layout.bodyWidth -le $layout.innerWidth -and $layout.rootWidth -le $layout.innerWidth)

$max = $render.maxYearChecks
$yearOk = ($max.valid2026 -eq 2026) -and ($null -eq $max.old1999) -and ($null -eq $max.future2027) -and ($null -eq $max.embedded) -and ($null -eq $max.trailing) -and ($max.valid2021 -eq 2021)
$pass = ($render.stale5 -eq 4) -and ($render.stale12 -eq 1) -and $yearOk -and $render.answeredOk -and $render.jumpOk -and $render.refusedOk -and $render.refusedSearchOk -and $render.degradedOk -and $render.searchModeOk -and $render.askModeOk -and $render.askNoteOk -and $layout.noHorizontalOverflow
$payload = [pscustomobject]@{ url = $Url; render = $render; layout = $layout; pass = $pass }
[IO.File]::WriteAllText($OutJson, ($payload | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))
Get-Content -Raw -Encoding UTF8 $OutJson
$ws.Dispose()
