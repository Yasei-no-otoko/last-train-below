# SPDX-License-Identifier: MIT
# A deliberately small SVG subset for web/mark.svg. Uses Windows GDI+ only.
using namespace System.Drawing
using namespace System.Drawing.Drawing2D
using namespace System.Drawing.Imaging
using namespace System.IO

[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Svg,
    [Parameter(Mandatory)][string]$Output
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

function Add-TrainContour {
    param([GraphicsPath]$Shape, [string]$Data)
    $tokens = $Data.Trim() -split '\s+'
    $at = 0
    while ($at -lt $tokens.Length) {
        $operation = $tokens[$at++]
        if ($operation -ceq 'Z') {
            $Shape.CloseFigure()
            continue
        }
        [single]$x = $tokens[$at++]
        [single]$y = $tokens[$at++]
        if ($operation -ceq 'M') {
            $Shape.StartFigure()
        } elseif ($operation -ceq 'L') {
            $Shape.AddLine($px, $py, $x, $y)
        } elseif ($operation -ceq 'C') {
            [single]$cx = $tokens[$at++]
            [single]$cy = $tokens[$at++]
            [single]$ex = $tokens[$at++]
            [single]$ey = $tokens[$at++]
            $Shape.AddBezier($px, $py, $x, $y, $cx, $cy, $ex, $ey)
            $x = $ex
            $y = $ey
        } else {
            throw "Unsupported mark path command $operation"
        }
        $px = $x
        $py = $y
    }
}

function Get-TrainIconPixels {
    param([xml]$Document, [int]$Size)
    $scale = if ($Size -lt 64) { 8 } else { 4 }
    $surface = [Bitmap]::new($Size*$scale, $Size*$scale, [PixelFormat]::Format32bppPArgb)
    $result = [Bitmap]::new($Size, $Size, [PixelFormat]::Format32bppArgb)
    $painter = [Graphics]::FromImage($surface)
    $filter = [Graphics]::FromImage($result)
    $png = [MemoryStream]::new()
    try {
        $painter.SmoothingMode = [SmoothingMode]::AntiAlias
        $painter.PixelOffsetMode = [PixelOffsetMode]::Half
        $painter.ScaleTransform($surface.Width/128.0, $surface.Height/128.0)
        foreach ($node in $Document.DocumentElement.ChildNodes) {
            if ($node.NodeType -ne 'Element' -or $node.LocalName -in @('title','desc')) {continue}
            if ($node.fill -notmatch '^#[a-fA-F0-9]{6}$') {throw 'Expected a solid colour in web/mark.svg.'}
            $brush = [SolidBrush]::new([ColorTranslator]::FromHtml($node.fill))
            $shape = [GraphicsPath]::new([FillMode]::Winding)
            try {
                if ($node.LocalName -eq 'path') {
                    Add-TrainContour $shape $node.d
                } elseif ($node.LocalName -eq 'circle') {
                    $r = [single]$node.r
                    $shape.AddEllipse(([single]$node.cx-$r), ([single]$node.cy-$r), 2*$r, 2*$r)
                } else {
                    throw "Unsupported mark element $($node.LocalName)"
                }
                $painter.FillPath($brush, $shape)
            } finally {
                $shape.Dispose()
                $brush.Dispose()
            }
        }
        $filter.CompositingMode = [CompositingMode]::SourceCopy
        $filter.PixelOffsetMode = [PixelOffsetMode]::Half
        $filter.InterpolationMode = [InterpolationMode]::HighQualityBicubic
        $filter.DrawImage($surface, [Rectangle]::new(0, 0, $Size, $Size))
        $result.Save($png, [ImageFormat]::Png)
        return ,$png.ToArray()
    } finally {
        $png.Dispose()
        $filter.Dispose()
        $painter.Dispose()
        $result.Dispose()
        $surface.Dispose()
    }
}

$document = [xml]::new()
$document.XmlResolver = $null
$document.Load((Resolve-Path -LiteralPath $Svg).Path)
if ($document.DocumentElement.viewBox -ne '0 0 128 128') {throw 'Expected a 128-unit mark.'}
$sizes = @(16,20,24,32,40,48,64,96,128,256)
$entries = @{}
foreach ($size in $sizes) {
    $entries[$size] = Get-TrainIconPixels $document $size
}

# PNG-encoded, 32-bit icon directory. A zero size denotes 256 pixels.
$sink = [MemoryStream]::new()
$writer = [BinaryWriter]::new($sink)
try {
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]$sizes.Length)
    $offset = 6+16*$sizes.Length
    foreach ($size in $sizes) {
        $writer.Write([byte]($size % 256))
        $writer.Write([byte]($size % 256))
        $writer.Write([uint16]0)
        $writer.Write([uint16]1)
        $writer.Write([uint16]32)
        $writer.Write([uint32]$entries[$size].Length)
        $writer.Write([uint32]$offset)
        $offset += $entries[$size].Length
    }
    foreach ($size in $sizes) {$writer.Write([byte[]]$entries[$size])}
    $writer.Flush()
    [File]::WriteAllBytes($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output), $sink.ToArray())
} finally {
    $writer.Dispose()
    $sink.Dispose()
}
