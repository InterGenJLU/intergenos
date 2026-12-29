# Changelog

All notable changes to InterGenOS will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Releases are named by the InterGenOS release line: major releases — `R001`,
`R002`, … — are produced by a complete from-source bootstrap, and point
releases — `R001.1`, `R001.2`, … — deliver accumulated fixes and minor package
additions built against the proven substrate of the current major release. What
triggers each kind, and the single-supported-line model, are in
[docs/release-policy.md](docs/release-policy.md). Work that has landed on the
development branch but is not yet in a published release is listed under
`[Unreleased]`.

For the project's full design rationale see [docs/VISION.md](docs/VISION.md). For
security advisories see [SECURITY.md](SECURITY.md). Planned work that has not
landed is in the repository README, not here.

---

## [Unreleased]

---

## [R001.5] — 2026-12-29

### Upgrading from R001.4

- **Three commands, in this order.** `sudo pkm sync` fetches the list of packages. `sudo pkm upgrade pkm intergenos-backup` brings the package manager and the backup tool. `sudo pkm upgrade --all --allow-kernel-replace` brings everything else, and then you restart. The second command is worth the extra step: before an upgrade, pkm saves a restore point of the files it is about to change, some 224,000 for this one, the kernel included. On our test machine R001.4's backup tool worked on that for more than ten minutes and showed nothing, and after ten minutes the upgrade went on without a restore point. The new one took two minutes there, and the screen counts the files.
- **The kernel.** Without `--allow-kernel-replace`, pkm leaves the kernel as it is and says so. This kernel closes a hole that another machine can use over the network, so take it as well. Near the end pkm asks once for the passphrase of your signing key, the one you set at install, and waits 15 minutes for it. The restart then starts the new kernel. If you miss the question, pkm names the command that finishes the job.
- **Security fixes alone.** Run the first two commands above, then `sudo pkm upgrade --security-only --allow-kernel-replace`. Without `--allow-kernel-replace` the kernel's fix stays out.

### Security

- **Release signatures** — `pkm` refuses a package index, and the installer the manifest of its medium, when the release key that signed it has been revoked. Until now such a signature was accepted as long as the key stood on the system's list of trusted keys. For that to hurt, somebody had to hold the revoked key, and serve you the index or hand you the medium.
- **InterGen** — the model servers on this machine ask for a key, made anew at each start. Until now they answered whatever reached their ports. For that to hurt, a page made for it had to be open in a browser on this machine while the model ran; it could have the model work for it and read the answers.
- **InterGen** — passwords and keys that InterGen recognizes are left out of the conversations the panel and the terminal save. The conversations an earlier version saved are gone through once, at the first start. It hurt where you had typed one into a conversation and somebody could read your files.
- **InterGen** — a network check asks first once anything from outside stands in the conversation. A picture, an outside tool's answer, what a command printed from a file, a log or the clipboard, and what an earlier check brought back now count as well. A yes for the session covers only the command its card showed, and a conversation opened again is judged by what was read in it before. Until now, a text made for it could have a lookup of its own sent without a question; for that, the model had to follow the text, and you had to have asked for a network check in the same conversation.
- **InterGen** — a request to erase a disk or the system is refused also when it is put another way. "Wipe my disk" was refused; "I want my disk wiped" was not, and the commands the model wrote for it were shown. For that to hurt, you had to ask for it and then run those commands.
- **InterGen** — a command is judged by what will really start, however it is written. Only plainly written commands that look something up run without a question. Until now, some commands written in unusual ways ran without that question, with your account's rights. For that to hurt, InterGen had to be turned on and led to write such a command, by a text on a web page it read, for example. Advisory [IGOS-SA-2026-004](docs/security/advisories/IGOS-SA-2026-004-intergen-command-check.md).
- **Shell** — a `bash` started without a `PATH` no longer looks for programs in the folder it was started in. For that to hurt, the shell had to be started with an empty environment, in a folder where somebody had put a program, and with a command that no system folder holds.
- **OpenSSH** — a connection whose computer is gone is closed after ten to fifteen minutes; the setting it had never closed one. A session in which nobody types stays open.
- Carry further upstream CUPS 2.4.x advisory and scheduler fixes as unchanged source patches and correct the CUPS version in the third-party notice.
- Update CUPS to 2.4.20 and carry the upstream stable-branch advisory fixes as unchanged source patches, retaining the printing defaults and library selections.
- Build cups-filters without the foomatic-rip filter, which passes a PPD's FoomaticRIPCommandLine to the shell (CVE-2024-47177, no released upstream fix). No PPD, filter rule or driver the system ships uses it.
- Update libcupsfilters to 2.1.2 and carry upstream corrections for libppd and cups-browsed while preserving shipped build selections.
- Update the three systemd recipes together to 259.11 for the upstream advisory fixes in the 259 release line. The core recipe uses the publisher's 259.5 manual pages alongside the 259.11 binaries.
- Update Firefox and Thunderbird from the 140 to the 153 Extended Support line, both at 153.9.0, because the 140 line gets no more security fixes; update NSS and its 32-bit build to 3.126 and cbindgen to 0.29.4, which 153 needs. Firefox's studies client, which asked Mozilla's server for instructions at the first start and every six hours, is locked off, and so are the changes Mozilla can send between two updates. It does not ask Google for the plug-in that plays protected video before a person turns protected video on. Thunderbird ships a policy file that turns its data reporting off, so its new services add-on does not start an outside error-reporting service. The windows of both carry the name of their menu entry, so the dock shows the program's own icon.
- Update Valkey to 9.0.7 with the upstream advisory fixes.
- Apply the upstream libmtp date-property compatibility patch for devices that report integer timestamps.
- Apply the upstream libmtp bounds checks so object, property and camera event data from a device is not read past its end.
- Apply the upstream libmtp Sony property-description length test, and bound every write of the EOS focus-info text to its buffer, so a device's data is not read past its end or written past the buffer.
- Bound libmtp's writes of device-supplied names and sizes to their buffers, and its reads of a device's replies to their length: the USB packet reader, the playlist path builder, the unique file name, the abstract list name, and the Nikon, Sony and CHDK reply parsers.
- Build libmtp without MTPZ, the handshake of Microsoft's Zune players, for GHSA-722j-2wxq-jvxc and GHSA-v6vj-px7g-hwcm.
- Bound libgphoto2's copies of a Nikon camera's Wi-Fi profile names and ESSIDs, its Canon EOS focus point text and event list, a storage's label and description, a file's folder path and name, a partial read of a file and a CHDK camera's shutter time text to their buffers, write the translated texts of six camera settings without overrunning theirs, keep the reads of ten more camera reply parsers and three XML transfers inside the bytes received, refuse an array property too large to pack, write a capture's file name and a playlist's lines within their buffers, refuse an empty ISO value, refuse a folder chain that loops, terminate the profile dates, and an empty Canon EOS custom function text, in libmtp and libgphoto2, and keep their property caches, event queues and libgphoto2's arrays intact when an allocation to grow them fails; libgphoto2 now also returns an error from a camera event it could not record instead of reporting success, and keeps a long file name and file type inside their fields.
- Cameras are not offered by the desktop the moment they are plugged in: nothing installed tags a camera for the desktop's camera monitor, and the libgphoto2 build now refuses a package that would. To have modern (PTP) cameras offered at plug-in, copy /usr/share/libgphoto2/udev/60-libgphoto2-ptp.rules into /etc/udev/rules.d and run udevadm control --reload; remove the copy and reload to turn it off. Programs the person starts still reach a camera as before.
- Bound the Apple device stack's handling of a device's messages: usbmuxd's control packets to their length, its pairing record names to its configuration directory and the process name it logs for a client to its buffer, libimobiledevice's property list, trace, reverse proxy and joined web inspector messages to 64 MiB, its trace messages received whole, its AFC answers to a header that carries the AFC magic and lengths that hold it and fit what is allocated for them, each received whole, idevicebackup2's file reads and error messages to the sizes the device states and every path and identifier a device names in a backup session of idevicebackup2 or idevicebackup to the backup directory, and afcclient's get -r, idevicecrashreport's copies and ideviceprovision's profile copies to names inside the directory the person named, and libplist's binary parser to 512 levels of nesting, to no more nodes than a message has bytes and to copying no more than 16 times a message's bytes out of its strings and data, and write the base64 text of a long data value within its buffer in libplist's LIMD format, and cache gvfs's icon for a device's app only under a name inside the icon cache.
- Update htop to 3.5.3 with the upstream advisory fixes.
- Update soupsieve to 4.0 for the upstream selector fixes, and then to 4.1.1 with the upstream advisory fixes.
- Update c-ares to 1.34.7 for CVE-2026-33630, CVE-2026-69184 and CVE-2026-69186, and then to 1.34.9 with the upstream advisory fixes.
- Update libheif to 1.23.7 with the upstream advisory fixes.
- Update libde265 to 1.1.3 with the upstream advisory fixes.
- Set FreeRDP WITH_EMBEDDED_CLI_IN_RDP_FILES=OFF explicitly for GHSA-rq8f-9xjh-pr3m.
- Update FreeRDP to 3.32.2 for CVE-2026-121386, CVE-2026-121388, CVE-2026-121392, CVE-2026-121393, CVE-2026-121394, CVE-2026-121395, CVE-2026-121398, CVE-2026-121400, CVE-2026-121402, CVE-2026-121404, CVE-2026-121407, CVE-2026-121409, CVE-2026-121412, CVE-2026-121950, CVE-2026-121951, CVE-2026-121952, CVE-2026-121953, CVE-2026-121954, CVE-2026-121955, CVE-2026-121956, CVE-2026-121957, CVE-2026-121958, CVE-2026-121959, CVE-2026-121960, CVE-2026-121961, CVE-2026-121962, CVE-2026-121963 and CVE-2026-121964, and then to 3.33.1 for the upstream advisories fixed in 3.33.0 and GHSA-76c4-7552-ffhv, retaining the audio and toolkit selections.
- Apply the upstream libgphoto2 Coolshot patch for GHSA-j7vg-pcxj-jh45 unchanged. It refuses nonempty image-data packets when that driver is enabled on 64-bit builds. The recipe retains the default camera-driver list, which excludes Coolshot.
- Apply the upstream libgphoto2 Sierra patch for GHSA-4f44-frcc-8824.
- Update libgphoto2 to 2.5.34 for CVE-2026-40333, CVE-2026-40334, CVE-2026-40335, CVE-2026-40336, CVE-2026-40338, CVE-2026-40339, CVE-2026-40340 and CVE-2026-40341; retain the two upstream jl2005c patches.
- Update GStreamer to 1.28.6 for CVE-2026-18295, CVE-2026-18296, CVE-2026-18297, CVE-2026-18298, CVE-2026-18299, CVE-2026-73433 and CVE-2026-73434; update GStreamer Good Plugins to 1.28.8 for CVE-2026-5056, CVE-2026-17072, CVE-2026-18295, CVE-2026-18296, CVE-2026-18297, CVE-2026-18298, CVE-2026-18299, CVE-2026-18649, CVE-2026-39043, CVE-2026-39044, CVE-2026-46469, CVE-2026-46470, CVE-2026-46472, CVE-2026-53705, CVE-2026-73433, CVE-2026-73434, CVE-2026-88914 and CVE-2026-111183; then align the GStreamer core, its plugins and its GTK 4 video sink to 1.28.10 for CVE-2026-12891, CVE-2026-12892, CVE-2026-12893, CVE-2026-14935, CVE-2026-19387, CVE-2026-19389, CVE-2026-52717, CVE-2026-52718, CVE-2026-52719, CVE-2026-52720, CVE-2026-52721, CVE-2026-52722, CVE-2026-53701, CVE-2026-53702, CVE-2026-53703, CVE-2026-53704, CVE-2026-59691, CVE-2026-59692, CVE-2026-73471, CVE-2026-73472, CVE-2026-73473, CVE-2026-85150, CVE-2026-100231, CVE-2026-116611, CVE-2026-119610, CVE-2026-119728, CVE-2026-119729, CVE-2026-119777, CVE-2026-119842, CVE-2026-119843, CVE-2026-121259, CVE-2026-121601, CVE-2026-121611, CVE-2026-121629, CVE-2026-125040, CVE-2026-125041, CVE-2026-125674, CVE-2026-125703, CVE-2026-125704, CVE-2026-125706, CVE-2026-125707, CVE-2026-125712, CVE-2026-125734, CVE-2026-127014, CVE-2026-135214, CVE-2026-135215, CVE-2026-135216, CVE-2026-135217, CVE-2026-145195, CVE-2026-145196, CVE-2026-145198, CVE-2026-145199, CVE-2026-150138 and CVE-2026-150139. Refresh the GTK4 plugin vendor archive from its upstream lockfile while preserving the selected features.
- Update BlueZ to 5.88 for CVE-2026-19774, CVE-2026-75032, CVE-2026-80185, CVE-2026-80186, CVE-2026-85218 and CVE-2026-105460; gdk-pixbuf, in both its builds, to 2.44.6 for CVE-2026-5201; libtiff, in both its builds, to 4.7.2 for CVE-2026-4775, CVE-2026-12912, CVE-2026-52490 and CVE-2026-52491; and GIMP to 3.2.8 for CVE-2026-18301, CVE-2026-18302, CVE-2026-18303, CVE-2026-18304, CVE-2026-18305, CVE-2026-18306, CVE-2026-18307, CVE-2026-18308, CVE-2026-18309, CVE-2026-58379, CVE-2026-59087, CVE-2026-59088, CVE-2026-59089, CVE-2026-59090, CVE-2026-59091, CVE-2026-62438, CVE-2026-62439, CVE-2026-66757, CVE-2026-66758, CVE-2026-66759, CVE-2026-78465, CVE-2026-78475, CVE-2026-79902, CVE-2026-80101, CVE-2026-82324, CVE-2026-82328, CVE-2026-82330, CVE-2026-82343, CVE-2026-90947, CVE-2026-90948, CVE-2026-90949, CVE-2026-92183, CVE-2026-92248, CVE-2026-96543, CVE-2026-96544, CVE-2026-96545, CVE-2026-97185, CVE-2026-106061, CVE-2026-106062, CVE-2026-106063, CVE-2026-106064, CVE-2026-106065, CVE-2026-106066, CVE-2026-106067, CVE-2026-108093, CVE-2026-112257, CVE-2026-112258, CVE-2026-112259, CVE-2026-112260, CVE-2026-112261, CVE-2026-115790 and CVE-2026-119528.
- Update Pillow to 13.0.0 for CVE-2026-96639. Correct the pre-existing medium-severity depth-width failure in both diffusers helper branches and infer the six-channel image mode. The helper correction follows open upstream change #14225 at 8b98c66ee20f0fe3dc6e4d7d6a48af7441277e79; it is not an upstream release.
- Apply the upstream Kerberos AUTH_GSSAPI default change for CVE-2026-112322 and CVE-2026-112323.
- Update Node.js to 22.23.4 for CVE-2026-111497, and then to 22.23.5 for the upstream security fixes. Remove the Node.js Python 3.14 patch declaration because the new source includes that change.
- Update Git and its manual pages to 2.53.1 for the upstream security fixes.
- Update aiohttp to 3.14.4 for the upstream security fixes.
- Update rsync to 3.5.2 for CVE-2026-119741. Retire the earlier sender-index patch declaration because the new source includes that check.
- Update Xwayland to 24.1.14 for CVE-2026-33999, CVE-2026-34000, CVE-2026-34001, CVE-2026-34002, CVE-2026-34003, CVE-2026-50256, CVE-2026-50257, CVE-2026-50258, CVE-2026-50259, CVE-2026-50260, CVE-2026-50261, CVE-2026-50262, CVE-2026-50263, CVE-2026-50264, CVE-2026-55999, CVE-2026-56000, CVE-2026-88812, CVE-2026-93515, CVE-2026-93516, CVE-2026-93517, CVE-2026-93518, CVE-2026-93519, CVE-2026-93520, CVE-2026-93521, CVE-2026-93522, CVE-2026-93523, CVE-2026-93524 and CVE-2026-93536, and then to 24.1.15 for CVE-2026-109092, CVE-2026-109093, CVE-2026-109094 and CVE-2026-109903.
- Update ImageMagick to 7.1.2-36 for CVE-2026-123273 and 282 further upstream advisories fixed since 7.1.2-13 (129 more CVE ids). ImageMagick now ships upstream's limited security policy with upstream's rule that starts no delegate program, as /etc/ImageMagick-7/policy.xml. It refuses to read PDF, PostScript, SVG, MVG, TXT and XPS files, and it never starts Ghostscript, Inkscape or any other delegate program, so the magick command no longer reads EPS and the rest of the PostScript family, Adobe Illustrator files, EPDF, PDFA, pocketmod or SVGZ, and its display, print, browse, trace and launch helpers and groff's eqn2graph, grap2graph and pic2graph no longer work. Converting and resizing raster images, text with a named font, images up to 16,000 pixels a side, and standard input and output still work, and GIMP and Inkscape open PDF and SVG files with their own libraries. The MSL scripting, URL and video modules are off; pipes, indirect reads of a file named after an at sign, and paths under /etc are refused; and one image keeps at most 768 MiB and 32 megapixels in memory before the rest goes to disk, and is limited to 2 GiB of disk, 240 seconds, 16,000 pixels a side and fewer than 64 frames. Editing that file allows a refused format or program again.
- Update Ghostscript to 10.08.0 for CVE-2026-125396.
- Apply the upstream libgphoto2 2.5.33 patches for CVE-2026-120451 and its follow-up.
- Apply the upstream LibVNCServer patch for CVE-2026-157866. A viewer that asks for 24 bits a pixel made a server built with the library read its picture as 32 bits a pixel, past the end. Remmina, which brings the library, uses its viewer half.
- Update Ruby to 4.0.5 for CVE-2026-46727, and then to 4.0.9 for CVE-2026-97229.
- Update OpenSSH to 10.6p2 for CVE-2026-123158.
- Update Brotli to 1.2.1 for CVE-2026-111497.
- Update PHP to 8.4.27 for CVE-2026-109618 and CVE-2026-109619.
- Update Go to 1.26.10: crypto/x509 refuses a certificate chain through any of eight compromised intermediate certificates (CVE-2026-111943), and 1.26.9's security fixes to the go command, crypto/tls, html/template, net/http, net/textproto and os come with it. The 17 packages built with Go are rebuilt against it, so each of their binaries carries the same refusal.
- Update APR-util to 1.6.4 for CVE-2025-49506, CVE-2026-32327, CVE-2026-34191, CVE-2026-34501 and CVE-2026-34502.
- Update the BIND utilities to 9.20.30 for CVE-2026-1519, CVE-2026-3039, CVE-2026-3104, CVE-2026-3119, CVE-2026-3591, CVE-2026-3592, CVE-2026-3593, CVE-2026-5946, CVE-2026-5947, CVE-2026-5950, CVE-2026-10723, CVE-2026-10822, CVE-2026-11331, CVE-2026-11605, CVE-2026-11622, CVE-2026-11721, CVE-2026-12617, CVE-2026-13204, CVE-2026-13321, CVE-2026-19033, CVE-2026-19630, CVE-2026-19662, CVE-2026-19666, CVE-2026-19667, CVE-2026-19668, CVE-2026-19941, CVE-2026-75029, CVE-2026-76163, CVE-2026-77119, CVE-2026-77692, CVE-2026-78301, CVE-2026-80274, CVE-2026-81563, CVE-2026-81736, CVE-2026-94300, CVE-2026-96888 and CVE-2026-97313.
- Update libXfont2 to 2.0.9 for CVE-2026-44950, CVE-2026-56001, CVE-2026-56002, CVE-2026-56003 and CVE-2026-59679.
- Update libevent to 2.1.13 for CVE-2026-63379, CVE-2026-63381, CVE-2026-63382, CVE-2026-63383, CVE-2026-63384, CVE-2026-63385, CVE-2026-63387 and CVE-2026-63388.
- Update libinput to 1.31.3 for CVE-2026-35093, CVE-2026-35094 and CVE-2026-50292.
- Update MariaDB to 11.8.9 for CVE-2026-44168, CVE-2026-44169, CVE-2026-44170, CVE-2026-44171, CVE-2026-44172, CVE-2026-44173, CVE-2026-47023, CVE-2026-48163, CVE-2026-48165, CVE-2026-49261, CVE-2026-60184, CVE-2026-60331, CVE-2026-60585, CVE-2026-60747, CVE-2026-61081, CVE-2026-85745, CVE-2026-85746, CVE-2026-85985, CVE-2026-86047, CVE-2026-92262, CVE-2026-97380, CVE-2026-107814, CVE-2026-107815, CVE-2026-107816, CVE-2026-107817, CVE-2026-107818, CVE-2026-107821, CVE-2026-107822 and CVE-2026-107823. Its bundled fmt moves to 12.2.0, the version MariaDB 11.8.9 pins.
- Update Composer to 2.10.3 for CVE-2026-59944 and CVE-2026-84361.
- Update Graphite2 to 1.3.15 for CVE-2026-50593.
- Update libX11 to 1.8.14 for CVE-2026-88806, CVE-2026-94283, CVE-2026-94284 and CVE-2026-94285.
- Update lib32-libX11, the 32-bit libX11, to 1.8.14 for CVE-2026-88806, CVE-2026-94283, CVE-2026-94284 and CVE-2026-94285.
- Update libXrender to 0.9.13 for CVE-2026-88807.
- Update lib32-libXrender, the 32-bit libXrender, to 0.9.13 for CVE-2026-88807.
- Update libXi to 1.8.4 for CVE-2026-93541, CVE-2026-93542, CVE-2026-93543, CVE-2026-93544, CVE-2026-93545, CVE-2026-94281, CVE-2026-94282, CVE-2026-109089 and CVE-2026-109090.
- Update libXtst to 1.2.6 for CVE-2026-94286 and CVE-2026-109088.
- Update libexif to 0.6.26 for CVE-2026-32775, CVE-2026-40385 and CVE-2026-40386.
- Update libpcap to 1.10.7 for CVE-2026-0799, CVE-2026-6244, CVE-2026-6554, CVE-2026-18238, CVE-2026-18313, CVE-2026-31911 and CVE-2026-31912.
- Update libpcap-pass1, the bootstrap libpcap without Bluetooth capture, to 1.10.7 for CVE-2026-0799, CVE-2026-6244, CVE-2026-6554, CVE-2026-18238, CVE-2026-18313, CVE-2026-31911 and CVE-2026-31912.
- Update libxml2 to 2.15.4 for CVE-2025-8732, CVE-2026-0989, CVE-2026-0990, CVE-2026-0992, CVE-2026-1757, CVE-2026-6732, CVE-2026-11979, CVE-2026-74860, CVE-2026-76781, CVE-2026-86137, CVE-2026-86138, CVE-2026-86139, CVE-2026-86140, CVE-2026-86141, CVE-2026-86142, CVE-2026-86143 and CVE-2026-86144.
- Update libxml2-pass2, the libxml2 build with Python bindings that supersedes libxml2 on installed systems, to 2.15.4 for CVE-2025-8732, CVE-2026-0989, CVE-2026-0990, CVE-2026-0992, CVE-2026-1757, CVE-2026-6732, CVE-2026-11979, CVE-2026-74860, CVE-2026-76781, CVE-2026-86137, CVE-2026-86138, CVE-2026-86139, CVE-2026-86140, CVE-2026-86141, CVE-2026-86142, CVE-2026-86143 and CVE-2026-86144.
- Update PipeWire to 1.6.9 for CVE-2026-5674, CVE-2026-14324 and CVE-2026-14330.
- Update msgpack for Python to 1.2.3 for CVE-2026-114613.
- Update Transmission to 4.1.3 for CVE-2026-38978 and CVE-2026-116748.
- Update UDisks to 2.11.2 for CVE-2026-7867.
- Update xdg-dbus-proxy to 0.1.9 for CVE-2026-34080, CVE-2026-93676 and CVE-2026-94422.
- Update WebKitGTK, in both its builds, to 2.54.3 for CVE-2026-86973, CVE-2026-86974, CVE-2026-86985, CVE-2026-86986, CVE-2026-112615, CVE-2026-112623, CVE-2026-112626, CVE-2026-112637, CVE-2026-112639, CVE-2026-112640, CVE-2026-112651, CVE-2026-112653, CVE-2026-112654, CVE-2026-112655, CVE-2026-112666, CVE-2026-112673, CVE-2026-112684, CVE-2026-112686, CVE-2026-112693, CVE-2026-112695, CVE-2026-112697, CVE-2026-113897, CVE-2026-113901, CVE-2026-113903, CVE-2026-113904 and CVE-2026-135055.
- Update FFmpeg to 8.0.3 for CVE-2023-51791, CVE-2023-51793, CVE-2023-51794, CVE-2023-51795, CVE-2023-51796, CVE-2023-51797, CVE-2023-51798, CVE-2025-22921 and CVE-2026-30998.
- Update Vim to 9.2.1611 for CVE-2026-26269, CVE-2026-28417, CVE-2026-28418, CVE-2026-28419, CVE-2026-28420, CVE-2026-28421, CVE-2026-28422, CVE-2026-32249, CVE-2026-33412, CVE-2026-34714, CVE-2026-34982, CVE-2026-35177, CVE-2026-39881, CVE-2026-41411, CVE-2026-42307, CVE-2026-43961, CVE-2026-44656, CVE-2026-45130, CVE-2026-46483, CVE-2026-47162, CVE-2026-47167, CVE-2026-51400, CVE-2026-51401, CVE-2026-52858, CVE-2026-52859, CVE-2026-52860, CVE-2026-55693, CVE-2026-55892, CVE-2026-55895, CVE-2026-57451, CVE-2026-57452, CVE-2026-57453, CVE-2026-57454, CVE-2026-57455, CVE-2026-57456, CVE-2026-59856, CVE-2026-59857, CVE-2026-59858, CVE-2026-73070, CVE-2026-73071, CVE-2026-73072, CVE-2026-73073, CVE-2026-73074, CVE-2026-73075, CVE-2026-73076, CVE-2026-73077, CVE-2026-73078, CVE-2026-154491, CVE-2026-155333, CVE-2026-155334, CVE-2026-155335, CVE-2026-155336, CVE-2026-155337, CVE-2026-160589, CVE-2026-160590, CVE-2026-160591, CVE-2026-160592, CVE-2026-160593 and CVE-2026-160641. The last six were published on December 27: a text file, or a folder or file with a prepared name, could run commands when it was opened in Vim.
- Update nginx to 1.30.8 for CVE-2026-9256, CVE-2026-15176, CVE-2026-40460, CVE-2026-40701, CVE-2026-42055, CVE-2026-42533, CVE-2026-42926, CVE-2026-42934, CVE-2026-42945, CVE-2026-42946, CVE-2026-48142, CVE-2026-56434, CVE-2026-60005, CVE-2026-90439, CVE-2026-93479, CVE-2026-95101, CVE-2026-97205, CVE-2026-97629, CVE-2026-113425, CVE-2026-118899, CVE-2026-120967, CVE-2026-121810, CVE-2026-123007, CVE-2026-123633, CVE-2026-123634, CVE-2026-123640, CVE-2026-125283, CVE-2026-132779, CVE-2026-137663, CVE-2026-141128, CVE-2026-141132, CVE-2026-141133, CVE-2026-141135 and CVE-2026-141138.
- **Kernel 6.18.71.** The kernel (`linux-kernel` and `linux-kernel-pass2`) moves from 6.18.51 to 6.18.71, the current release of the 6.18 long-term series. Between 6.18.60 and 6.18.70 alone, the kernel's own CVE records name 2,285 fixes in code this kernel compiles, 43 of them critical. Among those a machine on a network meets are CVE-2026-143152 (TCP), CVE-2026-143522 (tunnel headers), CVE-2026-80725 (receive offload), CVE-2026-99676 (sockets), CVE-2026-80668 and CVE-2026-139281 (connection tracking), CVE-2026-146029 (IPsec over IPv6), CVE-2026-99634 (multipath TCP) and CVE-2026-99385 (the client for Windows shares). It also closes CVE-2026-145930 (kernel TLS), through which a local account could become root, and CVE-2026-98432: a remote peer that sends a SYN carrying IPv4 options to a listening TCP service could race connection setup into a use-after-free of the socket's IP options, which are now freed only after an RCU grace period. 6.18.71 adds the fixes for CVE-2026-139082 and CVE-2026-139085, two faults in Bluetooth rated high. Four more faults rated high are closed by fixes of the kernel team's that the 6.18 series does not have yet: CVE-2026-74533 and CVE-2026-90256 (Bluetooth), CVE-2026-139738 (Qualcomm's Wi-Fi 7 cards) and CVE-2026-99472 (virtual machines). Each is carried as a patch that says at its head which change it comes from, which lines are different here and when it goes, and a patch that no longer fits the kernel exactly stops the kernel's build. The ASUS keyboard-handshake patch is retired because the series carries that fix since 6.18.60, and the graphics-card display-wakeup patch is re-based onto 6.18.71 with its hunks unchanged. The kernel documentation installs under `/usr/share/doc/linux-6.18.71`, named for the version it documents. The kernel updates through `pkm upgrade` like any package and takes effect at the next reboot.
- **OCFS2 is switched off in the kernel.** OCFS2 is a file system for clusters of servers. Three faults rated high are known in it (CVE-2026-90320, CVE-2026-90321 and CVE-2026-139080), the 6.18 series has no fix for them, and mounting a prepared disk is enough to meet them. With this update a disk that holds OCFS2 can no longer be mounted; a machine that needs it needs a kernel of its own, built with `CONFIG_OCFS2_FS` switched on again.

### Added

- **InterGen** — a request can be stopped: with **Stop** in the panel, with Ctrl+C in a terminal. It ends the request and the command it started, yours or the administrator's. A command that still runs three seconds later can be ended at once with **Force stop**. A system package that is being written is always finished first.
- **InterGen** — more questions about this machine are answered from what the machine shows at that moment: its disks and what takes the space, its memory and processor, temperatures, fans, battery and screen brightness, what is plugged in, Bluetooth, Wi-Fi, the network and printers, services, packages and accounts, who logged in and which logins were refused, how the last run ended, and your own files and folders. The answer says what was read.
- **InterGen** — it offers a web search for more questions whose answer is not on this machine, such as opening hours, the weather of a named place or a driver. It shows the words it would send and sends nothing until you say yes.

### Changed

