[CmdletBinding()]
param(
    # Destructively removes ONLY the volumes belonging to the fixed
    # minesage-phase1-verify Compose project before starting a fresh DB.
    [switch]$Reset
)

$ErrorActionPreference = "Stop"
$script:Project = "minesage-phase1-verify"
$script:ApiBase = "http://localhost:8000/api/v1"
$script:WebBase = "http://localhost:3000"
$script:Results = [System.Collections.Generic.List[object]]::new()
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

function Add-Result([string]$Name, [string]$Status, [string]$Detail = "") {
    $script:Results.Add([pscustomobject]@{ Name = $Name; Status = $Status; Detail = $Detail })
    $suffix = if ($Detail) { " — $Detail" } else { "" }
    Write-Host "[$Status] $Name$suffix"
}

function Invoke-Check([string]$Name, [scriptblock]$Action) {
    try {
        $detail = & $Action
        Add-Result $Name "PASS" ([string]$detail)
        return $true
    } catch {
        # Only report locally-authored safe failure text; never echo command
        # output, HTTP response bodies, credentials, or exception objects.
        $safeMessage = $_.Exception.Message
        if (-not $safeMessage -or $safeMessage.Length -gt 180) { $safeMessage = "Check failed; inspect the service state and rerun." }
        Add-Result $Name "FAIL" $safeMessage
        return $false
    }
}

function Add-Skipped([string[]]$Names, [string]$Reason) {
    foreach ($name in $Names) { Add-Result $name "SKIP" $Reason }
}

function Invoke-Compose([string[]]$ComposeArgs) {
    & docker compose -p $script:Project @ComposeArgs *> $null
    if ($LASTEXITCODE -ne 0) { throw "Compose command failed; details suppressed to protect secrets." }
}

function Invoke-ComposeCapture([string[]]$ComposeArgs) {
    $output = & docker compose -p $script:Project @ComposeArgs 2>$null
    if ($LASTEXITCODE -ne 0) { throw "Compose health/query command failed." }
    return ($output -join "`n").Trim()
}

function Invoke-Api([string]$Method, [string]$Path, $Client, [string]$Token = $null, $Body = $null) {
    $request = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::new($Method), "$script:ApiBase$Path")
    if ($Token) { $request.Headers.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new("Bearer", $Token) }
    if ($null -ne $Body) {
        $json = ConvertTo-Json -InputObject $Body -Depth 8 -Compress
        $request.Content = [System.Net.Http.StringContent]::new($json, [System.Text.Encoding]::UTF8, "application/json")
    }
    $response = $Client.SendAsync($request).GetAwaiter().GetResult()
    $text = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
    $parsed = $null
    if ($text) { try { $parsed = ConvertFrom-Json -InputObject $text } catch { $parsed = $null } }
    return [pscustomobject]@{ Status = [int]$response.StatusCode; Json = $parsed; Response = $response }
}

function New-ApiClient {
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.CookieContainer = [System.Net.CookieContainer]::new()
    $handler.UseCookies = $true
    return [pscustomobject]@{ Handler = $handler; Client = [System.Net.Http.HttpClient]::new($handler) }
}

function Invoke-Psql([string]$Query) {
    $result = & docker compose -p $script:Project exec -T db sh -c 'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "$1"' sh $Query 2>$null
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL verification query failed." }
    return (($result -join "`n").Trim())
}

