# Install a verified Prune release for this user, without elevation.
& {
    $ErrorActionPreference = 'Stop'
    $repo = $env:PRUNE_REPO
    if (!$repo) { $repo = 'yoyo-wu98/390_ai-cache-cleaner' }
    if ($repo -notmatch '^[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*$') {
        throw 'Use PRUNE_REPO=owner/repo'
    }
    $base = "https://github.com/$repo/releases"
    $version = $env:PRUNE_VERSION
    if (!$version -or $version -eq 'latest') {
        $base += '/latest/download'
    } elseif ($version -match '^v?([0-9][A-Za-z0-9_.-]*)$') {
        $base += "/download/v$($Matches[1])"
    } else {
        throw 'Invalid PRUNE_VERSION'
    }
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
    New-Item -ItemType Directory -Path $tmp | Out-Null
    try {
        $sums = Join-Path $tmp 'SHA256SUMS.txt'
        Invoke-WebRequest -UseBasicParsing -Uri "$base/SHA256SUMS.txt" -OutFile $sums
        $uv = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue
        $pipx = Get-Command pipx -CommandType Application -ErrorAction SilentlyContinue
        if ($uv -or $pipx) {
            $pattern = 'prune_ai-[0-9][A-Za-z0-9._+]*-py3-none-any\.whl'
        } else {
            if (![Environment]::Is64BitOperatingSystem) { throw 'Install uv or pipx on 32-bit Windows' }
            $pattern = 'Prune-windows-x64\.zip'
        }
        $entry = @(Select-String -LiteralPath $sums -Pattern "^([a-f0-9]{64})\s+($pattern)$")
        if ($entry.Count -ne 1) { throw 'Missing or ambiguous checksum for Prune' }
        $groups = $entry[0].Matches[0].Groups
        $expected = $groups[1].Value
        $name = $groups[2].Value
        $asset = Join-Path $tmp $name
        Invoke-WebRequest -UseBasicParsing -Uri "$base/$name" -OutFile $asset
        if ((Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash -ne $expected) {
            throw "SHA256 mismatch for $name"
        }
        if ($uv) {
            & $uv.Source tool install $asset
            if ($LASTEXITCODE) { throw 'uv tool install failed' }
        } elseif ($pipx) {
            & $pipx.Source install $asset
            if ($LASTEXITCODE) { throw 'pipx install failed' }
        } else {
            $dest = Join-Path $env:LOCALAPPDATA 'Prune'
            Expand-Archive -LiteralPath $asset -DestinationPath $tmp
            New-Item -Path $dest -ItemType Directory -Force | Out-Null
            Move-Item -LiteralPath (Join-Path $tmp 'Prune.exe') -Destination $dest
            $env:PATH = "$dest;$env:PATH"
            Write-Host "Add $dest to your user PATH for future shells."
        }
        Write-Host "prune         Visual UI"
        Write-Host "prune --demo  Safe Demo"
        Write-Host "prune --mcp   MCP Server"
    } finally {
        Remove-Item -LiteralPath $tmp -Recurse -Force
    }
}
