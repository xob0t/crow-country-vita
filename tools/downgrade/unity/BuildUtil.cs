// Crow Country's part of BuildUtil (the kit's BuildUtil.cs has the rest): the scenes its scene steps
// (MergeScenes, StackedLayers, StripScenes) leave alone.
static partial class BuildUtil
{
    // The scenes that are no area: the logos, the title and the player's scene (DowngradeBuild.SaveMaraScene).
    internal static readonly string[] SkippedScenes = { "Logos", "Title", "CrowMara" };
}
