param(
    [Parameter(Mandatory=$true)][string]$Source,
    [Parameter(Mandatory=$true)][string]$Cache,
    [Parameter(Mandatory=$true)][int]$Page
)

$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime]
$null = [Windows.Data.Pdf.PdfPageRenderOptions,Windows.Data.Pdf,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } |
    Select-Object -First 1
$asActionTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and -not $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } |
    Select-Object -First 1

function Await-Result($operation, [type]$resultType) {
    $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}

$pdfStream = [IO.File]::OpenRead($Source)
$randomAccess = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($pdfStream)
$document = Await-Result ([Windows.Data.Pdf.PdfDocument]::LoadFromStreamAsync($randomAccess)) ([Windows.Data.Pdf.PdfDocument])
if ($Page -lt 0 -or $Page -ge $document.PageCount) { throw 'Page out of range.' }
$pdfPage = $document.GetPage($Page)
$stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
try {
    $options = [Windows.Data.Pdf.PdfPageRenderOptions]::new()
    $options.DestinationWidth = 1500
    $action = $pdfPage.RenderToStreamAsync($stream, $options)
    $null = $asActionTask.Invoke($null, @($action)).GetAwaiter().GetResult()
    $stream.Seek(0)
    $inputStream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream)
    $out = [IO.File]::Create((Join-Path $Cache 'page.png'))
    try { $inputStream.CopyTo($out) } finally { $out.Dispose() }
} finally {
    $stream.Dispose()
    $pdfPage.Dispose()
    $randomAccess.Dispose()
    $pdfStream.Dispose()
}
Write-Output $document.PageCount
