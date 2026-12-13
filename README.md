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

The app listens only after you click **Host this laptop**. During an approved session the host retains the bound listener for reconnect, without accepting new sessions. End session or closing the app stops hosting. The separate Tailscale service can stay connected. Both laptops need the same version of the app.

## Connection and input improvements

- The host key defaults to a cryptographically generated 10-digit number. Use **New key** for another number, or enter a custom 10–32 character lowercase alphanumeric key. Uppercase letters are normalized to lowercase. Copy the full invite (Tailscale IP and key) to the other laptop. Only verified Tailscale peers can request access; the host must approve each session.
- Unexpected transport failures trigger bounded reconnect attempts with the same invite and previously approved peer, with a 90-second retry window. The host must accept again. Explicit End session does not intentionally retry. A changed Tailscale IP requires a new invite.
- Remote typing and clicks work only over the actual shared image; click inside once to focus the keyboard. Leaving the image or losing focus releases held input. Local chat and controls remain local.
- The connection light uses measured round-trip latency, recent probe replies and screen send delays: green good, yellow slow, red degraded. It also shows current session download/upload traffic in Mbps and measured screen FPS (not ISP capacity). Capture adapts to target 20/12/5 FPS and reduces image size and byte budget on degraded connections; actual FPS depends on CPU/network.

## Screen viewer controls

- The receiving laptop can choose **Fit** (default, follows the available application area), or 50%, 75%, 100%, 125%, 150% or 200% of the received frame. The image keeps its original aspect ratio. Use the horizontal and vertical scrollbars at larger zoom levels.
- **Focus view** hides the connection panel and chat/video sidebar to make the screen bigger; **Restore panels** brings them back. End session remains visible.
- **View only** stops local remote-input sending, and **Enable input** restores it. Host approval and host-side Pause control still take precedence.
- The host can choose **Standard** (up to 1280×800) or **HD** (up to 1920×1080, or portrait equivalent). HD uses more bandwidth/CPU; the encoder reduces quality/size for complex frames to stay within the packet limit. 100% refers to the received frame, not necessarily the physical monitor resolution.
- Update both laptops before enabling HD; older receivers can reject larger frames.

## Current scope

- Remote mouse and keyboard within the logged-in user's desktop. Windows UAC secure desktop, login screens, Wayland screen capture and multi-monitor selection are outside the current scope.
- Camera and mic use the default hardware devices. System or application sound is outside the scope of the voice call. Use headphones if speakers cause feedback.
- Files move in either direction, up to 100 MiB per file. Incoming files require acceptance and a save destination. Completed files are saved atomically.
- Screen and camera frames use JPEG over the session connection. Performance depends on the machines, link and relay conditions.
- Tailscale encrypts the connection. Hosting requires a known tailnet peer, a random invite and on-screen acceptance. Keep the invite private and use a trusted tailnet.

## Source and verification

All app source, dependencies, launchers and protocol tests are included. From this folder, run `python -m unittest -v` to check the protocol. The tests cover invite approval, camera/audio/screen/chat/control packet routing, file transfer, delayed session startup, screen encoding, zoom and scroll geometry, and the Tk viewer with simulated input. Install the app dependencies first. On headless Linux, use `xvfb-run -a python -m unittest -v`. The tests do not exercise physical microphones, webcams, OS input injection or real cross-network screen capture; verify those with the two laptops on separate networks.
