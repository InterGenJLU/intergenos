# InterGenOS Security Defaults

InterGenOS is built on a doctrine of security-only alignment: security is not first, it is only. When a security control conflicts with convenience, security wins. For anyone evaluating InterGenOS, this document provides an at-a-glance summary of the concrete protections enforced by default.

## 1. At A Glance

Out of the box, InterGenOS builds a fully signed boot chain — Secure Boot is a setting of your firmware, the install asks you to turn it off and nothing turns it on again for you, so the signatures are present and verifiable, and enforced once you turn it on — plus dm-verity block verification for the live and install media (the installed root filesystem is an ordinary writable filesystem you own) and AppArmor mandatory access control. The InterGenOS-authored profile ships in complain mode on the default image, and the packages that ship a profile with their program, eleven of the mirror's server packages among them, load it in enforce mode. Systemd isolation is service-specific: many daemon units carry the full baseline, while services such as SSH and the installer backend document functionality-required exceptions. The package mirror uses an end-to-end signed index, and InterGenOS applies a zero-telemetry, zero-analytics, zero-unattended-update default.

## 2. What's Protected By Default

InterGenOS does not rely on post-installation hardening scripts. The environment is hardened from the moment the system boots.

- **Secure Boot**: The boot chain is signed end to end — anchored by a Microsoft-signed shim (the pre-signed shim from Fedora) that validates the InterGenOS GRUB bootloader, which in turn verifies the Linux kernel and Unified Kernel Images. Unsigned kernel modules are not trusted. Secure Boot itself is a setting of your firmware: the install asks you to turn it off, nothing turns it on again for you, and the signatures are enforced once you do. With Secure Boot on, the installed system starts only when your machine's own key, the Machine Owner Key (MOK), is enrolled: set an enrollment password in the Forge installer, and at the first start after the install a blue screen asks for it, with Secure Boot on or off. Out-of-tree modules such as the NVIDIA driver need the enrolled key and Secure Boot on. Installed systems regenerate and sign each kernel's UKI with your machine's local MOK at every kernel install or upgrade, so the same boot-time signature verification continues to apply to kernels you install after the original ISO image. The InterGenOS release-signing key never leaves a hardware token under InterGenOS control; only the MOK that Forge generates on your own machine signs the kernels you install. See the [Secure Boot and MOK Guide](secure-boot-and-mok.md) for the full signed-versus-enforced breakdown.
- **Block-verified Install Media**: The live ISO's root filesystem is a read-only squashfs protected by dm-verity, which checks its blocks against the root hash embedded in the UKI. This detects corruption in every mode; it authenticates the medium against an attacker who can replace both the image and UKI only when Secure Boot enforces the UKI signature, or when you independently verify the signed media before boot.
- **AppArmor Mandatory Access Control**: AppArmor is loaded and profiles ship with the packages they confine. On the default image the InterGenOS-authored profile (`pkm`) ships in **complain** mode: a violation is logged and allowed, which is the learning stage before a profile graduates. Graduation to **enforce** happens per profile. A profile is in `/etc/apparmor.d`, and therefore loaded, only when the package that installs its program is installed: ping (inetutils), the Samba daemons, the local-name-service daemon (avahi), dnsmasq, traceroute and zgrep (gzip) each link upstream's **enforce**-mode profile there, and upstream's profiles for programs the system does not install wait in `/usr/share/apparmor/extra-profiles`, where nothing loads them. Eleven server packages on the mirror (nginx, apache-httpd, caddy, lighttpd, haproxy, memcached, valkey, postgresql, mariadb, influxdb, etcd) each ship an **enforce**-mode profile that takes effect when that server is installed, so one of them that steps outside its profile is denied rather than logged.
- **Service-specific Systemd Hardening**: Hardened daemon units commonly use directives such as the following. Not every directive applies to every service; each unit's file is the authority for its effective sandbox.
  - NoNewPrivileges=true
  - ProtectSystem=strict
  - ProtectHome=true
  - PrivateTmp=true
  - PrivateDevices=true
  - ProtectKernelTunables=true
  - ProtectKernelModules=true
  - ProtectKernelLogs=true
  - ProtectControlGroups=true
  - ProtectHostname=true
  - ProtectClock=true
  - ProtectProc=invisible
  - RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
  - RestrictNamespaces=true
  - RestrictRealtime=true
  - RestrictSUIDSGID=true
  - LockPersonality=true
  - MemoryDenyWriteExecute=true (Except for packages explicitly requiring JIT, like PostgreSQL's LLVM JIT)
  - RemoveIPC=true
  - SystemCallArchitectures=native
  - SystemCallFilter=@system-service
  - SystemCallFilter=~@privileged @resources @mount @swap @reboot
- **Kernel Hardening Floor**: A shipped sysctl drop-in (`/usr/lib/sysctl.d/60-intergenos-hardening.conf`) sets values the kernel otherwise leaves loose: kernel addresses are hidden from unprivileged readers (`kernel.kptr_restrict = 1`), address-space layout randomisation covers the heap as well as the stack and libraries (`kernel.randomize_va_space = 2`, paired with a kernel built without `CONFIG_COMPAT_BRK` so the value is honoured), the reverse path filter is strict on every interface (a packet whose source could not be routed back the way it came is dropped), ICMP redirects are neither accepted nor sent, and packets with impossible source addresses are logged. These are a floor: a host with asymmetric routing sets the loose reverse-path value in `/etc/sysctl.d/`, which sorts after the shipped file and wins. Simultaneous multithreading (SMT) is left on: the kernel carries the mitigations for the known SMT-class flaws, the workloads on the machine are your own, and halving the processor is a cost you choose with `nosmt` or `mitigations=auto,nosmt` on the kernel command line. Values already hardened by the kernel configuration and systemd's `50-default.conf` (restricted `dmesg`, Yama ptrace scope, unprivileged BPF disabled, protected links and FIFOs) are unchanged. The installed-system gate tier reads every value back from the running kernel.
- **Remote Login Posture**: The SSH server is off unless you turn it on, during the install or later in the InterGenOS Welcomer under **Enable Services**. When your account has an SSH key at that moment, only keys are accepted. With no key your password is accepted, so use a strong one; the Welcomer's switch says which of the two holds and how to add a key. The server runs with a stated posture rather than upstream's defaults: root cannot log in, a session whose computer has gone is closed after ten to fifteen minutes (one where nobody types stays open), three failed attempts end the connection, and a login that has not completed in thirty seconds is closed. **Forwarding is off in both directions** — a person who logs in cannot open tunnels through your machine to anything it can reach (`AllowTcpForwarding no`), and your machine cannot reach back into the key agent on the computer they connected from (`AllowAgentForwarding no`). If you want forwarding, turn it on knowingly: put `AllowTcpForwarding yes` in a file such as `/etc/ssh/sshd_config.d/90-local.conf`, which sorts after the shipped settings, and restart the service. `sshd -T` prints what the server actually decided, which is the answer to trust rather than any file.
- **Keys You Were Shown**: The installer accepts one SSH public key per line, including the whole contents of an existing `authorized_keys` file, and it checks every line rather than the first. Each key it accepts is shown back to you with its type, its comment and its SHA-256 fingerprint, and only the keys you tick are written — compare a fingerprint against `ssh-keygen -lf` on the machine the key came from before you keep it. A line it cannot use is named with the reason (a private key, an options prefix, a truncated paste, a certificate, the same key twice) instead of being dropped quietly, and the install does not continue until you have dealt with it. If no usable key is installed, password authentication is left on and the install says so, rather than shipping a server nobody can log in to.
- **Safe Database Binds**: The database-server defaults described in [Databases](databases.md) bind to loopback (`127.0.0.1` and, where configured, `::1`). Other server packages follow their own configuration and are generally disabled until explicitly enabled; OpenSSH, Avahi, Samba, dnsmasq, Transmission and Tailscale listen on every connection once they run.
- **No Shared Administrator Passwords**: Credential setup is service-specific; no archive-baked administrator password shared by every installation is shipped. Some loopback-only caches deliberately start without authentication and must not be exposed until you configure it.

## 3. The Signed Binary Mirror

When you install software, you pull from repo.intergenos.org. This mirror is signed end-to-end to prevent tampering.

Every time you run `pkm sync`, your machine cryptographically verifies the `InterGenOS.db` index signature against the pinned InterGenOS release-signing subkeys; the offline master key signs no release itself. When downloading a package, pkm validates the file's SHA-256 hash locally before installation. InterGenOS enforces an index-only signature trust model, providing a centralized, verifiable source of truth.

For a deeper look at the repository verification process, read the [Repository Trust Model](../repository-trust.md) and the [Per-Archive Signature Decision](../architecture/per-archive-sig-decision.md).

## 4. The Build Chain

Packages are built from source in an isolated build VM, apart from the binary inputs named here. The default install ships the Microsoft-signed shim, vendor firmware and CPU microcode, and the Go toolchain as their vendors build them. At build time its Rust compiler is bootstrapped from a binary seed, and its adw-gtk3 theme is compiled with the vendor-built Dart Sass compiler. The opt-in packages add NVIDIA's drivers, Wine's Gecko and Mono, the Dart Sass compiler, Composer, the WebAssembly runtime inside InfluxDB, and the compiled modules of Erlang/OTP as their vendors build them, and use binary seeds or NVIDIA's CUDA toolkit at build time for GHC, OpenJDK, Zig and the CUDA-enabled packages; each of these binary inputs is pinned by sha256 in its recipe. Fonts, cursor images and some desktop themes are installed as their makers publish them.

- **Python Packages Pinned by Hash**: Python sources come from their projects' release tags or from PyPI, each pinned by its sha256 in the recipe, so a file that changes upstream stops the build. For an example of a source taken from a release tag, see the maturin package definition (`packages/core/maturin/`).
- **Reproducible Vendor Pipelines**: Rust and Go packages use a reproducible cargo-vendor (or equivalent) pipeline. Dependencies are fetched, verified, and packaged offline, so upstream ecosystem volatility cannot break the build or inject compromised code during a compile step.
- **Software Bill of Materials (SBOM)**: Each release publishes a deterministic SPDX 2.3 JSON SBOM for the ISO's exact package set. The source tree also contains a separate SBOM for the prospective InterGenOS shim-review build; that document does not describe Fedora's Microsoft-signed shim binary the current release packages.

## 5. What We Don't Do

In InterGenOS, silence is golden.

- **No Telemetry**: InterGenOS collects zero analytics, crash reports, or usage statistics.
- **No Auto-Updates**: Your system will not update software behind your back. `pkm update` and `pkm sync` refresh the index; software changes only when you explicitly run `sudo pkm upgrade --all` or name packages to upgrade.
- **No Automatic Data Upload**: No telemetry, analytics, or crash reports are sent automatically. User-invoked web search and optional cloud escalation do send the disclosed request to the selected external service.
- **No Unattended Signing**: the machine owner key that signs your kernels lives at `/var/lib/intergen/mok/mok.key`, readable only by the administrator and encrypted with a passphrase you set during the install. Nothing on this machine signs a boot image or a driver module without asking you for it, which also means a program running as root cannot. You are asked at a kernel or graphics-driver update; if the passphrase is not given, nothing is signed, the previous signed kernel stays the boot target, and the package manager says the new one is not bootable until signed. Machines installed from R001.2 or earlier hold a key with no passphrase and are offered one at their next update. The reasoning, the cost and what someone with your disk can do are in [Secure Boot and MOK](secure-boot-and-mok.md).
- **Weekly Discard Follows Your Disk Layout**: Once a week, an unencrypted install tells the drive which blocks its filesystem is no longer using (systemd's `fstrim.timer`), so a solid-state drive stops rewriting blocks it could have reused. An encrypted install does not, and does not merely leave the timer switched off: the encrypted root is opened without permission to pass discards down to the hardware at all. That is the point of it. Which blocks a filesystem is using is a description of that filesystem — roughly how full it is and where its data sits — and a drive that is told can be read later by someone who has the disk but not your passphrase. Because the permission is withheld at the mapping rather than at the timer, switching the timer on by itself changes nothing on an encrypted machine: what you would have to change is how the volume is opened, which trades that description of your filesystem for the drive's write performance and endurance. That is a real trade and yours to make; it is off here because an encrypted disk exists to keep exactly this from the hardware.
- **Open Drivers, Required Vendor Firmware**: Core uses open-source kernel drivers, while `linux-firmware`, CPU microcode, and SOF carry redistributable vendor binaries needed to operate common hardware. Proprietary driver packages such as NVIDIA remain explicit opt-ins.

## 6. Further Reading

- Need to set up your system? Read the [Getting Started Guide](../getting-started.md).
- Have general questions? Check the [Frequently Asked Questions](../faq.md).
- Want to verify how we handle vulnerability disclosures? Read our [Security Policy](../../SECURITY.md).
- Interested in a reviewer-focused CVE breakdown? See our [GRUB2 CVE Audit](../grub2-cve-audit.md).
- Curious about the software available? Browse the [Databases on InterGenOS](databases.md) overview.
