# InterGenOS Release Policy

**Status:** Active. Decided 2026-08-18. First applies to the R001 release line.

**The status sentence.** Every public surface that states the project's status (the repository README, the website, the wiki FAQ) carries this sentence verbatim, and no surface states a maturity claim in other words: *R001.x is the first public release line; the project is in active development. The current release is always stated at https://intergenos.org/news.html.* The news page is the one place a release is announced, so the sentence never goes stale.

## Release types

InterGenOS publishes two kinds of releases:

- **Major releases — `R001`, `R002`, …** A major release is produced by a complete
  from-source bootstrap: every package in the distribution is rebuilt from its recipe,
  from an empty build root, with the full validation gate set enforced. A major
  release proves that the source tree and the inputs its recipes pin reproduce the
  entire system.
- **Point releases — `R001.1`, `R001.2`, …** A point release delivers accumulated
  fixes and minor package additions. Changed packages are rebuilt against the
  proven build substrate of the current major release, a new installation image is
  produced, and the result is installed and evaluated on real hardware before
  anything is published. Major package additions are not delivered through point
  releases; they open a new development arc that concludes in a major release.

No release of either kind is published on a schedule. A release is published when
its content has passed evaluation, and not before.

## When a major release is required

A full from-source rebuild is triggered by any of the following:

1. **Foundation changes** — a new compiler, C library, or kernel major version, or
   any component the package corpus at large links against. An incremental rebuild
   cannot prove the packages built on top of the old foundation.
2. **Global build-policy changes** — distribution-wide compiler flags, hardening
   options, locale baseline, or build-phase ordering.
3. **Major package additions** — significant new capability opens its own
   development arc and lands through a full rebuild.
4. **Build-substrate doubt** — anything that calls the integrity of the proven
   build substrate into question forces a rebuild from a clean base.
5. **Drift limit** — when more than 15% of the package corpus has been rebuilt
   since the last full bootstrap, or at the third consecutive point release,
   whichever comes first, the next release is a major release. This bounds how long
   any change can exist without having proven itself in a complete from-source
   build.


## The one exception: a fix-only point release past the drift limit

When the rules above already make the next release a major release and fixes
cannot wait for it, a point release limited to the following fixes may be
published:

- Security fixes in components present on a default install, including the
  assistant and its test harness, for a published advisory or a defect when
  the project rates it Critical or High under the severities in `SECURITY.md`.
- Transparency and accuracy fixes in the assistant's answers and in its consent
  and disclosure surfaces.
- Fixes to defects in the update path itself.
- Hardware-enablement patches that change no foundation component's version.

The release carries those fixes and the changes they require in the components
that carry them, and nothing else: no feature, no addition, no unrelated package
change, and no foundation or build-policy change. It is built, installed and
evaluated like every point release. Its Updates entry names this exception and
lists every change and every package changed, each with its reason. It does not
reset the drift count: the release after it remains the major release.

**R001.5 goes further than this exception.** It is published past the drift
limit, and beside fixes of the kinds above it adds functions to programs the
project itself writes, the assistant among them, and makes ten applications that
were already offered part of every installation, a web browser and an email
program among them. It brings no software from outside the project that R001.4
did not offer, and it changes neither the compiler, the C library nor a
build-wide setting. Its Updates entry says this and lists every package changed,
each with its reason. The release after it is a major release, built completely
from source.

## Support model: one supported line

InterGenOS is a **curated rolling** distribution with a single supported line:

- **The latest release is the supported release.** Installed systems move forward
  with `pkm upgrade` from the package mirror; installation images are refreshed at
  each point release.
- **No maintenance branches, no backports.** Fixes are not reworked onto older
  releases. Security fixes reach users by advancing the supported line, so every
  user runs the exact package set the project evaluates.
- **Rolling in cadence, checkpointed in quality.** Nothing reaches the mirror or
  the installation image without a rebuild, an installation, and an evaluation on
  real hardware. This is the tested-rolling-snapshot model rather than a
  continuous, per-package rolling model.
- **The evaluation is a gate, not a step.** A release candidate is not imaged and
  not published until the installed-system test tier has been run against that
  exact candidate on an installed machine, with nothing failing and no check
  skipped that was not declared in advance; the record of that run is checked by
  the image builder and the mirror publisher, and a missing record refuses the
  release rather than passing it.

A long-term-support line (a designated major release receiving security-only point
releases) is structurally compatible with this policy and may be introduced later
if user demand justifies the maintenance cost. None is offered today.

## Integrity

Every release is published with the artifacts needed to verify it: signed package
index, signed release tag, image checksum, and the release public key. See
`SOURCES.md` and the repository README for verification instructions.
