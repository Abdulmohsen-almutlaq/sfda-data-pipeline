param([switch]$History)

# Read task output without Airflow's scheduler and HTTP access messages.
$options = @('--no-color', '--no-log-prefix', '--tail', '500')
if (-not $History) { $options += '--follow' }

docker compose logs @options airflow | ForEach-Object {
    $line = $_ -replace '\x1b\[[0-9;]*m', ''
    if ($line -match 'SFDA (discovering|fetching|progress|writing|loading)|Scraping drug list|New (manufacturers|drug descriptions|manufacturer links)|Uploaded \d+ drugs|Done\. PASS=|Page failed|Scrape or upload failed|\[error\s*\]|Command exited with return code [1-9]') {
        $line -replace '^.*?\[(info|error|warning)\s*\]\s*', '' -replace '\s+\[airflow\..*$', ''
    }
}
