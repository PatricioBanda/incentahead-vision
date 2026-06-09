$path = Join-Path $PSScriptRoot 'workbook-rules.json'
$json = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json

$dataset = $json.datasets | Where-Object { $_.key -eq 'amcubed' }
if (-not $dataset) {
  throw 'Dataset amcubed not found.'
}

$dataset | Add-Member -NotePropertyName executionRules -NotePropertyValue ([pscustomobject]@{
  source = 'C:\Users\Lenovo\Documents\Incentahead vision\web_dashboard\_source_cache\05_AMCubed\05_AMCubed_Execucao.xlsx'
  sheetName = 'Investimentos Executados'
  headerRow = 6
  subheaderRow = 7
  dataStartRow = 8
  wpColumn = 2
  rubricaColumn = 5
  comparisonBasis = [pscustomobject]@{
    mode = 'direct_period_column'
  }
  thresholdWarn = 0.01
  thresholdError = 0.02
}) -Force

$dataset | Add-Member -NotePropertyName movementRules -NotePropertyValue ([pscustomobject]@{
  enabled = $true
  personnelWpOrderRanges = @(
    [pscustomobject]@{ wp = 'WP11'; min = 378; max = 382 }
    [pscustomobject]@{ wp = 'WP14'; min = 383; max = 387 }
    [pscustomobject]@{ wp = 'WP16'; min = 388; max = 392 }
    [pscustomobject]@{ wp = 'WP17'; min = 393; max = 397 }
    [pscustomobject]@{ wp = 'WP18'; min = 398; max = 402 }
    [pscustomobject]@{ wp = 'WP19'; min = 403; max = 407 }
    [pscustomobject]@{ wp = 'WP21'; min = 408; max = 412 }
  )
  wpOrderRanges = @(
    [pscustomobject]@{ wp = 'WP11'; min = 379; max = 381 }
    [pscustomobject]@{ wp = 'WP14'; min = 384; max = 386 }
    [pscustomobject]@{ wp = 'WP16'; min = 389; max = 391 }
    [pscustomobject]@{ wp = 'WP17'; min = 394; max = 396 }
    [pscustomobject]@{ wp = 'WP18'; min = 399; max = 401 }
    [pscustomobject]@{ wp = 'WP19'; min = 404; max = 406 }
    [pscustomobject]@{ wp = 'WP21'; min = 409; max = 411 }
  )
}) -Force

$dataset.source = 'C:\Users\Lenovo\Documents\Incentahead vision\web_dashboard\_source_cache\05_AMCubed\05_AMCubed_Mapa.xlsx'

$json | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath $path -Encoding UTF8
