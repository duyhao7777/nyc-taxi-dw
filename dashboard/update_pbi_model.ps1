<#
.SYNOPSIS
    Updates the live Power BI Desktop Tabular Model (NYC_Taxi_Dashboard.pbix)
    via TOM so that it matches SSAS Model.bim (P11) and adds full BI KPI measures (P08/P12-P14).
.NOTES
    Requires Power BI Desktop to be open with NYC_Taxi_Dashboard.pbix.
    After this script completes, press Ctrl+S in Power BI Desktop to persist changes into the .pbix file.
#>
param(
    [int]$Port = 0
)

$ErrorActionPreference = "Stop"

# Auto-detect latest Power BI Desktop Analysis Services workspace port
if ($Port -eq 0) {
    $wsRoot = Join-Path $env:LOCALAPPDATA "Microsoft\Power BI Desktop\AnalysisServicesWorkspaces"
    $ws = Get-ChildItem $wsRoot -Directory -ErrorAction SilentlyContinue |
          Sort-Object LastWriteTime -Descending |
          Select-Object -First 1
    if (-not $ws) {
        throw "No running Power BI Desktop AnalysisServicesWorkspace found."
    }
    $portFile = Join-Path $ws.FullName "Data\msmdsrv.port.txt"
    $raw = (Get-Content $portFile -Raw) -replace "[^\d]", ""
    $Port = [int]$raw
}
Write-Host "[PBI] Connecting to localhost:$Port ..." -ForegroundColor Cyan

# Load TOM assemblies shipped with Power BI Desktop
$pbiBin = "C:\Program Files\Microsoft Power BI Desktop\bin"
try { Add-Type -Path (Join-Path $pbiBin "Microsoft.AnalysisServices.Server.Core.dll") -ErrorAction SilentlyContinue } catch {}
try { Add-Type -Path (Join-Path $pbiBin "Microsoft.AnalysisServices.Server.Tabular.dll") -ErrorAction SilentlyContinue } catch {}

