# Generate the GIN application icon locally. Requires Windows PowerShell.
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Drawing
$images = foreach ($s in @(16,24,32,48,64,128,256)) {
    $bmp=[Drawing.Bitmap]::new($s,$s)
    $g=[Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode='AntiAlias'
    $g.ScaleTransform(($s/128.0),($s/128.0))
    $g.Clear([Drawing.Color]::FromArgb(23,28,46))
    $mint=[Drawing.Pen]::new([Drawing.Color]::FromArgb(94,238,200),16)
    $orange=[Drawing.Pen]::new([Drawing.Color]::FromArgb(251,155,142),12)
    $g.DrawArc($mint,24,23,80,82,0,314)
    $g.DrawLine($mint,64,64,112,64)
    $g.DrawLine($orange,92,18,117,18)
    $stream=[IO.MemoryStream]::new()
    $bmp.Save($stream,[Drawing.Imaging.ImageFormat]::Png)
    [PSCustomObject]@{Size=$s;Bytes=$stream.ToArray()}
    $stream.Dispose();$mint.Dispose();$orange.Dispose();$g.Dispose();$bmp.Dispose()
}
$w=[IO.BinaryWriter]::new([IO.File]::Create((Join-Path $PSScriptRoot 'GIN.ico')))
try{
    $w.Write([uint16]0);$w.Write([uint16]1);$w.Write([uint16]$images.Count)
    $offset=6+16*$images.Count
    foreach($i in $images){
        $w.Write([byte]($i.Size%256));$w.Write([byte]($i.Size%256));$w.Write([uint16]0)
        $w.Write([uint16]1);$w.Write([uint16]32);$w.Write([uint32]$i.Bytes.Length);$w.Write([uint32]$offset)
        $offset+=$i.Bytes.Length
    }
    foreach($i in $images){$w.Write([byte[]]$i.Bytes)}
}finally{$w.Dispose()}
