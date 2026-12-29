# InterGen could run a command without asking first

**Advisory ID:** IGOS-SA-2026-004
**CVE:** none assigned yet
**Severity:** Critical, by the table in our security policy. It has no outside score.
**InterGenOS versions affected:** R001, R001.1, R001.2, R001.3 and R001.4, where InterGen is turned on. It is off unless you turn it on.
**Fixed in:** R001.5
**Published:** 2026-12-29

### What was wrong

InterGen asks before it runs a command that can change something on your computer. A command that only looks something up runs without a question. In the affected releases, the check that tells the two apart did not always read a command the way the computer starts it. A command written in certain unusual ways was taken for a harmless one, and it ran without the question.

It ran with your account's rights. It could read, change or delete your files, or send them out.

InterGen had to be led to write such a command. A text on a web page that InterGen was reading for you could try to do that.

### What you can do

**Upgrade to R001.5.** The three commands are in the changelog under "Upgrading from R001.4". Restart afterwards. We tested this upgrade from R001.4.

**Until then, turn InterGen off:**

```
systemctl --user mask --now intergen.service
```

Each account that uses InterGen does this for itself. Until you have upgraded, don't start InterGen by hand either.

To turn it on again after the upgrade:

```
systemctl --user unmask intergen.service
systemctl --user enable --now intergen.service
```

### What changed

InterGen now reads a command exactly as it will be started. Only plainly written commands that look something up run without a question. For everything else it shows you the command and waits for your yes, or refuses it. A program named by its path runs without a question only if it is the system's own.

The commands that showed the fault are now tests in the source. The change is in `intergen/safety.py`, in the commits up to `cd80fbdf8`.

We asked the check of every published release: R001 to R001.4 let the unusual forms through, R001.5 asks for each of them.

### Timeline

| Date | What happened |
|---|---|
| 2026-12-23 | Found in the project's own testing. The repair was written and reviewed the same day. |
| 2026-12-25 | The repair was joined with the rest of R001.5. |
| 2026-12-29 | R001.5 is published with the repair, and this advisory with it. |

Found by the InterGenOS project. Questions: security@intergenstudios.com