$srv = New-Object Microsoft.AnalysisServices.Tabular.Server
$srv.Connect("localhost:$Port")
try {
    $db = $srv.Databases[0]
    $model = $db.Model
    Write-Host "[PBI] Connected to DB: $($db.Name) (Compat $($db.CompatibilityLevel))" -ForegroundColor Green

    # 1. Fix active role-playing relationships to match SSAS Model.bim (Pickup = Active, Dropoff = Inactive)
    Write-Host "[1/5] Aligning role-playing relationships (Pickup=Active, Dropoff=Inactive)..." -ForegroundColor Yellow

    $relDeactivate = @(
        @{ FromTable="dds fact_trip"; FromCol="dropoff_date_key"; ToTable="dds dim_date";     ToCol="date_key" },
        @{ FromTable="dds fact_trip"; FromCol="do_location_key";  ToTable="dds dim_location"; ToCol="location_key" },
        @{ FromTable="dds fact_trip"; FromCol="dropoff_time_key"; ToTable="dds dim_time";     ToCol="time_key" }
    )
    $relActivate = @(
        @{ FromTable="dds fact_trip"; FromCol="date_key";        ToTable="dds dim_date";     ToCol="date_key" },
        @{ FromTable="dds fact_trip"; FromCol="pu_location_key"; ToTable="dds dim_location"; ToCol="location_key" },
        @{ FromTable="dds fact_trip"; FromCol="pickup_time_key"; ToTable="dds dim_time";     ToCol="time_key" }
    )

    foreach ($spec in $relDeactivate) {
        $r = $model.Relationships | Where-Object {
            $_.FromTable.Name -eq $spec.FromTable -and $_.FromColumn.Name -eq $spec.FromCol -and
            $_.ToTable.Name -eq $spec.ToTable -and $_.ToColumn.Name -eq $spec.ToCol
        }
        if ($r -and $r.IsActive) {
            $r.IsActive = $false
            Write-Host "  Deactivated: $($spec.FromCol) -> $($spec.ToTable)"
        }
    }
    foreach ($spec in $relActivate) {
        $r = $model.Relationships | Where-Object {
            $_.FromTable.Name -eq $spec.FromTable -and $_.FromColumn.Name -eq $spec.FromCol -and
            $_.ToTable.Name -eq $spec.ToTable -and $_.ToColumn.Name -eq $spec.ToCol
        }
        if ($r -and -not $r.IsActive) {
            $r.IsActive = $true
            Write-Host "  Activated:   $($spec.FromCol) -> $($spec.ToTable)"
        }
    }

    # 2. Mark dim_date as Time table & full_date as Key (for DATEADD MoM/YoY)
    Write-Host "[2/5] Configuring Date table, SortByColumn, and hiding surrogate keys..." -ForegroundColor Yellow
    $tDate = $model.Tables["dds dim_date"]
    if ($tDate) {
        $tDate.DataCategory = "Time"
        $colFullDate = $tDate.Columns["full_date"]
        if ($colFullDate) { $colFullDate.IsKey = $true }
        $tDate.Columns["month_num"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
        $tDate.Columns["year_num"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
        $tDate.Columns["quarter_num"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
        $tDate.Columns["day_num"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
        $tDate.Columns["week_num"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
        $tDate.Columns["day_of_week"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
    }

    $tTime = $model.Tables["dds dim_time"]
    if ($tTime) {
        $tTime.Columns["time_band"].SortByColumn = $tTime.Columns["time_band_order"]
        $tTime.Columns["hour_num"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
        $tTime.Columns["minute_num"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
    }
    $tDist = $model.Tables["dds dim_distance_band"]
    if ($tDist) {
        $tDist.Columns["band_name"].SortByColumn = $tDist.Columns["band_order"]
    }
    $tPax = $model.Tables["dds dim_passenger_group"]
    if ($tPax) {
        $tPax.Columns["group_name"].SortByColumn = $tPax.Columns["group_order"]
    }
    $tLoc = $model.Tables["dds dim_location"]
    if ($tLoc) {
        $tLoc.Columns["location_id"].SummarizeBy = [Microsoft.AnalysisServices.Tabular.AggregateFunction]::None
        $tLoc.Columns["location_key"].IsHidden = $true
    }
    $tFact = $model.Tables["dds fact_trip"]
    $hideCols = @(
        "date_key","dropoff_date_key","pu_location_key","do_location_key",
        "pickup_time_key","dropoff_time_key","vendor_key","payment_key",
        "rate_code_key","passenger_group_key","distance_band_key",
        "fact_id","stg_trip_id","batch_id","vendor_id","rate_code_id","payment_type"
    )
    foreach ($cn in $hideCols) {
        $c = $tFact.Columns[$cn]
        if ($c) { $c.IsHidden = $true }
    }

    # Add friendly DirectQuery-safe calculated columns on dim_date: Year-Month & Day Name (for charts)
    if ($tDate) {
        if ($tDate.Columns.Contains("year_month")) {
            $cYM = $tDate.Columns["year_month"]
        } else {
            $cYM = New-Object Microsoft.AnalysisServices.Tabular.CalculatedColumn
            $cYM.Name = "year_month"
            $cYM.DataType = [Microsoft.AnalysisServices.Tabular.DataType]::String
            $tDate.Columns.Add($cYM)
        }
        $cYM.Expression = "'dds dim_date'[year_num] & `"-`" & IF('dds dim_date'[month_num] < 10, `"0`", `"`") & 'dds dim_date'[month_num]"

        if ($tDate.Columns.Contains("day_name")) {
            $cDN = $tDate.Columns["day_name"]
        } else {
            $cDN = New-Object Microsoft.AnalysisServices.Tabular.CalculatedColumn
            $cDN.Name = "day_name"
            $cDN.DataType = [Microsoft.AnalysisServices.Tabular.DataType]::String
            $tDate.Columns.Add($cDN)
        }
        $cDN.Expression = "SWITCH('dds dim_date'[day_of_week], 1, `"Mon`", 2, `"Tue`", 3, `"Wed`", 4, `"Thu`", 5, `"Fri`", 6, `"Sat`", 7, `"Sun`", `"Other`")"
        $cDN.SortByColumn = $tDate.Columns["day_of_week"]
    }

    # 3. Create 3 Hierarchies (matching SSAS Model.bim)
    Write-Host "[3/5] Adding OLAP hierarchies (Date, Location, Time)..." -ForegroundColor Yellow

    function Ensure-Hierarchy($table, $hierName, $levelCols) {
        if ($table.Hierarchies.Contains($hierName)) { return }
        $h = New-Object Microsoft.AnalysisServices.Tabular.Hierarchy
        $h.Name = $hierName
        $ord = 0
        foreach ($colName in $levelCols) {
            $lvl = New-Object Microsoft.AnalysisServices.Tabular.Level
            $lvl.Name = $colName
            $lvl.Ordinal = $ord
            $lvl.Column = $table.Columns[$colName]
            $h.Levels.Add($lvl)
            $ord++
        }
        $table.Hierarchies.Add($h)
        Write-Host "  Added Hierarchy: $($table.Name)[$hierName] ($($levelCols -join ' > '))"
    }

    Ensure-Hierarchy $tDate "Date Hierarchy"     @("year_num","quarter_num","month_num","full_date")
    Ensure-Hierarchy $tLoc  "Location Hierarchy" @("borough","zone")
    Ensure-Hierarchy $tTime "Time Hierarchy"     @("time_band","hour_num")

    # 4. Create/Update DAX Measures (12 core from SSAS Model.bim + 15 dashboard KPIs)
    Write-Host "[4/5] Adding/updating DAX measures on 'dds fact_trip'..." -ForegroundColor Yellow

    $measures = @(
        # --- 01. Core KPIs (exact match to SSAS Model.bim & P09/P10) ---
        @{ Name="Total Trips"; Folder="01 Core KPIs"; Format="#,0"; Expr="SUM('dds fact_trip'[trip_count])" },
        @{ Name="Total Revenue"; Folder="01 Core KPIs"; Format="`$#,0.00;(`$#,0.00);`$#,0.00"; Expr="SUM('dds fact_trip'[total_amount])" },
        @{ Name="Revenue per Trip"; Folder="01 Core KPIs"; Format="`$#,0.00;(`$#,0.00);`$#,0.00"; Expr="DIVIDE([Total Revenue], [Total Trips])" },
        @{ Name="Avg Distance (Valid mi)"; Folder="01 Core KPIs"; Format="0.00"; Expr="CALCULATE(AVERAGE('dds fact_trip'[trip_distance]), 'dds fact_trip'[trip_distance] > 0, 'dds fact_trip'[trip_distance] <= 100)" },
        @{ Name="Avg Duration (min)"; Folder="01 Core KPIs"; Format="0.00"; Expr="AVERAGE('dds fact_trip'[trip_duration])" },
        @{ Name="Tip Rate % (Card)"; Folder="01 Core KPIs"; Format="0.00%;-0.00%;0.00%"; Expr="VAR CardTips = CALCULATE(SUM('dds fact_trip'[tip_amount]), 'dds dim_payment_type'[payment_code] = 1, 'dds fact_trip'[fare_amount] > 0) VAR CardFare = CALCULATE(SUM('dds fact_trip'[fare_amount]), 'dds dim_payment_type'[payment_code] = 1, 'dds fact_trip'[fare_amount] > 0) RETURN DIVIDE(CardTips, CardFare)" },
        @{ Name="Avg Speed (mph)"; Folder="01 Core KPIs"; Format="0.00"; Expr="VAR ValidTrips = FILTER('dds fact_trip', 'dds fact_trip'[trip_distance] > 0 && 'dds fact_trip'[trip_distance] <= 100 && 'dds fact_trip'[trip_duration] >= 1 && 'dds fact_trip'[trip_distance] * 60 <= 100 * 'dds fact_trip'[trip_duration]) RETURN CALCULATE(DIVIDE(SUM('dds fact_trip'[trip_distance]), SUM('dds fact_trip'[trip_duration]) / 60.0), ValidTrips)" },

        # --- 02. Passengers (G5 rule) ---
        @{ Name="Valid Passengers"; Folder="02 Passengers (G5)"; Format="#,0"; Expr="CALCULATE(SUM('dds fact_trip'[passenger_count]), 'dds fact_trip'[passenger_count] >= 1, 'dds fact_trip'[passenger_count] <= 6)" },
        @{ Name="Unknown Passenger Trips"; Folder="02 Passengers (G5)"; Format="#,0"; Expr="CALCULATE([Total Trips], 'dds dim_passenger_group'[group_name] = `"Unknown`")" },
        @{ Name="Unknown Passenger %"; Folder="02 Passengers (G5)"; Format="0.00%"; Expr="DIVIDE([Unknown Passenger Trips], [Total Trips])" },

        # --- 03. Dropoff Role-Playing ---
        @{ Name="Dropoff Trips"; Folder="03 Role-Playing (Dropoff)"; Format="#,0"; Expr="CALCULATE([Total Trips], USERELATIONSHIP('dds fact_trip'[dropoff_date_key], 'dds dim_date'[date_key]))" },
        @{ Name="Dropoff Location Trips"; Folder="03 Role-Playing (Dropoff)"; Format="#,0"; Expr="CALCULATE([Total Trips], USERELATIONSHIP('dds fact_trip'[do_location_key], 'dds dim_location'[location_key]))" },
        @{ Name="Dropoff Time Trips"; Folder="03 Role-Playing (Dropoff)"; Format="#,0"; Expr="CALCULATE([Total Trips], USERELATIONSHIP('dds fact_trip'[dropoff_time_key], 'dds dim_time'[time_key]))" },
        @{ Name="Dropoff Revenue"; Folder="03 Role-Playing (Dropoff)"; Format="`$#,0.00;(`$#,0.00);`$#,0.00"; Expr="CALCULATE([Total Revenue], USERELATIONSHIP('dds fact_trip'[do_location_key], 'dds dim_location'[location_key]))" },

        # --- 04. Time Intelligence (MoM / YoY) ---
        @{ Name="Trips MoM %"; Folder="04 Time Intelligence"; Format="0.00%;-0.00%;0.00%"; Expr="IF(NOT ISINSCOPE('dds dim_date'[month_num]) || ISINSCOPE('dds dim_date'[full_date]), BLANK(), VAR CurrTrips = [Total Trips] VAR PrevTrips = CALCULATE([Total Trips], DATEADD('dds dim_date'[full_date], -1, MONTH)) RETURN IF(ISBLANK(CurrTrips) || ISBLANK(PrevTrips), BLANK(), DIVIDE(CurrTrips - PrevTrips, PrevTrips)))" },
        @{ Name="Trips YoY %"; Folder="04 Time Intelligence"; Format="0.00%;-0.00%;0.00%"; Expr="IF(NOT (ISINSCOPE('dds dim_date'[year_num]) || ISINSCOPE('dds dim_date'[quarter_num]) || ISINSCOPE('dds dim_date'[month_num])) || ISINSCOPE('dds dim_date'[full_date]), BLANK(), VAR CurrTrips = [Total Trips] VAR PrevTrips = CALCULATE([Total Trips], DATEADD('dds dim_date'[full_date], -1, YEAR)) RETURN IF(ISBLANK(CurrTrips) || ISBLANK(PrevTrips), BLANK(), DIVIDE(CurrTrips - PrevTrips, PrevTrips)))" },
        @{ Name="Revenue MoM %"; Folder="04 Time Intelligence"; Format="0.00%;-0.00%;0.00%"; Expr="IF(NOT ISINSCOPE('dds dim_date'[month_num]) || ISINSCOPE('dds dim_date'[full_date]), BLANK(), VAR CurrRev = [Total Revenue] VAR PrevRev = CALCULATE([Total Revenue], DATEADD('dds dim_date'[full_date], -1, MONTH)) RETURN IF(ISBLANK(CurrRev) || ISBLANK(PrevRev), BLANK(), DIVIDE(CurrRev - PrevRev, PrevRev)))" },
        @{ Name="Revenue YoY %"; Folder="04 Time Intelligence"; Format="0.00%;-0.00%;0.00%"; Expr="IF(NOT (ISINSCOPE('dds dim_date'[year_num]) || ISINSCOPE('dds dim_date'[quarter_num]) || ISINSCOPE('dds dim_date'[month_num])) || ISINSCOPE('dds dim_date'[full_date]), BLANK(), VAR CurrRev = [Total Revenue] VAR PrevRev = CALCULATE([Total Revenue], DATEADD('dds dim_date'[full_date], -1, YEAR)) RETURN IF(ISBLANK(CurrRev) || ISBLANK(PrevRev), BLANK(), DIVIDE(CurrRev - PrevRev, PrevRev)))" },

        # --- 05. Revenue Decomposition (MR3) ---
        @{ Name="Total Fare"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="SUM('dds fact_trip'[fare_amount])" },
        @{ Name="Total Tip"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="SUM('dds fact_trip'[tip_amount])" },
        @{ Name="Total Tolls"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="SUM('dds fact_trip'[tolls_amount])" },
        @{ Name="Total MTA Tax"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="SUM('dds fact_trip'[mta_tax])" },
        @{ Name="CBD Congestion Fee"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="SUM('dds fact_trip'[cbd_congestion_fee])" },
        @{ Name="Total Surcharges (5 Fees)"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="SUM('dds fact_trip'[extra]) + SUM('dds fact_trip'[improvement_surcharge]) + SUM('dds fact_trip'[congestion_surcharge]) + SUM('dds fact_trip'[airport_fee]) + SUM('dds fact_trip'[cbd_congestion_fee])" },
        @{ Name="Fare per Trip"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="DIVIDE([Total Fare], [Total Trips])" },
        @{ Name="Tip per Trip"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="DIVIDE([Total Tip], [Total Trips])" },
        @{ Name="Tolls per Trip"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="DIVIDE([Total Tolls], [Total Trips])" },
        @{ Name="Surcharges per Trip"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="DIVIDE([Total Surcharges (5 Fees)], [Total Trips])" },
        @{ Name="CBD Fee per Trip"; Folder="05 Revenue Decomposition"; Format="`$#,0.00"; Expr="DIVIDE([CBD Congestion Fee], [Total Trips])" },

        # --- 06. Data Quality (TC28) ---
        @{ Name="Invalid Distance Trips"; Folder="06 Data Quality (TC28)"; Format="#,0"; Expr="CALCULATE([Total Trips], 'dds dim_distance_band'[band_name] = `"Invalid`")" },
        @{ Name="Invalid Distance %"; Folder="06 Data Quality (TC28)"; Format="0.00%"; Expr="DIVIDE([Invalid Distance Trips], [Total Trips])" },
        @{ Name="Known Zone Trips"; Folder="06 Data Quality (TC28)"; Format="#,0"; Expr="CALCULATE([Total Trips], NOT 'dds dim_location'[location_id] IN {-1, 264, 265})" }
    )

    foreach ($m in $measures) {
        if ($tFact.Measures.Contains($m.Name)) {
            $meas = $tFact.Measures[$m.Name]
        } else {
            $meas = New-Object Microsoft.AnalysisServices.Tabular.Measure
            $meas.Name = $m.Name
            $tFact.Measures.Add($meas)
        }
        $meas.Expression = $m.Expr
        $meas.FormatString = $m.Format
        $meas.DisplayFolder = $m.Folder
    }
    Write-Host "  Total measures on fact_trip: $($tFact.Measures.Count)" -ForegroundColor Green

    # Save changes and run Calculate refresh so DirectQuery calculated columns evaluate cleanly
    Write-Host "[5/5] Saving changes & calculating model..." -ForegroundColor Yellow
    $model.SaveChanges() | Out-Null
    $model.RequestRefresh([Microsoft.AnalysisServices.Tabular.RefreshType]::Calculate)
    $model.SaveChanges() | Out-Null
    Write-Host "[OK] Live model updated & calculated successfully! Press Ctrl+S in Power BI Desktop to save NYC_Taxi_Dashboard.pbix." -ForegroundColor Green
}
finally {
    $srv.Disconnect()
}
