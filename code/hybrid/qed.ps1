# `qed` for a PowerShell agent. A sandboxed account often cannot run the project's Python, but it can always write files.
function qed {
    $text = @($input) -join "`n"
    $head = @($args | ForEach-Object {
        $word = $_ -join ','
        if ($word -match '^[\w@%+=:,./-]+$') { $word } else { "'" + $word.Replace("'", "'`"'`"'") + "'" }
    }) -join ' '
    $box = '<<mailbox>>'
    $name = [guid]::NewGuid().ToString('N')
    if (-not (Test-Path -LiteralPath "$box/open")) { throw 'This turn has ended.' }
    [IO.File]::WriteAllText("$box/requests/$name.tmp", (@($head, $text) -ne '') -join "`n")
    Move-Item -LiteralPath "$box/requests/$name.tmp" "$box/requests/$name.qed"
    $end = (Get-Date).AddSeconds(60)
    while ((Test-Path -LiteralPath "$box/open") -and (Get-Date) -lt $end) {
        try { $answer = ([IO.File]::ReadAllText("$box/inbox.json") | ConvertFrom-Json).answers.$name } catch { $answer = $null }
        if ($answer) { return $answer | ConvertTo-Json -Depth 20 -Compress }
        Start-Sleep -Milliseconds 100
    }
    throw 'No answer yet. It will appear in the inbox, or see the Board history before you repeat it.'
}
