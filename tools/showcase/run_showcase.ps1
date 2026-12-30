param(
    [string]$Prism = 'D:\Code\Project\bench\qdsv41\toolchain\prism',
    [string]$Jdk = 'D:\Code\Project\bench\qdsv41\toolchain\jdk-25.0.5.1+2',
    [string]$Api = 'D:\Code\Project\bench\qdsv41\fabric-api-0.170.0+26.3.jar',
    [string]$GameDir = 'D:\Code\Project\bench\qdsv41\toolchain\client-run',
    [string]$Out = 'D:\Code\Project\bench\qdsv41\client-shots'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
# $root is naiwa-diversity project root (tools/showcase -> naiwa-diversity)
if (!(Test-Path "$root/build.ps1")) { $root = (Get-Location).Path }
$root = (Resolve-Path "$PSScriptRoot/../..").Path
Set-Location -LiteralPath $root
$bin = "$Jdk/bin"
New-Item -ItemType Directory -Force -Path "$GameDir/mods", "$Out" | Out-Null

# Build the main mod JAR first.
& "$root/build.ps1" -Prism $Prism -Jdk $Jdk -Api $Api
$version = (Get-Content -Raw src/main/resources/fabric.mod.json | ConvertFrom-Json).version
$modJar = "$root/build/libs/naiwadiversity-$version+26.3.jar"

$paths = foreach ($meta in 'net.fabricmc.fabric-loader/0.20.1','net.minecraft/26.3') {
    $json = Get-Content -Raw -LiteralPath "$Prism/meta/$meta.json" | ConvertFrom-Json
    foreach ($entry in @($json.libraries) + @($json.mainJar)) {
        if (!$entry.name) { continue }
        $group,$artifact,$version,$classifier = $entry.name.Split(':')
        $suffix = if ($classifier) { "-$classifier" } else { "" }
        $file = "$Prism/libraries/$($group.Replace('.','/'))/$artifact/$version/$artifact-$version$suffix.jar"
        if (Test-Path -LiteralPath $file) { $file.Replace('\','/') }
    }
}
$classpath = ($paths -join ';')
$work = "$PSScriptRoot/build-showcase"
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue -LiteralPath $work
New-Item -ItemType Directory -Force -Path "$work/api", "$work/classes" | Out-Null
Push-Location "$work/api"
try { & "$bin/jar.exe" xf $Api META-INF/jars } finally { Pop-Location }

$srcFile = "$PSScriptRoot/src/dev/naiwadiversity/showcase/ClientShowcase.java"
& "$bin/javac.exe" -encoding UTF-8 -proc:none -cp "$classpath;$work/api/META-INF/jars/*;$modJar" -d "$work/classes" $srcFile
if ($LASTEXITCODE -ne 0) { throw "showcase javac failed" }
$showJar = "$GameDir/mods/naiwa-showcase.jar"
& "$bin/jar.exe" cf $showJar -C "$work/classes" . -C "$PSScriptRoot/resources" .
if ($LASTEXITCODE -ne 0) { throw "showcase jar failed" }

Copy-Item -Force -LiteralPath $modJar -Destination "$GameDir/mods/naiwadiversity.jar"
Copy-Item -Force -LiteralPath $Api -Destination "$GameDir/mods/fabric-api.jar"
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue -LiteralPath "$GameDir/saves/naiwa_showcase"
Remove-Item -Force -ErrorAction SilentlyContinue -LiteralPath "$Out/showcase_summary.txt", "$Out/error.txt"
Remove-Item -Force -ErrorAction SilentlyContinue -LiteralPath "$Out/*.png"

$javaArgs = @(
    '-Xmx3G', '-XX:ActiveProcessorCount=4', '--enable-native-access=ALL-UNNAMED',
    "-Djava.library.path=$GameDir/natives",
    "-Dnaiwa.showcase.out=$Out",
    '-cp', "$classpath",
    'net.fabricmc.loader.impl.launch.knot.KnotClient',
    '--username', 'NaiwaShowcase',
    '--uuid', '00000000-0000-0000-0000-000000000001',
    '--accessToken', '0',
    '--version', '26.3',
    '--gameDir', $GameDir,
    '--assetsDir', "$GameDir/assets",
    '--assetIndex', '34', '--nosound',
    '--width', '1280', '--height', '800'
)
$env:PATH = "$Jdk/bin;$GameDir/natives;" + $env:PATH
Write-Host "Starting Minecraft 26.3 client with showcase harness..."
$proc = Start-Process -FilePath "$bin/java.exe" -ArgumentList $javaArgs -WorkingDirectory $GameDir -PassThru -Wait `
    -RedirectStandardOutput "$Out/client-stdout.log" -RedirectStandardError "$Out/client-stderr.log"
$code = $proc.ExitCode
Write-Host "Client process exit code: $code"
Get-Content "$Out/client-stdout.log" -Tail 35 -ErrorAction SilentlyContinue
Get-Content "$Out/client-stderr.log" -Tail 35 -ErrorAction SilentlyContinue
if ($code -ne 0 -or !(Test-Path "$Out/showcase_summary.txt") -or (Test-Path "$Out/error.txt")) {
    Write-Host "Showcase verification FAILED (exit=$code, summary exists=$(Test-Path "$Out/showcase_summary.txt"))"
    exit 1
}
