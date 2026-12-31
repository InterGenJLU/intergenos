# A program can make itself administrator through the Linux kernel

**Advisory ID:** IGOS-SA-2026-005  
**CVE:** none assigned yet  
**Severity:** High, by the table in our security policy. It has no outside score.  
**InterGenOS versions affected:** every release so far, the current one included.  
**Fixed in:** no release yet. The kernel's developers have not finished a fix.  
**Published:** 2026-12-31

### What is wrong

The Linux kernel decides in which order your computer sends its network traffic. The parts that do this are called schedulers. A fault in the code they share lets a program use a piece of memory that the kernel has already given back. With that, the program can make itself administrator.

The program has to run on your computer first; an ordinary account is enough. Nobody can use the hole over the network alone.

A researcher made the hole public on December 26, together with a program that uses it. The fault has been in Linux since 2009, so other distributions have it too.

### What you can do

**Block the known attack.** Open a terminal and run this one command, then restart your computer:

```
printf 'install %s /bin/false\n' sch_drr sch_qfq sch_hfsc sch_htb | sudo tee /etc/modprobe.d/igos-net-sched.conf
```

It switches off four schedulers that a normal desktop doesn't use. The published attack needs the first one, `sch_drr`. [TuxCare](https://tuxcare.com/blog/linux-qdisc-lpe-exploit/), a security company that tried the attack, says that blocking it stops the attack as published. The other three give their memory back in the same way, so the command blocks them too.

**If you run virtual machines, leave out `sch_htb`.** Their network doesn't start without it.

**This doesn't close the hole.** A changed attack could still work, so please be careful with programs from places you don't know.

### How to check that the block works

After the restart, run this as your ordinary user. It asks the kernel for the first of the four:

```
unshare -Urn tc qdisc add dev lo root handle 1: drr
```

With the block, the answer is `RTNETLINK answers: No such file or directory`. Without it, the command prints nothing, and the scheduler then stays loaded until the next restart.

### How to undo it

```
sudo rm /etc/modprobe.d/igos-net-sched.conf
```

### Why we don't advise switching off user namespaces

TuxCare's main advice, for servers, is to switch off user namespaces. That should block the way an ordinary account gets to the hole. We tried it on InterGenOS: GNOME then opens pictures without its sandbox, and InterGen no longer starts. On a desktop, we advise against it.

### What we tried, and what we didn't

We tried the block on a laptop with the current release. Without it, an ordinary account can bring in all four schedulers. With it, the kernel refuses all four, and the network keeps running. We use the block on our own computers. We have not run the attack program ourselves.

### What comes next

When there is a finished fix, this advisory and the [Updates page](https://intergenos.org/news.html) will say how you get the repaired kernel.

### Timeline

| Date | What happened |
|---|---|
| 2009-09 | The fault comes into the Linux kernel. |
| 2026-12-26 | The researcher nasm publishes the hole, a program that uses it, and a [proposed fix](https://lore.kernel.org/all/7A-L0Vts7lD_c6_kIqAQGoW8RGKzQuxep8SUXWWuK09qoRSjTYP5xUEJ1MXu4r2g5pjlQlepGd_voPVshvTt4YrIlkDbPXfRDnI679Hiw5s=%40proton.me/). |
| 2026-12-31 | The fix has not been accepted yet. We try the block and publish this advisory. |

Found by the researcher nasm. Questions: security@intergenstudios.com
