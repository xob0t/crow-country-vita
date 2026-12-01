using System;
using System.Globalization;
using System.Threading;
using UnityEngine;

// Sleep and resume on the PS Vita (docs/vita.md, Sleep and resume). The system suspends the whole app when the
// power button is pressed and resumes it on wake. Unity 2018.2 sends no OnApplicationPause and no focus off before
// the sleep, only OnApplicationFocus(true) after the wake, so a wake can only be seen after it. This logs what the
// app sees of it, so a log pulled after a hang says how far the resume got:
//   CROW_POWER pause on|off, focus on|off       Unity's OnApplicationPause / OnApplicationFocus, with the wall clock
//   CROW_POWER thread back after <s> s          the CrowPower thread (managed calls only: the wall clock and
//                                               Thread.Sleep) saw the wall clock jump: the app's threads run again
//   CROW_POWER main thread back after <s> s     the main thread's first frame after a jump of the wall clock (also a
//                                               long loading frame: the line gives realtimeSinceStartup's step too)
// It also tells Clock's keeper when to leave the system's power service alone (Hold): while the app is paused or
// unfocused, and for Settle seconds after it is resumed, refocused, or any of these watchers (the CrowPower thread,
// the main thread, the keeper itself) sees the wall clock jump. The system restores its own clocks on resume. In
// Mother Russia Bleeds' port, a scePowerSet*ClockFrequency call from the same keeper in the middle of that was the
// likely cause of a hang of the whole console after a wake (the game, Settings and Wi-Fi).
//   -crow-clock-settle <s>   the wait after a resume before the keeper sets the clocks again (default 5)
//   -crow-power-log off      no CROW_POWER lines (the watching and the hold stay)
// Started from Diag.Install, before Clock. Off the PS Vita: nothing.
// Part of CrowCompat; see Compat2018.cs.
namespace CrowCompat
{
    public class PowerWatch : MonoBehaviour
    {
        // A jump of the wall clock this much past the thread's or frame's own wait counts as a suspend.
        internal const double GapSeconds = 4.0;
        const double DefaultSettle = 5.0;
        const float MaxSettle = 3600f;

        static bool started, quiet;
        static volatile bool paused, unfocused;
        static long holdUntil;  // DateTime.UtcNow ticks; Interlocked
        static long settleTicks = TimeSpan.FromSeconds(DefaultSettle).Ticks;
        DateTime lastFrame;
        float lastRealtime;

        // The hold after a resume, in seconds.
        internal static double Settle
        {
            get { return TimeSpan.FromTicks(Interlocked.Read(ref settleTicks)).TotalSeconds; }
        }

        // True while the app is paused or unfocused, or within Settle seconds of coming back. A deadline more than
        // Settle ahead means the wall clock stepped back since (a time sync once Wi-Fi is back): the hold starts again
        // from now, so a step back neither ends it early nor stretches it past Settle.
        internal static bool Hold
        {
            get
            {
                if (paused || unfocused) return true;
                long until = Interlocked.Read(ref holdUntil), now = DateTime.UtcNow.Ticks, settle = Interlocked.Read(ref settleTicks);
                if (until - now > settle)
                {
                    Interlocked.CompareExchange(ref holdUntil, now + settle, until);
                    return true;
                }
                return now < until;
            }
        }

        // Starts (or restarts) the Settle seconds after a resume: the deadline becomes now + Settle unless it is already
        // later and no more than Settle ahead. A deadline more than Settle ahead was left by a clock that stepped back,
        // and is replaced too, so a Hold clamp that stalled before its CAS can't then cut this resume's hold short (its
        // CAS fails). The deadline is read before the clock: one another watcher set meanwhile is never more than
        // Settle ahead of a later reading, so a watcher that stalls in between can't shorten it (its CAS fails, and it
        // reads both again).
        internal static void Resumed()
        {
            long settle = Interlocked.Read(ref settleTicks);
            while (true)
            {
                long until = Interlocked.Read(ref holdUntil);
                long now = DateTime.UtcNow.Ticks, wanted = now + settle;
                if (until >= wanted && until - now <= settle) return;
                if (Interlocked.CompareExchange(ref holdUntil, wanted, until) == until) return;
            }
        }

