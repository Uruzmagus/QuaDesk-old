# QuaDesk

[Русская версия](README.ru.md)

**Permanent remote access to your own Windows PCs, up to four screens at once.** For system administrators who look after computers in a local network, or in several places joined into one private network with [Tailscale](https://tailscale.com).

![Four remote desktops in one window](docs/grid-en.png)

Install the agent once on every PC and it runs as a Windows service. You can connect at any time: nobody has to sit at the computer, read out a code or click “Accept”.

**[Download from Releases](../../releases/latest)**

## What it is good for

- **Your own fleet:** workstations, checkouts, servers and home PCs in one list.
- **Access without a user:** the agent starts with Windows and is designed to show the sign-in screen and UAC prompts.
- **Several sites:** the office, a branch and home look like one network, with no port forwarding and no public IP.
- **PCs without Tailscale:** reach a machine in a local network through a neighbouring “bridge” PC.
- **Many PCs at once:** send a command, a file or your keyboard input to all of them, update agents from the Control Center, wake PCs over the network.
- **Old machines:** a separate agent for Windows 7.
- **From your phone:** an Android app, or just the browser.

There is no server to run and no account with us. Screens and files never pass through QuaDesk servers, because there are none. Tailscale provides the connection between sites.

**It is not for** one-off help to strangers, as in AnyDesk or TeamViewer: there are no connection codes and no consent prompt. Install the agent only on computers you have the right to manage, and tell the people who use them.

## Installation

| File | Where |
|---|---|
| `QuaDesk-Control-Setup.exe` | your main computer |
| `QuaDesk-Client-Setup.exe` | every Windows 10/11 PC you want to control |
| `QuaDesk-Client-Win7-Setup.exe` | Windows 7 PCs you want to control |
| `QuaDesk.apk` | Android 8 or newer |

1. Run the client installer on each PC and choose a password.
2. Run the Control Center installer on your main computer.
3. If Tailscale is missing, the installer downloads the official package, checks its signature and walks you through the remaining steps.
4. Your PCs appear in the list on the left. Double-click one.

The EXE files are not code-signed, so Windows SmartScreen may show a warning. SHA-256 checksums are listed in every release, and you can build everything yourself.

<img src="docs/setup-client-en.png" width="49%" alt="Installer with a password"> <img src="docs/network-en.png" width="49%" alt="Network setup steps">

Silent installation, from an administrator prompt:

```
QuaDesk-Client-Setup.exe --silent --password=YourPassword
```

Use `--no-password` instead if you really want an open agent.

### Tailscale steps

The installer skips whatever is already done.

1. **Install Tailscale.** The package comes from `pkgs.tailscale.com`. Windows 7 SP1 gets version 1.44.3.
2. **Sign in.** Use the same account on all computers and on the phone.
3. **Connection before Windows sign-in** (controlled PCs only). Without it, a restarted PC stays unreachable until someone signs in.
4. **Turn off key expiry.** Otherwise the PC drops off the network after a few months. On the [machines page](https://console.tailscale.com/admin/machines) choose `⋯ → Disable key expiry`.

## Using it

- **Full screen:** `F3`, and `F3` again to go back. In full screen `Win`, `Alt+Tab` and other shortcuts go to the remote PC.
- **Each screen has three buttons:** `⋯` menu (files, sound, view only, password, send keys), `⛶` full screen, `✕` disconnect.
- **`☰` holds the shared actions:** quality, layout, and a file, command or keyboard input for all PCs.
- **Lost connection:** the Control Center reconnects by itself.

### Files

![File panel](docs/files-en.png)

- **Alt + drag** a file from one remote screen to another.
- **File panel** (`⋯ → Files`): drag a file to another screen or panel.
- **Ctrl+C / Ctrl+V** between computers.
- **From your own PC:** drag from Explorer onto a remote screen.

Files go directly from PC to PC when possible, otherwise through the Control Center. After a lost connection the transfer continues from the same place, and a checksum is verified at the end. Existing files are not overwritten: the new one is named `name (2)`.

### Commands on several PCs

`☰ → Run a command on all PCs…` runs a cmd or PowerShell command and shows the output of each PC in its own tab.

![Command on several PCs](docs/command-en.png)

### PCs without Tailscale (bridge)

Install the agent on the PC and on a neighbour in the same local network that has Tailscale. Right-click the neighbour and choose `Find PCs in its local network`, or type `local_IP@bridge_IP` into the field at the bottom left.

The installer opens the firewall port. If it is still closed, run this as administrator:

```
netsh advfirewall firewall add rule name="QuaDesk" dir=in action=allow protocol=TCP localport=49880
```

### Wake-on-LAN

Right-click a PC that is off → `Wake on LAN`. The Control Center must have connected to it at least once, another PC with the agent must be on in the same local network, and Wake-on-LAN must be enabled in the BIOS and in the network card settings.

### Phone

**Android app:** turn on Tailscale on the phone, install the APK, tap `+` and enter the computer's Tailscale address. One finger scrolls, a tap clicks, press and hold is a right click, a pinch zooms. The `⋯` menu has touchpad mode, quality, monitor, sound, shortcuts and pasting text from the phone.

**Without the app,** iPhone included: open `http://<Tailscale IP of the PC>:49882`. It can be turned off in the agent window.

## Security

Please read this before installing: an agent gives full control of a PC.

- **Password.** The installer asks for one. It can be turned off explicitly, and then anyone who can reach port 49880 gets the screen, input and files.
- **How it is checked.** The password is not sent over the network: both sides prove they know it (PBKDF2-SHA256 with 200,000 rounds, HMAC challenge–response). The PC stores only a derived key, in a folder readable by administrators and the system. Ten wrong attempts within ten minutes block that address for a while. The phone browser page is an exception: it sends the password itself, but only works inside Tailscale.
- **Encryption comes from Tailscale.** QuaDesk does not add its own. If you connect by a local network address, or through a bridge on its last stretch, the screen, input and files travel **unencrypted** in that local network. Use Tailscale addresses where this matters.
- **Never forward port 49880 to the internet.**
- **Commands and updates** are accepted only over Tailscale by default. There is a separate checkbox for the local network.
- **Saved passwords** are encrypted with your Windows account (DPAPI) in the Control Center. The Android app keeps them in its private storage, without extra encryption.
- **Not covered:** programs already running on the controlled PC, and its administrators.

The code has not had an independent security audit. Please report vulnerabilities privately through `Security → Report a vulnerability`, not in a public issue.

## Status

Version 1.0.0 is the first public release. Automated tests cover the protocol, passwords, file transfer, reconnection and the windows, and the built agents were checked too. A full installation of this version on a clean PC, real Windows 7 and the Android app on a phone have not been tested yet. Real-world reports are especially welcome for Windows 7, the sign-in screen, UAC prompts and Wake-on-LAN on different hardware.

The interface is in English and Russian and follows the Windows language. Set the environment variable `QUADESK_LANG=en` or `ru` to override it.

## Building

Python 3.13 with `requirements.txt` in `.venv`, and 32-bit Python 3.8 with `requirements_win7.txt` in `.venv_win7`. The order matters: the Windows 7 update package goes inside the Control Center installer.

```
.venv_win7\Scripts\python build_win7.py
.venv\Scripts\python build_all.py
.venv\Scripts\python android\build.py --public
```

The results are in `release`. The Android build needs the Android SDK and a JDK. Without `--public` it puts the list of PCs from your own Tailscale into the APK, so do not share that file. The signing key is created in `android\keys`: back it up and never publish it.

Tests are in `tests`, for example `.venv\Scripts\python tests\test_transfer.py`. They use their own port and settings and do not touch an installed agent. Code comments are in Russian.

## License

GPL-3.0, see [LICENSE](LICENSE). PyQt6 and x264, which are part of the build, require it. Tailscale is not included and is downloaded separately. QuaDesk is not affiliated with Tailscale Inc.
