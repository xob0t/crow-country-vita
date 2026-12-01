using System;
using System.Globalization;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Threading;
using UnityEngine;

// The PS Vita's CPU, GPU, bus and GPU crossbar clocks. The player's start applies the project's power mode (C),
// which sets the ARM cores to 333 MHz, whatever was set before (an overclocking plugin's 500, say). The CrowClock
// plugin (Media/Plugins/CrowClock.suprx, tools/downgrade/native/clock) calls the system's
// scePowerSet*ClockFrequency, which the SDK's stubs lack. A background thread checks the clocks
// every 2 s and sets them again when they are off target (after a suspend, or a power mode change).
//   -crow-cpu-mhz <n>   the ARM clock to keep, in MHz (default 444, the highest an application may
//                       set: 500 fails with 0x802B0000 even with PSVshell, and falls back to 444;
//                       0 leaves the power mode's 333). Only raised: a higher clock (PSVshell's 500) is left.
//   -crow-gpu-mhz <n>   the GPU core clock to keep: 41, 55, 111, 166 or 222 MHz, the values the system
//                       takes from an application (scePowerSetGpuClockFrequency, NID 0x717DB06C in
//                       vita-headers' db). Default 222: the power mode leaves 166, and gameplay is
//                       GPU-bound there (Roadside 63.5 -> 49.5 ms a frame at 222, the picture the
//                       same); 0 leaves the power mode's.
//   -crow-xbar-mhz <n>  the GPU crossbar clock to keep, 111 or 166 MHz (scePowerSetGpuXbarClockFrequency,
//                       0xA7739DBE); default 0, left as it is.
// -crow-cycle, -crow-fight-cycle and -crow-ab take gpu=<mhz> (Perf.cs), cpumhz=<mhz> (the ARM clock set to
// exactly that, lower included, at most 444) and xbarmhz=<mhz> (0 stops keeping).
// The CLOCK log lines give the clocks at start (the bus's too: an application can't set it, status-log.md's
// clocks of 19 Oct) and before and after each change.
// Sleep and resume (docs/vita.md, PowerWatch.cs): the keeper makes no plugin call while PowerWatch.Hold says the app
// is paused, unfocused or less than -crow-clock-settle seconds (default 5) past a resume. The system restores the
// clocks on its own as it resumes, and in Mother Russia Bleeds' port the same keeper setting them within 2 s of a
// wake was the likely cause of a hang of the whole console. Its own wake test is tighter than PowerWatch's: a 2 s
// wait more than KeeperGap (1 s) late counts. A suspend can also freeze the keeper part way through a check (in MRB
// it set the clocks 10 ms before Unity's focus event), so each check is stamped when its wait ends, before the hold
// test and the gate, and each set first checks that no hold began and the stamp is under a second old (Blocked). A suspend between that
// test and the system call itself can't be ruled out from here. A check that throws is skipped and logged (again
// only when the exception type changes), and the keeper goes on.
// Lines: "keeper back after <s> s", "held" once per hold, "hold over" with the clocks after its check, "check cut by a
// suspend", "check failed", and "reset" when it sets them.
// Part of CrowCompat; see Compat2018.cs.
namespace CrowCompat
{
    public static class Clock
    {
        const int DefaultMhz = 444;
        const int DefaultGpuMhz = 222;
        static readonly int[] GpuSteps = { 41, 55, 111, 166, 222 };
        static readonly int[] XbarSteps = { 111, 166 };
        // The clocks set to a fixed value: GPU, crossbar.
        const int Gpu = 0, Xbar = 1;
        static readonly string[] Names = { "GPU", "crossbar" };
        static readonly int[] fixedTarget = new int[2];
        static readonly bool[] keepFixed = new bool[2];
        static int target;
        static bool keepArm, armExact;
        static readonly object gate = new object();
        static Thread keeper;

        [DllImport("CrowClock")] static extern int CrowClockSetArm(int mhz);
        [DllImport("CrowClock")] static extern int CrowClockGetArm();
        [DllImport("CrowClock")] static extern int CrowClockSetGpu(int mhz);
        [DllImport("CrowClock")] static extern int CrowClockGetGpu();
        [DllImport("CrowClock")] static extern int CrowClockGetBus();
        [DllImport("CrowClock")] static extern int CrowClockSetXbar(int mhz);
        [DllImport("CrowClock")] static extern int CrowClockGetXbar();