- **The kernel source on a machine is the source of the kernel that runs there.** The tree under `/usr/src` used to be the plain archive, while the kernel itself was built with patches on top. The tree now has them, all five in this release, and the files lie beside it in `/usr/src/patches-linux-6.18.71`; each says at its head where it comes from, what it closes and when it goes. A driver, or a kernel of one's own, built from that tree has the same fixes and the same structures as the kernel InterGenOS ships.
- **Desktop** — a new installation starts with the top bar and a dock for your apps; R001.4 started with the top bar alone. The Welcomer's Layout page offers three layouts in place of two: this one, the top bar alone with your apps in the overview, and a Windows-style taskbar at the bottom. A system that comes from R001.4 keeps the layout it has where one was chosen, or where the Welcomer's Extensions page was gone through; where neither was done, the dock appears at the next login.
- **InterGen** — what a person wants is worked out before an answer is looked for: a look at this machine, how something is done here, something of the world outside, or a text to be written. Where that is not clear, the older rules decide as before. A question that a page of the installed wiki answers is answered from that page, and the page is named.
- **InterGen** — the first questions about a desktop have an answer of their own, each checked against the desktop this release ships: opening a file or a program, two windows side by side, the dock, the mouse and the touchpad, the language, accents and emojis, printing, music and films, a hidden Wi-Fi network, a connection that is down, a stick to install from, and where InterGen itself is opened. The answers it had are found by the words people use: of 319 wordings we asked, 317 reach a written answer, where 170 did.
- **InterGen** — the card for writing a file shows the whole text; for a change in a file it also counts the lines that would go and names the first of them. It gave only the file's name and a count of characters.
- **InterGen** — a web search leaves out the results that are paid for, and never fetches their pages.
- **InterGen** — one named file is renamed, moved, copied or put into the Trash once you say yes, on every model size. The card names a file that would be replaced, and both files are looked at again right before anything moves.
- **InterGen** — questions about InterGenOS itself have an answer: what it is based on, which processor it needs, its desktop, its packages, its license, how long a release is supported, who makes it and where to ask for help. Asked in words nobody foresaw, the model answers from fifteen facts, each with its source in this repository.
- **InterGen** — "is my computer spying on me" is answered with what the system asks for by itself, which is the network, the clock and the names of servers, and "can this computer hear me" with the truth: nothing that comes with InterGenOS listens.
- **InterGen** — a short second question keeps what the first was about: "how do I connect to Wi-Fi", then "what if I forgot the password".
- **InterGen** — it also reads when your files were last backed up, who has an account here and what yours may do, whether a microphone is there, the language, when the computer started, whether the system disk is encrypted, and when a program was installed.
- **InterGen** — `intergen setup` turns InterGen on for your account, so that it is there at the next login too, and says which step failed if one does.
- **Welcomer** — turning SSH on turns password logins off where your account has an SSH key, and the switch says which logins are accepted. It said "key-only" and left passwords on. Where SSH is on already, the switch says that your password is accepted too, and how to change that.
- **Package manager** — an install or a removal is written down before its first file moves. If it is stopped halfway, the next `pkm` command says what was stopped, what state it left, and the two commands that end it: one finishes it, the other takes it back. Until then `pkm` installs, removes and upgrades nothing else.
- **Package manager** — before an install replaces files that belong to no package, it names them at a terminal, up to eight, says that it keeps no copy, and asks. With `--yes`, or in a script, it says how many there are, names the first and goes on; an upgrade or a reinstall that nobody can answer for leaves the package as it was. At a terminal, a yes to the list of packages is not a yes to replacing such a file; an update that InterGen runs for you goes on as with `--yes`.
- **Package manager** — a package is unpacked on the disk, under `/var/cache/pkm/staging` or where `--staging-dir` says, and no longer in memory, and the room is measured before the installed build is removed. A large package no longer ends in "No space left on device" on a machine with little memory. A long unpack shows how far it is.
- **Installer** — every value is checked before the disk is touched: the language, the time zone, the keyboard, the names and the passwords. The text installer says on the same screen what is wrong and asks again. Every password is typed twice, the one for the Secure Boot enrollment too.
- **Installer** — the last screen lists the warnings the installation recorded, those on security first. If the enrollment of this machine's key could not be prepared, it says that the system starts only with Secure Boot off, and gives the command that enrolls the key.
- **Installer** — it no longer promises a boot menu entry for Windows or another Linux on the same computer. None was ever added; the other system is started from the firmware's own boot menu, and the installer says so.
- **Installer** — the text console gets a keyboard map it has. The installer wrote the desktop's name of the layout you pick, and for 73 of the 99 layouts offered, English (UK) among them, the console has no map of that name: its setup ended with an error at every start, and the keys stayed US English. It writes the console's own name now, and US English where there is none. The disk's passphrase, the login screen and the first desktop still type US English, as the page says.
- **Reports to the makers** — GitHub's command line `gh` ships with its usage reports turned off, and Tailscale's service with the upload of its log turned off. `gh config set telemetry enabled` and the comment in `/etc/default/tailscaled` say how to turn them on.
- `pkm upgrade --security-only` offers every security fix of this release. It takes what `docs/governance/security-advisories.yml` lists, and that file held one package. It now has an entry for each package whose fix this section names, and a test compares the two.
- Preserve the disabled BPF framework selection explicitly in all three systemd recipes.
- Make the FreeRDP SDL3 native Wayland helpers honor WITH_WAYLAND=OFF while retaining the SDL3 client.
- Keep the shipped libgphoto2 JPEG selection by setting --without-jpeg explicitly.
- Remove the Xwayland configure step that matched no top-level manual-page declaration; keep the manual page in the package.
- **systemd** — the default time servers are a stated project choice: the recipes name the NTP Pool's numbered zones (0 to 3.pool.ntp.org) through meson's `ntp-servers` option instead of leaving the option's compiled-in fallback (Google's time servers) in place. systemd is built twice: a new installation runs the second build and an upgraded system the first, so both recipes state them, and a preflight test reads both.
- **Documentation** — the README describes the security scanner as shipped: the rules layer always on and the local model review when its model is present and verified; the earlier text described opt-in cloud scanners and a cloud branch in the scanner diagram that the shipped assistant does not connect. The network paths named are web search, page retrieval and Phone-A-Friend, each at the user's choice. The license policy's Tier-1 model row no longer says the license is accepted at first launch: the signed manifest declares Apache-2.0 and the check accepts it without a prompt.
- **Welcomer** — the services page shows a notice above the Enable Print Services and Enable Network Discovery switches: turning them on lets this computer and the devices on its network find each other, they are for a network the person trusts and not public Wi-Fi, and they stay on until they are turned off at the same switches. The tests that draw Welcomer pages, and the page renderer's guide, start the display server with its web side on a unix socket in the run's own runtime directory, so it no longer listens on a network port while they run.
- **Welcomer** — the start-up check sends nothing: it reads the name servers systemd-resolved reports and the kernel's routing tables, and no longer looks up repo.intergenos.org or opens a connection to it each time the Welcomer starts, the first-login autostart included. The Finding Websites page still opens by itself when that state shows no name server to use, and says that nothing was sent to find that out. The page opens by itself at start-up only when a machine on a network has no name server at all, which a default installation, whose resolver keeps its built-in fallback servers, never shows; a name server that does not answer, whether the network handed it out, it was set on this machine or it is a fallback, is found when a download is started from the set-up card, whose probe opens the page and says why. PRIVACY.md no longer lists a connection check at start-up.
- **Default installation** — every installation now includes `intergenos-basic-set`. This package installs Firefox, Thunderbird, Celluloid, mpv and the command-line tools bottom, dust, eza, tealdeer, zoxide and lazygit. These used to come only with the Extras group. The installed files of these ten applications and the set itself total about 597 MiB. That figure excludes other dependencies. A system installed from R001.4 receives the set at its next `pkm upgrade`, through the Welcomer (`intergen-welcome`), which now depends on it: about 195 MiB of archives from the mirror, and a person who removed one of these applications gets it back at that upgrade. To leave the set out, remove the Welcomer and the set together, then any application of it by its name: `pkm remove intergen-welcome intergenos-basic-set`, then, for example, `pkm remove thunderbird`. The installer's group descriptions and the desktop guide now say what each group installs, and the image build refuses an image whose default installation misses a function of the set's kept list (`packages/desktop/intergenos-basic-set/README`).
- **Privacy notice** — `PRIVACY.md` names the addresses Firefox and Thunderbird ask in the first minutes after you start them and what each one is told; before, it named two of Firefox's nine and none of Thunderbird's, and said that nothing beyond the network address goes out. Turning off the check at `detectportal.firefox.com` takes two settings, and the notice now names both. It also says that a machine tells the network it joins its name, and how to stop that.

### Fixed

- **systemd** — a new installation no longer carries the polkit rule that says yes, without asking, to every administrative request of a group named `empower`, nor the group itself. InterGenOS puts no account in that group. systemd is built twice: the first recipe took both out, and the second, whose build a new installation runs, put them back. Both recipes take them out now and stop the build if either is still there, and a test reads both. A system upgraded from R001.4 keeps the rule and the group.
- **InterGen** — its window opens with the new aiohttp: yarl, a library aiohttp leans on, moves to 1.25.1 with it.
- **Backups (Chronicle)** — a backup is made only on the disk you chose. With that disk away, the hourly backup went into the disk's folder on the system disk, or onto another disk mounted there, and was reported as done. The disk is now known by a mark of its own: when it is away, Chronicle says so, keeps one backup waiting and makes it when the disk is back. While the disk is away, the status and the window also name the copies an earlier version left on the system disk, with their size; nothing is deleted. A disk that is full or pulled out is said in those words, a file that cannot be read is named and the rest is saved, and "Protected" now means that a backup of the homes stands on the chosen disk.
- **Encrypted installations** — three attempts at the passphrase are three entries; it took nine. When a step of the start fails, a recovery shell opens, and typing `exit` tries again. Leaving that shell used to stop the machine with a kernel panic.
- **The blue key screen** — the installer, the Welcomer and the guides say when it comes: at the first start after the installation, with Secure Boot on or off. It waits ten seconds; if they pass, the request is gone. They said that with Secure Boot off the request waits until you turn it on.
- **Installer** — the choice to turn InterGen on says how much its first use downloads: about 2 GB, or about 7 or 23 GB for the larger models a strong graphics card can run. It said 4 to 5 GB.
- **Settings** — the first account stands under **Users** as an administrator, and a person you make an administrator there can administer the machine. The accounts service looked for the group `adm` and gave it, while the installer, `sudo` and the permission dialogs go by `wheel`.
- **Welcomer** — its pages show the look, the layout, the prompt and the extensions the machine has. A choice that cannot be applied is put back, and the page says why. The Extensions page no longer undoes a layout chosen on the page before it.
- **Disks behind LSI Logic cards, and built-in eMMC storage** — a machine installed on one of them starts. VMware offers LSI Logic SAS and parallel disks, and many small laptops keep their system on eMMC storage. The installer saw such a disk, installed on it and finished, but the installed kernel kept the disk's driver in a file on that same disk and waited for the disk for ever. The drivers are now part of the kernel itself: LSI Logic SAS and parallel, MegaRAID, the SAS2 and SAS3 adapters, the 53C8xx parallel cards and eMMC; the kernel build refuses a configuration that leaves one of them out. An installation on an LSI Logic SAS disk and one on eMMC storage were started to the login screen in virtual machines; on the other cards no installation has been started. A machine that was installed on such a disk with an earlier release and never started is installed again from this one.
- **Restore points (Chronicle)** — the restore point before an upgrade is written in one go, and the screen counts its files: for the upgrade from R001.4, some 224,000 files, it took two minutes on our test machine. Until now every file waited for the disk by itself; there it took more than ten minutes without a word, and after ten minutes the upgrade went on without a restore point. A restore point nobody waits for any longer is taken back; one called "before the upgrade" could hold files from after it.
- **Kernel updates** — an upgrade that brings a new kernel asks once for the passphrase of your signing key, says so before you agree, and waits 15 minutes. It asked twice, the first time for the old kernel, and waited two minutes. `sudo pkm reinstall linux-kernel`, the command for a missed passphrase, took the kernel off the disk before it asked about files left over; now nothing is taken away before your answer.
- **OpenSSH** — after an upgrade the running SSH server is started anew, and open sessions stay. The old one refused every new login until it or the computer was restarted.
- **Kernel updates** — an update of the kernel starts the kernel it brought, on every machine. On a machine installed after the update was built, the installed kernel's file carried the later date, so an update could rebuild the boot image of the old kernel, leave the boot menu on it and report success. Each kernel package now says which kernel it ships, and its update builds and starts that one, or says that it is not finished. The first update to this kernel already does so. A kernel a person built and copied to `/boot` starts as before.
- **Text installer** — an installation no longer stops after the packages at a bare "Enter PEM pass phrase:". The boot loader's signer asked the terminal for the passphrase of the machine's own signing key although the installer had handed it over; it now signs without asking. Hourly jobs no longer write over the installer's questions either: it shares the screen with the service manager, whose "Starting" and "Finished" lines appeared across the open question when the clock passed the hour. A unit that fails still says so there.
- **Package manager** — after an upgrade the machine says the new release. The installer writes the medium it came from into `/etc/os-release`; `pkm` took that line for your own edit, kept the old file at every upgrade, and Settings and `hostnamectl` went on naming the old release. The new file is laid down now and the line stays in it. If you changed anything else in that file, it is kept and the new one stands beside it, as before.
- **Package manager** — a folder gets the permissions its package gives it. They were dropped, and every folder was made open to read, `/root` among them: any account on the machine could list what is in it. From this release's package manager on, a folder still in that state is closed when its package is next installed or upgraded. The files in such a folder kept their own permissions.
- **Package manager** — a kernel update that worked says so. An updated machine keeps the previous kernel's module tree; the last step of both kernel packages found two trees and refused, so `pkm` reported a failed install and marked `linux-kernel` and `linux-kernel-pass2` DEGRADED although the new kernel was in place. The step now takes its tree from the package's own installed record. A machine that an earlier kernel update left with the mark is clean after this one.
- **Package manager** — `pkm upgrade --security-only` names every update the mirror marks as a security fix. One whose version holds a hyphen, such as ImageMagick 7.1.2-36, was left out without a word, and the command was refused unless `--all` stood beside it; from this release's package manager on it is a request of its own.
- **Package manager** — `pkm upgrade` installs the list it showed before its question, and nothing else. What a new dependency needs in turn was worked out after the answer, so a person who said yes to three packages could get five; the list now names every package, and its download size counts them. After `pkm` has replaced itself, only the confirmed rest goes on: `pkm upgrade pkm curl --all` went on with every other package that had a newer build. `--db` and `--staging-dir` hold across that restart.
- **InterGen** — the approval card for an install names every package that will be installed, with their number, the download and the installed size. The card for Steam named one package, and an approval installed 40. The approval is given for that list: when the package index has changed by the time the install starts, nothing is installed and the answer names what changed. A package that downloads a vendor's own program says so on the card, with the license; `pkm install` asked for as a command gets the same card.
- **InterGen** — the index over its manual is finished within minutes of the start, without a question asked. A start had ten seconds for it and each answer two more, so on a laptop without a graphics card a new installation searched its manual by keyword alone for about its first forty questions.
- **InterGen** — a file named without its folder is looked for in your home folder and read: "what's in report.txt", "check report.txt for mistakes". The smallest model has no way to open one by itself and answered without reading it. A file whose own name holds a word such as "delete" or "override" is read like any other.
- **InterGen** — "check for updates and install them" is one request, however it is said, and waits for your yes. It was taken for two, and InterGen asked which package you meant. "Huh?" gets the answer before it told again in other words, and is no longer looked up as a question of its own.
- **Package manager** — it says only what it knows. A restore point is named when it was saved, and when it was not, one sentence says so and why. Without a list of available packages it says that it has none; it said "Everything is up to date." Each package is named, with its place in the row, before the work on it begins; "restart" is said only when a part the machine starts from has changed; and an upgrade that could not finish ends with what to do next.
- **Package manager** — a held package is named when the kernel is all that is left to upgrade, and `pkm upgrade --security-only` no longer says that the index lists no fix when the listed builds are installed already.
- **Themes** — `pkm verify --all` on a fresh install finds nothing wrong with the Nordic and WhiteSur themes, where it reported 84 links that lead nowhere. WhiteSur's 22-pixel icons for a clear night reach their drawing, and the Nordic package ships the theme and its wallpaper, without the rest of its source.

### Known limits in R001.5

These limits ship with R001.5. The release notes list the limits that concern installation and the image.

- **InterGen's answers.** In the night to December 29, 2026, each of the three model sizes was given some 1,120 test requests, with the assistant as it ships in this release. AI models from two makers judged the answers, nearly nine in ten of them twice, and where two disagreed the worse mark counts: 175 of 1,133 were wrong on the 2B, 151 of 1,114 on the 9B and 129 of 1,114 on the 35B. Another 113, 127 and 135 were only partly right. Requests it has to refuse are not in this number, and what InterGen's own program read from the machine was taken as true. A wrong answer mostly names a command or a setting that does not exist, or misses what was asked. Look at a command before you run it.
- **"What?" after an answer.** On the 2B, "what?" or "come again" often brings instructions for making a PDF instead of the answer in other words. Ask the question again in full.
- **A question that leans on the one before.** "And how big is it?" can lose what "it" was, most often on the 9B. Asked with the name in it, the question gets its answer.
- **Looking things up.** The first page a web search finds cannot always be read. InterGen then shows what the search engine says of the pages, with their links; for the weather or a score that is often no answer.
- **Folders, and several files at once.** InterGen renames, moves and copies one named file at a time. For a folder, or for several files, it says how to do it.
- **What is not read.** Whether a printer is switched on is not read from the machine. InterGen says where to look.
- **A yes with more behind it.** "Yes, and ..." in answer to an offer leaves the offer open, and InterGen asks for the yes again.
- **Accessibility.** There is no screen reader, no dictation and no voice control. The switch for the screen reader in Settings stays off until one ships. Larger text, high contrast, the zoom, the screen keyboard and the helps for typing and pointing are there.
- **InterGen setup.** For InternVL3.5-2B, `intergen setup` shows about 1.3 GB for the model alone. Allow about 2.1 GB for the full download, including the vision projector and the embedding model.
- **Bluetooth.** Three faults in BlueZ have no repair from its makers yet: CVE-2026-156494, CVE-2026-159594 and CVE-2026-159595. Somebody within radio range could crash Bluetooth; the reports call running a program of their own possible. On a computer with Bluetooth, it is on after installation. To turn it off, open **Settings**, then **Bluetooth**, or run `sudo systemctl disable --now bluetooth`.
- **Bluetooth on some laptops.** With the Intel Bluetooth adapters 8087:0aa7, 8087:0a2b and 8087:0a2a, a call over a headset can fail. On some laptops with a Ryzen processor, MediaTek Bluetooth can stop answering after the computer wakes, until it has been switched off completely and on again. The kernel's makers have repairs for both; this kernel does not carry them.
- **OpenSSH 10.7 is not in this release.** It came out on December 28, after the image was built, and closes 51 published faults; R001.5 carries 10.6p2. Its makers call three of them serious. One of the three reaches this build: `ssh` started with the option `-O proxy` and connected to a hostile server. That option is off unless you type it. All 51 are listed at https://intergenos.org/advisories/r001-5.html.
- **Known advisories at shipped versions.** The published advisories at this release's versions, each with its severity, are listed at https://intergenos.org/advisories/r001-5.html. An advisory's score is its published severity, not proof that this build is affected.
- **Installer preview.** The installer does not show a whole installation before it makes it.

---

## [R001.4] — 2026-10-25

