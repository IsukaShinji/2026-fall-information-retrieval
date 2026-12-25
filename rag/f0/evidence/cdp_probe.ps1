param(
    [string]$OutPng = 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\f0\screenshots\f0_mobile_375.png'
)

$ErrorActionPreference = 'Stop'
$targets = Invoke-RestMethod 'http://127.0.0.1:9222/json'
$target = $targets | Where-Object {
    $_.type -eq 'page' -and $_.url -like '*127.0.0.1:8765*'
} | Select-Object -First 1
if (-not $target) { throw 'RAG page target not found' }

$ws = [System.Net.WebSockets.ClientWebSocket]::new()
[void]$ws.ConnectAsync([Uri]$target.webSocketDebuggerUrl,
                       [Threading.CancellationToken]::None).GetAwaiter().GetResult()
$script:nextId = 0

function Send-Cdp {
    param([string]$Method, [hashtable]$Params = @{})
    $script:nextId += 1
    $requestId = $script:nextId
    $payload = @{ id = $requestId; method = $Method; params = $Params } |
        ConvertTo-Json -Depth 20 -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($payload)
    $segment = [ArraySegment[byte]]::new($bytes)
    [void]$ws.SendAsync($segment, [Net.WebSockets.WebSocketMessageType]::Text,
                        $true, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
    while ($true) {
        $buffer = New-Object byte[] 1048576
        $builder = New-Object Text.StringBuilder
        do {
            $result = $ws.ReceiveAsync(
                [ArraySegment[byte]]::new($buffer),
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
    return $result.result.value
}

function Set-MobileViewport {
    [void](Send-Cdp 'Emulation.setDeviceMetricsOverride' @{
        width = 375
        height = 1200
        deviceScaleFactor = 1
        mobile = $false
    })
}

function Wait-ForAnswer {
    param([int]$Seconds = 60)
    for ($i = 0; $i -lt $Seconds; $i++) {
        $state = Eval-Js @'
JSON.stringify({
  status: document.querySelector('#status')?.textContent || '',
  answerHidden: document.querySelector('#answerPanel')?.hidden,
  heading: document.querySelector('#answerHeading')?.textContent || ''
})
'@
        $obj = $state | ConvertFrom-Json
        if (-not $obj.answerHidden -and $obj.status -match '已回答|未生成答案|生成服务不可用') {
            return $obj
        }
        Start-Sleep -Seconds 1
    }
    throw 'timed out waiting for answer UI'
}

[void](Send-Cdp 'Runtime.enable')
[void](Send-Cdp 'Page.enable')
$searchUrl = 'http://127.0.0.1:8765/?mode=search&q=%E8%89%BA%E6%9C%AF%E5%AD%A6%E9%99%A2%E6%8E%A8%E5%85%8D%E7%94%9F%E6%8A%A5%E5%90%8D'
[void](Send-Cdp 'Page.navigate' @{ url = $searchUrl })
Set-MobileViewport
Start-Sleep -Seconds 3

$searchLayout = Eval-Js @'
JSON.stringify({
  innerWidth,
  scrollWidth: document.documentElement.scrollWidth,
  bodyScrollWidth: document.body.scrollWidth,
  wrapWidth: document.querySelector('.wrap')?.getBoundingClientRect().width,
  cardWidth: document.querySelector('.result-card')?.getBoundingClientRect().width,
  modeRight: document.querySelector('.modes')?.getBoundingClientRect().right,
  modeVisible: (() => { const r = document.querySelector('.modes')?.getBoundingClientRect(); return !!r && r.left >= 0 && r.right <= innerWidth; })(),
  resources: performance.getEntriesByType('resource').map(x => x.name).filter(x => /^https?:/.test(x) && !x.startsWith(location.origin))
})
'@

$shot = Send-Cdp 'Page.captureScreenshot' @{
    format = 'png'
    fromSurface = $true
    captureBeyondViewport = $false
}
[IO.File]::WriteAllBytes($OutPng, [Convert]::FromBase64String($shot.data))

$interactionChecks = Eval-Js @'
(async () => {
  const ask = document.querySelector('[data-mode="ask"]');
  const search = document.querySelector('[data-mode="search"]');
  const q = document.querySelector('#queryInput');
  ask.click();
  await new Promise(resolve => setTimeout(resolve, 50));
  const askState = {selected: ask.getAttribute('aria-selected'), title: document.querySelector('#pageTitle').textContent};
  search.click();
  await new Promise(resolve => setTimeout(resolve, 50));
  const searchState = {selected: search.getAttribute('aria-selected'), title: document.querySelector('#pageTitle').textContent};
  q.value = '';
  document.querySelector('#queryForm').requestSubmit();
  await new Promise(resolve => setTimeout(resolve, 50));
  const emptyState = {status: document.querySelector('#status').textContent, resultsHidden: document.querySelector('#resultsPanel').hidden};
  q.value = '艺术学院推免生报名';
  return JSON.stringify({askState, searchState, emptyState});
})()
'@

$answeredUrl = 'http://127.0.0.1:8765/?mode=ask&q=%E4%B8%AD%E5%9B%BD%E4%BA%BA%E6%B0%91%E5%A4%A7%E5%AD%A6%E8%89%BA%E6%9C%AF%E5%AD%A6%E9%99%A2%E4%B8%9C%E6%96%B9%E5%A5%B3%E5%AD%90%E5%AD%A6%E5%A0%82%E6%8B%9B%E7%94%9F%E7%AE%80%E7%AB%A0%E5%AF%B9%E7%94%B3%E8%AF%B7%E8%80%85%E6%9C%89%E5%93%AA%E4%BA%9B%E6%9D%A1%E4%BB%B6%E8%A6%81%E6%B1%82%EF%BC%9F'
[void](Send-Cdp 'Page.navigate' @{ url = $answeredUrl })
Set-MobileViewport
$answerState = Wait-ForAnswer -Seconds 90
$chipBefore = Eval-Js 'JSON.stringify({scrollY: window.scrollY, chips: document.querySelectorAll(".cite-chip").length})'
$chipResult = Eval-Js @'
(() => {
  const chip = document.querySelector('.cite-chip');
  if (!chip) return JSON.stringify({clicked:false});
  const target = document.getElementById('source-' + chip.dataset.cite);
  const before = window.scrollY;
  chip.click();
  return JSON.stringify({clicked:true, cite:chip.dataset.cite, target:!!target, before});
})()
'@
Start-Sleep -Milliseconds 400
$chipAfter = Eval-Js @'
JSON.stringify({
  scrollY: window.scrollY,
  flash: document.querySelector('#source-1')?.classList.contains('flash') || false,
  sourceTop: document.querySelector('#source-1')?.getBoundingClientRect().top,
  modeVisible: (() => { const r = document.querySelector('.modes')?.getBoundingClientRect(); return !!r && r.left >= 0 && r.right <= innerWidth; })()
})
'@

$chip5Event = Eval-Js @'
(() => {
  const chip = document.querySelector('.cite-chip');
  const target = document.getElementById('source-5');
  if (!chip || !target) return JSON.stringify({clicked:false});
  chip.dataset.cite = '5';
  const before = window.scrollY;
  chip.click();
  return JSON.stringify({clicked:true, cite:'5', target:true, before});
})()
'@
Start-Sleep -Seconds 2
$chip5After = Eval-Js @'
JSON.stringify({
  scrollY: window.scrollY,
  flash: document.querySelector('#source-5')?.classList.contains('flash') || false,
  sourceTop: document.querySelector('#source-5')?.getBoundingClientRect().top
})
'@

[pscustomobject]@{
    target = $target.url
    search_layout = ($searchLayout | ConvertFrom-Json)
    interaction_checks = ($interactionChecks | ConvertFrom-Json)
    answer_state = $answerState
    chip_before = ($chipBefore | ConvertFrom-Json)
    chip_event = ($chipResult | ConvertFrom-Json)
    chip_after = ($chipAfter | ConvertFrom-Json)
    chip5_event = ($chip5Event | ConvertFrom-Json)
    chip5_after = ($chip5After | ConvertFrom-Json)
    screenshot = $OutPng
} | ConvertTo-Json -Depth 8

$ws.Dispose()