        // From Diag.Install (a RuntimeInitializeOnLoadMethod: the build lists those, so quickcode can't add one).
        internal static void Install()
        {
            if (Application.platform != RuntimePlatform.PSP2) return;
            string[] args = ProbeFiles.Args;
            target = CrowFlags.Int(args, "-crow-cpu-mhz", DefaultMhz);
            fixedTarget[Gpu] = CrowFlags.Int(args, "-crow-gpu-mhz", DefaultGpuMhz);
            fixedTarget[Xbar] = CrowFlags.Int(args, "-crow-xbar-mhz", 0);
            for (int which = Gpu; which <= Xbar; which++)
                if (fixedTarget[which] > 0 && !Allowed(which, fixedTarget[which]))
                {
                    Debug.Log("CLOCK: " + Names[which] + " " + fixedTarget[which] + " MHz is not allowed (" + Steps(which) + ")");
                    fixedTarget[which] = 0;
                }
            try { Debug.Log("CLOCK start: bus " + CrowClockGetBus() + " MHz, crossbar " + CrowClockGetXbar() + " MHz"); }
            catch (Exception e) { Debug.Log("CLOCK: no bus clock in the CrowClock plugin (" + e.GetType().Name + ")"); }
            lock (gate)
            {
                keepArm = target > 0 && Apply("start");
                for (int which = Gpu; which <= Xbar; which++)
                    keepFixed[which] = fixedTarget[which] > 0 && ApplyFixed(which, "start");
            }
            EnsureKeeper();
        }

        static bool Allowed(int which, int mhz)
        {
            return Array.IndexOf(which == Gpu ? GpuSteps : XbarSteps, mhz) >= 0;
        }

        static string Steps(int which)
        {
            return which == Gpu ? "41, 55, 111, 166 or 222" : "111 or 166";
        }

        static void EnsureKeeper()
        {
            lock (gate)
            {
                if (keeper != null || !(keepArm || keepFixed[Gpu] || keepFixed[Xbar])) return;
                keeper = new Thread(Keep) { IsBackground = true, Name = "CrowClock" };
                keeper.Start();
            }
        }

        // The keeper's 2 s wait this much late (by the wall clock) counts as a wake, and a check that has taken this
        // long since its wait ended makes no set (Stale). A false one costs a hold of -crow-clock-settle seconds.
        const double KeeperGap = 1.0;
        const int WaitMs = 2000;

        // When the keeper's current check started (UtcNow ticks; 0 before the first).
        static long checkStarted;
        // The current check was found stale, or held, once: it stays so for the rest of the pass (keeper thread only),
        // so a clock that steps back after a suspend can't make a later test of the same pass pass again.
        static bool passStale, passHeld;

        // On the keeper's thread: its current check started over KeeperGap ago by the wall clock, so the app was
        // suspended part way through it (or the check waited that long for a lock), or the clock stepped back by that
        // much since (a false hold at worst). Latched for the rest of the pass. The main thread's sets (start, the
        // cycles' changes) aren't checked.
        static bool Stale()
        {
            if (Thread.CurrentThread != keeper) return false;
            if (passStale) return true;
            long started = Interlocked.Read(ref checkStarted), limit = TimeSpan.FromSeconds(KeeperGap).Ticks;
            if (started == 0) return false;
            long age = DateTime.UtcNow.Ticks - started;
            if (age > limit || age < -limit) passStale = true;
            return passStale;
        }

        // On the keeper's thread, just before a set: a hold began since the check started (Unity's focus event, or a
        // watcher), or the check is stale. The stale test comes last, so a wait for PowerWatch's lock that spanned a
        // suspend (its holder frozen part way through Resumed, which can then leave an expired deadline) is seen.
        static bool Blocked()
        {
            if (Thread.CurrentThread != keeper) return false;
            if (PowerWatch.Hold) passHeld = true;
            bool stale = Stale();
            return passHeld || stale;
        }

        // The waits the keeper sits out after a wake it saw itself: Settle seconds of its own 2 s waits, counted
        // rather than read off the wall clock, so a deadline that a suspend made stale can't shorten them.
        static int SettleWaits()
        {
            return (int)Math.Ceiling(PowerWatch.Settle * 1000.0 / WaitMs);
        }