function Wait-ForService([string]$Kind) {
    for ($i = 0; $i -lt 36; $i++) {
        try {
            if ($Kind -eq "db") { Invoke-ComposeCapture @("exec", "-T", "db", "sh", "-c", 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"') | Out-Null }
            elseif ($Kind -eq "redis") { if ((Invoke-ComposeCapture @("exec", "-T", "redis", "redis-cli", "ping")) -ne "PONG") { throw "Redis did not answer PONG." } }
            elseif ($Kind -eq "api") { $r = $script:HealthClient.Client.GetAsync("http://localhost:8000/health/ready").GetAwaiter().GetResult(); if ([int]$r.StatusCode -ne 200) { throw "API readiness endpoint did not return 200." } }
            elseif ($Kind -eq "web") { $r = $script:HealthClient.Client.GetAsync("$script:WebBase/login").GetAwaiter().GetResult(); if ([int]$r.StatusCode -ne 200) { throw "Frontend route did not return 200." } }
            return
        } catch { Start-Sleep -Seconds 5 }
    }
    throw "$Kind did not become ready before timeout."
}

function Finish([int]$ExitCode = 1) {
    Write-Host ""
    Write-Host "Phase 1 runtime verification results:"
    foreach ($item in $script:Results) {
        $suffix = if ($item.Detail) { " — $($item.Detail)" } else { "" }
        Write-Host "[$($item.Status)] $($item.Name)$suffix"
    }
    $failed = @($script:Results | Where-Object Status -eq "FAIL").Count
    $passed = @($script:Results | Where-Object Status -eq "PASS").Count
    Write-Host "Summary: $passed passed; $failed failed; $(@($script:Results | Where-Object Status -eq 'SKIP').Count) skipped."
    Pop-Location
    exit $ExitCode
}

try {
    if (-not (Test-Path ".env")) {
        Add-Result "Docker/runtime preflight" "FAIL" "Missing .env. Copy .env.example to .env and set a unique SECRET_KEY first."
        Add-Skipped @("Fresh PostgreSQL migration", "Service health", "API workflow", "Persistence", "Audit persistence") "Preflight failed."
        Finish 1
    }

    if (-not (Invoke-Check "Docker engine available" { & docker info *> $null; if ($LASTEXITCODE -ne 0) { throw "Docker Desktop Linux engine is unavailable." }; "Docker engine responded." })) {
        Add-Skipped @("Fresh PostgreSQL migration", "Build and start services", "PostgreSQL health", "Redis health", "FastAPI health", "Frontend health", "Register/login/current user", "Create project/dashboard", "Organization isolation", "Refresh rotation/replay", "Restart/persistence", "Audit persistence") "Docker engine unavailable."
        Finish 1
    }

    $volumeName = "${script:Project}_postgres_data"
    $existingVolume = $false
    & docker volume inspect $volumeName *> $null
    if ($LASTEXITCODE -eq 0) { $existingVolume = $true }
    if ($existingVolume -and -not $Reset) {
        Add-Result "Dedicated fresh database volume" "FAIL" "The verification project's PostgreSQL volume already exists. Rerun with -Reset to delete only this dedicated verification project's volumes."
        Add-Skipped @("Fresh PostgreSQL migration", "Build and start services", "PostgreSQL health", "Redis health", "FastAPI health", "Frontend health", "Register/login/current user", "Create project/dashboard", "Organization isolation", "Refresh rotation/replay", "Restart/persistence", "Audit persistence") "Fresh isolated database required."
        Finish 1
    }
    if ($Reset) {
        Write-Host "Reset requested: deleting volumes for Compose project '$script:Project' only."
        Invoke-Compose @("down", "-v", "--remove-orphans")
    }
    Add-Result "Dedicated fresh database volume" "PASS" "Verification uses Compose project '$script:Project'."

    if (-not (Invoke-Check "Build and start services" { Invoke-Compose @("up", "--build", "-d"); "Compose build/start completed." })) {
        Add-Skipped @("Fresh PostgreSQL migration", "PostgreSQL health", "Redis health", "FastAPI health", "Frontend health", "Register/login/current user", "Create project/dashboard", "Organization isolation", "Refresh rotation/replay", "Restart/persistence", "Audit persistence") "Stack did not start."
        Finish 1
    }

    $script:HealthClient = New-ApiClient
    $dbOk = Invoke-Check "PostgreSQL health" { Wait-ForService "db"; "pg_isready succeeded." }
    $redisOk = Invoke-Check "Redis health" { Wait-ForService "redis"; "redis-cli returned PONG." }
    $apiOk = Invoke-Check "FastAPI readiness and DB connection" { Wait-ForService "api"; "GET /health/ready returned 200." }
    $webOk = Invoke-Check "Frontend health" { Wait-ForService "web"; "GET /login returned 200." }

    if (-not ($dbOk -and $redisOk -and $apiOk -and $webOk)) {
        Add-Skipped @("Fresh PostgreSQL migration", "Register/login/current user", "Create project/dashboard", "Organization isolation", "Refresh rotation/replay", "Restart/persistence", "Audit persistence") "One or more required services failed health checks."
        Finish 1
    }

    $migrationOk = Invoke-Check "Fresh PostgreSQL Alembic migration" {
        $revision = Invoke-Psql "SELECT version_num FROM alembic_version"
        if ($revision -ne "0001_initial") { throw "Expected migration 0001_initial in the fresh database." }
        $vector = Invoke-Psql "SELECT COUNT(*) FROM pg_extension WHERE extname = 'vector'"
        if ($vector -ne "1") { throw "pgvector extension is missing." }
        $foreignKeys = Invoke-Psql "SELECT COUNT(*) FROM pg_constraint WHERE contype = 'f' AND conrelid IN ('users'::regclass,'projects'::regclass,'project_members'::regclass,'refresh_tokens'::regclass,'audit_logs'::regclass)"
        if ([int]$foreignKeys -lt 8) { throw "Expected organization, owner, member, token, and audit foreign keys." }
        "Revision 0001_initial, pgvector, and expected foreign keys exist."
    }
    if (-not $migrationOk) {
        Add-Skipped @("Register/login/current user", "Create project/dashboard", "Organization isolation", "Refresh rotation/replay", "Restart/persistence", "Audit persistence") "Database migration check failed."
        Finish 1
    }

    $script:ApiA = New-ApiClient
    $script:ApiB = New-ApiClient
    $script:RunId = [guid]::NewGuid().ToString("N").Substring(0, 12)
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $randomBytes = New-Object byte[] 36
    $rng.GetBytes($randomBytes)
    $rng.Dispose()
    $script:Password = [Convert]::ToBase64String($randomBytes) + "aA1!"
    $script:EmailA = "phase1.$($script:RunId)@example.com"
    $script:TokenA = $null
    $script:OrgA = $null
    $script:UserIdA = $null
    $script:ProjectId = $null

    $authOk = Invoke-Check "Register, login and current-user authentication" {
        $register = Invoke-Api "POST" "/auth/register" $script:ApiA.Client $null @{ email = $script:EmailA; full_name = "Phase 1 Verification"; password = $script:Password; organization_name = "Phase 1 Verify $($script:RunId)" }
        if ($register.Status -ne 201 -or -not $register.Json.access_token) { throw "Registration did not return 201 with an access token." }
        $script:OrgA = [string]$register.Json.user.organization_id
        $script:UserIdA = [string]$register.Json.user.id
        $login = Invoke-Api "POST" "/auth/login" $script:ApiA.Client $null @{ email = $script:EmailA; password = $script:Password }
        if ($login.Status -ne 200 -or -not $login.Json.access_token) { throw "Login did not return 200 with an access token." }
        $script:TokenA = [string]$login.Json.access_token
        $me = Invoke-Api "GET" "/auth/me" $script:ApiA.Client $script:TokenA
        if ($me.Status -ne 200 -or $me.Json.id -ne $script:UserIdA) { throw "Current-user endpoint did not resolve the registered user." }
        "Registration, login, and /auth/me succeeded; credentials omitted."
    }

    $projectOk = $false
    if ($authOk) {
        $projectOk = Invoke-Check "Create project and verify dashboard statistics" {
            $project = Invoke-Api "POST" "/projects" $script:ApiA.Client $script:TokenA @{ name = "Verify $($script:RunId)"; mine_name = "Runtime Verification Mine"; location = "Test District"; mineral_type = "Iron ore"; description = "Automated Phase 1 runtime verification." }
            if ($project.Status -ne 201) { throw "Project creation did not return 201." }
            $script:ProjectId = [string]$project.Json.id
            if ($project.Json.organization_id -ne $script:OrgA -or $project.Json.owner_id -ne $script:UserIdA) { throw "Project ownership/organization does not match authenticated user." }
            $stats = Invoke-Api "GET" "/dashboard/stats" $script:ApiA.Client $script:TokenA
            if ($stats.Status -ne 200 -or [int]$stats.Json.total_projects -ne 1) { throw "Dashboard did not report the created project." }
            $listed = Invoke-Api "GET" "/projects" $script:ApiA.Client $script:TokenA
            if ($listed.Status -ne 200 -or @($listed.Json).Count -ne 1 -or $listed.Json[0].id -ne $script:ProjectId) { throw "Project was not returned by the organization project listing." }
            $updated = Invoke-Api "PATCH" "/projects/$($script:ProjectId)" $script:ApiA.Client $script:TokenA @{ description = "Updated by Phase 1 runtime verification." }
            if ($updated.Status -ne 200) { throw "Project update did not return 200." }
            "Project create/list/update and dashboard count succeeded."
        }
    } else { Add-Result "Create project and verify dashboard statistics" "SKIP" "Authentication check failed." }

    $isolationOk = $false
    if ($projectOk) {
        $isolationOk = Invoke-Check "Organization isolation" {
            $emailB = "phase1.other.$($script:RunId)@example.com"
            $registerB = Invoke-Api "POST" "/auth/register" $script:ApiB.Client $null @{ email = $emailB; full_name = "Isolation Verification"; password = $script:Password; organization_name = "Other Verify $($script:RunId)" }
            if ($registerB.Status -ne 201) { throw "Second organization registration failed." }
            $tokenB = [string]$registerB.Json.access_token
            $listB = Invoke-Api "GET" "/projects" $script:ApiB.Client $tokenB
            $statsB = Invoke-Api "GET" "/dashboard/stats" $script:ApiB.Client $tokenB
            $detailB = Invoke-Api "GET" "/projects/$($script:ProjectId)" $script:ApiB.Client $tokenB
            $updateB = Invoke-Api "PATCH" "/projects/$($script:ProjectId)" $script:ApiB.Client $tokenB @{ name = "Unauthorized change" }
            $archiveB = Invoke-Api "POST" "/projects/$($script:ProjectId)/archive" $script:ApiB.Client $tokenB
            if ($listB.Status -ne 200 -or @($listB.Json).Count -ne 0 -or [int]$statsB.Json.total_projects -ne 0) { throw "Second organization saw another organization's project in list/dashboard." }
            if ($detailB.Status -ne 404 -or $updateB.Status -ne 404 -or $archiveB.Status -ne 404) { throw "Cross-organization detail/update/archive was not consistently denied." }
            "Other organization list/dashboard empty; detail/update/archive returned 404."
        }
    } else { Add-Result "Organization isolation" "SKIP" "Project creation check failed." }

    $refreshOk = $false
    if ($authOk) {
        $refreshOk = Invoke-Check "Refresh-token rotation and replay protection" {
            $uri = [uri]"http://localhost:8000/api/v1/auth/refresh"
            $jar = $script:ApiA.Handler.CookieContainer
            $old = $jar.GetCookies($uri)["minesage_refresh"]
            if (-not $old) { throw "No refresh cookie was set by login." }
            $oldValue = $old.Value
            $rotated = Invoke-Api "POST" "/auth/refresh" $script:ApiA.Client
            if ($rotated.Status -ne 200 -or -not $rotated.Json.access_token) { throw "Refresh did not return a new access token." }
            $new = $jar.GetCookies($uri)["minesage_refresh"]
            if (-not $new -or $new.Value -eq $oldValue) { throw "Refresh cookie was not rotated." }
            $jar.Add($uri, [System.Net.Cookie]::new("minesage_refresh", $oldValue, "/api/v1/auth"))
            $replay = Invoke-Api "POST" "/auth/refresh" $script:ApiA.Client
            if ($replay.Status -ne 401) { throw "Replayed refresh token was not rejected with 401." }
            $login = Invoke-Api "POST" "/auth/login" $script:ApiA.Client $null @{ email = $script:EmailA; password = $script:Password }
            if ($login.Status -ne 200) { throw "Login after replay detection did not restore a fresh session." }
            $script:TokenA = [string]$login.Json.access_token
            "Refresh cookie rotated; replay returned 401; new login succeeded."
        }
    } else { Add-Result "Refresh-token rotation and replay protection" "SKIP" "Authentication check failed." }

    $persistOk = $false
    if ($projectOk -and $isolationOk -and $refreshOk) {
        $persistOk = Invoke-Check "Restart containers and verify persisted state" {
            Invoke-Compose @("restart")
            Wait-ForService "db"
            Wait-ForService "redis"
            Wait-ForService "api"
            Wait-ForService "web"
            $login = Invoke-Api "POST" "/auth/login" $script:ApiA.Client $null @{ email = $script:EmailA; password = $script:Password }
            if ($login.Status -ne 200) { throw "Login after restart failed." }
            $script:TokenA = [string]$login.Json.access_token
            $project = Invoke-Api "GET" "/projects/$($script:ProjectId)" $script:ApiA.Client $script:TokenA
            $stats = Invoke-Api "GET" "/dashboard/stats" $script:ApiA.Client $script:TokenA
            $dbUsers = Invoke-Psql "SELECT COUNT(*) FROM users WHERE id = '$($script:UserIdA)'"
            $dbProjects = Invoke-Psql "SELECT COUNT(*) FROM projects WHERE id = '$($script:ProjectId)'"
            if ($project.Status -ne 200 -or [int]$stats.Json.total_projects -ne 1 -or $dbUsers -ne "1" -or $dbProjects -ne "1") { throw "User/project state did not survive container restart." }
            "User and project remained available via API and PostgreSQL after restart."
        }
    } else { Add-Result "Restart containers and verify persisted state" "SKIP" "A prerequisite API workflow check failed." }

    $auditOk = $false
    if ($persistOk) {
        $auditOk = Invoke-Check "Audit records persisted in PostgreSQL" {
            $archive = Invoke-Api "POST" "/projects/$($script:ProjectId)/archive" $script:ApiA.Client $script:TokenA
            if ($archive.Status -ne 200 -or $archive.Json.status -ne "archived") { throw "Project archival check failed." }
            $query = "SELECT COUNT(DISTINCT action) FROM audit_logs WHERE organization_id = '$($script:OrgA)' AND action IN ('user.registered','auth.login','auth.refresh','auth.refresh_reuse_detected','project.created','project.updated','project.archived')"
            $count = Invoke-Psql $query
            if ($count -ne "7") { throw "Expected seven distinct auth/project audit actions; database count differed." }
            "Seven distinct registration/auth/refresh/replay/project actions persisted."
        }
    } else { Add-Result "Audit records persisted in PostgreSQL" "SKIP" "Persistence check failed." }

    foreach ($clientInfo in @($script:ApiA, $script:ApiB, $script:HealthClient)) {
        if ($clientInfo) { $clientInfo.Client.Dispose(); $clientInfo.Handler.Dispose() }
    }
    if (@($script:Results | Where-Object Status -eq "FAIL").Count -eq 0) { Finish 0 } else { Finish 1 }
} catch {
    Add-Result "Runtime verification runner" "FAIL" "Unexpected runner failure; inspect Docker/service state and rerun."
    Finish 1
}
