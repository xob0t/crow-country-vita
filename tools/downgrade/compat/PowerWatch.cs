using System;
using System.Diagnostics;
using System.Globalization;
using UnityEngine;
using Debug = UnityEngine.Debug;

// Sleep and resume on the PS Vita (docs/vita.md, Sleep and resume). The system suspends the whole app when the
// power button is pressed and resumes it on wake. In Mother Russia Bleeds' port, the same clock keeper as Clock.cs's
// setting the clocks (scePowerSet*ClockFrequency) while the system was still restoring its power state was the likely
// cause of a hang of the whole console after a wake (the game, Settings and Wi-Fi).
// Unity 2018.2 on the PS Vita sends no OnApplicationPause and no focus off before a sleep, only OnApplicationFocus(true)
// after the wake. And this player has no clock that runs on through a sleep: DateTime.Now and UtcNow say 1 January
// 1601 (IL2CPP leaves GetSystemTimeAsFileTime unimplemented, Saves.cs), and the process's time (Stopwatch, Thread.Sleep,
// realtimeSinceStartup) stands still while the console sleeps. So a sleep can't be measured, only Unity's events seen:
//   CROW_POWER pause on|off, focus on|off    Unity's OnApplicationPause / OnApplicationFocus (t=realtimeSinceStartup)
// Hold, which Clock's keeper tests before it sets a clock: true while the app is paused or unfocused, and for Settle
// seconds after it is resumed or refocused. Settle is counted on a Stopwatch from that event, which comes after the
// wake, when the process's time runs again. The keeper's own guard for the moments before Unity's event is in Clock.cs.
//   -crow-clock-settle <s>   the wait after a resume before the keeper sets the clocks again (default 5)
//   -crow-power-log off      no CROW_POWER lines (the hold stays)
// Started from Diag.Install, before Clock. Off the PS Vita: nothing.
// Part of CrowCompat; see Compat2018.cs.
namespace CrowCompat
{
    public class PowerWatch : MonoBehaviour
    {
        const double DefaultSettle = 5.0;
        const float MaxSettle = 3600f;

        static bool started, quiet;
        static volatile bool paused, unfocused;
        static readonly object holdGate = new object();
        static readonly Stopwatch clock = Stopwatch.StartNew();
        static long resumedAt = -1;  // clock's ticks at the last resume or refocus, -1 before any; holdGate
        static double settle = DefaultSettle;  // written once, at Install

        // The hold after a resume, in seconds.
        internal static double Settle
        {
            get { return settle; }
        }

        // True while the app is paused or unfocused, or within Settle seconds of being resumed or refocused.
        internal static bool Hold
        {
            get
            {
                if (paused || unfocused) return true;
                lock (holdGate)
                    return resumedAt >= 0 && (clock.ElapsedTicks - resumedAt) < settle * Stopwatch.Frequency;
            }
        }

        // Starts (or restarts) the Settle seconds after a resume or refocus.
        internal static void Resumed()
        {
            lock (holdGate) resumedAt = clock.ElapsedTicks;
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
            float value = CrowFlags.Number(args, "-crow-clock-settle", (float)DefaultSettle);
            if (!(value >= 0f && value <= MaxSettle))  // NaN fails both
            {
                Debug.Log("CROW_POWER -crow-clock-settle takes seconds, 0 to " + MaxSettle + "; " + DefaultSettle + " kept");
                value = (float)DefaultSettle;
            }
            settle = value;
            quiet = CrowFlags.Value(args, "-crow-power-log") == "off";
            var host = new GameObject("CrowPowerWatch");
            host.hideFlags = HideFlags.HideAndDontSave;
            DontDestroyOnLoad(host);
            host.AddComponent<PowerWatch>();
            Line("CROW_POWER watching (clock settle " + settle.ToString("F1", CultureInfo.InvariantCulture) + " s)");
        }

        void OnApplicationPause(bool pause)
        {
            if (!pause) Resumed();  // before the flag clears, so Hold never reads false in between
            paused = pause;
            Line("CROW_POWER pause " + (pause ? "on" : "off") + " (t=" + Time.realtimeSinceStartup.ToString("F1", CultureInfo.InvariantCulture) +
                 ", frame " + Time.frameCount + ")");
        }

        void OnApplicationFocus(bool focus)
        {
            if (focus) Resumed();  // before the flag clears, so Hold never reads false in between
            unfocused = !focus;
            Line("CROW_POWER focus " + (focus ? "on" : "off") + " (t=" + Time.realtimeSinceStartup.ToString("F1", CultureInfo.InvariantCulture) +
                 ", frame " + Time.frameCount + ")");
        }
    }
}
