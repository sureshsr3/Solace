$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Solace - private phone pairing'
Push-Location -LiteralPath (Join-Path $PSScriptRoot 'Solace-0.20.5-rc1-win-x64')
try {
    $networks = @(Get-NetIPConfiguration | Where-Object {
        $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' -and $_.IPv4Address -and
        [int]$_.NetAdapter.NdisPhysicalMedium -in @(9,1) })
    if ($networks.Count -ne 1) {
        throw 'Connect the laptop to one trusted Wi-Fi network and retry.'
    }
    $net = $networks[0]
    $address = @($net.IPv4Address)
    if ($address.Count -ne 1) {throw 'Expected one Wi-Fi IPv4 address.'}
    $localIP = $address[0].IPAddress
    Write-Host "Laptop Wi-Fi address: $localIP. Windows profile: $($net.NetProfile.NetworkCategory)."
    Write-Host 'Use only your own trusted Wi-Fi. Keep the pairing code private.'
    Write-Host 'Only local chat and time are shared, for five minutes.'
    Write-Host 'Prepare phone_client.py on your phone before signing in.'
    if ((Read-Host 'Are both devices on the same trusted network? Type yes to continue') -ne 'yes') {return}
    $phone = (Read-Host 'Enter phone Wi-Fi IPv4 address').Trim()
    if ($phone -notmatch '^[0-9]{1,3}(\.[0-9]{1,3}){3}$') {throw 'Enter the IPv4 address only.'}
    $python = '.\.venv\Scripts\python.exe'
    & $python -E -c "import ipaddress,sys; from mobile import private_ip; net=ipaddress.ip_interface(sys.argv[1]); peer=ipaddress.IPv4Address(private_ip(sys.argv[2])); sys.exit(0 if peer in net.network and peer not in (net.ip,net.network.network_address,net.network.broadcast_address) else 1)" "$localIP/$($address[0].PrefixLength)" "$phone" 2>$null
    if ($LASTEXITCODE -ne 0) {throw 'Use the phone Wi-Fi IPv4 address on the laptop subnet.'}
    Write-Host 'Enter the owner passphrase here on the laptop only. Ctrl+C ends sharing.'
    & $python -E mobile.py --host $localIP --peer $phone
    if ($LASTEXITCODE -ne 0) {throw 'Pairing stopped. Check the message above.'}
} catch {
    Write-Host $_.Exception.Message
    Read-Host 'Press Enter to close' | Out-Null
} finally {
    Pop-Location
}
