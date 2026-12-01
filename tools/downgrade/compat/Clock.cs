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
// Sleep and resume (docs/vita.md, PowerWatch.cs). In Mother Russia Bleeds' port the same keeper setting the clocks
// within 2 s of a wake, while the system was still restoring its power state, was the likely cause of a hang of the
// whole console; once it set them 10 ms before Unity's focus event, a suspend having frozen it part way through a
// check. This player has no clock that runs on through a sleep (PowerWatch.cs), so the keeper can't see a sleep
// itself. Two guards instead:
// - It makes no set while PowerWatch.Hold: the app paused or unfocused, or less than -crow-clock-settle seconds
//   (default 5) past Unity's resume or focus event. Tested again just before each set (Blocked).
// - A clock found off target is set only once it has stayed off for that long in the keeper's own checks (counted in
//   its 2 s waits). A resume is when the system puts its own clocks back, and so when the keeper would set them; this
//   waits out the system's restoring before Unity's event says the app is back. Other changes (a power mode change)
//   are put right as many seconds later. A clock whose reading changes starts the wait again, and each set first
//   checks the clock still reads what the wait counted. A keeper set that doesn't take counts as a failure; the
//   keeper stops keeping that clock after MaxFailures in a row.
// The keeper still reads the clocks every 2 s, the moments after a wake included (MRB's diagnostic build read them
// 1.2 s after a wake, before the fix, and woke normally). A suspend between the last test and the system call itself
// can't be ruled out from here. A check that throws is skipped and logged (again only when the exception type
// changes), and the keeper goes on.
// Lines: "held" once per hold and "hold over"; "off target ..., setting in <s> s" when a clock is first found off,
// then "reset" when it sets them; "check failed".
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

        const int WaitMs = 2000;

        // On the keeper's thread, just before a set: PowerWatch holds. The main thread's sets (start, the cycles'
        // changes) aren't held.
        static bool Blocked()
        {
            return Thread.CurrentThread == keeper && PowerWatch.Hold;
        }

        // The checks a clock must stay off target in before the keeper sets it: Settle seconds of its 2 s waits.
        static int SettleChecks()
        {
            return (int)Math.Ceiling(PowerWatch.Settle * 1000.0 / WaitMs);
        }

        // The keeper's state per clock (Gpu, Xbar, then ArmSlot), under gate: the clock's last reading (a set goes
        // ahead only while the clock still reads what its settle wait was counted on), the checks in a row it has read
        // that same off-target value, and the keeper's sets in a row that didn't take (after MaxFailures it stops
        // keeping that clock; one, such as a suspend between the set and its read-back, doesn't stop it).
        const int ArmSlot = 2;
        const int MaxFailures = 3;
        static readonly int[] seen = new int[3], offChecks = new int[3], failures = new int[3];

        static string SlotName(int slot)
        {
            return slot == ArmSlot ? "ARM" : Names[slot];
        }

        static bool Kept(int slot)
        {
            return slot == ArmSlot ? keepArm : keepFixed[slot];
        }

        static void StopKeeping(int slot)
        {
            if (slot == ArmSlot) keepArm = false;
            else keepFixed[slot] = false;
        }

        // Reads the clock (noting it in seen) and says whether it is off target. Reads only.
        static bool ReadOff(int slot, out int goal)
        {
            if (slot == ArmSlot)
            {
                goal = target;
                seen[slot] = CrowClockGetArm();
                return armExact ? seen[slot] != target : seen[slot] < target;
            }
            goal = fixedTarget[slot];
            seen[slot] = GetFixed(slot);
            return seen[slot] != goal;
        }

        static void Keep()
        {
            bool held = false;
            string failing = null;  // the exception type of the checks failing in a row, null while they work
            while (true)
            {
                Thread.Sleep(WaitMs);
                try
                {
                    if (PowerWatch.Hold)
                    {
                        if (!held) Debug.Log("CLOCK held (app paused, unfocused or just resumed)");
                        held = true;
                        lock (gate) Array.Clear(offChecks, 0, offChecks.Length);
                        continue;
                    }
                    if (held) Debug.Log("CLOCK hold over, checking");
                    held = false;
                    lock (gate)
                    {
                        // Each clock on its own: its settle wait counts the checks in a row that read it at the same off
                        // value, so a fresh reset (a resume) starts it again, and one clock can't hold up another.
                        int settleChecks = SettleChecks();
                        for (int slot = 0; slot < 3; slot++)
                        {
                            int last = seen[slot], goal;
                            if (!Kept(slot) || !ReadOff(slot, out goal))
                            {
                                offChecks[slot] = 0;
                                continue;
                            }
                            if (offChecks[slot] > 0 && seen[slot] != last) offChecks[slot] = 0;
                            if (++offChecks[slot] == 1)
                                Debug.Log("CLOCK off target: " + SlotName(slot) + " " + seen[slot] + " MHz (target " + goal + "); setting in " +
                                          PowerWatch.Settle.ToString("F0", CultureInfo.InvariantCulture) + " s unless the app is suspended (a resume resets it)");
                            if (offChecks[slot] <= settleChecks) continue;
                            offChecks[slot] = 0;
                            bool took = slot == ArmSlot ? Apply(null) : ApplyFixed(slot, null);  // they reset failures
                            if (!took && ++failures[slot] >= MaxFailures)
                            {
                                StopKeeping(slot);
                                Debug.Log("CLOCK: " + SlotName(slot) + " not kept after " + MaxFailures + " sets in a row that didn't take");
                            }
                        }
                    }
                    failing = null;
                }
                catch (Exception exception)
                {
                    // Skipped; the next pass tries again.
                    lock (gate) Array.Clear(offChecks, 0, offChecks.Length);
                    string type = exception.GetType().Name;
                    if (type != failing)
                    {
                        try { Debug.Log("CLOCK check failed (" + type + ": " + exception.Message + "); trying again every 2 s"); }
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
                bool keeping = Thread.CurrentThread == keeper;
                // The keeper: no set when the clock no longer reads what its settle wait counted (a reset since), or
                // after a resume or refocus; it checks again later.
                if (keeping && (before != seen[which] || Blocked())) return true;
                int result = SetFixed(which, goal);
                int after = GetFixed(which);
                Debug.Log("CLOCK " + (why ?? "reset") + ": " + Names[which] + " " + before + " -> " + after + " MHz (target " + goal
                    + (result != 0 ? ", error 0x" + result.ToString("X8") : "") + ")");
                bool took = result == 0 && after == goal;
                if (keeping && took) failures[which] = 0;
                return took;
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
                failures[which] = offChecks[which] = 0;  // a new target: the keeper's counts start afresh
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
                    failures[ArmSlot] = offChecks[ArmSlot] = 0;  // as in SetKept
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
                bool keeping = Thread.CurrentThread == keeper;
                if (keeping && (before != seen[ArmSlot] || Blocked())) return true;  // as in ApplyFixed
                int result = CrowClockSetArm(target);
                int after = CrowClockGetArm();
                Debug.Log("CLOCK " + (why ?? "reset") + ": ARM " + before + " -> " + after + " MHz (target " + target
                    + (result != 0 ? ", error 0x" + result.ToString("X8") : "") + ")");
                // The keeper sets a target that start (or a change) already settled: a read-back that misses it (a
                // suspend between the set and the read) counts as a failure (Keep), and the target stays.
                if (keeping)
                {
                    bool took = result == 0 && after == target;
                    if (took) failures[ArmSlot] = 0;
                    return took;
                }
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
