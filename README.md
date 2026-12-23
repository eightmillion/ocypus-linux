# Ocypus Display — unofficial native Linux installer

Public beta v0.1.0; targets **Ocypus Display 1.0.76** and **Electron 45.8.2**.
Linux x86-64 only. This package contains original installer/adapter code, not the
vendor's software, WADs, images, bundled executables, or themes. Supply your own
unaltered official Ocypus Display installer or installed resources. Do not publish
the resulting local package unless you have permission to redistribute those resources.

## Disclaimer

This is an independent, community-developed project. It is not affiliated with,
endorsed by, sponsored by, or supported by Ocypus or its software suppliers.
Product names and trademarks belong to their respective owners.

This installer requires a legitimate, separately obtained copy of the official
Ocypus Display software. It modifies that copy locally for Linux compatibility.
No vendor application, firmware, artwork, or themes are distributed here. The
MIT license applies only to this project's original code and documentation;
third-party software remains subject to its own license and terms.

This is experimental software provided as-is, without warranty. Hardware
monitoring values may be incomplete or inaccurate; do not rely on them for
thermal protection or safety-critical decisions. Back up your configuration
and use at your own risk. This project does not provide firmware updates or
guarantee compatibility with every device or future vendor release.

## Prerequisites

A Linux desktop with Node.js (a current supported release, preferably 22 or newer),
npm/npx, Python 3.9+, Fontconfig, FFmpeg/FFprobe and the usual Electron desktop
libraries. To extract the vendor's Windows installer, also install 7-Zip.
For Debian/Ubuntu, typical package names are:

    sudo apt install python3 ffmpeg fontconfig p7zip-full pciutils

Use your distribution's supported way of installing Node.js/npm and the appropriate
7-Zip package (some releases use `7zip`). No Wine is required if 7-Zip can extract
the official installer. npm needs internet access to retrieve the pinned native
Electron distribution and the ASAR CLI. Alternatively, reuse an existing tested
Electron 45.8.2 distribution with `--electron`.

## Install

Close other Ocypus instances and stop any other program using the LCD's USB
serial interface. Clone the repository into a directory other than the default installation destination:

    git clone https://github.com/eightmillion/ocypus-linux.git ocypus-linux-installer
    cd ocypus-linux-installer

    python3 install.py "/path/to/Ocypus Display Setup.exe"

The installer extracts the x64 payload, checks the exact vendor version, copies
resources, patches the original application in a new directory, uses the
distribution's FFmpeg/FFprobe, and installs the pinned native Electron runtime.
It creates a KDE/GNOME-compatible application-menu entry. It does not overwrite
existing installations, change system permissions, or run as root.

Not every installer format is extractable with 7-Zip. If the EXE extraction fails,
supply the complete resources directory instead (containing app.asar,
app.asar.unpacked when present, and main resources):

    python3 install.py "/path/to/Ocypus Display/resources"

You may supply app.asar directly if its adjacent external resources are present,
or a fresh complete extracted application directory. Do not supply an already
patched tree; the version-checked patcher deliberately rejects it.

Default destination: `~/ocypus-linux`. For a side-by-side test:

    python3 install.py "/path/to/resources" \
      --destination "$HOME/ocypus-linux-test" --no-desktop \
      --electron "$HOME/ocypus-linux/runtime/electron"

Start it (ensure no other copy is running):

    ~/ocypus-linux/launch.sh

Reinstall the menu entry if the portable directory is moved:

    ~/ocypus-linux/install-desktop.py

To enable diagnostic DevTools temporarily:

    OCYPUS_DEVTOOLS=1 ~/ocypus-linux/launch.sh

To create a private portable backup also pass `--archive` during installation.
To archive an existing working install, stop it first and run:

    tar -czf "$HOME/ocypus-linux-backup-$(date +%Y%m%d-%H%M).tar.gz" \
      -C "$HOME" ocypus-linux

The archive includes the local application directory, runtime, themes and launcher,
not the separate settings in the user's XDG configuration directory. Launch from a
user-writable location; the vendor app's development-mode resource paths require
write access. Different installations can share Electron settings; do not run them
concurrently.

## USB and sensor access

On many Debian/Ubuntu desktops the serial device is available to the `dialout`
group. Check the real device (normally /dev/ttyACM0):

    ls -l /dev/ttyACM*
    id
    lsusb

If the LCD is owned by `dialout` and you do not belong to the group, an
administrator can add your account, then log out and back in:

    sudo usermod -aG dialout "$USER"

The installer does not make files globally writable, run Electron as root, or
disable Chromium sandboxing. Intel/AMD package energy counters under powercap
may be restricted by the kernel. If inaccessible, CPU package wattage is omitted.
Any local policy for granting read access to energy counters should be decided by
the system administrator; do not make the counters world-readable.

## What is implemented

- Original Ocypus interface, device discovery, media/themes and the native font
  picker. Linux pathname handling is restricted to the app's media directories.
- Linux serial enumeration with case-insensitive USB IDs. The vendor's official
  device whitelist remains in effect; untested devices are not force-enabled.
- Device names from firmware/local metadata, and image-based fallback metadata.
- Automatic developer-tool windows disabled. Windows elevation, startup shortcuts,
  firmware-adjacent Windows USB recovery mode and vendor app auto-update disabled
  for Linux. The existing application interface is otherwise retained.
- Generic telemetry: Intel coretemp and AMD k10temp/zenpower temperature sensors;
  CPU load, clock and readable package energy counters; memory usage; reported
  hwmon fan channels; motherboard/NVMe temperature sensors and basic root filesystem
  capacity/usage; discovered AMD GPU hwmon data; best-effort Intel GPU data and
  optional NVIDIA nvidia-smi for an already active card.
- GPU polling is asynchronous, coalesced and skips devices reported as suspended.
  Fan channels are selectable; unless labeled by the driver, physical header
  assignments are unknown. Unavailable sensors are omitted (some vendor themes may
  display zero for missing values). NVIDIA fan percentages are not reported as RPM.
- No fixed PCI device addresses, fixed hwmon indices, hardcoded host names, processor
  models or GPU models.

## Status and limitations

The previous hand-patched port was tested on an Intel i9-14900K, Radeon RX 9070 XT
and Ocypus Sigma L24 PRO 640x480 LCD (USB 33c3:7789), under Ubuntu/KDE with
Electron 45.8.2. The generic installer has been syntax-checked and applied to the
original 1.0.76 main source with mock external resources. The native telemetry
adapter has been exercised on the build environment. The generic installer has subsequently been reported working on the same Ubuntu/KDE system. The Windows installer extraction path and other AMD/NVIDIA/Intel hardware combinations have not been independently tested. Some features such as Windows-only
hardware details, system music integration, firmware update workflows, and
other OEM peripherals still need independent testing.

The installer intentionally fails closed if exact patch targets or the supported
vendor version differ. It does not promise compatibility with future releases.
The vendor application retains its original renderer security settings; it is not
a security-audited application. Use trusted vendor installers and themes only.
Keep its local service on loopback; do not publish the internal HTTP server.

If anything fails, report the exact error, distribution, Node version, Electron
version and USB ID. Keep the existing working installation as a fallback.

## License

The original code and documentation in this repository are released under the [MIT License](LICENSE).