        static void Keep()
        {
            bool held = false;
            int sitOut = 0;
            string failing = null;  // the exception type of the checks failing in a row, null while they work
            long last = DateTime.UtcNow.Ticks;
            while (true)
            {
                Thread.Sleep(WaitMs);
                // Stamped before anything that can block (the hold test, the gates), so a suspend in any of it is seen
                // by Stale; the next wait's gap is measured from this same stamp, so a suspend anywhere after it in this
                // pass (past the last Stale test, in a log line) is seen by the next gap. Every moment is covered by one
                // or the other. A pass that itself takes over a second (a -crow-log-sync write to a slow card) then
                // counts as a wake: a false hold, which only delays the clocks.
                long now = DateTime.UtcNow.Ticks;
                passStale = passHeld = false;
                Interlocked.Exchange(ref checkStarted, now);
                double gap = (now - last) / (double)TimeSpan.TicksPerSecond - WaitMs / 1000.0;
                last = now;
                try
                {
                    // A wait that ended a second or more early by the wall clock counts too: the clock stepped back,
                    // which can hide a suspend in the same wait (a false hold at worst).
                    if (gap >= KeeperGap || gap <= -KeeperGap)
                    {
                        sitOut = SettleWaits();
                        PowerWatch.Resumed();
                        Debug.Log("CLOCK keeper back after " + gap.ToString("F1", CultureInfo.InvariantCulture) + " s at " + PowerWatch.Now() +
                                  ": no clock set for " + PowerWatch.Settle.ToString("F0", CultureInfo.InvariantCulture) + " s");
                        held = true;
                        continue;
                    }
                    if (sitOut > 0)
                    {
                        sitOut--;
                        continue;
                    }
                    if (PowerWatch.Hold)
                    {
                        if (!held) Debug.Log("CLOCK held at " + PowerWatch.Now() + " (app paused, unfocused or just resumed)");
                        held = true;
                        continue;
                    }
                    bool firstAfterHold = held, stale, holding;
                    lock (gate)
                    {
                        // A clock the system refused, or that read back wrong, while a suspend or resume cut in stays
                        // kept at its target: the pass's verdict is taken once, here (the stale test last), and used
                        // for everything after it.
                        bool wasArm = keepArm, wasGpu = keepFixed[Gpu], wasXbar = keepFixed[Xbar];
                        int wasTarget = target;
                        if (keepArm && !Blocked()) keepArm = Apply(null);
                        for (int which = Gpu; which <= Xbar; which++)
                            if (keepFixed[which] && !Blocked()) keepFixed[which] = ApplyFixed(which, null);
                        holding = PowerWatch.Hold || passHeld;
                        stale = Stale();
                        if (stale || holding)
                        {
                            keepArm = wasArm;
                            keepFixed[Gpu] = wasGpu;
                            keepFixed[Xbar] = wasXbar;
                            target = wasTarget;
                        }
                    }
                    if (stale)
                    {
                        sitOut = SettleWaits();
                        PowerWatch.Resumed();
                        Debug.Log("CLOCK check cut by a suspend at " + PowerWatch.Now() + ": no clock set for " +
                                  PowerWatch.Settle.ToString("F0", CultureInfo.InvariantCulture) + " s");
                        held = true;
                    }
                    else if (holding) held = true;  // a resume during the check: "hold over" again after it
                    else
                    {
                        held = false;
                        // After the sets, so its clock reads and a slow log write delay no set.
                        if (firstAfterHold) Debug.Log("CLOCK hold over at " + PowerWatch.Now() + ": checked, clocks now " + (Describe() ?? "?") + " MHz (arm/gpu/bus/xbar)");
                    }
                    failing = null;
                }
                catch (Exception exception)
                {
                    // Skipped; the next pass tries again. A check that failed across a wake starts a hold.
                    if (Stale())
                    {
                        sitOut = SettleWaits();
                        PowerWatch.Resumed();
                        held = true;
                    }
                    string type = exception.GetType().Name;
                    if (type != failing)
                    {
                        try { Debug.Log("CLOCK check failed at " + PowerWatch.Now() + " (" + type + ": " + exception.Message + "); trying again every 2 s"); }
                        catch (Exception) { }
                    }
                    failing = type;
                }
            }
        }

        static int GetFixed(int which)
        {
            return which == Gpu ? CrowClockGetGpu() : CrowClockGetXbar();
        }

        static int SetFixed(int which, int mhz)
        {
            return which == Gpu ? CrowClockSetGpu(mhz) : CrowClockSetXbar(mhz);
        }

