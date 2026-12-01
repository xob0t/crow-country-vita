using System;
using System.Linq;
using UnityEditor;
using UnityEngine;

// Crow Country's part of the build entry point (pipeline.py build: -executeMethod DowngradeBuild.Build).
// The build itself is the kit's DowngradeBuild.cs (vitakit/assets/unity), staged into the project beside this file.
public static partial class DowngradeBuild
{
    // Homebrew title: XXYYYY-<9 char title ID>_00-<16 char label>.
    const string VitaContentId = "IV0000-{0}_00-CROWCOUNTRYVITA0";

    static partial void PortConfigure()
    {
        ContentId = VitaContentId;
        ShortTitle = "Crow Country";
    }

    // The player prefab's scene (CrowMara) after the build settings' scenes; no AssetBundles.
    static partial void PortPrepare(ref string[] scenes, ref bool failed)
    {
        scenes = scenes.Concat(AddressablesScenes()).ToArray();
    }

    // The assets the game loads through Addressables (asset_rules.ADDRESSABLE_ASSETS, listed by the pipeline as
    // "key<tab>path" lines in ProjectSettings/CrowAddressables.txt). The game's catalog has one, the player
    // prefab, which goes in a scene of its own (SaveMaraScene); CrowCompat's Addressables loads any other key
    // from Resources/Addressables.
    const string AddressablesList = "ProjectSettings/CrowAddressables.txt";
    // The preloaded table of Addressables assets an older build script made, which stays empty: taken out.
    const string OldAddressablesTable = "Assets/CrowAddressablesTable.asset";

    // Returns the scenes the build adds (CrowMara).
    static string[] AddressablesScenes()
    {
        if (!System.IO.File.Exists(AddressablesList))
            throw new InvalidOperationException("No " + AddressablesList + ": run pipeline.py project");
        var added = new System.Collections.Generic.List<string>();
        foreach (string line in System.IO.File.ReadAllLines(AddressablesList))
        {
            string[] fields = line.Split('\t');
            if (fields.Length != 2) throw new InvalidOperationException(AddressablesList + " has a line that isn't key<tab>path: " + line);
            if (fields[0] != MaraKey) throw new InvalidOperationException("No rule for the Addressables key " + fields[0] + " (" + AddressablesList + ")");
            var prefab = AssetDatabase.LoadMainAssetAtPath(fields[1]) as GameObject;
            if (prefab == null) throw new InvalidOperationException("No prefab " + fields[1] + " for the Addressables key " + fields[0]);
            added.Add(SaveMaraScene(prefab));
        }
        UnityEngine.Object[] preloaded = PlayerSettings.GetPreloadedAssets();
        if (preloaded.Any(a => a != null && AssetDatabase.GetAssetPath(a) == OldAddressablesTable))
            PlayerSettings.SetPreloadedAssets(preloaded.Where(a => a != null && AssetDatabase.GetAssetPath(a) != OldAddressablesTable).ToArray());
        AssetDatabase.DeleteAsset(OldAddressablesTable);
        Debug.Log("DOWNGRADE_ADDRESSABLES scenes " + string.Join(", ", added.ToArray()));
        return added.ToArray();
    }

    // The player prefab (CharacterCameraPrefab: the player, the camera and every menu, 10,000
    // GameObjects) goes in a scene of its own instead, as an inactive instance named as
    // Object.Instantiate names a clone. CrowCompat (compat/SceneFlow.cs, MaraScene) loads it in the
    // background once the title has loaded and gives the instance to MaraLoader, where the game
    // cloned the prefab in its first area (a third of that load at the PS Vita's speed), and the
    // prefab no longer stays in memory for good among the preloaded assets.
    const string MaraKey = "CharacterCameraPrefab", MaraScenePath = "Assets/CrowMara.unity", MaraInstanceId = "1000000001";

    static string SaveMaraScene(GameObject prefab)
    {
        UnityEngine.SceneManagement.Scene scene = UnityEditor.SceneManagement.EditorSceneManager.NewScene(
            UnityEditor.SceneManagement.NewSceneSetup.EmptyScene, UnityEditor.SceneManagement.NewSceneMode.Single);
        var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, scene);
        instance.name = prefab.name + "(Clone)";
        instance.SetActive(false);
        if (!UnityEditor.SceneManagement.EditorSceneManager.SaveScene(scene, MaraScenePath))
            throw new InvalidOperationException("Could not save " + MaraScenePath);
        UnityEditor.SceneManagement.EditorSceneManager.NewScene(
            UnityEditor.SceneManagement.NewSceneSetup.EmptyScene, UnityEditor.SceneManagement.NewSceneMode.Single);
        // The editor gives the instance a new random ID in the file at every save, the only difference between two
        // builds' CrowMara.unity (the built scene doesn't depend on it): a fixed one, so the file is the same too.
        string text = System.IO.File.ReadAllText(MaraScenePath);
        var ids = System.Text.RegularExpressions.Regex.Matches(text, @"^--- !u!1001 &(\d+)\r?$", System.Text.RegularExpressions.RegexOptions.Multiline);
        string id = ids.Count == 1 ? ids[0].Groups[1].Value : null;
        if (id != null && System.Text.RegularExpressions.Regex.Matches(text, @"\b" + id + @"\b").Count == 1)
        {
            System.IO.File.WriteAllText(MaraScenePath, text.Replace("&" + id, "&" + MaraInstanceId));
            AssetDatabase.ImportAsset(MaraScenePath, ImportAssetOptions.ForceUpdate);
        }
        else Debug.Log("DOWNGRADE_MARA the instance's ID left as saved: " + ids.Count + " prefab instances in " + MaraScenePath);
        Debug.Log("DOWNGRADE_MARA saved " + prefab.name + " in " + MaraScenePath);
        return MaraScenePath;
    }
}