        // The time of day, for the lines (the wall clock is what jumps over a sleep).
        internal static string Now()
        {
            return DateTime.Now.ToString("HH:mm:ss", CultureInfo.InvariantCulture);
        }

        static void Line(string text)
        {
            if (!quiet) Debug.Log(text);
        }

        internal static void Install()
        {
            if (Application.platform != RuntimePlatform.PSP2 || started) return;
            started = true;
            string[] args = ProbeFiles.Args;
            float settle = CrowFlags.Number(args, "-crow-clock-settle", (float)DefaultSettle);
            if (!(settle >= 0f && settle <= MaxSettle))  // NaN fails both
            {
                Debug.Log("CROW_POWER -crow-clock-settle takes seconds, 0 to " + MaxSettle + "; " + DefaultSettle + " kept");
                settle = (float)DefaultSettle;
            }
            Interlocked.Exchange(ref settleTicks, TimeSpan.FromSeconds(settle).Ticks);
            quiet = CrowFlags.Value(args, "-crow-power-log") == "off";
            var host = new GameObject("CrowPowerWatch");
            host.hideFlags = HideFlags.HideAndDontSave;
            DontDestroyOnLoad(host);
            host.AddComponent<PowerWatch>();
            new Thread(Watch) { IsBackground = true, Name = "CrowPower" }.Start();
            Line("CROW_POWER watching at " + Now() + " (clock settle " + settle.ToString("F1", CultureInfo.InvariantCulture) + " s)");
        }

        static void Watch()
        {
            DateTime last = DateTime.UtcNow;
            while (true)
            {
                try
                {
                    Thread.Sleep(1000);
                    DateTime now = DateTime.UtcNow;
                    double gap = (now - last).TotalSeconds - 1.0;
                    last = now;
                    if (gap < GapSeconds) continue;
                    Resumed();
                    Line("CROW_POWER thread back after " + gap.ToString("F1", CultureInfo.InvariantCulture) + " s at " + Now());
                }
                catch (Exception)
                {
                    // A log line that failed: the watching goes on.
                }
            }
        }

        void Start()
        {
            lastFrame = DateTime.UtcNow;
            lastRealtime = Time.realtimeSinceStartup;
        }

        void Update()
        {
            DateTime now = DateTime.UtcNow;
            double gap = (now - lastFrame).TotalSeconds;
            float realtime = Time.realtimeSinceStartup, step = realtime - lastRealtime;
            lastFrame = now;
            lastRealtime = realtime;
            if (gap < GapSeconds) return;
            if (gap > step + GapSeconds) Resumed();  // not a long loading frame: the wall clock ran on without the app
            Line("CROW_POWER main thread back after " + gap.ToString("F1", CultureInfo.InvariantCulture) + " s at " + Now() + " (frame " +
                 Time.frameCount + ", realtimeSinceStartup +" + step.ToString("F1", CultureInfo.InvariantCulture) + " s)");
        }

        void OnApplicationPause(bool pause)
        {
            if (!pause) Resumed();  // before the flag clears, so Hold never reads false in between
            paused = pause;
            Line("CROW_POWER pause " + (pause ? "on" : "off") + " at " + Now() + " (t=" + Time.realtimeSinceStartup.ToString("F1", CultureInfo.InvariantCulture) + ")");
        }

        void OnApplicationFocus(bool focus)
        {
            if (focus) Resumed();  // before the flag clears, so Hold never reads false in between
            unfocused = !focus;
            Line("CROW_POWER focus " + (focus ? "on" : "off") + " at " + Now() + " (t=" + Time.realtimeSinceStartup.ToString("F1", CultureInfo.InvariantCulture) + ")");
        }
    }
}
