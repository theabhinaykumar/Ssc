# Theabhinaykumar

**SCREEN SHARE SECURE CONECTION**

A desktop app for two Windows or Linux laptops connected to the same personal Tailscale network. The laptops can use different Wi-Fi networks. The app has no subscription, and eligible personal use can use Tailscale's free Personal plan.

## Windows

1. Install Python 3.11 or 3.12 with Tk and the Python launcher enabled. Install and connect Tailscale.
2. Extract the complete ZIP. Double-click **Launch-Theabhinaykumar.bat**.
3. The first launch downloads Python packages. Future launches reuse the local virtual environment.

If Windows Firewall blocks incoming sessions, allow TCP 47692 on the Tailscale adapter.

## Linux Mint Xfce

Install the system dependencies once, then connect Tailscale.

```sh
sudo apt install python3-venv python3-tk libportaudio2
```

From a terminal inside the extracted app folder, run:

```sh
sh run.sh
```

Linux remote control and screen capture target an active X11 desktop. If UFW blocks hosting, allow the port specifically on the Tailscale adapter with `sudo ufw allow in on tailscale0 to any port 47692 proto tcp`.

## Start a session

1. On the laptop being shared, click **Host this laptop**, followed by **Copy invite**. Share the invite privately.
2. On the other laptop, paste the invite and click **Connect**. The host checks the peer's Tailscale IP and clicks **Accept**.
3. Once accepted, screen sharing, mouse and keyboard control, two-way mic audio, and chat are available. To send video, each participant clicks **Camera on**. **Share file** sends a request that the receiver can decline or save to a chosen location.
4. The host can separately pause the screen or remote control. Use **Mute mic** to mute local audio and **End session** to disconnect.

The app listens only after you click **Host this laptop**. It stops listening when a peer connects or when hosting ends. The separate Tailscale service can stay connected. Both laptops need the same version of the app.

## Current scope

- Remote mouse and keyboard within the logged-in user's desktop. Windows UAC secure desktop, login screens, Wayland screen capture and multi-monitor selection are outside the current scope.
- Camera and mic use the default hardware devices. System or application sound is outside the scope of the voice call. Use headphones if speakers cause feedback.
- Files move in either direction, up to 100 MiB per file. Incoming files require acceptance and a save destination. Completed files are saved atomically.
- Screen and camera frames use JPEG over the session connection. Performance depends on the machines, link and relay conditions.
- Tailscale encrypts the connection. Hosting requires a known tailnet peer, a random invite and on-screen acceptance. Keep the invite private and use a trusted tailnet.

## Source and verification

All app source, dependencies, launchers and protocol tests are included. From this folder, run `python -m unittest -v` to check the protocol. The tests cover invite approval, camera/audio/screen/chat/control packet routing and file transfer. They do not exercise physical microphones, webcams, operating-system input or the desktop window. Verify those with the two laptops on separate networks.
