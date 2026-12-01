using System.IO;
using UnityEngine;

// Crow Country's part of Saves (the kit's compat/Saves.cs): its folder on the PS Vita.
// Part of CrowCompat; see Compat2018.cs.
namespace CrowCompat
{
    public static partial class Saves
    {
        const string VitaFolder = "ux0:data/CrowCountry";

        static partial void PortVitaFolder(ref string folder)
        {
            folder = VitaFolder;
        }
    }
}
