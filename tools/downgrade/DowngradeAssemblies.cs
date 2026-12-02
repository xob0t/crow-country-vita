using System;
using System.Collections.Generic;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;

// Crow Country's part of the assembly rewriter, with vita-port-kit's DowngradeAssemblies.cs (which has Main, Rewrite and
// Verify, and says what each hook is for): the tables' additions and every pass, in the order they run.
partial class DowngradeAssemblies
{
    static partial void PortTables()
    {
        Count("redirect CrowCountrySave Saves literals", 0);
    }

    static partial void PortPasses(List<Pass> passes)
    {
        passes.Add(new Pass("redirect", Scope.All, RedirectMembers));
        passes.Add(new Pass("redirect", Scope.All, MarkNativeCallbacks));
        passes.Add(new Pass("redirect", Scope.All, RetypeFields));
        // Runtime.cs
        passes.Add(new Pass("runtime", Scope.All, ReimplementedInterfaces));
        passes.Add(new Pass("runtime", Scope.All, DefaultInterfaceMethods));
        passes.Add(new Pass("runtime", Scope.All, EmptyPointerConstrainedCalls));
        // Patches.cs
        passes.Add(new Pass("patches", Scope.Game, PatchCamEffect));
        passes.Add(new Pass("patches", Scope.Game, PatchRewiredPlatform));
        passes.Add(new Pass("patches", Scope.Game, PatchKeyboardOrController));
        passes.Add(new Pass("patches", Scope.All, PatchGarbageCollectMesh));
        passes.Add(new Pass("patches", Scope.Game, PatchBlobTrailSpawn));
        passes.Add(new Pass("patches", Scope.Game, PatchUIPixelate));
        passes.Add(new Pass("patches", Scope.Game, PatchAddForce));
        passes.Add(new Pass("patches", Scope.All, PatchConsoleMode));
        passes.Add(new Pass("patches", Scope.Game, PatchPlatformAnimation));
        passes.Add(new Pass("patches", Scope.Game, PatchMaraLoader));
        passes.Add(new Pass("patches", Scope.Game, PatchLoadSceneAction));
        passes.Add(new Pass("trophies", Scope.Game, RouteAchievements));
        passes.Add(new Pass("patches", Scope.All, CacheTypeOf));
        // ScriptCost.cs
        passes.Add(new Pass("scriptcost", Scope.All, PatchFsmExecutionStack));
        passes.Add(new Pass("scriptcost", Scope.All, PatchFsmLoopReset));
        passes.Add(new Pass("scriptcost", Scope.All, PatchFsmDelayedEvents));
        passes.Add(new Pass("scriptcost", Scope.Game, PatchFullScreenColour));
        // FsmTrim.cs (after ScriptCost's marks, before Cuts' FsmGateHooks, which go before its tests)
        passes.Add(new Pass("fsmtrim", Scope.All, FsmTrimHooks));
        // IdleAudio.cs
        passes.Add(new Pass("idleaudio", Scope.All, RouteAudioSourcePlays));
        // Cuts.cs (CutsSamePose before RouteEnemySplit: Cuts' writes go through EnemySplit themselves)
        passes.Add(new Pass("cuts", Scope.Game, CutsSamePose));
        // EnemySplit.cs
        passes.Add(new Pass("enemysplit", Scope.Game, RouteEnemySplit));
        // Alloc.cs
        passes.Add(new Pass("alloc", Scope.Game, RecyclePlayMakerTweens));
        passes.Add(new Pass("alloc", Scope.All, ShareShortcutClosures));
        passes.Add(new Pass("alloc", Scope.All, CacheBoundDelegates));
        passes.Add(new Pass("alloc", Scope.All, CacheStaticDelegates));
        // Decor.cs
        passes.Add(new Pass("decor", Scope.All, DecorTweenHooks));
        passes.Add(new Pass("decor", Scope.Game, DecorAnimationScripts));
        // Tweens.cs (after DecorTweenHooks: CrowGoto reads crowDecor)
        passes.Add(new Pass("tweens", Scope.All, TweenProbeHooks));
        // Cuts.cs
        passes.Add(new Pass("cuts", Scope.All, FsmGateHooks));
        passes.Add(new Pass("cuts", Scope.All, FsmDeltaTime));
        passes.Add(new Pass("cuts", Scope.Game, CutsLightFlicker));
        passes.Add(new Pass("cuts", Scope.Game, CutsParticleBursts));
        passes.Add(new Pass("cuts", Scope.All, CutsRewired));
        // Pad.cs (PadUpdate after CutsRewired: its skip goes ahead of RewiredProbe.Begin)
        passes.Add(new Pass("pad", Scope.Game, PadQueries));
        passes.Add(new Pass("pad", Scope.Game, PadMaps));
        passes.Add(new Pass("pad", Scope.All, PadUpdate));
        // PlayMakerData.cs
        passes.Add(new Pass("playmakerdata", Scope.All, SerializeActionDataAsArrays));
        passes.Add(new Pass("playmakerdata", Scope.All, FastActionFields));
        // FastPaths.cs
        passes.Add(new Pass("fastpaths", Scope.All, FastPropertyAccess));
        passes.Add(new Pass("fastpaths", Scope.All, TypedPropertySets));  // after FastPropertyAccess
        passes.Add(new Pass("fastpaths", Scope.All, RouteObjectNames));
        // FsmCompile.cs (after the passes that change PlayMaker's small methods and their callers: it copies them as they are)
        passes.Add(new Pass("fsmcompile", Scope.All, FsmCompileMethods));
        // LoadStats.cs
        passes.Add(new Pass("loadstats", Scope.All, TimeLoadMethods));
        // ActionProfile.cs (profiling builds only: CROW_ACTION_PROFILE=1)
        passes.Add(new Pass("profile", Scope.All, ProfileActions, "CROW_ACTION_PROFILE"));
        passes.Add(new Pass("profile", Scope.All, ProfileBehaviours, "CROW_ACTION_PROFILE"));
    }

    static partial void PortReplacedNamespaces(List<string> namespaces)
    {
        namespaces.Add("UnityEngine.Video");
    }
}