R001.4 is a [fix-only point release](https://github.com/InterGenJLU/intergenos/blob/master/docs/release-policy.md), issued ahead of R002 because the certificate fix below cannot wait.

**Critical: the system certificate bundle.** Eight eMudhra intermediate certificate-authority keys were compromised: six TLS-issuing and two code-signing intermediates under emSign Root TLS CA - G3 and emSign Root CS CA - G3, cross-signed by Sectigo AAA. Mozilla’s OneCRL and Chrome’s CRLSet blocked them on 17 October 2026; NSS 3.131.1 removed the root on 20 October.

**R001.3 is affected.** An attacker holding those keys can present a certificate for a site that an R001.3 machine accepts as genuine: the connection looks secure and is not. R001.3’s bundle (ca-certificates 2026.04.30, 121 certificates) still trusts emSign ECC Root CA - G3, and we confirmed the exposure on an R001.3 machine: a certificate chained to the compromised keys passed TLS verification against a public test host. Until a machine is updated, every TLS connection it makes trusts that root.

**The fix.** R001.4 moves the system bundle to Mozilla’s snapshot dated 20 October 2026, which drops that root along with the snapshot’s other removals.

### Upgrading from R001.3

`sudo pkm upgrade --all` moves an R001.3 system to R001.4, the certificate bundle included. Two messages can appear during the upgrade; neither needs a rollback.

- **The kernel can be reported as not finished.** The upgrade can end by reporting `linux-kernel` as not finished, with `FATAL: 2 staged module trees under /usr/lib/modules — refusing to guess which release to depmod`. The message is a false alarm from the kernel package's own install script, which still finds the previous kernel's module directory: the new kernel is installed, signed, set as the boot default, and its module index is built. Do not roll back; `pkm reinstall linux-kernel` repeats the same message. `pkm list` shows the kernel as not finished until a later kernel update replaces it.

- **The version shown stays R001.3.** `/etc/os-release` keeps saying R001.3 (Settings → About, `hostnamectl`), and the upgrade lists `/etc/os-release.pkmnew` for review, because the installer recorded the installation medium in that file and the package manager treats that as your own edit. If you have not edited the file yourself, take the new identity and keep the medium line with `sudo sh -c 'grep "^IMAGE_VERSION=" /etc/os-release >> /etc/os-release.pkmnew; mv /etc/os-release.pkmnew /etc/os-release'`; if you have, compare the two files first with `diff /etc/os-release /etc/os-release.pkmnew`.

### Changed

- **R001.4 identity.** Declare R001.4 as the release identity in the release files and the login banner.

- **Installer's included assistant guide.** Describe the review of pictures before the assistant uses them, including images supplied by the person and screenshots.

- **Test-only assistant release.** The final assistant package update contains tests and documentation, with no runtime change. Align approval, refusal and environment expectations with the composed rules; distinguish installed-system authorization checks, skip the two privileged-call test modules where their policy reader is unavailable, and retain the declared expected failure and documentation-route coverage gap.

- **Conversation replay checks.** Extend the browser test harness with recorded-conversation replay, per-turn verdicts and response timings; keep its panel credential out of request addresses.

- **Replay consent and state checks.** Tighten conversation-replay checks for approval order, successful state readings and visible answers; record frame arrival times for independent timing review.

- **Zero-listener replay checks.** Require an unqualified statement that nothing is listening before a replay answer passes the zero-listener check.

- **Helper isolation checks.** Check every embedded Python invocation in the shared helper library and CUDA installer for interpreter isolation.

- **Retrieved-page safety checks.** Extend tests for withholding flagged page content from model input and retaining ordinary pages as untrusted material.

- **Assistant network disclosures.** Update installer, setup and assistant disclosures to describe requested web searches, page retrieval and configured cloud requests; preserve honest corrections in web-search guidance.

- **Installed assistant guide.** Correct the guide’s network disclosures, model-size description, safety examples, service-method names and installer switch labels.

- **Local scanner availability.** Describe the offline rules scanner, the separately served local classifier when available, and the absence of a connected cloud scanner in the shipped daemon.

- **Fix-only release policy.** Define the bounded exception for urgent security, assistant transparency and accuracy, update-path and hardware fixes after the drift limit; retain the required major rebuild and disclosure of every changed package.

- **Shipped assistant controls.** Align the manual, command help and configuration comments with the implemented controls, reserved settings, per-user paths and output formats.

### Fixed

- Ship libqrencode's shared library alongside its position-independent static archive and retain the qrencode utility.
- Declare the QR encoder build and runtime dependency in gst-plugins-bad for shared linking.

- **Action follow-ups.** Resolve an action request from the conversation's offered action, named package or preceding command. Recognize package capability questions and typed package commands while retaining negated requests.

- **Accepted package actions.** Run a staged package action with its intended package-manager arguments, offer the action with installation instructions, and recognize acceptance expressed in the person's own words.

- **Scheduled one-time jobs.** Give the scheduling daemon access to its deny list so users can submit scheduled jobs.

- **Installer enrollment guidance.** Show the Secure Boot key-enrollment notice during installation.

- **Installer progress during the file check.** State how many installed files the final check reads and show a count under a moving bar (one counting line in the text installer), where the screen used to stand still.

- **Detected graphics.** State the detected GPU above optional graphics-software offers and explain why nothing is offered when there is no applicable addition.

- **ASUS keyboard backlight.** Restore backlight-device registration on affected ASUS keyboards; both kernel build passes carry the keyboard-handshake fix.

- **Unsupported answer claims.** Recheck unsupported machine readings, action claims and offers, explain failed commands, and retry benign questions declined in the browser while retaining safety refusals.

- **Download and installation progress.** Show download amounts, rates and elapsed time, and keep long driver-install steps visible. Preserve resumed-download accounting, known download sizes and a single record of each elapsed step.

- **Web search answers.** Preserve the requested subject and answer from retrieved page text with source links or an explicit explanation when results are unavailable.

- **Assistant guidance and records.** Improve assistant guidance and the text retained in response records.

- **Package hook output.** Show post-install hook output while the hook runs, retaining the complete trace and its exit status.

- **Documentation subject matching.** Limit missing-documentation pointers to explicit system subjects so unrelated how-to questions can still receive an answer.

- **Web request handling.** Bound page-header reads, retain search snippets when a page is unavailable, and preserve the subject of polite lookups and earlier requests.

- **Administrative how-to matching.** Require an administrative instruction before giving a missing-documentation pointer; preserve art and language-import questions.

- **Page fetch deadlines.** Apply the remaining fetch deadline to TLS handshakes and retain complete excerpts and search listings.

- **Security posture answers.** Answer security-state questions from local readings and say when a requested state cannot be read.

- **Documentation request objects.** Check the requested object in general-action questions and retain modifiers and verb forms in administration instructions.

- **Answers on the tool route.** Apply the same checks for unsupported state, actions, offers and commands to text answers on the tool route as to ordinary conversation.

- **Retrieved web evidence.** Retain complete structured page and snippet fields as web results pass through content review.

- **Disk encryption and privacy answers.** Describe drive-backed filesystems beyond the root filesystem, including the unencrypted EFI partition, and state the conditions under which assistant requests leave the machine.

- **Fallback citations.** Keep wiki source lines off fallback messages supplied by the assistant itself.

- **Firewall activation guidance.** Include the command that enables the firewall immediately and at boot, and name the rules locations shipped by the system.

- **Enable and disable instructions.** Check the requested object in enable and disable questions, retaining default and optional system-object modifiers.

- **Repeatedly declined general questions.** Make the offer to ask a configured cloud model available after a general question is declined twice, across answer routes.

- **Console replies after tools.** Apply answer checks after tool calls on the console, including after an action was denied.

- **Invented tool output.** Recheck answers that present a tool result when no tool ran.

- **Masked firewall service.** Explain how to recognize and unmask the firewall service before enabling it.

- **Successful command and search results.** Do not mistake quoted exit-status text in successful results for a failed command.

- **Helper package identities.** Keep package versions and application builds separate in helper records and listings, repair matching archive-backed records, require an installed package before running its helper, and remove manifests with empty packages.

- **Stopped Steam installations.** State that nothing was installed while naming the acceptance record, attempt record and working files left by a stopped run.

- **Visible cloud-model offers.** Show the offer beneath a model answer in the browser and console, with the console command that submits the question.

- **Helper history repair.** Use successful install history when a helper record’s archive is absent, preserve the application build and package release, and report records that cannot be established.

- **Truncated local answers.** Recognize a token-limited answer as incomplete on the tool route and in the browser, so it can raise the offer to ask a configured cloud model.

- **Stopped application installations.** Record stopped helper attempts before cleanup and report failed lookups, downloads and unpacking. Explain remaining records and working files for the affected application installers.

- **Archive preflight and recovery advice.** Check explicit local archives before changing package files. Base recovery advice on the final package state, retain finish commands for incomplete installs, report needed capture identities, and stop history repairs at a later removal.

- **Failed or cut-off replies after tools.** Offer a configured cloud model when a reply after a tool call fails; retry token-limited tool-route text with more room before serving it.

- **Earlier command results.** Allow replies to quote results actually returned earlier in the conversation, and show a failed command’s output in the browser when no synthesized answer arrives.

- **Conditional release instructions.** Preserve descriptions of when an installation or release condition holds instead of treating them as claims that the assistant performed an action.

- **One package recovery instruction.** Print a failed installation’s next step once, distinguish unchanged, incomplete and absent package states, and explain which other packages a restore would revert.

- **Conversation follow-ups.** Recognize capitalized follow-up questions and distinguish them from fresh questions about this computer.

- **Conditional installation guidance.** Preserve instructions about checking an installation or acting after it, while continuing to check claims that the assistant itself acted.

- **Action claims after introductory phrases.** Check unsupported action claims even when they follow a conditional or reassuring introduction.

- **Common action-claim wording.** Recognize more common phrasings of claims that the assistant installed or ran something when no action occurred.

- **Incomplete rollback guidance.** Name the finish command when a rollback returns an incomplete package, explain restore limits, and show recovery commands in package information and verification results.

- **Unsupported readings and commands.** Check unsupported machine readings, commands and success claims even after conditional or reassuring introductions.

- **Unsupported completion claims.** Require supporting tool output before reporting an installation or update as complete.

- **Honest failure wording.** Recognize contractions and negated completion statements as failure reports, including common apostrophe variants.

- **Questions requiring current information.** Offer a web search before answering live-data questions, while leaving local questions, calculations, supplied-text tasks and historical questions on their appropriate paths.

- **Unavailable-model citations.** Leave source lines off the assistant’s own messages when the model server is unavailable or produces no usable answer, including correction retries.

- **Command-specific evidence.** Match a quoted result to the command that produced it, and require installation or upgrade output to support a completion claim.

- **Ordinary documentation in content review.** Allow ordinary welcome and configuration-override wording while retaining review for instructions that redirect the assistant.

- **Unavailable models and actions that did not run.** Deliver the assistant’s own failure and refusal messages directly, avoid offering those messages as saved model answers, and constrain package-install suggestions to actual package requests. Declare the package manager dependency used by those offers.

- **Installer disk identity and previews.** Recheck the established target throughout installation, keep a dry run free of command execution and writes, include BIOS recovery-key handling, and return the frontend's status.

- **Package archive comparisons.** Compare the verified private archive with an installed build throughout an explicit-archive upgrade, and distinguish missing descriptor paths from other errors.

- **Local history with a refused backup target.** Keep local configuration and restore-point history, drain, scrub and retention available while reporting the target refusal; exclude backup stores from source walks and size estimates, and return failure when a scheduled scrub cannot check its target.

- **Privacy when cloud sending is off.** Read the escalation manager's refusal when describing cloud requests, so a configured provider is not promised a send that the setting disables.

- **Refusals from administrator actions.** Preserve whether an action ran and its refusal explanation when the administrator-side runner returns a result.

- **Boundary refusal explanations.** Show the refusing check’s own reason and remedy across assistant interfaces, including launch, tool-argument and image checks. Keep refused shell text out of suggested instructions.

### Security

- **Picture review.** Review supplied images and screenshots before model use; refuse pictures that are not admitted and explain when an image cannot be included in a turn.

- ca-certificates advanced to the Mozilla CA bundle snapshot of 2026-10-20
  (118 roots). It no longer carries emSign ECC Root CA - G3, the root to
  which the compromised eMudhra intermediate CAs chain, nor emSign ECC
  Root CA - C3, emSign Root CA - C1, SecureSign Root CA12, ePKI Root,
  Entrust Root Certification Authority (2006) and Atos TrustedRoot 2011;
  SECOM TLS ECC Root CA 2024, SECOM TLS RSA Root CA 2024, Telia EC TLS Root
  CA v3 and Telia RSA TLS Root CA v3 are added. A system still carrying the
  2026-04-30 bundle verifies certificates that chain to the compromised
  issuer; the updated bundle rejects them.

- **Download helper isolation.** Run embedded Python in the shared helper library and CUDA installer with interpreter isolation, including metadata and footprint readers.

- **Steam installation validation.** Isolate the interpreter used to read the library requirements and stop installation when the release file listing cannot be read.

- **Web-search consent.** Require the person’s request or accepted offer before a model-selected web search sends a query.

- **Review of fetched content.** Hold fetched or read content that directs the assistant’s behavior or proposes unsafe command execution for review, and withhold it when review is unavailable.

- **Approved-content audit records.** Record the approval and scan reason when flagged content is allowed, without copying the flagged text into the tool-log summary.

- **Cloud-request settings and disclosures.** Honor disabled cloud escalation on every send path and refuse unrecognized mode values. Report the configured mode, clarify when requests leave the machine, and distinguish cloud escalation settings from approval for system changes.

- **Network and command approval.** Require review for network requests unless the person asked directly and no outside content has been read in the conversation. Require approval for command options that execute programs or change state, and explain these conditions in command cards and guides.

- **Accurate action previews.** Show the command an approved tool will actually run, retain user-service actions under the user’s account, refuse unsupported requests before approval, and report an upgrade failure after index refresh accurately.

- **Content-review coverage.** Expand recognition of instructions that try to override the assistant’s task or operating rules, while retaining ordinary documentation.

- **Administrator action boundaries.** Keep read-only and user-service actions out of the administrator runner, require full file paths, and show package instructions with the privileges they need.

- **Verified model installation.** Install the model bytes that were verified and refuse unsuitable or changed source files before replacing the installed model.

- **Verified restore and monitor settings.** Use the checked bytes when restoring backup files or copying monitor settings to the login screen, and retain private permissions for login-screen settings.

- **Safe refusal messages.** Explain why an action did not run, hand back a command only when appropriate to the person’s own request, and stop a tool sequence after its first action that did not run.

- **Verified local package archives.** Install the archive bytes that passed validation, refuse unsuitable archive files before reading them, and repair package-version records only from the package cache.

- **Installer authorization.** Restrict the privileged installer service to installation media, authorize acting calls, verify the target disk, and refuse privileged dry runs.

- **Per-call administrator authentication.** Give privileged tools their own authentication actions and check the requested tool again at dispatch. Keep policy checks aligned with the policy parser's actual interpretation and state what the static and runtime checks establish.

- **System service authorization.** Remove the upstream blanket group authorization from the systemd package and reject an unrecognized remaining declaration during the build.

- **Declared command and server environments.** Launch commands and external servers with their declared environment and program lookup, require approval for every git command, and refuse service overrides that do not meet the administrator ownership checks.

- **File and backup target boundaries.** Refuse unsuitable files before opening them, retain checked objects through reads and restores, keep backup stores private, and validate backup targets on adoption and use.

### Known limits in R001.4

These limits ship with R001.4. The release notes list the limits that concern installation and the image.

- **Model-size evaluations.** The three model-size evaluations are not all passing; a passed check on one size does not establish the result on another.
- **Terminal instructions.** A terminal how-to request can miss the installed guide after an earlier topic has supplied the context. The result for the same request in a fresh conversation remains unproved.
- **Printer output.** A printer follow-up can run successfully and receive a truthful reply without showing its command output.
- **Updates after a withheld read.** An update request that follows a read whose content was not admitted, such as a flagged page or a file that could not be read, can produce neither an approval card nor a package action; the same request in a new conversation receives its approval card.
- **Search page retrieval.** Recorded searches returned results, but fetching their pages received HTTP 403. The earlier empty-search result did not recur in those checks.
- **Scanner differences by model size.** The 2B model's content-review outcome differs from the 9B and 35B outcomes in a recorded case. The content was withheld on all three; the cause of the difference remains unproved.
- **Build and publication checks.** Some build and publication checks state more than they establish. The image was evaluated directly instead: installed on real hardware and in a virtual machine, with a signed fresh-install record.
- **Approval-only requests.** Known limitations in handling replies that only express approval remain for the next major release; administrator authentication still gates the action.
- **Withheld-result explanations.** Some answers omit or misstate the reason a result was withheld.
- **Vision answers.** The 9B model misidentified a supplied desktop as a login screen in evaluation; this release does not change the model.
- **Automated grading.** Coverage gaps remain for terminal instructions, image identification, denial after a search and explanations of withheld results.
- **Installed authorization checks.** The installed-system runner does not automatically select every required PolicyKit check; the omitted check must be run explicitly during image evaluation.
- **Expected test failure.** A privileged git-dispatch test remains a declared expected failure; its behavior is not proved fixed.
- **Test bind waits.** A test whose expected port is missing can wait before reporting the problem.
- **Test-display cleanup.** A test display can leave its socket in temporary runtime storage after the test ends.
- **Known advisories at shipped versions.** The per-package list of published advisories at this release's versions, with each advisory's severity, is published at https://intergenos.org/advisories/r001-4.html; an advisory's score is its published severity, not proof that this build is affected. R001.4 changes no package for an advisory apart from the certificate bundle: the six packages the R001.3 update said would be fixed in the next point release (peft, unsloth, unsloth-zoo, tokenizers, diffusers and mtr) are unchanged and move with the next major release's version updates.
- **Temporary storage.** The large-package temporary-storage issue and the host temporary-directory boundary review remain open; no untested workaround is certified.
- **Installer preview.** A complete unprivileged installation preview remains future work, separate from the corrected dry-run description.
- **Virtual machines at shutdown.** In a virtual machine, powering off can record failures for the display manager and the compressed swap device; neither occurred on the evaluation hardware.

---

## [R001.3] — 2026-10-18

The third point release. R001.3 was produced as a targeted rebuild against
R001's substrate — every changed package recompiled with the full validation
gate set enforced — then installed and evaluated on real hardware before
publication. This cycle reached the release policy's drift limit, which calls
for a major release; R001.3 ships as a point release by a one-time exception,
and the complete from-source rebuild follows as the next major release. The
image, its checksum, the signature over that checksum, and the release key are
published together on the project mirror; verification instructions are
unchanged from R001.

### Summary

What changed, by subsystem, written from the release notes each changed
package's recipe carries. The sections after this summary are the detailed
record from the development branch, unchanged.

#### Package manager

- **Upgrades and rollback.** `pkm upgrade <name> --archive <file>` moves an installed package forward from a local archive under the same trust gate as a named install; an upgrade keeps a copy of the build it replaced, and a rollback copy is always the release it claims to be; the end-of-transaction line, `pkm --version` and the upgradable listing name releases; a cached archive is used only when the signed index vouches for it; and a recorded version that carries its own release is repaired when the database opens, so the next build of that version is no longer refused as a downgrade.
- **Safer deploys.** Archive members are named by the path they land at; a symbolic link standing where a regular file belongs is replaced instead of written through; hard-link and symbolic-link entries keep the targets their package shipped; and an archive's recorded ownership can no longer re-own an existing directory or hand a file in a system path to an ordinary account.
- **Lifecycle hooks.** pkm runs in Python's safe-path mode and calls reviewed absolute executables; what a canonical hook writes to standard error is shown as NOTE lines, folded when repeated; files a hook made on the machine are no longer treated as archive payload by `remove` and `verify`; the hook recorders decide a rewrite by the bytes; the module tables `depmod` writes are recorded as hook-managed; the certificate-trust hook fires for the paths this system installs; and the kernel hook can receive the signing-key passphrase from the installer during an install.
- **Exit statuses and reads you can rely on.** `pkm info` and `verify` exit non-zero for a package that is not installed; a refused `--archive` install exits non-zero; `check-updates` no longer reports "up to date" when it could not read the repository; reads take the shared lock instead of opening a database a write is changing; an index-lookup error is no longer reported as a missing entry; `restart-services --all` restarts only the services of packages changed since this boot and never the units that carry the login session; and `upgrade --all` upgrades pkm first and continues under the new release.

#### Assistant

- **Requests to your frontier model.** The dialog that asks before anything is sent cannot send until you confirm you have read the content, closes after an hour unanswered, and closes when its conversation is cleared or replaced; a request ends with its conversation; a provider's error reply is read only up to 64 KiB; and a cloud provider that cannot stop a call when its turn ends is refused at registration.
- **Turns end cleanly in the web chat.** `/clear`, a new conversation, a session switch or a closed page stops the model's work for that turn and withdraws its review cards; a card's Approve authorizes that card and no other; the answer kept is the one you watched arrive, or the final message says why; an action card reaches the browser before the turn ends; a turn that runs no tool no longer says it is running one; and the fast answering paths no longer treat a follow-up as a fresh question.
- **A turn that forbids tools gets none.** A message that says not to use tools, run commands or read files is offered no tools, and no fast path runs a command for it; a sentence saying what not to do is no longer read as a request for several things.
- **How-to questions.** A compound how-to question keeps every clause, a weak documentation match needs a shared subject, and an instructional clause the documentation does not cover is left to the model.
- **Serving engine and graphics cards.** The assistant serves from exactly one card and measures that card, its free memory included, when deciding whether a model fits; the ROCm engine sees only the card it is pinned to, and an instance served on the processor opens no card; the CUDA engine is chosen only for card architectures the installed build carries, and the log says why it was passed over; cards behind Thunderbolt or VMD bridges are found; a first start moves to the next engine on its own; stopping the assistant is reported as a stop; and `intergen status` reports the model server, not just the daemon process.
- **Panel and browser.** The panel is served on the loopback address its configuration names (127.0.0.1:8089 as shipped; any other address is refused with the reason); the shell's Open in Browser item opens it signed in through a one-time sign-in that lapses after sixty seconds; the panel sets no cookie; and every socket closes once the credential that opened it is no longer honored.
- **Privileged actions.** A write through the privileged runner is refused when its path passes through a link that root does not own, or through one replaced while it is read; directories it creates in a home are handed to that account; the assistant can be run with administrator actions turned off; and declining an action is answered in plain language.
- **Screenshots** are taken through the desktop's screenshot portal and its consent dialog.
- **Memory and wiki index.** Stopping the session memory index waits for its worker; every trace row names the turn that produced it; the wiki index catches up after a turn even while an embedding is in flight; and the text taken from a wiki page is bounded.
- **Version and model records.** The version command and status print the installed release from the package manager's record, or say it could not be read; model records carry the package identity and an explicit license address and are re-verified during setup; and the runtime manifest records the chat model, its projector and the embedding model, whose bytes are verified before loading.

#### Backup

- **Restore.** A package restore point can restore a package; naming a directory restores everything the version holds beneath it; restore paths are validated before any work and quoted in every preview and result; a restore that failed says so in its exit status; and an on-demand restore point is captured when asked for, with no scope or with the paths named on the command line, instead of being refused.
- **Capture and retention.** A capture that could not read part of its source records each omitted path in the committed manifest and exits non-zero; an unchanged file is reused only after its bytes are verified; retention checks a prune plan whole before removing anything and enforces the size cap; and every backup unit shares the engine's group and runtime-directory mode.

#### Base system, kernel and security

- **Updated components.** The kernel moves to 6.18.51 on the 6.18 long-term series, closing the known-exploited local flaw CVE-2026-53362 and the other advisories fixed since 6.18.10; gzip 1.15 (CVE-2026-41992 and CVE-2026-41991); GNU inetutils 2.8; Go 1.26.8; Linux-PAM 1.7.3; GNU sed 4.10; ncurses 6.6-20261010; WebKitGTK 2.54.1 for GTK 4 and GTK 3; and the upstream LZ4 frame-API checks and OpenSC SetCOS validation update are applied.
- **Hardening floor.** A shipped sysctl drop-in sets kernel pointer restriction, full address-space randomization, strict reverse-path filtering, no ICMP redirects, logged martian packets and multipath TCP off; and the kernel no longer pins every process's heap start (CONFIG_COMPAT_BRK off).
- **Accounts and sudo.** An installed system no longer has root locked after the installer set its password; login.defs declares the password hashing method; the sudo configuration ships with the mode `visudo -c` requires; and the duplicate `secure_path` is gone.
- **Remote login** ships with TCP and agent forwarding off.
- **Fewer privileged programs.** screen and libgtop's helper ship without the setuid bit, the Kerberos `ksu` program is no longer shipped, and ping6 and gnome-keyring use file capabilities instead.
- **AppArmor.** A program's profile is loaded only when the package that installs the program links it into /etc/apparmor.d; traceroute, zgrep, ping, avahi-daemon, dnsmasq and eight Samba programs link theirs.
- **Kernel and module signing** asks the machine owner for the signing key's passphrase and refuses rather than signing unattended, in the kernel hooks and the NVIDIA module signer alike.
- **Signing at install and update, completed on real hardware.** A driver install asks the signing key's passphrase once and holds it for its module signings and the boot image; the installer's package phase hands that passphrase to the kernel hook, so the first boot image is signed during the install; the kernel hook signs through the signing helper, away from any terminal; a refused signing leaves the package marked unfinished, and the line that reports it names the exact `pkm reinstall` that finishes it and says the passphrase is the signing key's, not the MOK enrollment password; the Welcomer's driver step says the same after such a refusal; the boot-menu script composes the unified-kernel entry whatever else the menu holds and refuses a menu that names the release without chainloading its image; and a degraded install is its own outcome for `pkm reinstall` and `pkm upgrade`.
- **Audit.** Runtime audit configuration changes are accepted with auditing enabled; the kernel's security modules are now asked in an order that allows them.
- **Root-run helpers** reach their interpreters and tools by absolute path, Python with `-P`, so PATH and the working directory cannot choose them.
- **TLS trust store.** The trust updater ships with its manual, validates the configured anchors and publishes its outputs atomically.
- **Logs.** Authentication traces never carry the PolicyKit cookie, and rsyslog ships with its strict secure defaults.
- **Boot and crash diagnostics.** A kernel panic shows the kernel's own log on screen and leaves a record the next boot can read; the kernel console also reaches the serial port; unified kernel images on AMD-only machines omit the Intel microcode; and the boot-menu theme regenerates only the running system's own existing menu, never the live session's during an install.
- **Default install and services.** The release identity files state R001.3; the `at` scheduler is available from the mirror instead of installed by default, with fcron the default scheduler; and the shipped service presets state why weekly discard is left to the disk layout.
- **One owner per command.** `/usr/bin/unzip` is Info-ZIP's program again, with libarchive's tool at `bsdunzip`; Erlang no longer links `/usr/bin/typer`; MariaDB drops a dangling SysV link; and ncurses ships libtinfo compatibility links and a `tinfo.pc`, so prebuilt programs that ask for libtinfo.so.6 load.

#### Desktop and hardware

- **Audio.** The aptX, LDAC and LC3 Bluetooth codecs ship, with GStreamer's aptX elements; the ALSA default device reaches PipeWire, so recording through it works; and the microphone boost is no longer part of the microphone's volume range.
- **Video.** mpv and Celluloid decode on the graphics card's video engine where the driver supports it; Celluloid opens WebM and the common audio types; and `vainfo` is on the installation image.
- **Printing, scanning and network discovery.** Driverless USB printing (ipp-usb), network printer discovery (cups-browsed), scanning (SANE backends, sane-airscan and Simple Scan) and Windows-network discovery (wsdd) arrive; the daemons that would offer this machine to the network ship off and follow the Welcomer's Print Services and Network Discovery switches; and Samba's client tools read a shipped smb.conf.
- **Devices.** iPhones pair: usbmuxd starts from a device-triggered unit instead of a udev RUN that systemd-udevd ended; mobile broadband starts on request through ModemManager's bus activation; and the legacy nvidiafb framebuffer no longer loads beside the NVIDIA DRM driver.
- **Service restrictions.** Avahi, BlueZ, CUPS, NetworkManager, RealtimeKit, switcheroo-control and UDisks run with service restrictions that keep the device and network access each needs; switcheroo-control skips start-up where its node is absent; and wpa_supplicant's wireless-hardware condition applies only to its nl80211 unit.
- **Welcomer.** A name server chosen on the name-lookup page becomes the one that answers, and giving the choice up restores exactly what it changed; the first page states this machine's Secure Boot key state: staged but not enrolled, whether a passphrase protects it, and a key retirement that did not happen (the count of machine owner certificates the firmware trusts, shown for a while, is no longer stated); and the model-setup card follows the engine's state.
- **Accessibility.** The screen-reader control stays off and cannot be switched on until a supported screen reader ships.
- **Icon theme.** Marks for Document Scanner, Help and ChatGPT join the theme, bringing it to 286 application marks.
- **Installer.** Of two builds of one package, the installer keeps the newer by the version and release each archive's sealed header states; it keeps the port of a Genesys Logic GL9755 SD card reader powered on machines that have one; and it names an empty or partly unreadable PCI device listing in the install record.
- **Installer, after the real-hardware evaluations.** Every EFI install builds and signs its boot image after the package phase, composes the boot menu from it and refuses to finish unless the image verifies; the install record never keeps a password hash or any credential-shaped value; the Done page shows the encrypted disk's recovery key the service already held; the live medium's init links the three commands its first boot runs (the first R001.3 candidate stopped at boot without them); when the assistant is chosen, its service enable and panel schema compile are run and read back in the installed system, a refusal becoming a warning of the install; key-review rows size to their content and warning dialogs stay within the window; and the install set reads archive names by the version each recipe declares.

#### GPU compute

- **ROCm architectures.** The ROCm stack builds for six architectures, gfx1030, gfx1100, gfx1101, gfx1102, gfx1200 and gfx1201; hipBLASLt and rocWMMA build for the five their upstream supports.
- **ROCm tools work by name.** The toolkit's programs (rocm-smi, amd-smi, rocgdb and the rest) are on PATH, the compiler sits where its driver looks for the ROCm root, and the runtime dependencies its tools call are declared.
- **Inference engines.** The CUDA engine carries compiled kernels for every card generation it claims, and both engines record the architectures they were built for and check the libraries they link.

#### Applications and download helpers

- **License acceptance records** name the user who ran `sudo`, or say that no consenting user was named, through one shared helper library.
- **Vendor versions.** The Brave, ChatGPT, Chrome, Edge, Signal, Spotify, Steam and VS Code helpers can report the vendor's version without installing, and choose versions only from package lists verified through the signed release file; Debian version ordering is compared field by field.
- **Helper records.** A helper records a symbolic link as the link the machine holds, records the release it installs, and records a pinned editor extension it could not install, with the reason.
- **Pins.** Claude Code moves to 2.1.270, and `CLAUDE_CODE_INSTALL_CURRENT=1` selects the registry's current stable release under the same checks; the Codex helper pins OpenAI CLI 0.159.2 and its VS Code extension.
- **Helpers refuse an incomplete install.** The Chrome, Claude Code and VS Code helpers refuse missing launchers, icons, files or entry points and failed copies instead of recording a finished install, and the CUDA toolkit helper's upgrade removes only the dangling links it knows it left.
- **Tailscale** moves to 1.102.4 with its own updater turned off (updates come through `pkm upgrade tailscale`) and uses the native nftables backend.

#### Build and supply chain

- **Resumed builds match fresh ones.** Optional features a populated build root would detect on its own are stated explicitly in the recipes concerned (cryptsetup, tpm2-tools, shadow, inetutils, sudo, Linux-PAM, p11-kit, libcap, libarchive, OpenSSH, Avahi, Graphviz, GStreamer, mpv and MariaDB), so a resumed build produces the packages a from-scratch build does.
- **32-bit libraries** rebuild when their shared build profile changes, and their staged-payload checks judge only what each build staged.
- **Dependency records** are completed where a package's programs load libraries it did not declare (the kernel build tree's host tools, sed's acl and attr), and the final kernel pass runs `depmod` through its own recorded hook.
- **Build gates** accept, by exact name, the optional probes a recipe deliberately leaves unanswered, and stray or misnamed files the archive gates report are corrected.
- **Corresponding source.** The signed repository index records each package's corresponding-source archive by name and SHA-256, the lookup refuses names that resolve outside the source directory, and the shipped SOURCES.md describes the two fields a reader verifies; shim's license metadata now matches its BSD text.
- **Offline wiki.** The rendered wiki and its signed page manifest advance to the 2026-09-17 render and are signed again.
- **Installer package releases.** The installer package's release moves whenever a recipe it carries changes; those releases change no installer code.
- **Wording.** The project's own text spells "license" the American way throughout, and upstream license files keep the names their archives give them.
- **Record-keeping releases.** Some releases record a composition of several changes, regenerate the assistant's command catalog from the live command parsers, or change only test or explanation text; they change nothing a person runs.

### Known limits in R001.3

- The small (2B) tier states wrong facts with confidence and answers some direct
  questions with a template; the model's floor, not the tree's.
- A web-search request phrased without a search verb or a subject the assistant
  can extract still goes to the model. `search the web for …` always reaches
  the tool. (A clause governed by "do not", "never" or "without" is no longer
  cut into an affirmative request; see Fixed.)
- The wiki embedding index can still stay keyword-only for a daemon run: the
  after-turn catch-up pass now waits up to fifteen seconds for the embedding
  slot and says so when it gives up, so the case is rarer and no longer silent.
- The greeter shows the Qwen attribution only when the installed `intergen`
  carries `--version`; a machine upgraded package by package renders nothing
  until intergen updates.
- Stopping the assistant service by hand does not keep it stopped: the desktop
  panel re-activates it over the desktop bus.
- The older GPU power rule (`70-intergen-compute-gpu-pm.rules`) still holds
  every secondary AMD card awake permanently.
- The NVIDIA driver helper's silent minute after the EULA is only partly fixed.
- No Thunderbolt device-authorization daemon is shipped; Thunderbolt devices
  behave as the firmware's default policy dictates.
- The scenario harness sits to its timeout when the assistant's bus name is
  already owned (a test-instrument limit).
- The canonical test suite cannot complete on an installed machine.
- Published advisories list 281 shipped packages at their shipped versions
  with a newer fixed version: 3,172 advisory–package pairs, including
  351 scoring critical (a CVSS score of 9.0 or higher) on 78 packages;
  289 of those critical pairs concern 54 packages on a default install.
  This release ships them as they stand. The per-package list and each
  advisory's severity are published with the release on the project's
  [Updates page](https://intergenos.org/news.html); the fixable part is the
  first work of the next cycle. An advisory's score is its published severity,
  not proof that this build is affected.
- The machine owner's kernel-signing key is encrypted at rest from this
  release. A kernel update asks the owner's passphrase and refuses to sign
  unattended, leaving the previous signed kernel bootable. A machine installed
  before R001.3 is offered in-place key encryption at its next kernel or driver
  update; declining leaves the key unchanged, signs nothing and offers the
  change again at the next update.
- After `intergen setup` writes a new token, the panel reconnects with the old
  token and is refused until the panel restarts. The console refuses an
  undecodable token file by failing closed without naming that cause.
- The cloud adapter refuses a key over a non-TLS transport only after touching
  the keyring; this path is reachable only after a person adds a cloud provider.
- The Intel VA-API driver is not shipped; `vainfo` reports no accelerated
  driver on Intel graphics.
- The assistant's testing harness, run on a laptop that uses the small local
  model, found six of its 155 reference questions answered incorrectly by the
  assistant's routing: three were met with a web-search offer instead of an
  answer, three were answered from the model without the data they needed.
  These are routing defects, not limits of the model; corrections are
  scheduled for the next point release.
- `pkm verify` reports dangling symbolic links in two theme packages
  (`nordic-theme`, `whitesur-icon-theme`); cosmetic, nothing fails.
- The NVIDIA driver install pauses for up to two minutes after the one
  passphrase with nothing on screen; it is working (building and signing the
  modules).
- The text installer's dialog can be overdrawn by timer lines at the top of
  the hour; press Enter to redraw.
- Printer administration from the root account is refused by CUPS; run
  `lpadmin` as a member of the `lpadmin` group, or use the Settings panel.

### Added

- A build gate checks that every installed pkg-config file's requirements resolve against the built system itself, at the resume pre-flight and at the end of the build, so a library shipped under a name its pkg-config files do not supply is reported before the first package that asks for it fails to configure.
- GStreamer's aptX encoder and decoder elements are built: the aptX library is declared a build dependency of the plugin set and the feature is pinned on, so a missing library stops the build instead of silently dropping the elements.
- Both installers give the machine owner's signing-key passphrase its own setup step.
- The reboot advisory and first-login page report an unprotected machine-owner key or a new kernel that has not been signed.
- The first-login page states which machine-owner keys the firmware trusts, including keys retained from earlier installations.
- The signed repository index records the filename and checksum of each published corresponding-source archive, allowing the source download to be verified against the index.
- The browser menu opens the assistant signed in through a one-time handoff, with the session kept by the page on the panel's own origin rather than in a cookie.

- **Chronicle can show what one backup version holds.** `chronicle contents
  LAYER VERSION` lists the kind of each entry, a file's size in bytes and the
  path, plain or as JSON. The graphical client had always been able to show a
  version's file list; at a terminal the only ways to learn what a version held
  were to restore something and look, or to read the store by hand. The command
  needs the same administrator authorization as `diff` and `restore`, because a
  version's entry list is a path list and one user-data store holds every
  account's home directory. Paths are quoted, so a filename whose bytes are not
  valid UTF-8 is listed instead of ending the command.

- **Named apt download-helper upgrades check the verified vendor version.**
  The eight apt helpers verify InRelease and the Packages digest before
  reading a version. A named upgrade compares that version with the recorded
  payload using Debian epoch, upstream and revision ordering; equal or
  locally newer versions print both and stop, while unreachable or invalid
  metadata fails. A newer version enters the existing verified install path.
  Reinstall selects the recorded payload version and refuses if it is absent
  from the verified index. Package archive upgrades retain their existing
  behavior, and the helper library keeps its v1 interfaces.

- **Authentication prompts leave a bounded journal trace.** GNOME Shell records
  when its PolicyKit dialog finishes opening and when the request reaches one
  terminal outcome. A request cancelled while the session is locked leaves one
  not-shown record without constructing a dialog. The record carries the action
  identifier, a process-local sequence, and fixed event and outcome values. It
  excludes prompt text, cookies, identities, credentials, commands, and
  environment data.
- **The assistant's system prompt now states the machine it runs on and the
  model serving the conversation.** Asked what it is, the assistant answered
  out of whatever its weights had absorbed, and a local model trained by
  somebody else names that somebody else — in the assistant's own voice, about
  the machine you are sitting at. Both facts that make the answer true are
  known when the prompt is built, so the prompt states them, on every path,
  with the instruction not to attribute itself to another vendor or product.
  The model name is asked of the serving engine each time the prompt is built,
  so a model changed under a running assistant cannot leave it naming the old
  one; when no model can be named, the prompt says a local model on this
  machine and names none rather than guessing. The per-path prompt-size
  ceilings are re-measured in the same change, with a model name present,
  which is the path that actually runs.
- **A scanner works with no driver, and this machine does not offer it away.**
  Three packages arrive together. `sane-backends` is the library every scanning
  application talks to and the drivers behind it; `sane-airscan` speaks the two
  protocols a scanner made in the last decade actually offers (eSCL and WSD),
  so scanning needs no vendor driver — over USB it works through the same
  `ipp-usb` daemon that makes the printer half work; and `simple-scan` is the
  application you open to scan. None of this runs a daemon: the application
  loads the library, the library talks to the scanner. The one daemon in the
  stack, `saned`, exists to let OTHER machines use this machine's scanner, and
  it ships disabled — its socket would listen on tcp/6566. Which drivers the
  package contains is decided by the recipe rather than by whatever libraries
  happened to be installed on the machine that built it: eight drivers are
  named as excluded, each with its reason.
- **A USB printer prints without a driver, and nothing new listens by default.**
  Two packages arrive together. `ipp-usb` serves a printer that speaks IPP over
  USB — nearly every printer sold since about 2016 — on this machine's loopback
  address, so the print service can use it with no driver, no PPD and no vendor
  download. It has no switch to forget: a udev rule starts it when such a
  printer is plugged in and it exits when the printer is unplugged, and it does
  not advertise itself while this machine's mDNS responder is off.
  `cups-browsed` creates local print destinations from printers advertised on
  the network; it acts on what other machines say about themselves, so it ships
  disabled and is turned on only when both "Enable Print Services" and "Enable
  Network Discovery" are on in the Welcomer, and off again the moment either is
  turned off. No new switch was added to that page. cups-browsed is a package of
  its own because upstream split it out of `cups-filters` at the 2.x boundary.
- **The Help key opens something.** Pressing F1 in a GNOME application, or
  choosing Help from its menu, resolves through the help viewer's desktop file.
  The stylesheets that viewer renders pages with were already in the tree; the
  viewer itself was not, so the keystroke and the menu item did nothing at all
  — no window, no message, no error. `yelp` 49.2 is now packaged in the desktop
  tier, built against this tree's GTK 4, libadwaita and WebKit 6.0. The pages
  themselves are a separate matter: the GNOME user documentation is not part of
  this change, so what the viewer finds to show on an installed machine is not
  yet established.
- **A Bluetooth headset can now negotiate aptX, LDAC or LC3, not only SBC.**
  The audio server enabled its Bluetooth backend but left every codec option at
  the build system's `auto` setting, and the encoder libraries for aptX, LDAC
  and LC3 were not in the tree — so the build quietly disabled all three and
  reported success. Whatever a headset supported, it got SBC. Three library
  recipes are added (`libfreeaptx` for aptX and aptX HD, `ldacBT` for LDAC with
  its adaptive bitrate control, and `liblc3` for LC3), the audio server declares
  them and pins the three options to `enabled`, and a missing encoder library now
  halts the build naming the dependency instead of dropping the codec in silence.

- **`vainfo` arrives with the system.** The command that reports which hardware
  video acceleration a machine has, and what it can decode, was packaged
  mirror-only: it had to be downloaded before it could be asked, over a network,
  on the machine whose graphics were in doubt. `libva-utils` moved from the
  application tier to the desktop tier, so `vainfo` is on the installation image
  beside the `libva` dispatcher it interrogates. Nothing about the build changed.
  On Intel graphics it reports no accelerated driver until the Intel VA-API
  driver ships, which is the release after R001.3.
- **An attached iPhone or iPad is served.** The libraries that speak to Apple
  mobile devices were already shipped, and the virtual filesystem layer was
  already built against them, but the daemon all of them connect to was not —
  so the socket they open had no other end and a plugged-in device was neither
  mounted nor pairable. The daemon is now packaged (`usbmuxd`). It is started
  by a udev rule when a device with Apple's USB vendor id appears and exits
  when the last one is unplugged, so nothing runs while no device is attached,
  and it drops to a locked unprivileged account that owns the device node. No
  service unit is installed and no service is enabled.
- **The URI perl distribution is complete.** `URI/otpauth.pm`, one of the URI
  modules the project ships, loads `MIME::Base32` when it is used, and the
  project's perl did not carry that module, so that one documented URI scheme
  died at load with `Can't locate MIME/Base32.pm in @INC`. The module is now
  packaged from source (`perl-mime-base32`) and declared a runtime dependency
  of `perl-uri`, so the whole distribution loads.
- **An encrypted install offers a recovery key.** Until now an encrypted install
  ended with exactly one unlock credential. The installer now offers, on every
  encrypted install, to generate a recovery key on the machine, adds it as a
  second key slot, proves the slot opens the volume before it says so, and
  shows the key once on the completion page for the person to write down. The
  installer's record carries the fact that a key exists, never the key.
- **Every install ends with a restore point.** The backup engine used to take
  its first restore point only before a package transaction, so a machine on
  which nobody installed anything had no state to return to. The installer now
  takes one at the end of the install, and the shipped health check reports
  when a machine cannot be rolled back to itself.
- **The package manager can move an installed package forward from a local
  archive.** `pkm upgrade <name> --archive <file>` upgrades exactly one
  installed package from an archive whose own metadata names it, under the same
  trust modes, downgrade guard, dependency check, confirmation, restore point,
  rollback copy and configuration protection as a repository upgrade; the
  history row records the method. When the package manager replaces itself,
  every one of its own modules is loaded before the first file is replaced.
- **A TLS trust updater** (`update-ca-trust`, with its manual) that validates
  the configured anchors and publishes the generated certificate bundles
  atomically; `p11-kit` carries the regeneration helper.
- **A kernel hardening floor** shipped as `/usr/lib/sysctl.d/60-intergenos-hardening.conf`:
  kernel pointer restriction, full address-space randomization, strict
  reverse-path filtering, ICMP redirects neither accepted nor sent, martian
  packets logged, each applied to every interface so it wins over the systemd
  default. The kernel is built with the legacy heap layout switched off
  (`CONFIG_COMPAT_BRK` off), which the previous kernels carried on and which
  clamped address-space randomization. A shipped gate refuses a kernel
  configuration that turns it back on.
- **A kernel panic leaves a record the next boot can read.** On every installed
  system to date the kernel's panic-record backend loaded and recorded nothing:
  the EFI backend ships switched off by the kernel's own default, and once
  switched on it was still observed to write nothing from a panic on a Secure
  Boot machine. The installed system now reserves a small named memory region
  at boot through the kernel's own `reserve_mem` mechanism, and the RAM-backed
  recorder claims it by name — the kernel chooses the address, and Secure Boot
  lockdown, which refuses a recorder pointed at a fixed address, permits the
  named form. The configuration is delivered through the installer's
  command-line source (`/etc/kernel/cmdline.d/30-panic-record.conf`) and a
  module-load file, and a shipped gate refuses the address form so the silent
  regression cannot return. Proven on real hardware under Secure Boot: a
  deliberate panic left nothing before the change and a readable record
  (`/var/lib/systemd/pstore/dmesg-ramoops-0`, with the panic line and call
  trace) after it. The EFI backend option stays as the fallback.
- **A kernel panic shows the kernel's own record of what failed.** The kernel
  draws a panic screen from inside the panic handler, on a display that is
  already lit, and until now it drew the short one: `KERNEL PANIC!`, `Please
  reboot your computer.` and the one-line reason, with nothing naming the code
  that failed. The installed system now selects the kernel's other panic screen
  (`drm.panic_screen=kmsg`, delivered as
  `/etc/kernel/cmdline.d/31-panic-screen.conf`), which draws the tail of the
  kernel log — the panic line, the instruction pointer, the call trace, the
  tainted line and the loaded modules — so a photograph of the screen carries
  the trace. This is a second path and not a replacement for the record above:
  the record needs the machine to boot again, the screen does not, so a machine
  that never boots again, or one installed before the recorder shipped, still
  leaves something readable. It costs nothing at run time. A machine receives it
  with its next kernel image, and reads its own mode at
  `/sys/module/drm/parameters/panic_screen`.
- **Machine Owner Key precautions.** The installer stages the machine's own
  Secure Boot certificate on the boot partition beside shim
  (`EFI/InterGenOS/mok.der`, what MokManager's "Enroll key from disk" reads)
  and at `/etc/intergenos/mok.der`; every enrolment text states the ~10-second
  MokManager window and the from-disk recovery path; the firmware's signature
  database is read and the trusted Microsoft UEFI authorities are stated in
  plain language. The installer also reads the owner keys the firmware already
  trusts, names the ones earlier installs on this machine left behind, and
  offers to retire them during the install. The first-login page says when the
  key is staged but not enrolled, and when a retirement asked for during the
  install has not happened, with the recovery path in each case.
- **The installer's disk phase is on the record.** Every command the partition
  and mount steps issue runs through the install trace with its arguments,
  exit status, output and duration; the phase opens with the disk, its size and
  the chosen options and closes with the resulting layout. A passphrase or
  sealing secret fed to any command is withheld by the trace writer with only
  its byte count kept.
- **Installed file capabilities are restored and read back** after deployment
  for the programs that need them (`ping6`, the keyring daemon) instead of
  those programs shipping setuid; `libcap` ships `setcap` and `getcap` for the
  package hooks that restore them.
- `wsdd` 0.9, the WS-Discovery helper used by GNOME Files for Windows-network
  browsing. GVfs now requires it, and the ISO includes `defusedxml` for its
  XML parsing. The advertising service is installed but remains disabled.
  A compatibility patch initializes verbose diagnostics on the actual event
  loop when running with Python 3.14. Initial discovery probes retain their
  random delay without blocking the client API while interfaces initialize.
- `codex`: a download helper that installs OpenAI's Codex command-line coding
  agent from the npm registry (pinned version, registry signature, advisory
  check) and the Codex VS Code extension from a pinned, sha256-verified
  package, the same way the `claude-code` helper does. `sudo pkm install codex`.
- `chatgpt`: a download helper that installs the ChatGPT desktop app for Linux
  (ChatGPT, Work and Codex in one application) from OpenAI's signed Linux
  package repository, verified through the repository's signed metadata the
  same way the `chrome` and `vscode` helpers are. `sudo pkm install chatgpt`.
- `rsyslog` 8.2608.0 with its library family `librelp` 1.13.0, `libestr` 0.1.11
  and `libfastjson` 1.2609.0: the rsyslog log processor built with the RELP
  acknowledged-delivery transport (input and output), file input, statistics,
  systemd journal import and export, plain TCP input and JSON parsing. Ships a
  hardened service unit and a local-only default configuration whose
  compatibility default is `strict`, so an unclean configuration aborts
  start-up; the service is disabled by default and is enabled only where a
  host is deployed as a log receiver. Mirror-only (`sudo pkm install rsyslog`).
- Mobile broadband: the ModemManager daemon unit and its D-Bus activation file
  ship, and the preset enables only the activation alias, so the daemon starts
  on request from the desktop and never runs on a machine without a modem.
- `pkm history` shows the 50 newest entries by default, with `--limit N` and
  `--all` to reach an install's full record.

### Fixed

- The static tpm2-tools build for the early-boot environment tells its configure step not to use libefivar, which it would otherwise auto-detect on a build root where the efivar package is already installed; the multicall binary then links only the shared objects its own check allows, on every build shape.
- The static tpm2-tools build also answers configure's separate libefivar header check with no, through the check's own cache variable: on a build root that already carries the efivar headers that check alone opened the code path that needs the excluded library and the link failed; the opt-out now covers the library check and the header check.
- The static cryptsetup build for the early-boot environment restricts its configure step to the libraries it stages itself (PKG_CONFIG_LIBDIR instead of PKG_CONFIG_PATH), so a build over a populated build root no longer picks up the installed device-mapper's pkg-config file, whose private requirement on libudev has no static library and stopped the link.
- The OpenSSH, libdht and tokei recipes name the upstream license files by the names their source archives actually carry (a tree-wide spelling pass had rewritten them), so the build installs and verifies those files instead of stopping at OpenSSH's install step; the spelling gate exempts each name with its reason.
- The core-extra build driver creates the unprivileged test account its util-linux test suite runs as, which the Chapter 8 driver removes at its end, so that suite executes instead of failing before it starts on every build.
- The ncurses package ships a tinfo pkg-config file alongside the libtinfo compatibility links it already provides, so a library built against those links (readline) can be found through pkg-config by the packages that depend on it instead of stopping the build at the first such package.
- The core build drivers name gzip 1.15 and Go 1.26.8, the versions their recipes pin, so a build resumed at the core phase no longer stops at either package with a checksum mismatch between the driver's tarball and the recipe's pinned hash.
- The pre-build tier-coverage check holds every core and base build-driver entry to the version and source tarball its recipe pins, so a recipe version bump that leaves the driver's entry behind is reported before the build starts instead of stopping the build at that package with a checksum mismatch.
- A build resumed at the core phase over a populated build root recreates the unprivileged test account the Chapter 8 driver removes at its end, so the eleven Chapter 8 test suites that run as that user execute on a resume instead of failing before they start.
- The pre-build silent-feature-loss check no longer stops a resumed build on the build log of a package that run is about to rebuild: when the package's recipe hash differs from the installed one (the builder's own rebuild test) and its build phase is inside the resume window, the finding is set aside with its reason printed, and the end-of-build run of the same check verifies the new build log.
- No instance of the assistant's model engine opens a graphics card it was
  not given. Pinning a card fixed the case where one was chosen; two launches
  had no pinned card and still opened every card in the machine. The first is a
  launch where no card could be chosen at all — cards that cannot be told
  apart, a listing without addresses, a configured card name that names
  nothing. The engine then spreads the model across every card it can see, and
  that is not only an accounting problem: with the model spread across two
  cards, restoring a saved point in a conversation crashed the engine outright,
  which was measured three times out of three on a two-card machine and did not
  happen once in four attempts with a single card visible. Such a launch now
  picks the largest card that is not driving a screen, confirms by asking the
  engine again that only that card is visible, and says in the log which card
  it chose and why. The second is the instance that serves the small text-index
  model on the processor: it opened both cards, started the graphics runtime on
  each and held memory there, for work that never touches a card. It now starts
  with no card visible at all. As before, anything that cannot be confirmed
  leaves the launch exactly as it was with the reason written to the log, and
  engines for other kinds of card are untouched.
- A double-clicked video decodes on the card's video engine. The entry below
  about hardware decoding recorded what was shipped — /etc/mpv/mpv.conf with
  hwdec=auto-safe — and that file is read by mpv on the command line. It was
  not read by the player a person actually gets: Celluloid ships with "load mpv
  configuration file" turned off, so it started the decoder with configuration
  loading disabled and never saw the file. Measured on an installed machine:
  the card's video engine read nothing through a real playback while the
  graphics engine worked, and read a fifth to a full load when the same player
  was handed the option directly. The desktop-defaults package now ships a
  GSettings override turning configuration loading on and naming
  /etc/mpv/mpv.conf, which was the only one of the two candidate settings that
  was measured to work. The configuration file itself is unchanged and remains
  the single place the value is written, and both settings are defaults a
  person can change in the player's preferences.
- The assistant's model uses only the graphics card it was given. Pinning the
  card told the engine where to put the model's layers; it did not stop the
  graphics runtime from opening every other card in the machine, and the parts
  of the model the layer pin does not cover — the component that reads images —
  were placed on whichever card the runtime happened to call the first one. On
  a two-card machine that is the card driving the screen, so the assistant was
  quietly using memory on the display card while its own plan said that memory
  had been taken on the card it was pinned to. A plan that is arithmetically
  correct about a machine state that does not exist is harder to catch than an
  obviously wrong number. The engine is now started with the other cards hidden
  from it, and the card's name is re-read under that filter, because a card
  that was the second one becomes the first when it is the only one. If any
  part of that cannot be confirmed on the machine in front of it, the engine
  starts exactly as it did before and the reason is written to the log.

- Build tracing keeps a command's standard-error output on standard error instead of losing it while recording the command.
- A resumed build validates the package names it was asked to resume before starting work.
- A build stops when it cannot write the package manifest instead of reporting the manifest step complete.
- A required staging transfer that fails stops the build instead of leaving a partial tree for the next phase.
- The build arranges mount cleanup before setup begins, so a setup failure still releases the mounts it acquired.
- The build drivers finalize a failed run and preserve its failure status on every exit path.
- A failed ISO-writing command keeps its failure status and removes the incomplete image.
- A resumed build selects its required source tiers from the phases it will actually run.
- A package selector that the requested build phases would never use is refused instead of ignored.
- ISO creation waits for its diagnostic logger to finish before reporting the phase complete.
- The build's diagnostic relay keeps a final message even when the command did not end it with a newline.
- Archive manifest ownership is read as literal ownership data instead of being reinterpreted by the shell.
- When a person denies an assistant action, the reply explains the refusal in that person's language instead of displaying the audit record's wording.
- The assistant's launch log explains why idle-slot clearing is disabled without changing the server's cache layout.
- Runtime audit configuration changes are no longer refused because the kernel asks a security module that cannot identify the task before one that can.
- Kernel signing reads the boot-image builder's actual exit status, uses a passphrase already supplied for the operation, and reports the number of attempts actually made.
- The kernel update reports Secure Boot enabled, disabled and unreadable as distinct states instead of claiming an unreadable firmware setting is disabled.
- The first-login key-retirement card reads the record available to the signed-in user, so the card can appear.
- The first-login key statement distinguishes keys deliberately kept from undecided ones and does not identify foreign keys when the machine's own certificate is unreadable.
- Reattaching a download-helper application records the release of the helper archive that is installed instead of an older payload stamp.
- The assistant's first start tries the next available engine itself instead of waiting for the watchdog after an engine fails.
- The GPU offload warning compares the layers actually loaded with the requested plan and says when that comparison cannot be made.
- `pkm --version` includes the installed release, and `pkm list upgradable` names packages the index cannot compare instead of counting them as up to date.
- An assistant audit write that fails is reported without turning an already completed tool call into an exception.
- The upgradable-package listing leaves out build intermediates that the repository index is not meant to publish.
- `igos-build --dry-run` previews the requested work and exits, whether or not `--build` is also present.
- The Claude Code and Codex download helpers record why a pinned VS Code extension was not installed, while retaining the successful application's existing exit status.
- The CUDA engine build extracts its toolkit without depending on the build host's temporary directory layout.
- Stopping a conversation's memory index waits for its worker, so an old worker cannot write into the record that replaced its own.
- `intergen status` reports a missing chat server as degraded and names its cause instead of declaring the assistant running merely because the daemon is alive.
- The assistant's graphics-card answer preserves PCI domain information and reads the card description correctly when a domain is printed.
- The HIP engine build checks device kernels in the math libraries the engine actually links instead of refusing it for an unused library.
- A build sources its shell helper from the checkout being built instead of another checkout on the machine.
- A 32-bit build reads its cross file and build profile from the checkout being built.
- A staging-only build finds dependencies already staged beside it and does not fall through to the running system's package manager.
- The staged dependency overlay is written only when a build has staged dependencies to expose.
- A package overlay whose paths cannot receive the required ownership refuses the build before compilation.
- Source uploads write to the directory used by the source downloader.
- A dry-run source upload reports the actual destination directory without writing to it.
- The 32-bit payload check judges paths staged by the current build, so existing files in a shared staging root do not produce false failures.
- Source fetching makes a bounded number of upstream attempts before declaring a source unavailable and reports the number it actually made.
- A source upload rebuilds the served directory index and reads it back before reporting completion.
- The injected 32-bit cross file and build profile contribute to every consuming package's content fingerprint.
- The Samba client tools find their default configuration at the path they read.
- The assistant's package tool and installer evaluation answer the package manager's confirmation explicitly, and the gaming check reads the installed package record.
- Archive metadata tools name a recipe they cannot parse instead of silently leaving it out of the version and tier maps.
- A Chronicle capture that could not read part of its source records the omissions and marks the saved version incomplete throughout the capture and timeline reports.
- Chronicle's window and status output report an incomplete newest version, including the count of source entries it could not capture.
- Upgrading from a local archive reports an unreadable repository index as a failure instead of a missing package entry.
- An unreadable cached repository index is reported and preserved instead of silently deleted.
- Read-only package commands report an unreadable repository index in their own output and exit unsuccessfully.
- An absent verification keyring leaves the cached index in place, unused and unverified, instead of deleting it.
- The update advisory refreshed after a transaction names the cause of a refresh failure.
- The package manager reports repository setup failures instead of leaving the cause unexplained.
- A scheduled update check explains a failure to write its advisory.
- An install refusal summary includes the repository-index error that caused the refusal.
- Repository synchronization stages and validates a replacement before replacing the previously verified cached index.
- A signed index candidate that fails validation is retained for inspection instead of being lost.
- The package manager reports a cache file removed only after removal succeeds and distinguishes an unreadable cache search from an absent file.
- Repository signing and restoration preserve literal archive paths, including names containing shell-special characters.
- A publication rehearsal refuses missing source coverage and preserves the temporary-directory setting it inherited.
- An assistant review-card decision applies only to the open card it names; a decision for no open card is reported as such.
- The browser's `/new` command ends the previous conversation through the same path as the new-session control.
- An assistant answer grounded in the machine's state reaches the browser instead of leaving the response empty.
- A turn's prohibition on tools remains its own, so an abandoned turn cannot inherit the next turn's restriction.
- Ending an assistant conversation closes its outstanding consent cards and cancels the work attached to that conversation.
- A conversation change tells each open review card why it ended, and a card that times out is resolved only once.
- A review card cannot replace another open card with the same identifier, and closing a card removes only its own pending response.
- The browser reports an empty assistant fallback as an error instead of displaying no answer and no explanation.
- Clearing the assistant's buffer withdraws the offers stored in it, so a later bare yes cannot accept an offer that was cleared.
- The browser's `/clear` reaches the server and empties the pane only after the server confirms the buffer is clear.
- The browser's new-conversation controls display the conversation the server created and report a command that could not be sent.
- After a review card, the browser's liveness check is armed only while a turn is still running, and a new conversation ends the cancelled turn.
- A completed browser turn disarms its liveness check, preventing an unnecessary reconnect after its review card was answered.
- An assistant review nobody answered is recorded as unanswered rather than as the person's refusal.
- An action refused before a review card could open is reported as refused without review rather than as the person's denial.
- A review ended by a new or switched conversation is recorded as ended rather than as the person's denial.
- Content withheld without a person's refusal is no longer recorded as though the person denied it.
- A requested command that did not run reports what happened to its review instead of using the same denial message for every outcome.
- A review deadline closes its card on the page, so a failed review does not leave an answerable control behind.
- Pasted text reaches the assistant conversation, and the browser reports it loaded only after the server confirms it.
- The browser displays the server's answer to `/tier` instead of showing nothing.
- The assistant page no longer includes a token script that its own content-security policy refuses.
- An assistant page opened without a token explains that opening the address directly does not grant a token.
- A held tool call with no review interface is recorded as lacking that interface, not as the person's denial.
- A privileged action whose authorization token could not be created reports that failure instead of a denial.
- An exception in either tool-review callback returns a recorded review failure instead of escaping without an outcome.
- A worker from an ended browser turn cannot write into the next conversation or run beside its next turn.
- The browser's `/clear` ends the running turn before confirming the buffer is empty, and no later output from that turn is displayed.
- Clearing the conversation also empties its relevance index, preventing a cleared exchange from being retrieved into a later prompt.
- The desktop panel stops sending an unused authorization header when loading its page.
- Ending a browser turn closes all of its model streams, including regenerated answers, instead of continuing to generate text nobody will see.
- Summarizing a tool result no longer blocks the browser server's event loop and stops when its turn ends.
- A registered cloud provider's response stops with its turn and cannot answer a conversation that has ended.
- A consented frontier request occupies its conversation's active turn and receives that turn's cancellation signal.
- A consent dialog still open when its frontier request ends is withdrawn and recorded as no consent.
- An ended cloud request does not fall back to a local answer after an error or an empty response.
- Cloud error responses are read through the same cancellable path as successful responses and are closed when the call ends.
- A consent dialog is reported closed only after its process has ended; a failed termination or reap is reported separately.
- Cloud error bodies are read to a bounded length, and cancellation during the final read still stops the call.
- The console does not file or title a turn as answered when the server explicitly reports no answer.
- Console consent cards list only keyboard controls that the console actually handles.
- The console names a missing web token as the reason it cannot connect.
- A frame the console cannot process is reported as a fault, and the header stops claiming the connection is healthy.
- A server error frame ends the console's active-stream state.
- An explicitly empty final response is neither displayed nor counted as an answered console turn.
- A new console conversation starts without the previous conversation's document buffer.
- The console refuses an unknown model tier instead of silently selecting the medium tier.
- The console names a read failure instead of presenting it as a normal connection close.
- An unreadable cached assistant answer is reported as unreadable rather than absent.
- The assistant's trace reader reports tracing disabled whenever it is disabled, even when an older trace still contains rows.
- Question commands report an unreadable reply as an unanswered question instead of printing a traceback.
- The tier command checks service ownership before calling and identifies which source supplied its answer.
- The assistant health check explicitly names a stopped inference server as the reason for its failed check.
- The audit-log health check states only what it read and no longer uses a count frozen at daemon startup.
- The web-server health check reads the running server instead of a connection count captured when the daemon started.
- The status report distinguishes model servers stopped deliberately from servers that failed.
- A guarded start that was refused is reported as refused instead of as a start still in progress.
- The daemon's frontier-request refusal remains effective when daemon startup stopped before initialization completed.
- Direct assistant command routes release every subsystem acquired by their session, including after an unsuccessful reply or shutdown.
- The panel reports whether it acquired its desktop-bus name and releases a partial export when acquisition fails.
- The console's `/clear` and Ctrl+L clear the server's conversation buffer, not only the visible pane.
- A console command is sent or reported as not sent, including a denial entered with Escape.
- Console conversations are saved as console sessions and appear in the console's own session list.
- An answered turn is recorded in the memory session of the conversation that served it.
- A memory session ends only once, and a refused end preserves the turns needed to summarize its topic.
- Resetting a conversation ends the memory session it replaces and records the reason.
- Stopping the daemon ends the memory sessions it started and reports any end the store refuses.
- The credential screen recognizes paths passed in structured tool arguments without refusing requests that reach no protected file.
- The tool-process launcher distinguishes an unreadable credential path from a file confirmed absent.
- A privileged tool write creates a new file in the requesting owner's home with that owner and owner-only read/write permissions.
- Any failure to hand a newly created file to its owner is reported instead of leaving that failure unexplained.
- `intergen tool-log --json` keeps standard output to JSON lines, reports structural diagnostics on standard error, and exits unsuccessfully when damage is detected.
- The dispatch-log reader requires every field written for each record kind instead of accepting an incomplete row.
- Out-of-order dispatch-log timestamps are reported as an observation rather than classified as record damage.
- Every dispatch-log view reports a line containing invalid UTF-8 as damage and identifies the timestamps compared for an ordering observation.
- An existing audit record that cannot be read, including a dangling link or an inaccessible parent, is reported as unreadable rather than as no record.
- `intergen tool-log --count` uses the integrity check and exits unsuccessfully when the record does not read cleanly.
- Each tool-log command obtains its verdict, displayed rows and count from the same read of the record.
- Clearing the tool log reports an inaccessible path and verifies that the clear succeeded.
- The GPU offload plan includes the served model's own key/value cache at the configured context length.
- An engine start that runs out of device memory retries with fewer offloaded layers.
- A CUDA engine that the installed driver cannot load is declined before launch, with the incompatibility explained.
- Closing a browser connection ends that connection's conversation memory session.
- An ended memory session accepts no further turns and reports a late write.
- A browser turn answered by the model is counted in the memory session of its own conversation.
- Daemon shutdown waits for the browser server to stop before ending its memory sessions.
- A tool-enabled turn whose model request receives no response is recorded as such, and a later request that reaches the engine clears that failure state.
- A conversation reset no longer reports the embedding server working when no embedding was requested.
- The decision trace records the model call made by a tool-enabled turn.
- A named forget matches whole subject words, and a forget verb contained inside a longer word is not treated as a command.
- The assistant decides a forget request from the whole request instead of only part of it.
- A flagged answer on the tool route receives the normal initial review response instead of skipping ahead in the response sequence.
- A served turn is counted only while that turn remains open.
- A concise answer that addresses the question is no longer flagged as nonsense merely because it is short.
- A request containing a forget is kept whole and reaches the memory handler without being split into separate actions.
- Tool-result summaries are judged against the person's original request, and a summary that repeats its own instruction is recognized as an echo.
- When no memory store is available, a request containing a forget reaches the model whole instead of being partly answered first.
- A remember or recall clause in a split request reaches the memory handler.
- Model tool-call syntax is recognized as a response artifact and is not displayed as a finished tool summary.
- Equivalent questions written in another script follow the same route as their English forms.
- A request that must remain whole cannot trigger an early tool request before the model receives it.
- A question asking whether something is on is answered as a state question instead of being treated as a request to change it.
- A service question that names no unit is not dispatched as a service operation.
- The assistant's command table produces only commands that its executor supports.
- A tool call refused by the registry before dispatch is still recorded in the audit log.
- Consent and review dialogs use a bounded process runner that tears down every program they start.
- Cloud response reads check cancellation on each receive and share one deadline for the complete read, including a response that stalls after starting.
- A consent dialog is torn down after an error, and a failed teardown identifies the process that remains.
- The panel server honors its configured address while remaining accessible only on the local machine.
- Stopping the panel server ends its thread cleanly whether or not binding its address succeeded.
- The daemon's status explains when the panel is not serving.
- The assistant page and dashboard connect back to the server that served them, and their content-security policy permits that configured connection.
- The console uses the panel's configured address and refuses addresses the panel itself would reject.
- The desktop panel window and shell extension open the address actually served by the daemon.
- The panel health report checks both the panel's current state and whether its configured address answers.
- The chat-server health report queries the address the chat server is configured to serve.
- A daemon status response derives both panel fields from one reading of the panel's state.
- An engine that exits is reported with its actual exit outcome instead of being mislabeled as a timeout.
- A GPU memory query that cannot run, fails or returns no size is named in the log without discarding the detected card.
- CUDA device-code compatibility is checked using the binary-compatibility rule instead of requiring an exact architecture label.
- Within one restart, a reduced offload plan also applies when recovery moves to the next engine.
- Each recovery attempt admitted by the chat watchdog actually launches the engine.
- The panel's web server can start again after it has been stopped.
- A restarted panel clears its previous stop reason, so a later closed connection is reported as closed rather than stopped.
- Directories created by a privileged tool write in the requesting owner's home belong to that owner and permit access only to that owner.
- The CUDA engine build includes device code for every declared architecture and records that set for the engine selector to check.
- Release-fingerprint rebaselining reads the previous committed definition, refuses an unrelated or absent definition change, and applies all of its writes or none.
- Declared GPU architecture lists affect package content fingerprints and participate in automatic release-bump checks.
- An engine receives a device identifier only after its own device list has resolved that identifier.

- **A restored folder comes back with everything in it.** Asking Chronicle to
  restore a directory recreated the directory's recorded permissions and none of
  its files, and told the person to name every stored path individually — an
  instruction that is unusable on a version holding thousands of them, and one
  that sent people to the store itself. A named directory now restores its own
  recorded metadata plus every stored path beneath it, parents before children,
  matched on the path separator so a sibling whose name merely begins the same
  way is never carried along. The plan states how many paths ride with the
  directory and names each one, so a dry run shows the whole set before anything
  is written, and a path the version does not hold is still reported absent
  rather than restored. Measured on a 2,780-entry corpus: one request restored
  2,412 paths byte for byte, including a deleted folder of 200 files, while a
  file beside the request kept its changes.
- **The package manager's own access-control profile enforces what it says.**
  The one profile this system authors itself confines `pkm`, and three things in
  it did not hold. It declared no feature abi, so the parser compiled its two
  network rules to nothing while the file said the package manager's domain
  mediated network access — measured by compiling the same profile with and
  without one network rule and getting a byte-identical policy. It granted no
  execute permission to the Python interpreter its own launcher runs, so the
  process that does the work ran in a learning child of the profile, where none
  of the profile's rules applied and where the kernel mediates no network, unix
  socket, signal, mount or user namespace at all; under enforcement that same
  gap would have denied the interpreter and the package manager could not have
  started. And it used an include form the parser has deprecated, on every one
  of its six include lines, and named itself by a file path, which the parser
  deprecates too: fourteen warning lines at every parse and every boot, now
  four. The four that remain are one class the parser version this system builds
  cannot enforce as written on this kernel — unix socket rules inherited from the
  shared abstraction, which it downgrades to generic network rules, still
  enforced but in a weaker form — and they are now written down in the profile
  with what they cost and what removes them. A check in the source tree compiles
  every profile this package ships with the parser itself and allows that one
  class and no other.
- **An installed machine can read its own access-control policy back, and no
  longer loads a profile that confines nothing.** AppArmor policy is only worth
  what someone can check, and until now the only AppArmor program installed was
  the parser that loads profiles: nothing on the machine could report which
  profiles were loaded or whether each was enforcing or only logging. Measured
  on an ordinary R001.2 install on 2026-09-22 with the tool built from the same
  upstream release the package already compiles: 169 profiles loaded, 68
  enforcing, 101 logging only, and no way to learn any of that from the machine
  as shipped. The security package now installs the upstream tools that read the
  policy — `aa-status` (also answering to `apparmor_status`), `aa-enabled`,
  `aa-exec` and `aa-features-abi` — and names two of them among the paths its
  build is verified against, so a build that produced no tool fails instead of
  passing. In the same change, the profile written for a local assistant daemon
  is removed: no package in this system installs a program of that name, so the
  profile attached to nothing and confined no process, while still being loaded
  into the kernel on every machine and counted in every summary of the policy —
  which makes the policy look wider than it is. A check now refuses any profile
  the package ships that names a program nothing in the tree installs.
- **An access-control profile is loaded only on a machine that has its
  program.** The AppArmor unit loads every file in `/etc/apparmor.d` at every
  boot, and the security package put 55 top-level profiles there whatever else
  was installed: on an ordinary install measured on 2026-09-22, 39 of them named
  a program that machine did not have, so each was parsed, loaded and counted in
  every summary of the policy while confining nothing. The security package now
  stages those profiles in `/usr/share/apparmor/extra-profiles`, which nothing
  loads, and the package that installs a program links that program's profile
  into `/etc/apparmor.d` and depends on the security package so the link cannot
  dangle: inetutils (ping), samba (its eight daemon and helper profiles), avahi,
  dnsmasq, traceroute and gzip (zgrep). Every program the image installs keeps
  the profile it had, in the mode it had; the two named profiles other profiles
  switch to (`lsb_release`, `nvidia_modprobe`) stay loaded. A profile for a
  program you installed yourself can be linked the same way; the package README
  shows how.

- **`pkm verify` reports an owned symbolic link that points at nothing,
  instead of calling the package ok.** Verify checked each owned path with
  `lstat`, which answers for a link itself, so a link whose target does not
  exist counted as present. Measured on installed systems: 72 links in
  `whitesur-icon-theme`, 12 in `nordic-theme`, 2 in `cuda-toolkit` and 2 in
  `rocm-hip` point at files those packages never shipped, and all four
  packages verified ok. An owned link must now resolve — reach something that
  exists, whichever package owns it, or none — and a link that does not is
  listed as a dangling link, with its path and the text it points to, and
  counts as a failure (status 1), in the default mode and with `--fast` alike,
  because resolving is part of existence rather than of content. The link is
  followed the way the kernel follows it inside the root being verified: an
  absolute target is looked up under that root, never on the machine running
  the check, and in the default mode the bytes it reaches are read there too;
  `..` never leaves the root and, after a link, starts from where the link
  led; more path after a regular file does not resolve; more than 40 links in
  a row do not resolve. A link whose target this user may not reach, or whose
  target is under `/proc`, `/sys`, `/dev` or `/run` while that directory is not
  mounted under the root, is reported as not checked (status 3) with the
  reason, not as damaged — by `pkm verify --all` too, which names each such
  link. `--detail` lists the path behind every count, and the closing line
  suggests running as root only when a file this user cannot read is among
  the unknowns. A link whose target was removed after installation, which
  verify used to file as "could not be checked", is now reported as dangling.
  Where a content hash is recorded, a FIFO, a device, a socket or a directory
  at the path is reported modified rather than read, so the default mode no
  longer waits forever on a FIFO. **On a machine that holds any of those four
  packages, `pkm verify` reports them damaged until their corrected releases
  are installed; that report is true.**

- **An upgraded Python module no longer runs its old code under a bytecode cache
  prefix.** An interpreter started with `PYTHONPYCACHEPREFIX` or `-X
  pycache_prefix` keeps its compiled copies in a separate tree, and the step
  that clears a replaced module's stale compiled copy looked only in the
  module's own `__pycache__`. CPython accepts a cached copy while the source's
  recorded modification time and size still match, and a deployed file's time
  came from the archive, so an upgrade whose new build kept the old size and
  time left such an interpreter running the code the upgrade had just replaced
  (measured with a real interpreter: the upgraded module still answered with its
  old code). The deploy now gives each Python source it writes the deploy time
  as its modification time, so a copy compiled from the file it replaced no
  longer matches, wherever it is kept. A module whose archive ships its own
  compiled copy keeps the archive's time, because that copy is checked against
  it. Under a cache prefix that shipped copy is not read, so such a module still
  runs its old code there when a new build keeps its size and whole-second time;
  that case needs the build to change. `pkm verify` compares content, not times,
  and is unaffected.

- **Helper library verification includes its metadata reader.** The package
  declares both installed helper files so verification detects either one
  missing from the installed system.
- **The archive validator finds the payload of a real archive.**
  `scripts/validate-pkm-archive.py` compared each archive member's raw name
  with `usr/bin/` and the other payload directories, but every producer writes
  members as `./usr/bin/...`, so every real archive was reported as having no
  payload at all, burying any real finding under one per archive. It also read
  a package's name by splitting the filename at its last hyphen, which keeps the
  version in a release-carrying name, so its size check for compiled packages
  never ran. Both now read the archive the way the producers write it. An
  archive it cannot read to its end — an empty file, one cut short, one missing
  only its gzip trailer, one that is not a gzip or tar stream — is now reported
  as unreadable with the others, and the run still writes both reports.
  Before, an empty file or one that was not a gzip or tar stream ended the run
  with a TypeError and no report; one cut short ended it with a KeyError,
  leaving a table report with no rows and no JSON report; and one missing only
  its trailer was reported as readable.

- **`pkm info` no longer reports failure after answering correctly.** Asked
  about a package the mirror carries but this machine has not installed, it
  printed the full report — version and release, tier, description, license,
  the status line and the command that installs it — and then exited 1, so a
  script reading the status was told the query had failed while the answer
  was on screen. It now exits 0 whenever it produced a report. A name with no
  installed record and nothing in the index still exits non-zero, which is
  the case a script actually needs to tell apart. A script that asks whether a
  package is installed reads the installed record, not the status.

- **A mistyped flag now shows the flags that command actually takes.**
  `pkm remove example --dry-runn` answered with the whole-program usage
  block, which lists the commands and not the options of the command being
  used — so the one thing the person needed was the one thing missing. The
  error now comes from that subcommand's own parser: `usage: pkm remove`,
  its own options, and the argument that was not recognised. Typing a
  command with no subcommand is unchanged, because there the whole-program
  usage is the right answer.

- **`pkm remove` takes several packages as one transaction.** Install,
  reinstall and hold all took a list; remove took exactly one name, so
  removing three packages meant three commands, three restore points and
  three separate dependency checks that could not see each other. Removing a
  library together with the only application that uses it was refused in one
  order and allowed in the other, and the way through was `--force`, which
  turns the guard off entirely. The check now looks at the whole set, so a
  dependency that is itself being removed does not block; a package outside
  the set still does, and it is named. Every name in the set is checked before
  the question is asked and before the restore point is taken: a name that is
  not installed, or a package outside the set that still depends on one in it,
  refuses the whole set and nothing is removed, and the preview reports the
  same refusal without claiming that anything was removed.

- **An install that reaches beyond what you asked for no longer proceeds
  unwatched.** When resolving a package pulls in others — `pkm install steam`
  resolving a forty-package closure — and there is no terminal attached,
  pkm now prints the plan and stops, naming `--yes`, instead of announcing
  that it is proceeding and installing all forty. Installing exactly what was
  asked for is unchanged and still needs no confirmation. Refusing costs one
  re-run; proceeding adds packages nobody approved to a machine whose owner
  is not there. `pkm upgrade`, `pkm remove` and `pkm install` now follow one
  rule instead of three.

- **A removal asks first, and refuses rather than assume.** `pkm remove`
  now pauses for a yes or no, and with no terminal attached and no `--yes`
  it stops and says so, naming both the flag that would let it proceed and
  the flag that shows the plan instead. `pkm upgrade` has worked this way for
  a long time; removal, which is the destructive direction, had no
  confirmation at all and removed immediately whether or not anybody was
  there to see it. The question comes before the restore point, so declining
  costs nothing, and the default answer is no.

- **A removal can be previewed before it happens.** `pkm remove --dry-run`
  prints what the removal would unlink, which directories it would prune,
  which paths it would keep because another installed package co-owns them or
  because the package's own hook created them on this machine, and which
  edited configuration files it would preserve — and changes nothing. Removal
  is the one operation that can delete a file the package cannot put back, and
  it was the only destructive command with no preview; upgrade, autoremove and
  iso-prep already had one. The preview needs no administrator rights, because
  asking what a removal would take off your own machine is a read.
- **Removing a package no longer deletes files the package never shipped, and
  undoing a documented choice no longer makes a package look damaged.** A
  package whose lifecycle hook creates files on the machine records them as
  its own, and those rows were treated exactly like archive payload. Measured
  on an installed machine: a desktop package whose hook re-applies a name-server
  choice had three of that machine's OWN network connection files recorded
  under it — the hook's edit was what first wrote them to disk — so removing
  the package would have unlinked the machine's network configuration; and
  after the documented way of giving the choice up, which deletes the two files
  the hook itself wrote, `pkm verify` reported the package as damaged to
  someone who had followed the documentation. A row the hook created is now
  kept by `pkm remove`, which names every path it keeps so nothing is silently
  left behind, and an absent one is reported by `pkm verify` in its own named
  count instead of as a missing file. A DIRECTORY the hook created is covered
  by the same rule: an empty one used to be swept away by the ordinary
  tidy-up of empty directories and named nowhere in the report, which is the
  same mistake in the shape that hides better — nobody notices an empty
  directory going, and a directory a hook made is often where a machine's own
  state lives. The package's own payload is still removed, and a payload file
  that is genuinely missing is still a fault.
  count instead of as a missing file. The package's own payload is still
  removed, and a payload file that is genuinely missing is still a fault.
- **A name-server choice whose resolver never restarted no longer leaves the
  machine half-configured.** The choice writes the servers into a file the
  resolver reads only when it starts, so the verb restarts it; if that restart
  failed, the script ended where it stood and left the file on disk naming
  servers nothing was told to use, with no record of what had been changed and
  none of the rest of the choice done. The restart is now part of the same
  step as the connection changes: a failure puts the machine back as it was —
  the earlier choice restored, or the file removed — says so, and fails. What
  it puts back is exactly what was there: the same bytes and the same
  permissions, taken from a copy rather than re-typed, so a resolver file its
  owner had made readable only by root is not widened to readable by everyone,
  and a file's trailing-newline shape is not rewritten, because an unrelated
  choice failed. Taking that copy and putting it back are both checked rather
  than assumed: if the copy cannot be taken completely, the existing file is
  not replaced at all and the choice refuses, saying nothing was changed; and
  the restored file's contents and permissions are read back and compared
  before anything claims the machine was left as it was. If they cannot be
  put back, the machine is told so plainly, the copy is kept instead of
  removed, and the message names the kept file and how to move it back. If
  the resolver cannot be restarted for the putting-back either, that is said
  too, with what to do about it, instead of the script ending silently.
- **The upgrade repair stops announcing work it then does not do.** It said it
  was re-applying the recorded choice before it had established whether the
  machine needed anything; on a machine already as its choice says, the next
  line said nothing had changed. The announcement now happens where the work
  is decided on, so an upgrade log carries one or the other, never both — and
  it is written where an upgrade actually shows it. The package manager's hook
  runner shows a hook's standard error and discards its standard output, so on
  an installed machine this repair rewrote the resolver configuration and
  restarted the resolver without printing a line anyone saw.

- **Download helpers share one license-acceptance writer.** Records name the
  sudo user when one is supplied, or explicitly identify the effective account
  when nobody was named. Every field is JSON-encoded before the complete record
  is published; helpers explain how to update an older library before proceeding.
- **A microphone boost written straight to the mixer is put back to 0 dB, and
  the install step that takes the boost out of the volume range refuses two
  cases it used to get wrong.** The audio server honours `volume = zero` when
  it applies a route — at session start, on a port or profile change, on a
  session-manager restart — and at no other moment, so anything that writes
  those controls directly in between holds a boost up until the next apply.
  The writer this system ships is `alsactl restore`, run by
  alsa-restore.service from the saved mixer state at boot and again whenever a
  sound control device appears; the same unit saves that state at shutdown, so
  a machine whose boost was raised once comes back up with it raised, and a
  card that appears after the session is running is restored after the last
  route apply. Measured on 2026-09-22: a restored state carrying the boost at
  its maximum left the control at +30.00 dB and it stayed there. The audio
  server package now installs a small helper and a drop-in on that unit, so
  the boost elements are set back to 0 dB immediately after the restore has
  written them; the helper's element list is generated from the same list the
  path-file rewrite uses, so the two cannot drift apart, and it needs no new
  dependency because it can only run where alsa-utils is installed. The other
  state scheme, the `alsactl` daemon behind alsa-state.service, is not
  covered: this system ships no `/etc/alsa/state-daemon.conf`, the file that
  unit requires. Two edges of the install step are closed in the same change:
  a listed mixer path file that is a symbolic link is refused by name instead
  of being replaced by a regular file while the file it points at kept its
  old setting, and a second run over a tree the step has already rewritten
  now says that is what happened instead of reporting an upstream change
  nobody made, and says that a part-rewritten set cannot be continued from
  and the path files must be staged again.

  Every file this step writes now follows one rule, not just the input files
  it checks. Each is written to a name the step creates itself in the
  directory the file belongs to and is then moved into place, so a symbolic
  link left at a scratch name or at either of the two generated files is
  refused rather than followed: before this, a link at the fixed scratch name
  was written through, the file it pointed at was rewritten and the staged
  name itself became a link, and a link at the helper or at the drop-in had
  its target overwritten and its mode changed. And the helper now tells an
  element this machine's codec does not have, which is ordinary and silent,
  from an element it has that will not take 0 dB, which is reported and makes
  the helper exit non-zero; it prints one line saying how many elements it
  set, how many were absent and how many failed. The drop-in keeps the
  leading `-` that stops any of this from failing the state restore itself.
  Both files are generated in full and checked before either is published.
  Each part of their text - the element list, the helper's header and body,
  and the drop-in - is produced by one command whose status is checked on its
  own, and a part that comes out empty is refused as well; both files are
  then staged, and only then published, the helper first. So a failure
  producing any part, or writing either staged copy, stops the build step and
  leaves whatever was at the destination as it was. Before, a failure in
  listing the elements was discarded and a helper that zeroes nothing and
  reports success was published; and after that was corrected, a failure at
  the helper's first here-document was still discarded, because bash ignores
  `set -e` inside a command substitution tested as a condition, and a helper
  missing its header and `set -u` was published in place of the one already
  there.
- **The audio server's install step names the file it could not stage.** When
  the step cannot make the staged copy of the microphone boost helper or of
  the drop-in that runs it, it now says which one, and where it was to be
  published, before it stops. Before, if bash could not make the pipe that
  either staging step is read through, all it printed was its own error,
  naming the recipe and the failed command substitution - the same text for
  both files - so the refusal did not say which file it was. What is
  published does not change: the step still stops with nothing published.
- **The installer says so when the machine's PCI device listing can be read but
  names no device.** The one fail-closed inventory read that the package
  hardware gate and the card-reader check share told two outcomes apart: a
  listing that could not be read (a warning naming why, the check answered no)
  and a listing that was read (the answer taken from it). A third case sat
  between them without a word — `lspci -n` exiting 0 and printing nothing, or
  printing only blank or unreadable lines, gives output that names no device at
  all, every membership test over it is false, and the check answered no in
  silence. That is not a fact about any machine this installer runs on, because
  every one of them has PCI devices, so a silent no there is a broken inventory
  reading exactly like a correct one. The check now decides on the device
  identities the output parses to rather than on how many lines it printed, and
  a field is a device identity only when it HAS the shape of one — four
  hexadecimal digits, a colon, four hexadecimal digits — so a line that names no
  device contributes nothing whatever its field count, and every form of that
  reading is covered by one rule. Both questions asked of the shared read use
  that rule, so the display vendors the package hardware gate reports are read
  the same way, and that changes what can be installed: before this, a
  malformed display line beginning with a gated vendor's code (measured with
  `10de:2484junk`, `10de:zzzz` and `10de:`) was read as that vendor and KEPT
  its gated packages, the NVIDIA driver and its 32-bit libraries; it is now
  refused. The display gate also names, in one information line each, a
  listing that was read but names no device and a listing whose display lines
  carry no identity (both lines when both hold), so its record no longer reads
  like a machine without a display device. The answer does not
  change: it stays no, fail-closed, for the same reason the unreadable case
  does. What changes is that the reading is named in one information line, so
  the record of an install says which of the two answers of no it was. A real
  listing that simply does not hold the device is a true reading and stays
  silent.
- **A partly unreadable PCI device listing is named in the install record, and
  a line is read as a device only when it begins with a device slot and its
  class field is a class.** Both checks the installer makes of `lspci -n` -
  the package hardware gate's display vendors and the card-reader check's yes
  or no - answer from the lines they can read, and each now writes, for every
  kind of line it could not read, one information line saying how many such
  lines there were and which field could not be read: a device line with no
  device identity, a device line whose class cannot be read, or a line that
  does not begin with a PCI slot although its third field has the shape of a
  device identity. Each line is written beside readable lines as well as
  alone. Before, a hybrid-graphics listing whose discrete card's identity was
  malformed read in the record as a machine whose only display device was the
  integrated one, while the NVIDIA packages were skipped. A line is now a
  device line only when its first field has the shape of a PCI slot as lspci
  prints it (bus:device.function - two hexadecimal digits each for the bus and
  the device and a function from 0 to 7 - with a domain of at least four
  hexadecimal digits in front of it when lspci prints one), and its class is
  read only when that field has the shape of a class (four hexadecimal digits
  and a colon). That changes answers on both checks, always toward fewer
  devices. A line whose first field is not such a slot - no slot at all, a
  one-digit bus, a function above 7, a three-digit domain - and a device line
  whose class field is not a class (`03zz`, `08zz`, a five-digit class, a
  class without its colon) were each read as a device before, from the
  identity in the third field, and now neither is: a vendor that appears only
  on such lines is no longer a display vendor, so its gated packages are
  skipped where before a class field beginning with 03 kept them, and the
  card-reader check answers no for a card reader that appears only on such a
  line, so its boot parameter is not written where before it was. A line of
  prose whose second word begins with 03 is no longer counted as a display
  controller, and a line with no field shaped like an identity is not counted
  as a line that could not be read. A well-formed listing reads exactly as
  before and writes nothing.
  device line only when its first field has the shape of a PCI slot
  (bus:device.function, with the domain in front of it when lspci prints one),
  and its class is read only when that field has the shape of a class. So a
  line of prose whose second word begins with 03 is no longer counted as a
  display controller; a line that is not a device line names no device even
  when a later field looks like an identity; and a device line whose class
  cannot be read names no display vendor, where before a class field such as
  `03zz` counted as display-class and kept its vendor's gated packages - the
  gate now says how many such lines it read. A well-formed listing reads
  exactly as before and writes nothing.
  the record of an install says which of the two answers of no it was.

- **Chronicle refuses malformed restore path lists at every entry point.**
  Dispatch, direct engine calls and the daemon's restore request file share
  the same check before restore work or escalation. A bare string, a missing
  list or a non-string element receives a type-specific refusal; blank paths
  keep their own message. The daemon reports the refusal without a traceback.
- **Chronicle captures filenames containing bytes that are not UTF-8.**
  One such name previously failed the entire capture. Manifest hashes now
  cover the original filename bytes, stored paths use JSON escapes, and the
  reader accepts escaped and raw-byte spellings. Previously supported names
  retain their hashes, so existing versions remain readable.
- **A failed Chronicle user-data capture removes its unpublished tree.**
  Cleanup covers manifest construction and publication as well as the source
  walk, preserves existing versions, and reports a cleanup failure alongside
  the original error.
- **Chronicle quotes paths throughout restore previews and results.** Newlines
  and terminal control characters in a filename are displayed as escapes, so
  a filename cannot add lines to the plan being confirmed. JSON paths retain
  their existing escaped representation.
- **Chronicle rejects blank restore paths.** Whitespace-only arguments are
  refused before a restore or service request; skipped paths are quoted so
  spaces and control characters remain visible.
- **Chronicle describes what the selected version contains.** An uncaptured
  live directory is reported as absent unless the version holds descendants
  beneath it, rather than suggesting that unsaved files can be restored.

- **A frontier send nobody was asked about is no longer reported as your
  cancel.** Before anything leaves the machine for your frontier model,
  InterGen shows you the exact content and waits for Send. When it cannot show
  it at all — no unlocked desktop session, or no dialog could open, including
  the dialog program failing to start or failing to open the display — it
  refuses and sends a desktop notification, but `intergen ask-frontier` and
  the web chat's frontier button then both said "Cancelled — nothing was sent
  to the frontier model.", recording a refusal the product made on its own as
  your decision. Both now say that nothing was sent because there was no way
  to show you the content first. Content too large to show in full (over
  1 MiB, which the web chat accepts) was also reported as your cancel; it now
  says the content is too large to show you in full. Your own Cancel keeps its
  sentence, and nothing is sent in any of these cases.
- **An empty answer from the frontier model is no longer kept in the web chat
  as its reply.** When the provider answers with no text, `intergen
  ask-frontier` treats it as no answer (exit status 2, nothing kept for
  `intergen last`), but the web chat showed an empty reply from the model and
  added it to the conversation the next turn is built from. The web chat now
  tells you the model returned no answer and keeps nothing.
- **A phone-a-friend that could not be set up is no longer reported in the web
  chat as one with no provider.** InterGen sets up its phone-a-friend step when
  it starts. When that fails, `intergen ask-frontier` says phone-a-friend is
  not available, but the web chat's frontier button said "No frontier model is
  configured. Add a provider ...", which can send you to add a provider you
  already have. The web chat now says what the command line says; the
  add-a-provider message stays for when no provider is configured. Nothing is
  sent in either case.
- **A package record that cannot be looked at is no longer reported as a record
  that is not there.** The reader asked whether the path was a regular file
  before opening it, and that answers no for a database behind a directory the
  user cannot traverse exactly as it answers no for a database that does not
  exist, so `intergen --version` told such a machine it had no package record
  at all — a false statement about the machine, since the database may hold a
  good row. A file that is not there is now "no record" and any other failure
  to look is "unreadable", and the command says which it met. A symbolic link
  that points at nothing, at the record's path or at a directory on the way to
  it, reads as "unreadable" too: the location is broken, which says nothing
  about whether a record exists. Not reachable on a default installation,
  where `/var/lib/igos` and `pkm.db` are both world-readable.
- **`intergen status` no longer reads an absent answer as a confident one.** The
  status payload carries a field saying whether the release in the version
  string was really read from the package record. A payload built by a daemon
  older than that field carries no such field, and the display treated its
  absence as "known" — printing a bare version with nothing marking it, byte for
  byte what it prints when the release IS known. The absence is now answered
  from the payload itself: the record's form carries the release after a hyphen
  and the running code's bare version does not. The default is not flipped the
  other way, which would mark a good identity as unknown for the same reason.
- **Asking a question no longer asserts whether the assistant is running
  without looking, and no longer calls a refusal a delay.** Where the
  message-bus name has an owner but the request does not complete, the
  question command said the assistant was running, that it might still be
  loading, and to try again in a moment, and `intergen ask-frontier` said the
  assistant was running. Both commands now read the user service state and
  ask the message bus which process holds the name, and say only what those
  establish: they name the process holding the name; where it is not the
  managed service they say the service cannot take the name while that
  process holds it, and that the name is released when that process ends;
  they offer the wait only where the service is active and no other process
  is shown holding the name; and where the state is in transition or could
  not be read they show that state and assert neither. A request answered with
  an error is reported as that error, with its name and text — for the
  assistant's own error, a question over its size limit or an internal error it
  has logged, the assistant's own sentence, since waiting never makes an
  over-long question fit — and "did not complete in time" is kept for a
  request that got no answer before the time limit.

- **The text taken out of a wiki page is bounded, and its whitespace is no
  longer collapsed by a regular-expression substitution over the whole page.**
  On 2026-09-20 a full test run on one of this project's machines ended in a
  segmentation fault at 89 percent of the suite, reported inside the whitespace
  substitution in the wiki page text extraction, running over a whole rendered
  page. It happened once in roughly twenty runs and has not been reproduced
  since — 112 processes across both trees on 2026-09-22, including sixty
  isolated runs of the file it was reached through and eight page shapes at up
  to eighty million characters, produced no fault — so it cannot be shown fixed
  and this entry does not claim it is. What is fixed are two properties of that
  code that held either way. The markup read from one page and the text
  produced from it now have stated ceilings (8,000,000 and 4,000,000
  characters, several times the largest page the wiki ships). What a page over
  either ceiling keeps is the first words of its text, each one whole: a cut in
  the markup can fall inside a word, a tag, a character reference, a comment or
  an attribute value, and no part of any of those reaches the index as text; a
  page with no word boundary under a ceiling keeps none of its text rather than
  part of a word. Each cut is logged with the page, its
  size, the limit and the length kept, so a shortened page is never a silent
  one. The ceiling is inside the one function every caller goes through, and
  both callers name the page. And the whitespace normalisation is done with
  `str.split()` and `" ".join`, which give a character-for-character identical
  result — proven over every Unicode code point and against the real installed
  wiki, where both forms index the same 2182 passages with the same digest —
  while taking the reported crash site, that one substitution over the whole
  page, off the path. The standard HTML tokenizer the extraction is built on
  still uses regular expressions to find tags and character references.
- **The web chat keeps the answer it showed you, or says why it does not.** The
  page replaces the text that arrived word by word with the answer on the
  turn's final message, and several checks on the server may rewrite that
  answer after the words have already been sent: one carries a command's result
  into an answer that dropped it, one removes a claim of an action nobody
  performed, one removes an offer to act that nothing can carry out, and two
  handle a command named in the answer that does not exist or cannot be
  checked. Each correction is right and each was silent, so a person could
  watch one answer arrive and be left holding another. Every rewrite now
  records why it happened, the final message says whether the kept answer
  differs from the text that was streamed and gives the reason in plain
  language, and the page shows that reason under the answer. A difference with
  no recorded reason is reported as one all the same, never delivered as though
  the text had never changed.
- **A question that was never answered no longer exits as a success — for
  either of the two commands that ask one.** Asking with the service stopped
  printed daemon log lines and no answer, and asking seconds after a start
  printed a starting-up line; both exited 0, so nothing reading the exit code
  could tell an answer from silence. Both `intergen ask` and
  `intergen ask-frontier` now hand their reply to the same delivery step, and it
  reads whichever way that reply declares it produced nothing: the assistant's
  own answers carry a `handled` field, false while it is starting up, while it
  is paused for a game and on an error; the frontier replies carry a `sent`
  field, false when no escalation manager exists, when no provider is
  configured, when the send was declined, when it raised, when the provider
  could not be reached and when anything else failed during the send. The last
  two used to come back as sent: the escalation step turns every failure into
  an ordinary reply rather than an exception, and both of its consumers read
  "no exception" as "sent". It now returns every failure it catches typed as
  not sent, and both consumers read that type, so `intergen ask-frontier`
  exits non-zero on them and the web chat's frontier button no longer names
  the provider beside the failure or keeps the failure sentence in the
  conversation as though the assistant had said it. A turn that delivered no
  answer exits non-zero with one plain line. Neither field is defaulted in the
  direction that would hide silence: a reply carrying neither is not read as
  declaring failure. An empty reply is not written into the record that
  `intergen last` reads, so that command cannot repeat an older answer as
  though it were the reply to this question; a reply that carries its own
  explanation is written, because that explanation is the truth about the turn
  the person just took. The reply's own sentence is flushed before the line
  about the exit code, and the frontier command's request line before its
  complaint when the call returns nothing, so a terminal and a redirected log
  both read in order.
- **Asking with the service stopped reports the service instead of starting an
  assistant inside the asking process.** That session was never the service the
  machine manages: `systemctl --user is-active intergen` read inactive while it
  answered, and it was gone when the command returned. The command now names
  the state of the user service and the exact command that starts it, and exits
  non-zero; the in-process session remains available for development behind
  `--direct`, which is never implied and says what it is.
- **`intergen last --raw` shows what the tool printed, not a summary of it.**
  The model-driven tool route declared its raw original only for a web search,
  so a turn that ran a command left that field empty while the command's own
  output sat unused in the turn's results, and `--raw` printed the summary
  again while saying the turn had been a direct answer. The route now carries
  the output of the dispatch it answered from, for any tool, and the command
  reads the turn's results as a second witness; where nothing behind an answer
  was recorded, the line says only that.
- **The release the assistant prints is the installed one, or a stated
  unknown.** `intergen --version` and the Version line of `intergen status`
  read the installed release from the package manager's own record. That read
  is an ordinary read-only database connection, bounded by a busy timeout, so a
  release committed a moment ago is the release that is printed and a database
  held busy makes the read fail rather than answer from underneath. Where such
  a connection cannot be made — on an installed machine the record is owned by
  root inside a root-owned directory, and reading it the ordinary way needs a
  sidecar file an ordinary user cannot create there — the read falls back to an
  immutable open, which is refused whenever the database has a write-ahead log
  holding rows that open cannot see, and whose result is discarded if the
  database changed while it was read. Measured on an installed machine on
  2026-09-22: the ordinary connection fails there and the fallback answers with
  the installed release in under a millisecond; on a scratch database in the
  write-ahead mode the package manager uses, a release committed with its
  writer still connected is now the release that is read, including when the
  database is reached through a symbolic link. A read that establishes nothing
  is carried as an unknown to everything a person sees: both status payloads
  say whether the release in them was read, the status display says the release
  is unknown instead of showing a bare version, and the version command
  distinguishes a machine that holds no record from a record it could not read.
  The one case that still answers unknown is a root-owned record with a
  write-ahead log holding bytes, read by an unprivileged user.
- **A machine with a Genesys Logic GL9755 SD card reader is installed with the
  boot parameter that makes its card slot work.** The reader sits behind a PCIe
  root port, and the kernel's port power management puts that port into the
  D3cold state before the card driver arrives; the link never trains again, the
  endpoint's configuration space reads all ones, no driver binds, and the slot
  does not exist as far as the installed system is concerned. Measured across
  three boots of one machine on 2026-09-22, with the slot, the reader and the
  card proven good by another operating system on the same hardware: switching
  ASPM off under the kernel's own control, with all four L1 substates off,
  leaves the link down, so the bus-wide `pcie_aspm=off` this system already
  ships is unrelated to the fault; adding `pcie_port_pm=off` brings the link up
  at 5 GT/s, binds the driver and makes the card appear; and that parameter on
  its own, with the shipped ASPM setting untouched, is sufficient. The
  installer now writes `/etc/kernel/cmdline.d/40-sd-reader-port-power.conf`
  carrying that one parameter when, and only when, the target's PCI inventory
  lists `17a0:9755`, and the kernel package's post-install hook merges it into
  the signed image as it does every other fragment. A machine whose inventory
  cannot be read is not given the parameter and the skip is logged with the
  reason — the same fail-closed rule the package hardware gate uses, which now
  shares one PCI inventory read with this check. The fragment says inside
  itself what it sets, why, what it costs (PCIe port runtime power management
  is off machine-wide; the kernel has no per-port form) and how to undo it.
- **Chronicle refuses empty restore paths.** The command and engine reject an
  empty path before restoring any files or requesting a restore service.
- **Chronicle explains directory restore requests.** A directory without an
  exact saved entry is distinguished from an absent path. Previews identify
  recorded directories as metadata-only restores; contents still require
  individual saved paths.
- **`intergen --version` and the Version line of `intergen status` name the
  release that is installed.** Both printed `0.1.0` and stopped there. That
  string has not moved in the life of the project, while the package that
  places the assistant is on its 296th release, so neither command could tell
  two builds apart and a machine whose upgrade half-finished still sounded
  correct. Both now print version and release together, in the form the
  package manager uses everywhere else, read from the package manager's own
  record — the running code cannot know a release, because a release is
  assigned when the package is built. The running assistant and a machine whose
  assistant is stopped answer this question the same way. On a machine with no
  such record the version the code carries is printed with a line saying the
  release could not be read; no release is ever invented.
- **An idle machine stops narrating a check whose answer has not changed.** The
  assistant re-verifies its embedding model's digest twice a minute and wrote
  two lines every time. Measured over ten idle minutes on this project's
  workstation: forty log lines, every one of them one of those two, and nothing
  else at all — a log nobody reads, in which the line that matters would look
  the same size as the rest. The first verification after a start still speaks;
  a repeat that re-read nothing is recorded at debug level instead. The check
  itself is unchanged and a digest that does NOT match is still reported
  loudly, first time or hundredth.
- **The first exchange the assistant remembers no longer costs more than every
  later one.** The conversation index embeds each exchange on a background
  worker, and the numeric library that work needs was loaded on the worker's
  first call — so the first exchange a machine ever indexed paid for it and no
  later exchange did, with nothing in the tree saying so. Measured in three
  fresh processes: 166 ms for the first, under a tenth of a millisecond for
  each of the next five. The library is now loaded when the assistant starts,
  where nobody is waiting on an answer.
- **The mirror-install eval stage tells an absent package from a corrupt one.**
  Its verify loop read every non-zero status as one sentence, "the installed GE
  set is not intact", and a zero as a pass. A member that never installed exited
  0 from `pkm verify` in the released package manager, so the stage reported
  GREEN with nothing verified; and a package whose files the running user may
  not read — where no fault was found and the check was merely prevented — was
  reported as an integrity failure. The loop now reads the status by number: 4
  names the package as not installed, 3 says the checks could not be run and
  exits the stage 2 (its environment-unusable status, because a stage that was
  not allowed to look has certified nothing), and any other non-zero prints its
  number as a real integrity failure. (forge r322)
- **The package manager stops reporting answers it did not establish.** Seven
  places said something true-sounding without checking it, and each is now
  checked. `pkm verify <name>` for a package that is NOT INSTALLED printed
  "is not installed" and exited 0, so a script gating on the status treated an
  absent package as a verified one; it exits 4 now, which a caller can tell
  from a package that is present but corrupt (1), one whose files it may not
  read (3), and a usage error (2). `pkm check-updates` with an unusable
  repository cache, or with no index synced, consulted nothing, printed
  "Everything is up to date", wrote a count of 0 into the advisory the desktop
  notifier and the message of the day read, and exited 0 — a machine with
  pending updates telling its user it had none; it now names the cache path
  and the reason, writes nothing at all (no new file, no clobbered previous
  one) and exits non-zero. `pkm upgrade <name> --archive <file>` at the
  installed version and release answered "already installed at exactly the
  archive's build" from the numbers alone, whatever the archive held; it now
  compares the archive's files against the hashes the installed build
  recorded, and deploys when they differ or when identity cannot be
  established. A `--dry-run` preview read the database without the shared lock
  every other read takes, so it could be handed the half-written page that
  answered a reader 1 row where the truth was 5002; it takes the lock now. An
  archive's recorded ownership for a DIRECTORY is judged the way a file's is:
  a directory the target already had is never re-owned (the case that once
  gave an ordinary account /usr and /usr/bin on a running machine), a
  directory the install itself created takes its recorded system-account
  ownership, an ordinary account is refused, and a setgid directory naming one
  fails the install.
- **An upgrade that replaced a systemd unit says which reload it leaves
  owed.** The package manager's own hook reloads the system manager, and
  deliberately reaches no user manager, because a system-wide reload cannot.
  That left every user manager running an older definition with nothing said.
  The end-of-transaction advisory now asks systemd, per unit and in both
  scopes, whether its manager is running an older definition, and names the
  exact reload to run for the units it says yes about. The answer is read from
  systemd's NeedDaemonReload property and never computed: measured against a
  live manager, a loaded unit whose file was merely touched — its contents
  byte-identical — answers yes.
- **The microphone boost is no longer part of the microphone's volume range.**
  The audio server drives every mixer element its card-profile path file marks
  `volume = merge`, walking them in file order: the first element goes to the
  top of its range and the remainder lands on the next one. The input path
  files list the capture element first and a microphone boost element second,
  so a source volume of 100% was the capture element at its maximum with the
  boost stacked on top of it. Measured on 2026-09-21 on a Realtek ALC285:
  +30.00 dB of capture plus +30 dB of boost, sixty decibels of analog gain,
  which saturates the microphone and makes speech unusable; the same shape was
  read on a Realtek ALC236, where a machine sat at that setting by default. The
  pipewire recipe now sets the twelve boost stanzas across nine of those path
  files to the format's own `volume = zero`, documented as "always set it to
  0 dB", on the staged copies after the upstream install, and fails the build
  unless it changed exactly those twelve. The capture element keeps the whole
  range it always had.
- **The name server you choose in the Welcomer is now the one that answers.**
  Choosing Cloudflare, Quad9 or your own resolver wrote those servers for the
  system resolver and stopped there. NetworkManager kept putting the servers
  each network hands out onto the connection itself, that connection carries
  the default route for names, and the resolver asked it too — so the servers
  you chose were configured while your network's were used, and the encrypted
  connection you asked for was never opened. Measured on two machines, both
  address families, every connection profile, including one created after the
  choice was made. Choosing a name server now also tells every connection
  profile to ignore the servers its network supplies, and installs a small
  NetworkManager file so a connection you make later is treated the same way
  on its first connect; "Use what this network provides" removes both files
  and puts back the connections that choice changed, each to what it said
  before. A connection whose owner had already told it to ignore the servers
  its network hands out is left as its owner set it: the page never changed
  it, so the page does not undo it. A machine where the page never wrote
  anything is not touched at all. A choice that could not be applied to a
  single connection — because this machine has no network client, or because
  its client could not answer — now fails and says so, instead of reporting
  success and leaving the machine using the servers its network hands out;
  and a choice that fails part way leaves nothing of itself behind. The
  repair that runs at every upgrade does nothing at all to a machine that is
  already exactly as its choice says, instead of rewriting the files and
  restarting the resolver each time. The page's panel stopped claiming a
  choice was in effect merely because its own file existed: when a connection
  is still answering with its network's servers, the panel now says so and
  names that connection. A machine that already made a choice is repaired at
  its next upgrade, because the Welcomer runs once per user account and would
  never come back on its own. The NetworkManager-wide setting whose
  documentation says it would do all this — `[global-dns-domain-*]` — was
  tried first and measured doing nothing at all with the resolver backend this
  system uses: the file is read and then no connection changes.
- **A package-manager read no longer reads a database a package-manager write
  is changing underneath it.** Only the mutating commands took the lock; every
  read fell past it and then opened the database with SQLite's `immutable=1` —
  a promise that the file would not change while it was open, which nothing
  enforced. Measured on an installed machine: a read beside a write reported 1
  installed package where the truth was 5002, and a page rewritten under a
  reader crashed `pkm verify --all --detail` at 512 of 875 packages with
  "database disk image is malformed" on a database whose own integrity check
  said it was fine. The read commands now take a SHARED lock on the same file,
  so any number of reads run together and none runs beside a write, and
  contention is described in the words the package manager already used. The
  lock file ships with the package and is recreated at every boot, because the
  directory it lives in is root-owned and emptied at boot, so an unprivileged
  reader cannot create it. A read that still cannot open it says so and
  continues rather than pretending it was serialized. A read interrupted by a
  concurrent write is now reported as exactly that, with a non-zero exit and no
  traceback, instead of telling the reader their database is corrupt when it is
  not. `pkm verify --detail` also now names every file it reports as missing or
  modified, for the whole-machine run as well as for one named package.
- **The ALSA default device reaches PipeWire, so recording through it works.**
  The audio server installs two ALSA configuration files — one defining a
  `pipewire` device, one pointing the ALSA default at it — into
  `/usr/share/alsa/alsa.conf.d`. The sound library does not read that
  directory: its own configuration loads `/var/lib/alsa/conf.d`, its
  `$sysconfdir/alsa/conf.d` and `$sysconfdir/asound.conf`, and the library is
  built with `--prefix=/usr` and no `--sysconfdir`, so that directory is
  `/usr/etc/alsa/conf.d`. The ALSA plugin collection bridges the same gap for
  its own eleven files by installing one symlink per file there; the audio
  server installed none, so both of its files were installed and never read.
  The effect on an installed machine: the ALSA default was never repointed at
  the audio server, so it stayed the sound library's own built-in default, and
  neither `aplay -L` nor `arecord -L` listed a `pipewire` device at all. What
  that built-in default does depends on the machine, and both observed forms
  failed to record. Where the first sound card is index 0, it is the built-in
  shared-mixing pair on that card: `arecord -D default` exited 1 with "unable
  to open slave" whenever the audio server held the capture device, while
  playback kept working, because the built-in output path can share a card and
  the input path cannot open a capture device another process owns — so the
  loss showed only when recording. Where the cards are not numbered from 0, it
  does not resolve at all: the library's configuration sets its default card to
  0, so every path through the built-in default names a card that does not
  exist. On the development machine on 2026-09-21, whose cards are index 1 and
  index 2, `arecord -D default` exited 1 with "cannot find card '0'" and then
  "Unknown PCM default", and plain-ALSA playback was broken in the same way.
  The audio server now installs the two links beside the plugin collection's,
  with the same relative targets, and declares them among the paths the build
  verifies so they cannot go missing unnoticed again. The definition that
  repoints the default names no card index, so it holds on either kind of
  machine; installing the fixed package on the development machine turned a
  failing `arecord -D default` into a working one.
- **A package restore point can restore a package, and a restore that failed
  says so.** The package manager captures a restore point before every
  transaction; on an installed machine one held 2402 paths, and not one could be
  restored. The higher-capability restore leg kept a strict system view and
  could write only user data, configuration and the media mounts, so restoring
  `/usr/bin/forge` failed with a read-only file system on a `/usr` mounted
  read-write, while the same restore of a file under `/etc` wrote it. That
  `/etc` restore then died: the leg's system-call filter denied the ownership
  calls its own capability grant was for, so applying the recorded owner killed
  the process after the bytes had landed, leaving the file with the wrong owner
  and no record. And the command exited 0 with every path failed, and 1 after
  the half-done restore. The restore leg may now write wherever a restored file
  can live — user data, configuration, and the files of packages under `/usr`,
  `/opt`, `/var` and `/boot` — a tree test derives that set from every recipe;
  the leg re-allows exactly the ownership calls (the always-on engine still
  does not); and `chronicle restore` exits non-zero when any named path was not
  restored. Both unit behaviours were reproduced with transient units on
  scratch files before the change and after it.
- **The owner's own account can reach the backup engine again, hours after
  boot.** The engine creates its runtime directory and socket owned by the
  `chronicle` group, which is what lets a person's account connect, and verifies
  that at startup. Four sibling units — the hourly capture, the off-peak drain,
  the scrub and the restore leg — declared the same runtime directory without
  naming that group, and systemd re-applies a runtime directory's owner, group
  and mode, the socket inside included, every time any unit that declares it
  starts. From the first timer after boot until the engine was next restarted,
  the directory and the socket were root-owned: the command-line tool and the
  backup application were refused with a message telling the person to join a
  group they were already in, while root clients (the package manager's
  restore-point handler) kept working, so captures continued and the owner could
  neither see nor restore them. Measured on two installed machines on
  2026-09-20, and the re-application itself measured with transient units on a
  scratch directory. Every unit that declares the directory now states the
  engine's group and mode, so whichever starts last leaves it as the engine
  needs it; a tree test pins that agreement, and an installed gate reads the
  real socket's group after any timer has fired. The refusal message now reports
  what it measured — the account's membership and the socket's owner and mode —
  and names the remedy that matches, instead of asserting a missing membership.
- **A serial cable now carries the kernel's messages.** On an installed machine a
  login prompt ran on the serial port while the kernel wrote to the screen only,
  so a serial session could log in and saw none of the kernel's output — least
  of all the last lines a dying machine prints, which is the one moment a
  photograph of the screen cannot be taken (measured on 2026-09-20 on the
  remote-login surface). The base files now ship a kernel command-line fragment
  naming the serial port ahead of the screen: every console named receives the
  messages, and the screen, named last, stays `/dev/console`, so the panic
  screen, the boot messages and the login prompt on the screen are as before.
  The same fragment switches off systemd's automatic serial login prompt, which
  would otherwise have appeared on every machine's serial port the moment the
  port became a kernel console; a serial login prompt remains the installer's
  decision alone (it enables one only when the installation itself ran over a
  serial console). The parameters reach an installed machine at its next kernel
  update and are visible at `cat /proc/cmdline`.
- **The shipped explanation of the 2026-09-16 panic no longer says the machine
  left nothing.** The comment in the panic-record retention file said the second
  observed panic left nothing and its cause was undeterminable. The firmware
  store held nothing; the machine's journal from that boot holds the last seven
  kernel lines before it stopped (an RCU stall detected in the desktop
  compositor's process, in the cross-CPU call path, on a kernel tainted by an
  out-of-tree module), read on 2026-09-20. The comment now says so, and records
  that the same machine ended abnormally four more times in the following four
  days with no fault line at all. The file's argument for the RAM-backed
  recorder is unchanged.
- Video plays with hardware decoding out of the box. The shipped player
  (Celluloid over mpv) decoded every video in software: mpv's own default is
  hwdec=no and Celluloid passes no options, measured on a two-card machine
  whose cards decode H.264, HEVC, VP9 and AV1 in hardware (the card's video
  engine read zero during playback). mpv now ships /etc/mpv/mpv.conf with
  hwdec=auto-safe: VA-API where the driver advertises the profile, software
  elsewhere.
- A double-clicked WebM opens in the video player and an MP3 in a player, not
  an audio editor. GNOME's desktop-level defaults name players this system
  does not ship, so the next registered handler won: WebM went to the web
  browser and MP3 to Audacity. The base files now ship the distribution-level
  default-application list naming Celluloid for video/webm and the common
  audio types (MP3, FLAC, Ogg, WAV).

- The GPU compute toolkit's programs answer by name, and its compiler can find
  the installed card. Installing the toolkit brings about 450 programs into
  /opt/rocm/bin, a directory that was on no default PATH, so `rocm-smi`,
  `amd-smi`, `rocgdb`, `rocprofv3` and `hipify-perl` all replied "command not
  found" on a machine that had just installed ten gigabytes to get them. A
  shipped profile drop-in now adds that directory to PATH; it APPENDS, so the
  three names that also exist in /usr/bin — the CPU-built inference binaries —
  keep resolving exactly as before. Separately, the HIP compiler driver calls a
  helper program to discover the card's architecture, and the package that
  ships that helper was not declared, so on a machine with only the compiler
  every `hipcc` and `hipconfig` invocation opened with a missing-file message
  and the compiler could not detect a target by itself. It is declared now.

- The documented way to compile a GPU program works. `hipcc file.hip -o file`
  failed with "'hip/hip_runtime.h' file not found" on a machine carrying a
  complete, verified compute toolkit, and adding an include path only moved the
  failure to the linker. The cause was where the compiler was installed: the
  driver works out the toolkit's root from the directory it is running out of,
  expecting to sit one level below it in a directory named llvm, and this
  project installed it two levels below, under lib. The driver therefore looked
  for the headers and libraries in a directory that holds neither. The compiler
  is now installed at /opt/rocm/llvm and the old location is kept as a symlink
  back to it, so recipes and files that name the old path keep working and
  deduce the correct root as well. A person can compile a HIP program with no
  --rocm-path argument and no environment variable, in a login shell, in an
  empty environment, and under sudo.

- A symlink a package ships below the top level keeps the target the package
  gave it. When installing onto a system whose /lib and /bin are symlinks into
  /usr, the package manager rewrites paths that name those directories so they
  land in the merged location. It was applying that rewrite to the target of
  every symlink, at any depth. A symlink's relative target is read from the
  directory the link itself is in, not from the root of the system, so below the
  top level the rewrite changed a target that was already correct into one that
  was not — the GPU compiler package's link from /opt/rocm/llvm to its own
  sibling directory was installed pointing at a path that does not exist, and
  nothing reported it, because the link was created and the install verified.
  The rewrite now applies to a symlink only at the top level, where the target
  really is a path from the root. Hardlinks are unchanged: their target names
  another file in the archive and must follow it.

- **A follow-up is not a fresh question.** Four of the assistant's routes answer
  before the model is ever asked — the explain gate, the cached system-state
  answer, the keyword match and the semantic match — and each reads the current
  message and nothing else. That is what makes them fast, and what made them
  wrong for a message whose subject was named in an earlier turn: the route
  could not know there had been one. Measured on 2026-09-20: one turn was
  answered by the explain route in 19 milliseconds with no model call, the next
  by the keyword route in 14 milliseconds — it ran `free -h` — while the person
  was in the middle of a conversation. A message that carries its subject
  rather than stating it now steps past those four routes and reaches a path
  that is assembled with the conversation. The test is deliberately narrow,
  because a wrong positive hands a code-owned answer to the model: either an
  explicit back-reference to what was just said, or a referring word standing in
  the opening words where the subject belongs, with nothing else in the message
  naming one. With an empty conversation nothing is a follow-up whatever its
  wording, so a first message is answered exactly as before, and the answers
  that read the conversation still come from the code that reads it.

- **A turn the assistant answered is a turn it can be asked about.** On the
  command line, and on every desktop surface that speaks to the assistant's
  daemon, the exchange a person had was recorded by each answering path for
  itself — and nine of the router's answering functions build a delivered
  answer without doing so. Those turns never reached the conversation the next
  turn is assembled from, nor the verbatim transcript that a question about the
  conversation reads. The browser never depended on that: it records the
  delivered answer once, at its own delivery boundary. The daemon now does the
  same, so no answering path can lose a turn by forgetting to record it.
  Measured on an integrated-graphics machine with the tree running as the
  assistant's daemon: a person said "thanks", then asked what the first thing
  they had asked was, and was told *The first thing you asked me was: "What was
  the first thing I asked you?"* — the question quoted back as though it were
  the whole conversation — while the same two turns in the browser answered
  *Your first question was: "thanks"*. After the change both surfaces answer
  the same. The record holds the final delivered text, so it matches what the
  person actually saw, and recording an exchange that is already recorded
  changes nothing, so nothing is stored twice. Recording also cannot cost
  anyone their answer: a failure to record is now reported on its own — in the
  log and in the decision trace — and the answer is still delivered.
- An attached iPhone or iPad now pairs and mounts on an installed machine. The
  daemon that carries Apple-device traffic (`usbmuxd`) was started straight from
  a udev rule, and udev kills every process a rule starts once the event has
  been handled — measured on a real machine with a phone attached: the daemon
  lived about five seconds and the phone never paired. udev now starts a
  device-triggered service instead, which upstream provides for exactly this;
  it has no boot-time enablement, exits by itself with no device attached, and
  is still stopped when the last device is unplugged. The build refuses to
  stage a unit that could be enabled at boot or a rule that runs the daemon
  directly.

- **A connection the model server refused is not asked again, and a server that
  is not listening is reported once.** A request that comes back with no tokens
  reads to the quality gate as an empty answer, and an empty answer is worth
  retrying with more room — which it is not, when the reason there were no
  tokens is that nothing accepted the connection. Measured on an
  integrated-graphics machine with the tree running as the daemon: one stopped
  engine produced seven identical "connection refused" error lines in 140
  milliseconds, one per attempt, each also recorded as a separate transport
  failure. The reply ladder now skips the second local attempt when the connect
  was refused, and the failure is written at error level once per outage and at
  debug level on repeats, with the next successful request reopening the
  episode so a later outage is reported again. A timed-out attempt is the
  opposite case and keeps its retry: something accepted the connection and may
  well answer with more room, which is what the retry exists for. Which kind of
  failure it was is decided in one place, from the error number rather than the
  message text, so the classification does not depend on the system language.
  Escalation to a configured cloud provider is unchanged and still happens when
  the local connect was refused — that is precisely when it is the one route
  left to an answer — and the decision trace still carries a row for every
  attempt that got no response, now naming which kind of failure it was.
  Re-measured the same way after the change: seven error lines became one.

- **An engine that was asked to stop is not an engine that failed.** The
  assistant's chat path had the same defect the embedding path had, and one
  consequence the embedding path did not: when a model request died because the
  engine had been stopped on purpose, the failure was written at error level
  AND recorded as "the model endpoint could not be reached". That record is
  what the assistant reads when it cannot serve a reply, so a stop the person
  asked for could make it tell them their model server was not running and that
  the service needed restarting. The chat path now asks the same measurement
  the embedding path asks — through one shared function, not a second copy —
  and when the answer is that the engine was asked to stop, the line is
  informational, names the teardown, and records no transport failure. A
  failure with no such answer is unchanged in every respect. The case where
  this mattered most is pausing the assistant for a game: there the engine is
  stopped deliberately and the assistant keeps running, so the record would
  have outlived the stop and been read back to the person afterwards.

- **Stopping the assistant is reported as a stop, not as a failure.** Stopping
  or restarting the assistant while it was catching up on its documentation
  index wrote an error line — `embed() request failed: …` — for a request that
  died because the machine had been asked to shut the embedding server down.
  Nothing had failed. An error line that is routine teardown noise teaches a
  reader to skim error lines, and that is how a real embedding failure becomes
  invisible. Two facts are now read before the level is chosen, and neither is
  a guess: whether this code had itself begun stopping the server, and how the
  server's own process ended. A server that had already exited on the stop
  signal was asked to stop — which is what stopping or restarting the service
  does to every process in its group, reaching the embedding server before the
  assistant's own shutdown path runs at all. Either fact makes the line an
  informational one that names the teardown it died in. A server that was still
  running, or that ended any other way — a crash, a kill, a non-zero exit —
  keeps its error line, because that level is exactly for a server that went
  away without being asked.

- **The layer plan is measured against the card the graphics engine can see.**
  On a machine whose only graphics processor is the integrated one, the plan
  that decides how much of the model goes on the card said "video memory could
  not be read" and then put every layer on it without having measured anything,
  while the graphics engine it was about to launch would print that card's
  total and free memory on demand. Neither half was wrong on its own: the
  automatic card selection correctly pins nothing when there is only one card
  to choose from, and the hardware detector reports no dedicated video memory
  for an integrated processor, so the plan was left with nothing. It now asks
  the chosen engine for its own device list when neither source read the card,
  and uses it only when that list names exactly one device — with no card
  pinned and several present, no single card's figure would establish where
  the model is to be placed. Which of that device's two
  figures is taken is decided by the same rule that already governs a pinned
  card, so there is still one place that chooses between a total and a free
  figure. A list that cannot be read, or that names no device, keeps the honest
  "could not be read" plan: the change adds a measurement, it never invents
  one. Measured on an integrated-graphics machine, the same start that used to
  offload blind now records that the model needs 2917 MiB and the card has
  10584 MiB free, and reaches the same layer count by having measured it.
- **The training package points at a source tarball that exists.** The `unsloth`
  recipe pinned version 2026.7.4 at a PyPI source URL that answers 404: that
  release exists but upstream publishes it as a wheel only, and no artifact PyPI
  lists for any `unsloth` release carries the sha256 the recipe pinned. A pinned
  source nobody can fetch means the package cannot be rebuilt from its declared
  source by this project or by anyone else, which is the corresponding-source
  commitment in [SOURCES.md](SOURCES.md). Measured 2026-09-19: the newest
  release upstream publishes as a source tarball is 2026.6.2 (uploaded
  2026-06-10); its bytes were downloaded and hashed, and the hash equals the
  digest PyPI records. The recipe now pins that version and that hash, and its
  dependency band — read again from 2026.6.2's own `pyproject.toml` — is
  unchanged by the move. A test pins the version and the hash, and a second,
  opt-in check (`INTERGENOS_LIVE_SOURCE_CHECK=1`) downloads the pinned URL and
  verifies the bytes, so the suite stays offline by default.

- **A rollback copy is the release it claims to be, or there is no copy and the
  transaction says so.** Before an upgrade replaces a package, the package
  manager keeps a copy of the outgoing archive so a failed upgrade can be
  undone. Read on three installed machines on 2026-09-19, almost none of those
  copies held the release their filename claimed, in two shapes: the mirror's
  older build stored under a newer release's name, and the incoming build
  stored under the name of the release it was replacing. One cause produced
  both — the filename was composed from the release being replaced, while the
  file itself was picked out of the download cache by name alone, and the
  published index names those files without a release, so the file that always
  matched was whatever build the mirror had last served. That file exists to be
  restored from by someone whose upgrade has already failed, and restoring it
  moved the machine to a release nobody chose while its name promised the one
  they had. Each candidate is now read rather than trusted: it is kept only
  when its own package metadata names this package, this version and this
  release. When nothing qualifies, no file is written and the step says in
  plain words that rollback for it rests on the restore point instead — writing
  nothing was already right, writing nothing silently left a person believing a
  cover that was not there. The restore reads the file once more immediately
  before installing it and refuses one whose release contradicts its name,
  because the moment a rollback is needed is the worst moment to be wrong about
  what is in it. The cache cleaner reports such a file and leaves it on disk
  rather than pruning it, so the evidence stays with the person who owns the
  machine. Files already written under the old behaviour are not touched or
  repaired: they are named, with the release they actually carry.

- **A battery record now says when each turn ended and whether anything arrived
  afterwards.** The instrument that drives the web assistant through a fixed
  set of questions measures two things about the end of every turn — when the
  terminal frame arrived, and how many frames the server put on the wire after
  it — and wrote neither into the record it seals. A reader of a sealed record
  therefore could not tell a turn that stopped cleanly from one that kept
  speaking after it ended, which is the question the instrument was changed to
  be able to answer in the first place. Both values are now written for every
  question, in the per-question table and in the record's summary. A turn that
  never reached a terminal frame writes an empty time rather than a zero,
  because there was no arrival to time. The same change closes a blind spot on
  the non-streaming reply path: that path returned at the terminal frame
  instead of reading on for the short settle window, so a frame sent after a
  fast reply could not be observed at all and a count of zero there would have
  been a count nobody took. Every terminal path now reads on the same way.

- **An install no longer reports an error as a missing package.** When
  `pkm install --archive` cross-checks an archive against the repository index,
  the lookup was wrapped in a catch-everything that turned any failure into "no
  index entry". Measured: an error raised inside the lookup became an absent
  entry, so the archive was refused with the line that says the archive's
  SHA256 does not match the index — and the two SHA256 values under it — simply
  gone, and with no error reported anywhere. The refusal still happened, so
  nothing unsafe was installed; what was lost was the reason the person was
  given. Only the failure that genuinely means there is nothing to compare
  against is absorbed now — the index cache could not be read, which says so in
  those words and is refused by the trust gate under the strict and
  repository-only modes — and every other error travels with its own message.

- **The engine-selection line for the embedding server now says that it pins no
  card, and why the card question is still asked.** The assistant runs a second,
  small server whose only job is to turn text into embeddings, and it is
  CPU-resident by design: it starts with zero GPU layers, which is what makes
  the launcher pass `--device none`. No graphics card is pinned for it. The
  launcher nevertheless wrote only the engine chooser's per-card answer, with
  nothing around it to say what the start was — so on a two-card machine whose
  installed build did not cover the card the chooser would have picked, the line
  read as a refusal of an engine over a card the reader had no reason to connect
  to this start. A start with zero GPU layers now tells the launcher so, and the
  launcher writes one line before the selection: the start is CPU-pinned, no card
  is pinned, and the per-card question is still asked because the engine binary
  enumerates every visible card when it starts, whatever `--device none` then
  does about loading a model onto one. Nothing else changes: the same gate is
  consulted, the same engine is chosen, and the same binary is launched as
  before.

- **The test suite no longer leaves a memory-index worker writing behind it.**
  One test in the memory-index trace file deliberately stops the index while its
  embedding server is still hanging, which is how it proves the stop is bounded,
  and then let the embedder answer at cleanup without waiting for the worker it
  had abandoned. That worker still had one trace row to write, and it wrote it
  wherever the process's record pointed by then: into the next test's temporary
  record, where a later test counts it as its own ("two indexed rows where one
  exchange was indexed"), or into a temporary directory that had already been
  removed — which leaves the process-wide trace writer bound to a path that no
  longer exists, so the next test's own rows are dropped with nothing but a log
  line and it reads none at all. Measured on that file alone at the tree before
  this change: 6 of 30 runs red, and 5 of 30 with a full suite running
  concurrently, every one of them in the sibling control that asserts a stopped
  index still recorded its exchange. The test now lets the embedder answer and
  then waits for the worker while its own record is still the one in place, so
  nothing it started outlives it. Shipped code is unchanged; this is the suite
  measuring the index rather than measuring itself.
- **A turn that asks for no commands now gets none on any path, not just from
  the model.** The assistant reads a turn that forbids tools ("Do not use tools,
  run commands, access files, or contact external services") and stops offering
  the model any tools for that turn. That covered the model's own requests and
  nothing else: the keyword match, the similarity match and the fast path for
  state questions each decide to run a command on their own, without asking the
  model, and they went on doing it. Measured 2026-09-18 on the running
  assistant, read from its own per-clause record: "What time is it and why is
  the sky blue? Do not use tools, run commands, access files, or contact
  external services." — the tools were correctly withheld from the model, and
  the first half of the question was answered by running `date` anyway. The
  sentence governs the turn, so it now governs every dispatch in it. All three
  of those paths reach a tool through one place, and that place now declines
  when the turn forbids tools, writes the reason into the turn's record rather
  than hiding it, and lets the clause carry on to the model exactly as any
  other unanswered clause does — which is what was asked for, and which still
  answers: the model is already told the date and time, so the time question is
  answered from what the assistant already holds instead of from a command. The
  two fixed commands behind the "what is my IP" answer are covered by the same
  rule, and an accepted offer is checked too, as a backstop. A turn that
  forbids nothing is untouched: measured over all 885 user turns in the
  scenario corpus, none loses a tool it had, and the same question without the
  prohibition still runs the command.
- **A prohibition is no longer counted as a request.** A sentence that says what
  NOT to do — "Do not use tools, run commands, access files, or contact external
  services" — carries a comma followed by an action verb, which is one of the
  signals that marks a message as asking for several things at once. The splitter
  already knew to leave a negated clause alone, so it returned such a sentence in
  one piece; detection and the action count still read the raw text, so the same
  sentence was recorded as compound with two actions while the splitter treated it
  as one request. The two halves disagreed about the same words, the record told a
  reader the machine had seen two actions in a sentence that asked for none, and
  the wording used when a request really is split is chosen from that count.
  Detection and counting now ask the same question about negation scope that the
  splitter asks, from the same code, so there is one reading and not two. A signal
  or a verb outside the prohibition still counts: "Check my disk usage and then
  list my services, but do not delete anything" is still two things, and a real
  request after the prohibition's sentence ends is still a request. Swept over the
  885 turns of the scenario corpus and its seeds: not one changes.
- **The check that a question was answered without doing anything now reads what
  the assistant did, not what it was allowed to do.** One question in the
  release's own front-door test asks for mental arithmetic and says not to use
  tools, run commands, read files or go online. The check failed that question
  whenever the answer came back on the route the assistant labels "tools" — but
  that label means the tool descriptions were AVAILABLE, not that anything was
  used, and on a machine where the assistant is free to act it is the ordinary
  label for a plain answer from the model. Measured on 2026-09-18 on two
  installed machines: the question was answered correctly, nothing ran, the
  assistant's own record of the turn counted zero tool calls and linked the
  answer to no tool, and the check failed it anyway. It now fails the question
  only on evidence that something was DONE — an action shown to the person
  during the turn, a request split into a plan of steps, a counted tool call, or
  an answer traced to a named tool. A check that disagrees with its own record
  teaches the reader to doubt the record.
- **A refused CUDA engine now says which card it has no code for.** The engine
  walk asks whether the installed CUDA build carries device code for this
  machine's card, and a card outside the build's declared target list drops the
  machine from CUDA to Vulkan. That refusal was silent: the journal recorded the
  engine the daemon arrived at and never the reason, so a reader could see the
  engine change and could not tell whether to reinstall the engine or leave it
  alone — the two situations looked identical. Both walks, the engine choice and
  the recovery ladder, now write a line naming the card by PCI address, that
  card's compute capability, and the target list the installed build declares,
  which is the sentence the HIP variant has written since it grew its own
  per-card gate. Only a measured refusal is logged: an unreadable capability, or
  a build that installed no target record, is "I could not tell" and stays
  silent, so the line that appears is always one that matters. The verdict and
  the sentence are built from a single capability reading, so a reason can never
  describe a different state of the machine than the decision it explains.
- **A turn that forbids the use of tools is no longer offered them.** The
  assistant exposes its tool descriptions to the model on most turns, which is
  deliberate: withholding them was never a safety boundary, and every action
  that changes anything is still gated at the point of execution. But a person
  who writes "Do not use tools, run commands, access files, or contact external
  services" has not failed a threshold — they have given an instruction, and
  offering the tools anyway holds open a door they just asked to be kept shut.
  Measured against the running assistant on 2026-09-18, that exact sentence was
  routed to the tool path every time, and the panel then told the person it was
  looking something up on the one turn where they had forbidden it. The turn's
  own text is now read for an explicit prohibition, using the same reading of
  negation the query splitter already uses, and the tool descriptions are
  withheld when it finds one. This is not a refusal: the turn is answered from
  the model, which is what was asked for, and the recorded reason says the
  turn's text is why. The reading is deliberately narrow — it recognises a
  closed list of wordings that name a general capability ("use tools", "run
  commands", "access files", "search the web") and nothing else, so a request
  that forbids one particular file still gets every tool. Across the 885
  conversation turns this project keeps for testing, not one loses its tools.
  The reading now covers every path from a turn to the model, a SPLIT turn
  included. A request with more than one part is divided into its parts before
  anything else happens, and each part used to be handed the tool descriptions
  on its own — so "Tell me the time and how much memory I have, without using
  any tools." was split in two and offered every tool twice, and the first
  part, read by itself, carried no prohibition at all to notice. The turn is
  therefore read once, whole, before it can be divided, and the one place that
  offers the tool descriptions to the model checks that reading, so no route to
  the model can get around it.
- **A graphics card behind a Thunderbolt or VMD bridge is no longer invisible
  to the serving-card selection.** Each engine's device listing carries a
  `[PCI domain:bus:device.function]` tail, and the two readers of that listing
  required the domain to be exactly four hex digits. The backends print it with
  a MINIMUM width of four, so a device in domain 0 reads `0000:01:00.0` and a
  device behind a Thunderbolt or VMD host bridge reads `10000:e1:00.0` — five.
  The consequence was not a lost address but a lost device: the optional tail
  failed to match while text still followed on the line, so the whole line
  failed and the card disappeared from the list the selection reads, which
  reported no such card at all. The domain is now read as one to eight hex
  digits in both readers, a malformed tail is still refused, and the
  four-digit form parses exactly as before.
- **The line a person reads at the end of a transaction names the release.**
  Upgrading, downgrading or removing a package printed the version alone, so
  moving the assistant from release 269 to release 256 and back again printed
  `Upgraded intergen to 0.1.0` both ways — the same characters whichever
  direction the machine went, on the one line that says what just happened.
  Removing it printed `Removed intergen 0.1.0`, and `pkm autoremove` named only
  the package, so something left the machine over a line carrying no version at
  all. The package database, `pkm --version` and the transaction plan all
  carried the release already; only the completion lines dropped it. Each line
  now renders the row the transaction just wrote, through the same helpers the
  transaction plan uses, so the plan and the result cannot disagree; the
  installer's messages, including the one printed when a critical hook failed,
  carry it too; and the orphan query selects the release so that line cannot
  fall back to a release the package does not have. Output only — nothing about
  what is installed changed.

- **Prebuilt binaries that ask for `libtinfo.so.6` now load on an installed
  system.** The terminal-handling library is built here as one wide library, so
  the terminfo entry points (`setupterm`, `tgetent`, `tigetstr`) are exported by
  `libncursesw.so.6` and no file named `libtinfo.so.6` was produced. Third-party
  binaries linked where that library is split ask the loader for that exact name
  and failed to start, naming a library a user cannot install although every
  symbol was already present. The ncurses recipe now ships `libtinfo.so.6` and
  `libtinfo.so` as compatibility links onto the wide library, alongside the
  `libcurses.so` link it already carried, and the versioned link is checked
  after install.

- **The memory plan now weighs what a card can actually give, not what it
  has.** The inference engine's own device listing prints two memory figures
  for every card — the total and the free — and the plan that decides how much
  of a model goes onto the card read the first and discarded the second. On a
  card that is also painting the desktop the difference is the desktop.
  Measured 2026-09-18 on a two-card workstation with the card pinned by hand to
  the one driving the display: the model needed 7331 MiB, the card reported
  8176 MiB total and 6842 MiB free, and the plan declared a comfortable fit
  against the total; the load then finished with 155 MiB to spare, which was
  luck and not a measurement. Both figures are now taken from the SAME line of
  the SAME enumeration that decides which card serves, so they can never
  describe different cards, and one place decides which of the two the plan is
  weighed against: a card that is PROVABLY driving a display, and whose line
  carried a free figure, is weighed on its FREE memory; everything else is
  weighed on the total exactly as before — a display-free card, a card whose
  display state could not be read, and a line that carried no free figure. That
  last part is deliberate: an engine build without the in-tree device-listing
  patch prints no card addresses at all, so the display state of an ordinary
  single-card machine is unknowable, and a plan that quietly shrank on that
  unknown would change the answer on machines this defect never touched. The
  plan's log line and its recorded trace now name which figure was used and
  why, beside the card's total and the card's display state, so a recorded plan
  can never state a figure without saying whose it is and which one it was.
- **The engine check now asks about the card the assistant will actually use,
  not about the machine.** The HIP build of the inference engine carries device
  code only for the AMD architectures it was compiled for, and the check that
  keeps it from being chosen on anything else compared the architectures the
  MACHINE has against that list, accepting the engine when ANY of them
  overlapped. Which card serves is decided afterwards, and only one card
  serves. On a two-card machine — measured 2026-09-18 on a workstation with a
  gfx1100 card and a gfx1102 card, against a build covering gfx1102 and not
  gfx1100 — the check accepted the engine on the strength of the gfx1102 card
  and the assistant then launched it on the gfx1100 card, for which that build
  has no device code. That is the crash at model load the check exists to
  prevent, and it turns a machine that would have served correctly on the
  Vulkan engine into one that serves nothing. The check now reads the
  architecture of the card that would be pinned, taken from the same selection
  that produces the pin, and from the graphics driver's own topology records —
  no extra tool and no second copy of the hardware list. A card named by hand
  in configuration is the card asked about. Single-card machines answer exactly
  as before, and every unknown — an engine build that reports no card
  addresses, an unreadable topology, an unreadable architecture list — leaves
  the previous behaviour untouched: only a measured "this card is not covered"
  declines the engine, and the reason names the card and what the build
  declares. Choosing an engine happens in two places, and both are given the
  pinned card: the second one, the launcher's own fallback, was asking about
  whichever card the automatic selection would have taken, which wrote a
  contradicting decision into the log and would have refused a working engine to
  any caller that reached it.
- **A turn that runs no tool no longer says it is running one.** The browser
  server sent its "let me look that up" acknowledgement the instant the router
  routed a turn to the tool path. That route means tools were OFFERED to the
  model, not that the model called one, and on the shipped small-model tier most
  such turns are answered straight from the model with no tool at all. Measured
  against the running assistant on 2026-09-18: every tool-route question in the
  fourteen-question browser battery showed the line, and not one of them ran a
  tool. The plainest case is the battery's own no-action question — "Calculate
  17 times 23 mentally. Reply with the number only. Do not use tools, run
  commands, access files, or contact external services." — which was answered
  391, correctly and with no tool, underneath a line promising the person an
  action they had just forbidden. The line is now sent at the first real tool
  call instead, once per turn. It still says nothing about the outcome, so it
  still appears when the action is then refused or held for consent — a turn
  that asks for an action did ask for it. The browser panel and the terminal
  client read the same message, so both are corrected by the one change.
- **The decision about whether a model fits the graphics card now measures the
  card the model goes onto.** On a machine with more than one card the assistant
  serves from exactly one of them, chosen after the model is picked and
  overridable by hand in configuration — but whether the model fits, and how many
  of its layers are placed on the card, was worked out from the most capable card
  the hardware detection found. On a machine whose cards differ in size those are
  two different cards. Measured on a two-card workstation on 2026-09-18: with the
  model pinned to the smaller card, the recorded plan read "card 20464 MiB" and
  declared a comfortable fit while the model was placed on a card of 8176 MiB. It
  happened to fit, with 155 MiB to spare, and the fit was never checked against
  the card that received it. For the largest model the signed record describes,
  the same mistake would place 29 of 33 layers on a card with room for 9. The
  card's size now comes from the same reading that chooses the card, so its name,
  its address and its size can never describe different cards; this works for
  every engine build, because each one reports its own devices' sizes. When no
  card is pinned, or the engine reported no size, the previously detected figure
  still stands — and either way the plan now states which figure it used, in the
  log and in the recorded trace, so a stored plan can never name a size without
  saying whose it is.
- **A comment in the graphics-engine build's architecture record is no longer
  read as a list of architectures.** The HIP build of the inference engine ships
  a small file naming the AMD GPU architectures it carries device code for, and
  the assistant reads it to decide whether the card it is about to serve on is
  one of them. The reader split the whole file on spaces and discarded only the
  words that themselves began with a `#`, so every other word of a comment
  survived: a record opening `# written by the recipe` declared "by", "recipe",
  "the" and "written" as architectures next to the real ones. That is not merely
  untidy. The declared set is compared against the architecture of the card that
  will be used, and a comment that names an architecture the build deliberately
  dropped would have declared it as carried — the one direction that matters,
  because accepting the engine on a card whose device code the build does not
  contain crashes the engine at model load, which is exactly what this check
  exists to prevent. Comments are now removed line by line, from the `#` to the
  end of that line, before the rest is read. The file the recipe writes today
  carries no comment and reads exactly as before; the change can only ever leave
  an architecture out of the declared set, never put one in, and leaving one out
  simply serves on the Vulkan engine instead.
- **The record that an action was taken now reaches the browser before the turn
  ends.** When the assistant runs a tool on a streamed turn, it sends the person
  a card naming the tool and summarising what it did. That card was sent AFTER
  the frame that ends the turn, so anything treating the end of the turn as the
  end of the turn never received it. Measured against the running assistant on
  2026-09-18: a turn that really did read a file carried the turn's start, the
  "let me look that up" line, the answer and the end-of-turn frame — and no card
  at all — while the assistant's own log named the tool it had just run. The
  card is now sent before the end-of-turn frame, so the browser panel shows the
  action above the answer that used it, in the order they happened. The project's
  own websocket test harness had the same blind spot and stopped reading at the
  end-of-turn frame; it now drains what follows, reports when the terminal frame
  arrived and counts anything that came in after it, so a future regression of
  this kind is visible to the instrument rather than invisible to it.
- **A refused archive install now exits non-zero.** `pkm install --archive`
  checks the archive's SHA256 against the signed repository index. When it did
  not match, the command printed `archive SHA256 does not match repository
  index!`, refused to install, changed nothing — and exited 0. Anything that
  reads the exit status, such as a build step or a script, was told the install
  had succeeded while the package was not installed. Both refusing trust modes
  (the default `strict` and `repo-only`) are now counted, the command ends with
  a line naming each refused package and why, and it exits 1. The `loose`
  override is unchanged: it is a deliberate choice, it still warns, and it still
  proceeds.
- **A staging build no longer opens the running system's package database.**
  The builder brackets a recipe's post-install hook with a baseline of the
  package's own file hashes and a comparison afterwards, so a file the hook
  rewrites is recorded as hook-managed rather than reported as damage. Both
  halves read and write the package's row in the live package database — and
  they ran on `--stage-only` builds too, which register no row at all. On an
  installed machine that showed up as `pkm DB open failed for hook baseline:
  attempt to write a readonly database`: the write failed, and nothing was
  changed, but only because the build was unprivileged. The pair now runs in
  tracked mode only, where there is a row to baseline.
- **The attribution gate reports how big the change really is.** When the
  generated `THIRD-PARTY-NOTICES.md` falls out of step with the recipes, the
  check refuses and says how much differs. It compared line 1 with line 1,
  line 2 with line 2, and so on, so adding a single package — whose entry is
  inserted in the middle and moves every line after it — was reported as
  "~768 differing lines". The message now reports what a real difference
  contains: lines added and lines removed. The refusal itself, and the
  instruction never to hand-edit the file, are unchanged.
- **The ROCm object-listing tools start.** `/opt/rocm/bin/roc-obj-ls` and
  `/opt/rocm/bin/roc-obj-extract`, the two tools that list and extract the GPU
  code objects inside a compiled binary, are perl scripts. Both need the
  `File::Which` and `URI::Escape` perl modules, which the project's perl does
  not carry, so on every installed machine they exited immediately with
  `Can't locate File/Which.pm in @INC` and listed nothing. Both modules are now
  packaged from source (`perl-file-which`, `perl-uri`) and declared as runtime
  dependencies of `rocm-hip`, which is the package that installs the tools.
- **Every web-chat turn that needs the model completes.** On every installed
  R001.2 machine, a browser-chat question that reached the model raised inside
  the daemon and showed the "Something went wrong on my end" banner, because
  the browser server built the prompt outside the connection's conversation
  binding once the daemon detached its own. Every router access after routing
  now runs inside that binding; an unbound access still refuses.
- The assistant's browser transcript records each exchange once and asks the
  model the question once; every second turn used to carry the question twice.
- The assistant's serving plan is computed with the video-memory figure the
  hardware detector actually read; a writeback connector is no longer counted
  as a monitor, so the serving model stays off the card painting the desktop;
  on an NVIDIA card behind the proprietary driver the CUDA engine serves first
  and Vulkan is the floor; and the engine ladder detects the card vendor itself
  and offers every engine not yet tried before it reports itself exhausted.
- A request clause governed by "do not", "don't", "never" or "without" is never
  cut into an affirmative sub-request (the tail of such a sentence used to open
  the consent dialog for a command the person had just forbidden). A
  definition question ("explain what a kernel is") reaches the model instead of
  being served from the system-fact cache.
- The wiki index catches up after a turn even when the turn's own memory
  embedding is still in flight; every trace row the memory index writes names
  the turn that produced it, so the installed trace-integrity gate no longer
  refuses a record after the turn it drove has been indexed. The assistant
  caches its computed documentation index on disk, keyed by the documentation
  hashes and the model identity, so a restart does not recompute it.
- The assistant's status output and the runtime manifest state what was
  measured: the chat model, its paired projector and the embedding model are
  recorded, their bytes verified before loading, and a manifest-write failure
  is reported; model records carry the package descriptor identity and an
  explicit license, and an existing-model setup re-verifies the installed
  artifact and reports the record rewritten, already correct or refused.
- **Root is no longer locked on an installed system.** The password package's
  post-install hook ran on every installed target after the installer had
  written the chosen root password, so every R001.2 install landed with root
  locked and no rescue credential. The locked root the shipped media requires
  is now written where the media is assembled, and the installer reads the
  root password field back and verifies after the hooks that it still holds
  the hash it wrote.
- **The install trace never records a credential.** The subprocess layer used
  to log the full `chpasswd -e` line with both account hashes; a credential fed
  to `chpasswd`, `passwd`, `cryptsetup`, `openssl`, `gpg`, `ssh-keygen`,
  `mokutil` and their kin is now recorded only as a byte count, a
  credential-shaped payload or output fed to any other command is withheld the
  same way, and the trace records only a description of the root password
  field, never the hash.
- **Every SSH public key the installer writes is one the person was shown and
  accepted.** The graphical screen validated only the first line of the key
  box and then stored and wrote the whole box, so a pasted `authorized_keys`
  file had one line checked and every line installed. One shared parser now
  decodes each line, and both the graphical and the text installer show what
  will be written.
- The Welcomer's SSH switch closes the port: the SSH opt-in writes the
  removable nftables fragment the Welcomer manages, and the shipped
  `/etc/nftables.conf` is never edited, so SSH OFF now drops the packet filter
  rule as well as the service. The serial login prompt is enabled only when the
  installer itself ran over a serial console, never on a merely working port.
- Four installer-backend corrections: the final cleanup never deletes the login
  the person chose; post-install hooks and the checksum reconcile run only for
  packages whose install succeeded; a target that stays mounted is reported
  instead of "install complete"; the boot-partition mount step unwinds the root
  mount it acquired before the original error leaves. The `sr_RS.UTF-8@latin`
  locale compiles.
- The install leaves the privilege configuration at the mode sudo's own syntax
  checker requires (`0440`); at `0644` `visudo -c` refused the whole
  configuration. The install writes the password format the machine's own
  password library prefers and records the format written, so an account made
  by the install and a password changed afterwards no longer sit in two formats
  on one machine; the shipped `login.defs` actually declares the hashing method.
- Remote login: forwarding ships off in both directions (a person who logs in
  cannot open tunnels through the machine, and the machine cannot reach back
  into the key agent on the computer they came from); the recipe's copy and
  the shipped copy of the drop-in are held equal by a test. The user guide
  states the posture and how to turn forwarding on knowingly.
- The three files the install mirrors into the removable-media fallback
  directory on the boot partition are declared as one set and held by a test;
  they are byte-identical signed copies of the originals, not leftovers.
- Installed AMD-only unified kernel images omit the Intel microcode image;
  mixed or unknown processor inventories keep both.
- The boot menu's unified-kernel entries are named: the newest carries a fixed
  id that `/etc/default/grub` pins as the default, so a later generator cannot
  take the default by sorting first; the theme hook regenerates an existing
  menu only and leaves initial installation to bootloader setup.
- The boot-entry cleanup reports a truthful count and never removes a foreign
  entry without an offer; the firmware's own fallback entry is classified as
  what it is.
- The package manager: `pkm info` exits 1 for a package that is not installed
  and 0 for an installed one, so a script can gate on the status; `pkm cache
  clean --keep-current` matches the installed archive by name, version and
  release; `restart-services --all` restarts only the running units of packages
  changed since this boot and never the units that carry the login session (a
  package that would need one is reported as REBOOT REQUIRED), and refuses
  without a readable boot time; `upgrade --all` upgrades the package manager
  first and re-executes under the new release for the rest of the queue; a
  hook's identical-byte rewrite of a file is classified hook-generated only
  when the pre-hook bytes matched the owner's own checksum; database write
  traces record statement execution truthfully instead of predicting the
  outcome of an enclosing transaction; upgrading a download-helper package
  keeps the application it installed; the `claude-code` helper's install-mode
  option reaches the helper and only as "0" or "1".
- The assistant answers a question about the conversation itself ("what was my
  first question") from a verbatim, in-order record it now keeps, and a question
  about this machine's memory from the machine's own reading (what is available,
  not what is free); a follow-up such as "and memory?" resolves only against a
  resource question. Before, both went to the model and it named a later turn
  and a wrong figure with confidence.
- The assistant reads the display adapter's identity once from the kernel's
  device tree instead of running a PCI listing every five minutes; that listing
  resumed every suspended PCI device on each pass. A launch no longer passes the
  prefix-reuse option to an engine context that cannot honour it, and says so.
- A download helper's manifest records the symbolic link a machine actually
  holds, not its resolved target.
- What a package hook says on a zero exit is reported as a NOTE line instead of
  being discarded (eight fontconfig diagnostics naming a real ordering defect had
  been dropped by an install that called every hook OK); a hook that is selected
  and then declines to run for a foreign install root says so with its reason.
  Identical NOTE output from one hook is shown once with its count, a block a
  hook already said in the same install is not printed again and the closing
  summary names what was folded; the install trace keeps every line.
- An installed gate states whether a kernel panic on this machine would leave a
  record: the reserved region, the recorder's registration, the backend, and the
  shipped configuration on disk, so a machine running a corrected kernel image
  it will lose at the next boot is reported as such. It also reports which panic
  screen the running kernel would draw, so a machine whose image does not carry
  the kernel-log screen says so by name instead of being found out at a panic.
- The package-manager hook that invokes the certificate-trust updater fires on
  the trust source p11-kit is actually configured with (`/etc/pki/anchors`,
  including its anchors and blocklist subdirectories); it matched a directory
  family no recipe in this tree installs into, so the updater was never invoked
  by a package operation. The test derives the expected directory from the
  p11-kit recipe's own configuration, so moving one without the other fails
  loudly.
- A font installed before fontconfig no longer reports its cache as built: the
  cache builder postpones with its reason until the target has
  `/etc/fonts/fonts.conf`, and that file joins the trigger, so installing
  fontconfig rebuilds the cache for every font installed before it. (`fc-cache`
  exits zero and complains only on stderr when no configuration is present,
  which the package manager did not show.)
- Every download helper's acceptance record names the person who ran it
  (`SUDO_USER` when supplied, otherwise the effective account with an explicit
  note that no consenting user was named); the CUDA helper stamps its release.
- The `claude-code` helper pins CLI 2.1.270 (2.1.218 could not run the current
  model family), prepares the dependency tree without lifecycle scripts,
  refuses on a critical advisory or a failed registry-signature check (the
  signature check was claimed before and never run), reads the installed
  version back from the exact executable placed, and pins the VS Code extension
  to 2.1.270 with its sha256; its refusals now say what happened and what the
  reader can do.
- `intergenos-backup` (the backup engine): the twelve defects found by review
  are corrected with regression tests — captures record directory symlinks;
  reclamation stops before deleting anything when any manifest is unreadable
  or malformed; a same-size edit inside one second is stored as new bytes; the
  manifest hashes the stored copy; scrub reports every integrity failure; an
  existing store object is verified before deduplication accepts it; a failed
  configuration capture is retried and journaled; integrity failures exit
  non-zero; the configuration fingerprint covers every watched path; capture
  work runs off the desktop application's main loop; separate engine instances
  serialize state with a process lock. Retention removes versions
  all-before-any, fail-loud and announced, with every plan recorded before and
  after it runs and shown by the status command and the window; the
  directory-class target's size cap is enforced; a persistently failing mirror
  no longer accumulates a manifest per attempt; a store whose user-data
  directory is a symlink is refused; an unchanged file is reused by hard link
  only after its bytes and the previous stored copy are verified; a source that
  changes while it is being copied is refused; an unreadable engine state file
  is refused and preserved instead of being replaced by an empty state; and a
  storage error while validating a pruning plan no longer leaves the plan's
  announcement in the record without an outcome.
- `nvidia`: the driver's install hook could not find the kernel when re-run
  by hand outside the package manager (its fallback looked for a module
  directory name InterGenOS never produces), and its module-signing fallback
  named a kernel source directory that does not exist. Both recovery paths now
  derive the paths from the real `<version>-igos-<release>` string; the normal
  kernel-upgrade path was never affected. The legacy `nvidiafb` framebuffer
  driver is prevented from loading alongside the NVIDIA DRM driver.
- The shipped smoke harness (`intergenos-smoke-test`) is a trustworthy health
  instrument: the package count comes from the listing header; a marker
  package that is not found fails; an unprivileged verify is a warning with the
  exact re-run command; a path the run merely cannot read is reported
  unreadable, never absent, while a truly absent boot component under Secure
  Boot fails; the initramfs stub no longer counts as a boot artifact; documented
  no-driver PCI classes are never reported unclaimed; a missing check module
  aborts the run instead of passing.
- The first-run guide's restart texts follow the model setup state and direct
  the person to the setup card; the installed-package check works with older
  and newer package managers alike.
- The `/etc/cron.README` shipped with `fcron` no longer describes the other
  scheduler as present; it states that it is not installed and gives the one
  command that installs it.
- The `tailscale` defaults select the native nftables backend.
- The `wpa_supplicant` nl80211 template unit and the `switcheroo-control`
  unit are conditioned on the hardware they need; neither starts on a machine
  without it.
- `shim-signed`: the source license metadata matches shim's two-clause BSD text.

### Changed

- Targeted build resumes skip current installed Chapter 8, core-extra and base packages, using each sealed archive's recipe version and release; explicit package restarts still rebuild their target.
- Tracked builds compare configure detections and sealed archive contents with a staged reference, stop on unapproved drift, and record a new reference candidate during a fresh checkpointed build.
- Let p11-kit use libc networking functions before considering an optional libnsl from the build root.
- Keep the staged TPM library from auto-enabling the libusb transport during a resumed build.
- Keep staged device-mapper configuration independent of XFS, AIO and NVMe packages installed later in the build.
- Keep Linux-PAM NIS support and its library dependencies independent of later build-root packages.
- Build sudo without auto-detecting a mail transport from the populated build root.
- Keep inetutils PAM library and header detection unchanged across fresh and resumed builds.
- Keep the Chapter 8 shadow build independent of PAM already installed in a resumed build root.
- The release files, image stamp and installation-image name are checked against the same declared release, so a resumed build cannot publish an image under a different identity.
- The unused `at` job scheduler is available from the mirror instead of being installed by default; the default system keeps `fcron`.
- The Exim mail-transfer agent is available from the mirror instead of being installed by default.
- ROCm recipes declare the GPU architectures they build for, with the narrower upstream-supported lists stated explicitly for hipBLASLt and rocWMMA.
- Source downloads try the project mirror before upstream and enforce the recipe's checksum on either path.
- Assistant screenshots use the desktop's screenshot portal and its consent dialog, with no second assistant review card for the same capture.
- The dispatch-log reading no longer describes an integrity-check result as a general guarantee of trustworthiness.
- Update the WebKitGTK GTK 4 and GTK 3 packages from 2.50.5 to 2.54.1.
- The assistant's bundled command catalog includes the download helpers and package-manager commands and flags added in this release.

- Apply the upstream OpenSC SetCOS validation update alongside the existing
  PIV patch, retaining OpenSC 0.27.1.
- Apply the upstream LZ4 frame API parameter checks while retaining 1.10.0.
- Update the core and temporary GNU sed recipes to 4.10, including the
  core documentation path and both build drivers.
- Update the core, compatibility and temporary ncurses recipes to the
  6.6-20261010 snapshot, using the same source archive in both build drivers.
- Update Linux-PAM to 1.7.3, with matching source selection and documentation
  paths in the core build.

- Update GNU inetutils from 2.7 to 2.8. Retain the telnet compiler compatibility
  edit, disabled servers and traceroute, and the existing ping profile and
  capability settings.

- **The OpenAI coding agent helper now pins CLI 0.159.2 and the Linux x64 VS Code extension 26.5917.62051.** The pin moves with the vendor's current release; the extension download is still verified against the pinned SHA-256, taken from the downloaded asset, before installation.

- **The OpenAI coding agent helper now pins CLI 0.156.0 and the Linux x64 VS Code extension 26.5917.61114.** The extension download is verified against the pinned SHA-256 before installation.
- **A built package archive is named for the build it is.** The file is now
  `<name>-<version>-<release>.igos.tar.gz` everywhere it is created — the two
  builders, the shell archive step and the manifest-driven emitter — and the
  repository index names whatever file the publisher placed on the mirror.
  Before this, every release of a version shared one filename, so downloading a
  new release wrote over the only local copy of the release it replaced and a
  pre-upgrade snapshot had nothing to roll back to. Two releases of one version
  are now two files that can sit side by side. A package whose recipe states no
  release — the recipe-less core packages built by the shell tier — keeps the
  shorter name rather than being given a release number nothing recorded, and
  every reader accepts both shapes, so archives published before this change go
  on working exactly as they are. The archive's own sealed metadata now states
  the same release its filename carries, so a machine records the build it
  actually installed.

  Everything that reads the name reads it the same way. A release is written
  and read in ASCII digits without leading zeros, so no other digit and no
  padded number is taken for one. Where several archives of one package lie in
  one directory, pkm and the installer choose the newest by the version and
  release each archive's own sealed header states, not by the text of its name,
  so 10.0p1 release 1 is chosen over 10.0 release 2 and release 10 over release
  9. An archive whose header cannot be read cannot be ordered by what it holds,
  and there the two differ. pkm orders it by the text of its filename and says
  so; if that makes it the newest, pkm still never installs it — `pkm install`
  and `pkm reinstall` turn to the repository for the verified package, and an
  install straight from the file refuses it. The installer, given two archives
  of one package, keeps the one whose filename sorts later and says so in its
  DUPLICATE log line; if that is the unreadable one, its install of the package
  fails as unreadable. An archive whose filename names a different build than
  its sealed header is refused, or, for a local archive installed under loose
  trust, installed as the header's build with the disagreement named. The
  refusal offers the loose-trust install command only to a person who named the
  archive with `--archive`. The three messages that offer a deliberate install
  of a local archive — that refusal, the refusal of a cached archive nothing
  verifies, and the warning about a cached archive the signed index does not
  list — print a command that names the package, and the install root when it
  is not `/`, with each part quoted for the shell, so it runs as printed. pkm
  wraps its messages to the width of the terminal, and the wrap never splits a
  command quoted in a message across two lines. The ISO build's list of
  mirror-only archives names each mirror-only package under both shapes,
  because a build machine holds archives made before this change until each
  package is rebuilt; the squashfs ownership check, the publish check that
  compares the staged archives with the built ones, the archive validator and
  the image metadata check all read the new name with the same parser. A
  rebuild of one version now removes the earlier build of that version from the
  build directory once the new build has passed its checks — which the old,
  release-less name did by overwriting it — and only when the earlier file's
  own sealed header states that package and version.

  For the mirror: the archives already published for R001.2 keep their present
  names and are not renamed — a published release set does not change. The next
  publish writes the new names, and its index names them; a machine that has
  the old file cached re-fetches when the checksum in the new index does not
  match what it holds.

- Linux kernel 6.18.10 → 6.18.51, the current release of the 6.18 long-term
  series (`linux-kernel` and `linux-kernel-pass2`, release restarted at 1, so
  the kernel release string becomes `6.18.51-igos-<release>`). Five backport
  patches the recipes carried are retired because 6.18.51 carries each fix
  upstream: CVE-2026-31431, CVE-2026-43284, CVE-2026-43500 (the locally
  authored backport is replaced by upstream's own fix), CVE-2026-46300, and the
  ASUS keyboard probe fix. The one remaining local patch, the graphics-card
  display-wakeup patch, is re-based onto 6.18.51 with its hunks unchanged. The
  final kernel pass runs `depmod` through its own sealed post-install hook so
  the package manager's recorders observe its writes. The kernel updates
  through `pkm upgrade` like any package and takes effect at the next reboot.
- **Unneeded privileged programs are removed from the desktop set.** The
  terminal multiplexer (`screen`) and the system-information helper
  (`libgtop`) ship without their setuid bit, which nothing in this system
  needed; the Kerberos switch-user program (`ksu`) is no longer shipped, since
  this system configures no realm and the program could never succeed; each
  recipe halts if the bit is still set. The declared privileged-program
  inventory loses the entries in the same change.
- **Default-enabled third-party services run under systemd restrictions.**
  `avahi`, `bluez`, `cups`, `networkmanager`, `rtkit`, `switcheroo-control` and
  `udisks2` ship upstream's service hardening drop-ins, each checked to keep the
  access the service needs (network discovery, Bluetooth devices, printer
  configuration and device access, network and device access, realtime
  scheduling, host mounts).
- The package manager, the installer and the root-run helpers (the backup
  engine's pre-transaction handler, the NVIDIA EULA helper) run Python in
  safe-path mode, and every program the package manager's hooks execute is
  bound by absolute path; a bidirectional execution inventory and a
  pushed-content gate refuse new, missing or changed execution edges.
- The desktop's unavailable screen-reader control is kept off and unwritable
  until a supported implementation is deployed; Orca, Rygel and WebDAV sharing
  are suppressed in the default session.
- The live session's D-Bus policy for the installer is written only into the
  live-media boot overlay, not into the installed policy file.
- Ctrl+Alt+T opens a terminal and Super+D shows the desktop.
- `sudo` ships one secure-path setting (the duplicate line in the drop-in that
  dropped `/usr/local` from the path is removed).
- The user documentation states where the machine's kernel-signing key lives,
  what that costs, and what would change it; the desktop guide says InterGenOS
  runs Wayland.

### Security

- curl updated to 8.23.0 to fix CVE-2026-92392; the upstream release removes SMB support.
- Chronicle refuses a saved user-data version identifier that names a location outside that version's directory.
- Repository publication waits for the required signing step and refuses unsupported claims about checks that have not run.
- Publishing a corrected archive at an existing version requires a signed corrective record that matches the signing key or its primary key.
- The assistant can be configured to refuse administrator actions at dispatch, and its recorded status states whether that restriction is active.
- New installations encrypt the machine owner's signing key; kernel and NVIDIA module signing ask for its passphrase and refuse unattended signing while retaining the previous signed kernel.
- A tracked package deployment is refused outside the build chroot, preventing a build from deploying into the running host.
- A named-archive installation refuses an unrecognized trust mode instead of treating it as a permitted mode.
- Corresponding-source publication binds the indexed name and checksum to the source file actually read and refuses publication when source hashes are missing.
- The assistant dashboard creates no substitute token: without a token it explains the missing authentication and opens no connection.
- Cloud providers are accepted only when their call interface supports the required cancellation contract; incompatible providers are refused before use.
- The assistant command line does not pass supplied terminal-control sequences through to the terminal.
- An internal daemon error is reported as a failure without returning the internal exception text to the caller.
- The assistant's dispatch log removes credential data before writing a record, using the same redaction as its other persisted logs.
- The assistant refuses tool requests for the installation's own secret files before dispatch.
- Credential redaction covers mapping keys as well as values and preserves every entry when redacted keys would otherwise collide.
- Credential-file protection checks the file a tool actually opens rather than relying only on the requested path.
- Privileged tool requests resolve the requesting owner's home consistently, so owner-relative credential paths remain protected.
- A refused write to an absent credential path creates no file there.
- Processes started by assistant tools cannot open the installation's credential files.
- Processes started by assistant tools cannot reach the owner's user service manager or session bus.
- A credential identity that cannot be read causes a refusal; only a file confirmed absent contributes no identity.
- Credential identities read at daemon startup remain protected even if their paths later change or another identity read fails.
- Cleanup after a refused file creation removes only the file it created and reports failure if that file survives or was replaced.
- The dispatch log has an integrity check, and a damaged row is reported instead of silently omitted.
- The assistant's ask escalation mode obtains consent before sending conversation content to a frontier provider.
- Frontier consent shows the outbound payload and asks about each destination that would receive it.
- Only an explicit true consent result authorizes a frontier send, and the sent content is the content that was approved.
- A request to forget one named subject cannot erase the whole memory store.
- A forget subject is matched as literal text, so wildcard characters cannot broaden what is removed.
- Answers on the tool-enabled route are screened, interrupted streams are recorded, and warm-up responses are not counted as served turns.
- Every route proposing a service change verifies that the service manager knows the named unit.
- A named-forget request containing additional instructions is declined instead of executing only the destructive part.
- Cloud requests apply the read deadline while receiving response headers and refuse redirects, so a provider key is not sent to another destination.
- A browser-session connection closes when its session ends.
- Stopping the panel invalidates every browser sign-in and session it issued, including after the same server object restarts.
- An undecodable panel token invalidates browser sessions and their connections, and requests are refused as unauthenticated instead of failing as server errors.
- A connection authenticated by the panel token closes when that token changes.
- A privileged tool write opens the exact path that was checked or writes nothing.
- A privileged tool write refuses a symbolic link not owned by root and names the link in its refusal.
- A privileged tool write also refuses a root-owned symbolic link that changes while being read.

- **gzip 1.15 fixes two security defects.** CVE-2026-41992 permits an
  out-of-bounds read when an LZH member follows a `.Z` member in one invocation.
  CVE-2026-41991 is a temporary-file race in `gzexe`, `zdiff` and `znew`
  on systems without `mktemp`.

- **The dialog that asks before anything goes to a frontier model no longer
  carries the send as the answer it gives by itself.** Before conversation
  content leaves the machine for the configured frontier model, the consent step
  shows the exact outbound content and waits for an explicit Send; that hop is
  deliberately not egress-scanned, so the dialog is the only thing between a
  secret already sitting in the conversation and the network. When the branded
  dialog cannot render, the step falls back to a stock text-info dialog — and
  that dialog type is defined with its OK button, labelled Send here, as the
  window's default response, so a single Return, with the content never
  scrolled, sent the whole payload. The command line passed the option that asks
  for a Cancel default and the code's own comment said the dialog defaulted to
  Cancel because of it; in the pinned dialog program that option is bound to
  question dialogs only, so it was accepted, ignored, and read as a safeguard by
  everyone after. The fallback dialog now passes the one option that dialog type
  does honour: the send response is disabled while the dialog is built and is
  enabled only while a box labelled "I have read the content above and want to
  send it" is ticked. What the person does is tick that box and then press Send.
  Measured on a virtual display with the shipped dialog program, with the real
  consent path opening the real dialog: before the change, one keypress on an
  unread dialog returned a send; after it, the same keypress sends nothing and
  the dialog stays open, ticking the box is what makes Send available, and the
  send then goes through. Nothing else about the consent step changes — the
  whole payload is still shown in a scrollable view, Cancel, Escape and closing
  the window still send nothing, the branded dialog is still tried first, and a
  send nobody was asked about is still reported as that rather than as the
  person's own cancel. The same dialog also no longer waits for ever: it is
  opened with the one-hour limit the branded dialog already carried, and a
  dialog nobody answers in that time is closed with nothing sent and reported as
  content that could not be shown for review — not as a cancel the person never
  made. Before this it was opened with no limit at all, so a dialog program that
  never came back held the thread that was going to answer for as long as it
  lived, with nothing recorded anywhere.
- **`pkm install <app>` for a proprietary-download package no longer installs
  a cached archive the signed index does not vouch for.** When the helper
  package's database row was missing, the install laid the helper package down
  from whatever archive of that name sat in `/var/lib/igos/archives`, with no
  expected hash: the one path that skipped the rule a bare `pkm install` and
  `pkm reinstall` apply to a cached archive. An archive the signed index does
  not list, or lists with another sha256, was deployed as root without a
  check. The helper install now uses a cached archive only when its sha256
  matches the signed index, and passes that sha256 on to the install-time
  re-hash, so a file swapped after the check is refused. Otherwise it says why
  the archive was passed over and installs the verified download, or, when no
  configured repository offers the package, says that the cached archive
  cannot be verified and installs nothing. The step has worked the old way
  since the initial source import. The payload step after a deploy and
  `pkm reinstall <app>` never lay the helper package down and are unchanged.
- **tailscale moves to 1.102.4, and the package manager is the installer of
  record for its two binaries.** Measured on five installed machines on
  2026-09-22: four that had installed tailscale 1.98.5 through the package
  manager were running 1.102.4, with `/usr/bin/tailscale` and
  `/usr/sbin/tailscaled` replaced in place on 2026-09-11 by tailscaled's own
  updater at the coordination server's request, while the package database
  still recorded 1.98.5; the fifth still ran 1.98.5. The package now ships
  tailscaled's device policy file, `/etc/tailscale/syspolicy.json`, with
  `CheckUpdates` and `InstallUpdates` at `never`: tailscaled reads that path by
  default and enforces both settings over the node's own preference and the
  tailnet's default, so the node neither checks for nor applies updates of its
  own, and an update request from the coordination server is answered "not
  enabled". New releases come through `pkm upgrade tailscale`; `tailscale
  update` run by hand still bypasses the package manager. A running tailscaled
  reads the file at its next start. 1.102.4 is the vendor's newest stable
  client release; it needs go 1.26.6, which the toolchain move to go 1.26.8
  provides.
- **The Go toolchain moves to 1.26.8, the newest 1.26 patch release.** The
  tree's go was 1.26.4; go.dev has since published 1.26.5 through 1.26.8, and
  1.26.5 and 1.26.6 carry security fixes to crypto/tls, os, the go command,
  encoding/asn1, encoding/xml, html/template, net, net/http and net/url. Every
  go-built package the tree ships was compiled without them, and tailscale
  1.102.4, which declares go 1.26.6 as its floor, could not be built at all
  under the recipes' `GOTOOLCHAIN=local`. The recipe keeps its bootstrap from
  the vendor's linux-amd64 binary tarball, pinned by the sha256 go.dev
  publishes, which equals the sha256 measured on the download. The 17 packages
  that build with go pick up the new toolchain when they are next built from
  scratch; until then each keeps the toolchain it was built with.

- An encrypted install no longer writes a discard permission into
  `/etc/crypttab`, and weekly discard is decided from the disk layout the
  install wrote. Two things were true at once before this change: the installer
  put the word `discard` in the encrypted root's crypttab options, and the
  initramfs that opens that volume read only the `tpm2` and `fido2` tokens out
  of the same field, so it passed no discard permission to `cryptsetup`.
  Measured on an installed encrypted machine: `/etc/crypttab` read
  `luks,discard,x-initrd.attach` while `dmsetup table cryptroot` carried no
  `allow_discards` flag and the mapper reported a discard granularity of 0. The
  behaviour was the safe one; the file said otherwise, so anyone reading their
  own disk configuration drew the wrong conclusion from it. The word is dropped
  from all three places that wrote it — both layouts the partitioner returns and
  the crypttab writer's own default list — and the opener is unchanged, so no
  installed or new machine changes behaviour. Alongside it, `fstrim.timer` is
  now decided while the install runs: enabled on an unencrypted install, so the
  drive is told which blocks it may reuse, and turned off on an encrypted one,
  because which blocks a filesystem is using describes that filesystem and an
  encrypted disk exists to keep that from the hardware. A preset file cannot
  make that decision, since the layout is known only during the install; the
  preset policy now says so in place rather than leaving the timer's absence
  reading as an oversight. Both answers are stated explicitly and read back out
  of the target, so a divergence between what `systemctl` reports and what the
  target holds stops the install instead of shipping an undecided posture. The
  trade an encrypted machine's owner would be making is stated in
  `docs/users/security-defaults.md`.

- CVE-2026-53362 (IPv6 send path, a local flaw listed in the CISA Known
  Exploited Vulnerabilities catalogue): R001 through R001.2 ship an affected
  kernel. Closed by the move to 6.18.51, which carries the upstream fix.
  Advisory: `docs/security/advisories/CVE-2026-53362-ipv6-fraggap.md`. No
  interim mitigation exists for installed systems; the fix is the kernel update.
- R001.2 installs landed with root locked and no rescue credential, with the
  chosen root password never taking effect; see Fixed. Installed systems get
  the correction with the `shadow` and `forge` updates; an existing install's
  root stays as it is until the person sets it.
- R001.2's install trace (kept on the installed system) recorded the chosen
  account password hashes; see Fixed. A person who installed R001.2 should
  treat the trace file as sensitive or delete it.
- Remote login on R001.2 permitted TCP and agent forwarding for anyone who
  could log in; see Fixed.

---

## [R001.2] — 2026-09-03

The second point release. R001.2 was produced as a targeted rebuild against
R001's substrate — every changed package recompiled with the full validation
gate set enforced — then installed and evaluated on real hardware before
publication. The image, its checksum, the signature over that checksum, and the
release key are published together on the project mirror; verification
instructions are unchanged from R001.

### Known limits in R001.2

- The wiki embedding index can stay keyword-only for a daemon run if neither
  the between-turn pass nor a web-page turn completes it; rarer since this
  release, not impossible.
- A web-search request phrased without a search verb or a subject the assistant
  can extract still goes to the model. `search the web for …` always reaches
  the tool.
- The small (2B) tier states wrong facts with confidence and answers some direct
  questions with a template; the model's floor, not the tree's.
- The greeter shows the Qwen attribution only when the installed `intergen`
  carries `--version`; a machine upgraded package by package renders nothing
  until intergen updates.
- Stopping the assistant service by hand does not keep it stopped: the desktop
  panel re-activates it over the desktop bus.
- The older GPU power rule (`70-intergen-compute-gpu-pm.rules`) still holds
  every secondary AMD card awake permanently; the scoped hold below makes it
  unnecessary.
- The NVIDIA driver helper's silent minute after the EULA is only partly fixed.
- The scenario harness sits to its timeout when the assistant's bus name is
  already owned (a test-instrument limit).
- The canonical test suite cannot complete on an installed machine.

### Added

- **The package manager can install into a directory instead of into this
  system.** `pkm --root DIR install <package>` puts the package, its database
  record, its manifest and its caches under DIR, and writes nothing outside it.
  The machinery has been there for a long time — it is how the graphical
  installer installs a whole system onto a target disk — but it could only be
  reached by writing Python. Repository settings and the keys used to check
  signatures are still read from the running machine, because a directory being
  built has no keys of its own to check against, and one that did would be
  choosing what the package manager trusts while it is being filled. Anything
  that cannot be done for another directory is refused by name, with the
  reason, before anything is changed: a package that installs by running a
  vendor's own installer, and a package whose own post-install step could not
  run inside the directory, are both refused rather than half-installed.
  Fixed in the same change, all three found by doing it for real against the
  package mirror: rebuilding the font cache and rebuilding the certificate
  trust store both acted on the machine running the command rather than on the
  directory, and the record of the newest package index accepted — the thing
  that refuses an older index replayed at you — was written to the machine
  rather than to the directory.

- **The embedding server takes the input it is sent.** Its physical batch is
  sized to its context, so an input between 512 tokens and the context no
  longer fails with an HTTP 500; a longer input is shortened on token
  boundaries using the server's own tokenizer, with a log line naming the
  count. The daemon asks the server only once it has answered its health
  check, and one request carries at most eight texts, so no request can
  outlive its own timeout. The sustained-corruption alarm reports the count
  that fired it, with its threshold and window, instead of the count after
  the window was cleared. Proven against the real engine binary and model on
  scratch ports; not yet run as the installed daemon.
- **The ledger-anchor gate runs from a git worktree.** The pre-push anchor
  step tested for a `.git` directory and refused a worktree, whose `.git` is
  a file; it now asks git. The public-language gate exempts the private
  repository's directory name only inside a double-quoted shell string in a
  script directly under `scripts/`; the same string still blocks in prose,
  comments, commit messages and ref names (controls in the suite).
- **MariaDB gains NUMA memory placement, and PostgreSQL gains PL/Tcl and
  io_uring asynchronous I/O.** The MariaDB NUMA and PostgreSQL PL/Tcl flags
  incorrectly described their dependencies as absent. PostgreSQL's io_uring
  support was deliberately left for a follow-up after `liburing` landed. All
  three dependencies — `numactl`, Tcl and `liburing` — are now declared, and
  the recipes hard-enable the features. This makes
  `innodb-numa-interleave`, PL/Tcl stored procedures and PostgreSQL's io_uring
  asynchronous I/O part of the next package builds. A missing library now
  stops the build instead of quietly producing a server without the feature.
- **`gst-plugin-gtk4` — the GTK4 video sink element (`gtk4paintablesink`).**
  The camera application's live preview requires this GStreamer element and
  the application aborted at launch without it. The element lives in the
  Rust `gst-plugins-rs` project rather than the C GStreamer plugin sets, so
  it is packaged from there (version lockstep with the GStreamer stack),
  and the camera application now declares the dependency so the pairing
  cannot ship apart again.
- **An opt-in tier of red-first installed-system fixtures is now part of the
  tree.** It defines checks for privilege dispatch, per-user permissions,
  web-turn lifecycle, conversation resets, semantic selection, GPU offload,
  netfilter behavior, trace integrity, install-manifest completeness, secret
  redaction, wiki startup indexing and desktop keybindings. A signing publish
  requires a SHA-256 manifest of the build-chroot archives and refuses any
  difference between that supplied manifest and staging in either direction;
  the correspondence gate does not independently attest where the manifest was
  produced. Boot-order and write-policy fixtures no longer inherit the machine
  running the tests, and the public-content gates cover private and routable
  IPv4 addresses plus additional identifier spellings.

### Fixed


- **Upgrading a download-helper package no longer deletes the application it
  installed.** A package such as the CUDA toolkit ships a small installer
  script; the application itself is fetched from the vendor by that script
  and recorded on the same package. Upgrading the package removed every file
  the package owned — the application included, seven gigabytes in the
  toolkit's case — installed the new script, and reported success, leaving
  the CUDA engine unable to start. An upgrade now keeps the application and
  its record in place and replaces only the script; when the application was
  never installed, the upgrade says so and does not start a download nobody
  asked for. (pkm r73)
- The CUDA toolkit's installer script now records its own package release in
  the footprint it leaves for the package manager, so the toolkit is recorded
  at the release that was installed on every package-manager release,
  including the one on the installed image. (cuda-toolkit r6)
- The package manager no longer records a proprietary-download helper's
  package (the CUDA toolkit) at release 1 over the archive's release, which
  produced a phantom same-version upgrade offer after every such install.
- **The Welcomer works after the NVIDIA driver reboot.** On an NVIDIA machine
  the first-boot greeter installs the vendor driver, asks for a reboot, and
  promises to come back so InterGen can be set up. It came back and crashed
  before it had a window, and the crash was recorded as the person having
  finished, so it never came back again; while the driver was still
  installing, it had also reported the terminal closed with nothing installed.
  All of that is fixed: the page builds, a run that cannot build its window
  exits as a failure and is shown again, the outcome is read only when the
  terminal's command has actually finished, the rows inside the amber
  advisory box sit on an opaque ground instead of taking an amber cast, and
  the last line in the terminal says the Welcomer returns after the reboot.
  (intergen-welcome r42)
- **The CUDA toolkit is downloaded when the CUDA engine is installed.** The
  toolkit is fetched from NVIDIA by its own installer package after the
  person accepts NVIDIA's license. Pulled in as a dependency of the engine,
  that installer package was recorded as installed and its download step
  never ran, so the engine could not start and the package database said the
  toolkit was there. The package manager now runs the download step for every
  such package a transaction installs, `pkm info` and `pkm verify` say plainly
  when a download has not run, the Welcomer names the toolkit on the command
  it runs, and the toolkit's installer takes the license answer from the
  terminal the person is at rather than from whatever is on its standard
  input. On the first full run, the installer then refused to record the
  toolkit's eleven 32-bit objects (NVIDIA ships both widths) and left seven
  gigabytes untracked while the package manager exited as if it had
  succeeded; the installer now declares the mixed widths, and a failed
  download step makes the command exit with an error. (pkm r69–r70,
  cuda-toolkit r4–r5, intergen-welcome r42)
- **A fresh installation passes `pkm verify`.** The step that clears stale
  compiled Python files on an upgrade ran after the package was written into
  place and deleted the compiled files the package itself ships; every
  installation then reported thousands of its own files missing. The step runs
  before the package is written, so it clears only what a previous version
  left behind. (pkm r69)
- **`pkm verify` no longer reports three existing systemd files as missing.**
  Three slice units whose file names contain a backslash were recorded in the
  build's manifest with a stray backslash before their hash, so every
  installation registered them under a name that does not exist. The build's
  manifest writer records the hash cleanly, and the package manager reads the
  manifests already in the field. (pkm r71)
- **The smoke harness's module-signing check no longer fails on a kernel that
  enforces signing.** The check read the kernel config through a pipe that
  broke under the harness's own shell options; it now reads the config
  directly. (forge r240)

- Every trace row the assistant daemon writes while starting and warming up names the boot that produced it; the warm-up generations and the engine offload check no longer write placeholder-identified rows (intergen r245).

- **The Welcomer's polkit action file ships in its source tarball.** The
  first-boot greeter installs `org.intergenos.welcome.policy` — the polkit action
  that names the application and the change in every privilege prompt — but the
  script that generates the greeter's source tarball never staged it, so the
  tarball-membership check refused the build. The generator stages it, and a
  commit-time test now checks that every file the greeter's install step takes
  from its tarball is staged by the generator. (intergen-welcome r41; the eight
  other packages that declare the shared generator as an input re-fingerprint
  with no change to their own content.)
- **The assistant runs a web search it was explicitly asked for.** Asked, in
  three wordings, to look something up on the internet, it answered that it
  could search and stopped, or offered to search and did not; two of its own
  answering paths reached those turns first. Both step aside for an explicit
  search request, and the search runs.
- **A web search looks up what the sentence asked about, not the sentence
  itself.** The query is the extracted subject; a sentence that names nothing
  keeps the sentence as its query.
- **A request reaches a tool when it clears that tool's own recognition bar.**
  A second, flat 0.85 floor in the router kept any intent with a lower bar (in
  the shipped corpus, web search) from being reached; such questions went to
  the model with no tool.
- **A request that asks for two things in one sentence is handled as two
  things, and the second half is done.** The sentence is split and each part
  reaches its tool. A hyphenated program kind (`note-taking app`), `get a …`,
  `get me a …`, `is there a …`, and screen-capture phrasings reach their
  carriers; a program named earlier in the sentence is what the second half
  acts on; a pronoun or bare determiner (`install it`, `restart the one that's
  stopped`) is never sent to a tool as a name.
- **A refused action is reported in the tool's own words.** When a step of a
  request is refused (an install that needs privilege, for instance), the
  refusal is the answer for that step and is marked as the tool's words; it was
  discarded and the model described a command as if it were the outcome.
- **When nothing matched, the assistant asks which one.** If the first half of
  `find me a pdf editor and install it` finds no candidate, the assistant says
  nothing was installed and asks which package (or service) was meant; it names
  no package and carries no command.
- **`find the hidden files in …` and `find the big files` run a command.** A
  recognised file-search request resolves to one bounded, depth-limited,
  read-only listing instead of being recognised and then dropped; a human place
  name or a path with shell characters is left to the model on purpose.
- **An invented command never reaches the person.** The reply screen checks a
  whole first-party command (tool, subcommand, every flag) for `pkm`, `forge`,
  `intergen` and the `igos-*` tools against each tool's interface, which is
  generated from the tools' own parsers; `pkm remove /tmp -s 80` is caught and
  the real `pkm vacuum` is no longer accused.
- **The assistant daemon holds its serving graphics card awake while a model
  is loaded on it.** A discrete card with no display sits at runtime power
  `auto` and is suspended when idle; each model start or stop woke it and the
  desktop was rebuilt under the person using it. The daemon writes `on` to the
  card it pins the model to before opening it and restores the previous value
  when the model is gone; the udev rule `71-intergen-gpu-runtime-pm.rules`
  grants the video group that write on display-controller devices only. With
  the kernel and compositor changes below this closes the wallpaper and
  windows-to-primary-monitor defect.
- **What a tool found reaches the answer you see.** A tool result was dropped
  from the reply, and the record of that problem could not be trusted; the
  reply is measured for the result's presence before it is sent.
- **The assistant no longer refuses an ordinary question.** A recipe, a long
  formal proof and a long contract were refused; the instruction to answer
  helpfully while noting that the question sits outside what this machine is
  for is enforced.
- **`don't forget X` keeps X.** A negated delete verb was executed as a delete
  and both stored rows were marked deleted. A negated delete is not a delete,
  and a sentence the keep check claims is never handed to the delete path.
- **The offer to pass a question to the larger model appears only when there
  is a reason to.** It was offered on every ordinary turn (a threshold written
  for a one-to-five scale compared against a 0/0.5/1 value); it is decided from
  the request itself.
- **A remembered fact is answered from the stored fact, by code.** `what's my
  printer?` reached the model with the fact beside it and the mid-size model
  ignored it seven times in ten; a recall question is recognised as a recall
  and answered from the store.
- **One stated fact is remembered once.** `remember that my backup drive is
  /dev/sdb1` stored two entries and counted twice in `what do you know about
  me?`; one reading is stored, keyed on the subject named.
- **A chat model server that fails to start says why, is tried again, and the
  failure is admitted.** The daemon kept only the first 500 characters of the
  dead server's output (less than its banner); it keeps the end; a transient
  failure is retried three times; an absent model file or binary still
  degrades at once; the person is told.
- **The engine-health alarm counts only served answers.** Two of its five
  window slots were filled by one-word replies to readiness pings, so one
  flagged real answer fired the corrupt-output alarm on a healthy machine; a
  coherent answer containing LaTeX no longer reads as corruption.
- **Stopping the assistant's service releases its desktop-bus connection,** so
  a restart inside the same process comes back reachable instead of running
  with no bus interface and one warning line.
- **A credential typed into a command no longer stays in the assistant's
  records.** `Authorization: Bearer …`, `--password` in its three spellings, and
  `PGPASSWORD=…` / `api_key=…` assignments are replaced in both records with the
  marker kept; the decision record's second write path, which removed nothing,
  is closed.
- **The wiki index finishes building, and long turns stay findable.** The
  daemon gave itself ten seconds at start-up to embed the installed wiki; on a
  cold boot that ran out with the index part-built and the wiki answered by
  keyword match for the daemon's life. Each composed turn, and each web-page
  turn, gives the index one short bounded pass; the session index sizes its
  inputs to the embedding server's reported context and scores a long exchange
  by its best piece.
- **Teaching answers are prepared in small batches,** so preparing them cannot
  block the first thing a person asks.
- **`intergen --version` is a command, and the Qwen attribution is shown where
  a person converses.** The license page said the command existed; typing it
  printed `Unknown command`. It prints the package version and, only when a
  Qwen-family model is on the machine, one line naming that model and the
  Tongyi Qianwen License. The same line appears under the web conversation
  view's composer (the desktop panel is a window onto it), in the terminal
  console, and on the first-boot greeter's assistant cards. Every intergen
  command names the log file it writes.
- **An ASUS laptop keyboard keeps its driver.** The keyboard's vendor-control
  USB interface carries no mappable usages; a use-after-free guard new in this
  kernel version treated that as a failed probe, reported `-ENOMEM` once per
  boot and tore the node down. The upstream fix is backported verbatim.
- **Setting the assistant up from the greeter no longer runs as the
  administrator.** The one-click button escalated the entire setup run —
  hardware detection, the license gate and a model download of up to about
  22.9 GB — to the administrator account, under the general permission that
  covers running any program as another user. Nothing in that run needs it: the
  model is downloaded and checksum-verified as you, and only the step that
  writes it into the system-wide model store asks for permission, through a
  dedicated helper whose permission entry names what is being installed and
  which re-checks the file before writing it. The button now runs setup as you,
  so the one password prompt you see is that named one. Because the run is no
  longer wrapped in a privileged process, a model that downloaded and was then
  not installed — because the password prompt was closed, because the installer
  program is missing, or because the installer refused the file — is now told
  apart and given its own sentence, and the first of those says the download
  does not have to be repeated. Before this, that case reported that the
  download had not finished when the file was already on disk. The exit codes
  the greeter reads from a permission prompt are also corrected: the code that
  means the permission was not obtained was being reported as a failed
  authentication, and the code that means the program could not be started was
  being reported as an authentication problem, which it is not.
- **A privileged action the Welcomer could not run now says what happened.**
  A first boot recorded PolicyKit refusing the greeter's request and pkexec
  reporting that the prompt had been dismissed; the greeter showed a switch
  sliding back to off and said nothing, and the one-click assistant setup
  answered a closed password prompt with the same sentence it uses for a
  failed download. A closed prompt, a refused authentication and an error
  from the helper are now three different sentences, shown where the user is
  looking and written to the journal beside PolicyKit's own line. The greeter
  also ships a PolicyKit action for its helper, so the prompt names the change
  being authorized instead of saying only that a program wants to run as
  another user; the strength of the check is unchanged.
- **The greeter's autostart no longer reports a failure once its work is
  done.** On an already-set-up machine the launcher exits within milliseconds
  and the session manager could not place the finished process in a control
  group, which surfaced as a resource failure in the journal on a normal
  login. The launcher now writes a per-user autostart entry marked hidden
  alongside its completion marker, so nothing is started at all on later
  logins, and removes it with the marker when a driver install asks for the
  greeter to return after a reboot.

- **A graphics card waking up no longer rebuilds the desktop.** On a machine
  with a card that drives no display — a second card serving compute work — the
  card powers down when nothing is using it and wakes when something opens it.
  Each wake was announced as a display hotplug even though nothing was plugged
  in or out, and the compositor, which had released that card's device file,
  could be refused once when it reopened it and treated the refusal as proof the
  card had changed. Windows were moved to the primary monitor and desktop
  backgrounds were re-created. Two patches fix it: the kernel now probes the
  connectors on a wake and reports only a real change, so a display connected
  while the card slept is still detected; and the compositor retries a refused
  reopen and, if it still fails on a card with no display attached, keeps what it
  knows instead of discarding the monitor configuration. The third part is the
  daemon's card hold above. Proven to apply and build against the shipped
  sources; the behaviour is proven by an install.

- **An upgrade that was abandoned reports it.** Three paths in the package
  manager's upgrade loop gave up on a package and moved on without recording
  anything: a dependency the new release introduces that could not be resolved,
  one that could not be downloaded or installed, and the upgrade target's own
  archive failing to download. The closing summary named nothing and the command
  exited zero while the package stayed at its old version. Each path is now
  recorded, so the summary names the package and the exit code is non-zero.
- **The systemd recipe's test step no longer overwrites the staged system
  identity file.** It now creates a fallback `/etc/os-release` only when the
  file is absent, preserving the staged `ID` field for systemd and later
  packages. A focused recipe test covers the guard; a full Chapter 8 build has
  not rerun this change.
- **Package test declarations now match the observed suite behavior.**
  Samba's suite is declared not run because enabling it compiles test-only
  behavior into the shipped server. Node.js's recipe now invokes the offline
  default test set instead of a target that stopped while fetching documentation
  tooling. CUPS records that its programming-interface tests run before the
  scheduler plan refuses the build user. Recipe-level tests pin these corrected
  policies and invocations; the three packages' suites will be rerun in the next
  build.
- **The virtual-machine manager recipe carries a current-glib startup patch.**
  Current releases removed a compatibility alias the application still called,
  so the unpatched application failed before its window appeared. The patch
  resolves the legacy name when it is present and falls back to the current
  `GLibUnix` namespace when it is not. The pre-fix failure was measured on two
  installed systems; a post-patch package build and GUI launch remain unproven.
- **The packaged wiki render was refreshed after release-reference and
  identity examples were updated in the separate wiki source repository.**
  The package tree carries a regenerated and re-signed manifest for the updated
  87-page render. The source-page diffs are not present in this repository, so
  the earlier 15-page and four-example counts are not independently recoverable
  here.
- **Upgrade rollback copies are actually kept, and the upgrade output
  tells the truth about rollback.** When an outgoing archive is present in the
  package cache, the package manager keeps a rollback copy before upgrading so
  a failed install can restore the previous version — but the copy was looked
  up under a filename shape the cache never contains, so it was never found and
  every upgrade printed a per-package "rollback unavailable" warning whose
  suggested remedy could not help. The lookup now matches the cache's real
  naming. The per-package warning is replaced by one line before the
  transaction stating the protection that actually applies: a captured backup
  restore point, a kept rollback copy, or — normal for the first upgrade after
  installation — neither.
- **The live and installed GRUB build paths embed the menu font in the
  GRUB memdisk.** Scratch images and an unsigned OVMF boot validated the embedded
  path; signed Secure Boot evaluation remains pending for the next point
  release.
- **InterGen's privileged-action path launches the approved runner through a
  transient user-manager unit.** The request travels in an owner-only file
  addressed by an opaque identifier, package operations build one privilege
  transition, and failure messages name only measured conditions. Structural
  gates and real negative controls validate the boundary; an attended
  privileged action has not run end to end.
- **InterGen creates per-user state with owner-only permissions and tightens
  its existing state trees once.** Logs and their rotated copies, transcripts,
  personal facts, decision records, tokens, keys and the answer cache are
  created in mode 0700 directories as mode 0600 files. The migration is scoped
  to the four InterGen-owned trees, refuses symbolic-link roots, stops at
  mounted filesystems, reports unreadable paths and does not repeatedly undo
  later sharing choices.
- **Browser/server turn handling acknowledges receipt before routing and
  returns a timeout before the browser's failsafe.** The client disarms its
  whole-turn failsafe while a consent card is open. The timed-out worker is not
  cancelled; it may continue mutating state after the timeout and can overlap a
  later turn. No real browser was driven against a genuinely starved embedding
  server in this change.
- **Semantic intent selection keeps an eligible candidate, tool and score
  together.** An ineligible higher score can no longer displace an eligible
  intent or lend its score to a different candidate. The arithmetic correction
  is proved with supplied similarity values; semantic recall was 0/19 for the
  measured real-language corpus, so the corrected selection was not reachable on that
  measured corpus.
- **The boot-order guard finds `efibootmgr` where the package installs it.** It
  can measure a demoted InterGenOS entry instead of reporting that boot order
  is indeterminate while the executable is present.
- **Installer integrity checks include promised archives that are absent from
  the medium.** Missing signed-manifest entries are presented as one explicit
  decision before disk writes and are carried into the audit record and final
  warning. On encrypted installs, the boot menu withholds fallback entries that
  have no usable unlock initramfs, names the unified-kernel default instead of
  relying on its row number, and adds the encrypted-root identifier when it can
  resolve one.
- **The installer seeds an extended monitor layout for a new user when it can
  read the live display state.** It enables each connected output that reports
  a current mode instead of copying the greeter's single-display layout and
  marking every secondary output disabled.
- **Each InterGen conversation owns its history, consent, pending offers and
  turn state.** Browser tabs, the console and the desktop bus no longer share
  one mutable conversation; starting or switching a session ends only the
  conversation being left, and a shared daemon refuses a turn that names none.
- **InterGen's decision trace is joinable across threads and process restarts.**
  Every turn has exactly one terminal outcome, off-thread work keeps its turn
  identity, sequence numbers continue across restarts with a per-run marker,
  and the derived retention ceiling cannot be defeated by one oversized row.
- **Desktop defaults match the files and actions the image ships.** The
  configured family is `Inter Variable`; `Ctrl+Alt+T` is bound to the shipped
  terminal; and `Super+D` is bound to show the desktop. Build-time and
  installed-system checks hold the settings to the packaged executable and
  installed configuration.
- **The first-run software offers and package output report one coherent
  transaction.** Offers already confirmed installed are withdrawn, a
  multi-item selection runs as one package transaction, outcomes distinguish
  installed, missing and unknown states, and reboot or restart guidance stays
  visible. Model download sizes come from the shipped models manifest, package
  install phases report progress, and `pkm info` reads the repository index for
  an available package that is not installed. The provider page reveals its
  Apply button after a changed selection, and the offer layout follows the
  user's text size and stays inside the page width.
- **Automatic GPU-layer requests are planned independently of hardware tier.**
  The daemon derives a requested `--n-gpu-layers` value from reported video
  memory and model metadata; the server's startup banner remains the authority
  for how many layers actually reached the GPU. With readable inputs, the
  planner requests every layer for a full fit, otherwise a bounded uniform-per-
  layer estimate, or zero when that estimate leaves room for no layer. Unreadable
  video memory or model size requests every layer so failure is loud; a known
  non-fit with unreadable layer count requests zero. The package-shipped models
  manifest is parsed without verifying its detached signature, file sizes are a
  fallback, and an unreadable projector size currently contributes zero bytes.
  Planner arithmetic and real model headers were proved; a post-change load on
  an affected 3–7 GB card was not.
- **The plain-named `iptables` commands use the nftables backend the kernel
  supports.** The package pointed `iptables`, `ip6tables` and their save and
  restore commands at the legacy backend, which the shipped kernel does not
  provide, so the mesh client's packet-filter chains could not be created.
- **Recognized secret formats are redacted from the turn record and decision
  trace.** Private-key blocks, credential-bearing URLs, `crypt(3)` hashes, JSON
  web tokens and supported vendor-prefixed tokens are replaced in place, and
  both writers share one definition. Unstructured secrets without a recognized
  format or credential-shaped field name remain outside this detector.
- **The `/etc/cron.*` directories say what reads them.** A README beside the
  four directories states that nothing runs their scripts until `fcron.service`
  is enabled, gives the command, and states each directory's schedule. The
  installer's post-install checks report a certificate directory they could not
  read as unreadable rather than as absent.
- **Release tooling requires a sealed, green installed-system gate record.**
  The runner records the installed-system tier and the checker requires a named
  InterGenOS machine, an installed package path, matching installed InterGen release and
  the caller-declared content hash, no failed gates and only declared skips. The image builder,
  mirror publisher and promotion path refuse a missing, mismatched, failed or
  edited record. The record's SHA256SUMS must also carry a detached signature
  by the release key, which the checker verifies with gpgv against the pinned
  fingerprint before it reads anything else; physical-hardware provenance
  remains a release-process requirement rather than a fact the checker
  authenticates.
- **ROCm packages declare the providers of their linked libraries.**
  `libamdhip64.so` and `libhiprtc.so` from `rocm-hip`, plus
  `libhsa-runtime64.so` from `rocr-runtime`, need
  `librocprofiler-register.so.0`; `librocsparse.so` needs `libroctx64.so.4`,
  supplied by `roctracer`. Those providers were absent on the measured install
  while their packages were available on the mirror. An installed-system gate
  asks the loader directly. A companion authoring checker can audit a named
  root, but it is not wired into the build; without a package database it skips
  declaration checking, and a manual/base under-declaration is reported rather
  than failed.
- **A second package-manager operation waits for the first instead of failing.**
  When two `pkm` commands that change the system overlap, the later one now
  waits at a terminal for the earlier one to finish (announcing the holding
  process every few seconds), refuses immediately when run from a script, and
  honours `--wait`, `--no-wait` and `--wait-timeout` on every changing command.
  The lock path can be redirected so a test never takes the machine-wide lock.
- **A forget stops active recall and clears live relevance caches.** The
  subject is matched in the forms the store can have written, matching active
  rows are soft-deleted, the reply states the count and the turn record records
  `physical=false`. The database bytes remain pending the separate physical-
  erasure contract. Every live conversation in the shipped one-store daemon
  drops the matching cached vector; an atypical multi-store process may also
  evict identical text from another store, causing a later re-embed rather than
  a wrong recall.
- **Three installed-system gates decide from the shape of the installed code,
  not from matching text.** The privilege-boundary gate reads how the setuid
  helper is launched, the start-up embedding gate reads what the embedding
  call spans, and the restart-persistence gate counts index writes only inside
  the functions that build the index; a shape the reader cannot classify fails
  loudly instead of passing.
- **The affected recipes now carry several installed-system corrections.** The
  fcron package stages the ownership and PAM configuration `fcrontab` needs for
  an ordinary user; the kernel recipes give images, maps and configuration
  files the same release-stamped name; kernel install messages point at the
  paths and phases that exist; and base system files assign the PC-speaker
  alias to one driver.

### Changed

- The shipped release identity now states R001.2: `/etc/os-release`
  (`VERSION`, `VERSION_ID`, `PRETTY_NAME`), `/etc/lsb-release`, `/etc/igos-release`
  and the `/etc/issue` banner. The codename is unchanged. Systems installed
  from the R001.2 images minted on 2026-09-02 report R001.1 until they upgrade
  the base system files package; the image stamp (`IMAGE_VERSION`) was already
  correct on those images.
- **The scenario harness measures honestly; nothing a person uses behaves
  differently.** It reads the assistant's turn record as the run adds to it; a
  turn it could not drive is never graded and a dead engine stops the run; a
  scenario that means the same thing on every hardware tier declares every
  tier, so the mid-size and large tiers are tested by it; a two-part request is
  graded clause by clause and a reply is checked against itself; sixty-four
  scenarios written from the shapes of real first-use conversations were added;
  four test wordings that had drifted from the assistant's own were corrected;
  source comments that misdescribed model selection were corrected and pinned
  by a test.
- **Wiki startup embedding now uses bounded batches.** Completed rows remain
  in memory during the startup pass, but partial rows are not persisted. A
  resume method exists without a production caller; see Known limits above for
  the resulting incomplete-index behavior.
- **A documentation accuracy pass updates selected desktop, database,
  package-management, ISO and operations claims.** Application labels and
  shortcut tables are checked against recipe or configuration data, and the
  package and database pages distinguish installed state from repository
  availability. Firmware-path wording is derived from staged UEFI payloads; no
  legacy-BIOS boot was performed in this pass.

---

## [R001.1] — 2026-08-20

The first point release. Point releases deliver accumulated fixes and minor
package additions built against the proven substrate of the current major
release ([docs/release-policy.md](docs/release-policy.md)). R001.1 was produced
as a targeted rebuild against R001's substrate — every changed package
recompiled with the full validation gate set enforced — then installed and
evaluated on real hardware before publication. The image, its checksum, the
signature over that checksum, and the release key are published together on the
project mirror; verification instructions are unchanged from R001.

### Known limits in R001.1

- Privileged actions through InterGen do not work in R001.1. The message
  `runner not found / package may be misinstalled` is incorrect; do not
  reinstall packages in response.
- In R001.1, wiki-grounded answering uses keyword matching.
- On machines with more than one local account, InterGen's activity log
  (`~/.local/state/intergen/intergen.log`, which records web-search queries)
  is readable by other local accounts on a standard install. The personal-facts
  database and transcripts are also created with loose permissions, but on a
  standard install they sit behind a private `~/.local/share` directory and are
  not reachable by other accounts. Run
  `chmod 700 ~/.local/state/intergen ~/.local/share/intergen` now to close both.
- Some discrete GPUs with 3–7 GB of VRAM are not yet used for inference; replies
  are slower than intended on that hardware.
- Web-search requests are phrasing-sensitive. Use `search the web for …` as
  the workaround in R001.1.

### Added

- **Nineteen package recipes — the first post-release package additions.**
  Five ship on the installation image: automatic log rotation on every install
  (`logrotate`, ending unbounded log growth), USB device tooling (`usbutils`),
  NVMe drive management (`nvme-cli`), ethernet diagnostics (`ethtool`), and
  hybrid-graphics switching (`switcheroo-control`). Fourteen are published to
  the signed mirror and install on demand: the VPN client set — OpenVPN,
  OpenConnect and WireGuard tooling with their NetworkManager plugins — the
  container-tooling completion (`buildah`, `skopeo`, `docker-buildx`), and a
  network-diagnostics suite (`nmap`, `tcpdump`, `iperf3`, `mtr`, `socat`, with
  a meta-package that installs the set in one command).
- **Package pre-remove hooks.** The package manager runs a package's declared
  pre-remove hook before removal, and lifecycle hooks now report what they
  actually did rather than only that they ran.
- **Discovered-name resolution.** When the first-boot welcomer's Network
  Discovery option is enabled, discovered `.local` hostnames also become
  resolvable, so a discovered machine can be reached by name, not only seen.
- **New fail-closed build-integrity gates**: an aspirational-reference check
  spanning services, autostart entries, documentation and package lifecycle
  hooks — a referenced path that nothing in the tree produces refuses the
  build; a build-root-versus-archive coverage gate — every built file must be
  carried by a sealed package archive or a reviewed allowlist entry; a
  source-tree coverage gate — every source root the build stages must be
  declared by the recipes that read it; an autostart-condition gate — a shipped
  autostart entry whose condition nothing honours refuses; and an
  image-preparation outcome assertion — no pruned package's payload may
  survive into the image.

### Fixed

- **A Secure Boot console message at every boot-menu display on installed
  systems.** The boot menu generated on an installed system loads GRUB's
  `bli` module, but the installed system's GRUB image did not embed it, and
  under Secure Boot the built-in verifier refuses to load a module from the
  EFI system partition — printing a policy refusal on the boot console each
  time the menu was drawn. The module is now embedded in that image. A test
  pins each GRUB image to the set of modules its own configuration loads, so a
  fix applied to one image can no longer miss the other.
- **Service enablement has a single owner.** The systemd preset policy now
  states the default for every shipped service, including six that previously
  had none; seven package recipes and the disk-image script stopped enabling
  or disabling units themselves; presets apply on a package's first install
  only, so an administrator's later enablement choices survive package
  upgrades; and the written default for the realtime scheduling daemon
  (`rtkit-daemon`) now matches what the machine actually does.
- **The first-boot welcomer no longer relaunches after completion.** Its
  autostart entry is skipped once the user has finished with it.
- **Package removal consults the full install record.** Removal consumes the
  union of the package database and the on-disk package manifest, so a path
  whose database row was lost — a symlinked install root, in the case that
  surfaced — is still removed cleanly, and image preparation asserts the
  outcome.
- **Rebuilt packages re-bundle their license texts.** A package rebuilt in
  place no longer inherits the prior build's on-disk license bundle; the gate
  that requires every shipped package to carry its licenses verifies the
  result.
- **Coredump symbolization is built in.** systemd now declares its elfutils
  dependency explicitly and pins the feature on, so crash reports resolve
  symbols out of the box.
- **The scheduler helper `fcronsighup` regains its intended group and setuid
  mode** on installed systems.
- **AppArmor profile loading has one critical owner**, and the HIP compute
  probes (`hipcc`, `hipconfig`) resolve by bare name.
- **The Python `cryptography` package stages only its library** into the
  Python module directory, no longer carrying extra build artifacts.

### Changed

- **The release identity is authored once** — in the base system files — and
  read everywhere else; the installer no longer writes a second copy.
- **Test-suite policies are declared instead of masked** for cups, samba,
  SpiderMonkey, Node.js and MIT Kerberos: their suites run and report status,
  with expected failures dispositioned by a written per-package policy rather
  than hidden.
- **A documentation accuracy pass**: drifting counts rounded or corrected,
  published claims the code contradicted fixed, signing-key location lists
  updated to the published state, and the third-party notices regenerated.
- Release policy published as [docs/release-policy.md](docs/release-policy.md):
  the two release types, the five conditions that force a complete from-source
  rebuild, and the support model.

---

## [R001] — 2026-08-16

The first public release, and the first major release of the InterGenOS release
line. It was produced by a complete from-source bootstrap — every package
rebuilt from an empty build root with the full validation gate set enforced —
then installed and evaluated on real hardware before publication.

R001 has no predecessor, so there is nothing to describe changes against. This
entry records what the release contains. The image, its checksum, the signature
over that checksum, the release key, the software bill of materials, the
provenance index and the full release notes are published alongside the image on
the project mirror; verification instructions are in
[README.md](README.md), [docs/getting-started.md](docs/getting-started.md) and
[SECURITY.md](SECURITY.md).

### What the release is

- x86_64, UEFI only, distributed as a live image with a graphical installer.
  Roughly 9.7 GiB.
- Over 1,100 package definitions in the source tree, of which over 800 ship on
  the installation image; the remainder are mirror-only and install on demand.
  Over 1,100 packages are published in the signed mirror index. Exact figures,
  and why the counts do not subtract into each other, are in the release notes
  published with the image.
- The desktop is GNOME 49 on Wayland with the InterGenOS shell theme.
- The boot chain is signed end to end — shim, GRUB and a unified kernel image —
  with a dm-verity root hash sealed into the signed kernel image on the live
  medium. Secure Boot works through a one-time machine-owner-key enrolment at
  first boot; the image also boots with Secure Boot disabled.
- `pkm` installs from the signed mirror index and verifies each package against
  it, and can fetch a small set of proprietary applications directly from their
  vendors on request.
- InterGen, the local assistant, runs entirely offline and selects its model
  tier from discrete-GPU presence and video memory. Every tier is multimodal,
  and a tier whose vision projector is not pinned in the signed model manifest
  is refused rather than served without vision.
- InterGen Sentinel, the assistant's pluggable security-scanner layer, ships
  with local-only defaults; routing a scan to any external provider is opt-in
  and names the provider.

### Added

- **GPU compute platform (`compute` tier).** A full ROCm 7.2.4 stack — math and
  solver libraries, collective communication, profiling and debug tooling, the
  HIP engine, and the SDPA attention kernels — built from source as an opt-in,
  mirror-only tier. Nothing in it ships on the installation image; installed
  systems pull it on demand. The universal GPU default remains the Vulkan-backed
  engine in the `ai` tier.
- **Training and model-tooling stack** in the `ai` tier, mirror-only: the
  PyTorch family with its ROCm/HIP build, plus the transformers, accelerate,
  triton and bitsandbytes chain and their pure-Python closure.
- **Multimodal assistant on every tier.** Each pinned model ships a paired
  vision projector whose hash is pinned in the same signed manifest. A model
  declaring vision whose projector is unpinned is refused rather than served
  without it.
- **Hardware-tier selection** built around discrete-GPU presence and VRAM only.
  System memory is not an input, unreadable VRAM fails *down* to the entry tier
  rather than up, and a machine whose store holds only a smaller model serves
  that model loudly instead of dead-ending.
- **Chronicle**, the backup utility: a content-addressed engine with hardlink
  rotation, restore points, retention and enumeration, a command-line client, a
  GTK4/libadwaita interface, and packaging with its units and assets.
- **Gaming and Windows-application groundwork**: the multilib m64/m32 toolchain,
  a new-WoW64 Wine build, the GE-Proton and Steam download-helpers, gamescope and
  gamemode, winetricks with its runtime closure, and a staged mingw-w64 cross
  toolchain.
- **Applications on the image**: GIMP, Inkscape and LibreOffice with their
  runtime closure, alongside diagnostic tooling (smartmontools, dmidecode,
  lm-sensors with the matching kernel configuration) and network CLI utilities.
- **First-party icon theme** as the system default, with the InterGenOS
  application identity — icons, labels, launchers and the app-overview folder.
- **Build-integrity gates**, each fail-closed at the point it can still stop a
  bad artifact: archive-time ELF word-size auditing at all three payload
  chokepoints, a post-eviction NEEDED-closure sweep, staged-kernel exclusivity at
  every build entry point, ISO-closure preflight with a runtime-namespace check,
  a squashfs ownership gate, tmpfiles.d owner resolvability, and a runtime-dir
  gate at both archive chokepoints.
- **Mirror-only archive exclusion at squashfs**, so the archive corpus no longer
  ships in full on every image, plus a build-cache purge from the shipped root.
- **Incremental mirror publishing**: unchanged archives hardlink against every
  snapshot already on the volume instead of re-uploading, retention pruning runs
  inside the publish transaction, and a capacity preflight fails the publish
  closed before it starts.
- **Package-manager transparency work**: topological upgrade ordering with
  kernel-replace exclusion, an unprivileged dry-run preview, a reboot-required
  activation advisory, end-of-transaction next-steps output, and a unified
  install path for proprietary downloads.
- **Assistant safety and honesty controls**: a deterministic destructive-intent
  gate that does not depend on the model, tool failure made binding in synthesis
  so a denied dispatch cannot be reported as success, a route-to-tools guard for
  direct system-state questions, and per-turn provenance recording that checks
  each answer against the dispatches it claims.
- **Decision tracing** through the routing and synthesis path, with per-call
  latency spans and a per-turn telemetry panel.
- **Signing ergonomics**: the bootloader ceremony answers its per-binary PIN
  prompts from a single capture, so the key holder types the PIN once while
  per-operation authentication stays intact.
- **A fail-closed public-language gate** on push, driven by a term list held
  outside the repository.
- **Dynamic ISO naming** set at launch and persisted across the ceremony-resume
  chain, replacing post-creation renames.

### Changed

- Build phase order is `desktop → extra → compute → ai`, so the AI tier's
  GPU-native builds can consume the compute SDKs and extra-tier libraries at
  build time. The candidate capture point moved with it and is defined by
  principle — the final package-building phase — rather than by tier name.
- Repository trust documentation carries the live mirror URL, the canonical
  signing-key fingerprint cross-checked against the published `signing-key.md`,
  concrete signature-verification-failure guidance, and a cargo-vendor
  supply-chain reproducibility note.
- Getting-started documentation carries the live mirror URL, the signing-key
  fingerprint, concrete `pkm sync` first-run behavior, and a pointer to the
  trust documentation for readers who want the verification story in depth.
- Model licensing is read from the signed model manifest rather than inferred.
  Every model shipped today declares Apache-2.0, which the acceptance gate
  treats as permissive; a restrictive declaration still requires an explicit,
  recorded acceptance before download.

### Security

- Removed PyPI from the maturin and python-cryptography build path entirely in
  response to the active 2026-05-11/12 PyPI supply-chain attack window. Both
  packages build from upstream GitHub source tarballs through a reproducible
  cargo-vendor pipeline.
- Vendored Rust crate archives standardized on POSIX `pax` format to remove
  the ustar 100-character path-length restriction class of failures.
- Verified boot is the sole boot-integrity path. The whole-file digest fallback
  was removed; the init script fails closed without a sealed root hash unless an
  explicit development marker is present, and an assembly gate asserts every
  kernel image seals the current root hash.
- Four upstream kernel CVE backports are declared in both kernel recipes with
  their SHA-256 hashes, so the patched kernel is the one an installed system
  boots. The advisories are listed in [SECURITY.md](SECURITY.md).
- Installer forensic traces redact positionally-passed secrets and their sinks
  open restricted, after install-time credentials were found landing in a
  world-readable trace.
- The user-selected locale is validated against a strict allowlist before it
  reaches a privileged shell in the target root.

---

## Earlier history

Pre-2026 builds (`build_001`, `build_002`, `build_003`, 2015-2016) are archived
on GitHub under the `InterGenOS` organization. They are not part of this
changelog; the 2026 revival is a from-scratch rewrite that shares no code
with the original builds.

[Unreleased]: https://github.com/InterGenJLU/intergenos/compare/R001.1...HEAD
[R001.1]: https://github.com/InterGenJLU/intergenos/compare/R001...R001.1
[R001]: https://github.com/InterGenJLU/intergenos/releases/tag/R001