        // A fixed clock at its target (set when different, logged when it changes); false when the
        // plugin lacks the function or the system refuses the value.
        static bool ApplyFixed(int which, string why)
        {
            int goal = fixedTarget[which];
            try
            {
                int before = GetFixed(which);
                if (before == goal)
                {
                    if (why != null) Debug.Log("CLOCK " + why + ": " + Names[which] + " " + before + " MHz, target " + goal);
                    return true;
                }
                if (Blocked()) return true;  // suspended or resumed since the check began: no set now (Keep holds)
                int result = SetFixed(which, goal);
                int after = GetFixed(which);
                Debug.Log("CLOCK " + (why ?? "reset") + ": " + Names[which] + " " + before + " -> " + after + " MHz (target " + goal
                    + (result != 0 ? ", error 0x" + result.ToString("X8") : "") + ")");
                return result == 0 && after == goal;
            }
            catch (Exception e)
            {
                Debug.Log("CLOCK: no " + Names[which] + " clock in the CrowClock plugin (" + e.GetType().Name + ": " + e.Message + ")");
                return false;
            }
        }

        // For the probe's heartbeat-style lines: "arm/gpu/bus/xbar" in MHz, or null without the plugin.
        internal static string Describe()
        {
            if (Application.platform != RuntimePlatform.PSP2) return null;
            try { return DescribeNative(); }
            catch (Exception) { return null; }
        }

        // Apart, as Mono looks the plugin up when it compiles a caller (see Threads.cs' Threads.SelfNative).
        [MethodImpl(MethodImplOptions.NoInlining)]
        static string DescribeNative()
        {
            string clocks = CrowClockGetArm() + "/" + CrowClockGetGpu();
            try { clocks += "/" + CrowClockGetBus() + "/" + CrowClockGetXbar(); }
            catch (Exception) { }
            return clocks;
        }

        // -crow-cycle's gpu=<mhz>: one change of the GPU clock, kept from then on.
        internal static void SetGpu(int mhz)
        {
            SetKept(Gpu, mhz);
        }

        static void SetKept(int which, int mhz)
        {
            if (Application.platform != RuntimePlatform.PSP2) return;
            lock (gate)
            {
                if (mhz == 0)
                {
                    keepFixed[which] = false;
                    Debug.Log("CLOCK change: " + Names[which] + " no longer kept");
                    return;
                }
                if (!Allowed(which, mhz))
                {
                    Debug.Log("CLOCK: " + Names[which] + " " + mhz + " MHz is not allowed (" + Steps(which) + ")");
                    return;
                }
                fixedTarget[which] = mhz;
                keepFixed[which] = ApplyFixed(which, "change");
            }
            EnsureKeeper();
        }

        // The cycles' clock keys (Quality.Change): cpumhz=, xbarmhz=; false for other keys.
        internal static bool Change(string key, string value)
        {
            if (key != "cpumhz" && key != "xbarmhz") return false;
            int mhz;
            if (!int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out mhz) || mhz < 0)
            {
                Debug.Log("CLOCK: " + key + " takes a number of MHz, not " + value);
                return true;
            }
            if (key == "xbarmhz") SetKept(Xbar, mhz);
            else if (Application.platform == RuntimePlatform.PSP2)
            {
                if (mhz > DefaultMhz)
                {
                    Debug.Log("CLOCK: cpumhz is at most " + DefaultMhz + ", not " + mhz);
                    return true;
                }
                lock (gate)
                {
                    target = mhz;
                    armExact = true;
                    keepArm = mhz > 0 && Apply("change");
                }
                EnsureKeeper();
            }
            return true;
        }

        // Sets the clock when it is below the target (or, after cpumhz=, when it is anything else); false
        // when the plugin is missing or the system doesn't take the clock.
        static bool Apply(string why)
        {
            try
            {
                int before = CrowClockGetArm();
                if (before == target || (before > target && !armExact))
                {
                    if (why != null) Debug.Log("CLOCK " + why + ": ARM " + before + " MHz, target " + target);
                    return true;
                }
                if (Blocked()) return true;  // suspended or resumed since the check began: no set now (Keep holds)
                int result = CrowClockSetArm(target);
                int after = CrowClockGetArm();
                Debug.Log("CLOCK " + (why ?? "reset") + ": ARM " + before + " -> " + after + " MHz (target " + target
                    + (result != 0 ? ", error 0x" + result.ToString("X8") : "") + ")");
                // A clock set exactly stops being kept when the system (or another plugin) holds another.
                if (armExact) return result == 0 && after == target;
                // A target the system refuses would log every 2 s: keep what it allows, or stop.
                if (after <= before)
                {
                    // An application can set at most 444 (0x802B0000 above it); 500 needs a kernel plugin.
                    if (target <= DefaultMhz) return false;
                    target = DefaultMhz;
                    return Apply(why);
                }
                if (after < target) target = after;
                return true;
            }
            catch (Exception e)
            {
                Debug.Log("CLOCK: no CrowClock plugin (" + e.GetType().Name + ": " + e.Message + ")");
                return false;
            }
        }
    }
}
