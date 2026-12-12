param(
    [string]$RegistryPrefix = "redops.local/redops-labs"
)

$ErrorActionPreference = "Stop"

$labs = @{
    "sql-injection" = "sql-injection"
    "reflected-stored-xss" = "xss"
    "idor-access-control" = "idor"
    "auth-session" = "auth-session"
    "file-upload" = "file-upload"
}

foreach ($directory in $labs.Keys) {
    $imageName = $labs[$directory]
    Write-Host "Building $RegistryPrefix/${imageName}:1"
    docker build --tag "$RegistryPrefix/${imageName}:1" "labs/web/$directory"
    if ($LASTEXITCODE -ne 0) {
        throw "Docker build failed for $directory"
    }

    $digest = docker image inspect --format '{{index .RepoDigests 0}}' "$RegistryPrefix/${imageName}:1"
    if ([string]::IsNullOrWhiteSpace($digest)) {
        $digest = docker inspect --format '{{.Id}}' "$RegistryPrefix/${imageName}:1"
    }
    Write-Host "$directory image: $digest"
}
